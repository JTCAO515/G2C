package cn.go2china.android.hk.auth

import cn.go2china.android.hk.core.*
import cn.go2china.android.journey.response
import cn.go2china.android.journey.text
import java.io.IOException
import java.time.Instant
import java.util.Base64
import org.junit.Assert.*
import org.junit.Test

class HkSessionTest {
    private var now = Instant.parse("2026-10-10T12:00:00Z")
    private val id = "x".repeat(22)
    private val nonce = "N".repeat(43)
    private val trace = "00000000-0000-4000-8000-000000000000"
    private val email = "sample@example.invalid"
    private val subject = "m4-synthetic-demo-aaaaaaaaaaaa"
    private val other = "m4-synthetic-demo-bbbbbbbbbbbb"
    private val options = """["apple","google","email","password"]"""
    private val requests = mutableListOf<HkRequest>()
    private var before: () -> Unit = {}
    private var reply: (HkRequest) -> HkResponse = { error("Unexpected exchange") }
    private val session = HkSession(HkTransport { request, authorize ->
        request.validate()
        before()
        assertEquals(request.auth == HkAuth.Session, authorize() != null)
        requests.add(request)
        reply(request)
    }) { now }

    private fun json(body: String, status: Int = 200, headers: Map<String, String> = emptyMap()) =
        HkResponse(status, body.toByteArray(), mapOf("Content-Type" to "application/json", "X-Request-ID" to trace) + headers)

    private fun errorReply(status: Int, code: String, extra: String = ""): HkResponse {
        val outcome = if (status == 503) "unknown" else "failed"
        val cat = if (status == 503) "dependency" else "access"
        return json("""{"request_id":"$trace","error":{"code":"$code","outcome":"$outcome","category":"$cat","recovery":"do_not_retry","message_en":"e","message_zh":"z"}$extra}""",
            status, if (status == 503) mapOf("Retry-After" to "900") else emptyMap())
    }

    // Shape-only grant, deliberately unsigned. The test endpoint never opens a socket.
    private fun grant(
        owner: String = subject, sub: String = owner, issuer: String = "https://local.g2c.invalid",
        aud: String = "g2c-local", ttl: Long = 3600, exp: Long = now.epochSecond + ttl,
        alg: String = "RS256", kid: String = "local-dev", version: String = "ACCOUNT-session.1", extra: String = "",
    ): HkResponse {
        fun part(raw: String) = Base64.getUrlEncoder().withoutPadding().encodeToString(raw.toByteArray())
        val head = part("""{"alg":"$alg","kid":"$kid"}""")
        val claims = part("""{"iss":"$issuer","aud":"$aud","sub":"$sub","iat":${now.epochSecond},"nbf":${now.epochSecond},"exp":$exp}""")
        return json("""{"version":"$version","access_token":"$head.$claims.unsigned","subject":"$owner","expires_at":"${now.plusSeconds(ttl)}"$extra}""")
    }

    private fun methods(names: String = options) =
        json("""{"version":"ACCOUNT-signin-options.1","methods":$names}""")

    private fun challenge(status: Int = 202, ttl: Long = 600) =
        json("""{"version":"ACCOUNT-email-challenge.1","challenge_id":"$id","expires_at":"${now.plusSeconds(ttl)}"}""", status)

    private fun begin(names: String = options): HkSession.Login {
        val login = session.begin()
        reply = { methods(names) }
        assertEquals(AuthResult.READY, login.discover())
        return login
    }

    private fun signIn(owner: String = subject, ttl: Long = 3600): HkClient {
        val login = begin()
        reply = { grant(owner, ttl = ttl) }
        assertEquals(AuthResult.SIGNED_IN, login.password(email, "sample"))
        return checkNotNull(session.client)
    }

    private fun HkRequest.json() = response(checkNotNull(body))

    @Test fun invitationNeedsUserConsentAndCannotChangeSessionType() {
        val login = session.begin()
        val code = "D1-" + "a".repeat(12) + "." + "b".repeat(22)
        assertEquals(AuthResult.INPUT, login.invite(code, false))
        assertEquals(AuthResult.INPUT, login.invite("invalid", true))
        assertTrue(requests.isEmpty())
        reply = { errorReply(401, "DEMO_INVITE_DENIED") }
        assertEquals(AuthResult.INVITE_DENIED, login.invite(code, true))
        assertEquals(INVITE, requests.single().path)
        assertEquals(setOf("version", "invite_code", "consent"), requests.single().json().keySet())
        assertTrue(requests.single().json()["consent"].asBoolean)
        reply = { grant() }
        assertEquals(AuthResult.UNKNOWN, login.invite(code, true))
        assertNull(session.client)
        reply = { grant(owner = other, version = INVITE_VERSION) }
        assertEquals(AuthResult.UNKNOWN, login.invite(code, true))
        assertNull(session.client)
        reply = { grant(version = INVITE_VERSION) }
        assertEquals(AuthResult.SIGNED_IN, login.invite(code, true))
        val client = session.client!!
        reply = { grant() }
        assertEquals(AuthResult.UNKNOWN, session.renew(client))
        reply = { grant(version = INVITE_VERSION) }
        assertEquals(AuthResult.UNCHANGED, session.renew(client))
        reply = { grant(version = INVITE_VERSION, ttl = 8000) }
        assertEquals(AuthResult.RENEWED, session.renew(client))
        session.signOut()
        assertNotEquals(client.scope, signIn().scope)
    }

    @Test fun strictDiscoveryDisablesStaleMethods() {
        val login = begin()
        assertEquals("GET", requests.single().method)
        assertEquals(OPTIONS, requests.single().path)
        assertEquals(listOf("apple", "google", "email", "password"), login.methods)
        for (bad in listOf(methods("""["password","email"]"""), methods("""["sms"]"""),
            methods("""["email","email"]"""), methods("[1]"), methods("null"),
            json("""{"version":"ACCOUNT-signin-options.1","methods":[],"methods":[]}"""),
            json("""{"version":"ACCOUNT-signin-options.1","methods":[],"other":true}"""),
            HkResponse(200, methods().body), json("{}", 302))) {
            reply = { bad }
            assertEquals(AuthResult.UNKNOWN, login.discover())
            assertTrue(login.methods.isEmpty())
            assertEquals(AuthResult.INPUT, login.password(email, "sample"))
        }
        reply = { HkResponse(404, byteArrayOf()) }
        assertEquals(AuthResult.OFF, login.discover())
        assertNull(session.client)
    }

    @Test fun passwordOnlyGatesCodeAndPreservesTypedBytes() {
        val login = begin("""["password"]""")
        assertEquals(AuthResult.INPUT, login.challenge(email, "en", false))
        assertEquals(AuthResult.INPUT, login.password("a@b", "x"))
        assertEquals(AuthResult.INPUT, login.password(email, "x".repeat(257)))
        assertEquals(AuthResult.INPUT, login.password(email, "\uD800"))
        assertEquals(1, requests.size)
        val typed = "  Ｂ🔤 ".repeat(20)
        reply = { grant() }
        assertEquals(AuthResult.SIGNED_IN, login.password(" $email ", typed))
        val req = requests.last()
        assertEquals(SESSIONS, req.path)
        assertEquals("POST", req.method)
        assertEquals("application/json", req.contentType)
        assertEquals(8192, req.maxRequestBytes)
        assertEquals(setOf("version", "method", "email", "password"), req.json().keySet())
        assertTrue(req.json().text("password") == typed && req.json().text("email") == email)
        assertFalse(req.toString().contains(typed))
        assertFalse(session.client!!.scope.contains(subject))
        assertEquals(AuthResult.EXPIRED, login.password(email, typed))
        assertEquals(2, requests.size)
    }

    @Test fun emailChallengeRequires202CorrectMethodAndUnusedCode() {
        val login = begin("""["email"]""")
        assertEquals(AuthResult.INPUT, login.challenge(email, "zh", true))
        assertEquals(AuthResult.INPUT, login.challenge(email, "xx", false))
        reply = { challenge(200) }
        assertEquals(AuthResult.UNKNOWN, login.challenge(email, "zh", false))
        reply = { challenge(ttl = 601) }
        assertEquals(AuthResult.UNKNOWN, login.challenge(email, "zh", false))
        reply = { challenge() }
        assertEquals(AuthResult.CHECK_EMAIL, login.challenge(email, "zh", false))
        assertEquals(CHALLENGE, requests.last().path)
        assertEquals("zh", requests.last().json().text("language"))
        assertEquals(AuthResult.INPUT, login.confirm("12345"))
        assertEquals(AuthResult.INPUT, login.confirm("000000", "x"))
        reply = { grant() }
        assertEquals(AuthResult.SIGNED_IN, login.confirm("000000"))
        assertEquals("email", requests.last().json().text("method"))
        assertTrue(requests.last().json().text("challenge_id") == id)
        assertEquals(AuthResult.EXPIRED, login.confirm("000000"))
        assertEquals(1, requests.count { it.path == SESSIONS })
    }

    @Test fun emailChallengeMapsAll8LocalesToLegacyBilingualWire() {
        val cases = listOf(
            "en" to "en",
            "zh" to "zh",
            "ja" to "en",
            "ko" to "en",
            "fr" to "en",
            "es" to "en",
            "ru" to "en",
            "de" to "en",
            "zh-Hans-CN" to "zh",
            "fr-FR" to "en",
        )
        for ((index, pair) in cases.withIndex()) {
            val (localeCode, expectedWire) = pair
            val login = begin("""["email"]""")
            reply = { challenge() }
            val result = login.challenge("traveler$index@example.com", localeCode, false)
            assertEquals("Locale $localeCode must not block sign-in challenge", AuthResult.CHECK_EMAIL, result)
            assertEquals("Unexpected wire language for $localeCode", expectedWire, requests.last().json().text("language"))
            login.discardChallenge()
        }
    }

    @Test fun resetAllowsRuleCorrectionsButNeverReplaysAnUnknownWrite() {
        val login = begin("""["password"]""")
        reply = { challenge() }
        assertEquals(AuthResult.CHECK_EMAIL, login.challenge(email, "en", true))
        for ((rule, expected) in mapOf("common" to AuthResult.COMMON, "length" to AuthResult.LENGTH, "email" to AuthResult.EMAIL)) {
            reply = { errorReply(400, "ACCOUNT_PASSWORD_REJECTED", ""","password_rule":"$rule"""") }
            assertEquals(expected, login.confirm("000000", "example"))
            assertEquals("password-setup", requests.last().json().text("method"))
            assertFalse(requests.last().json().has("email"))
        }
        reply = { throw IOException() }
        assertEquals(AuthResult.UNKNOWN, login.confirm("000000", "example"))
        val count = requests.size
        assertEquals(AuthResult.EXPIRED, login.confirm("000000", "example"))
        assertEquals(count, requests.size)
        assertNull(session.client)
    }

    @Test fun expiredTicketNeverDispatchesAndSetupCanSucceed() {
        val login = begin()
        reply = { challenge() }
        login.challenge(email, "en", true)
        now = now.plusSeconds(600)
        assertEquals(AuthResult.EXPIRED, login.confirm("000000", "example"))
        assertEquals(2, requests.size)
        login.challenge(email, "en", true)
        reply = { grant() }
        assertEquals(AuthResult.SIGNED_IN, login.confirm("000000", "example"))
    }

    @Test fun refusalCodesAreBoundToStatusAndTrace() {
        val login = begin()
        for ((res, result) in listOf(
            errorReply(401, "ACCOUNT_SIGNIN_DENIED") to AuthResult.DENIED,
            errorReply(403, "ACCOUNT_SIGNIN_NOT_OPEN") to AuthResult.CLOSED,
            errorReply(503, "ACCOUNT_SIGNIN_UNAVAILABLE") to AuthResult.THROTTLED,
            errorReply(401, "ACCOUNT_SIGNIN_NOT_OPEN") to AuthResult.UNKNOWN,
            json(errorReply(401, "ACCOUNT_SIGNIN_DENIED").body.decodeToString(), 401,
                mapOf("X-Request-ID" to "different")) to AuthResult.UNKNOWN,
            errorReply(409, "ACCOUNT_LINK_REQUIRED") to AuthResult.UNKNOWN,
            HkResponse(503, byteArrayOf()) to AuthResult.UNKNOWN
        )) {
            reply = { res }
            assertEquals(result, login.password(email, "example"))
            assertNull(session.client)
        }
    }

    @Test fun providerUsesNonceHashAndLinkRequiresSeparateConfirmation() {
        for (provider in providers) {
            val login = begin()
            reply = {
                if (it.path == NONCES) json("""{"version":"ACCOUNT-signin-nonce.1","nonce_id":"$id","nonce":"$nonce","expires_at":"${now.plusSeconds(300)}"}""")
                else errorReply(409, "ACCOUNT_LINK_REQUIRED", ""","challenge_id":"$id","expires_at":"${now.plusSeconds(300)}"""")
            }
            assertEquals(AuthResult.LINK, login.provider(provider) { hash ->
                assertTrue(hash.matches(Regex("[0-9a-f]{64}")))
                "a.b.c"
            })
            assertEquals(provider, requests.last().json().text("method"))
            assertTrue(requests.last().json().text("nonce") == nonce)
            assertNull(session.client)
            reply = { grant() }
            assertEquals(AuthResult.SIGNED_IN, login.confirm("000000"))
            assertEquals("link", requests.last().json().text("method"))
            session.signOut()
        }
    }

    @Test fun providerCancellationAndStaleCallbacksNeverExchangeToken() {
        val login = begin()
        reply = { json("""{"version":"ACCOUNT-signin-nonce.1","nonce_id":"$id","nonce":"$nonce","expires_at":"${now.plusSeconds(120)}"}""") }
        assertEquals(AuthResult.CANCELLED, login.provider("google") { null })
        assertEquals(AuthResult.EXPIRED, login.provider("google") { now = now.plusSeconds(120); "a.b.c" })
        assertEquals(AuthResult.EXPIRED, login.provider("apple") { login.close(); "a.b.c" })
        assertTrue(requests.none { it.path == SESSIONS })
    }

    @Test fun malformedOrInconsistentGrantNeverCreatesClient() {
        val login = begin()
        for (bad in listOf(grant(sub = other), grant(issuer = "other"), grant(aud = "other"),
            grant(owner = "anon"), grant(ttl = 0), grant(ttl = 604801), grant(exp = now.epochSecond + 50),
            grant(alg = "none"), grant(kid = "wrong"), grant(version = "DEMO-invite-session.2"), grant(extra = ""","extra":null"""),
            grant(extra = ""","subject":"$subject""""), json( "{}", 200), HkResponse(200, byteArrayOf(-1)))) {
            reply = { bad }
            assertEquals(AuthResult.UNKNOWN, login.password(email, "sample"))
            assertNull(session.client)
        }
    }

    @Test fun busyAndSignOutDuringLoginBlockDoubleDispatchAndResurrection() {
        val login = begin()
        reply = {
            assertEquals(AuthResult.BUSY, login.password(email, "sample"))
            session.signOut()
            grant()
        }
        assertEquals(AuthResult.EXPIRED, login.password(email, "sample"))
        assertEquals(2, requests.size)
        assertNull(session.client)
    }

    @Test fun switchDuringDispatchAndLate401CannotAffectNextLogin() {
        val request = HkRequest("GET", "/v1/journey")
        val first = signIn()
        before = { session.signOut() }
        assertThrows(HkSessionLost::class.java) { first.execute(request) }
        before = {}
        val second = signIn()
        assertNotSame(first, second)
        assertEquals(first.scope, second.scope)
        reply = {
            session.signOut()
            signIn(other)
            HkResponse(401, byteArrayOf())
        }
        assertThrows(HkSessionLost::class.java) { second.execute(request) }
        val third = session.client!!
        assertNotEquals(second.scope, third.scope)
        assertThrows(HkSessionLost::class.java) { second.execute(request) }
        assertTrue(third.isCurrent())
    }

    @Test fun authenticated401InvalidatesButCapabilityAndFeatureDenialDoNot() {
        val client = signIn()
        reply = { HkResponse(401, byteArrayOf()) }
        assertEquals(401, client.execute(HkRequest("GET", "/v1/account-cleanup-operations/op", auth = HkAuth.Cleanup("test"))).status)
        reply = { HkResponse(403, byteArrayOf()) }
        assertEquals(403, client.execute(HkRequest("GET", "/v1/journey")).status)
        assertTrue(client.isCurrent())
        reply = { HkResponse(401, byteArrayOf()) }
        assertEquals(401, client.execute(HkRequest("GET", "/v1/journey")).status)
        assertFalse(client.isCurrent())
        assertNull(session.client)
    }

    @Test fun renewalRequiresSameAccountAndPreservesClientWithoutBusinessReplay() {
        val original = signIn(ttl = 87000)
        assertEquals(AuthResult.TOO_EARLY, session.renew(original))
        now = now.plusSeconds(600)
        reply = { grant(other) }
        assertEquals(AuthResult.UNKNOWN, session.renew(original))
        assertTrue(original.isCurrent())
        reply = { grant(ttl = 604800) }
        assertEquals(AuthResult.RENEWED, session.renew(original))
        assertSame(original, session.client)
        assertEquals(now.plusSeconds(604800), session.expires)
        assertEquals(listOf(OPTIONS, SESSIONS, RENEW, RENEW), requests.map { it.path })
        assertEquals("DEMO-session-renewal.1", requests.last().json().text("version"))
        now = now.plusSeconds(604800)
        assertFalse(original.isCurrent())
        assertEquals(AuthResult.EXPIRED, session.renew(original))
        assertNull(session.client)
    }

    @Test fun lateUnauthorizedFromPreviousGrantCannotEndRenewedSession() {
        val owner = signIn()
        reply = {
            reply = { grant(ttl = 604800) }
            assertEquals(AuthResult.RENEWED, session.renew(owner))
            HkResponse(401, byteArrayOf())
        }
        assertEquals(401, owner.execute(HkRequest("GET", "/v1/journey")).status)
        assertTrue(owner.isCurrent())
        assertEquals(now.plusSeconds(604800), session.expires)
    }

    @Test fun lostOrRejectedRenewalDoesNotReplayOrRevive() {
        val owner = signIn()
        reply = { throw IOException() }
        assertEquals(AuthResult.UNKNOWN, session.renew(owner))
        assertTrue(owner.isCurrent())
        reply = { HkResponse(401, byteArrayOf()) }
        assertEquals(AuthResult.EXPIRED, session.renew(owner))
        assertFalse(owner.isCurrent())
        val next = signIn()
        reply = { session.signOut(); grant() }
        assertEquals(AuthResult.EXPIRED, session.renew(next))
        assertNull(session.client)
        assertEquals(3, requests.count { it.path == RENEW })
    }
    @Test fun correctedCodesAreLimitedAndExpiredAttemptsNeverDispatchAgain() {
        val login = begin()
        reply = { challenge() }
        assertEquals(AuthResult.CHECK_EMAIL, login.challenge(email, "en", false))
        reply = { errorReply(401, "ACCOUNT_SIGNIN_DENIED") }
        repeat(5) { attempt ->
            assertEquals(AuthResult.DENIED, login.confirm("000000"))
            assertEquals(4 - attempt, login.attemptsLeft)
        }
        assertNull(login.pending)
        assertEquals(AuthResult.EXPIRED, login.confirm("000000"))
        assertEquals(5, requests.count { it.path == SESSIONS })
    }

    @Test fun backDropsChallengeAndResendWaitAlsoAppliesAfterBack() {
        val login = begin()
        reply = { challenge() }
        assertEquals(AuthResult.CHECK_EMAIL, login.challenge(email, "zh", true))
        assertEquals(AuthResult.READY, login.discardChallenge())
        assertEquals(AuthResult.EXPIRED, login.confirm("000000", "example"))
        assertEquals(AuthResult.THROTTLED, login.challenge(email.uppercase(), "zh", false))
        assertEquals(1, requests.count { it.path == CHALLENGE })
        now = now.plusSeconds(60)
        assertEquals(AuthResult.CHECK_EMAIL, login.challenge(email, "zh", false))
        assertEquals(2, requests.count { it.path == CHALLENGE })
        assertTrue(requests.none { it.path == SESSIONS })
    }

    @Test fun expiredSessionNoticeDoesNotLeakIntoNewLoginOrExplicitExit() {
        val old = signIn()
        now = now.plusSeconds(3600)
        assertFalse(old.isCurrent())
        assertTrue(session.expired)
        val next = signIn(other)
        assertFalse(session.expired)
        reply = { HkResponse(401, byteArrayOf()) }
        next.execute(HkRequest("GET", "/v1/journey"))
        assertTrue(session.expired)
        signIn()
        session.signOut()
        assertFalse(session.expired)
        assertNull(session.client)
    }
    @Test fun wakeIsBoundToTheVerifiedClientAndCannotOutliveIt() {
        val first = signIn()
        val sequence = checkNotNull(session.wakeFor(first))
        val count = requests.size
        sequence.advance(sequence.turn)
        sequence.dot(sequence.turn, Eye.LEFT)
        assertSame(sequence, session.wakeFor(first))
        val pending = sequence.turn
        now = now.plusSeconds(3600)
        sequence.dot(pending, Eye.RIGHT)
        assertSame(pending, sequence.turn)
        assertNull(session.wakeFor(first))
        assertNull(session.client)
        assertEquals(count, requests.size)
        val replacement = signIn()
        assertEquals(first.scope, replacement.scope)
        assertNull(session.wakeFor(first))
        assertEquals(WakeStep.ARRIVING, session.wakeFor(replacement)?.turn?.step)
        sequence.skip(pending)
        assertSame(pending, sequence.turn)
    }

    @Test fun renewalPreservesWakeAndOldCallbacksCannotCompleteForAnotherAccount() {
        val first = signIn()
        val sequence = checkNotNull(session.wakeFor(first))
        sequence.advance(sequence.turn, reduced = true)
        reply = { grant(ttl = 604800) }
        assertEquals(AuthResult.RENEWED, session.renew(first))
        assertSame(sequence, session.wakeFor(first))
        session.signOut()
        val next = signIn(other)
        sequence.advance(sequence.turn)
        assertEquals(WakeStep.GREET, sequence.turn.step)
        assertEquals(WakeStep.ARRIVING, session.wakeFor(next)?.turn?.step)
    }

    private class TestBlobs : AtomicBlobStore {
        var bytes: ByteArray? = null
        override fun read(): ByteArray? = bytes?.copyOf()
        override fun writeAtomically(bytes: ByteArray) { this.bytes = bytes.copyOf() }
        override fun clear() { bytes = null }
    }

    private class TestKeys : SessionCipherKeyProvider {
        private val secret = javax.crypto.KeyGenerator.getInstance("AES").apply { init(256) }.generateKey()
        override fun getOrCreateKey() = secret
        override fun getExistingKey() = secret
        override fun deleteKey() = Unit
    }

    @Test fun unconfiguredProviderNeverCallsNonceEndpointAndReturnsUnavailableOrOff() {
        val login = begin("""["apple","google","email"]""")
        val beforeCount = requests.size
        assertEquals(AuthResult.UNAVAILABLE, login.launchConfiguredProvider(SignInProvider.GOOGLE))
        assertEquals(AuthResult.UNAVAILABLE, login.launchConfiguredProvider(SignInProvider.APPLE))
        assertEquals(beforeCount, requests.size)
        assertEquals(AuthResult.INPUT, login.launchConfiguredProvider(SignInProvider.EMAIL))
        reply = { methods("""["email"]""") }
        assertEquals(AuthResult.READY, login.discover())
        assertEquals(AuthResult.OFF, login.launchConfiguredProvider(SignInProvider.GOOGLE))
    }

    @Test fun configuredProviderAdapterCancelsAndCompletesWithNonceHash() {
        var token: String? = null
        val adapter = object : SignInProviderAdapter {
            override val provider = SignInProvider.GOOGLE
            override val isConfigured = true
            override fun obtainIdToken(nonceSha256: String): String? {
                assertTrue(nonceSha256.matches(Regex("[0-9a-f]{64}")))
                return token
            }
        }
        val gatedSession = HkSession(
            transport = HkTransport { request, _ -> reply(request) },
            providerAdapters = mapOf(SignInProvider.GOOGLE to adapter),
            now = { now },
        )
        val login = gatedSession.begin()
        reply = { methods("""["google","email"]""") }
        assertEquals(AuthResult.READY, login.discover())
        reply = {
            if (it.path == NONCES) json("""{"version":"ACCOUNT-signin-nonce.1","nonce_id":"$id","nonce":"$nonce","expires_at":"${now.plusSeconds(300)}"}""")
            else grant()
        }
        assertEquals(AuthResult.CANCELLED, login.launchConfiguredProvider(SignInProvider.GOOGLE))
        assertNull(gatedSession.client)
        token = "a.b.c"
        assertEquals(AuthResult.SIGNED_IN, login.launchConfiguredProvider(SignInProvider.GOOGLE))
        assertNotNull(gatedSession.client)
    }

    @Test fun persistentSessionRestoresAcrossMemoryReleaseAndSkipsRepeatWake() {
        val blobs = TestBlobs()
        val store = EncryptedSessionStore(blobs, TestKeys(), { now })
        val wakeStorage = InMemoryWakeReceiptStorage()
        val wakeStore = WakeReceiptStore(wakeStorage)

        val firstSession = HkSession(HkTransport { req, _ -> reply(req) }, store, wakeStore, "hk", now = { now })
        val login = firstSession.begin()
        reply = { methods() }
        assertEquals(AuthResult.READY, login.discover())
        reply = { grant(ttl = 3600) }
        assertEquals(AuthResult.SIGNED_IN, login.password(email, "sample"))
        val firstClient = checkNotNull(firstSession.client)
        assertNotNull(firstSession.wakeFor(firstClient))
        assertTrue(firstSession.completeWake(firstClient))
        assertNull(firstSession.wakeFor(firstClient))
        assertTrue(firstSession.isWakeCompleted(firstClient))

        // Simulate process exit without signing out: memory released, encrypted credential kept.
        firstSession.releaseMemory()
        assertNotNull(blobs.bytes)

        val coldStart = HkSession(HkTransport { req, _ -> reply(req) }, store, wakeStore, "hk", now = { now })
        assertTrue(coldStart.restoreFromStore() is SessionRestoreResult.Restored)
        val restoredClient = checkNotNull(coldStart.client)
        assertEquals(firstClient.scope, restoredClient.scope)
        assertTrue(coldStart.isWakeCompleted(restoredClient))
        assertNull(coldStart.wakeFor(restoredClient))
    }

    @Test fun corruptOrExpiredRestoreFailsClosedAndClearsStore() {
        val blobs = TestBlobs()
        val store = EncryptedSessionStore(blobs, TestKeys(), { now })
        blobs.bytes = byteArrayOf(0, 1, 2, 3, 4)
        val s1 = HkSession(HkTransport { req, _ -> reply(req) }, store, now = { now })
        assertEquals(SessionRestoreResult.FailureReason.CORRUPT_ENVELOPE,
            (s1.restoreFromStore() as SessionRestoreResult.Failed).reason)
        assertNull(s1.client)
        assertNull(blobs.bytes)
        assertEquals(SessionRestoreResult.FailureReason.CORRUPT_ENVELOPE, s1.restoreFailure)

        val s2 = HkSession(HkTransport { req, _ -> reply(req) }, store, now = { now })
        val login = s2.begin()
        reply = { methods() }
        login.discover()
        reply = { grant(ttl = 60) }
        login.password(email, "sample")
        s2.releaseMemory()
        now = now.plusSeconds(60)
        val s3 = HkSession(HkTransport { req, _ -> reply(req) }, store, now = { now })
        assertEquals(SessionRestoreResult.FailureReason.EXPIRED,
            (s3.restoreFromStore() as SessionRestoreResult.Failed).reason)
        assertNull(s3.client)
        assertNull(blobs.bytes)
        assertTrue(s3.expired)
    }

    @Test fun lateRestoreResultFromOlderGenerationIsDiscarded() {
        val blobs = TestBlobs()
        val store = EncryptedSessionStore(blobs, TestKeys(), { now })
        val s = HkSession(HkTransport { req, _ -> reply(req) }, store, now = { now })
        val ticket = checkNotNull(s.beginRestore())
        assertTrue(s.restoring)
        // Supersede the restore attempt with a signOut/new login generation.
        s.signOut()
        val stale = SessionRestoreResult.Restored(
            Grant(FORMAL_VERSION, subject, "a.b.c", now.plusSeconds(3600), now.epochSecond),
            authSha256("hk/$FORMAL_VERSION/$subject"),
        )
        assertFalse(s.completeRestore(ticket, stale))
        assertNull(s.client)
        assertFalse(s.restoring)
    }

    @Test fun signOutAnd401ErasePersistedCredentialAndWakeReceipt() {
        val blobs = TestBlobs()
        val store = EncryptedSessionStore(blobs, TestKeys(), { now })
        val wakeStore = WakeReceiptStore(InMemoryWakeReceiptStorage())
        val s = HkSession(HkTransport { req, authorize -> authorize(); reply(req) }, store, wakeStore, "hk", now = { now })
        val login = s.begin()
        reply = { methods() }
        login.discover()
        reply = { grant(ttl = 3600) }
        login.password(email, "sample")
        val c1 = checkNotNull(s.client)
        val wakeScope = WakeScope("hk", c1.scope)
        assertTrue(s.completeWake(c1))
        assertNotNull(blobs.bytes)
        assertTrue(wakeStore.isCompleted(wakeScope))

        s.signOut()
        assertNull(blobs.bytes)
        wakeStore.requireAbsent(wakeScope)

        val l2 = s.begin()
        reply = { methods() }
        l2.discover()
        reply = { grant(owner = other, ttl = 3600) }
        l2.password(email, "sample")
        val c2 = checkNotNull(s.client)
        val wakeScope2 = WakeScope("hk", c2.scope)
        assertTrue(s.completeWake(c2))
        reply = { HkResponse(401, byteArrayOf()) }
        c2.execute(HkRequest("GET", "/v1/journey"))
        assertNull(s.client)
        assertNull(blobs.bytes)
        wakeStore.requireAbsent(wakeScope2)
        assertTrue(s.expired)
    }

    @Test fun wakeReceiptCannotAuthenticateOrBypassSignIn() {
        val wakeStore = WakeReceiptStore(InMemoryWakeReceiptStorage())
        val scope = authSha256("hk/$FORMAL_VERSION/$subject")
        assertTrue(wakeStore.complete(WakeScope("hk", scope)) { true })
        val s = HkSession(HkTransport { req, _ -> reply(req) }, wakeReceiptStore = wakeStore, now = { now })
        assertNull(s.client)
        assertEquals(SessionRestoreResult.Empty, s.restoreFromStore(scope))
        assertNull(s.client)
    }

    @Test fun discoveryFailureMarksOptionsModelUnavailableWithInviteFallback() {
        val login = session.begin()
        reply = { throw IOException("offline") }
        assertEquals(AuthResult.UNKNOWN, login.discover())
        assertTrue(login.discoveryFailed)
        assertEquals(listOf(SignInProvider.INVITE), login.optionsModel.availableProviders)
        assertEquals(ProviderUnavailableReason.DISCOVERY_UNAVAILABLE,
            login.optionsModel.availability(SignInProvider.EMAIL).reason)
    }

    @Test fun persistedOnDeviceReflectsSaveResultAndClearsFailClosedOnFailure() {
        class ToggleBlobs : AtomicBlobStore {
            var bytes: ByteArray? = null
            var failWrite = false
            override fun read(): ByteArray? = bytes?.copyOf()
            override fun writeAtomically(bytes: ByteArray) {
                if (failWrite) throw IOException("Disk full")
                this.bytes = bytes.copyOf()
            }
            override fun clear() { bytes = null }
        }
        val blobs = ToggleBlobs()
        val store = EncryptedSessionStore(blobs, TestKeys(), { now })
        val s = HkSession(HkTransport { req, authorize -> authorize(); reply(req) }, store, now = { now })
        assertTrue(s.hasPersistentStore)
        assertFalse(s.persistedOnDevice)

        blobs.failWrite = true
        val l1 = s.begin()
        reply = { methods() }
        assertEquals(AuthResult.READY, l1.discover())
        reply = { grant(ttl = 3600) }
        assertEquals(AuthResult.SIGNED_IN, l1.password(email, "sample"))
        assertNotNull(s.client)
        assertFalse(s.persistedOnDevice)
        assertNull(blobs.bytes)
        s.signOut()

        blobs.failWrite = false
        val l2 = s.begin()
        reply = { methods() }
        assertEquals(AuthResult.READY, l2.discover())
        reply = { grant(ttl = 3600) }
        assertEquals(AuthResult.SIGNED_IN, l2.password(email, "sample"))
        val c2 = checkNotNull(s.client)
        assertTrue(s.persistedOnDevice)
        assertNotNull(blobs.bytes)

        blobs.failWrite = true
        reply = { grant(ttl = 7200) }
        assertEquals(AuthResult.RENEWED, s.renew(c2))
        assertFalse(s.persistedOnDevice)
        assertNull(blobs.bytes)
        s.signOut()
        assertFalse(s.persistedOnDevice)
    }

    @Test fun asyncIoExecutorOffloadsCleanupAndPreservesNewerLoginCredential() {
        val blobs = TestBlobs()
        val store = EncryptedSessionStore(blobs, TestKeys(), { now })
        val wakeStore = WakeReceiptStore(InMemoryWakeReceiptStorage())
        val queued = ArrayDeque<() -> Unit>()
        val s = HkSession(HkTransport { req, _ -> reply(req) }, store, wakeStore, "hk", now = { now })
        s.ioExecutor = { queued.addLast(it) }

        val l1 = s.begin()
        reply = { methods() }
        l1.discover()
        reply = { grant(owner = subject, ttl = 3600) }
        assertEquals(AuthResult.SIGNED_IN, l1.password(email, "sample"))
        val c1 = checkNotNull(s.client)
        val wake1 = WakeScope("hk", c1.scope)
        assertTrue(s.completeWake(c1))
        assertEquals(1, queued.size)
        queued.removeFirst().invoke()
        assertTrue(wakeStore.isCompleted(wake1))
        assertNotNull(blobs.bytes)

        // Sign out detaches memory synchronously and defers disk clear to ioExecutor.
        s.signOut()
        assertNull(s.client)
        assertNotNull(blobs.bytes)
        assertEquals(1, queued.size)
        queued.removeFirst().invoke()
        assertNull(blobs.bytes)
        wakeStore.requireAbsent(wake1)

        // Stale async cleanup must not erase a newer login saved before the cleanup executes.
        val l2 = s.begin()
        reply = { methods() }
        l2.discover()
        reply = { grant(owner = subject, ttl = 3600) }
        l2.password(email, "sample")
        assertNotNull(blobs.bytes)
        s.signOut()
        val staleCleanup = queued.removeFirst()

        val l3 = s.begin()
        reply = { methods() }
        l3.discover()
        reply = { grant(owner = other, ttl = 3600) }
        l3.password(email, "sample")
        val savedForNewAccount = checkNotNull(blobs.bytes).copyOf()
        staleCleanup.invoke()
        assertArrayEquals(savedForNewAccount, blobs.bytes)
    }
}
