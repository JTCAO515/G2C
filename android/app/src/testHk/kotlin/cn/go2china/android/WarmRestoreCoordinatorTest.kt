package cn.go2china.android

import cn.go2china.android.hk.auth.AtomicBlobStore
import cn.go2china.android.hk.auth.AuthResult
import cn.go2china.android.hk.auth.EncryptedSessionStore
import cn.go2china.android.hk.auth.FORMAL_VERSION
import cn.go2china.android.hk.auth.Grant
import cn.go2china.android.hk.auth.HkSession
import cn.go2china.android.hk.auth.InMemoryWakeReceiptStorage
import cn.go2china.android.hk.auth.OPTIONS
import cn.go2china.android.hk.auth.SessionCipherKeyProvider
import cn.go2china.android.hk.auth.SessionRestoreResult
import cn.go2china.android.hk.auth.WakeReceiptStore
import cn.go2china.android.hk.auth.authSha256
import cn.go2china.android.hk.core.HkResponse
import cn.go2china.android.hk.core.HkTransport
import java.time.Instant
import java.util.Base64
import javax.crypto.KeyGenerator
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

class WarmRestoreCoordinatorTest {
    private var now = Instant.parse("2026-12-24T01:00:00Z")
    private val trace = "00000000-0000-4000-8000-000000000000"
    private val subject = "m4-synthetic-demo-aaaaaaaaaaaa"
    private val email = "sample@example.invalid"

    private class MemoryBlobs : AtomicBlobStore {
        var bytes: ByteArray? = null
        override fun read(): ByteArray? = bytes?.copyOf()
        override fun writeAtomically(bytes: ByteArray) { this.bytes = bytes.copyOf() }
        override fun clear() { bytes = null }
    }

    private class MemoryKeys : SessionCipherKeyProvider {
        private val secret = KeyGenerator.getInstance("AES").apply { init(256) }.generateKey()
        override fun getOrCreateKey() = secret
        override fun getExistingKey() = secret
        override fun deleteKey() = Unit
    }

    private fun json(body: String) = HkResponse(
        200,
        body.toByteArray(),
        mapOf("Content-Type" to "application/json", "X-Request-ID" to trace),
    )

    private fun grantResponse(ttl: Long = 3600): HkResponse {
        fun part(raw: String) = Base64.getUrlEncoder().withoutPadding().encodeToString(raw.toByteArray())
        val head = part("""{"alg":"RS256","kid":"local-dev"}""")
        val claims = part(
            """{"iss":"https://local.g2c.invalid","aud":"g2c-local","sub":"$subject","iat":${now.epochSecond},"nbf":${now.epochSecond},"exp":${now.epochSecond + ttl}}"""
        )
        return json("""{"version":"$FORMAL_VERSION","access_token":"$head.$claims.unsigned","subject":"$subject","expires_at":"${now.plusSeconds(ttl)}"}""")
    }

    private fun seedPersistedSession(
        blobs: MemoryBlobs,
        keys: MemoryKeys,
        wakeStore: WakeReceiptStore,
        ttl: Long = 3600,
    ): String {
        val store = EncryptedSessionStore(blobs, keys, { now })
        val session = HkSession(
            transport = HkTransport { req, _ ->
                if (req.path == OPTIONS) json("""{"version":"ACCOUNT-signin-options.1","methods":["password"]}""")
                else grantResponse(ttl)
            },
            sessionStore = store,
            wakeReceiptStore = wakeStore,
            wakeEnvironment = "hk",
            now = { now },
        )
        val login = session.begin()
        assertEquals(AuthResult.READY, login.discover())
        assertEquals(AuthResult.SIGNED_IN, login.password(email, "sample"))
        val client = checkNotNull(session.client)
        assertTrue(session.completeWake(client))
        val scope = client.scope
        // Back-press exit releases memory while keeping encrypted ciphertext intact.
        session.releaseMemory()
        assertNotNull(blobs.bytes)
        return scope
    }

    private fun newSession(blobs: MemoryBlobs, keys: MemoryKeys, wakeStore: WakeReceiptStore): Pair<HkSession, EncryptedSessionStore> {
        val store = EncryptedSessionStore(blobs, keys, { now })
        val session = HkSession(
            transport = HkTransport { _, _ -> error("Unexpected network exchange during restore") },
            sessionStore = store,
            wakeReceiptStore = wakeStore,
            wakeEnvironment = "hk",
            now = { now },
        )
        return session to store
    }

    @Test fun warmReopenSkippingIntroClaimsRestoreBeforeAuthAndRestoresSameSession() {
        val blobs = MemoryBlobs()
        val keys = MemoryKeys()
        val wakeStore = WakeReceiptStore(InMemoryWakeReceiptStorage())
        val expectedScope = seedPersistedSession(blobs, keys, wakeStore)

        // Simulate same-process back-press reopen: introShown == true (introVisible == false), new session holder.
        val (reopened, store) = newSession(blobs, keys, wakeStore)
        val queuedIo = ArrayDeque<() -> Unit>()
        var restoreCalls = 0
        val coordinator = StartupRestoreCoordinator(
            session = reopened,
            restore = { restoreCalls++; store.restore() },
            ioExecutor = { queuedIo.addLast(it) },
        )

        // Frame 1 claims restore synchronously before HkAuthScreen can compose or call session.begin().
        val restorePending = coordinator.claim()
        assertTrue(restorePending)
        assertTrue(reopened.restoring)
        assertEquals(StartupRoute.RESTORING, resolveStartupRoute(introVisible = false, restorePending = restorePending))
        assertNull(reopened.client)
        assertEquals(0, restoreCalls)

        // Even if the UI recomposes before LaunchedEffect dispatches I/O, restore stays claimed and blocks Auth.
        assertTrue(coordinator.claim())
        assertEquals(StartupRoute.RESTORING, resolveStartupRoute(introVisible = false, restorePending = true))

        // LaunchedEffect dispatches I/O off the main thread.
        coordinator.dispatchIfNeeded()
        assertEquals(1, queuedIo.size)
        queuedIo.removeFirst().invoke()

        assertEquals(1, restoreCalls)
        assertFalse(reopened.restoring)
        assertFalse(coordinator.claim())
        assertEquals(StartupRoute.CONTENT, resolveStartupRoute(introVisible = false, restorePending = coordinator.claim()))
        val restoredClient = checkNotNull(reopened.client)
        assertEquals(expectedScope, restoredClient.scope)
        assertTrue(reopened.persistedOnDevice)
        assertTrue(reopened.isWakeCompleted(restoredClient))
        assertNull(reopened.wakeFor(restoredClient))
    }

    @Test fun coldStartWithIntroRestoresInBackgroundAndSkipsAuth() {
        val blobs = MemoryBlobs()
        val keys = MemoryKeys()
        val wakeStore = WakeReceiptStore(InMemoryWakeReceiptStorage())
        val expectedScope = seedPersistedSession(blobs, keys, wakeStore)

        val (cold, store) = newSession(blobs, keys, wakeStore)
        val queuedIo = ArrayDeque<() -> Unit>()
        val coordinator = StartupRestoreCoordinator(
            session = cold,
            restore = { store.restore() },
            ioExecutor = { queuedIo.addLast(it) },
        )

        val restorePending = coordinator.claim()
        assertTrue(restorePending)
        assertEquals(StartupRoute.INTRO, resolveStartupRoute(introVisible = true, restorePending = restorePending))

        // If user dismisses intro early, UI transitions to RESTORING rather than HkAuthScreen.
        assertEquals(StartupRoute.RESTORING, resolveStartupRoute(introVisible = false, restorePending = restorePending))

        coordinator.dispatchIfNeeded()
        queuedIo.removeFirst().invoke()

        assertEquals(expectedScope, checkNotNull(cold.client).scope)
        assertFalse(cold.restoring)
        assertEquals(StartupRoute.CONTENT, resolveStartupRoute(introVisible = false, restorePending = coordinator.claim()))
    }

    @Test fun emptyOrCorruptOrExpiredOrThrowingRestoreEntersAuthCleanlyWithoutDeadlock() {
        val blobs = MemoryBlobs()
        val keys = MemoryKeys()
        val wakeStore = WakeReceiptStore(InMemoryWakeReceiptStorage())

        // Empty store (no persisted session).
        val (emptySession, emptyStore) = newSession(blobs, keys, wakeStore)
        val emptyCoord = StartupRestoreCoordinator(emptySession, { emptyStore.restore() }, { it() })
        assertTrue(emptyCoord.claim())
        emptyCoord.dispatchIfNeeded()
        assertFalse(emptySession.restoring)
        assertNull(emptySession.client)
        assertNull(emptySession.restoreFailure)
        assertEquals(StartupRoute.CONTENT, resolveStartupRoute(introVisible = false, restorePending = emptyCoord.claim()))
        emptySession.begin().close()

        // Corrupt envelope.
        blobs.bytes = byteArrayOf(1, 2, 3, 4)
        val (corruptSession, corruptStore) = newSession(blobs, keys, wakeStore)
        val corruptCoord = StartupRestoreCoordinator(corruptSession, { corruptStore.restore() }, { it() })
        assertTrue(corruptCoord.claim())
        corruptCoord.dispatchIfNeeded()
        assertFalse(corruptSession.restoring)
        assertNull(corruptSession.client)
        assertEquals(SessionRestoreResult.FailureReason.CORRUPT_ENVELOPE, corruptSession.restoreFailure)
        assertNull(blobs.bytes)
        corruptSession.begin().close()

        // Grant returned before expiry crosses expiry right before completeRestore.
        seedPersistedSession(blobs, keys, wakeStore, ttl = 60)
        val (expiringSession, expiringStore) = newSession(blobs, keys, wakeStore)
        var expiredClearedTicket: Long? = null
        val expiringCoord = StartupRestoreCoordinator(
            session = expiringSession,
            restore = {
                val restored = expiringStore.restore()
                now = now.plusSeconds(60)
                restored
            },
            ioExecutor = { it() },
            clearExpired = { ticket ->
                expiredClearedTicket = ticket
                expiringSession.clearPersistedIfUnauthenticated(ticket)
            },
        )
        assertTrue(expiringCoord.claim())
        expiringCoord.dispatchIfNeeded()
        assertFalse(expiringSession.restoring)
        assertNull(expiringSession.client)
        assertEquals(SessionRestoreResult.FailureReason.EXPIRED, expiringSession.restoreFailure)
        assertNotNull(expiredClearedTicket)
        assertNull(blobs.bytes)

        // Unexpected runtime exception fails closed instead of sticking on RESTORING.
        val (throwingSession, _) = newSession(blobs, keys, wakeStore)
        val throwingCoord = StartupRestoreCoordinator(
            session = throwingSession,
            restore = { throw IllegalStateException("keystore error") },
            ioExecutor = { it() },
        )
        assertTrue(throwingCoord.claim())
        throwingCoord.dispatchIfNeeded()
        assertFalse(throwingSession.restoring)
        assertNull(throwingSession.client)
        assertEquals(SessionRestoreResult.FailureReason.STORAGE_ERROR, throwingSession.restoreFailure)
        throwingSession.begin().close()
    }

    @Test fun signOutAndWarmReopenNeverResurrectsClearedSession() {
        val blobs = MemoryBlobs()
        val keys = MemoryKeys()
        val wakeStore = WakeReceiptStore(InMemoryWakeReceiptStorage())
        val store = EncryptedSessionStore(blobs, keys, { now })
        val first = HkSession(
            transport = HkTransport { req, _ ->
                if (req.path == OPTIONS) json("""{"version":"ACCOUNT-signin-options.1","methods":["password"]}""")
                else grantResponse(3600)
            },
            sessionStore = store,
            wakeReceiptStore = wakeStore,
            wakeEnvironment = "hk",
            now = { now },
        )
        val login = first.begin()
        assertEquals(AuthResult.READY, login.discover())
        assertEquals(AuthResult.SIGNED_IN, login.password(email, "sample"))
        assertNotNull(blobs.bytes)
        first.signOut()
        assertNull(blobs.bytes)

        val (reopened, reopenedStore) = newSession(blobs, keys, wakeStore)
        val coord = StartupRestoreCoordinator(reopened, { reopenedStore.restore() }, { it() })
        assertTrue(coord.claim())
        coord.dispatchIfNeeded()
        assertFalse(reopened.restoring)
        assertNull(reopened.client)
        assertNull(reopened.restoreFailure)
        assertEquals(StartupRoute.CONTENT, resolveStartupRoute(introVisible = false, restorePending = coord.claim()))
    }

    @Test fun signOutDuringPendingOrInFlightRestoreSkipsOrDiscardsResult() {
        val blobs = MemoryBlobs()
        val keys = MemoryKeys()
        val wakeStore = WakeReceiptStore(InMemoryWakeReceiptStorage())
        val scope = seedPersistedSession(blobs, keys, wakeStore)

        // Cancelled before queued restore runs -> zero disk/keystore reads.
        val (s1, store1) = newSession(blobs, keys, wakeStore)
        val q1 = ArrayDeque<() -> Unit>()
        var restoreReads = 0
        val c1 = StartupRestoreCoordinator(s1, { restoreReads++; store1.restore() }, { q1.addLast(it) })
        assertTrue(c1.claim())
        c1.dispatchIfNeeded()
        s1.detachForAsyncSignOut(markExpired = false)
        assertFalse(c1.claim())
        q1.removeFirst().invoke()
        assertEquals(0, restoreReads)
        assertNull(s1.client)
        assertFalse(s1.restoring)

        // Cancelled mid-flight -> late restored result is discarded fail-closed.
        val (s2, _) = newSession(blobs, keys, wakeStore)
        val q2 = ArrayDeque<() -> Unit>()
        val c2 = StartupRestoreCoordinator(
            session = s2,
            restore = {
                s2.detachForAsyncSignOut(markExpired = false)
                SessionRestoreResult.Restored(
                    Grant(FORMAL_VERSION, subject, "a.b.c", now.plusSeconds(3600), now.epochSecond),
                    scope,
                )
            },
            ioExecutor = { q2.addLast(it) },
        )
        assertTrue(c2.claim())
        c2.dispatchIfNeeded()
        q2.removeFirst().invoke()
        assertNull(s2.client)
        assertFalse(s2.restoring)
        assertFalse(c2.claim())
        assertEquals(authSha256("hk/$FORMAL_VERSION/$subject"), scope)
    }

    @Test fun recompositionAndConfigChangeDispatchRestoreExactlyOnceWithoutDeadlock() {
        val blobs = MemoryBlobs()
        val keys = MemoryKeys()
        val wakeStore = WakeReceiptStore(InMemoryWakeReceiptStorage())
        val expectedScope = seedPersistedSession(blobs, keys, wakeStore)

        val (session, store) = newSession(blobs, keys, wakeStore)
        val queuedIo = ArrayDeque<() -> Unit>()
        var restoreCalls = 0
        val coord = StartupRestoreCoordinator(session, { restoreCalls++; store.restore() }, { queuedIo.addLast(it) })

        // First Activity composition claims and dispatches once.
        assertTrue(coord.claim())
        coord.dispatchIfNeeded()
        // Simulated config change cancels Activity A's LaunchedEffect and recreates Activity B with same coordinator.
        assertTrue(coord.claim())
        coord.dispatchIfNeeded()
        assertEquals(1, queuedIo.size)

        // Background executor survives config change and completes restore.
        queuedIo.removeFirst().invoke()
        assertEquals(1, restoreCalls)
        assertEquals(expectedScope, checkNotNull(session.client).scope)
        assertFalse(coord.claim())

        // Subsequent recompositions and rotations remain idempotent.
        coord.dispatchIfNeeded()
        assertFalse(coord.claim())
        assertEquals(1, restoreCalls)
    }
}
