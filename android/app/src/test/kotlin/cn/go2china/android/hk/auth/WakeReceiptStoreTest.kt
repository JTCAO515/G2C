package cn.go2china.android.hk.auth

import org.junit.Assert.*
import org.junit.Test

class WakeReceiptStoreTest {
    @Test fun sameAccountColdStartSkipsRepeatWakeButDifferentAccountOrEnvStillWakes() {
        val storage = InMemoryWakeReceiptStorage()
        val store = WakeReceiptStore(storage)
        val scopeA = WakeScope("hk", "account-a")
        val scopeB = WakeScope("hk", "account-b")
        val scopeAStaging = WakeScope("staging", "account-a")

        assertTrue(store.shouldPresent(scopeA) { true })
        assertTrue(store.complete(scopeA) { true })

        val reopened = WakeReceiptStore(storage)
        assertFalse(reopened.shouldPresent(scopeA) { true })
        assertTrue(reopened.isCompleted(scopeA))
        assertTrue(reopened.shouldPresent(scopeB) { true })
        assertTrue(reopened.shouldPresent(scopeAStaging) { true })
    }

    @Test fun completionRefusesInactiveOwnerAndNeverWritesReceipt() {
        val store = WakeReceiptStore(InMemoryWakeReceiptStorage())
        val scope = WakeScope("hk", "account-a")
        var current = false
        assertFalse(store.shouldPresent(scope) { current })
        assertFalse(store.complete(scope) { current })
        assertFalse(store.isCompleted(scope))
        store.requireAbsent(scope)
    }

    @Test fun eraseAndRequireAbsentRemoveOnlyTargetAccountWithoutTouchingOthers() {
        val store = WakeReceiptStore(InMemoryWakeReceiptStorage())
        val scopeA = WakeScope("hk", "account-a")
        val scopeB = WakeScope("hk", "account-b")
        assertTrue(store.complete(scopeA) { true })
        assertTrue(store.complete(scopeB) { true })

        store.erase(scopeA)
        store.requireAbsent(scopeA)
        assertTrue(store.shouldPresent(scopeA) { true })
        assertTrue(store.isCompleted(scopeB))
        assertThrows(IllegalStateException::class.java) { store.requireAbsent(scopeB) }
    }

    @Test fun storageKeyHashesScopeWithoutExposingRawIdentifier() {
        val scope = WakeScope("hk-prod", "m4-synthetic-demo-secret123456")
        assertFalse(scope.storageKey.contains("m4-synthetic-demo-secret123456"))
        assertFalse(scope.storageKey.contains("hk-prod"))
        assertTrue(scope.storageKey.startsWith("lio.redesign.wake.v1."))
    }
}
