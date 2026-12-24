package cn.go2china.android.hk.me

import cn.go2china.android.hk.core.*
import cn.go2china.android.journey.response
import org.junit.Assert.*
import org.junit.Test
import java.io.IOException
import java.time.Instant
import java.util.Base64

// The same HkClient interface as a signed-in session. No IsolatedMeClient membership.
internal class Authenticated : HkClient {
    override val scope = id()
    var active = true
    override fun isCurrent() = active
    val requests = mutableListOf<HkRequest>()
    var replyTo: (HkRequest) -> HkResponse = { throw IOException() }
    override fun execute(request: HkRequest): HkResponse {
        requests += request
        if (request.method != "GET") assertEquals("application/octet-stream",request.contentType)
        return replyTo(request)
    }
}

class AuthenticatedMeTest {
    private val client = Authenticated()
    private val api = MeApi(client)
    private val kind = ConsentKind.MEMORY
    private fun allow() {
        client.replyTo = { reply(consent(kind)) }
        assertTrue(api.consent(kind).granted)
    }

    @Test fun consentRequiresCurrentDecision() {
        for (k in ConsentKind.entries) {
            val withdrawn = consent(k,"withdrawn")
            client.replyTo = { reply(withdrawn) }
            val before = api.consent(k)
            val latest = api.consent(k)
            issue(Issue.STALE) { api.choose(k,before,PrivacyDecision.AGREE) }
            client.replyTo = { req ->
                assertEquals("PUT",req.method)
                assertEquals(k.path,req.path)
                val body = response(req.body!!)
                assertEquals(k.copy,body.str("consent_text_version"))
                assertEquals("granted",body.str("state"))
                reply(consent(k))
            }
            val accepted = api.choose(k,latest,PrivacyDecision.AGREE)
            issue(Issue.STALE) { api.choose(k,latest,PrivacyDecision.AGREE) }
            client.replyTo = { throw IOException() }
            issue(Issue.UNKNOWN) { api.choose(k,accepted,PrivacyDecision.WITHDRAW) }
            val reopened = MeApi(client)
            client.replyTo = { reply(consent(k)) }
            issue(Issue.UNKNOWN) { reopened.consent(k) }
            client.replyTo = { reply(withdrawn) }
            assertFalse(reopened.consent(k).granted)
            assertEquals(2,client.requests.count { it.method == "PUT" && it.path == k.path })
        }
        issue(Issue.CONSENT) { api.memories() }
    }

    @Test fun saveManageRecoverByExactInput() {
        allow()
        val save = MemoryAction.save(api,"self","travel.pace","I prefer a slow pace","preference",Instant.parse(TIME))
        issue(Issue.UNKNOWN) { save.submit() }
        val post = client.requests.last()
        assertEquals("/v2/memories",post.path)
        val raw = post.body!!
        val command = response(raw)
        val operation = command.str("operation_id")
        val item = command.str("item_id")
        val reopened = MeApi(client)
        assertTrue(reopened.hasPendingMemory())
        issue(Issue.STALE) { MeApi(Authenticated()).checkMemoryReceipt() }
        client.replyTo = { req ->
            assertEquals("/v2/memory-receipts?operation_id=$operation",req.path)
            answer("version" to "MEMORY-result.2","receipt" to mapOf("operation_id" to operation,"item_id" to item,
                "status" to "active","version" to 1,"input_sha256" to raw.sha()))
        }
        assertEquals("active",reopened.checkMemoryReceipt())
        assertFalse(reopened.hasPendingMemory())
        command.remove("version")
        command.addProperty("occurred_at","date unknown")
        command.addProperty("source_id","source")
        command.addProperty("source_version",1)
        val stored = mapOf("command" to command,"version" to 1,"status" to "active","recorded_at" to TIME)
        client.replyTo = { answer("version" to "MEMORY-result.2","items" to listOf(stored)) }
        val row = api.memories(MemoryRead.TYPED).rows.single()
        client.replyTo = { answer("version" to "MEMORY-result.2","item" to stored) }
        val detail = api.detail(row.id,MemoryRead.TYPED)!!
        assertEquals("travel.pace",detail.slot)
        val pause = MemoryAction.manage(detail,Change.PAUSE)
        client.replyTo = { throw IOException() }
        issue(Issue.UNKNOWN) { pause.submit() }
        val change = client.requests.last()
        assertEquals("/v2/memory-management-actions",change.path)
        issue(Issue.PENDING) { MemoryAction.manage(detail,Change.PAUSE).submit() }
        val action = response(change.body!!).str("action_id")
        client.replyTo = { req ->
            assertEquals("/v2/memory-management-receipts?action_id=$action",req.path)
            answer("version" to "MEMORY-result.2","receipt" to mapOf("action_id" to action,"item_id" to item,
                "status" to "disabled","version" to 2,"input_sha256" to change.body.sha()))
        }
        assertEquals("disabled",pause.original())
        issue(Issue.ISOLATED_ONLY) { MemoryAction.manage(detail,Change.WITHDRAW).submit() }
        assertEquals(2,client.requests.count { it.method == "POST" })
    }

    @Test fun onlyReviewedServerSuggestion() {
        allow()
        issue(Issue.STALE) { Suggestion(api,"arbitrary",true) }
        val text = "I prefer a slow pace"
        val target = Base64.getUrlEncoder().withoutPadding().encodeToString(bytes("message_id" to "mid","job_id" to "job",
            "attempt_id" to "attempt","candidate_id" to "candidate","expected_candidate_version" to 1,
            "expected_memory_epoch" to 5,"kind" to "preference","text" to text,"occurred_at" to "date unknown"))
        fun timeline(displayed: String) = reply(bytes("version" to "LIO-timeline.4",
            "conversation_id" to "lio-dialogue-"+"a".repeat(32),"next_before" to null,
            "messages" to listOf(mapOf("message_id" to "mid","status" to "completed",
                "memory" to mapOf("tags" to listOf(mapOf("text" to displayed,"kind" to "preference",
                    "id" to "candidate","target" to target)))))).decodeToString())
        client.replyTo = { timeline("other") }
        issue(Issue.INVALID_REPLY) { MemoryTag.current(api) }
        client.replyTo = { timeline(text) }
        val tag = MemoryTag.current(api).single()
        val choice = tag.choose(TagChoice.REMEMBER)
        client.replyTo = { req ->
            val j = response(req.body!!)
            assertEquals(target,j.str("target"))
            reply(bytes("version" to "LIO-memory-action-receipt.1","action_id" to j.str("action_id"),
                "status" to if (req.path.endsWith("/receipt")) "remembered" else "pending").decodeToString())
        }
        issue(Issue.PENDING) { choice.submit() }
        assertEquals("remembered",MeApi(client).checkMemoryReceipt())
        val pair = client.requests.takeLast(2)
        assertEquals(listOf("/v1/lio/memory/actions","/v1/lio/memory/receipt"),pair.map { it.path })
        assertArrayEquals(pair.first().body,pair.last().body)
    }

    @Test fun restoredErasureIsReadOnly() {
        val journal = object : ErasureJournal {
            override val client = this@AuthenticatedMeTest.client
            override val operation = "memory-erasure-v1:"+"a".repeat(64)
            override val epoch = 3L
            override fun original() = bytes("version" to "MEMORY-ERASURE@1","action_id" to "original",
                "item_id" to "item","expected_version" to 2,"derived_range" to "owned_trip_derived_scope")
        }
        issue(Issue.SESSION) { Erasure.restore(MeApi(Authenticated()),journal) }
        val read = Erasure.restore(api,journal)
        client.replyTo = { req ->
            assertEquals("GET",req.method)
            assertEquals("/v1/memory-erasure-progress?action_id=original",req.path)
            answer("version" to "MEMORY-ERASURE-response@1","result" to mapOf("action_id" to "original",
                "operation_id" to journal.operation,"item_version" to 3,"scope_epoch" to 3,"stop_use" to "stopped",
                "online_status" to "unknown","steps" to emptyList<String>()))
        }
        assertEquals("unknown",read.progress().online)
        assertThrows(IllegalArgumentException::class.java) { read.submit(true) }
        assertEquals(1,client.requests.size)
    }

    @Test fun memoryWithdrawalClearsObservedHashesAndPendingTagButPreservesStoppedFence() {
        allow()
        val text = "I prefer a slow pace"
        val target = Base64.getUrlEncoder().withoutPadding().encodeToString(bytes("message_id" to "mid","job_id" to "job",
            "attempt_id" to "attempt","candidate_id" to "candidate","expected_candidate_version" to 1,
            "expected_memory_epoch" to 5,"kind" to "preference","text" to text,"occurred_at" to "date unknown"))
        val itemMap = mapOf("command" to mapOf("operation_id" to "op1","item_id" to "item1","subject" to "self",
            "slot" to "travel.pace","text" to text,"source_id" to "src","occurred_at" to "date unknown",
            "kind" to "preference","extent" to "long_term","source_version" to 1,"context" to null),
            "version" to 1,"status" to "active","recorded_at" to TIME)
        client.replyTo = { answer("version" to "MEMORY-result.2","items" to listOf(itemMap)) }
        val viewedItem = api.memories(MemoryRead.TYPED).rows.single()
        api.requireObserved(viewedItem)

        client.replyTo = { reply(bytes("version" to "LIO-timeline.4",
            "conversation_id" to "lio-dialogue-"+"a".repeat(32),"next_before" to null,
            "messages" to listOf(mapOf("message_id" to "mid","status" to "completed",
                "memory" to mapOf("tags" to listOf(mapOf("text" to text,"kind" to "preference",
                    "id" to "candidate","target" to target)))))).decodeToString()) }
        val tag = MemoryTag.current(api).single()
        client.replyTo = { throw IOException() }
        issue(Issue.UNKNOWN) { tag.choose(TagChoice.REMEMBER).submit() }
        assertTrue(api.hasPendingMemory())

        // Withdraw memory consent: clears pending TagProof and observed item hashes, blocks memory reads.
        client.replyTo = { reply(consent(kind)) }
        val current = api.consent(kind)
        client.replyTo = { reply(consent(kind, "withdrawn")) }
        assertFalse(api.choose(kind, current, PrivacyDecision.WITHDRAW).granted)
        assertFalse(api.hasPendingMemory())
        issue(Issue.STALE) { api.requireObserved(viewedItem) }
        issue(Issue.CONSENT) { api.memories(MemoryRead.TYPED) }
    }

    @Test fun uncertainMemoryWithdrawalBlocksReEnablingAndClearsTagProof() {
        allow()
        val text = "I prefer a fast pace"
        val target = Base64.getUrlEncoder().withoutPadding().encodeToString(bytes("message_id" to "mid2","job_id" to "job2",
            "attempt_id" to "attempt2","candidate_id" to "candidate2","expected_candidate_version" to 1,
            "expected_memory_epoch" to 6,"kind" to "preference","text" to text,"occurred_at" to "date unknown"))
        client.replyTo = { reply(bytes("version" to "LIO-timeline.4",
            "conversation_id" to "lio-dialogue-"+"b".repeat(32),"next_before" to null,
            "messages" to listOf(mapOf("message_id" to "mid2","status" to "completed",
                "memory" to mapOf("tags" to listOf(mapOf("text" to text,"kind" to "preference",
                    "id" to "candidate2","target" to target)))))).decodeToString()) }
        val tag = MemoryTag.current(api).single()
        client.replyTo = { throw IOException() }
        issue(Issue.UNKNOWN) { tag.choose(TagChoice.REMEMBER).submit() }
        assertTrue(api.hasPendingMemory())

        client.replyTo = { reply(consent(kind)) }
        val granted = api.consent(kind)
        client.replyTo = { throw IOException() }
        issue(Issue.UNKNOWN) { api.choose(kind, granted, PrivacyDecision.WITHDRAW) }
        assertFalse(api.hasPendingMemory())
        issue(Issue.CONSENT) { api.memories(MemoryRead.TYPED) }
        client.replyTo = { reply(consent(kind)) }
        issue(Issue.UNKNOWN) { api.consent(kind) }
    }
}
