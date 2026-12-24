package cn.go2china.android.hk.lio

import cn.go2china.android.hk.core.*
import org.junit.Assert.*
import org.junit.Rule
import org.junit.Test
import org.junit.rules.TemporaryFolder
import java.io.IOException

class EarlierMessagesTest {
    @get:Rule val temp = TemporaryFolder()
    private val client = Fake()
    private fun service() = LioChat(client, temp.root)
    private fun names(range: IntRange) = range.map { "J" + it.toString().padStart(2, '0') }

    private fun earlier(range: IntRange, more: Boolean = true): String {
        val ids = names(range)
        val json = page(ids.joinToString(",") { row(it) })
        return if (more) json.replace("\"next_before\":null", "\"next_before\":\"${ids.first()}\"") else json
    }

    private fun initial() = LioWire.decodeTimeline(earlier(26..45).toByteArray(), session = client)

    @Test fun prependTwentyThenFiveAndAnchorFirstInserted() {
        val shown = initial()
        val api = service()
        client.handle = {
            assertEquals("GET", it.method)
            when (it.path) {
                "/v4/lio/timeline?conversation_id=$chat&before=J26" -> ok(earlier(6..25))
                "/v4/lio/timeline?conversation_id=$chat&before=J06" -> ok(earlier(1..5, false))
                else -> error("Unexpected cursor")
            }
        }
        val first = EarlierMessages(client, shown)
        val second = first.read(api)
        assertTrue(first.appliesTo(shown))
        assertFalse(second.retry)
        assertEquals("J06", second.firstInserted)
        assertEquals("J06", second.page!!.nextBefore)
        assertFalse(first.appliesTo(second.page))
        val third = EarlierMessages(client, second.page).read(api)
        assertEquals("J01", third.firstInserted)
        assertEquals(names(1..45), third.page!!.messages.map { it.messageId })
        assertSame(shown.messages.last(), third.page.messages.last())
        assertNull(third.page.nextBefore)
        invalid { EarlierMessages(client, third.page) }
        assertEquals(2, client.requests.size)
    }

    @Test fun failureKeepsExactSnapshotAndCursorUntilManualRetry() {
        val old = initial()
        val api = service()
        client.handle = { HkResponse(503, byteArrayOf()) }
        val failed = EarlierMessages(client, old).read(api)
        assertSame(old, failed.page)
        assertEquals(LioChat.Notice.Ready, failed.notice)
        assertTrue(failed.retry)
        assertNull(failed.firstInserted)
        assertEquals("J26", failed.page!!.nextBefore)
        assertEquals(1, client.requests.size)
        client.handle = { ok(earlier(6..25)) }
        val retried = EarlierMessages(client, failed.page).read(api)
        assertEquals("J06", retried.firstInserted)
        assertEquals(2, client.requests.size)
        assertEquals(client.requests[0].path, client.requests[1].path)
        assertFalse(old.submitted.get())
        assertTrue(temp.root.listFiles()!!.isEmpty())
    }

    @Test fun duplicateCursorDuplicateRowsAndWrongConversationCannotReplaceThePage() {
        val old = initial()
        val request = EarlierMessages(client, old)
        val api = service()
        for (malformed in listOf(
            earlier(26..45), earlier(6..25).replace("J17", "J27"),
            earlier(6..25).replace("J17", "J18"), earlier(6..25).replace(chat, "lio-dialogue-" + "c".repeat(32)),
        )) {
            client.handle = { ok(malformed) }
            val result = request.read(api)
            assertTrue(result.retry)
            assertSame(old, result.page)
            assertNull(result.firstInserted)
        }
        client.handle = { throw IOException() }
        assertSame(old, request.read(api).page)
    }

    @Test fun emptyEndPageConsumesCursorWithoutInventingAnAnchor() {
        val old = initial()
        client.handle = { ok(page("")) }
        val result = EarlierMessages(client, old).read(service())
        assertNull(result.firstInserted)
        assertFalse(result.retry)
        assertNull(result.page!!.nextBefore)
        assertEquals(old.messages, result.page.messages)
    }

    @Test fun replacementRevocationAndLateResponsesCannotRestoreHistory() {
        val old = initial()
        val request = EarlierMessages(client, old)
        val api = service()
        val replacement = Fake(client.scope)
        assertFalse(request.appliesTo(initial()))
        assertFalse(request.appliesTo(null))
        val foreign = EarlierMessages(replacement, old)
        assertNull(foreign.read(LioChat(replacement, temp.root)).page)
        assertTrue(replacement.requests.isEmpty())
        for (status in listOf(401, 403)) {
            client.handle = { HkResponse(status, byteArrayOf()) }
            val rejected = request.read(api)
            assertNull(rejected.page)
            assertFalse(rejected.retry)
            assertEquals(LioChat.Notice.Refused, rejected.notice)
        }
        client.handle = { client.active = false; ok(earlier(6..25)) }
        assertEquals(LioChat.Notice.Expired, request.read(api).notice)
        assertFalse(request.appliesTo(old))
    }
}
