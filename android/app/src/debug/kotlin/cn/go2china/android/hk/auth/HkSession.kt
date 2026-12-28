package cn.go2china.android.hk.auth

import androidx.activity.ComponentActivity
import androidx.activity.compose.LocalActivity
import androidx.compose.runtime.*
import androidx.lifecycle.ViewModel
import androidx.lifecycle.ViewModelProvider
import cn.go2china.android.hk.core.*
import cn.go2china.android.journey.text
import java.io.IOException
import java.time.Instant
import java.util.concurrent.atomic.AtomicBoolean
import java.util.concurrent.atomic.AtomicLong
import kotlinx.coroutines.delay

private inline fun attempt(gate: AtomicBoolean, action: () -> AuthResult): AuthResult {
    if (!gate.compareAndSet(false, true)) return AuthResult.BUSY
    return try {
        action()
    } catch (e: AuthFailure) {
        e.result
    } catch (_: HkSessionLost) {
        AuthResult.EXPIRED
    } catch (_: IOException) {
        AuthResult.UNKNOWN
    } catch (_: IllegalArgumentException) {
        // Invalid JSON, time or grant. A write may already have committed.
        AuthResult.UNKNOWN
    } finally {
        gate.set(false)
    }
}

internal class HkSession(
    private val transport: HkTransport = HkHttps,
    private val sessionStore: EncryptedSessionStore? = null,
    private val wakeReceiptStore: WakeReceiptStore? = null,
    private val wakeEnvironment: String = "hk",
    private val eraseWakeOnSignOut: Boolean = true,
    private val providerAdapters: Map<SignInProvider, SignInProviderAdapter> = emptyMap(),
    private val enforceAppleWithGoogle: Boolean = false,
    private val now: () -> Instant = Instant::now,
) {
    private var current: Bound? = null
    private var material: Grant? = null
    private var login: Login? = null
    private val renewing = AtomicBoolean()
    private val generation = AtomicLong(0L)
    private val storageGeneration = AtomicLong(0L)
    private val storeLock = Any()
    @Volatile var ioExecutor: ((() -> Unit) -> Unit)? = null
    val hasPersistentStore: Boolean get() = sessionStore != null
    var client: HkClient? by mutableStateOf(null)
        private set
    var expires: Instant? by mutableStateOf(null)
        private set
    var expired by mutableStateOf(false)
        private set
    var restoring by mutableStateOf(false)
        private set
    var restoreFailure by mutableStateOf<SessionRestoreResult.FailureReason?>(null)
        private set
    var persistedOnDevice by mutableStateOf(false)
        private set

    internal fun readinessConfig(): ProviderReadinessConfig = ProviderReadinessConfig(
        configuredProviders = providerAdapters.filterValues { it.isConfigured }.keys,
        enforceAppleWithGoogle = enforceAppleWithGoogle,
    )

    internal fun currentGeneration(): Long = generation.get()

    /** Releases in-memory session state without erasing the persisted encrypted credential (used on process exit). */
    @Synchronized fun releaseMemory() {
        generation.incrementAndGet()
        current = null
        material = null
        login = null
        expires = null
        client = null
        restoring = false
        persistedOnDevice = false
    }

    /** Detaches in-memory state immediately and returns a ticket for serialized off-main-thread erasure. */
    @Synchronized fun detachForAsyncSignOut(markExpired: Boolean = false): Pair<Long, String?> {
        val previousScope = current?.scope
        expired = markExpired
        restoreFailure = null
        releaseMemory()
        val ticket = storageGeneration.incrementAndGet()
        return ticket to previousScope
    }

    /** Erases persisted credentials and wake receipt only if no newer save superseded [ticket]. */
    fun clearPersistedForTicket(ticket: Long, previousScope: String?) {
        synchronized(storeLock) {
            if (storageGeneration.get() == ticket) {
                sessionStore?.clear()
            }
            if (eraseWakeOnSignOut && previousScope != null) {
                val activeScope = synchronized(this) { current?.scope }
                if (activeScope != previousScope) {
                    wakeReceiptStore?.erase(WakeScope(wakeEnvironment, previousScope))
                }
            }
        }
    }

    private fun persistIfCurrent(ticket: Long, grant: Grant, scope: String): Boolean =
        synchronized(storeLock) {
            if (storageGeneration.get() != ticket) return@synchronized false
            sessionStore?.save(grant, scope) ?: false
        }

    /** Full sign-out / invalidation: atomically erases stored credentials and voids active wake state. */
    fun signOut() {
        val (ticket, previousScope) = detachForAsyncSignOut(markExpired = false)
        val runner = ioExecutor
        if (runner != null) {
            runner { clearPersistedForTicket(ticket, previousScope) }
        } else {
            clearPersistedForTicket(ticket, previousScope)
        }
    }

    /** Explicit cleanup helper for account deletion verification. */
    fun eraseWakeReceipt(scope: String) {
        val runner = ioExecutor
        if (runner != null) {
            runner { synchronized(storeLock) { wakeReceiptStore?.erase(WakeScope(wakeEnvironment, scope)) } }
        } else {
            synchronized(storeLock) { wakeReceiptStore?.erase(WakeScope(wakeEnvironment, scope)) }
        }
    }

    private fun valid(owner: Bound): Boolean {
        val expiredCleanup = synchronized(this) {
            if (current !== owner) return false
            if (now() < checkNotNull(material).expires) return true
            detachForAsyncSignOut(markExpired = true)
        }
        val (ticket, previousScope) = expiredCleanup
        val runner = ioExecutor
        if (runner != null) {
            runner { clearPersistedForTicket(ticket, previousScope) }
        } else {
            clearPersistedForTicket(ticket, previousScope)
        }
        return false
    }

    /** Begins an asynchronous restore attempt guarded by a monotonic generation ticket. */
    @Synchronized fun beginRestore(): Long? {
        if (current != null || login != null) return null
        restoring = true
        restoreFailure = null
        return generation.incrementAndGet()
    }

    /**
     * Completes an earlier restore attempt only if no sign-in, sign-out or newer restore superseded it.
     * Late results from an older generation are discarded fail-closed.
     */
    fun completeRestore(
        ticket: Long,
        result: SessionRestoreResult,
        clearPersistedOnFailure: Boolean = true,
    ): Boolean {
        var clearTicket: Long? = null
        val restoredOk = synchronized(this) {
            if (generation.get() != ticket || current != null || login != null) {
                return false
            }
            restoring = false
            when (result) {
                SessionRestoreResult.Empty -> {
                    restoreFailure = null
                    persistedOnDevice = false
                    false
                }
                is SessionRestoreResult.Failed -> {
                    if (clearPersistedOnFailure) {
                        clearTicket = storageGeneration.incrementAndGet()
                    }
                    restoreFailure = result.reason
                    expired = result.reason == SessionRestoreResult.FailureReason.EXPIRED
                    persistedOnDevice = false
                    false
                }
                is SessionRestoreResult.Restored -> {
                    if (now() >= result.grant.expires) {
                        if (clearPersistedOnFailure) {
                            clearTicket = storageGeneration.incrementAndGet()
                        }
                        restoreFailure = SessionRestoreResult.FailureReason.EXPIRED
                        expired = true
                        persistedOnDevice = false
                        false
                    } else {
                        expired = false
                        restoreFailure = null
                        material = result.grant
                        expires = result.grant.expires
                        current = Bound(result.scope)
                        client = current
                        persistedOnDevice = sessionStore != null
                        true
                    }
                }
            }
        }
        clearTicket?.let { pendingTicket ->
            val runner = ioExecutor
            if (runner != null) runner { clearPersistedForTicket(pendingTicket, null) }
            else clearPersistedForTicket(pendingTicket, null)
        }
        return restoredOk
    }

    /** Reserves a storage-generation ticket for clearing persisted credentials before auth begins. */
    @Synchronized internal fun reservePersistedClearIfUnauthenticated(expectedGeneration: Long): Long? {
        if (generation.get() != expectedGeneration || current != null || login != null) return null
        return storageGeneration.incrementAndGet()
    }

    /** Clears persisted credentials only when the session is still unauthenticated at [expectedGeneration]. */
    fun clearPersistedIfUnauthenticated(expectedGeneration: Long) {
        val clearTicket = reservePersistedClearIfUnauthenticated(expectedGeneration) ?: return
        clearPersistedForTicket(clearTicket, null)
    }

    /** Synchronous fail-closed restore from the encrypted credential store. */
    fun restoreFromStore(expectedScope: String? = null): SessionRestoreResult {
        val store = sessionStore ?: return SessionRestoreResult.Empty
        val ticket = beginRestore() ?: return SessionRestoreResult.Empty
        val result = store.restore(expectedScope)
        completeRestore(ticket, result)
        return result
    }

    @Synchronized fun isWakeCompleted(owner: HkClient): Boolean {
        val bound = current?.takeIf { it === owner && it.isCurrent() } ?: return false
        return wakeReceiptStore?.isCompleted(WakeScope(wakeEnvironment, bound.scope)) == true
    }

    fun completeWake(owner: HkClient): Boolean {
        val bound = synchronized(this) {
            current?.takeIf { it === owner && it.isCurrent() }
        } ?: return false
        val store = wakeReceiptStore ?: return true
        val scope = WakeScope(wakeEnvironment, bound.scope)
        val runner = ioExecutor
        return if (runner != null) {
            runner {
                synchronized(storeLock) {
                    store.complete(scope) { valid(bound) }
                }
            }
            true
        } else {
            synchronized(storeLock) {
                store.complete(scope) { valid(bound) }
            }
        }
    }

    // A wake sequence belongs to exactly one verified login and survives Activity recreation
    // with the existing session holder. The persistent receipt marker is never proof of sign-in.
    @Synchronized fun wakeFor(owner: HkClient): WakeSequence? {
        val bound = current?.takeIf { it === owner && it.isCurrent() } ?: return null
        if (wakeReceiptStore?.isCompleted(WakeScope(wakeEnvironment, bound.scope)) == true) return null
        return bound.wake
    }

    private inner class Bound(override val scope: String) : HkClient {
        val wake = WakeSequence(
            current = ::isCurrent,
            onCompleted = { completeWake(this) },
        )
        override fun isCurrent() = valid(this)

        override fun execute(request: HkRequest): HkResponse {
            if (request.path.substringBefore('?') in setOf(OPTIONS, NONCES, CHALLENGE, SESSIONS, INVITE, RENEW)) {
                throw IOException("Use account flow")
            }
            return exchange(this, request)
        }
    }

    private fun exchange(owner: Bound, request: HkRequest, previous: Grant? = null): HkResponse {
        if (!valid(owner)) throw HkSessionLost()
        var sent: Grant? = null
        val reply = transport.send(request) {
            synchronized(this) {
                if (!valid(owner) || previous != null && material !== previous) throw HkSessionLost()
                if (request.auth == HkAuth.Session) {
                    sent = material
                    sent?.token
                } else null
            }
        }
        val expiredCleanup = synchronized(this) {
            if (!valid(owner)) throw HkSessionLost()
            if (reply.status == 401 && sent === material) {
                detachForAsyncSignOut(markExpired = true)
            } else null
        }
        if (expiredCleanup != null) {
            val (ticket, previousScope) = expiredCleanup
            val runner = ioExecutor
            if (runner != null) runner { clearPersistedForTicket(ticket, previousScope) }
            else clearPersistedForTicket(ticket, previousScope)
        }
        return reply
    }

    fun renew(owner: HkClient): AuthResult = attempt(renewing) {
        val original = synchronized(this) {
            if (owner !== current || !owner.isCurrent()) throw HkSessionLost()
            checkNotNull(material)
        }
        if (original.expires > now().plusSeconds(86400)) return@attempt AuthResult.TOO_EARLY
        val reply = exchange(owner as Bound, accountRequest(RENEW), original)
        if (reply.status == 401) return@attempt AuthResult.EXPIRED
        val renewed = reply.answer(RENEW).grant(now(), original.version)
        require(renewed.subject == original.subject && renewed.issued >= original.issued)
        val saveTicket = synchronized(this) {
            if (material !== original || !owner.isCurrent()) throw HkSessionLost()
            material = renewed
            expires = renewed.expires
            storageGeneration.incrementAndGet()
        }
        val saved = persistIfCurrent(saveTicket, renewed, owner.scope)
        synchronized(this) {
            if (current === owner && storageGeneration.get() == saveTicket) {
                persistedOnDevice = saved
            }
        }
        if (renewed.expires > original.expires) AuthResult.RENEWED else AuthResult.UNCHANGED
    }

    @Synchronized fun begin(): Login {
        check(current == null)
        return Login().also { login = it }
    }

    inner class Login {
        private val gate = AtomicBoolean()
        var methods: List<String> = emptyList()
            private set
        var discoveryFailed: Boolean = false
            private set
        var pending: Challenge? = null
            private set

        private var lastAddress: String? = null
        private var nextCodeAt = Instant.EPOCH
        var attemptsLeft = 0
            private set

        internal val optionsModel: SignInOptionsModel
            get() = resolveSignInOptions(methods, discoveryFailed, readinessConfig())

        fun discardChallenge() = attempt(gate) {
            active()
            pending = null
            attemptsLeft = 0
            AuthResult.READY
        }

        fun close() = synchronized(this@HkSession) {
            if (login === this) login = null
        }

        private fun active() = synchronized(this@HkSession) {
            if (login !== this) throw HkSessionLost()
        }

        private fun call(request: HkRequest): HkResponse {
            active()
            return transport.send(request) { active(); null }.also { active() }
        }

        fun discover() = attempt(gate) {
            pending = null
            methods = emptyList()
            discoveryFailed = false
            val result = try {
                call(accountRequest(OPTIONS))
            } catch (io: IOException) {
                discoveryFailed = true
                throw io
            }
            if (result.status != 404) {
                try {
                    methods = result.answer(OPTIONS).methods()
                } catch (error: RuntimeException) {
                    discoveryFailed = true
                    throw error
                } catch (failure: AuthFailure) {
                    discoveryFailed = true
                    throw failure
                }
            }
            if (methods.isEmpty()) AuthResult.OFF else AuthResult.READY
        }

        fun invite(code: String, consent: Boolean) = attempt(gate) {
            pending = null
            val answer = call(invitation(code, consent)).answer(INVITE)
            val grant = answer.grant(now(), INVITE_VERSION)
            val suffix = if (code.startsWith("D1-")) code.substringAfter("D1-").substringBefore('.') else authSha256(code).take(12)
            require(grant.subject == "m4-synthetic-demo-$suffix")
            install(grant)
        }

        fun password(email: String, password: String) = attempt(gate) {
            input("password" in methods)
            pending = null
            submit("password", "email" to address(email), "password" to passwordInput(password))
        }

        fun challenge(email: String, language: String, setup: Boolean) = attempt(gate) {
            val parsedLocale = cn.go2china.android.i18n.G2CLocale.parseSupportedOrNull(language)
            input((if (setup) "password" else "email") in methods && parsedLocale != null)
            input(pending == null)
            val wireLanguage = requireNotNull(parsedLocale).toLegacyBilingualWire()
            val recipient = address(email)
            if (recipient.equals(lastAddress, true) && now() < nextCodeAt) return@attempt AuthResult.THROTTLED
            val answer = call(accountRequest(CHALLENGE, "email" to recipient, "language" to wireLanguage))
                .answer(CHALLENGE)
            answer.exact("ACCOUNT-email-challenge.1", "challenge_id", "expires_at")
            pending = answer.challenge(if (setup) "password-setup" else "email", now())
            attemptsLeft = 5
            lastAddress = recipient
            nextCodeAt = now().plusSeconds(60)
            AuthResult.CHECK_EMAIL
        }

        fun confirm(code: String, password: String? = null) = attempt(gate) {
            val ticket = pending ?: return@attempt AuthResult.EXPIRED
            if (ticket.expires <= now()) {
                pending = null
                return@attempt AuthResult.EXPIRED
            }
            input(code.matches(Regex("[0-9]{6}")) && (ticket.mode == "password-setup") == (password != null))
            val fields = mutableListOf("challenge_id" to ticket.id, "code" to code)
            if (password != null) fields.add("password" to passwordInput(password))
            pending = null
            try {
                submit(ticket.mode, *fields.toTypedArray())
            } catch (failure: AuthFailure) {
                // Only definitive code/password refusals permit a corrected input on this challenge.
                if (failure.result == AuthResult.DENIED) attemptsLeft--
                if (failure.result == AuthResult.DENIED && attemptsLeft > 0 ||
                    failure.result in setOf(AuthResult.LENGTH, AuthResult.COMMON, AuthResult.EMAIL)) {
                    pending = ticket
                }
                throw failure
            }
        }

        /** Fails closed unless the server listed the provider and an Android adapter is explicitly configured. */
        fun launchConfiguredProvider(provider: SignInProvider): AuthResult {
            if (!provider.isThirdParty) return AuthResult.INPUT
            val availability = optionsModel.availability(provider)
            if (!availability.available) {
                return if (availability.reason == ProviderUnavailableReason.SERVER_DISABLED) AuthResult.OFF
                else AuthResult.UNAVAILABLE
            }
            val adapter = providerAdapters[provider]?.takeIf { it.isConfigured } ?: return AuthResult.UNAVAILABLE
            return this.provider(provider.wireName, adapter::obtainIdToken)
        }

        /** No Android provider configured. Only a registered provider adapter may supply the ID token. */
        fun provider(method: String, obtain: (String) -> String?) = attempt(gate) {
            input(method in providers && method in methods)
            pending = null
            val reply = call(accountRequest(NONCES, "method" to method)).answer(NONCES)
            reply.exact("ACCOUNT-signin-nonce.1", "nonce_id", "nonce", "expires_at")
            val nonce = reply.text("nonce")
            require(nonce.matches(Regex("[A-Za-z0-9_-]{43}")))
            val ticket = reply.challenge(method, now())
            val token = obtain(authSha256(nonce)) ?: return@attempt AuthResult.CANCELLED
            if (ticket.expires <= now()) return@attempt AuthResult.EXPIRED
            input(token.length <= 4096 && token.matches(jwtShape))
            submit(method, "nonce_id" to ticket.id, "nonce" to nonce, "id_token" to token)
        }

        private fun submit(method: String, vararg fields: Pair<String, String>): AuthResult {
            val result = call(accountRequest(SESSIONS, "method" to method, *fields))
            val answer = result.answer(SESSIONS, method)
            if (result.status == 409) {
                pending = answer.challenge("link", now())
                attemptsLeft = 5
                return AuthResult.LINK
            }
            return install(answer.grant(now(), FORMAL_VERSION))
        }

        private fun install(grant: Grant): AuthResult {
            val scope = authSha256("hk/${grant.version}/${grant.subject}")
            val (bound, saveTicket) = synchronized(this@HkSession) {
                active()
                generation.incrementAndGet()
                val ticket = storageGeneration.incrementAndGet()
                login = null
                expired = false
                restoring = false
                restoreFailure = null
                material = grant
                expires = grant.expires
                persistedOnDevice = false
                val next = Bound(scope)
                current = next
                client = next
                next to ticket
            }
            val saved = persistIfCurrent(saveTicket, grant, scope)
            synchronized(this@HkSession) {
                if (current === bound && storageGeneration.get() == saveTicket) {
                    persistedOnDevice = saved
                }
            }
            return AuthResult.SIGNED_IN
        }
    }
}

// The Activity owns the verified in-memory session across configuration changes.
// Optional EncryptedSessionStore and WakeReceiptStore are injected explicitly by the host.
internal class HkSessionHolder : ViewModel() {
    val session = HkSession()
    override fun onCleared() { session.signOut() }
}

@Composable
internal fun rememberHkSession(): HkSession {
    val owner = LocalActivity.current as ComponentActivity
    return remember(owner) { ViewModelProvider(owner)[HkSessionHolder::class.java].session }
}

@Composable
internal fun HkSessionExpiry(session: HkSession, clearPersistedOnDispose: Boolean = true) {
    val client = session.client
    val activity = LocalActivity.current
    DisposableEffect(session, activity, clearPersistedOnDispose) {
        onDispose {
            if (activity?.isChangingConfigurations != true) {
                if (clearPersistedOnDispose) session.signOut() else session.releaseMemory()
            }
        }
    }
    LaunchedEffect(client, session.expires) {
        while (client != null && client.isCurrent()) {
            val until = session.expires ?: break
            delay((until.toEpochMilli() - System.currentTimeMillis()).coerceIn(1L, 60000L))
        }
    }
}
