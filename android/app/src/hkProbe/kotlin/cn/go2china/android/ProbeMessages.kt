package cn.go2china.android

import cn.go2china.android.hk.core.HkRequest
import cn.go2china.android.hk.core.HkResponse
import cn.go2china.android.hk.lio.LioSend
import cn.go2china.android.hk.lio.digest
import cn.go2china.android.journey.*
import com.google.gson.JsonArray
import com.google.gson.JsonNull
import com.google.gson.JsonObject
import java.util.UUID

private const val OLD_CHAT = "lio-dialogue-bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb"
private const val OLD_MID = "legacy-preview"
private const val HELP = "open_local_support"

/** A single in-memory default conversation, never a source of credentials or real runs. */
internal class ProbeMessages(private val mode: ProbeMode) {
    private val cid = "lio-dialogue-" + "a".repeat(32)
    private val contextId = UUID.randomUUID().toString().replace("-", "")
    private val generation = UUID.randomUUID().toString()
    private val history = mutableListOf<JsonObject>()
    private val lookups = mutableMapOf<String, JsonObject>()
    private val originals = mutableMapOf<String, JsonObject>()
    private val receipts = mutableMapOf<String, JsonObject>()
    private val support = mutableSetOf<String>()

    init {
        if (mode == ProbeMode.Beijing) {
            val row = probeExample("lio-examples.json")["en"].obj()["messages"].asJsonArray.single().obj()
            record(row)
        } else if (mode == ProbeMode.Upcoming) {
            val page = probeExample("tf105-traveler.json")["datedChat"].obj()
            require(page.text("conversation_id") == cid)
            page["messages"].asJsonArray.forEach { record(it.obj()) }
        }
    }

    fun reply(request: HkRequest): HkResponse? {
        val route = request.method + " " + request.path
        if (mode == ProbeMode.Legacy) return legacy(route)
        return when {
            route == "GET /v4/lio/timeline" || route == "GET /v4/lio/timeline?conversation_id=$cid" ->
                probeReply(JsonObject().apply {
                    addProperty("version", "LIO-timeline.4")
                    addProperty("conversation_id", cid.takeIf { history.isNotEmpty() })
                    add("messages", JsonArray().apply { history.takeLast(20).forEach { add(it) } })
                    addProperty("next_before", if (history.size > 20) history[history.size - 20].text("message_id") else null)
                })
            route == "POST /v1/feedback" -> feedback(requireNotNull(request.body))
            route.startsWith("GET /v1/feedback-action-receipts?action_id=") ->
                receipts[route.substringAfterLast('=')]?.let(::probeReply)
            route == "POST /v4/lio/messages" -> send(requireNotNull(request.body))
            route.startsWith("GET /v4/lio/messages?") -> probeReply(JsonObject().apply {
                addProperty("version", "LIO-message-lookup.4")
                add("receipt", lookups[request.path] ?: JsonNull.INSTANCE)
            })
            route == "GET /v4/lio/trip?conversation_id=$cid" && history.isNotEmpty() ->
                probeReply(probeExample("lio-trip-history-examples.4.json")["mixed_history"].obj())
            route.startsWith("GET /v4/lio/local-support-action?conversation_id=$cid&message_id=") -> {
                val mid = route.substringAfterLast('=')
                if (mid !in originals) return null
                probeReply(JsonObject().apply {
                    addProperty("version", "LIO-local-support-action.1")
                    addProperty("conversation_id", cid)
                    addProperty("message_id", mid)
                    addProperty("action", HELP.takeIf { mid in support })
                })
            }
            route.startsWith("GET /v6/run-display?message_id=") -> runReply(route.substringAfterLast('='), false)
            route.startsWith("GET /v3/run-draft-status?message_id=") -> runReply(route.substringAfterLast('='), true)
            else -> null
        }
    }

    private fun feedback(bytes: ByteArray): HkResponse {
        val body = response(bytes)
        val key = body.text("action_id")
        val sha = digest(bytes)
        receipts[key]?.let {
            return if (it["receipt"].obj().text("input_sha256") == sha) probeReply(it) else probeError(409, "conflict")
        }
        val refs = body.field("references").asJsonArray.map { it.obj() }
        val message = refs.singleOrNull { it.text("kind") == "message" }?.text("id")
        val source = message?.let {
            val original = originals[it] ?: return probeError(404, "unknown_message")
            val run = refs.singleOrNull { ref -> ref.text("kind") == "run" }
            if (run != null && run.text("id") != original.text("run_id")) return probeError(409, "conflict")
            JsonObject().apply {
                for (name in listOf("message_id", "conversation_id", "generation", "run_id")) add(name, original[name])
                add("message_sequence", original["sequence"])
                add("message_input_sha256", original["input_sha256"])
                addProperty("run_status_at_read", "completed")
                addProperty("event_highwater_at_read", 4)
            }
        }
        require(refs.isEmpty() || source != null)
        val receipt = probeJson("""{"status":"submitted","message_en":"Feedback submitted.","message_zh":"反馈已提交。"}""")
        receipt.addProperty("action_id", key)
        receipt.addProperty("input_sha256", sha)
        receipt.addProperty("submitted_at", java.time.Instant.now().toString())
        receipt.add("source", source)
        val envelope = JsonObject().apply {
            addProperty("request_id", PROBE_TRACE)
            add("receipt", receipt)
        }
        receipts[key] = envelope
        return probeReply(envelope)
    }

    private fun send(bytes: ByteArray): HkResponse {
        val input = response(bytes)
        val mid = input.text("message_id")
        val lookup = LioSend.restore(mid, bytes).lookup().path
        lookups[lookup]?.let { return probeReply(it) }
        if (mid in originals) return probeError(409, "conflict")
        val text = input.text("text")
        val zh = input.text("locale") == "zh"
        val help = text.trim().lowercase() in setOf("help", "求助")
        val answer = when {
            help && zh -> "离线演练：请查看本地帮助卡。"
            help -> "Offline demo · Open Local help to view the assistance card."
            mode == ProbeMode.Today && zh -> "今天可以从恭王府出发，14:30 去首都博物馆，18:30 到鲜鱼口吃烤鸭。出发前请核对预约。"
            mode == ProbeMode.Today -> "Start at Prince Kung’s Palace. Your next stops are the Capital Museum at 14:30 and roast duck on Xianyukou Street at 18:30. Check reservations before leaving."
            mode == ProbeMode.Empty && ("晚餐" in text || "dinner" in text.lowercase()) ->
                if (zh) "还没有晚餐安排。可以考虑 18:30 吃烤鸭。" else "No dinner is planned yet. How about roast duck at 18:30?"
            mode == ProbeMode.Empty && zh -> "这个演示账号还没有行程。可以先看看工具箱里的城市精选。"
            mode == ProbeMode.Empty -> "This sample account has no trip yet. Explore city picks in Toolkit."
            zh -> "离线示例：北京第 2 天 18:30 吃烤鸭。"
            else -> "Offline sample · Peking duck dinner is at 18:30 on day 2 in Beijing."
        }
        val row = probeJson("""{"status":"completed","failure":null,"activity":null,"trip":null,"memory":null,"progress":null,"sources":[],"question_groups":[],"profile":[],"notices":[],"exits":[]}""")
        row.addProperty("message_id", mid)
        row.addProperty("text", text)
        row.addProperty("answer", answer)
        row.add("segments", JsonArray().apply {
            add(JsonObject().apply { addProperty("purpose", "response"); addProperty("text", answer) })
        })
        record(row)
        if (help) support.add(mid)
        val receipt = JsonObject().apply {
            addProperty("version", "LIO-message-receipt.4")
            addProperty("message_id", mid)
            addProperty("conversation_id", cid)
        }
        lookups[lookup] = receipt
        return probeReply(receipt)
    }

    // demo_dialogue._receive uses an inner MESSAGE-send.2, regardless of the outer v4 envelope.
    private fun record(row: JsonObject) {
        val mid = row.text("message_id")
        val inner = JsonObject().apply {
            addProperty("version", "MESSAGE-send.2")
            addProperty("conversation_id", cid)
            addProperty("message_id", mid)
            addProperty("text", row.text("text"))
            add("trip_id", JsonNull.INSTANCE)
            addProperty("creation_intent", "none")
            addProperty("expected_generation", generation)
            addProperty("expected_sequence", history.size)
            add("travel_context", probeJson("""{"id":"$contextId","expected_version":1}"""))
            add("needs_reference", JsonNull.INSTANCE)
        }
        history.add(row)
        originals[mid] = JsonObject().apply {
            addProperty("version", "MESSAGE-travel-reference.1")
            addProperty("message_version", "MESSAGE-send.2")
            addProperty("conversation_id", cid)
            addProperty("generation", generation)
            addProperty("message_id", mid)
            addProperty("run_id", UUID.randomUUID().toString())
            addProperty("sequence", history.size)
            addProperty("input_sha256", digest(inner.toString().encodeToByteArray()))
            addProperty("selection_epoch", 1)
            addProperty("context_kind", "travel")
            addProperty("context_id", contextId)
            addProperty("context_version", 1)
        }
    }

    private fun runReply(mid: String, draft: Boolean): HkResponse? {
        val reference = originals[mid] ?: return null
        val snapshot = JsonObject().apply {
            for (key in listOf("conversation_id", "generation", "message_id", "run_id")) add(key, reference[key])
            add("message_sequence", reference["sequence"])
            addProperty("event_highwater", 4)
        }
        val reply = if (draft) snapshot.apply {
            addProperty("version", "RUN-draft-status.3")
            addProperty("run_status", "completed")
            addProperty("draft_outcome", "not_requested")
            addProperty("budget_exhausted_stage", "none")
        } else JsonObject().apply {
            addProperty("version", "RUN-display.6")
            addProperty("source_state", "retained")
            snapshot.addProperty("status", "completed")
            snapshot.addProperty("text_state", "complete")
            snapshot.add("text", history[reference["sequence"].asInt - 1]["answer"])
            add("snapshot", snapshot)
        }
        reply.addProperty("request_id", PROBE_TRACE)
        reply.add("reference", reference)
        return probeReply(reply)
    }

    private fun legacy(route: String): HkResponse? = when (route) {
        "GET /v2/lio/timeline" -> probeReply(probeJson(
            """{"version":"LIO-timeline.2","conversation_id":"$OLD_CHAT","messages":[{"message_id":"$OLD_MID","text":"Plan my morning","answer":"Visit Jingshan Park.","status":"completed","failure":null,"activity":null,"sources":[],"trip":null,"memory":null}],"next_before":null}"""))
        "GET /v2/lio/itinerary-preview?conversation_id=$OLD_CHAT&message_id=$OLD_MID" -> probeReply(probeJson(
            """{"version":"LIO-itinerary-preview.1","conversation_id":"$OLD_CHAT","message_id":"$OLD_MID","preview":{"days":[{"day_index":1,"activities":[{"place_name":"景山公园 / Jingshan Park","cancelled":false}]}]}}"""))
        else -> null
    }
}
