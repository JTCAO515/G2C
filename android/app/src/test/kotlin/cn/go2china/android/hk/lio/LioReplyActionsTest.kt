package cn.go2china.android.hk.lio

import cn.go2china.android.hk.core.*
import cn.go2china.android.journey.*
import com.google.gson.JsonNull
import org.junit.Assert.*
import org.junit.Rule
import org.junit.Test
import org.junit.rules.TemporaryFolder
import java.io.IOException

class LioReplyActionsTest {
    @get:Rule val temp = TemporaryFolder()
    private val client = Fake()
    private val running = LioMessage("m", "北京", "", "answering", null, null, emptyList())
    private val done = LioMessage("m", "北京", "北京", "completed", null, null, emptyList())
    private fun chatService() = LioChat(client, temp.root)
    private fun timeline(message: LioMessage) = LioPage(chat, listOf(message), null, client)
    private fun details(message: LioMessage = running) = chatService().details(timeline(message), message)

    private fun travel() = reference(2).apply {
        addProperty("conversation_id", chat)
        addProperty("context_kind", "travel")
        addProperty("context_id", "a".repeat(32))
        addProperty("context_version", 1)
    }

    private fun display(status: String = "running", high: Long = 2) = envelope().apply {
        addProperty("version", "RUN-display.6")
        addProperty("source_state", "retained")
        add("reference", travel())
        add("snapshot", binding().apply {
            addProperty("conversation_id", chat)
            addProperty("event_highwater", high)
            addProperty("status", status)
            addProperty("text", "presentation is not a run id")
            addProperty("text_state", if (status == "completed") "complete" else "partial")
        })
    }

    @Test fun localHelpOnlyForTheSelectedCompletedReply() {
        val service = chatService()
        client.handle = {
            assertEquals("GET", it.method)
            assertEquals("/v4/lio/local-support-action?conversation_id=$chat&message_id=m", it.path)
            ok("""{"version":"LIO-local-support-action.1","conversation_id":"$chat","message_id":"m","action":null}""")
        }
        assertFalse(service.supportOffered(timeline(done), done))
        invalid { service.supportOffered(timeline(running), running) }
        invalid { service.supportOffered(timeline(running), done) }
        invalid { LioChat(Fake(), temp.root).supportOffered(timeline(done), done) }
        assertEquals(1, client.requests.size)
        client.handle = {
            ok("""{"version":"LIO-local-support-action.1","conversation_id":"$chat","message_id":"m","action":"open_local_support"}""")
        }
        assertTrue(service.supportOffered(timeline(done), done))
    }

    @Test fun verifyOriginalThenUseOnlyTravelRoutes() {
        client.handle = {
            assertEquals("GET", it.method)
            assertEquals("/v6/run-display?message_id=m", it.path)
            ok(display().toString())
        }
        val run = details()
        assertTrue(run.active)
        client.handle = {
            assertEquals("/v2/run-events?message_id=m", it.path)
            assertEquals("0", it.headers["Last-Event-ID"])
            HkResponse(200, "event: status\nid: 0\ndata: {\"status\":\"running\"}\n\n".toByteArray(),
                mapOf("Content-Type" to "text/event-stream"))
        }
        run.progress()
        var outcome = "not_requested"
        client.handle = {
            assertEquals("/v3/run-draft-status?message_id=m", it.path)
            ok(binding().apply {
                addProperty("conversation_id", chat)
                addProperty("request_id", "r")
                addProperty("version", "RUN-draft-status.3")
                addProperty("event_highwater", 2)
                addProperty("run_status", "running")
                addProperty("draft_outcome", outcome)
                addProperty("budget_exhausted_stage", "none")
                add("reference", travel())
            }.toString())
        }
        assertEquals("not_requested", run.draft().outcome)
        outcome = "published"
        invalid { run.draft() }
        client.handle = {
            assertEquals("POST", it.method)
            assertEquals("/v2/run-cancellations", it.path)
            assertEquals("RUN-cancel.2", response(it.body!!).only("version message_id").text("version"))
            ok(envelope().apply {
                addProperty("version", "RUN-cancel.2")
                addProperty("message_id", "m")
                addProperty("run_id", "run")
                addProperty("status", "cancelled")
                addProperty("event_highwater", 3)
                add("reference", travel())
            }.toString())
        }
        run.stop()
        assertEquals("cancelled", run.status)
        invalid { run.stop() }
        invalid { run.progress() }
        assertEquals(1, client.requests.count { it.method == "POST" })
        assertTrue(temp.root.listFiles()!!.isEmpty())
    }

    @Test fun lostStopMustReconcileAfterReopen() {
        client.handle = { ok(display().toString()) }
        val old = details()
        client.handle = { throw IOException() }
        assertThrows(IOException::class.java) { old.stop() }
        client.handle = { ok(display().toString()) }
        val reopened = details()
        assertTrue(reopened.checkingStop)
        invalid { reopened.stop() }
        invalid { reopened.progress() }
        client.handle = { ok(display("completed", 4).toString()) }
        reopened.refresh()
        assertFalse(reopened.checkingStop)
        assertEquals("completed", reopened.status)
        assertEquals(1, client.requests.count { it.method == "POST" })
        assertTrue(temp.root.listFiles()!!.isEmpty())
    }

    @Test fun rejectCrossAccountStaleOrUnsupportedOriginals() {
        invalid { LioChat(Fake(), temp.root).details(timeline(running), running) }
        invalid { chatService().details(timeline(done), running) }
        assertTrue(client.requests.isEmpty())
        val bad = listOf(
            display().apply { add("reference", JsonNull.INSTANCE) },
            display().apply { addProperty("source_state", "erased") },
            display().apply { getAsJsonObject("reference").addProperty("message_version", "MESSAGE-send.4") },
            display().apply { getAsJsonObject("reference").addProperty("message_id", "other") },
            display().apply { getAsJsonObject("reference").addProperty("conversation_id", "other") },
            display().apply { getAsJsonObject("snapshot").addProperty("run_id", "other") },
            display().apply { getAsJsonObject("snapshot").addProperty("generation", "other") },
            display().apply { getAsJsonObject("snapshot").addProperty("message_sequence", 3) },
        )
        for (r in bad) {
            client.handle = { ok(r.toString()) }
            invalid { details() }
        }
        client.handle = { ok(display().toString()) }
        invalid { details(done) }
        client.handle = { client.active = false; ok(display().toString()) }
        assertThrows(HkSessionLost::class.java) { details() }
        assertTrue(client.requests.all { it.method == "GET" && it.path.startsWith("/v6/run-display?") })
    }

    @Test fun v4NativeSectionsMatchPlainAnswerWithoutCapabilityNegotiation() {
        val item = response(row("m").toByteArray())
        item.add("segments", com.google.gson.JsonArray().apply {
            add(response("""{"purpose":"direction","text":"Beijing"}""".toByteArray()))
        })
        item.add("question_groups", com.google.gson.JsonArray().apply {
            add(response("""{"factor_key":"interests","question":"Which?","multiple":true,"options":[
                {"id":"interests.a","display_text":"Food","send_text":"private A"},
                {"id":"interests.b","display_text":"Arts","send_text":"private B"},
                {"id":"interests.c","display_text":"Hikes","send_text":"private C"}]}""".toByteArray()))
        })
        item.add("exits", com.google.gson.JsonArray().apply {
            add(response("""{"id":"plan_now","display_text":"Make a plan","send_text":"private D"}""".toByteArray()))
        })
        item.addProperty("answer", "Beijing\n\nWhich?\nFood / Arts / Hikes\n\nMake a plan")
        client.handle = {
            assertEquals("/v4/lio/timeline", it.path)
            assertTrue(it.headers.isEmpty())
            ok(page(item.toString()))
        }
        val message = chatService().page().messages.single()
        assertEquals(listOf(ReplySection.Kind.Emphasis, ReplySection.Kind.Question, ReplySection.Kind.Exits),
            message.sections.map { it.kind })
        assertEquals(listOf("Food", "Arts", "Hikes"), message.sections[1].choices)
        assertEquals(message.answer, message.sections.joinToString("\n\n") { it.plainText() })
        assertEquals(1, client.requests.size)
        item.addProperty("answer", "Other")
        invalid { chatService().page() }
        assertTrue(client.requests.all { it.method == "GET" })
        assertEquals("/v2/lio/timeline", LioWire.timeline(version = 2).path)
        assertTrue(LioWire.decodeTimeline(page(row("m")).toByteArray()).messages.single().sections.isEmpty())
    }
}
