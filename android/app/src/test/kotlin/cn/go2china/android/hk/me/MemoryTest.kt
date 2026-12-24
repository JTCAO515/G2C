package cn.go2china.android.hk.me

import cn.go2china.android.journey.response
import org.junit.Assert.*
import org.junit.Test
import java.time.Instant

class MemoryTest {
    private var f = Fixture()
    private val api get() = f.api
    private fun memory(read: MemoryRead, status: String = "active"): Map<String,Any?> {
        val command = mapOf("operation_id" to "manual","item_id" to "a+b","subject" to "self","slot" to "topic",
            "text" to "synthetic","source_id" to "source","source_version" to 2,"occurred_at" to TIME,
            "kind" to "preference","extent" to "long_term",(if (read.n == 1) "context_id" else "context") to null)
        val row = mapOf("command" to command,"version" to 4,"status" to status,"recorded_at" to TIME)
        return if (read.n == 3) row + ("title" to "Travel") else row
    }

    private fun load(read: MemoryRead): MemoryItem {
        f.grant()
        f.respond = { if (read.n == 1) answer("items" to listOf(memory(read)),"next_after" to "a+b")
            else answer("version" to read.version,"items" to listOf(memory(read))) }
        val row = api.memories(read).rows.single()
        assertEquals("/v${read.n}/memories?limit=20", f.requests.last().path)
        f.respond = { if (read.n == 1) answer("item" to memory(read))
            else answer("version" to read.version,"item" to memory(read)) }
        assertEquals("synthetic",api.detail(row.id,read)!!.text)
        assertEquals("/v${read.n}/memory-items?item_id=a%2Bb",f.requests.last().path)
        issue(Issue.INVALID_REPLY) { api.detail("foreign",read) }
        return row
    }
    @Test fun reads() {
        MemoryRead.entries.forEach { load(it) }
        f.respond = { answer("groups" to listOf(mapOf("subject" to "self","status" to "active","count" to 1))) }
        assertEquals(1L,api.groups().single().count)
        f.respond = { answer("version" to "MEMORY-result.3","items" to listOf(memory(MemoryRead.TITLED,"withdrawn"))) }
        issue(Issue.STALE) { api.memories() }
    }

    @Test fun saveAndOriginal() {
        f.grant()
        for (n in 1..2) {
            val save = MemoryAction.save(api,"self","topic","synthetic","preference",Instant.parse(TIME),legacy = n == 1)
            var receipt: Map<String,Any?>? = null
            f.respond = { req ->
                if (req.method == "POST") {
                    assertEquals("/v$n/memories",req.path)
                    val raw = req.body!!
                    val j = response(raw)
                    if (n == 2) assertEquals("MEMORY-manual.2",j.str("version"))
                    receipt = mapOf("item_id" to j.str("item_id"),"operation_id" to j.str("operation_id"),
                        "input_sha256" to raw.sha(),"version" to 1,"status" to "active")
                } else assertEquals("/v$n/memory-receipts?operation_id=${receipt!!["operation_id"]}",req.path)
                if (n == 1) answer("receipt" to receipt) else answer("version" to "MEMORY-result.2","receipt" to receipt)
            }
            assertEquals("active",save.submit())
            issue(Issue.STALE) { save.submit() }
            assertEquals("active",save.original())
        }
    }

    @Test fun managementAndWithdrawal() {
        for (read in listOf(MemoryRead.LEGACY,MemoryRead.TYPED)) {
            val row = load(read)
            for ((change,expected) in listOf(Change.EDIT to "active",Change.PAUSE to "disabled",Change.WITHDRAW to "withdrawn")) {
                val write = TestMemorySubmission(MemoryAction.manage(row,change,if (change == Change.EDIT) "edited" else null),f.device)
                val base = "/v${read.n}/memory-"
                val legacy = row.legacy
                val route = when {
                    change == Change.WITHDRAW -> "withdrawal"
                    change == Change.EDIT && legacy -> "edit"
                    else -> "management"
                }
                val original = if (change == Change.WITHDRAW && legacy) "withdrawal" else "management"
                var receipt: Map<String,Any?>? = null
                f.respond = { req ->
                    if (req.method == "POST") {
                        assertEquals("$base$route-actions",req.path)
                        val raw = req.body!!
                        val j = response(raw)
                        assertEquals(4L,j.number("expected_version"))
                        assertEquals(2L,j.number("expected_source_version"))
                        if (change == Change.WITHDRAW) assertEquals("source",j.str("source_id"))
                        receipt = mapOf("item_id" to row.id,"action_id" to j.str("action_id"),"status" to expected,
                            "version" to 5,"input_sha256" to raw.sha())
                    } else assertEquals("$base$original-receipts?action_id=${receipt!!["action_id"]}",req.path)
                    if (legacy) answer("receipt" to receipt) else answer("version" to "MEMORY-result.2","receipt" to receipt)
                }
                assertEquals(expected,write.submit())
                assertEquals(expected,write.original())
                receipt = receipt!! + ("version" to 4)
                issue(Issue.INVALID_REPLY) { write.original() }
            }
            f.respond = { answer("version" to "MEMORY-result.3","items" to listOf(memory(MemoryRead.TITLED))) }
            issue(Issue.STALE) { api.memories() }
            f = Fixture()
        }
    }

    @Test fun unknownWithdrawal() {
        val row = load(MemoryRead.TYPED)
        val change = TestMemorySubmission(MemoryAction.manage(row,Change.WITHDRAW),f.device)
        f.respond = { throw java.io.IOException() }
        issue(Issue.UNKNOWN) { change.submit() }
        assertEquals("/v2/memory-withdrawal-actions",f.requests.last().path)
        issue(Issue.STALE) { change.submit() }
        f.respond = { answer("version" to "MEMORY-result.2","receipt" to null) }
        issue(Issue.PENDING) { change.original() }
        assertTrue(f.requests.last().path.startsWith("/v2/memory-management-receipts?"))
    }

    @Test fun explicitRegrantCannotResurrectDraft() {
        val row = load(MemoryRead.TITLED)
        val edit = MemoryAction.manage(row,Change.EDIT,"new")
        val draft = MemoryAction.save(api,"self","topic","synthetic","preference",Instant.parse(TIME))
        val kind = ConsentKind.MEMORY
        f.respond = { reply(consent(kind,"withdrawn")) }
        api.consent(kind,ConsentChoice(api,kind,false))
        f.respond = { reply(consent(kind)) }
        api.consent(kind,ConsentChoice(api,kind,true))
        val before = f.requests.size
        issue(Issue.STALE) { draft.submit() }
        issue(Issue.STALE) { edit.submit() }
        assertEquals(before,f.requests.size)
    }

    @Test fun suggestion() {
        f.grant()
        val suggestion = Suggestion(api,"c3ludGhldGlj",true)
        f.respond = { req -> reply(bytes("version" to "LIO-memory-action-receipt.1",
            "action_id" to response(req.body!!).str("action_id"),
            "status" to if (req.path.endsWith("receipt")) "remembered" else "pending").decodeToString()) }
        issue(Issue.PENDING) { suggestion.submit() }
        assertEquals("remembered",suggestion.original())
        val pair = f.requests.takeLast(2)
        assertEquals(listOf("/v1/lio/memory/actions","/v1/lio/memory/receipt"),pair.map { it.path })
        assertTrue(pair.all { it.method == "POST" })
        assertArrayEquals(pair[0].body,pair[1].body)
        f.respond = { reply(consent(ConsentKind.MEMORY,"withdrawn")) }
        api.consent(ConsentKind.MEMORY,ConsentChoice(api,ConsentKind.MEMORY,false))
        issue(Issue.CONSENT) { suggestion.original() }
    }
    @Test fun erasureStopIsNotCompletion() {
        val erasure = Erasure(load(MemoryRead.TITLED))
        assertThrows(IllegalArgumentException::class.java) { erasure.submit(false) }
        var result: Map<String,Any?> = emptyMap()
        f.respond = { req ->
            assertEquals("/v1/memory-erasures",req.path)
            val j = response(req.body!!)
            result = mapOf("action_id" to j.str("action_id"),"operation_id" to "memory-erasure-v1:"+ "b".repeat(64),
                "item_version" to 5,"scope_epoch" to 2,"stop_use" to "stopped","online_status" to "unknown","steps" to emptyList<String>())
            answer("version" to "MEMORY-ERASURE-response@1","result" to result + mapOf("item_id" to "a+b",
                "derived_range" to "owned_trip_derived_scope","precise_item_match" to false,
                "retained" to listOf("original_chat","accepted_formal_trip","minimum_hashed_barriers"),
                "limits" to listOf("already_sent_model_requests","already_displayed_history","external_provider_retention")))
        }
        assertEquals("unknown",erasure.submit(true).online)
        f.respond = { answer("version" to "MEMORY-ERASURE-response@1","result" to result) }
        assertEquals("unknown",erasure.progress().online)
        assertEquals("/v1/memory-erasure-progress?action_id=${result["action_id"]}",f.requests.last().path)
        result = result + ("online_status" to "complete")
        issue(Issue.INVALID_REPLY) { erasure.progress() }
    }
}
