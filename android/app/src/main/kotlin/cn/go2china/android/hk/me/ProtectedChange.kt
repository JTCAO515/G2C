package cn.go2china.android.hk.me

import cn.go2china.android.hk.core.HkAuth
import cn.go2china.android.hk.core.HkRequest
import java.io.IOException
import java.time.Instant

/**
 * Native-only authority, with no implementation or factory in the application. A host must show the
 * complete target and consequences, obtain a fresh explicit decision, then retain the original and
 * consume that decision atomically before dispatch. It must fence the same account/item across
 * restarts until reconciliation, including all business clients after possible account revocation.
 */
internal interface DecisionJournal {
    val device: DeviceHost
    fun approved(): Approval?
    fun consumeAndStore(decision: Approval, original: ByteArray)
    fun dispatched(review: Review): ByteArray?
}

// These values are local review material. Never serialize them into an HTTP request.
internal sealed class Review(val api: MeApi, val inputHash: String) {
    class Withdraw(val item: MemoryItem, val action: String, hash: String) : Review(item.api,hash)
    class Erase(val item: MemoryItem, val action: String, val derivedRange: String, hash: String) : Review(item.api,hash)
    class Retire(val prepared: Prepared, hash: String) : Review(prepared.api,hash)
}
internal enum class Acknowledgement { STOP_ITEM_AND_SOURCES, ERASE_ITEM_AND_TRIP_DERIVATIVES, DELETE_ACCOUNT }

internal class Approval(
    val review: Review, val acknowledgement: Acknowledgement, val expiresAt: Instant,
    val device: DeviceHost,
)

// This proof is checked at the serialized dispatch boundary, after all ordinary session, replay,
// generation and pending-operation fences. Even an isolated client must provide the exact decision.
internal class ProtectedChange(private val review: Review,private val journal: DecisionJournal) {
    fun consume(api: MeApi, request: HkRequest, action: String?) {
        api.checkOwner(review.api)
        val device = journal.device
        api.checkOwner(device.api)
        device.verify()
        val decision = try {
            journal.approved() ?: throw MeFailure(Issue.DENIED)
        } catch (_: IOException) {
            throw MeFailure(Issue.UNAVAILABLE)
        }
        if (decision.review !== review || decision.device !== device || !Instant.now().isBefore(decision.expiresAt))
            throw MeFailure(Issue.DENIED)
        val body = requireNotNull(request.body)
        if (request.auth != HkAuth.Session || request.method != "POST" || review.inputHash != body.sha())
            throw MeFailure(Issue.STALE)
        val required = when (review) {
            is Review.Withdraw -> {
                api.requireObserved(review.item)
                val n = if (review.item.legacy) 1 else 2
                if (action != review.action || request.path != "/v$n/memory-withdrawal-actions" ||
                    (n == 1 && !api.isolated)) throw MeFailure(Issue.STALE)
                Acknowledgement.STOP_ITEM_AND_SOURCES
            }
            is Review.Erase -> {
                api.requireObserved(review.item)
                if (action != review.action || request.path != "/v1/memory-erasures" ||
                    review.derivedRange != "owned_trip_derived_scope") throw MeFailure(Issue.STALE)
                Acknowledgement.ERASE_ITEM_AND_TRIP_DERIVATIVES
            }
            is Review.Retire -> {
                val plan = review.prepared
                device.requirePrepared(plan)
                if (plan.phase != "prepared" || action != "confirm-${plan.operation}" ||
                    request.path != "/v1/account-cleanup-operations/${plan.operation}/confirmation")
                    throw MeFailure(Issue.STALE)
                Acknowledgement.DELETE_ACCOUNT
            }
        }
        if (decision.acknowledgement != required) throw MeFailure(Issue.DENIED)
        try {
            if (journal.dispatched(review) != null) throw MeFailure(Issue.STALE)
            journal.consumeAndStore(decision,body.copyOf())
            if (!body.contentEquals(journal.dispatched(review)) || journal.approved() != null)
                throw MeFailure(Issue.UNKNOWN)
        } catch (_: IOException) {
            throw MeFailure(Issue.UNKNOWN)
        }
        device.verify()
        if (journal.device !== device || !Instant.now().isBefore(decision.expiresAt)) throw MeFailure(Issue.STALE)
    }
}

internal fun HkRequest.needsDecision(): Boolean = method == "POST" && (
    path == "/v1/memory-erasures" || path == "/v1/memory-withdrawal-actions" ||
    path == "/v2/memory-withdrawal-actions" ||
    (path.startsWith("/v1/account-cleanup-operations/") && path.endsWith("/confirmation"))
)
