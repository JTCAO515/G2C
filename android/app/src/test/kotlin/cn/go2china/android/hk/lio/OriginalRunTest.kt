package cn.go2china.android.hk.lio

import cn.go2china.android.hk.core.*
import cn.go2china.android.journey.*
import com.google.gson.JsonNull
import org.junit.Assert.*
import org.junit.Test
import java.io.IOException

class OriginalRunTest {
    private val client = Fake()
    private fun runFor(v: Int) = OriginalRun(Accepted(client, original(), v))

    private fun display(v: Int, status: String, human: Boolean = false) = envelope().apply {
        add("snapshot", binding().apply {
            addProperty("status", status)
            addProperty("text_state", if (status == "completed") "complete" else "partial")
            addProperty("text", "answer")
            addProperty("event_highwater", 4)
        })
        if (human || v > 1) {
            addProperty("version", "RUN-display.${if (human) 6 else v}")
            add("reference", if (v == 1) JsonNull.INSTANCE else reference(v))
        }
        if (human) addProperty("source_state", if (v == 1) "not_applicable" else "retained")
    }

    private fun cancellation(v: Int, status: String) = envelope().apply {
        addProperty("message_id", "m")
        addProperty("run_id", "run")
        addProperty("event_highwater", 5)
        addProperty("status", status)
        if (v > 1) {
            addProperty("version", "RUN-cancel.$v")
            add("reference", reference(v))
        }
    }

    @Test fun displayAndDraftByOriginalVersion() {
        for (v in 1..4) {
            val run = runFor(v)
            for (human in listOf(false, true)) {
                client.handle = {
                    assertEquals("/v${if (human) 6 else v}/run-display?message_id=m", it.path)
                    ok(display(v, "completed", human).toString())
                }
                assertEquals("answer", run.display(human).text)
            }
            for (wire in if (v == 1) listOf(1, 2) else listOf(v + 1)) {
                val status = binding().apply {
                    addProperty("request_id", "r")
                    addProperty("version", "RUN-draft-status.$wire")
                    addProperty("event_highwater", 4)
                    addProperty("run_status", "completed")
                    addProperty("draft_outcome", "not_requested")
                    if (wire > 1) addProperty("budget_exhausted_stage", "none")
                    if (wire > 2) add("reference", reference(v))
                }
                client.handle = {
                    assertEquals("/v$wire/run-draft-status?message_id=m", it.path)
                    ok(status.toString())
                }
                assertEquals("not_requested", run.draftStatus(wire).outcome)
                status.addProperty("run_id", "other")
                invalid { run.draftStatus(wire) }
            }
            invalid { run.cancel() }
        }
    }

    @Test fun erasureAndTerminalChecks() {
        val r = display(4, "completed", true)
        client.handle = { ok(r.toString()) }
        r.addProperty("source_state", "erased")
        invalid { runFor(4).display(true) }
        r.add("reference", JsonNull.INSTANCE)
        val run = runFor(4)
        assertEquals("erased", run.display(true).source)
        client.handle = { ok(display(4, "completed", true).toString()) }
        invalid { run.display(true) }
        client.handle = { ok(r.toString()) }
        r.getAsJsonObject("snapshot").addProperty("text_state", "partial")
        invalid { runFor(4).display(true) }
    }

    @Test fun cancellationRetiresLateReadAndPreservesUnknown() {
        for (v in 1..4) {
            val run = runFor(v)
            client.handle = {
                if (it.method == "POST") {
                    assertEquals("/v$v/run-cancellations", it.path)
                    assertEquals("application/json", it.contentType)
                    assertEquals("RUN-cancel.$v", response(it.body!!).text("version"))
                    ok(cancellation(v, "cancelled").toString())
                } else {
                    assertEquals("cancelled", run.cancel())
                    ok(display(v, "running").toString())
                }
            }
            assertThrows(IOException::class.java) { run.display() }
            invalid { run.cancel() }
            client.handle = { ok(display(v, "completed").toString()) }
            invalid { run.display() }
        }
        val run = runFor(4)
        client.handle = { throw IOException() }
        assertThrows(IOException::class.java) { run.cancel() }
        invalid { run.cancel() }
        client.handle = { ok(display(4, "unknown").toString()) }
        assertEquals("unknown", run.display().status)
        client.handle = { ok(cancellation(4, "completed").toString()) }
        assertEquals("completed", runFor(4).cancel())
    }

    private fun events(offset: Int, text: String, status: String) = HkResponse(200,
        ("event: delta\nid: $offset\ndata: {\"text\":\"$text\"}\n\n" +
            "event: status\nid: $offset\ndata: {\"status\":\"$status\"}\n\n").toByteArray(),
        mapOf("Content-Type" to "text/event-stream; charset=utf-8"))

    @Test fun streamUsesUtf8OffsetsAndRejectsReplay() {
        for (v in 1..2) {
            val run = runFor(v)
            client.handle = {
                assertEquals("GET", it.method)
                assertEquals("/v$v/run-events?message_id=m", it.path)
                assertEquals("0", it.headers["Last-Event-ID"])
                events(3, "北", "running")
            }
            assertEquals(3, run.events().offset)
            client.handle = {
                assertEquals("3", it.headers["Last-Event-ID"])
                events(3, "北", "running")
            }
            invalid { run.events() }
            client.handle = { events(6, "京", "completed") }
            assertEquals("北京", run.events().text)
            invalid { run.events() }
        }
        invalid { runFor(4).events() }
        client.handle = { client.active = false; events(3, "北", "running") }
        assertThrows(HkSessionLost::class.java) { runFor(2).events() }
    }
}
