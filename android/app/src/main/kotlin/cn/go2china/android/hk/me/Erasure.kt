package cn.go2china.android.hk.me

import cn.go2china.android.hk.core.HkRequest
import com.google.gson.JsonObject

internal fun JsonObject.steps(protected: Boolean = false): Map<String,String> {
    val result = mutableMapOf<String,String>()
    list("steps").forEach { with(it.obj()) {
        if (protected) {
            exact("target","state","reason")
            one("reason","original_result_confirmed","original_result_unknown","original_result_failed","hook_unavailable",
                "original_call_in_progress","revocation_unconfirmed","task_stop_unconfirmed","pending_original_result")
        } else exact("target","state")
        val state = one("state","pending","in_progress","unknown","failed","confirmed")
        require(result.put(str("target"),state) == null)
    } }
    return result
}

internal class ErasureProgress(val online: String, val steps: Map<String,String>)

// The HK item barrier stops use separately from online domain cleanup. No local purge is implied.
internal class Erasure private constructor(
    internal val api: MeApi, internal val item: String, internal val expected: Long,
    internal val action: String, private var operation: String?, private var epoch: Long?, private val row: MemoryItem?,
) {
    constructor(row: MemoryItem) : this(row.api,row.id,row.version,id(),null,null,row)
    internal val range = "owned_trip_derived_scope"

    private val original = bytes("version" to "MEMORY-ERASURE@1","action_id" to action,"item_id" to item,
        "expected_version" to expected,"derived_range" to range)
    // Restored records are read-only. No fresh decision can turn a progress read into another POST.
    val review = row?.let { Review.Erase(it,action,range,original.sha()) }
    fun submit(journal: DecisionJournal): ErasureProgress {
        val intent = review ?: throw MeFailure(Issue.STALE)
        require(expected < Long.MAX_VALUE && original.size <= 32768 && item.length <= 4096)
        return api.send(HkRequest("POST","/v1/memory-erasures",original.copyOf()),action,
            stop = item,generation = intent.item.generation,itemId = item,
            approval = ProtectedChange(intent,journal)) { decode(it,true) }
    }

    // Only restore an original from the authenticated host journal. Never ask for an action ID in UI.
    companion object {
        fun restore(api: MeApi, journal: ErasureJournal): Erasure {
            api.checkOwner(api)
            if (api.client !== journal.client) throw MeFailure(Issue.SESSION)
            val raw = journal.original()
            val j = cn.go2china.android.journey.response(raw)
            j.exact("version","action_id","item_id","expected_version","derived_range")
            j.one("version","MEMORY-ERASURE@1"); j.one("derived_range","owned_trip_derived_scope")
            val version = j.number("expected_version")
            require(version < Long.MAX_VALUE && raw.size <= 32768)
            val operation = journal.operation
            require(operation.matches(Regex("memory-erasure-v1:[0-9a-f]{64}")) && journal.epoch > 0)
            return Erasure(api,j.str("item_id"),version,j.str("action_id"),operation,journal.epoch,null)
        }
    }
    fun progress() = api.send(HkRequest("GET","/v1/memory-erasure-progress?action_id=${query(action)}")) { decode(it,false) }

    internal fun decode(j: JsonObject, post: Boolean): ErasureProgress =
        with(j.envelope("MEMORY-ERASURE-response@1","result").obj()) {
            val common = setOf("action_id","operation_id","item_version","scope_epoch","stop_use","online_status","steps")
            if (post) {
                require(keySet() == common + setOf("item_id","derived_range","precise_item_match","retained","limits"))
                one("item_id",item); one("derived_range",range)
                require(!flag("precise_item_match"))
                val retained = setOf("original_chat","accepted_formal_trip","minimum_hashed_barriers")
                val limits = setOf("already_sent_model_requests","already_displayed_history","external_provider_retention")
                require(strings("retained",retained) == retained && strings("limits",limits) == limits)
            } else require(keySet() == common)
            one("action_id",action); one("stop_use","stopped")
            val op = str("operation_id")
            require(op.matches(Regex("memory-erasure-v1:[0-9a-f]{64}")) && (operation == null || op == operation))
            require(number("item_version") == expected+1)
            val currentEpoch = number("scope_epoch")
            require(epoch == null || currentEpoch == epoch)
            val online = one("online_status","in_progress","blocked","unknown","failed","complete")
            val steps = steps()
            val targets = setOf("business/message","checkpoints/run","business/usage","memory-derived",
                "business/memory-management-actions","business/trip-authoritative","business/memory-authoritative","business/cleanup-metadata")
            require(steps.keys == targets || (online == "unknown" && steps.isEmpty()))
            if (online == "complete") require(steps.values.all { it == "confirmed" })
            operation = op
            epoch = currentEpoch
            ErasureProgress(online, steps)
        }
}

internal interface ErasureJournal {
    val client: cn.go2china.android.hk.core.HkClient
    val operation: String
    val epoch: Long
    fun original(): ByteArray
}
