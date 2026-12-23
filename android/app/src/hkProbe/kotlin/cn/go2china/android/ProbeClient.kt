package cn.go2china.android

import cn.go2china.android.hk.core.*
import cn.go2china.android.hk.lio.LioSend
import cn.go2china.android.journey.response
import cn.go2china.android.journey.text
import com.google.gson.JsonArray
import com.google.gson.JsonNull
import com.google.gson.JsonObject
import java.util.UUID

/** Injected after the explicit offline entry only. No forwarding for unmatched routes. */
internal class ProbeClient : HkClient {
    override val scope = UUID.randomUUID().toString()
    @Volatile private var active = true
    override fun isCurrent() = active
    fun close() { active = false }

    private val cid = "lio-dialogue-" + "c".repeat(32)
    private val history = mutableListOf<JsonObject>()
    private val lookups = mutableMapOf<String, JsonObject>()
    private val headers = mapOf("Content-Type" to "application/json", "X-Request-ID" to "00000000-0000-4000-8000-000000000001")

    @Synchronized
    override fun execute(request: HkRequest): HkResponse {
        if (!active) throw HkSessionLost()
        val route = request.method + " " + request.path
        val json = when (route) {
            "GET /v1/journey" -> """{"version":"journey.1","journey":null,"trip":null,"facts":null,"wishes":[],"proposals":[]}"""
            "POST /v1/tools/currency/rates" -> {
                require(response(requireNotNull(request.body)).text("version") == "CURRENCY.1")
                """{"version":"CURRENCY.1","source":"ECB","base":"EUR","date":"2026-12-22","rates":{"EUR":"1","USD":"1.25","CNY":"8.00"}}"""
            }
            "GET /v4/me/profile" ->
                """{"version":"ME-PROFILE.1","preferred_name":"River","birth_year_month":null,"help_with":[],"needs":[],"needs_other":null,"updated_at":"2026-12-10T10:00:00.000+00:00","min_age":18}"""
            "GET /v4/me/avatar" -> """{"version":"ME-AVATAR.1","avatar_id":"koi"}"""
            "GET /v1/lio/memory/consent" ->
                """{"version":"LIO-memory-consent.1","state":"withdrawn","recorded":false,"changed_at":null,"consent_text_version":null}"""
            "GET /v4/lio/timeline", "GET /v4/lio/timeline?conversation_id=$cid" -> JsonObject().apply {
                addProperty("version", "LIO-timeline.4")
                addProperty("conversation_id", cid.takeIf { history.isNotEmpty() })
                add("messages", JsonArray().apply { history.takeLast(20).forEach { add(it) } })
                addProperty("next_before", if (history.size > 20) history[history.size - 20].text("message_id") else null)
            }.toString()
            "POST /v4/lio/messages" -> send(requireNotNull(request.body)).toString()
            else -> if (route.startsWith("GET /v4/lio/messages?")) {
                JsonObject().apply {
                    addProperty("version", "LIO-message-lookup.4")
                    add("receipt", lookups[request.path] ?: JsonNull.INSTANCE)
                }.toString()
            } else return HkResponse(404, """{"failure":"offline_fixture_unavailable"}""".encodeToByteArray(), headers)
        }
        if (!active) throw HkSessionLost()
        return HkResponse(200, json.encodeToByteArray(), headers)
    }

    private fun send(bytes: ByteArray): JsonObject {
        val input = response(bytes)
        val mid = input.text("message_id")
        val lookup = LioSend.restore(mid, bytes).lookup().path
        lookups[lookup]?.let { return it }
        require(history.none { it.text("message_id") == mid })
        val answer = if (input.text("locale") == "zh") "离线示例：北京第 2 天 18:30 吃烤鸭。"
            else "Offline sample · Peking duck dinner is at 18:30 on day 2 in Beijing."
        history.add(JsonObject().apply {
            addProperty("message_id", mid)
            addProperty("text", input.text("text"))
            addProperty("answer", answer)
            addProperty("status", "completed")
            for (field in listOf("failure", "activity", "trip", "memory", "progress")) add(field, JsonNull.INSTANCE)
            for (field in listOf("sources", "question_groups", "profile", "notices", "exits")) add(field, JsonArray())
            add("segments", JsonArray().apply {
                add(JsonObject().apply { addProperty("purpose", "response"); addProperty("text", answer) })
            })
        })
        return JsonObject().apply {
            addProperty("version", "LIO-message-receipt.4")
            addProperty("message_id", mid)
            addProperty("conversation_id", cid)
        }.also { lookups[lookup] = it }
    }
}
