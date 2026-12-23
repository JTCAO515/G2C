package cn.go2china.android.hk.auth

import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.setValue
import cn.go2china.android.hk.core.HkClient

// Probe-only presentation states. No grant, token, network request or sign-in callback.
internal enum class RecoveryPage { FAILED, RETRYING, RETRIED, BOOK, WAKING, EXPIRED, WELCOME, EXITED }

internal class RecoveryPractice(private val owner: HkClient) {
    var page by mutableStateOf(if (owner.isCurrent()) RecoveryPage.FAILED else RecoveryPage.EXPIRED)
        private set
    private var previous = RecoveryPage.FAILED
    private var attempt = 0
    val wake = WakeSequence { page == RecoveryPage.WAKING && owner.isCurrent() }

    private fun active(): Boolean {
        if (page in setOf(RecoveryPage.EXPIRED, RecoveryPage.WELCOME, RecoveryPage.EXITED)) return false
        if (!owner.isCurrent()) {
            wake.pause()
            page = RecoveryPage.EXPIRED
            return false
        }
        return true
    }

    fun retry() {
        if (active() && page == RecoveryPage.FAILED) {
            attempt++
            page = RecoveryPage.RETRYING
        }
    }

    fun retryTicket() = attempt

    fun finishRetry(ticket: Int) {
        if (active() && page == RecoveryPage.RETRYING && ticket == attempt) page = RecoveryPage.RETRIED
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
            RecoveryPage.RETRYING -> page = RecoveryPage.FAILED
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
        wake.pause()
        page = RecoveryPage.EXPIRED
        close()
    }

    fun welcome() {
        if (page == RecoveryPage.EXPIRED) page = RecoveryPage.WELCOME
    }

    fun exit(leave: () -> Unit) {
        if (page == RecoveryPage.EXITED) return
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
