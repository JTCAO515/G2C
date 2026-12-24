package cn.go2china.android.hk.lio

import cn.go2china.android.hk.core.HkClient
import cn.go2china.android.hk.core.HkResponse
import com.google.gson.JsonArray
import com.google.gson.JsonNull
import com.google.gson.JsonObject
import org.junit.Assert.*
import org.junit.Rule
import org.junit.Test
import org.junit.rules.TemporaryFolder
import java.io.IOException
import java.util.UUID
import javax.crypto.KeyGenerator

class LioChatArchiveTest {
    @get:Rule val temp = TemporaryFolder()

    private fun cidFor(index: Int) = "lio-dialogue-" + index.toString(16).padStart(32, '0')

    private fun convItem(
        id: String,
        title: String? = "Chat $id",
        summary: String? = "Summary",
        updatedAt: String? = "2026-12-01T10:00:00Z",
        count: Int = 3,
        original: Boolean = false,
        version: Int = 4,
    ) = JsonObject().apply {
        addProperty("conversation_id", id)
        if (title != null) addProperty("title", title) else add("title", JsonNull.INSTANCE)
        if (summary != null) addProperty("summary", summary) else add("summary", JsonNull.INSTANCE)
        if (updatedAt != null) addProperty("updated_at", updatedAt) else add("updated_at", JsonNull.INSTANCE)
        addProperty("message_count", count)
        addProperty("original", original)
        addProperty("timeline_version", version)
    }

    private fun convPage(items: List<JsonObject>, nextCursor: String? = null): String = JsonObject().apply {
        addProperty("version", LioArchiveWire.CONVERSATIONS_VERSION)
        add("conversations", JsonArray().apply { items.forEach(::add) })
        if (nextCursor != null) addProperty("next_cursor", nextCursor) else add("next_cursor", JsonNull.INSTANCE)
    }.toString()

    private fun timelinePage(conversationId: String, ids: List<String>, nextBefore: String? = null, client: HkClient): LioPage {
        val rows = ids.joinToString(",") { row(it) }
        val cursor = if (nextBefore != null) "\"$nextBefore\"" else "null"
        val json = """{"version":"LIO-timeline.4","conversation_id":"$conversationId","messages":[$rows],"next_before":$cursor}"""
        return LioWire.decodeTimeline(json.toByteArray(), conversationId, version = 4, session = client)
    }

    @Test fun listPaginationEmptyStateAndDraftSeparation() {
        val client = Fake("acct-a")
        val service = LioChat(client, temp.root)
        val first20 = (1..20).map { convItem(cidFor(it), title = "Trip #$it", count = it, original = it == 1) }
        val last5 = (21..25).map { convItem(cidFor(it), title = if (it == 25) null else "Trip #$it", count = 2) }
        val cursor = cidFor(21)
        client.handle = { req ->
            when (req.path) {
                "/v4/lio/conversations?limit=20" -> ok(convPage(first20, cursor))
                "/v4/lio/conversations?limit=20&cursor=$cursor" -> ok(convPage(last5, null))
                else -> error("Unexpected ${req.path}")
            }
        }
        val draft = ArchiveLocalDraft(cidFor(2), "Unsent draft text")
        val store = LioArchiveStore(client, WireArchiveSource(client, service) { listOf(draft) })
        assertTrue(store.loadListSync(append = false))
        assertEquals(20, store.snapshot().entries.size)
        assertEquals(cursor, store.snapshot().nextCursor)
        assertEquals(listOf(draft), store.snapshot().drafts)
        assertTrue(store.loadListSync(append = true))
        assertEquals(25, store.snapshot().entries.size)
        assertNull(store.snapshot().nextCursor)
        assertNull(store.snapshot().entries.last().title)

        // Empty account returns empty list with no error.
        val emptyClient = Fake("acct-empty")
        emptyClient.handle = { ok(convPage(emptyList(), null)) }
        val emptyStore = LioArchiveStore(emptyClient, WireArchiveSource(emptyClient, LioChat(emptyClient, temp.root)))
        assertTrue(emptyStore.loadListSync(append = false))
        assertTrue(emptyStore.snapshot().entries.isEmpty())
        assertFalse(emptyStore.snapshot().listFailed)
    }

    @Test fun paginationFailureRetainsOriginalPageAndCursorUntilRetry() {
        val client = Fake("acct-a")
        val service = LioChat(client, temp.root)
        val c1 = cidFor(1)
        val c2 = cidFor(2)
        client.handle = { ok(convPage(listOf(convItem(c1, original = true)), c2)) }
        val store = LioArchiveStore(client, WireArchiveSource(client, service))
        assertTrue(store.loadListSync(append = false))
        assertEquals(1, store.snapshot().entries.size)
        assertEquals(c2, store.snapshot().nextCursor)

        // List page-2 fails -> original entry and cursor stay intact.
        client.handle = { HkResponse(503, byteArrayOf()) }
        assertTrue(store.loadListSync(append = true))
        assertTrue(store.snapshot().listFailed)
        assertEquals(listOf(c1), store.snapshot().entries.map { it.conversationId })
        assertEquals(c2, store.snapshot().nextCursor)

        // Manual retry succeeds with the same cursor.
        client.handle = {
            assertEquals("/v4/lio/conversations?limit=20&cursor=$c2", it.path)
            ok(convPage(listOf(convItem(c2)), null))
        }
        assertTrue(store.loadListSync(append = true))
        assertFalse(store.snapshot().listFailed)
        assertEquals(listOf(c1, c2), store.snapshot().entries.map { it.conversationId })

        // Detail pagination failure retains already-loaded messages and cursor.
        val entry = store.snapshot().entries.last()
        val (t1, _) = store.beginDetail(entry, earlier = false)!!
        assertTrue(store.commitDetail(t1, timelinePage(c2, listOf("m2", "m3"), nextBefore = "m2", client)))
        val (t2, beforeCursor) = store.beginDetail(entry, earlier = true)!!
        assertEquals("m2", beforeCursor)
        assertTrue(store.failDetail(t2, ArchiveNotice.Offline))
        assertTrue(store.snapshot().detailFailed)
        assertEquals(listOf("m2", "m3"), store.snapshot().detailPage!!.messages.map { it.messageId })
        assertEquals("m2", store.snapshot().detailPage!!.nextBefore)

        // Retry appends earlier message cleanly.
        val (t3, retryCursor) = store.beginDetail(entry, earlier = true)!!
        assertEquals("m2", retryCursor)
        assertTrue(store.commitDetail(t3, timelinePage(c2, listOf("m1"), nextBefore = null, client)))
        assertFalse(store.snapshot().detailFailed)
        assertEquals(listOf("m1", "m2", "m3"), store.snapshot().detailPage!!.messages.map { it.messageId })
        assertNull(store.snapshot().detailPage!!.nextBefore)
    }

    @Test fun resumeReusesOriginalConversationWithoutCreatingDuplicate() {
        val client = Fake("acct-a")
        val c1 = cidFor(1)
        val c2 = cidFor(2)
        val store = LioArchiveStore(client, WireArchiveSource(client, LioChat(client, temp.root)))
        val (listTicket, _) = store.beginList(append = false)!!
        val originalEntry = ArchiveEntry(c1, "Main", null, null, 1, isOriginal = true, timelineVersion = 4, reader = store.revision)
        val archivedEntry = ArchiveEntry(c2, "Old Beijing", null, null, 2, isOriginal = false, timelineVersion = 4, reader = store.revision)
        assertTrue(store.commitList(listTicket, ArchiveListPage(listOf(originalEntry, archivedEntry), null), emptyList()))

        val (detailTicket, _) = store.beginDetail(archivedEntry, earlier = false)!!
        val page = timelinePage(c2, listOf("a1", "a2"), nextBefore = null, client)
        assertTrue(store.commitDetail(detailTicket, page))

        val resumed = store.resume(archivedEntry)!!
        assertEquals(c2, resumed.conversationId)
        assertEquals(4, resumed.timelineVersion)
        assertSame(page, resumed.cachedPage)
        assertEquals(c2, store.snapshot().activeConversationId)

        // Resuming the original chat routes back to default single chat (null selector).
        val backHome = store.resume(originalEntry)!!
        assertNull(backHome.conversationId)
        assertNull(store.snapshot().activeConversationId)

        // Foreign entry from another reader UUID is rejected.
        val foreign = archivedEntry.copy(reader = UUID.randomUUID())
        assertNull(store.resume(foreign))
    }

    @Test fun lateResponsesAreFencedByAccountScopeConversationAndGeneration() {
        val clientA = Fake("acct-a")
        val c1 = cidFor(1)
        val c2 = cidFor(2)
        val store = LioArchiveStore(clientA, WireArchiveSource(clientA, LioChat(clientA, temp.root)))

        // Start list request 1, supersede with request 2; late response 1 must be discarded.
        val (list1, _) = store.beginList(append = false)!!
        val (list2, _) = store.beginList(append = false)!!
        val entry1 = ArchiveEntry(c1, "First", null, null, 1, isOriginal = false, timelineVersion = 4, reader = store.revision)
        val entry2 = ArchiveEntry(c2, "Second", null, null, 1, isOriginal = false, timelineVersion = 4, reader = store.revision)
        assertTrue(store.commitList(list2, ArchiveListPage(listOf(entry1, entry2), null), emptyList()))
        assertFalse(store.commitList(list1, ArchiveListPage(listOf(entry1), null), emptyList()))
        assertEquals(listOf(c1, c2), store.snapshot().entries.map { it.conversationId })

        // Open conversation 1, switch to conversation 2; late page from conversation 1 must be discarded.
        val (detail1, _) = store.beginDetail(entry1, earlier = false)!!
        val (detail2, _) = store.beginDetail(entry2, earlier = false)!!
        val page1 = timelinePage(c1, listOf("old-1"), client = clientA)
        val page2 = timelinePage(c2, listOf("new-2"), client = clientA)
        assertFalse(store.commitDetail(detail1, page1))
        assertTrue(store.commitDetail(detail2, page2))
        assertEquals(c2, store.snapshot().detailPage!!.conversationId)
        assertEquals(listOf("new-2"), store.snapshot().detailPage!!.messages.map { it.messageId })

        // Late response with mismatched accountScope is discarded.
        val forgedTicket = detail2.copy(accountScope = "acct-other")
        assertFalse(store.commitDetail(forgedTicket, timelinePage(c2, listOf("evil"), client = clientA)))

        // Cross-page duplicate message ID is rejected without corrupting existing page.
        val (detailWithCursor, _) = store.beginDetail(entry2, earlier = false)!!
        assertTrue(store.commitDetail(detailWithCursor, timelinePage(c2, listOf("m2"), nextBefore = "m2", client = clientA)))
        val (earlierDup, _) = store.beginDetail(entry2, earlier = true)!!
        assertFalse(store.commitDetail(earlierDup, timelinePage(c2, listOf("m2"), nextBefore = null, client = clientA)))
        assertTrue(store.snapshot().detailFailed)
        assertEquals(listOf("m2"), store.snapshot().detailPage!!.messages.map { it.messageId })

        // Sign-out/clear wipes state and rejects late callbacks even if client.isCurrent() is still true.
        val (inflightAfterOpen, _) = store.beginList(append = false)!!
        store.clear(revoke = true)
        assertTrue(store.snapshot().entries.isEmpty())
        assertTrue(store.snapshot().drafts.isEmpty())
        assertNull(store.snapshot().detailPage)
        assertNull(store.snapshot().activeConversationId)
        assertFalse(store.commitList(inflightAfterOpen, ArchiveListPage(listOf(entry1), null), listOf(ArchiveLocalDraft(c1, "secret"))))
        assertTrue(store.snapshot().entries.isEmpty())
        assertTrue(store.snapshot().drafts.isEmpty())

        // 403 clears existing archive data.
        val clientB = Fake("acct-b")
        val storeB = LioArchiveStore(clientB, WireArchiveSource(clientB, LioChat(clientB, temp.root)))
        val (b1, _) = storeB.beginList(append = false)!!
        val eB = ArchiveEntry(c1, "B chat", null, null, 1, isOriginal = false, timelineVersion = 4, reader = storeB.revision)
        assertTrue(storeB.commitList(b1, ArchiveListPage(listOf(eB), null), listOf(ArchiveLocalDraft(c1, "b-draft"))))
        val (b2, _) = storeB.beginList(append = false)!!
        assertTrue(storeB.failList(b2, ArchiveNotice.Refused))
        assertTrue(storeB.snapshot().entries.isEmpty())
        assertTrue(storeB.snapshot().drafts.isEmpty())
    }

    @Test fun wireValidationSanitizesUnsafeMetadataAndRejectsDuplicates() {
        val reader = UUID.randomUUID()
        val c1 = cidFor(1)
        val c2 = cidFor(2)
        val valid = convPage(listOf(
            convItem(c1, title = "bad\u0007control", summary = "ok\u202Ebidi", updatedAt = "not-a-date", count = 5),
            convItem(c2, title = "Clean title", summary = "Clean summary", updatedAt = "2026-12-23", count = 0),
        ))
        val parsed = LioArchiveWire.decodeConversations(valid.toByteArray(), null, reader)
        assertNull(parsed.entries[0].title)
        assertNull(parsed.entries[0].summary)
        assertNull(parsed.entries[0].updatedAt)
        assertEquals("Clean title", parsed.entries[1].title)
        assertEquals("2026-12-23", parsed.entries[1].updatedAt)

        // Duplicate conversation IDs, bad cursor echo, extra fields, and invalid cid are rejected.
        invalid { LioArchiveWire.decodeConversations(convPage(listOf(convItem(c1), convItem(c1))).toByteArray(), null, reader) }
        invalid { LioArchiveWire.decodeConversations(convPage(listOf(convItem(c1)), nextCursor = "cur").toByteArray(), "cur", reader) }
        invalid {
            val extra = convItem(c1).apply { addProperty("unexpected", true) }
            LioArchiveWire.decodeConversations(convPage(listOf(extra)).toByteArray(), null, reader)
        }
        invalid {
            LioArchiveWire.decodeConversations(convPage(listOf(convItem(c1, version = 5))).toByteArray(), null, reader)
        }
        // IOException wrapped cleanly via loadListSync without wiping existing entries.
        val client = Fake("acct-io")
        client.handle = { throw IOException("offline") }
        val store = LioArchiveStore(client, WireArchiveSource(client, LioChat(client, temp.root)))
        assertTrue(store.loadListSync(append = false))
        assertEquals(ArchiveNotice.Offline, store.snapshot().listNotice)
    }

    @Test fun perConversationDraftsStayIsolatedFromDefaultAndOtherAccounts() {
        val key = KeyGenerator.getInstance("AES").generateKey()
        val a = Fake("acct-a")
        val b = Fake("acct-b")
        val c1 = cidFor(1)
        val c2 = cidFor(2)

        val defaultDraft = LocalDraft(a, temp.root) { _, _ -> key }
        val chat1Draft = LocalDraft.forConversation(a, temp.root, c1) { _, _ -> key }
        val chat2Draft = LocalDraft.forConversation(a, temp.root, c2) { _, _ -> key }
        val otherAccountDraft = LocalDraft.forConversation(b, temp.root, c1) { _, _ -> key }

        defaultDraft.edit("default text"); defaultDraft.flush()
        chat1Draft.edit("chat 1 text"); chat1Draft.flush()
        chat2Draft.edit("chat 2 text"); chat2Draft.flush()

        assertEquals("default text", defaultDraft.restore())
        assertEquals("chat 1 text", chat1Draft.restore())
        assertEquals("chat 2 text", chat2Draft.restore())
        assertEquals("", otherAccountDraft.restore())
        assertTrue(temp.root.listFiles()!!.any { it.name.startsWith("lio-draft-v1-") })
        assertEquals(2, temp.root.listFiles()!!.count { it.name.startsWith("lio-draft-v2-") })
    }
}
