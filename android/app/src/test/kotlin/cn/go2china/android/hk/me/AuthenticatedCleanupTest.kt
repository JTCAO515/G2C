package cn.go2china.android.hk.me

import cn.go2china.android.hk.core.*
import cn.go2china.android.journey.response
import org.junit.Assert.*
import org.junit.Test
import java.io.IOException
import java.time.Instant

class AuthenticatedCleanupTest {
    private val client = Authenticated()
    private val api = MeApi(client)
    private val records = mutableMapOf<Record,ByteArray>()
    private val saved = mutableListOf<Any>()
    private val ref = "a".repeat(64)
    private val scope = "b".repeat(64)
    private val version = "CLEANUP-DEVICE@4"
    private val account = "CLEANUP-API@1"
    private var sync = Instant.now()
    private var native = emptyMap<String,Outcome>()
    private val host = object : CleanupHost {
        override val client = this@AuthenticatedCleanupTest.client
        override val device = "device"
        override var stateRef = ref
        override val scopeDigest = scope
        override fun original(kind: Record) = records[kind]?.copyOf()
        override fun storeNew(kind: Record,raw: ByteArray) { assertNull(records.putIfAbsent(kind,raw)) }
        override fun keep(binding: Binding) { saved.add(binding) }
        override fun keep(invocation: Invocation) { saved.add(invocation) }
        override fun keep(prepared: Prepared) { saved.add(prepared) }
        override fun lastVerifiedOfflineSync() = sync
        override fun nativeEvidence(invocation: Invocation) =
            NativeEvidence("binding",invocation.invocation,ref,invocation.hash,native)
    }
    private val device = DeviceHost(api,host)
    private fun registration(): Binding {
        val reg = Registration(device)
        val fields = mapOf("version" to version,"device_id" to "device","binding_id" to "binding",
            "state_ref" to ref,"scope_digest" to scope,"device_token" to "synthetic-device",
            "business_access" to "not_granted","server_time" to 1)
        client.replyTo = { req ->
            assertEquals("/v4/cleanup-devices",req.path)
            assertArrayEquals(req.body,records[Record.REGISTRATION])
            assertEquals(HkAuth.Session,req.auth)
            throw IOException()
        }
        issue(Issue.UNKNOWN) { reg.register() }
        issue(Issue.PENDING) { Registration(device).register() }
        val raw = records.getValue(Record.REGISTRATION)
        val action = response(raw).str("action_id")
        client.replyTo = { req ->
            assertEquals("/v4/cleanup-device-registrations?action_id=$action&input_sha256=${raw.sha()}",req.path)
            answer("version" to version,"action_id" to action,"input_sha256" to raw.sha(),"registration" to fields)
        }
        val recovered = Registration(device).original()
        assertSame(recovered,saved.last())
        return recovered
    }

    @Test fun reviewOriginalPlanNoConfirmation() {
        val binding = registration()
        val fields = mapOf("operation_id" to "op","phase" to "prepared","registry_digest" to scope,
            "plan_digest" to ref,"binding_id" to "binding","revision" to 1,"progress_token" to "synthetic-progress")
        client.replyTo = { req ->
            assertEquals("/v1/account-cleanup-operations",req.path)
            assertArrayEquals(req.body,records[Record.PREPARATION])
            answer("version" to account,"confirmation" to "DELETE_ACCOUNT",*fields.toList().toTypedArray())
        }
        val fabricated = Binding(api,4,"forged",scope,ref,HkAuth.Device("wrong"),device)
        issue(Issue.STALE) { Preparation(fabricated).prepare() }
        val prepare = Preparation(binding)
        val plan = prepare.prepare()
        assertSame(plan,saved.last())
        assertThrows(IllegalArgumentException::class.java) { plan.confirm("DELETE_ACCOUNT") }
        issue(Issue.PENDING) { Preparation(binding).prepare() }
        val action = response(records.getValue(Record.PREPARATION)).str("action_id")
        client.replyTo = { req ->
            assertEquals("/v1/account-cleanup-preparations?action_id=$action",req.path)
            answer("version" to account,"preparation" to fields)
        }
        val same = Preparation(binding).original()
        client.replyTo = { req ->
            assertEquals("/v1/account-cleanup-operations/op",req.path)
            assertEquals("synthetic-progress",(req.auth as HkAuth.Cleanup).capability)
            answer("version" to account,"operation_id" to "op","phase" to "prepared","status" to "awaiting_confirmation",
                "revision" to 1,"steps" to emptyList<String>())
        }
        assertFalse(same.progress().revoked)
        host.stateRef = scope
        issue(Issue.SESSION) { same.progress() }
        assertTrue(client.requests.none { it.path.endsWith("/confirmation") })
    }

    @Test fun boundExpiryAndOriginalReport() {
        val binding = registration()
        issue(Issue.DENIED) { DeviceCall(binding,false) }
        val call = DeviceCall(binding,true)
        issue(Issue.DENIED) { call.create() }
        assertFalse(records.containsKey(Record.EXPIRY))
        sync = Instant.EPOCH
        val targets = listOf("device-cache/offline-trip","device-cache/offline-write-residue","device-cache/offline-key-keychain")
        val fields = sortedMapOf("binding_id" to binding.id,"version" to version,"state_ref" to ref,
            "targets" to targets,"reason" to "offline_expired","operation_id" to "operation",
            "invocation_id" to "invocation","scope_digest" to scope,"business_access" to "not_granted")
        val hash = bytes(*fields.toList().toTypedArray()).sha()
        fun envelope() = mapOf("call" to fields,"request_digest" to hash,
            "state" to if (Record.REPORT in records) "unknown" else "pending","receipt_digest" to records[Record.REPORT]?.sha(),
            "receipt_token" to "synthetic-receipt")
        client.replyTo = { req ->
            assertSame(binding.auth,req.auth)
            val raw = records.getValue(Record.EXPIRY)
            val action = response(raw).str("action_id")
            if (req.method == "POST") {
                assertEquals("/v4/cleanup-device-calls",req.path)
                assertArrayEquals(raw,req.body)
            } else assertEquals("/v4/cleanup-device-call-actions?action_id=$action&input_sha256=${raw.sha()}",req.path)
            answer("version" to version,"action_id" to action,"input_sha256" to raw.sha(),"invocation" to envelope())
        }
        assertEquals("pending",call.create().state)
        val restored = DeviceCall(binding,true)
        assertEquals("pending",restored.original().state)
        issue(Issue.ISOLATED_ONLY) { restored.report("confirmed") }
        issue(Issue.STALE) { restored.reportVerified() }
        native = targets.associateWith { Outcome.UNKNOWN }
        client.replyTo = { req ->
            assertEquals("/v4/cleanup-device-receipts",req.path)
            assertEquals("synthetic-receipt",(req.auth as HkAuth.Cleanup).capability)
            assertArrayEquals(records.getValue(Record.REPORT),req.body)
            assertEquals("unknown",response(req.body!!).str("outcome"))
            throw IOException()
        }
        issue(Issue.UNKNOWN) { restored.reportVerified() }
        issue(Issue.STALE) { restored.reportVerified() }
        client.replyTo = { req ->
            assertSame(binding.auth,req.auth)
            assertEquals("/v4/cleanup-device-calls/invocation",req.path)
            answer(*envelope().toList().toTypedArray())
        }
        assertEquals("unknown",restored.query().state)
        client.replyTo = { req ->
            assertSame(binding.auth,req.auth)
            assertEquals("/v2/cleanup-device-completions/invocation?request_digest=$hash",req.path)
            answer("version" to "CLEANUP-DEVICE-COMPLETION@2","operation_id" to "operation","binding_id" to binding.id,
                "invocation_id" to "invocation","request_digest" to hash,"device_state" to "unknown",
                "reason" to "offline_expired","business_access" to "not_granted","receipt_digest" to records[Record.REPORT]!!.sha(),
                "content_status" to "not_applicable","registry_digest" to null,"control_record_protocol" to null,
                "complete_scope" to "original_device_action_only")
        }
        assertEquals("not_applicable",restored.completion().content)
        client.active = false
        issue(Issue.SESSION) { restored.query() }
        assertEquals(1,client.requests.count { it.path == "/v4/cleanup-device-receipts" })
    }

    @Test fun rejectsForeignHostAndCorruptJournal() {
        issue(Issue.SESSION) { Registration(DeviceHost(MeApi(Authenticated()),host)) }
        records[Record.REGISTRATION] = bytes("action_id" to "frozen","device_id" to "other")
        issue(Issue.STALE) { Registration(device).original() }
        assertTrue(client.requests.isEmpty())
    }
}
