package cn.go2china.android.hk.me

import cn.go2china.android.hk.core.HkRequest
import cn.go2china.android.hk.core.HkClient
import com.google.gson.JsonObject
import java.time.Instant
import java.util.WeakHashMap

internal class Feedback(private val api: MeApi, problem: String, expectation: String,
                        private val message: String? = null, private val run: String? = null) {
    private val action = id()
    private val body: ByteArray
    init {
        require(problem.isNotBlank() && (run == null || message != null))
        require(listOf(problem, expectation).all { '\u0000' !in it && it.toByteArray().size <= 6000 })
        val refs = listOfNotNull(message?.let { "message" to it }, run?.let { "run" to it }).map { (kind, ref) ->
            require(ref.isNotBlank() && '\u0000' !in ref && ref.toByteArray().size <= 1024)
            mapOf("kind" to kind, "id" to ref)
        }
        body = bytes("action_id" to action,"problem" to problem,"expectation" to expectation,"references" to refs)
        require(body.size <= 16384)
    }
    fun submit(): Instant {
        api.checkOwner(api)
        val key = FeedbackKey(action,body.sha(),message,run)
        synchronized(pending) {
            if (pending.containsKey(api.client)) throw MeFailure(Issue.PENDING)
            pending[api.client] = key
        }
        try {
            val result = api.send(HkRequest("POST", "/v1/feedback", body.copyOf()), action) { key.receipt(it, false) }
            clear(api,key)
            return result
        } catch (failure: MeFailure) {
            if (failure.issue != Issue.UNKNOWN) clear(api,key)
            throw failure
        }
    }
    fun original() = FeedbackKey(action,body.sha(),message,run).lookup(api)
}

// Keep only the original receipt selectors while this login is alive, never the draft or a client reference.
private val pending = WeakHashMap<HkClient, FeedbackKey>()
private fun clear(api: MeApi, key: FeedbackKey) {
    synchronized(pending) { pending.remove(api.client,key) }
}
internal fun MeApi.hasPendingFeedback() = synchronized(pending) { pending.containsKey(client) }
internal fun MeApi.checkFeedback(): Instant {
    val key = synchronized(pending) { pending[client] } ?: throw MeFailure(Issue.STALE)
    return key.lookup(this)
}

private class FeedbackKey(val action: String, val hash: String, val message: String?, val run: String?) {
    fun lookup(api: MeApi): Instant {
        val result = api.send(HkRequest("GET", "/v1/feedback-action-receipts?action_id=$action")) { receipt(it,true) }
        synchronized(pending) { if (pending[api.client]?.action == action) pending.remove(api.client) }
        return result
    }

    fun receipt(j: JsonObject, read: Boolean): Instant {
        val raw = j.envelope(null, "receipt")
        if (raw.isJsonNull && read) throw MeFailure(Issue.PENDING)
        return with(raw.obj().exact("action_id","input_sha256","submitted_at","status","message_en","message_zh","source")) {
            one("action_id", action); one("input_sha256",hash); one("status","submitted")
            one("message_en","Feedback submitted."); one("message_zh","反馈已提交。")
            if (message == null) require(field("source").isJsonNull) else with(field("source").obj()) {
                exact("message_id","conversation_id","generation","message_sequence","run_id","message_input_sha256",
                    "run_status_at_read","event_highwater_at_read")
                one("message_id", message)
                if (run == null) str("run_id") else one("run_id", run)
                str("conversation_id"); str("generation"); number("message_sequence"); number("event_highwater_at_read",0)
                require(digest.matches(str("message_input_sha256")))
                one("run_status_at_read","queued","running","completed","failed","cancelled","context_invalid","unknown")
            }
            requireNotNull(stamp("submitted_at"))
        }
    }
}

internal class Usage(val status: String, val unit: String, val reserved: String, val confirmed: String?,
                     val output: String?, val cancelled: Boolean, val exceeded: Boolean)

internal fun MeApi.usage(attempt: String): Usage {
    require(attempt.length <= 200)
    return send(HkRequest("GET","/v1/usage-attempt-status?attempt_id=${query(attempt)}")) { j ->
        with(j.envelope(null, "attempt").obj()) {
            exact("attempt_id","operation_id","run_id","status","unit","reserved_units","confirmed_units",
                "confirmed_output","receipt_id","cancelled","exceeded","message_en","message_zh")
            one("attempt_id",attempt); str("operation_id"); str("run_id"); str("message_en"); str("message_zh")
            val status = one("status","reserved","unknown","released","settled")
            val reserved = str("reserved_units")
            require(reserved.matches(Regex("[1-9][0-9]*")))
            val confirmed = optional("confirmed_units")
            val output = optional("confirmed_output")
            require(listOf(confirmed, output, optional("receipt_id")).all { (it != null) == (status == "settled") })
            require(listOfNotNull(confirmed,output).all { it.matches(Regex("0|[1-9][0-9]*")) })
            Usage(status, str("unit"), reserved, confirmed, output, flag("cancelled"), flag("exceeded"))
        }
    }
}
