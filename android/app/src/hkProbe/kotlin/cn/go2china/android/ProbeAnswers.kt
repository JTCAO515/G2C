package cn.go2china.android

import cn.go2china.android.hk.core.HkRequest
import cn.go2china.android.hk.core.HkResponse
import cn.go2china.android.journey.obj
import cn.go2china.android.journey.text
import cn.go2china.android.journey.response
import com.google.gson.JsonArray
import com.google.gson.JsonNull
import com.google.gson.JsonObject

// N is an older conversation projected into the current reader. Only an explicit
// original-reader request can retrieve its rich data. No v4 send is replayed as v2.
internal class AnswerSamples(private val cid: String) {
    private val originals = probeExample("tf105-answer-samples.json")["messages"].asJsonArray

    fun projected() = originals.map { source ->
        source.obj().deepCopy().apply {
            remove("rich")
            remove("layout")
            for (field in listOf("segments", "question_groups", "profile", "notices", "exits")) add(field, JsonArray())
            add("progress", JsonNull.INSTANCE)
        }
    }

    fun original() = probeReply(JsonObject().apply {
        addProperty("version", "LIO-timeline.2")
        addProperty("conversation_id", cid)
        add("messages", originals)
        add("next_before", JsonNull.INSTANCE)
    })
}

// O is a read-driven demonstration. No timer, worker, synthetic post or system setting.
// Keeping the handset idle never changes the page. The first status check fails once.
internal class ReplyProgress(private val cid: String, private val card: JsonObject) {
    private val source = probeExample("tf105-answer-samples.json")
    val waiting = source["waiting"].obj().apply { addProperty("message_id", "sample-progress") }
    val failed = waiting.deepCopy().apply {
        addProperty("message_id", "sample-unavailable")
        addProperty("text", "Could you check opening times?")
        addProperty("status", "failed")
        addProperty("failure", "unavailable")
        add("progress", JsonNull.INSTANCE)
    }
    private var checked = false
    private var started = false
    private var reads = 0
    private var cancelled = false
    val revision get() = if (cancelled) 5 else when (reads) {
        in 0..3 -> 1
        in 4..6 -> 2
        in 7..10 -> 3
        in 11..14 -> 4
        else -> 5
    }

    fun status(): HkResponse {
        if (!checked) {
            checked = true
            return probeError(503, "unavailable")
        }
        started = true
        return probeReply(JsonObject().apply {
            addProperty("version", "LIO-timeline-status.1")
            addProperty("conversation_id", cid)
            add("latest", JsonObject().apply {
                addProperty("message_id", waiting.text("message_id"))
                addProperty("position", 2)
                addProperty("revision", revision)
                addProperty("settled", revision == 5)
            })
        })
    }

    fun current(): JsonObject {
        if (started && revision < 5) reads++
        return waiting.deepCopy().apply {
            when (revision) {
                2 -> add("progress", source["planning"])
                3 -> {
                    add("progress", JsonNull.INSTANCE)
                    addProperty("activity", "checking_places")
                }
                4 -> {
                    add("progress", JsonNull.INSTANCE)
                    addProperty("answer", "Your three days in Beijing")
                }
                5 -> if (cancelled) {
                    addProperty("status", "failed")
                    addProperty("failure", "unavailable")
                    add("progress", JsonNull.INSTANCE)
                } else {
                    val answer = "Your three days in Beijing include the Palace Museum, the Capital Museum and Mutianyu Great Wall."
                    addProperty("answer", answer)
                    addProperty("status", "completed")
                    add("progress", JsonNull.INSTANCE)
                    add("trip", card)
                    add("segments", JsonArray().apply {
                        add(JsonObject().apply { addProperty("purpose", "summary"); addProperty("text", answer) })
                    })
                }
            }
        }
    }

    val runStatus get() = when {
        cancelled -> "cancelled"
        revision == 5 -> "completed"
        else -> "running"
    }

    fun cancel(request: HkRequest, reference: JsonObject): HkResponse {
        val bytes = requireNotNull(request.body)
        require(bytes.size <= 65536 && request.contentType == "application/json")
        val input = response(bytes)
        require(input.size() == 2 && input.text("version") == "RUN-cancel.2" &&
            input.text("message_id") == waiting.text("message_id"))
        if (runStatus == "running") cancelled = true
        return probeReply(JsonObject().apply {
            addProperty("request_id", PROBE_TRACE)
            addProperty("version", "RUN-cancel.2")
            add("reference", reference)
            add("message_id", reference["message_id"])
            add("run_id", reference["run_id"])
            addProperty("status", runStatus)
            addProperty("event_highwater", revision)
        })
    }

    // Bounded snapshot only, no stream worker. The client tracks offsets in UTF-8 bytes.
    fun events(request: HkRequest, message: JsonObject): HkResponse {
        require(request.headers["Accept"] == "text/event-stream")
        val offset = requireNotNull(request.headers["Last-Event-ID"]?.toIntOrNull())
        val answer = message["answer"].asString.encodeToByteArray()
        require(offset in 0..answer.size)
        val payload = buildString {
            if (offset < answer.size) {
                val delta = JsonObject().apply { addProperty("text", answer.decodeToString(offset)) }
                append("event: delta\nid: ${answer.size}\ndata: $delta\n\n")
            }
            append("event: status\nid: ${answer.size}\ndata: {\"status\":\"$runStatus\"}\n\n")
        }
        return HkResponse(200, payload.encodeToByteArray(), mapOf(
            "Content-Type" to "text/event-stream", "X-Request-ID" to PROBE_TRACE))
    }
}
