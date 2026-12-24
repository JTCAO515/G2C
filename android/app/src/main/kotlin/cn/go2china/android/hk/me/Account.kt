package cn.go2china.android.hk.me

import cn.go2china.android.hk.core.*
import com.google.gson.JsonObject

private const val ACCOUNT = "CLEANUP-API@1"
private const val OPERATIONS = "/v1/account-cleanup-operations"
internal fun JsonObject.safeId(key: String) = str(key).also {
    require(it.matches(Regex("[A-Za-z0-9][A-Za-z0-9_.:-]{0,159}")))
}
internal fun JsonObject.hash(key: String) = str(key).also { require(digest.matches(it)) }
internal fun JsonObject.capability(key: String) = str(key).also { require(it.all { ch -> ch.code in 33..126 }) }

internal class AccountStatus(val status: String, val online: String?, val revoked: Boolean)
internal class Preparation(private val binding: Binding) {
    private val host = binding.host
    private val action = host?.action(Record.PREPARATION) ?: id()
    private val body = bytes("version" to ACCOUNT,"action_id" to action,"binding_id" to binding.id)
    private var original: Prepared? = null
    // Review only. The operation and its frozen registry are chosen by the server.
    fun prepare(): Prepared {
        host?.requireBinding(binding)
        val request = HkRequest("POST",OPERATIONS,body.copyOf())
        return binding.api.send(request,action,recorded = host?.stage(Record.PREPARATION,request)) { j ->
            j.one("version",ACCOUNT); j.one("confirmation","DELETE_ACCOUNT")
            decode(j,true)
        }
    }

    fun original(): Prepared {
        host?.requireBinding(binding)
        host?.verifyOriginal(Record.PREPARATION,body)
        return binding.api.send(HkRequest("GET","/v1/account-cleanup-preparations?action_id=$action")) { j ->
            val raw = j.envelope(ACCOUNT,"preparation")
            if (raw.isJsonNull) throw MeFailure(Issue.PENDING)
            decode(raw.obj(),false)
        }
    }

    private fun decode(j: JsonObject, direct: Boolean): Prepared {
        val keys = setOf("operation_id","phase","registry_digest","plan_digest","binding_id","progress_token","revision")
        require(j.keySet() == if (direct) keys + setOf("request_id","version","confirmation") else keys)
        j.one("binding_id",binding.id)
        val op = j.safeId("operation_id")
        val registry = j.hash("registry_digest")
        val plan = j.hash("plan_digest")
        val revision = j.number("revision",0)
        val phase = j.one("phase","prepared","confirmed")
        original?.let { require(it.operation == op && it.registry == registry && it.plan == plan && it.revision <= revision) }
        return Prepared(binding,op,registry,plan,revision,phase,j.capability("progress_token"),host).also { host?.keep(it); original = it }
    }
}

internal class Prepared(internal val binding: Binding, val operation: String, val registry: String, val plan: String,
                        val revision: Long, internal val phase: String, internal val token: String, private val host: DeviceHost? = null) {
    internal val api = binding.api
    private val body = bytes("confirmation" to "DELETE_ACCOUNT","registry_digest" to registry,"version" to ACCOUNT)
    val review = Review.Retire(this,body.sha())

    fun confirm(journal: DecisionJournal): AccountStatus {
        require(phase == "prepared")
        return api.send(HkRequest("POST","$OPERATIONS/$operation/confirmation",body.copyOf()),
            "confirm-$operation",retire = true,approval = ProtectedChange(review,journal),decode = ::decode)
    }

    fun progress(): AccountStatus {
        host?.verify()
        return api.send(HkRequest("GET","$OPERATIONS/$operation",auth = HkAuth.Cleanup(token)),decode = ::decode)
    }

    internal fun decode(j: JsonObject): AccountStatus = with(j) {
        one("version",ACCOUNT); one("operation_id",operation)
        val steps = steps()
        val common = setOf("version","request_id","operation_id","phase","status","steps")
        if (one("phase","prepared","confirmed") == "prepared") {
            require(phase == "prepared")
            val status = one("status","blocked","awaiting_confirmation")
            if (status == "blocked") {
                require(keySet() == common + setOf("reason","business_access"))
                one("business_access","unchanged"); one("reason","domain_hooks_unavailable")
            } else {
                require(keySet() == common + "revision" && number("revision",0) >= revision && steps.isEmpty())
            }
            return AccountStatus(status,null,false)
        }
        val fields = common + setOf("online_status","revision","devices","obligations","complete_scope","business_access")
        require(keySet() == fields || (keySet() == fields + "reason" && str("reason").isNotBlank()))
        require(number("revision",0) >= revision)
        one("business_access","revoked"); one("complete_scope","frozen_online_domains_only")
        with(field("obligations").obj().exact("backups","other_devices","external")) {
            one("backups","unverified_30_day_rolling"); one("other_devices","pending_actual_receipts"); one("external","unverified")
        }
        list("devices").forEach { with(it.obj().exact("binding_id","invocation_id","state","provenance")) {
            safeId("binding_id"); safeId("invocation_id"); one("state","pending","confirmed","failed","unknown")
            one("provenance","authenticated_current_device_report")
        } }
        val online = one("online_status","blocked","unknown","failed","in_progress","complete")
        val aggregate = one("status","blocked","unknown","failed","in_progress")
        if (online == "complete") require(steps.isNotEmpty() && steps.values.all { it == "confirmed" })
        if (online in setOf("failed","unknown","blocked")) require(aggregate == online)
        AccountStatus(aggregate,online,true)
    }
}

// Earlier CURRENT-account-only projection, independent of a retirement capability.
internal fun MeApi.currentCleanup(operation: String): String {
    require(operation.matches(Regex("[A-Za-z0-9][A-Za-z0-9_.:/-]{0,159}")))
    return send(HkRequest("GET","/v1/account-cleanup-progress?operation_id=${query(operation)}")) { j ->
        with(j.envelope(null,"progress").obj().exact("operation_id","revision","status","steps","reasons")) {
            one("operation_id",operation); number("revision",0)
            val status = one("status","blocked","unknown","failed","complete","awaiting_revocation","in_progress")
            val states = steps(protected = true)
            require(states.size in 1..128)
            val reasons = strings("reasons",setOf("coverage_incomplete","registry_review_required","hook_unavailable",
                "original_result_unknown","original_result_failed"))
            if (status == "complete") require(reasons.isEmpty() && states.values.all { it == "confirmed" })
            status
        }
    }
}
