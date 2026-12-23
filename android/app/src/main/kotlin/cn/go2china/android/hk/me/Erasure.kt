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
internal class Erasure(private val row: MemoryItem) {
    private val action = id()
    private val range = "owned_trip_derived_scope"
    private val body = bytes("version" to "MEMORY-ERASURE@1", "action_id" to action,"item_id" to row.id,
        "expected_version" to row.version,"derived_range" to range)
    private var operation: String? = null
    private var epoch: Long? = null

    fun submit(confirmedDerivedRange: Boolean): ErasureProgress {
        require(confirmedDerivedRange && row.version < Long.MAX_VALUE)
        return row.api.send(HkRequest("POST","/v1/memory-erasures",body.copyOf()),action,stop = row.id) { decode(it,true) }
    }
    fun progress() = row.api.send(HkRequest("GET","/v1/memory-erasure-progress?action_id=$action")) { decode(it,false) }

    private fun decode(j: JsonObject, post: Boolean): ErasureProgress =
        with(j.envelope("MEMORY-ERASURE-response@1","result").obj()) {
            val common = setOf("action_id","operation_id","item_version","scope_epoch","stop_use","online_status","steps")
            if (post) {
                require(keySet() == common + setOf("item_id","derived_range","precise_item_match","retained","limits"))
                one("item_id",row.id); one("derived_range",range)
                require(!flag("precise_item_match"))
                val retained = setOf("original_chat","accepted_formal_trip","minimum_hashed_barriers")
                val limits = setOf("already_sent_model_requests","already_displayed_history","external_provider_retention")
                require(strings("retained",retained) == retained && strings("limits",limits) == limits)
            } else require(keySet() == common)
            one("action_id",action); one("stop_use","stopped")
            val op = str("operation_id")
            require(op.matches(Regex("memory-erasure-v1:[0-9a-f]{64}")) && (operation == null || op == operation))
            require(number("item_version") == row.version+1)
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
