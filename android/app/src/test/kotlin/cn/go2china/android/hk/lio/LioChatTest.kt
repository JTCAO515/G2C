package cn.go2china.android.hk.lio

import cn.go2china.android.hk.core.*
import cn.go2china.android.journey.*
import org.junit.Assert.*
import org.junit.Rule
import org.junit.Test
import org.junit.rules.TemporaryFolder
import java.io.IOException

internal class Fake(override val scope: String = "owner") : HkClient {
    var active = true
    val requests = mutableListOf<HkRequest>()
    var handle: (HkRequest) -> HkResponse = { error("Unexpected request") }
    override fun isCurrent() = active
    override fun execute(request: HkRequest): HkResponse {
        requests += request
        return handle(request)
    }
}
internal fun ok(value: String) = HkResponse(200, value.toByteArray())

internal fun emptyTimeline() = ok("""{"version":"LIO-timeline.4","conversation_id":null,"messages":[],"next_before":null}""")
private fun lookup(value: String) = ok("""{"version":"LIO-message-lookup.4","receipt":$value}""")
private fun HkRequest.id() = response(requireNotNull(body)).text("message_id")

class LioChatTest {
    @get:Rule val temp = TemporaryFolder()
    private val a = Fake()
    private val emptyPage = LioPage(null, emptyList(), null, a)
    private fun service(client: Fake = a) = LioChat(client, temp.root)

    @Test fun lostReceiptRestartAndAccountSwitch() {
        a.handle = { throw IOException() }
        assertThrows(IOException::class.java) { service().send("private question", "en", emptyPage) }
        val post = a.requests.single()
        assertEquals("POST", post.method)
        assertEquals("application/octet-stream", post.contentType)
        val id = post.id()
        assertFalse(temp.root.listFiles()!!.single().readText().contains("private question"))
        assertEquals(LioChat.Notice.Unknown, service().send("again", "en", emptyPage).notice)
        val b = Fake("b")
        b.handle = { assertEquals("/v4/lio/timeline", it.path); emptyTimeline() }
        assertNull(service(b).refresh().page!!.conversationId)
        val key = "/v4/lio/messages?message_id=$id&input_sha256=" + digest(post.body!!)
        a.handle = { assertEquals(key, it.path); lookup("null") }
        assertEquals(LioChat.Notice.Unknown, service().refresh().notice)
        a.handle = { HkResponse(409, byteArrayOf()) }
        assertEquals(LioChat.Notice.Conflict, service().refresh().notice)
        a.handle = { lookup(receipt("different")) }
        invalid { service().refresh() }
        a.handle = { if (it.path == key) lookup(receipt(id)) else ok(page(row(id))) }
        assertEquals(id, service().refresh().page!!.messages.single().messageId)
        assertEquals(1, a.requests.count { it.method == "POST" })
        assertTrue(temp.root.listFiles()!!.isEmpty())
    }

    @Test fun revokedBeforeAndAfterDispatch() {
        a.handle = { a.active = false; ok(receipt(it.id())) }
        assertThrows(HkSessionLost::class.java) { service().send("北京", "zh", emptyPage) }
        assertThrows(HkSessionLost::class.java) { service().refresh() }
        assertEquals(1, a.requests.size)
        val next = Fake()
        next.handle = { assertEquals("GET", it.method); lookup("null") }
        assertEquals(LioChat.Notice.Unknown, service(next).refresh().notice)
    }

    @Test fun acceptedAndQuotaAreDistinct() {
        a.handle = { HkResponse(429, """{"failure":"quota"}""".toByteArray()) }
        assertEquals(LioChat.Notice.Quota, service().send("北京", "zh", emptyPage).notice)
        var id = ""
        a.handle = {
            if (it.method == "POST") {
                id = it.id()
                ok(receipt(id))
            } else {
                assertEquals("/v4/lio/timeline", it.path)
                ok(page(row(id).replace("completed", "failed").replace("\"failure\":null", "\"failure\":\"quota\"")))
            }
        }
        val view = service().send("北京", "zh", LioPage(null, emptyList(), null, a))
        assertEquals(LioChat.Notice.Ready, view.notice)
        assertEquals("quota", view.page!!.messages.single().failure)
    }

    @Test fun unknownNeverGrantsNewQuestion() {
        a.handle = { HkResponse(503, byteArrayOf()) }
        assertEquals(LioChat.Notice.Unknown, service().send("北京", "zh", emptyPage).notice)
        a.handle = { lookup("null") }
        assertEquals(LioChat.Notice.Unknown, service().send("北京", "zh", emptyPage).notice)
        val file = temp.root.listFiles()!!.single()
        file.writeText("{}")
        invalid { service().refresh() }
        assertEquals(1, a.requests.size)
    }

    @Test fun statusAndSupportBindToOriginal() {
        val status = """{"version":"LIO-timeline-status.1","conversation_id":"$chat","latest":{"message_id":"a","position":2,"revision":0,"settled":false}}"""
        a.handle = { assertEquals("/v4/lio/timeline/status?conversation_id=$chat", it.path); ok(status) }
        assertFalse(service().probe(chat)!!.settled)
        a.handle = { ok(status.replace("false", "0")) }
        invalid { service().probe(chat) }
        a.handle = { HkResponse(404, byteArrayOf()) }
        assertEquals(404, assertThrows(HkFailure::class.java) { service().probe(null) }.status)
        val offered = """{"version":"LIO-local-support-action.1","conversation_id":"$chat","message_id":"a","action":"open_local_support"}"""
        a.handle = { assertEquals("/v4/lio/local-support-action?conversation_id=$chat&message_id=a", it.path); ok(offered) }
        assertTrue(service().supportOffered(chat, "a"))
        a.handle = { ok(offered) }
        invalid { service().supportOffered(chat, "b") }
        a.handle = { ok(offered.replace("open_local_support","call")) }
        invalid { service().supportOffered(chat, "a") }
    }

    @Test fun progressReusesUnchangedSnapshotAndRejectsOtherSession() {
        val service = service()
        val current = LioPage(chat, emptyList(), null, a)
        val other = Fake("other")
        invalid { service(other).send("北京", "zh", current) }
        assertTrue(other.requests.isEmpty())
        assertEquals(LioChat.Notice.InvalidInput, service.send(" ".repeat(20000), "en", current).notice)
        assertTrue(a.requests.isEmpty())
        var revision = 3
        a.handle = {
            if (it.path.contains("/status?")) {
                ok("""{"version":"LIO-timeline-status.1","conversation_id":"$chat","latest":{"message_id":"m","revision":$revision,"position":1,"settled":false}}""")
            } else ok(page(row("m").replace("completed","answering")))
        }
        val fetched = service.progress(current).page!!
        assertTrue(fetched.messages.single().pending)
        assertSame(fetched, service.progress(fetched).page)
        assertEquals(1, a.requests.count { it.path == "/v4/lio/timeline" })
        revision = 2
        invalid { service.progress(fetched) }
    }

    @Test fun originalOnOlderPageSettlesWithoutReplay() {
        val chatService = service()
        var id = ""
        a.handle = {
            when {
                it.method == "POST" -> {
                    id = it.id()
                    ok(receipt(id))
                }
                it.path == "/v4/lio/timeline" -> ok(page(row("later")).replace("\"next_before\":null", "\"next_before\":\"later\""))
                else -> {
                    assertEquals("/v4/lio/timeline?conversation_id=$chat&before=later", it.path)
                    ok(page(row(id)))
                }
            }
        }
        assertEquals(LioChat.Notice.Ready, chatService.send("北京", "zh", emptyPage).notice)
        assertEquals(LioChat.Notice.Unknown, chatService.send("北京", "zh", emptyPage).notice)
        assertEquals(1, a.requests.count { it.method == "POST" })
    }
}
