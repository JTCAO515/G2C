package cn.go2china.android.hk.auth

import cn.go2china.android.hk.core.*
import org.junit.Assert.*
import org.junit.Test

class RecoveryPracticeTest {
    private var current = true
    private val client = object : HkClient {
        override val scope = "sample"
        override fun isCurrent() = current
        override fun execute(request: HkRequest): HkResponse = error("No authentication request in previews")
    }
    private val flow = RecoveryPractice(client)

    @Test fun cancelledRetryCannotAdvanceTheNextAttempt() {
        flow.retry()
        val first = flow.retryTicket()
        flow.back()
        flow.retry()
        flow.finishRetry(first)
        assertEquals(RecoveryPage.RETRYING, flow.page)
        flow.finishRetry(flow.retryTicket())
        assertEquals(RecoveryPage.RETRIED, flow.page)
    }

    @Test fun expiryFromRecoveryPreventsBookWakeAndReentry() {
        flow.book()
        assertEquals(RecoveryPage.BOOK, flow.page)
        flow.back()
        assertEquals(RecoveryPage.FAILED, flow.page)
        flow.expire { current = false }
        flow.expire { fail("Expired twice") }
        flow.retry()
        flow.wake()
        flow.book()
        flow.returnToDemo { fail("Stale demo") }
        assertEquals(RecoveryPage.EXPIRED, flow.page)
        flow.welcome()
        flow.back()
        flow.book()
        assertEquals(RecoveryPage.WELCOME, flow.page)
        flow.exit {}
        flow.exit { fail("Exit repeated") }
    }

    @Test fun wakeNeverSignsInOrOpensDemoAutomatically() {
        var returns = 0
        flow.retry()
        flow.finishRetry(flow.retryTicket())
        flow.wake()
        val wake = flow.wake
        wake.advance(wake.turn)
        flow.returnToDemo { fail("Still waking") }
        wake.dot(wake.turn, Eye.LEFT)
        flow.back()
        flow.wake()
        wake.resume()
        assertEquals(setOf(Eye.LEFT), wake.turn.eyes)
        wake.dot(wake.turn, Eye.RIGHT)
        wake.advance(wake.turn)
        wake.advance(wake.turn)
        assertEquals(RecoveryPage.WAKING, flow.page)
        flow.returnToDemo { returns++ }
        flow.returnToDemo { returns++ }
        assertEquals(1, returns)
    }

    @Test fun accountChangeRetiresDelayedRetryAndWake() {
        flow.retry()
        current = false
        flow.finishRetry(flow.retryTicket())
        assertEquals(RecoveryPage.EXPIRED, flow.page)
        val expired = RecoveryPractice(client)
        assertEquals(RecoveryPage.EXPIRED, expired.page)
        current = true
        val another = RecoveryPractice(client)
        another.retry()
        another.finishRetry(another.retryTicket())
        another.wake()
        another.wake.advance(another.wake.turn, reduced = true)
        current = false
        another.wake.advance(another.wake.turn)
        another.returnToDemo { fail("Different account") }
        assertEquals(RecoveryPage.EXPIRED, another.page)
    }

    @Test fun storageFaultsFailClosedAndInvalidatePendingRetryTicket() {
        flow.retry()
        val oldTicket = flow.retryTicket()
        flow.simulateStorageFault(RecoveryFault.STORAGE_CORRUPT)
        assertEquals(RecoveryPage.FAILED, flow.page)
        assertEquals(RecoveryFault.STORAGE_CORRUPT, flow.storageFault)
        assertFalse(flow.retryResult(oldTicket, succeeded = true, receiptScope = client.scope))
        assertEquals(RecoveryPage.FAILED, flow.page)
        assertEquals(1, flow.staleCallbacksDropped)

        flow.simulateStorageFault(RecoveryFault.KEY_UNAVAILABLE)
        assertEquals(RecoveryFault.KEY_UNAVAILABLE, flow.storageFault)
        flow.simulateStorageFault(RecoveryFault.SCOPE_MISMATCH)
        assertEquals(RecoveryFault.SCOPE_MISMATCH, flow.storageFault)
    }

    @Test fun lateReceiptAndForeignScopeCallbacksAreDroppedAndCounted() {
        flow.retry()
        val first = flow.retryTicket()
        flow.back()
        flow.retry()
        val second = flow.retryTicket()

        assertFalse(flow.retryResult(first, succeeded = true, receiptScope = client.scope))
        assertFalse(flow.retryResult(second, succeeded = true, receiptScope = "other-account"))
        assertEquals(RecoveryPage.RETRYING, flow.page)
        assertEquals(2, flow.staleCallbacksDropped)

        assertTrue(flow.retryResult(second, succeeded = true, receiptScope = client.scope))
        assertEquals(RecoveryPage.RETRIED, flow.page)
        assertEquals(RecoveryFault.NONE, flow.storageFault)
    }

    @Test fun storageExpiryMovesImmediatelyToExpiredAndStopsWake() {
        flow.retry()
        assertTrue(flow.retryResult(flow.retryTicket(), succeeded = true, receiptScope = client.scope))
        flow.wake()
        flow.wake.advance(flow.wake.turn)
        flow.simulateStorageFault(RecoveryFault.EXPIRED)
        assertEquals(RecoveryPage.EXPIRED, flow.page)
        assertEquals(RecoveryFault.EXPIRED, flow.storageFault)
        assertTrue(flow.wake.turn.paused)
    }
}
