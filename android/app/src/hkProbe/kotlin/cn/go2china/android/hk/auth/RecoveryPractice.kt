package cn.go2china.android.hk.auth

import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.setValue
import cn.go2china.android.hk.core.HkClient

// Probe-only presentation states. No grant, token, network request, Keystore or sign-in callback.
internal enum class RecoveryPage { FAILED, RETRYING, RETRIED, BOOK, WAKING, EXPIRED, WELCOME, EXITED }

internal enum class RecoveryFault { NONE, STORAGE_CORRUPT, KEY_UNAVAILABLE, SCOPE_MISMATCH, EXPIRED }

internal class RecoveryPractice(private val owner: HkClient) {
    var page by mutableStateOf(if (owner.isCurrent()) RecoveryPage.FAILED else RecoveryPage.EXPIRED)
        private set
    var storageFault by mutableStateOf(RecoveryFault.NONE)
        private set
    var staleCallbacksDropped by mutableIntStateOf(0)
        private set
    private var previous = RecoveryPage.FAILED
    private var attempt = 0
    val wake = WakeSequence { page == RecoveryPage.WAKING && owner.isCurrent() }

    private fun active(): Boolean {
        if (page in setOf(RecoveryPage.EXPIRED, RecoveryPage.WELCOME, RecoveryPage.EXITED)) return false
        if (!owner.isCurrent()) {
            wake.pause()
            storageFault = RecoveryFault.EXPIRED
            page = RecoveryPage.EXPIRED
            return false
        }
        return true
    }

    fun retry() {
        if (active() && page == RecoveryPage.FAILED) {
            attempt++
            storageFault = RecoveryFault.NONE
            page = RecoveryPage.RETRYING
        }
    }

    fun retryTicket() = attempt

    fun finishRetry(ticket: Int) {
        retryResult(ticket, succeeded = true, receiptScope = owner.scope)
    }

    /**
     * Generation-gated completion for offline recovery practice.
     * Drops late callbacks from older attempts or foreign scopes without altering active state.
     */
    fun retryResult(
        ticket: Int,
        succeeded: Boolean,
        receiptScope: String? = owner.scope,
        faultOnFailure: RecoveryFault = RecoveryFault.STORAGE_CORRUPT,
    ): Boolean {
        if (!active()) {
            staleCallbacksDropped++
            return false
        }
        if (page != RecoveryPage.RETRYING || ticket != attempt || receiptScope != owner.scope) {
            staleCallbacksDropped++
            return false
        }
        if (succeeded) {
            storageFault = RecoveryFault.NONE
            page = RecoveryPage.RETRIED
        } else {
            storageFault = faultOnFailure
            page = if (faultOnFailure == RecoveryFault.EXPIRED) RecoveryPage.EXPIRED else RecoveryPage.FAILED
        }
        return succeeded
    }

    /** Simulates a local storage fault during recovery; never grants access or fakes sign-in. */
    fun simulateStorageFault(fault: RecoveryFault) {
        if (!active()) return
        attempt++
        wake.pause()
        storageFault = fault
        page = if (fault == RecoveryFault.EXPIRED) RecoveryPage.EXPIRED else RecoveryPage.FAILED
    }

    fun book() {
        if (active() && page in setOf(RecoveryPage.FAILED, RecoveryPage.RETRIED)) {
            previous = page
            page = RecoveryPage.BOOK
        }
    }

    fun wake() {
        if (active() && page == RecoveryPage.RETRIED) page = RecoveryPage.WAKING
    }

    fun back() {
        if (!active()) return
        when (page) {
            RecoveryPage.RETRYING -> {
                attempt++ // Invalidate any in-flight callback from the cancelled retry.
                page = RecoveryPage.FAILED
            }
            RecoveryPage.BOOK -> page = previous
            RecoveryPage.WAKING -> {
                wake.pause()
                page = RecoveryPage.RETRIED
            }
            else -> Unit
        }
    }

    fun expire(close: () -> Unit) {
        if (!active()) return
        attempt++
        wake.pause()
        storageFault = RecoveryFault.EXPIRED
        page = RecoveryPage.EXPIRED
        close()
    }

    fun welcome() {
        if (page == RecoveryPage.EXPIRED) page = RecoveryPage.WELCOME
    }

    fun exit(leave: () -> Unit) {
        if (page == RecoveryPage.EXITED) return
        attempt++
        wake.pause()
        page = RecoveryPage.EXITED
        leave()
    }

    // Finishing an animation only reveals a button. Only that explicit action can return
    // to the already active local example. It cannot resume an expired client.
    fun returnToDemo(open: () -> Unit) {
        if (active() && page == RecoveryPage.WAKING && wake.turn.step == WakeStep.DONE) exit(open)
    }
}
