package cn.go2china.android

import androidx.compose.runtime.snapshots.Snapshot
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
import java.util.Collections
import java.util.concurrent.CountDownLatch
import java.util.concurrent.Executors
import java.util.concurrent.RejectedExecutionException
import java.util.concurrent.TimeUnit
import java.util.concurrent.atomic.AtomicInteger
import java.util.concurrent.atomic.AtomicReference
import javax.crypto.KeyGenerator
import org.junit.Assert.assertArrayEquals
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertNull
import org.junit.Assert.assertSame
import org.junit.Assert.assertTrue
import org.junit.Test

class WarmRestoreCoordinatorTest {
    private var now = Instant.parse("2026-12-24T01:00:00Z")
    private val trace = "00000000-0000-4000-8000-000000000000"
    private val subject = "m4-synthetic-demo-aaaaaaaaaaaa"
    private val otherSubject = "m4-synthetic-demo-bbbbbbbbbbbb"
    private val email = "sample@example.invalid"

    private class MemoryBlobs : AtomicBlobStore {
        @Volatile var bytes: ByteArray? = null
        @Synchronized override fun read(): ByteArray? = bytes?.copyOf()
        @Synchronized override fun writeAtomically(bytes: ByteArray) { this.bytes = bytes.copyOf() }
        @Synchronized override fun clear() { bytes = null }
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

    private fun grantResponse(ttl: Long = 3600, grantSubject: String = subject): HkResponse {
        fun part(raw: String) = Base64.getUrlEncoder().withoutPadding().encodeToString(raw.toByteArray())
        val head = part("""{"alg":"RS256","kid":"local-dev"}""")
        val claims = part(
            """{"iss":"https://local.g2c.invalid","aud":"g2c-local","sub":"$grantSubject","iat":${now.epochSecond},"nbf":${now.epochSecond},"exp":${now.epochSecond + ttl}}"""
        )
        return json("""{"version":"$FORMAL_VERSION","access_token":"$head.$claims.unsigned","subject":"$grantSubject","expires_at":"${now.plusSeconds(ttl)}"}""")
    }

    private fun seedPersistedSession(
        blobs: MemoryBlobs,
        keys: MemoryKeys,
        wakeStore: WakeReceiptStore,
        ttl: Long = 3600,
        grantSubject: String = subject,
    ): String {
        val store = EncryptedSessionStore(blobs, keys, { now })
        val session = HkSession(
            transport = HkTransport { req, _ ->
                if (req.path == OPTIONS) json("""{"version":"ACCOUNT-signin-options.1","methods":["password"]}""")
                else grantResponse(ttl, grantSubject)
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

    private fun newSession(
        blobs: MemoryBlobs,
        keys: MemoryKeys,
        wakeStore: WakeReceiptStore,
        transport: HkTransport = HkTransport { _, _ -> error("Unexpected network exchange during restore") },
    ): Pair<HkSession, EncryptedSessionStore> {
        val store = EncryptedSessionStore(blobs, keys, { now })
        val session = HkSession(
            transport = transport,
            sessionStore = store,
            wakeReceiptStore = wakeStore,
            wakeEnvironment = "hk",
            now = { now },
        )
        return session to store
    }

    @Test fun warmReopenSkippingIntroBlocksAuthBeforeLaunchedEffectAndRestoresOnMain() {
        val blobs = MemoryBlobs()
        val keys = MemoryKeys()
        val wakeStore = WakeReceiptStore(InMemoryWakeReceiptStorage())
        val expectedScope = seedPersistedSession(blobs, keys, wakeStore)

        // Simulate same-process back-press reopen: introShown == true (introVisible == false), new session holder.
        val (reopened, store) = newSession(blobs, keys, wakeStore)
        val queuedIo = ArrayDeque<() -> Unit>()
        val queuedMain = ArrayDeque<() -> Unit>()
        var restoreCalls = 0
        val coordinator = StartupRestoreCoordinator(
            session = reopened,
            restore = { restoreCalls++; store.restore() },
            ioExecutor = { queuedIo.addLast(it) },
            mainExecutor = { queuedMain.addLast(it) },
        )

        // Frame 1 only reads restorePending before HkAuthScreen can compose or call session.begin().
        assertTrue(coordinator.restorePending)
        assertFalse(reopened.restoring)
        assertEquals(StartupRoute.RESTORING, resolveStartupRoute(introVisible = false, restorePending = coordinator.restorePending))
        assertNull(reopened.client)
        assertEquals(0, restoreCalls)

        // LaunchedEffect begins restore outside composition and dispatches I/O off the main thread.
        coordinator.startIfNeeded()
        assertTrue(reopened.restoring)
        assertTrue(coordinator.restorePending)
        assertEquals(1, queuedIo.size)
        assertEquals(0, queuedMain.size)

        // Background I/O only executes restore(); gate remains held until mainExecutor completes.
        queuedIo.removeFirst().invoke()
        assertEquals(1, restoreCalls)
        assertEquals(1, queuedMain.size)
        assertTrue(coordinator.restorePending)
        assertTrue(reopened.restoring)
        assertNull(reopened.client)
        assertEquals(StartupRoute.RESTORING, resolveStartupRoute(introVisible = false, restorePending = coordinator.restorePending))

        // Main executor atomically finishes completeRestore and releases the gate.
        queuedMain.removeFirst().invoke()
        assertFalse(reopened.restoring)
        assertFalse(coordinator.restorePending)
        assertEquals(StartupRoute.CONTENT, resolveStartupRoute(introVisible = false, restorePending = coordinator.restorePending))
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
        val queuedMain = ArrayDeque<() -> Unit>()
        val coordinator = StartupRestoreCoordinator(
            session = cold,
            restore = { store.restore() },
            ioExecutor = { queuedIo.addLast(it) },
            mainExecutor = { queuedMain.addLast(it) },
        )

        assertTrue(coordinator.restorePending)
        assertEquals(StartupRoute.INTRO, resolveStartupRoute(introVisible = true, restorePending = coordinator.restorePending))

        // If user dismisses intro early, UI transitions to RESTORING rather than HkAuthScreen.
        assertEquals(StartupRoute.RESTORING, resolveStartupRoute(introVisible = false, restorePending = coordinator.restorePending))

        coordinator.startIfNeeded()
        queuedIo.removeFirst().invoke()
        queuedMain.removeFirst().invoke()

        assertEquals(expectedScope, checkNotNull(cold.client).scope)
        assertFalse(cold.restoring)
        assertFalse(coordinator.restorePending)
        assertEquals(StartupRoute.CONTENT, resolveStartupRoute(introVisible = false, restorePending = coordinator.restorePending))
    }

    @Test fun emptyOrCorruptOrExpiredOrThrowingRestoreEntersAuthCleanlyWithoutDeadlock() {
        val blobs = MemoryBlobs()
        val keys = MemoryKeys()
        val wakeStore = WakeReceiptStore(InMemoryWakeReceiptStorage())

        // Empty store (no persisted session).
        val (emptySession, emptyStore) = newSession(blobs, keys, wakeStore)
        val emptyCoord = StartupRestoreCoordinator(emptySession, { emptyStore.restore() }, { it() }, { it() })
        assertTrue(emptyCoord.restorePending)
        emptyCoord.startIfNeeded()
        assertFalse(emptySession.restoring)
        assertFalse(emptyCoord.restorePending)
        assertNull(emptySession.client)
        assertNull(emptySession.restoreFailure)
        assertEquals(StartupRoute.CONTENT, resolveStartupRoute(introVisible = false, restorePending = emptyCoord.restorePending))
        emptySession.begin().close()

        // Corrupt envelope.
        blobs.bytes = byteArrayOf(1, 2, 3, 4)
        val (corruptSession, corruptStore) = newSession(blobs, keys, wakeStore)
        val corruptCoord = StartupRestoreCoordinator(corruptSession, { corruptStore.restore() }, { it() }, { it() })
        corruptCoord.startIfNeeded()
        assertFalse(corruptSession.restoring)
        assertFalse(corruptCoord.restorePending)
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
            mainExecutor = { it() },
            clearExpired = { ticket ->
                expiredClearedTicket = ticket
                expiringSession.clearPersistedIfUnauthenticated(ticket)
            },
        )
        expiringCoord.startIfNeeded()
        assertFalse(expiringSession.restoring)
        assertFalse(expiringCoord.restorePending)
        assertNull(expiringSession.client)
        assertEquals(SessionRestoreResult.FailureReason.EXPIRED, expiringSession.restoreFailure)
        assertNotNull(expiredClearedTicket)
        assertNull(blobs.bytes)

        // Unexpected runtime exception fails closed without silently deleting persisted ciphertext.
        seedPersistedSession(blobs, keys, wakeStore, ttl = 3600)
        val intactCiphertext = checkNotNull(blobs.bytes).copyOf()
        val (throwingSession, _) = newSession(blobs, keys, wakeStore)
        val throwingCoord = StartupRestoreCoordinator(
            session = throwingSession,
            restore = { throw IllegalStateException("keystore error") },
            ioExecutor = { it() },
            mainExecutor = { it() },
        )
        throwingCoord.startIfNeeded()
        assertFalse(throwingSession.restoring)
        assertFalse(throwingCoord.restorePending)
        assertNull(throwingSession.client)
        assertEquals(SessionRestoreResult.FailureReason.STORAGE_ERROR, throwingSession.restoreFailure)
        assertArrayEquals(intactCiphertext, blobs.bytes)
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
        val coord = StartupRestoreCoordinator(reopened, { reopenedStore.restore() }, { it() }, { it() })
        coord.startIfNeeded()
        assertFalse(reopened.restoring)
        assertFalse(coord.restorePending)
        assertNull(reopened.client)
        assertNull(reopened.restoreFailure)
        assertEquals(StartupRoute.CONTENT, resolveStartupRoute(introVisible = false, restorePending = coord.restorePending))
    }

    @Test fun signOutDuringPendingOrInFlightRestoreSkipsOrDiscardsResult() {
        val blobs = MemoryBlobs()
        val keys = MemoryKeys()
        val wakeStore = WakeReceiptStore(InMemoryWakeReceiptStorage())
        val scope = seedPersistedSession(blobs, keys, wakeStore)

        // Cancelled before queued restore runs -> zero disk/keystore reads.
        val (s1, store1) = newSession(blobs, keys, wakeStore)
        val q1Io = ArrayDeque<() -> Unit>()
        val q1Main = ArrayDeque<() -> Unit>()
        var restoreReads = 0
        val c1 = StartupRestoreCoordinator(
            s1,
            { restoreReads++; store1.restore() },
            { q1Io.addLast(it) },
            { q1Main.addLast(it) },
        )
        c1.startIfNeeded()
        c1.cancel()
        s1.detachForAsyncSignOut(markExpired = false)
        assertFalse(c1.restorePending)
        q1Io.removeFirst().invoke()
        while (q1Main.isNotEmpty()) q1Main.removeFirst().invoke()
        assertEquals(0, restoreReads)
        assertNull(s1.client)
        assertFalse(s1.restoring)

        // Cancelled mid-flight -> late restored result is discarded fail-closed.
        val (s2, _) = newSession(blobs, keys, wakeStore)
        val q2Io = ArrayDeque<() -> Unit>()
        val q2Main = ArrayDeque<() -> Unit>()
        lateinit var c2: StartupRestoreCoordinator
        c2 = StartupRestoreCoordinator(
            session = s2,
            restore = {
                c2.cancel()
                s2.detachForAsyncSignOut(markExpired = false)
                SessionRestoreResult.Restored(
                    Grant(FORMAL_VERSION, subject, "a.b.c", now.plusSeconds(3600), now.epochSecond),
                    scope,
                )
            },
            ioExecutor = { q2Io.addLast(it) },
            mainExecutor = { q2Main.addLast(it) },
        )
        c2.startIfNeeded()
        q2Io.removeFirst().invoke()
        q2Main.removeFirst().invoke()
        assertNull(s2.client)
        assertFalse(s2.restoring)
        assertFalse(c2.restorePending)
        assertEquals(authSha256("hk/$FORMAL_VERSION/$subject"), scope)
    }

    @Test fun recompositionAndConfigChangeDispatchRestoreExactlyOnceWithoutDeadlock() {
        val blobs = MemoryBlobs()
        val keys = MemoryKeys()
        val wakeStore = WakeReceiptStore(InMemoryWakeReceiptStorage())
        val expectedScope = seedPersistedSession(blobs, keys, wakeStore)

        val (session, store) = newSession(blobs, keys, wakeStore)
        val queuedIo = ArrayDeque<() -> Unit>()
        val queuedMain = ArrayDeque<() -> Unit>()
        var restoreCalls = 0
        val coord = StartupRestoreCoordinator(
            session,
            { restoreCalls++; store.restore() },
            { queuedIo.addLast(it) },
            { queuedMain.addLast(it) },
        )

        // First Activity composition reads restorePending and LaunchedEffect dispatches once.
        assertTrue(coord.restorePending)
        coord.startIfNeeded()
        // Simulated config change cancels Activity A's LaunchedEffect and recreates Activity B with same coordinator.
        assertTrue(coord.restorePending)
        coord.startIfNeeded()
        assertEquals(1, queuedIo.size)

        // Background executor + process main executor survive config change and complete restore.
        queuedIo.removeFirst().invoke()
        assertTrue(coord.restorePending)
        queuedMain.removeFirst().invoke()
        assertEquals(1, restoreCalls)
        assertEquals(expectedScope, checkNotNull(session.client).scope)
        assertFalse(coord.restorePending)

        // Subsequent recompositions and rotations remain idempotent.
        coord.startIfNeeded()
        assertFalse(coord.restorePending)
        assertEquals(1, restoreCalls)
    }

    @Test fun dualExecutorKeepsAllSessionStateWritesOnMainThreadAndBlocksBeginUntilPosted() {
        val blobs = MemoryBlobs()
        val keys = MemoryKeys()
        val wakeStore = WakeReceiptStore(InMemoryWakeReceiptStorage())
        val expectedScope = seedPersistedSession(blobs, keys, wakeStore)

        val ioExec = Executors.newSingleThreadExecutor { runnable -> Thread(runnable, "g2c-test-io") }
        val mainExec = Executors.newSingleThreadExecutor { runnable -> Thread(runnable, "g2c-test-main") }
        try {
            val (session, store) = newSession(blobs, keys, wakeStore)
            val restoreThread = AtomicReference<String?>(null)
            val mainWriteThreads = Collections.synchronizedList(mutableListOf<String>())
            val ioDone = CountDownLatch(1)
            val releaseMain = CountDownLatch(1)
            val mainCompleted = CountDownLatch(1)
            val ioError = AtomicReference<Throwable?>(null)

            Snapshot.sendApplyNotifications()
            val observerHandle = Snapshot.registerGlobalWriteObserver {
                mainWriteThreads.add(Thread.currentThread().name)
            }
            try {
                val coordinator = StartupRestoreCoordinator(
                    session = session,
                    restore = {
                        restoreThread.set(Thread.currentThread().name)
                        val result = store.restore()
                        if (session.client != null) {
                            ioError.set(AssertionError("session.client populated on IO thread"))
                        }
                        if (!session.restoring) {
                            ioError.set(AssertionError("session.restoring cleared on IO thread"))
                        }
                        result
                    },
                    ioExecutor = { task ->
                        ioExec.execute {
                            task()
                            ioDone.countDown()
                        }
                    },
                    mainExecutor = { task ->
                        mainExec.execute {
                            assertTrue(releaseMain.await(5, TimeUnit.SECONDS))
                            task()
                            mainCompleted.countDown()
                        }
                    },
                )

                mainExec.submit { coordinator.startIfNeeded() }.get(5, TimeUnit.SECONDS)
                assertTrue(ioDone.await(5, TimeUnit.SECONDS))
                assertNull(ioError.get())
                assertEquals("g2c-test-io", restoreThread.get())
                // Before mainExecutor runs, the gate remains closed and session.begin() stays blocked by routing.
                assertTrue(coordinator.restorePending)
                assertTrue(session.restoring)
                assertNull(session.client)
                assertEquals(StartupRoute.RESTORING, resolveStartupRoute(introVisible = false, restorePending = coordinator.restorePending))
                assertFalse(mainWriteThreads.contains("g2c-test-io"))

                releaseMain.countDown()
                assertTrue(mainCompleted.await(5, TimeUnit.SECONDS))

                assertFalse(coordinator.restorePending)
                assertFalse(session.restoring)
                assertEquals(expectedScope, checkNotNull(session.client).scope)
                assertTrue(mainWriteThreads.isNotEmpty())
                assertTrue("All Snapshot writes must run on main thread: $mainWriteThreads", mainWriteThreads.all { it == "g2c-test-main" })
            } finally {
                observerHandle.dispose()
            }
        } finally {
            ioExec.shutdownNow()
            mainExec.shutdownNow()
        }
    }

    @Test fun beforeLaunchedEffectZeroWritesAndSignOutCancelsWithZeroDiskReads() {
        val blobs = MemoryBlobs()
        val keys = MemoryKeys()
        val wakeStore = WakeReceiptStore(InMemoryWakeReceiptStorage())
        seedPersistedSession(blobs, keys, wakeStore)

        val (session, store) = newSession(blobs, keys, wakeStore)
        val queuedIo = ArrayDeque<() -> Unit>()
        val queuedMain = ArrayDeque<() -> Unit>()
        var restoreCalls = 0
        val writesDuringComposition = AtomicInteger(0)

        val coordinator = StartupRestoreCoordinator(
            session = session,
            restore = { restoreCalls++; store.restore() },
            ioExecutor = { queuedIo.addLast(it) },
            mainExecutor = { queuedMain.addLast(it) },
        )

        Snapshot.sendApplyNotifications()
        val observerHandle = Snapshot.registerGlobalWriteObserver {
            writesDuringComposition.incrementAndGet()
        }
        try {
            // Simulate repeated Frame-1 reads before LaunchedEffect runs.
            assertTrue(coordinator.restorePending)
            assertEquals(StartupRoute.RESTORING, resolveStartupRoute(introVisible = false, restorePending = coordinator.restorePending))
            assertTrue(coordinator.restorePending)
            assertEquals(0, writesDuringComposition.get())
            assertFalse(session.restoring)
        } finally {
            observerHandle.dispose()
        }

        // User taps "Sign out" on RestoringSessionStage before LaunchedEffect triggers.
        coordinator.cancel()
        session.detachForAsyncSignOut(markExpired = false)
        assertFalse(coordinator.restorePending)
        assertEquals(StartupRoute.CONTENT, resolveStartupRoute(introVisible = false, restorePending = coordinator.restorePending))

        // Late LaunchedEffect becomes a no-op with zero disk/keystore reads.
        coordinator.startIfNeeded()
        assertTrue(queuedIo.isEmpty())
        assertTrue(queuedMain.isEmpty())
        assertEquals(0, restoreCalls)
        assertNull(session.client)
        session.begin().close()
    }

    @Test fun signOutAndImmediateResignInDuringInFlightRestoreNeverCorruptsNewSession() {
        val blobs = MemoryBlobs()
        val keys = MemoryKeys()
        val wakeStore = WakeReceiptStore(InMemoryWakeReceiptStorage())
        val oldScope = seedPersistedSession(blobs, keys, wakeStore, grantSubject = subject)

        val (session, store) = newSession(
            blobs,
            keys,
            wakeStore,
            transport = HkTransport { req, _ ->
                if (req.path == OPTIONS) json("""{"version":"ACCOUNT-signin-options.1","methods":["password"]}""")
                else grantResponse(3600, grantSubject = otherSubject)
            },
        )
        val queuedIo = ArrayDeque<() -> Unit>()
        val queuedMain = ArrayDeque<() -> Unit>()
        val ioExec = Executors.newSingleThreadExecutor { runnable -> Thread(runnable, "g2c-test-relogin-io") }
        val inRestore = CountDownLatch(1)
        val allowRestoreReturn = CountDownLatch(1)
        val ioFinished = CountDownLatch(1)
        try {
            session.ioExecutor = { queuedIo.addLast(it) }
            val coordinator = StartupRestoreCoordinator(
                session = session,
                restore = {
                    val result = store.restore()
                    inRestore.countDown()
                    assertTrue(allowRestoreReturn.await(5, TimeUnit.SECONDS))
                    result
                },
                ioExecutor = { task ->
                    ioExec.execute {
                        task()
                        ioFinished.countDown()
                    }
                },
                mainExecutor = { queuedMain.addLast(it) },
            )

            coordinator.startIfNeeded()
            assertTrue(inRestore.await(5, TimeUnit.SECONDS))

            // User signs out while old restore is in flight and immediately signs in as a new account.
            coordinator.cancel()
            val (signOutTicket, detachedScope) = session.detachForAsyncSignOut(markExpired = false)
            queuedIo.addLast { session.clearPersistedForTicket(signOutTicket, detachedScope) }

            val login = session.begin()
            assertEquals(AuthResult.READY, login.discover())
            assertEquals(AuthResult.SIGNED_IN, login.password(email, "sample"))
            val newClient = checkNotNull(session.client)
            val newScope = newClient.scope
            assertTrue(newScope != oldScope)
            assertTrue(session.persistedOnDevice)

            // Old restore returns and posts stale completion; queued old sign-out clear also drains.
            allowRestoreReturn.countDown()
            assertTrue(ioFinished.await(5, TimeUnit.SECONDS))
            while (queuedIo.isNotEmpty()) queuedIo.removeFirst().invoke()
            while (queuedMain.isNotEmpty()) queuedMain.removeFirst().invoke()

            assertSame(newClient, session.client)
            assertEquals(newScope, checkNotNull(session.client).scope)
            assertTrue(session.persistedOnDevice)
            assertNull(session.restoreFailure)
            val freshStore = EncryptedSessionStore(blobs, keys, { now })
            val freshRestore = freshStore.restore() as SessionRestoreResult.Restored
            assertEquals(newScope, freshRestore.scope)
        } finally {
            ioExec.shutdownNow()
        }
    }

    @Test fun rejectedExecutionOnShutdownExecutorFailsClosedWithoutDeadlock() {
        val blobs = MemoryBlobs()
        val keys = MemoryKeys()
        val wakeStore = WakeReceiptStore(InMemoryWakeReceiptStorage())
        seedPersistedSession(blobs, keys, wakeStore)

        // Simulate ViewModel.onCleared() shutting down cleanupExecutor before startIfNeeded().
        val shutdownIo = Executors.newSingleThreadExecutor()
        shutdownIo.shutdown()
        val (s1, store1) = newSession(blobs, keys, wakeStore)
        val c1 = StartupRestoreCoordinator(
            session = s1,
            restore = { store1.restore() },
            ioExecutor = { task -> shutdownIo.execute(task) },
            mainExecutor = { it() },
        )
        c1.startIfNeeded()
        assertFalse(c1.restorePending)
        assertFalse(s1.restoring)
        assertNull(s1.client)
        assertEquals(SessionRestoreResult.FailureReason.STORAGE_ERROR, s1.restoreFailure)
        assertEquals(StartupRoute.CONTENT, resolveStartupRoute(introVisible = false, restorePending = c1.restorePending))
        s1.begin().close()

        // Simulate executor shutting down right before EXPIRED clear is enqueued.
        seedPersistedSession(blobs, keys, wakeStore, ttl = 60)
        val (s2, store2) = newSession(blobs, keys, wakeStore)
        var firstTask = true
        val c2 = StartupRestoreCoordinator(
            session = s2,
            restore = {
                val restored = store2.restore()
                now = now.plusSeconds(60)
                restored
            },
            ioExecutor = { task ->
                if (firstTask) {
                    firstTask = false
                    task()
                } else {
                    throw RejectedExecutionException("executor already shut down")
                }
            },
            mainExecutor = { it() },
        )
        c2.startIfNeeded()
        assertFalse(c2.restorePending)
        assertFalse(s2.restoring)
        assertNull(s2.client)
        assertEquals(SessionRestoreResult.FailureReason.EXPIRED, s2.restoreFailure)
        s2.begin().close()

        // Cancel before queued restore runs (onCleared ordering) skips disk I/O cleanly.
        seedPersistedSession(blobs, keys, wakeStore, ttl = 3600)
        val (s3, store3) = newSession(blobs, keys, wakeStore)
        val q3Io = ArrayDeque<() -> Unit>()
        var readCount = 0
        val c3 = StartupRestoreCoordinator(s3, { readCount++; store3.restore() }, { q3Io.addLast(it) }, { it() })
        c3.startIfNeeded()
        c3.cancel()
        s3.releaseMemory()
        q3Io.removeFirst().invoke()
        assertEquals(0, readCount)
        assertFalse(c3.restorePending)
        assertFalse(s3.restoring)
    }

    @Test fun expiredRestoreEnqueuesClearBeforeReleasingGateAndStillDeletesAfterSessionBegin() {
        val blobs = MemoryBlobs()
        val keys = MemoryKeys()
        val wakeStore = WakeReceiptStore(InMemoryWakeReceiptStorage())
        seedPersistedSession(blobs, keys, wakeStore, ttl = 60)

        val (session, store) = newSession(blobs, keys, wakeStore)
        val queuedIo = ArrayDeque<() -> Unit>()
        val queuedMain = ArrayDeque<() -> Unit>()
        var gateStateWhenClearEnqueued: Boolean? = null
        lateinit var coordinator: StartupRestoreCoordinator
        coordinator = StartupRestoreCoordinator(
            session = session,
            restore = {
                val restored = store.restore()
                now = now.plusSeconds(60)
                restored
            },
            ioExecutor = { task ->
                if (queuedMain.isEmpty() && session.restoreFailure == SessionRestoreResult.FailureReason.EXPIRED) {
                    gateStateWhenClearEnqueued = coordinator.restorePending
                }
                queuedIo.addLast(task)
            },
            mainExecutor = { queuedMain.addLast(it) },
        )

        coordinator.startIfNeeded()
        queuedIo.removeFirst().invoke()
        assertTrue(queuedIo.isEmpty())
        assertEquals(1, queuedMain.size)
        assertTrue(coordinator.restorePending)

        queuedMain.removeFirst().invoke()
        // Clear task was enqueued on ioExecutor while the restore gate was still held.
        assertEquals(true, gateStateWhenClearEnqueued)
        assertEquals(1, queuedIo.size)
        assertFalse(coordinator.restorePending)
        assertFalse(session.restoring)
        assertEquals(SessionRestoreResult.FailureReason.EXPIRED, session.restoreFailure)
        assertTrue(session.expired)
        // Expired ciphertext has not been wiped synchronously on the main thread yet.
        assertNotNull(blobs.bytes)

        // Immediately entering HkAuthScreen and calling session.begin() must NOT skip deleting expired ciphertext.
        val login = session.begin()
        queuedIo.removeFirst().invoke()
        assertNull(blobs.bytes)
        login.close()
    }
}
