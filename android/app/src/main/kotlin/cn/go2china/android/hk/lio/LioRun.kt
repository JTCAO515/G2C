package cn.go2china.android.hk.lio

import cn.go2china.android.hk.core.HkClient
import java.io.File
import java.io.IOException

// Expose only status, never raw RUN output. Only the Lio timeline projects a traveler-safe answer.
internal class LioRun(
    private val client: HkClient, private val run: OriginalRun, initial: String, dir: File, mid: String,
) {
    // A lost cancellation survives leaving the screen. Reopen through a fresh verified v6 display.
    private val marker = File(dir, "lio-stop-" + digest(client.scope.toByteArray()) + "-" + digest(mid.toByteArray()))
    var status = initial
        private set
    val active get() = status == "queued" || status == "running"
    var checkingStop = marker.exists()
        private set

    init {
        if (!active && checkingStop) clearStop()
    }

    private fun clearStop() {
        client.current()
        if (!marker.delete() && marker.exists()) throw IOException("Cannot settle stop")
        checkingStop = false
    }

    fun progress() {
        require(active && !checkingStop)
        status = run.events().status
    }

    fun draft(): DraftStatus {
        require(!checkingStop)
        return run.draftStatus().also {
            // The inner dialogue command has creation_intent=none. This cannot attest a proposal.
            require(it.outcome == "not_requested" && it.budgetStage != "draft")
            status = it.status
        }
    }

    fun stop() {
        require(active && !checkingStop)
        client.current()
        checkingStop = true
        if (!marker.createNewFile()) throw IOException("Check original stop")
        status = run.cancel()
        clearStop()
    }

    fun refresh() {
        status = run.display(humanHistory = true).status
        if (!active && checkingStop) clearStop()
    }
}
