package cn.go2china.android.hk.me

import cn.go2china.android.hk.core.*
import cn.go2china.android.journey.response
import org.junit.Assert.*
import org.junit.Test
import java.io.IOException
import java.time.Instant

class ProtectedChangeTest {
    private val client = Authenticated()
    private val api = MeApi(client)
    private val native = TestHost(client)
    private val device = DeviceHost(api,native)
    private val journal = TestDecisions(device)

    private fun read(version: Int = 2): MemoryItem {
        client.replyTo = { reply(consent(ConsentKind.MEMORY)) }
        api.consent(ConsentKind.MEMORY)
        val command = mapOf("operation_id" to "op","item_id" to "mine","subject" to "self","slot" to "travel.pace",
            "text" to "I prefer a slow pace","source_id" to "source","source_version" to 3,"occurred_at" to "date unknown",
            "kind" to "preference","extent" to "long_term","context" to null)
        client.replyTo = { answer("version" to "MEMORY-result.2","item" to mapOf("command" to command,"version" to version,
            "status" to "active","recorded_at" to TIME)) }
        return requireNotNull(api.detail("mine",MemoryRead.TYPED))
    }

    @Test fun withdrawalRequiresExactOriginal() {
        val withdrawal = MemoryAction.manage(read(),Change.WITHDRAW)
        val review = requireNotNull(withdrawal.review)
        issue(Issue.ISOLATED_ONLY) { withdrawal.submit() }
        issue(Issue.DENIED) { withdrawal.submit(journal) }
        journal.decide(review,Acknowledgement.STOP_ITEM_AND_SOURCES)
        client.replyTo = { request ->
            assertEquals("/v2/memory-withdrawal-actions",request.path)
            assertArrayEquals(journal.dispatched(review),request.body)
            assertNull(journal.approved())
            val j = response(request.body!!)
            assertEquals("MEMORY-STOP-USE@2",j.str("version"))
            assertEquals("source",j.str("source_id"))
            assertEquals(3L,j.number("expected_source_version"))
            throw IOException()
        }
        issue(Issue.UNKNOWN) { withdrawal.submit(journal) }
        issue(Issue.STALE) { withdrawal.submit(journal) }
        client.replyTo = { request ->
            assertEquals("/v2/memory-management-receipts?action_id=${review.action}",request.path)
            answer("version" to "MEMORY-result.2","receipt" to mapOf("action_id" to review.action,"item_id" to "mine",
                "input_sha256" to review.inputHash,"version" to 3,"status" to "withdrawn"))
        }
        assertEquals("withdrawn",withdrawal.original())
        assertEquals(1,client.requests.count { it.method == "POST" })
    }

    @Test fun erasureRequiresReviewedRangeAndVersion() {
        val row = read()
        val erase = Erasure(row)
        val reviewed = erase.review!!
        issue(Issue.DENIED) { erase.submit(journal) }
        journal.decide(reviewed,Acknowledgement.STOP_ITEM_AND_SOURCES)
        issue(Issue.DENIED) { erase.submit(journal) }
        journal.decide(reviewed,Acknowledgement.ERASE_ITEM_AND_TRIP_DERIVATIVES,Instant.EPOCH)
        issue(Issue.DENIED) { erase.submit(journal) }
        val foreign = Authenticated()
        val wrong = TestDecisions(DeviceHost(MeApi(foreign),TestHost(foreign)))
        issue(Issue.SESSION) { erase.submit(wrong) }
        journal.decide(reviewed,Acknowledgement.ERASE_ITEM_AND_TRIP_DERIVATIVES)
        issue(Issue.DENIED) { Erasure(row).submit(journal) }
        assertFalse(client.requests.any { it.method == "POST" })
        client.replyTo = { request ->
            assertEquals("/v1/memory-erasures",request.path)
            assertArrayEquals(journal.dispatched(reviewed),request.body)
            val j = response(request.body!!)
            assertEquals("owned_trip_derived_scope",j.str("derived_range"))
            assertEquals(2L,j.number("expected_version"))
            throw IOException()
        }
        issue(Issue.UNKNOWN) { erase.submit(journal) }
        issue(Issue.STALE) { erase.submit(journal) }
        client.replyTo = { request ->
            assertEquals("/v1/memory-erasure-progress?action_id=${reviewed.action}",request.path)
            answer("version" to "MEMORY-ERASURE-response@1","result" to mapOf("action_id" to reviewed.action,
                "operation_id" to "memory-erasure-v1:"+"b".repeat(64),"item_version" to 3,"scope_epoch" to 4,
                "stop_use" to "stopped","online_status" to "unknown","steps" to emptyList<String>()))
        }
        assertEquals("unknown",erase.progress().online)
    }

    @Test fun staleSelectionCorruptReadbackOrLostSessionCannotDispatch() {
        val erase = Erasure(read())
        journal.decide(erase.review!!,Acknowledgement.ERASE_ITEM_AND_TRIP_DERIVATIVES)
        val latest = Erasure(read(3))
        issue(Issue.STALE) { erase.submit(journal) }
        val ack = Acknowledgement.ERASE_ITEM_AND_TRIP_DERIVATIVES
        journal.decide(latest.review!!,ack)
        journal.corruptReadback = true
        issue(Issue.UNKNOWN) { latest.submit(journal) }
        issue(Issue.DENIED) { latest.submit(journal) }
        val another = TestDecisions(device).decide(latest.review,ack)
        another.afterSave = { client.active = false }
        issue(Issue.SESSION) { latest.submit(another) }
        assertFalse(client.requests.any { it.method == "POST" })
    }

    @Test fun ordinaryClientCannotBypassJournalAndAcceptedWithdrawalStaysStopped() {
        val row = read()
        issue(Issue.DENIED) {
            api.send(HkRequest("POST","/v2/memory-withdrawal-actions",byteArrayOf()),"unstaged") { Unit }
        }
        val change = MemoryAction.manage(row,Change.WITHDRAW)
        val review = change.review!!
        journal.decide(review,Acknowledgement.STOP_ITEM_AND_SOURCES)
        client.replyTo = { req ->
            assertArrayEquals(journal.dispatched(review),req.body)
            answer("version" to "MEMORY-result.2","receipt" to mapOf(
                "action_id" to review.action,"item_id" to row.id,"version" to 3,
                "status" to "withdrawn","input_sha256" to review.inputHash))
        }
        assertEquals("withdrawn",change.submit(journal))
        assertFalse(api.visible(row.id))
        assertFalse(MeApi(client).visible(row.id))
        issue(Issue.STALE) { change.submit(journal) }
        assertEquals(1,client.requests.count { it.method == "POST" })
    }

    @Test fun retirementUsesOnlyFrozenServerPlanThenRestrictedProgress() {
        client.replyTo = { answer("version" to "CLEANUP-DEVICE@4","device_id" to native.device,"binding_id" to "binding",
            "state_ref" to native.stateRef,"scope_digest" to native.scopeDigest,"device_token" to "fixture-device",
            "business_access" to "not_granted","server_time" to 1) }
        val binding = Registration(device).register()
        client.replyTo = { answer("version" to "CLEANUP-API@1","confirmation" to "DELETE_ACCOUNT",
            "operation_id" to "server-op","phase" to "prepared","registry_digest" to native.scopeDigest,
            "plan_digest" to native.stateRef,"binding_id" to binding.id,"revision" to 1,"progress_token" to "fixture-progress") }
        val plan = Preparation(binding).prepare()
        issue(Issue.DENIED) { plan.confirm(journal) }
        journal.decide(plan.review,Acknowledgement.DELETE_ACCOUNT)
        client.replyTo = { request ->
            assertEquals("/v1/account-cleanup-operations/server-op/confirmation",request.path)
            assertEquals(HkAuth.Session,request.auth)
            assertArrayEquals(journal.dispatched(plan.review),request.body)
            val body = response(request.body!!).exact("version","registry_digest","confirmation")
            assertEquals(plan.registry,body.str("registry_digest"))
            assertEquals("DELETE_ACCOUNT",body.str("confirmation"))
            throw IOException()
        }
        issue(Issue.UNKNOWN) { plan.confirm(journal) }
        issue(Issue.STALE) { plan.confirm(journal) }
        issue(Issue.STALE) { MeApi(client).avatar() }
        client.replyTo = { request ->
            assertEquals("fixture-progress",(request.auth as HkAuth.Cleanup).capability)
            answer("version" to "CLEANUP-API@1","operation_id" to "server-op","phase" to "prepared",
                "status" to "awaiting_confirmation","revision" to 1,"steps" to emptyList<String>())
        }
        assertFalse(plan.progress().revoked)
        assertEquals(1,client.requests.count { it.path.endsWith("/confirmation") })
    }
}
