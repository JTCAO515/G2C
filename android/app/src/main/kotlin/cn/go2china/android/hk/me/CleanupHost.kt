package cn.go2china.android.hk.me

import cn.go2china.android.hk.core.HkClient
import cn.go2china.android.hk.core.HkRequest
import cn.go2china.android.journey.response
import java.io.IOException
import java.time.Duration
import java.time.Instant

/**
 * Trusted native boundary, never populated by a UI or JSON field. The host must hold a
 * single account/device generation, keep capabilities in secure storage, and atomically
 * create (never replace) an original before returning. No Android eraser is installed here.
 */
internal interface CleanupHost {
    val client: HkClient
    val device: String
    val stateRef: String
    val scopeDigest: String
    fun original(kind: Record): ByteArray?
    fun storeNew(kind: Record, raw: ByteArray)
    fun keep(binding: Binding)
    fun keep(invocation: Invocation)
    fun keep(prepared: Prepared)
    fun lastVerifiedOfflineSync(): Instant
    fun nativeEvidence(invocation: Invocation): NativeEvidence
}

internal enum class Record { REGISTRATION, EXPIRY, REPORT, PREPARATION }
internal enum class Outcome { CONFIRMED, UNKNOWN, FAILED }
internal class NativeEvidence(
    val bindingId: String, val invocationId: String, val stateRef: String, val requestDigest: String,
    val targets: Map<String,Outcome>,
)

internal class DeviceHost(val api: MeApi, private val host: CleanupHost) {
    val device = host.device
    val ref = host.stateRef
    val scope = host.scopeDigest
    init {
        require(digest.matches(scope) && digest.matches(ref))
        require(device.matches(Regex("[a-zA-Z0-9][a-zA-Z0-9_.:-]{0,159}")))
    }
    private var enrolled: Binding? = null
    private var prepared: Prepared? = null

    fun requirePrepared(plan: Prepared) {
        verify()
        if (plan !== prepared || plan.binding !== enrolled) throw MeFailure(Issue.STALE)
    }

    fun requireBinding(binding: Binding) {
        verify()
        if (enrolled !== binding) throw MeFailure(Issue.STALE)
    }

    fun savedReport(binding: Binding, invocation: String, request: String): String? {
        requireBinding(binding)
        val raw = host.original(Record.REPORT) ?: return null
        val report = response(raw).exact("version","action_id","operation_id","invocation_id","binding_id","request_digest","outcome")
        report.one("version",binding.version); report.one("binding_id",binding.id)
        report.one("invocation_id",invocation); report.one("request_digest",request)
        return raw.sha()
    }

    fun verify() {
        if (api.client !== host.client || !api.current() || ref != host.stateRef ||
            device != host.device || scope != host.scopeDigest) throw MeFailure(Issue.SESSION)
    }

    // Reading an existing action never authorizes dispatch, even if its first ACK was lost.
    fun action(kind: Record): String {
        verify()
        val saved = host.original(kind) ?: return id()
        val action = response(saved).str("action_id")
        require(action.matches(Regex("[A-Za-z0-9_-]{1,128}")))
        return action
    }

    fun verifyOriginal(kind: Record, raw: ByteArray) {
        verify()
        if (!raw.contentEquals(host.original(kind))) throw MeFailure(Issue.STALE)
    }

    fun stage(kind: Record, request: HkRequest): RecordedRequest {
        verify()
        if (host.original(kind) != null) throw MeFailure(Issue.PENDING)
        val body = requireNotNull(request.body)
        host.storeNew(kind,body.copyOf())
        verifyOriginal(kind,body)
        return RecordedRequest(this,kind,request)
    }

    fun verifyExpiry() {
        verify()
        if (Duration.between(host.lastVerifiedOfflineSync(),Instant.now()) < Duration.ofDays(14))
            throw MeFailure(Issue.DENIED)
    }

    fun verifiedOutcome(binding: Binding, call: Invocation): String {
        requireBinding(binding)
        // An account-linked report can advance server retirement. Never dispatch it here.
        if (call.reason != "offline_expired") throw MeFailure(Issue.DENIED)
        val report = host.nativeEvidence(call)
        if (binding.id != report.bindingId || call.invocation != report.invocationId ||
            ref != report.stateRef || call.hash != report.requestDigest ||
            report.targets.keys != deviceTargets(4,call.reason == "offline_expired").toSet())
            throw MeFailure(Issue.STALE)
        return when {
            Outcome.UNKNOWN in report.targets.values -> "unknown"
            Outcome.FAILED in report.targets.values -> "failed"
            else -> "confirmed"
        }
    }

    fun keep(binding: Binding) {
        persist { host.keep(binding) }
        enrolled = binding
    }
    fun keep(invocation: Invocation) = persist { host.keep(invocation) }
    fun keep(prepared: Prepared) {
        requireBinding(prepared.binding)
        persist { host.keep(prepared) }
        this.prepared = prepared
    }

    private fun persist(save: () -> Unit) {
        verify()
        try {
            save()
        } catch (_: IOException) {
            throw MeFailure(Issue.UNKNOWN)
        }
    }
}

internal class RecordedRequest(private val host: DeviceHost,private val kind: Record,private val original: HkRequest) {
    fun verify(api: MeApi, request: HkRequest) {
        api.checkOwner(host.api)
        val path = when (kind) {
            Record.REGISTRATION -> "/v4/cleanup-devices"
            Record.EXPIRY -> "/v4/cleanup-device-calls"
            Record.REPORT -> "/v4/cleanup-device-receipts"
            Record.PREPARATION -> "/v1/account-cleanup-operations"
        }
        if (request !== original || request.path != path) throw MeFailure(Issue.STALE)
        host.verifyOriginal(kind,requireNotNull(request.body))
    }
}
