package cn.go2china.android.hk.tools

import cn.go2china.android.hk.core.*
import com.google.gson.*
import com.google.gson.stream.JsonReader
import com.google.gson.stream.JsonToken
import java.io.IOException
import java.time.DateTimeException
import java.util.UUID
import java.util.concurrent.atomic.AtomicBoolean

internal class Link(val label: String, val url: String)
internal class Card(
    val text: String, val link: Link? = null, val taxiPoint: String? = null,
    val driverAddress: String? = null, val translation: Translation? = null, val dish: Dish? = null,
    val travelStatus: String? = null,
    val mapPlaceName: String? = null, val mapCity: String? = null,
)
internal class Report(val cards: List<Card>, val pcm: ByteArray? = null)
internal class Receipt(
    val requestId: String?, val trace: String?, val report: Report? = null,
    val error: String? = null, val status: Int? = null,
)

internal fun obj(vararg fields: Pair<String, Any>) = JsonObject().apply {
    for ((key, value) in fields) when (value) {
        is String -> addProperty(key, value)
        is Number -> addProperty(key, value)
        is JsonElement -> add(key, value)
        else -> error("Unsupported wire field")
    }
}

internal fun array(vararg values: String) = JsonArray().apply { values.forEach(::add) }

// Keep duplicate detection and a nesting bound, as in JourneyWire. Never coerce strings to numbers.
private fun JsonReader.readValue(depth: Int): JsonElement {
    require(depth <= 12)
    return when (peek()) {
        JsonToken.BEGIN_OBJECT -> JsonObject().also {
            beginObject()
            while (hasNext()) {
                val key = nextName()
                require(!it.has(key))
                it.add(key, readValue(depth + 1))
            }
            endObject()
        }
        JsonToken.BEGIN_ARRAY -> JsonArray().also {
            beginArray()
            while (hasNext()) {
                require(it.size() < 100)
                it.add(readValue(depth + 1))
            }
            endArray()
        }
        JsonToken.STRING, JsonToken.NUMBER, JsonToken.BOOLEAN, JsonToken.NULL -> JsonParser.parseReader(this)
        else -> throw IllegalArgumentException()
    }
}

private fun HkResponse.json(): JsonObject {
    require(mime() == "application/json")
    return JsonReader(body.decodeToString(throwOnInvalidSequence = true).reader()).use {
        it.strictness = Strictness.STRICT
        val value = it.readValue(0)
        require(it.peek() == JsonToken.END_DOCUMENT && value.isJsonObject)
        value.asJsonObject
    }
}

private fun HkResponse.mime() = header("Content-Type")?.substringBefore(';')?.trim()?.lowercase()
internal fun JsonObject.field(k: String) = requireNotNull(get(k))
internal fun JsonObject.block(k: String) = field(k).also { require(it.isJsonObject) }.asJsonObject
internal fun JsonObject.list(k: String, limit: Int) =
    field(k).also { require(it.isJsonArray && it.asJsonArray.size() <= limit) }.asJsonArray
internal fun JsonObject.rows(k: String, limit: Int) =
    list(k, limit).map { require(it.isJsonObject); it.asJsonObject }
internal fun JsonElement.primitive() = also { require(isJsonPrimitive) }.asJsonPrimitive
internal fun JsonElement.str(max: Int = 500, allowEmpty: Boolean = false): String =
    primitive().also { require(it.isString) }.asString.checked(max, allowEmpty)
internal fun String.checked(max: Int, allowEmpty: Boolean = false): String = apply {
    require((allowEmpty || isNotBlank()) && codePointCount(0, length) <= max)
    require(none { it.isISOControl() && it !in "\n\t\r" || it in '\u202A'..'\u202E' || it in '\u2066'..'\u2069' })
    encodeToByteArray(throwOnInvalidSequence = true)
}
internal fun JsonObject.text(k: String, max: Int = 500) = field(k).str(max)
internal fun JsonObject.optional(k: String, max: Int = 500) = get(k)?.takeUnless { it.isJsonNull }?.str(max)
internal fun JsonObject.expect(k: String, value: String) = require(text(k) == value)
internal fun JsonObject.flag(k: String) = field(k).primitive().also { require(it.isBoolean) }.asBoolean
internal fun JsonElement.integer(range: IntRange): Int = primitive().also { require(it.isNumber) }
    .asString.toInt().also { require(it in range) }
internal fun JsonObject.int(k: String, range: IntRange) = field(k).integer(range)
internal fun JsonObject.coord(k: String, limit: Int) =
    field(k).primitive().also { require(it.isNumber) }.asDouble.also { require(it in -limit.toDouble()..limit.toDouble()) }

private val errors = mapOf(
    400 to setOf("invalid_request"), 401 to setOf("sign_in_required"), 403 to setOf("not_enabled"),
    404 to setOf("station_not_found", "place_not_found"), 409 to setOf("request_already_used"),
    413 to setOf("request_too_large"), 422 to setOf("content_too_complex", "out_of_service_area", "coordinate_unverified"),
    429 to setOf("quota_exceeded", "rate_limited"), 502 to setOf("provider_unavailable", "supplier_unavailable"),
    503 to setOf("unavailable", "not_enabled"), 504 to setOf("supplier_timeout"),
)
private val uuid = Regex("[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}")

/** A single explicit user action, including tools that have no client request_id on their wire. */
internal class ToolCall private constructor(
    private val client: HkClient, private val request: HkRequest, val requestId: String?,
    private val version: String, private val decode: (JsonObject) -> Report,
) {
    private val consumed = AtomicBoolean()

    fun execute(): Receipt {
        if (!consumed.compareAndSet(false, true)) return Receipt(requestId, null, error = "already_sent")
        if (!client.isCurrent()) return Receipt(requestId, null, error = "session_changed")
        val response = try {
            client.execute(request)
        } catch (_: IOException) {
            return Receipt(requestId, null, error = if (client.isCurrent()) "unknown" else "session_changed")
        }
        val trace = response.header("X-Request-ID")?.takeIf(uuid::matches)
        fun failed(code: String) = Receipt(requestId, trace, error = code, status = response.status)
        val result = try {
            require(response.body.size in 1..request.maxResponseBytes)
            if (response.status != 200) {
                val error = response.json()
                if (error.has("version")) error.expect("version", version)
                val code = error.text("error", 64)
                failed(if (errors[response.status]?.contains(code) == true) code else "unknown")
            } else {
                require(trace != null)
                val report = if (version == "TTS.1") {
                    require(response.mime() == "audio/wav")
                    Report(emptyList(), wavePcm(response.body, 24000))
                } else {
                    val body = response.json()
                    body.expect("version", version)
                    require(!body.has("error"))
                    decode(body)
                }
                Receipt(requestId, trace, report, status = 200)
            }
        } catch (_: IllegalArgumentException) {
            failed("invalid_response")
        } catch (_: DateTimeException) {
            failed("invalid_response")
        } catch (_: IOException) {
            failed("invalid_response")
        } catch (_: JsonParseException) {
            failed("invalid_response")
        }
        return if (client.isCurrent()) result else Receipt(requestId, null, error = "session_changed")
    }

    companion object {
        fun prepare(client: HkClient, input: Form): ToolCall {
            val spec = input.spec()
            val id = if (spec.id) UUID.randomUUID().toString() else null
            val data = spec.fields.apply {
                addProperty("version", spec.version)
                if (id != null) addProperty("request_id", id)
            }.toString().encodeToByteArray()
            require(data.size <= spec.maxBody)
            val accept = if (spec.version == "TTS.1") "audio/wav" else "application/json"
            val request = HkRequest("POST", "/v1/tools/" + spec.path, data, "application/json",
                mapOf("Accept" to accept), spec.maxBody, spec.maxReply)
            return ToolCall(client, request, id, spec.version, spec.decode)
        }
    }
}

internal class Spec(
    val path: String, val version: String, val fields: JsonObject, val id: Boolean = true,
    val maxBody: Int = 4096, val maxReply: Int = 256 * 1024, val decode: (JsonObject) -> Report,
)
