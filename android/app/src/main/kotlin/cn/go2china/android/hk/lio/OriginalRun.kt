package cn.go2china.android.hk.lio

import cn.go2china.android.hk.core.*
import cn.go2china.android.journey.*
import com.google.gson.JsonObject
import java.io.IOException
import java.util.concurrent.atomic.AtomicLong

private val terminal = setOf("completed", "failed", "context_invalid", "unknown", "cancelled")
private val statuses = terminal + setOf("queued", "running")
internal class Display(val status: String, val text: String, val highwater: Long, val source: String?)
internal class DraftStatus(val status: String, val outcome: String, val budgetStage: String?, val highwater: Long)
internal class Events(val status: String, val text: String, val offset: Int)

/** Ownership and version come from the original MESSAGE receipt, never a Lio envelope version.
 * A cancellation invalidates reads already in flight. Lost cancellation -> read display only. */
internal class OriginalRun(private val original: Accepted) {
    private val client = original.client
    private val version = original.version
    private val epoch = AtomicLong()
    private var highwater = -1L
    private var lastStatus: String? = null
    private var streamText = ""

    companion object {
        // The Lio receipt contains no run ID. Read both sides of the binding under the
        // same session and check them before allowing any original-run operation.
        fun fromLio(client: HkClient, page: LioPage, message: LioMessage): Pair<OriginalRun, String> {
            require(page.session === client && message in page.messages)
            val conversation = requireNotNull(page.conversationId)
            val r = client.exchange(HkRequest("GET", query("/v6/run-display", "message_id" to message.messageId),
                maxResponseBytes = 400000))
            val ref = r.field("reference").obj()
            // cj_message.demo_dialogue._receive uses a travel-bound MESSAGE-send.2,
            // even when the *outer* protocol is LIO-message.4.
            require(ref.text("message_version") == "MESSAGE-send.2" && ref.text("context_kind") == "travel")
            require(ref.text("context_id").matches(Regex("[0-9a-f]{32}")))
            val fields = JsonObject()
            for (name in ORIGINAL_FIELDS.split(' ')) fields.add(name, ref.field(name))
            val accepted = Accepted(client, fields, 2)
            require(accepted.chat == conversation && accepted.message == message.messageId)
            val run = OriginalRun(accepted)
            val display = run.decodeDisplay(r, 6, run.epoch.incrementAndGet())
            require(message.pending || display.status in terminal)
            return run to display.status
        }
    }

    private fun read(path: String) = client.exchange(HkRequest("GET",
        query(path, "message_id" to original.message), maxResponseBytes = 400000))

    @Synchronized private fun commit(ticket: Long, status: String, high: Long) {
        client.current()
        if (ticket != epoch.get()) throw IOException("Superseded read")
        require(status in statuses && high >= highwater)
        require(lastStatus !in terminal || status == lastStatus)
        require(high != highwater || status == lastStatus)
        highwater = high
        lastStatus = status
    }

    fun display(humanHistory: Boolean = false): Display {
        val wire = if (humanHistory) 6 else version
        val ticket = epoch.incrementAndGet()
        return decodeDisplay(read("/v$wire/run-display"), wire, ticket)
    }

    private fun decodeDisplay(r: JsonObject, wire: Int, ticket: Long): Display {
        val keys = "request_id snapshot"
        r.only(when (wire) {
            1 -> keys
            6 -> "$keys version reference source_state"
            else -> "$keys version reference"
        })
        val source = if (wire == 1) null else {
            require(r.text("version") == "RUN-display.$wire")
            original.reference(r, wire == 6)
        }
        val s = r.field("snapshot").obj().only(
            "conversation_id generation message_id run_id message_sequence status event_highwater text text_state")
        original.bind(s)
        val status = s.text("status")
        require(s.text("text_state") == if (status == "completed") "complete" else "partial")
        val text = s.rawString("text")
        require(text.toByteArray().size <= 200000)
        val high = s.numberAt("event_highwater")
        require(if (status == "queued") high == 0L && text.isEmpty() else high > 0)
        commit(ticket, status, high)
        return Display(status, text, high, source)
    }

    fun draftStatus(wire: Int = version + 1): DraftStatus {
        require(wire == version + 1 || wire == 1 && version == 1)
        val ticket = epoch.incrementAndGet()
        val r = read("/v$wire/run-draft-status")
        val base = "request_id version conversation_id generation message_id run_id message_sequence event_highwater run_status draft_outcome"
        r.only(when (wire) {
            1 -> base
            2 -> "$base budget_exhausted_stage"
            else -> "$base budget_exhausted_stage reference"
        })
        require(r.text("version") == "RUN-draft-status.$wire")
        original.bind(r)
        if (wire >= 3) original.reference(r)
        val outcome = r.text("draft_outcome")
        require(outcome in setOf("not_requested", "not_recorded", "published", "validation_failed",
            "provider_failed", "provider_unknown") || (wire >= 2 && outcome == "budget_exhausted"))
        val stage = if (wire == 1) null else r.text("budget_exhausted_stage").also {
            require(it in setOf("none", "answer", "draft"))
        }
        val status = r.text("run_status")
        val high = r.numberAt("event_highwater")
        commit(ticket, status, high)
        return DraftStatus(status, outcome, stage, high)
    }

    // Call only from an explicit stop. Already completed, unknown and cancelled are different outcomes.
    fun cancel(): String {
        val ticket = synchronized(this) {
            require(lastStatus !in terminal && original.cancellationStarted.compareAndSet(false, true))
            epoch.incrementAndGet()
        }
        val bytes = JsonObject().apply {
            addProperty("version", "RUN-cancel.$version")
            addProperty("message_id", original.message)
        }.toString().toByteArray()
        val r = client.exchange(HkRequest("POST", "/v$version/run-cancellations", bytes, "application/json"))
        val base = "request_id message_id run_id status event_highwater"
        r.only(if (version == 1) base else "$base version reference")
        require(r.text("message_id") == original.message && r.text("run_id") == original.run)
        if (version > 1) {
            require(r.text("version") == "RUN-cancel.$version")
            original.reference(r)
        }
        val status = r.text("status")
        require(status in terminal)
        commit(ticket, status, r.numberAt("event_highwater", 1))
        return status
    }

    // core returns one bounded SSE response, not live chunks. Commit only a complete, contiguous batch.
    fun events(): Events {
        require(version in 1..2)
        val ticket: Long
        val prefix: String
        synchronized(this) {
            require(!original.cancellationStarted.get() && lastStatus !in terminal)
            ticket = epoch.incrementAndGet()
            prefix = streamText
        }
        var offset = prefix.toByteArray().size
        val reply = client.call(HkRequest("GET", query("/v$version/run-events", "message_id" to original.message),
            headers = mapOf("Accept" to "text/event-stream", "Last-Event-ID" to offset.toString()),
            maxResponseBytes = 2_000_000))
        if (reply.status != 200) throw HkFailure(reply.status)
        require(reply.header("Content-Type")?.substringBefore(';') == "text/event-stream")
        val frames = reply.body.decodeToString(throwOnInvalidSequence = true).replace("\r\n", "\n")
        require(frames.endsWith("\n\n"))
        val text = StringBuilder(prefix)
        var status: String? = null
        for (frame in frames.dropLast(2).split("\n\n")) {
            val lines = frame.lines()
            require(status !in terminal && lines.size == 3 && lines[1].startsWith("id: ") && lines[2].startsWith("data: "))
            val data = response(lines[2].drop(6).toByteArray())
            when (lines[0]) {
                "event: delta" -> {
                    val delta = data.only("text").rawString("text")
                    require(delta.isNotEmpty())
                    offset += delta.toByteArray().size
                    require(offset <= 200000)
                    text.append(delta)
                }
                "event: status" -> {
                    status = data.only("status").text("status")
                    if (status == "unavailable") throw IOException("Read original display")
                    require(status in statuses)
                }
                else -> throw IllegalArgumentException()
            }
            require(lines[1] == "id: $offset")
        }
        val batch = Events(requireNotNull(status), text.toString(), offset)
        synchronized(this) {
            client.current()
            if (ticket != epoch.get() || original.cancellationStarted.get()) throw IOException("Superseded stream")
            streamText = batch.text
            lastStatus = batch.status
        }
        return batch
    }
}
