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

/**
 * Additive synthetic fixtures for R9 rich Markdown rendering, full catalogue/tool cards,
 * and negative missing-original/forbidden-claim cases. Kept separate from `AnswerSamples`
 * so existing N/O probe contracts remain untouched.
 */
internal object RichMarkdownAndCatalogSamples {
    const val RICH_MARKDOWN_ANSWER: String = """# 北京一日行程建议

## 上午安排
- 提前在[故宫博物院官网](https://www.dpm.org.cn/)预约 **故宫** 门票
- 避免点击[未核实链接](javascript:alert(1))或[伪造地点](g2c-place-fake:pl_bj_gugong)

### 午后路线
1. 步行穿过神武门去 *景山公园* 俯瞰全景
2. 用 `GET /v4/lio/timeline` 样式仅做代码展示示例
3. 注意 2 * 3 分钟等常规算式不会被误解析

> 以上为离线示例内容，请以景区当日公告为准。

未闭合加粗 **提醒 与 *斜体"""

    fun toolCardsGroupA(): JsonObject = probeJson(
        """{
          "version": "LIO-answer-rich.2",
          "cards": [
            {
              "type": "metro",
              "label": "看地铁线路",
              "open": {"tool": "metro-guide", "parameters": {}},
              "data": {"city": {"id": "beijing", "zh": "北京", "en": "Beijing"}}
            },
            {
              "type": "taxi",
              "label": "打车去这里",
              "open": {
                "tool": "taxi",
                "parameters": {
                  "destination": "故宫博物院",
                  "destinationEN": "Palace Museum",
                  "address": "景山前街4号",
                  "lat": "39.918058",
                  "lng": "116.397026"
                }
              }
            },
            {
              "type": "transport",
              "label": "查火车和航班",
              "open": {"tool": "transport", "parameters": {"from": "beijing", "to": "shanghai"}},
              "data": {
                "from": {"id": "beijing", "zh": "北京", "en": "Beijing"},
                "to": {"id": "shanghai", "zh": "上海", "en": "Shanghai"}
              }
            }
          ]
        }"""
    )

    fun toolCardsGroupB(): JsonObject = probeJson(
        """{
          "version": "LIO-answer-rich.2",
          "cards": [
            {
              "type": "currency",
              "label": "汇率换算",
              "open": {"tool": "currency", "parameters": {}},
              "data": {"quote": "USD", "cny_per_unit": "7.1234", "as_of": "2026-12-01"}
            }
          ]
        }"""
    )

    fun catalogCardsGroupA(): JsonObject = probeJson(
        """{
          "version": "LIO-answer-rich.2",
          "show": {
            "version": "cards.1",
            "cards": [
              {
                "kind": "ask",
                "zh": "请问最近的地铁口怎么走？",
                "gloss": "Show this card to someone nearby.",
                "original": "Where is the nearest metro exit?"
              },
              {
                "kind": "driver",
                "destination_zh": "北京南站",
                "address_zh": "丰台区永外大街车站路12号",
                "landmark": "南广场进站口",
                "pickup_note": "靠北落客区"
              },
              {
                "kind": "source",
                "title": "故宫博物院开放时间",
                "url": "https://www.dpm.org.cn/",
                "observed_at": "2026-12-01",
                "publisher": "故宫博物院",
                "published_on": "2026-11-20"
              },
              {
                "kind": "steps",
                "destination_zh": "天安门东站",
                "steps": ["从 A 口出站", "向北步行约 300 米", "按指示牌前往安检口"]
              }
            ]
          }
        }"""
    )

    fun catalogCardsGroupB(): JsonObject = probeJson(
        """{
          "version": "LIO-answer-rich.2",
          "show": {
            "version": "cards.1",
            "cards": [
              {
                "kind": "local_help",
                "channels": ["可联系当地旅游咨询热线核实开放时间。"],
                "numbers": ["12345"]
              },
              {
                "kind": "allergy_offer",
                "items": ["peanut", "shellfish"]
              },
              {
                "kind": "pick_choice",
                "primary_id": "pl_bj_gugong",
                "primary_reason_keys": ["经典必去", "动线清晰"],
                "tradeoff": "旺季需提前预约",
                "alt_id": "pl_bj_jingshan",
                "alt_when": "如当天约满可改去俯瞰全景",
                "verified_status": "verified"
              },
              {
                "kind": "save_phrase_hint",
                "zh": "请问这道菜可以不放花生吗？",
                "gloss": "Ask staff to omit peanuts.",
                "phrase_kind": "inquiry"
              }
            ]
          }
        }"""
    )

    fun shopAssistCard(): JsonObject = probeJson(
        """{
          "version": "LIO-answer-rich.2",
          "show": {
            "version": "cards.1",
            "cards": [
              {
                "kind": "shop_assist",
                "item_label": "保温杯 500ml",
                "price_verdict_scope": "local_only",
                "spec_checks": ["brand:match", "model:unknown", "qty:match"],
                "barcode": "6901234567890",
                "quoted_price_cny": "129.50",
                "search_keywords_zh": ["不锈钢保温杯", "500ml"],
                "inquiry_zh": "请问这款型号有正式保修卡吗？"
              }
            ]
          }
        }"""
    )

    /** Negative samples exercising strict card/parameter/claim rejection and missing-original degradation. */
    fun negativeSamples(): Map<String, JsonObject> = mapOf(
        "unknown_kind" to probeJson("""{"version":"LIO-answer-rich.2","show":{"version":"cards.1","cards":[{"kind":"future_card","title":"x"}]}}"""),
        "extra_field" to probeJson("""{"version":"LIO-answer-rich.2","show":{"version":"cards.1","cards":[{"kind":"ask","zh":"你好","gloss":"Hello","extra":"bad"}]}}"""),
        "forbidden_shop_claim" to probeJson("""{"version":"LIO-answer-rich.2","show":{"version":"cards.1","cards":[{"kind":"shop_assist","item_label":"绝对正品保温杯","price_verdict_scope":"local_only","spec_checks":["brand:match"]}]}}"""),
        "bad_taxi_coords" to probeJson("""{"version":"LIO-answer-rich.2","cards":[{"type":"taxi","label":"打车去这里","open":{"tool":"taxi","parameters":{"destination":"故宫","lat":"99.0","lng":"116.3"}}}]}"""),
        "bad_source_url" to probeJson("""{"version":"LIO-answer-rich.2","show":{"version":"cards.1","cards":[{"kind":"source","title":"Bad","url":"javascript:alert(1)","observed_at":"2026-12-01","publisher":"Pub","published_on":"2026-12-01"}]}}"""),
        "same_city_transport" to probeJson("""{"version":"LIO-answer-rich.2","cards":[{"type":"transport","label":"查火车和航班","open":{"tool":"transport","parameters":{"from":"beijing","to":"beijing"}},"data":{"from":{"id":"beijing","zh":"北京","en":"Beijing"},"to":{"id":"beijing","zh":"北京","en":"Beijing"}}}]}"""),
        "missing_pick_place" to probeJson("""{"version":"LIO-answer-rich.2","show":{"version":"cards.1","cards":[{"kind":"pick_choice","primary_id":"pl_zz_missing_01","primary_reason_keys":["示例原因"],"tradeoff":"无随包详情","verified_status":"unknown"}]}}"""),
    )
}
