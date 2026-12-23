package cn.go2china.android

import cn.go2china.android.hk.core.HkRequest
import cn.go2china.android.hk.core.HkResponse
import cn.go2china.android.hk.lio.LioSend
import cn.go2china.android.hk.lio.digest
import cn.go2china.android.journey.*
import com.google.gson.JsonArray
import com.google.gson.JsonNull
import com.google.gson.JsonObject
import java.net.URLDecoder
import java.util.UUID

private fun String.lastQueryValue() = URLDecoder.decode(substringAfterLast('='), "UTF-8")

private const val OLD_CHAT = "lio-dialogue-bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb"
private const val OLD_MID = "legacy-preview"
private const val HELP = "open_local_support"

private const val PAGE_SIZE = 20

/** Only synthetic J history survives switching scenes inside the same probe Activity. */
internal class HistorySample(private val owner: String) {
    private val messages by lazy { ProbeMessages(ProbeMode.History, owner) }
    fun forOwner(scope: String): ProbeMessages {
        require(scope == owner)
        return messages
    }
}

/** A single in-memory default conversation, never a source of credentials or real runs. */
internal class ProbeMessages(private val mode: ProbeMode, scope: String, card: JsonObject? = null) {
    private val cid = "lio-dialogue-" + if (mode in setOf(ProbeMode.History, ProbeMode.Upcoming,
            ProbeMode.Answers, ProbeMode.Progress, ProbeMode.Recovery)) {
        digest("lio-default\u0000$scope".encodeToByteArray()).take(32)
    } else "a".repeat(32)
    private val answers = if (mode == ProbeMode.Answers) AnswerSamples(cid) else null
    private val progress = if (mode == ProbeMode.Progress) ReplyProgress(cid, requireNotNull(card)) else null
    private val contextId = UUID.randomUUID().toString().replace("-", "")
    private val generation = UUID.randomUUID().toString()
    private val history = mutableListOf<JsonObject>()
    private val lookups = mutableMapOf<String, JsonObject>()
    private val originals = mutableMapOf<String, JsonObject>()
    private val receipts = mutableMapOf<String, JsonObject>()
    private val support = mutableSetOf<String>()
    private val archivedMeta = mutableListOf<JsonObject>()
    private val archivedThreads = mutableMapOf<String, List<JsonObject>>()
    var failNextArchiveList = false
    var failNextArchiveDetail = false

    init {
        if (answers != null) {
            answers.projected().forEach(::record)
        } else if (progress != null) {
            record(progress.failed)
            record(progress.waiting)
        } else if (mode == ProbeMode.History) {
            seedHistory()
            seedArchive(scope)
        } else if (mode == ProbeMode.Beijing) {
            val row = probeExample("lio-examples.json")["en"].obj()["messages"].asJsonArray.single().obj()
            record(row)
        } else if (mode == ProbeMode.Upcoming) {
            val page = probeExample("tf105-traveler.json")["datedChat"].obj()
            // C and E reuse the upstream placeholder ID but have different revisions.
            // Validate the fixture before binding its messages to C's own in-memory chat.
            require(page.text("conversation_id") == "lio-dialogue-" + "a".repeat(32))
            page["messages"].asJsonArray.forEach { record(it.obj()) }
        }
    }

    /** Synthetic multi-session archive for History mode (25 archived + 1 original = 26 rows across 2 pages). */
    private fun seedArchive(scope: String) {
        val topics = listOf(
            "北京胡同半日漫步" to "从南锣鼓巷步行至什刹海",
            "上海外滩夜游" to "黄浦江沿线夜景与地铁末班",
            "西安兵马俑预约" to "提前实名预约与直通车提示",
            "成都茶馆与川菜" to "人民公园早茶与微辣点餐",
            "杭州西湖骑行" to "断桥至杨公堤环湖路线",
        )
        for (index in 1..25) {
            val archiveId = "lio-dialogue-" + digest("lio-archive\u0000$scope\u0000$index".encodeToByteArray()).take(32)
            val (baseTitle, baseSummary) = topics[(index - 1) % topics.size]
            val msgCount = if (index == 1) 25 else 2 + (index % 5)
            val day = (25 - (index % 20)).toString().padStart(2, '0')
            val meta = JsonObject().apply {
                addProperty("conversation_id", archiveId)
                addProperty("title", if (index == 25) null else "$baseTitle #$index")
                addProperty("summary", baseSummary)
                addProperty("updated_at", "2026-11-${day}T10:30:00Z")
                addProperty("message_count", msgCount)
                addProperty("original", false)
                addProperty("timeline_version", 4)
            }
            archivedMeta += meta
            archivedThreads[archiveId] = (1..msgCount).map { step ->
                val tag = "A${index.toString().padStart(2, '0')}-${step.toString().padStart(2, '0')}"
                completed(
                    mid = "archive:${archiveId.takeLast(8)}:$tag",
                    text = "$tag · $baseTitle 第 $step 问",
                    answer = "### $baseTitle\n\n- 离线归档示例 #$step\n- **要点**：$baseSummary\n\n> 只读演示，未请求 AI。",
                )
            }
        }
    }

    private fun conversations(path: String): HkResponse {
        if (failNextArchiveList) {
            failNextArchiveList = false
            return probeError(503, "unavailable")
        }
        val fields = mutableMapOf<String, String>()
        val query = path.substringAfter('?', "")
        if (query.isNotEmpty()) for (entry in query.split('&')) {
            val name = entry.substringBefore('=')
            require(name in setOf("limit", "cursor") && name !in fields)
            val value = URLDecoder.decode(entry.substringAfter('=', ""), "UTF-8")
            require(value.isNotBlank())
            fields[name] = value
        }
        val limit = fields["limit"]?.toIntOrNull() ?: 20
        require(limit in 1..20)
        val all = buildList {
            if (history.isNotEmpty()) {
                add(JsonObject().apply {
                    addProperty("conversation_id", cid)
                    addProperty("title", if (mode == ProbeMode.History) "当前主对话 · 45 条示例" else "当前主对话")
                    addProperty("summary", history.last().text("text").take(80))
                    addProperty("updated_at", "2026-12-23T08:00:00Z")
                    addProperty("message_count", history.size)
                    addProperty("original", true)
                    addProperty("timeline_version", 4)
                })
            }
            addAll(archivedMeta)
        }
        val start = fields["cursor"]?.let { cursor ->
            val idx = all.indexOfFirst { it.text("conversation_id") == cursor }
            require(idx >= 0)
            idx
        } ?: 0
        val end = (start + limit).coerceAtMost(all.size)
        val nextCursor = if (end < all.size) all[end].text("conversation_id") else null
        return probeReply(JsonObject().apply {
            addProperty("version", "LIO-conversations.1")
            add("conversations", JsonArray().apply { all.subList(start, end).forEach { add(it) } })
            if (nextCursor != null) addProperty("next_cursor", nextCursor) else add("next_cursor", JsonNull.INSTANCE)
        })
    }

    // Five prompts for each of the nine stops, with a stable cursor distinct from display text.
    private fun seedHistory() {
        val trip = probeExample("tf105-traveler.json")["upcoming"].obj()["trip"].obj()
        val items = trip["content"].obj()["items"].asJsonArray
        items.forEachIndexed { i, value ->
            val item = value.obj()
            val place = item["place"].obj()
            val name = place.text("name_en")
            val zh = place.text("name_zh")
            val address = place.text("address")
            val day = item["schedule"].obj()["start"].obj()["day_index"].asInt
            val prompts = listOf(
                "Which stop comes next?" to "Day $day · $name",
                "$name 的中文名是什么？" to zh,
                "Where is $name?" to address,
                "帮我写一张去$zh 的司机卡" to "师傅您好，请送我到$zh，地址是$address。",
                "What should I confirm before visiting $name?" to "Check opening times and entry requirements for day $day.",
            )
            prompts.forEachIndexed { index, (question, answer) ->
                val label = "J" + (i * prompts.size + index + 1).toString().padStart(2, '0')
                val mid = "sample:" + cid.takeLast(12) + ":" + label
                record(completed(mid, "$label · $question", answer))
            }
        }
    }

    // Match lio_timeline._read_in_transaction: exclude the cursor, return ascending rows,
    // and expose the oldest returned ID only if another row exists before this page.
    private fun timeline(path: String): HkResponse {
        val fields = mutableMapOf<String, String>()
        val query = path.substringAfter('?', "")
        if (query.isNotEmpty()) for (entry in query.split('&')) {
            val name = entry.substringBefore('=')
            require(name in setOf("conversation_id", "before") && name !in fields)
            val value = URLDecoder.decode(entry.substringAfter('=', ""), "UTF-8")
            require(value.isNotBlank())
            fields[name] = value
        }
        val selected = fields["conversation_id"]
        val sourceRows: List<JsonObject>
        val resolvedCid: String?
        if (selected == null || selected == cid) {
            sourceRows = history
            resolvedCid = cid.takeIf { history.isNotEmpty() }
        } else {
            val archived = archivedThreads[selected] ?: throw IllegalArgumentException("Unknown conversation")
            if (failNextArchiveDetail && fields.containsKey("before")) {
                failNextArchiveDetail = false
                return probeError(503, "unavailable")
            }
            sourceRows = archived
            resolvedCid = selected
        }
        val end = fields["before"]?.let { cursor ->
            sourceRows.indexOfFirst { it.text("message_id") == cursor }.also { require(it >= 0) }
        } ?: sourceRows.size
        if (progress != null && resolvedCid == cid && end == history.size) history[history.lastIndex] = progress.current()
        val start = (end - PAGE_SIZE).coerceAtLeast(0)
        return probeReply(JsonObject().apply {
            addProperty("version", "LIO-timeline.4")
            addProperty("conversation_id", resolvedCid)
            add("messages", JsonArray().apply { sourceRows.subList(start, end).forEach { add(it) } })
            addProperty("next_before", if (start > 0) sourceRows[start].text("message_id") else null)
        })
    }

    @Synchronized
    fun reply(request: HkRequest): HkResponse? {
        val route = request.method + " " + request.path
        if (mode == ProbeMode.Legacy) return legacy(route)
        return when {
            request.method == "GET" && request.path.substringBefore('?') == "/v4/lio/conversations" ->
                conversations(request.path)
            progress != null && route == "POST /v2/run-cancellations" -> {
                val reference = originals.getValue(progress.waiting.text("message_id"))
                progress.cancel(request, reference).also { history[history.lastIndex] = progress.current() }
            }
            progress != null && route == "GET /v2/run-events?message_id=${progress.waiting.text("message_id")}" ->
                progress.events(request, history.last())
            progress != null && (route == "GET /v4/lio/timeline/status?conversation_id=$cid" ||
                route == "GET /v4/lio/timeline/status") -> progress.status()
            answers != null && route == "GET /v2/lio/timeline?conversation_id=$cid&accepts=LIO-answer-rich.2" ->
                answers.original()
            route.startsWith("GET /v2/lio/timeline?") -> probeError(400, "invalid")
            request.method == "GET" && request.path.substringBefore('?') == "/v4/lio/timeline" ->
                timeline(request.path)
            route == "POST /v1/feedback" -> feedback(requireNotNull(request.body))
            route.startsWith("GET /v1/feedback-action-receipts?action_id=") ->
                receipts[route.substringAfterLast('=')]?.let(::probeReply)
            route == "POST /v4/lio/messages" && (answers != null || progress != null) -> probeError(400, "unavailable")
            route == "POST /v4/lio/messages" -> send(requireNotNull(request.body))
            route.startsWith("GET /v4/lio/messages?") -> probeReply(JsonObject().apply {
                addProperty("version", "LIO-message-lookup.4")
                add("receipt", lookups[request.path] ?: JsonNull.INSTANCE)
            })
            route == "GET /v4/lio/trip?conversation_id=$cid" && history.isNotEmpty() ->
                when (mode) {
                    ProbeMode.Beijing -> probeReply(probeExample("lio-trip-history-examples.4.json")["mixed_history"].obj())
                    ProbeMode.Upcoming -> upcomingHistory()
                    ProbeMode.Progress -> tripPage(null, history.last()["trip"])
                    else -> tripPage(null)
                }
            route == "GET /v4/lio/trip?conversation_id=$cid&before=2" && mode == ProbeMode.Beijing ->
                tripPage(probeExample("tf105-journey-variants.json")["earliest"].obj())
            route == "GET /v1/lio/trip" && mode == ProbeMode.Empty -> probeReply(probeJson(
                """{"version":"LIO-trip-history.1","current":null,"history":[],"undo_target":null,"next_before":null}"""))
            route.startsWith("GET /v4/lio/local-support-action?conversation_id=$cid&message_id=") -> {
                val mid = route.lastQueryValue()
                if (mid !in originals) return null
                probeReply(JsonObject().apply {
                    addProperty("version", "LIO-local-support-action.1")
                    addProperty("conversation_id", cid)
                    addProperty("message_id", mid)
                    addProperty("action", HELP.takeIf { mid in support })
                })
            }
            route.startsWith("GET /v6/run-display?message_id=") -> runReply(route.lastQueryValue(), false)
            route.startsWith("GET /v3/run-draft-status?message_id=") -> runReply(route.lastQueryValue(), true)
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
                addProperty("event_highwater_at_read", progress?.revision ?: 4)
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
        record(completed(mid, text, answer))
        if (help) support.add(mid)
        val receipt = JsonObject().apply {
            addProperty("version", "LIO-message-receipt.4")
            addProperty("message_id", mid)
            addProperty("conversation_id", cid)
        }
        lookups[lookup] = receipt
        return probeReply(receipt)
    }

    private fun completed(mid: String, text: String, answer: String): JsonObject {
        val row = probeJson("""{"status":"completed","failure":null,"activity":null,"trip":null,"memory":null,"progress":null,"sources":[],"question_groups":[],"profile":[],"notices":[],"exits":[]}""")
        row.addProperty("message_id", mid)
        row.addProperty("text", text)
        row.addProperty("answer", answer)
        row.add("segments", JsonArray().apply {
            add(JsonObject().apply { addProperty("purpose", "response"); addProperty("text", answer) })
        })
        return row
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
        val message = history[reference["sequence"].asInt - 1]
        val status = if (progress != null && mid == progress.waiting.text("message_id")) progress.runStatus
        else when (message.text("status")) {
            "answering" -> "running"
            "failed" -> "failed"
            else -> "completed"
        }
        val snapshot = JsonObject().apply {
            for (key in listOf("conversation_id", "generation", "message_id", "run_id")) add(key, reference[key])
            add("message_sequence", reference["sequence"])
            addProperty("event_highwater", if (status == "failed") 1 else progress?.revision ?: 4)
        }
        val reply = if (draft) snapshot.apply {
            addProperty("version", "RUN-draft-status.3")
            addProperty("run_status", status)
            addProperty("draft_outcome", "not_requested")
            addProperty("budget_exhausted_stage", "none")
        } else JsonObject().apply {
            addProperty("version", "RUN-display.6")
            addProperty("source_state", "retained")
            snapshot.addProperty("status", status)
            snapshot.addProperty("text_state", if (status == "completed") "complete" else "partial")
            snapshot.add("text", message["answer"])
            add("snapshot", snapshot)
        }
        reply.addProperty("request_id", PROBE_TRACE)
        reply.add("reference", reference)
        return probeReply(reply)
    }

    private fun upcomingHistory(): HkResponse {
        val current = history.first()["trip"].obj()
        val prior = probeExample("tf105-journey-variants.json")["upcomingPrior"].obj()
        val page = JsonObject().apply {
            addProperty("version", "LIO-trip-history.4")
            addProperty("conversation_id", cid)
            add("current", current)
            add("history", JsonArray().apply { add(prior) })
            add("next_before", JsonNull.INSTANCE)
            add("undo_target", JsonObject().apply {
                add("trip_id", current["trip_id"])
                add("expected_version", current["trip_version"])
                add("original_hash", current["content_sha256"])
                add("content_version", current["content_version"])
                add("restore_version", prior["trip_version"])
                add("restore_hash", prior["content_sha256"])
                add("restore_content_version", prior["content_version"])
            })
        }
        return probeReply(page)
    }

    // E's mixed_history has exclusive cursor 2. Its last page grants no undo authority.
    private fun tripPage(earliest: JsonObject?, current: com.google.gson.JsonElement? = null): HkResponse {
        val page = probeJson("""{"version":"LIO-trip-history.4","conversation_id":"$cid","current":null,"history":[],"undo_target":null,"next_before":null}""")
        if (current != null) page.add("current", current)
        if (earliest != null) page["history"].asJsonArray.add(earliest)
        return probeReply(page)
    }

    private fun legacy(route: String): HkResponse? = when (route) {
        "GET /v1/lio/trip" -> probeReply(probeExample("tf105-journey-variants.json")["legacy"].obj())
        "GET /v1/lio/trip?before=2" -> probeReply(probeExample("tf105-journey-variants.json")["legacyEnd"].obj())
        "GET /v2/lio/timeline" -> probeReply(probeJson(
            """{"version":"LIO-timeline.2","conversation_id":"$OLD_CHAT","messages":[{"message_id":"$OLD_MID","text":"Plan my morning","answer":"Visit Jingshan Park.","status":"completed","failure":null,"activity":null,"sources":[],"trip":null,"memory":null}],"next_before":null}"""))
        "GET /v2/lio/itinerary-preview?conversation_id=$OLD_CHAT&message_id=$OLD_MID" -> probeReply(probeJson(
            """{"version":"LIO-itinerary-preview.1","conversation_id":"$OLD_CHAT","message_id":"$OLD_MID","preview":{"days":[{"day_index":1,"activities":[{"place_name":"景山公园 / Jingshan Park","cancelled":false}]}]}}"""))
        else -> null
    }
}
