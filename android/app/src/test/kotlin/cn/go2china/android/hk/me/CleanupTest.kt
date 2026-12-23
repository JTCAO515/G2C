package cn.go2china.android.hk.me

import cn.go2china.android.hk.core.*
import cn.go2china.android.journey.response
import org.junit.Assert.*
import org.junit.Test
import java.io.IOException

class CleanupTest {
    private val f = Fixture()
    private val ref = "a".repeat(64)
    private val scope = "b".repeat(64)
    private val registry = "c".repeat(64)
    private val account = "CLEANUP-API@1"

    private fun binding(n: Int,device: DeviceHost? = null): Binding {
        val reg = if (device == null) Registration(f.api,"device",ref,scope,n) else Registration(device)
        val fields = mapOf("version" to "CLEANUP-DEVICE@$n","device_id" to "device","binding_id" to "binding",
            "state_ref" to ref,"scope_digest" to scope,"device_token" to "synthetic-device","business_access" to "not_granted",
            "server_time" to 1)
        f.respond = { req ->
            assertEquals(HkAuth.Session,req.auth)
            assertEquals("/v$n/cleanup-devices",req.path)
            answer(*fields.toList().toTypedArray())
        }
        val binding = reg.register()
        if (n >= 3) {
            val raw = f.requests.last().body!!
            val action = response(raw).str("action_id")
            f.respond = { req ->
                assertEquals("/v$n/cleanup-device-registrations?action_id=$action&input_sha256=${raw.sha()}",req.path)
                answer("version" to binding.version,"action_id" to action,"input_sha256" to raw.sha(),"registration" to fields)
            }
            assertEquals(binding.id,reg.original().id)
            f.respond = { answer("version" to binding.version,"action_id" to action,"input_sha256" to raw.sha(),
                "registration" to fields + ("scope_digest" to registry)) }
            issue(Issue.INVALID_REPLY) { reg.original() }
        }
        return if (device == null) binding else f.native.latestBinding
    }

    @Test fun deviceContracts() {
        for (n in 1..4) {
            val b = binding(n)
            val call = DeviceCall(b,false)
            val targets = deviceTargets(n,false)
            assertEquals(listOf(7,13,19,21)[n-1],targets.size)
            val fields = sortedMapOf("binding_id" to b.id,"version" to b.version,"state_ref" to ref,
                "targets" to targets,"reason" to "session_invalid","operation_id" to "operation",
                "invocation_id" to "invocation-$n","scope_digest" to scope,"business_access" to "not_granted")
            val hash = bytes(*fields.toList().toTypedArray()).sha()
            var receipt: String? = null
            fun envelope() = mapOf("call" to fields,"request_digest" to hash,
                "state" to if (receipt == null) "pending" else "unknown","receipt_digest" to receipt,"receipt_token" to "synthetic-receipt")
            var raw = byteArrayOf()
            f.respond = { req ->
                assertSame(b.auth,req.auth)
                if (req.method == "POST") {
                    assertEquals("/v$n/cleanup-device-calls",req.path)
                    raw = req.body!!
                }
                if (n < 3) answer(*envelope().toList().toTypedArray()) else {
                    val action = response(raw).str("action_id")
                    if (req.method == "GET")
                        assertEquals("/v$n/cleanup-device-call-actions?action_id=$action&input_sha256=${raw.sha()}",req.path)
                    answer("version" to b.version,"action_id" to action,"input_sha256" to raw.sha(),"invocation" to envelope())
                }
            }
            assertEquals("pending",call.create().state)
            if (n >= 3) assertEquals("pending",call.original().state)
            f.respond = { req ->
                if (req.method == "POST") {
                    assertEquals("/v$n/cleanup-device-receipts",req.path)
                    assertEquals("synthetic-receipt",(req.auth as HkAuth.Cleanup).capability)
                    receipt = req.body!!.sha()
                } else {
                    assertEquals("/v$n/cleanup-device-calls/invocation-$n",req.path)
                    assertSame(b.auth,req.auth)
                }
                answer(*envelope().toList().toTypedArray())
            }
            call.query()
            assertEquals("unknown",call.report("unknown").state)
            assertEquals(receipt,call.query().receipt)
            if (n >= 3) {
                f.respond = { req ->
                    assertSame(b.auth,req.auth)
                    assertEquals("/v${n-2}/cleanup-device-completions/invocation-$n?request_digest=$hash",req.path)
                    answer("version" to "CLEANUP-DEVICE-COMPLETION@${n-2}","operation_id" to "operation","binding_id" to b.id,
                        "invocation_id" to "invocation-$n","request_digest" to hash,"device_state" to "unknown",
                        "reason" to "session_invalid","business_access" to "not_granted","receipt_digest" to receipt,
                        "content_status" to "not_applicable","registry_digest" to null,"control_record_protocol" to null,
                        "complete_scope" to "original_device_action_only")
                }
                assertEquals("not_applicable",call.completion().content)
                receipt = ref
                issue(Issue.INVALID_REPLY) { call.completion() }
            }
        }
    }

    @Test fun accountNeverRetriesAfterUnknown() {
        val prepare = Preparation(binding(4,f.device))
        f.respond = { throw IOException() }
        issue(Issue.UNKNOWN) { prepare.prepare() }
        val request = f.requests.last()
        assertEquals("/v1/account-cleanup-operations",request.path)
        val action = response(request.body!!).str("action_id")
        val prepared = mapOf("operation_id" to "operation","phase" to "prepared","registry_digest" to registry,
            "plan_digest" to ref,"binding_id" to "binding","revision" to 1,"progress_token" to "synthetic-progress")
        f.respond = { req ->
            assertEquals("/v1/account-cleanup-preparations?action_id=$action",req.path)
            answer("version" to account,"preparation" to prepared)
        }
        val original = prepare.original()
        assertThrows(IllegalArgumentException::class.java) { original.confirm("CANCEL") }
        f.respond = { req ->
            assertEquals(HkAuth.Session,req.auth)
            assertEquals("/v1/account-cleanup-operations/operation/confirmation",req.path)
            assertEquals(registry,response(req.body!!).str("registry_digest"))
            throw IOException()
        }
        issue(Issue.UNKNOWN) { original.confirm("DELETE_ACCOUNT") }
        issue(Issue.STALE) { original.confirm("DELETE_ACCOUNT") }
        issue(Issue.STALE) { f.api.profile() }
        f.respond = { req ->
            assertEquals("/v1/account-cleanup-operations/operation",req.path)
            assertEquals("synthetic-progress",(req.auth as HkAuth.Cleanup).capability)
            answer("version" to account,"operation_id" to "operation","phase" to "confirmed","status" to "in_progress",
                "online_status" to "complete","revision" to 2,"steps" to listOf(mapOf("target" to "business/message","state" to "confirmed")),
                "devices" to emptyList<String>(),"obligations" to mapOf("backups" to "unverified_30_day_rolling",
                    "other_devices" to "pending_actual_receipts","external" to "unverified"),
                "complete_scope" to "frozen_online_domains_only","business_access" to "revoked")
        }
        val progress = original.progress()
        assertTrue(progress.revoked)
        assertEquals("in_progress",progress.status)
        assertEquals("complete",progress.online)
        f.active = false
        issue(Issue.SESSION) { original.progress() }
    }

    @Test fun protectedProjection() {
        f.respond = { answer("progress" to mapOf("operation_id" to "op","revision" to 1,"status" to "unknown",
            "steps" to listOf(mapOf("target" to "business/message","state" to "unknown","reason" to "original_result_unknown")),
            "reasons" to listOf("original_result_unknown"))) }
        assertEquals("unknown",f.api.currentCleanup("op"))
        assertEquals("/v1/account-cleanup-progress?operation_id=op",f.requests.single().path)
        issue(Issue.INVALID_REPLY) { f.api.currentCleanup("another") }
    }
}
