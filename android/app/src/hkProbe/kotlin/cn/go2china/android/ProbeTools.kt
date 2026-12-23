package cn.go2china.android

import cn.go2china.android.hk.core.HkRequest
import cn.go2china.android.hk.core.HkResponse
import cn.go2china.android.journey.response
import cn.go2china.android.journey.text
import com.google.gson.JsonArray
import com.google.gson.JsonObject

private val examples = mapOf(
    "hello" to "你好",
    "thank you" to "谢谢",
    "where is the nearest subway station" to "最近的地铁站在哪里？",
    "please take me to my hotel" to "请送我去酒店",
    "how much is it" to "多少钱？",
    "where is the bathroom" to "洗手间在哪里？",
)

internal fun probeTool(request: HkRequest): HkResponse {
    val body = response(requireNotNull(request.body))
    val result = JsonObject()
    when (request.path) {
        "/v1/tools/translate" -> {
            if (body.text("kind") != "text") return probeError(404, "offline_fixture_unavailable")
            val original = body.text("text")
            val key = original.trimEnd('?', '!', '.', '。', '？', '！').lowercase()
            val translation = if (body.text("source_lang") == "zh") {
                examples.entries.firstOrNull { it.value.trimEnd('？') == key }?.key?.replaceFirstChar { it.uppercase() }
            } else examples[key]
            if (translation == null) return HkResponse(403, """{"error":"not_enabled"}""".encodeToByteArray(),
                mapOf("Content-Type" to "application/json", "X-Request-ID" to PROBE_TRACE))
            result.addProperty("version", "TRANSLATION.1")
            result.addProperty("kind", "text")
            result.add("items", JsonArray().apply {
                add(JsonObject().apply {
                    addProperty("source_text", original)
                    addProperty("translated_text", translation)
                })
            })
        }
        "/v1/tools/metro/nearby" -> {
            result.addProperty("version", "METRO-NEARBY.1")
            result.addProperty("source", "Gaode")
            result.addProperty("city_id", body.text("city_id"))
            result.addProperty("station_id", body.text("station_id"))
            result.addProperty("radius_m", 800)
            result.add("items", JsonArray())
        }
        else -> return probeError(404, "offline_fixture_unavailable")
    }
    return probeReply(result)
}
