package cn.go2china.android.hk.lio

import cn.go2china.android.hk.core.*
import cn.go2china.android.hk.lio.LegacyLioMessage.Result
import cn.go2china.android.journey.response
import cn.go2china.android.journey.text
import org.junit.Assert.*
import org.junit.Test
import java.io.IOException

class LegacyLioMessageTest {
    private val client = Fake()
    private fun prepare(v: Int) = LegacyLioMessage.prepare(client, v, "北京", "zh", chat)
    private fun lookup(v: Int, value: String) =
        ok("""{"version":"LIO-message-lookup.$v","receipt":$value}""")

    @Test fun explicitPostOncePerVersion() {
        for (v in 1..3) {
            val action = prepare(v)
            client.handle = {
                assertEquals("POST", it.method)
                assertEquals("/v$v/lio/messages", it.path)
                assertEquals("application/octet-stream", it.contentType)
                assertArrayEquals(action.original.bytes, it.body)
                val body = response(it.body!!).only("version message_id text locale")
                assertEquals("LIO-message.$v", body.text("version"))
                ok(receipt(body.text("message_id"), v))
            }
            assertEquals(chat, (action.send() as Result.Accepted).conversationId)
            assertThrows(IllegalStateException::class.java) { action.send() }
            assertEquals(chat, (action.lookup() as Result.Accepted).conversationId)
        }
        invalid { prepare(4) }
        assertEquals(3, client.requests.size)
    }

    @Test fun lostWriteChecksOnlyTheOriginalVersion() {
        for (v in 1..3) {
            val action = prepare(v)
            client.handle = { throw IOException() }
            assertSame(Result.Unknown, action.send())
            val original = action.original
            client.handle = {
                assertEquals("GET", it.method)
                assertNull(it.body)
                assertEquals("/v$v/lio/messages?message_id=${original.messageId}&input_sha256=${original.digest}", it.path)
                lookup(v, "null")
            }
            assertSame(Result.Unknown, action.lookup())
            assertThrows(IllegalStateException::class.java) { action.send() }
            if (v > 1) {
                client.handle = { lookup(v, receipt(original.messageId, v)) }
                assertEquals(chat, (action.lookup() as Result.Accepted).conversationId)
            }
        }
        assertEquals(3, client.requests.count { it.method == "POST" })
        assertEquals(4, client.requests.count { it.method == "GET" })
        assertFalse(client.requests.any { it.method == "GET" && it.path.startsWith("/v1/") })
    }

    @Test fun restartPreservesExactBytesAndCannotPost() {
        for (v in 2..3) {
            val bytes = """{ "text":"北京", "locale":"zh", "version":"LIO-message.$v", "message_id":"a +&" }""".toByteArray()
            val restored = LioSend.restore("a +&", bytes, v)
            invalid { LegacyLioMessage.recover(client, "other", restored) }
            val action = LegacyLioMessage.recover(client, client.scope, restored, chat)
            assertThrows(IllegalStateException::class.java) { action.send() }
            client.handle = {
                assertEquals("GET", it.method)
                assertEquals("/v$v/lio/messages?message_id=a%20%2B%26&input_sha256=${digest(bytes)}", it.path)
                lookup(v, receipt("a +&", v))
            }
            assertEquals(chat, (action.lookup() as Result.Accepted).conversationId)
        }
        assertEquals(2, client.requests.size)
    }

    @Test fun badReceiptsDoNotUnlockReplay() {
        for (v in 1..3) {
            val action = prepare(v)
            val id = action.original.messageId
            client.handle = { ok(receipt(id, v + 1)) }
            invalid { action.send() }
            assertThrows(IllegalStateException::class.java) { action.send() }
            if (v == 1) {
                assertSame(Result.Unknown, action.lookup())
                continue
            }
            client.handle = { lookup(v + 1, receipt(id, v)) }
            invalid { action.lookup() }
            client.handle = { lookup(v, receipt("other", v)) }
            invalid { action.lookup() }
            client.handle = { lookup(v, receipt(id, v).replace(chat, "lio-dialogue-" + "b".repeat(32))) }
            invalid { action.lookup() }
            client.handle = { HkResponse(409, byteArrayOf()) }
            assertSame(Result.Conflict, action.lookup())
        }
        assertEquals(3, client.requests.count { it.method == "POST" })
    }

    @Test fun quotaBusyAndLateSessionResults() {
        client.handle = { HkResponse(429, """{"failure":"quota"}""".toByteArray()) }
        assertSame(Result.Quota, prepare(1).send())
        val busy = prepare(2)
        client.handle = { HkResponse(503, """{"failure":"busy","retry_after":5,"busy":"user"}""".toByteArray()) }
        assertSame(Result.Unknown, busy.send())
        assertThrows(IllegalStateException::class.java) { busy.send() }
        val late = prepare(3)
        client.handle = { client.active = false; ok(receipt(late.original.messageId, 3)) }
        assertThrows(HkSessionLost::class.java) { late.send() }
        assertThrows(HkSessionLost::class.java) { late.lookup() }
        assertEquals(3, client.requests.size)
    }
}
