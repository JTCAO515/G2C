package cn.go2china.android.hk.lio

import org.junit.Assert.*
import org.junit.Test

internal val chat = "lio-dialogue-" + "a".repeat(32)
internal fun receipt(id: String, version: Int = 4) =
    """{"version":"LIO-message-receipt.$version","message_id":"$id","conversation_id":"$chat"}"""
internal fun row(id: String, version: Int = 4): String {
    val extra = if (version == 4) ""","segments":[],"question_groups":[],"profile":[],"notices":[],"exits":[],"progress":null""" else ""
    return """{"message_id":"$id","text":"北京","status":"completed","answer":"Beijing","activity":null,"failure":null,"sources":[],"memory":null,"trip":null$extra}"""
}
internal fun page(rows: String, version: Int = 4) =
    """{"version":"LIO-timeline.$version","messages":[$rows],"conversation_id":"$chat","next_before":null}"""
internal fun invalid(block: () -> Unit) { assertThrows(IllegalArgumentException::class.java, block) }

class LioWireTest {
    @Test fun defaultOnlyAndOriginalBytes() {
        val raw = """{ "message_id":"a +&","text":"你好","version":"LIO-message.4","locale":"zh" }""".toByteArray()
        val q = LioSend.restore("a +&", raw)
        val bytes = raw.copyOf()
        raw.fill(0)
        q.bytes.fill(0)
        assertArrayEquals(bytes, q.post().body)
        assertEquals("/v4/lio/messages?message_id=a%20%2B%26&input_sha256=" + digest(bytes), q.lookup().path)
        assertNotEquals(q.digest, LioSend.create("a +&", "你好", "zh").digest)
        invalid { LioSend.restore("other", bytes) }
        invalid { LioSend.create("a", "好".repeat(4001), "zh") }
        invalid { LioSend.restore("a +&", bytes.decodeToString().replace("{", """{"new_conversation":true,""").toByteArray()) }
    }

    @Test fun versionsAreDistinct() {
        for (v in 1..4) {
            val q = LioSend.create("a", "北京", "en", v)
            assertEquals("/v$v/lio/messages", q.post().path)
            assertEquals("POST", q.post().method)
            assertEquals(chat, q.confirm(receipt("a", v).toByteArray()))
            invalid { q.confirm(receipt("b", v).toByteArray()) }
            if (v == 1) invalid { q.lookup() } else {
                assertEquals("GET", q.lookup().method)
                assertTrue(q.lookup().path.startsWith("/v$v/lio/messages?"))
                fun lookup(nested: String) = q.confirmLookup("""{"version":"LIO-message-lookup.$v","receipt":$nested}""".toByteArray())
                assertNull(lookup("null"))
                assertEquals(chat, lookup(receipt("a", v)))
                invalid { lookup(receipt("a", v + 1)) }
            }
            assertEquals("/v$v/lio/timeline", LioWire.timeline(version = v).path)
            assertEquals("北京", LioWire.decodeTimeline(page(row("a", v), v).toByteArray(), chat, version = v).messages.single().text)
        }
    }

    @Test fun invalidSnapshotsAndDuplicateKeys() {
        val q = LioSend.create("a", "北京", "zh")
        invalid { q.confirm(receipt("a").replace("{", """{"message_id":"evil",""").toByteArray()) }
        invalid { q.confirm(byteArrayOf(-1)) }
        val item = row("a")
        invalid { LioWire.decodeTimeline(page("$item,$item").toByteArray()) }
        invalid { LioWire.decodeTimeline(page(item).toByteArray(), chat.replace("a", "b")) }
        invalid { LioWire.decodeTimeline(page(item).toByteArray(), chat, "a") }
        invalid { LioWire.decodeTimeline(page(item.replace("completed", "failed")).toByteArray()) }
        invalid { LioWire.decodeTimeline(page(item.replace("completed", "unknown")).toByteArray()) }
        invalid { LioWire.decodeTimeline(page(item.replace("[]", "[false]")).toByteArray()) }
    }
}
