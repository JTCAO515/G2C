package cn.go2china.android.hk.me

import cn.go2china.android.hk.core.*
import com.google.gson.JsonObject

// Frozen server target identifiers are checked as data only. They never name Android files or keys.
internal fun deviceTargets(n: Int, offline: Boolean): List<String> {
    val names = if (offline) {
        if (n < 3) listOf("offline-trip") else listOf("offline-trip","offline-write-residue","offline-key-keychain")
    } else buildList {
        addAll(listOf("encrypted-message-file","sdk-session-keychain","message-key-keychain","trip-pending-file",
            "offline-trip","feedback-pending","feedback-key-keychain"))
        if (n >= 2) addAll(listOf("memory-manual-pending","memory-lifecycle-pending","memory-typed-pending",
            "memory-key-keychain","needs-pending","needs-key-keychain"))
        if (n >= 3) addAll(listOf("memory-history-pending","trip-scoped-pending","needs-planning-pending",
            "trip-key-keychain","offline-key-keychain","offline-write-residue"))
        if (n == 4) addAll(listOf("memory-erasure-pending","memory-candidate-pending"))
    }
    return names.map { "device-cache/$it" }
}
internal class Binding(val api: MeApi, val n: Int, val id: String, val scope: String, val ref: String, val auth: HkAuth.Device, val host: DeviceHost? = null) {
    val version = "CLEANUP-DEVICE@$n"
}

private fun JsonObject.recovered(version: String, action: String, hash: String, name: String): JsonObject {
    exact("request_id","version","action_id","input_sha256",name)
    one("version",version); one("action_id",action); one("input_sha256",hash)
    if (field(name).isJsonNull) throw MeFailure(Issue.PENDING)
    return field(name).obj()
}

internal class Registration(private val api: MeApi, private val device: String, private val ref: String,
                            private val scope: String, private val n: Int = 4, private val host: DeviceHost? = null) {
    constructor(host: DeviceHost) : this(host.api,host.device,host.ref,host.scope,4,host)
    init {
        if (!api.isolated && (host == null || host.api !== api || n != 4 || device != host.device ||
            ref != host.ref || scope != host.scope)) throw MeFailure(Issue.ISOLATED_ONLY)
        require(n in 1..4 && digest.matches(ref) && digest.matches(scope))
        require(device.matches(Regex("[a-zA-Z0-9][a-zA-Z0-9_.:-]{0,159}")))
    }
    private val version = "CLEANUP-DEVICE@$n"
    private val action = host?.action(Record.REGISTRATION) ?: id()
    private val body = bytes("version" to version,"action_id" to action,"device_id" to device,"state_ref" to ref)
    private var binding: String? = null

    fun register(): Binding {
        val request = HkRequest("POST","/v$n/cleanup-devices",body.copyOf())
        return api.send(request,action,recorded = host?.stage(Record.REGISTRATION,request)) { decode(it,true) }
    }
    fun original(): Binding {
        require(n >= 3)
        host?.verifyOriginal(Record.REGISTRATION,body)
        val path = "/v$n/cleanup-device-registrations?action_id=$action&input_sha256=${body.sha()}"
        return api.send(HkRequest("GET",path)) { decode(it.recovered(version,action,body.sha(),"registration"),false) }
    }
    private fun decode(j: JsonObject, direct: Boolean): Binding = with(j) {
        val keys = setOf("version","binding_id","device_id","state_ref","scope_digest","device_token","server_time","business_access")
        require(keySet() == if (direct) keys + "request_id" else keys)
        one("version",version); one("device_id",device); one("state_ref",ref); one("scope_digest",scope)
        one("business_access","not_granted"); number("server_time")
        val id = safeId("binding_id")
        require(binding == null || binding == id)
        Binding(api,n,id,scope,ref,HkAuth.Device(capability("device_token")),host).also { host?.keep(it); binding = id }
    }
}

internal class Invocation(val operation: String, val invocation: String, val hash: String, val reason: String,
                          val state: String, val receipt: String?, val auth: HkAuth.Cleanup)
internal class Completion(val device: String, val content: String)
private fun JsonObject.receipt(state: String): String? = optional("receipt_digest").also {
    require((state == "pending") == (it == null) && (it == null || digest.matches(it)))
}

internal class DeviceCall(private val binding: Binding, offline: Boolean) {
    private val n = binding.n
    private val host = binding.host
    init {
        if (!binding.api.isolated && (host == null || !offline || n != 4)) throw MeFailure(Issue.DENIED)
    }
    private val action = host?.action(Record.EXPIRY) ?: id()
    private val reason = if (offline) "offline_expired" else "session_invalid"
    private val path = "/v$n/cleanup-device-calls"
    private val body = if (n >= 3) bytes("version" to binding.version,"action_id" to action,
        "binding_id" to binding.id,"reason" to reason)
    else bytes("version" to binding.version,"binding_id" to binding.id,"reason" to reason)
    private var original: Invocation? = null
    private var reportHash: String? = null

    fun create(): Invocation {
        host?.requireBinding(binding)
        host?.verifyExpiry()
        val request = HkRequest("POST",path,body.copyOf(),auth = binding.auth)
        return binding.api.send(request,action,recorded = host?.stage(Record.EXPIRY,request)) {
            if (n >= 3) recovered(it) else decode(it,true)
        }
    }
    fun original(): Invocation {
        require(n >= 3)
        host?.requireBinding(binding)
        host?.verifyOriginal(Record.EXPIRY,body)
        val route = "/v$n/cleanup-device-call-actions?action_id=$action&input_sha256=${body.sha()}"
        return binding.api.send(HkRequest("GET",route,auth = binding.auth),decode = ::recovered)
    }
    private fun recovered(j: JsonObject) =
        decode(j.recovered(binding.version,action,body.sha(),"invocation"),false)

    private fun decode(j: JsonObject, direct: Boolean): Invocation {
        val keys = setOf("call","request_digest","state","receipt_digest","receipt_token")
        require(j.keySet() == if (direct) keys + "request_id" else keys)
        val c = j.field("call").obj().exact("version","operation_id","invocation_id","binding_id","scope_digest",
            "state_ref","reason","targets","business_access")
        c.one("version",binding.version); c.one("binding_id",binding.id); c.one("scope_digest",binding.scope)
        c.one("business_access","not_granted"); c.one("state_ref",binding.ref)
        val actual = c.one("reason",reason,"account_cleanup")
        val operation = c.safeId("operation_id")
        val invocation = c.safeId("invocation_id")
        require(c.list("targets").map { it.string() } == deviceTargets(n,actual == "offline_expired"))
        // The shared strict JSON reader sorts members. This descriptor contains ASCII identifiers only.
        val hash = j.one("request_digest",c.toString().toByteArray().sha())
        val state = j.one("state","pending","unknown","failed","confirmed")
        val receipt = j.receipt(state)
        original?.let {
            require(it.hash == hash && it.invocation == invocation && it.operation == operation)
            if (it.state in setOf("confirmed","failed")) require(it.receipt == receipt && it.state == state)
        }
        if (host != null) reportHash = host.savedReport(binding,invocation,hash)
        if (reportHash != null) require(receipt == reportHash)
        return Invocation(operation,invocation,hash,actual,state,receipt,HkAuth.Cleanup(j.capability("receipt_token")))
            .also { host?.keep(it); original = it }
    }

    fun query(): Invocation {
        val call = requireNotNull(original)
        host?.requireBinding(binding)
        return binding.api.send(HkRequest("GET","$path/${call.invocation}",auth = binding.auth)) { decode(it,true) }
    }

    // A native result must already exist for the exact invocation and every target.
    fun reportVerified(): Invocation {
        val evidence = requireNotNull(host).verifiedOutcome(binding,requireNotNull(original))
        return sendReport(evidence)
    }

    fun report(outcome: String): Invocation {
        if (!binding.api.isolated) throw MeFailure(Issue.ISOLATED_ONLY)
        return sendReport(outcome)
    }

    private fun sendReport(outcome: String): Invocation {
        val call = requireNotNull(original)
        require(call.state == "pending" && outcome in setOf("unknown","failed","confirmed"))
        val raw = bytes("version" to binding.version,"action_id" to id(),"operation_id" to call.operation,
            "invocation_id" to call.invocation,"binding_id" to binding.id,"request_digest" to call.hash,"outcome" to outcome)
        if (reportHash != null) throw MeFailure(Issue.STALE)
        val request = HkRequest("POST","/v$n/cleanup-device-receipts",raw,auth = call.auth)
        val record = host?.stage(Record.REPORT,request)
        reportHash = raw.sha()
        return binding.api.send(request,"report-${call.invocation}",recorded = record) { j ->
            j.one("state",outcome)
            decode(j,true)
        }
    }

    fun completion(): Completion {
        require(n >= 3)
        val call = requireNotNull(original)
        host?.requireBinding(binding)
        val route = "/v${n-2}/cleanup-device-completions/${call.invocation}?request_digest=${call.hash}"
        return binding.api.send(HkRequest("GET",route,auth = binding.auth,maxResponseBytes = 4096)) { j ->
            with(j) {
                exact("version","request_id","operation_id","binding_id","invocation_id","request_digest","reason",
                    "device_state","receipt_digest","content_status","registry_digest","control_record_protocol",
                    "complete_scope","business_access")
                one("version","CLEANUP-DEVICE-COMPLETION@${n-2}"); one("operation_id",call.operation)
                one("binding_id",binding.id); one("invocation_id",call.invocation); one("request_digest",call.hash)
                one("reason",call.reason); one("business_access","not_granted")
                val state = one("device_state","pending","unknown","confirmed","failed")
                val receipt = receipt(state)
                if (call.receipt != null || reportHash != null) require(receipt == (reportHash ?: call.receipt) && receipt != null)
                if (call.state in setOf("failed","confirmed")) require(state == call.state)
                val content = if (call.reason == "account_cleanup") {
                    one("complete_scope","frozen_online_domains_only"); hash("registry_digest")
                    require(optional("control_record_protocol") in setOf(null,"CLEANUP-CONTROL-RECORDS@1"))
                    one("content_status","in_progress","unknown","blocked","failed","complete")
                } else {
                    one("complete_scope","original_device_action_only")
                    require(field("registry_digest").isJsonNull && field("control_record_protocol").isJsonNull)
                    one("content_status","not_applicable")
                }
                Completion(state,content)
            }
        }
    }
}
