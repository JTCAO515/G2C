package cn.go2china.android.hk.auth

import androidx.activity.ComponentActivity
import androidx.activity.compose.LocalActivity
import androidx.compose.runtime.*
import androidx.lifecycle.ViewModel
import androidx.lifecycle.ViewModelProvider
import cn.go2china.android.hk.core.*
import cn.go2china.android.journey.text
import java.io.IOException
import java.security.MessageDigest
import java.time.Instant
import java.util.concurrent.atomic.AtomicBoolean
import kotlinx.coroutines.delay

private fun sha256(value: String) = MessageDigest.getInstance("SHA-256")
    .digest(value.toByteArray()).joinToString("") { "%02x".format(it) }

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
    private val now: () -> Instant = Instant::now,
) {
    private var current: Bound? = null
    private var material: Grant? = null
    private var login: Login? = null
    private val renewing = AtomicBoolean()
    var client: HkClient? by mutableStateOf(null)
        private set
    var expires: Instant? by mutableStateOf(null)
        private set
    var expired by mutableStateOf(false)
        private set

    @Synchronized fun signOut() {
        expired = false
        current = null
        material = null
        login = null
        expires = null
        client = null
    }

    @Synchronized private fun valid(owner: Bound): Boolean {
        if (current !== owner) return false
        if (now() < checkNotNull(material).expires) return true
        signOut()
        expired = true
        return false
    }

    // A wake sequence belongs to exactly one verified login and survives Activity recreation
    // with the existing session holder. Nothing is written to disk or used as proof of sign-in.
    @Synchronized fun wakeFor(owner: HkClient): WakeSequence? =
        current?.takeIf { it === owner && it.isCurrent() }?.wake

    private inner class Bound(override val scope: String) : HkClient {
        val wake = WakeSequence(::isCurrent)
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
        synchronized(this) {
            if (!valid(owner)) throw HkSessionLost()
            if (reply.status == 401 && sent === material) {
                signOut()
                expired = true
            }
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
        synchronized(this) {
            if (material !== original || !owner.isCurrent()) throw HkSessionLost()
            material = renewed
            expires = renewed.expires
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
        var pending: Challenge? = null
            private set

        private var lastAddress: String? = null
        private var nextCodeAt = Instant.EPOCH
        var attemptsLeft = 0
            private set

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
            val result = call(accountRequest(OPTIONS))
            if (result.status != 404) methods = result.answer(OPTIONS).methods()
            if (methods.isEmpty()) AuthResult.OFF else AuthResult.READY
        }

        fun invite(code: String, consent: Boolean) = attempt(gate) {
            pending = null
            val answer = call(invitation(code, consent)).answer(INVITE)
            val grant = answer.grant(now(), INVITE_VERSION)
            val suffix = if (code.startsWith("D1-")) code.substringAfter("D1-").substringBefore('.') else sha256(code).take(12)
            require(grant.subject == "m4-synthetic-demo-$suffix")
            install(grant)
        }

        fun password(email: String, password: String) = attempt(gate) {
            input("password" in methods)
            pending = null
            submit("password", "email" to address(email), "password" to passwordInput(password))
        }

        fun challenge(email: String, language: String, setup: Boolean) = attempt(gate) {
            input((if (setup) "password" else "email") in methods && language in setOf("en", "zh"))
            input(pending == null)
            val recipient = address(email)
            if (recipient.equals(lastAddress, true) && now() < nextCodeAt) return@attempt AuthResult.THROTTLED
            val answer = call(accountRequest(CHALLENGE, "email" to recipient, "language" to language))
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

        /** No Android provider configured. Only a registered provider adapter may supply the ID token. */
        fun provider(method: String, obtain: (String) -> String?) = attempt(gate) {
            input(method in providers && method in methods)
            pending = null
            val reply = call(accountRequest(NONCES, "method" to method)).answer(NONCES)
            reply.exact("ACCOUNT-signin-nonce.1", "nonce_id", "nonce", "expires_at")
            val nonce = reply.text("nonce")
            require(nonce.matches(Regex("[A-Za-z0-9_-]{43}")))
            val ticket = reply.challenge(method, now())
            val token = obtain(sha256(nonce)) ?: return@attempt AuthResult.CANCELLED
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
            val scope = sha256("hk/${grant.version}/${grant.subject}")
            synchronized(this@HkSession) {
                active()
                login = null
                expired = false
                material = grant
                expires = grant.expires
                current = Bound(scope)
                client = current
            }
            return AuthResult.SIGNED_IN
        }
    }
}

// The Activity owns the verified in-memory session across configuration changes.
// No SavedStateHandle, bundle, disk token or synthetic identity is used on a new process.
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
internal fun HkSessionExpiry(session: HkSession) {
    val client = session.client
    val activity = LocalActivity.current
    DisposableEffect(session, activity) {
        onDispose { if (activity?.isChangingConfigurations != true) session.signOut() }
    }
    LaunchedEffect(client, session.expires) {
        while (client != null && client.isCurrent()) {
            val until = session.expires ?: break
            delay((until.toEpochMilli() - System.currentTimeMillis()).coerceIn(1L, 60000L))
        }
    }
}
