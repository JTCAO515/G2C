package cn.go2china.android.hk.me

import cn.go2china.android.hk.core.*
import cn.go2china.android.journey.response
import com.google.gson.*
import java.io.IOException
import java.net.URLEncoder
import java.security.MessageDigest
import java.time.Instant
import java.time.format.DateTimeParseException
import java.util.UUID

// No implementation in the app. Sensitive changes are available to an isolated test transport only.
internal interface IsolatedMeClient : HkClient

internal enum class Issue {
    SESSION, ISOLATED_ONLY, NOT_OPEN, INVALID, DENIED, CONFLICT, LIMIT, UNDER_AGE,
    UNAVAILABLE, INVALID_REPLY, UNKNOWN, PENDING, CONSENT, STALE
}
internal class MeFailure(val issue: Issue) : Exception(issue.name)

internal fun id() = UUID.randomUUID().toString()
internal fun query(value: String): String {
    require(value.isNotBlank() && value.length <= 4096 && '\u0000' !in value)
    return URLEncoder.encode(value, "UTF-8").replace("+", "%20")
}
internal fun bytes(vararg fields: Pair<String, Any?>): ByteArray =
    GsonBuilder().serializeNulls().disableHtmlEscaping().create().toJson(mapOf(*fields))
        .encodeToByteArray(throwOnInvalidSequence = true)
internal fun ByteArray.sha() = MessageDigest.getInstance("SHA-256").digest(this)
    .joinToString("") { "%02x".format(it) }
internal val digest = Regex("[0-9a-f]{64}")
internal fun JsonObject.exact(vararg fields: String) = apply { require(keySet() == fields.toSet()) }
internal fun JsonObject.field(key: String) = requireNotNull(get(key))
internal fun JsonElement.obj() = apply { require(isJsonObject) }.asJsonObject
internal fun JsonObject.list(key: String) = field(key).apply { require(isJsonArray) }.asJsonArray
internal fun JsonElement.string(): String {
    require(isJsonPrimitive && asJsonPrimitive.isString)
    return asString.also { require(it.isNotBlank() && '\u0000' !in it && it.toByteArray().decodeToString() == it) }
}
internal fun JsonObject.str(key: String) = field(key).string()
internal fun JsonObject.optional(key: String) = field(key).takeUnless { it.isJsonNull }?.string()
internal fun JsonObject.one(key: String, vararg allowed: String) = str(key).also { require(it in allowed) }
internal fun JsonObject.flag(key: String): Boolean = field(key).run {
    require(isJsonPrimitive && asJsonPrimitive.isBoolean)
    asBoolean
}
internal fun JsonObject.number(key: String, min: Long = 1): Long = field(key).run {
    require(isJsonPrimitive && asJsonPrimitive.isNumber)
    asString.toLong().also { require(it >= min) }
}
internal fun JsonObject.stamp(key: String) = optional(key)?.let { Instant.parse(it) }
internal fun JsonObject.strings(key: String, allowed: Set<String>): Set<String> {
    val values = list(key).map { it.string() }
    return values.toSet().also { require(it.size == values.size && allowed.containsAll(it)) }
}
internal fun JsonObject.envelope(version: String?, field: String): JsonElement {
    if (version == null) exact("request_id", field) else {
        exact("version", "request_id", field)
        one("version", version)
    }
    str("request_id")
    return field(field)
}

internal class MeApi(internal val client: HkClient) {
    private val owner = client.scope
    private val sent = mutableSetOf<String>()
    private var memoryAllowed = false
    private val withdrawals = mutableSetOf<ConsentKind>()
    private var memoryGeneration = 0L
    private val stopped = mutableSetOf<String>()
    private var retired = false

    fun current() = owner.isNotBlank() && owner == client.scope && client.isCurrent()
    val isolated get() = client is IsolatedMeClient

    fun checkOwner(source: MeApi) {
        if (source !== this || !current()) throw MeFailure(Issue.SESSION)
    }

    // Serialize the permission read and every related dispatch on this session. A stale GET
    // after an uncertain withdrawal must never re-enable memory, even if the server says granted.
    @Synchronized
    fun consent(kind: ConsentKind, change: ConsentChoice? = null): Consent {
        val memory = kind == ConsentKind.MEMORY
        if (change != null) {
            checkOwner(change.api)
            require(change.kind == kind)
            if (!isolated) throw MeFailure(Issue.ISOLATED_ONLY)
        }
        if (memory) {
            memoryAllowed = false
            if (change?.grant == false) memoryGeneration++
        }
        if (change?.grant == false) withdrawals.add(kind)
        val state = send(
            if (change == null) HkRequest("GET", kind.path)
            else HkRequest("PUT", kind.path, change.body), change?.action
        ) { decodeConsent(it, kind, change) }
        if (change?.grant == true) withdrawals.remove(kind)
        if (state.granted && kind in withdrawals) throw MeFailure(Issue.UNKNOWN)
        if (memory) {
            if (!state.granted) memoryGeneration++
            memoryAllowed = state.granted
        }
        return state
    }

    @Synchronized
    fun requireMemory(): Long {
        checkOwner(this)
        if (!memoryAllowed) throw MeFailure(Issue.CONSENT)
        return memoryGeneration
    }

    @Synchronized
    fun visible(item: String) = item !in stopped

    @Synchronized
    fun <T> send(
        request: HkRequest, action: String? = null, usesMemory: Boolean = false,
        stop: String? = null, retire: Boolean = false, generation: Long? = null, itemId: String? = null,
        decode: (JsonObject) -> T,
    ): T {
        checkOwner(this)
        val write = action != null
        if (!isolated && request.method != "GET") {
            val allowed = when (request.method) {
                "PUT" -> request.path in setOf("/v4/me/profile","/v4/me/avatar") && write
                "POST" -> (request.path == "/v1/feedback" && write) ||
                    (request.path == "/v1/lio/memory/receipt" && !write)
                else -> false
            }
            if (!allowed) throw MeFailure(Issue.ISOLATED_ONLY)
        }
        if (retired && request.auth == HkAuth.Session) throw MeFailure(Issue.STALE)
        if (usesMemory) requireMemory()
        if (generation != null && generation != memoryGeneration || itemId in stopped) throw MeFailure(Issue.STALE)
        if (action != null) {
            if (!sent.add(action)) throw MeFailure(Issue.STALE)
            if (stop != null) stopped.add(stop)
            if (retire) retired = true
        }
        val bad = if (write) Issue.UNKNOWN else Issue.INVALID_REPLY
        val reply = try {
            client.execute(request)
        } catch (_: IOException) {
            throw MeFailure(if (write) Issue.UNKNOWN else if (current()) Issue.UNAVAILABLE else Issue.SESSION)
        }
        if (!current()) throw MeFailure(if (write) Issue.UNKNOWN else Issue.SESSION)
        if (reply.status != 200) throw MeFailure(when (reply.status) {
            400, 413, 415 -> Issue.INVALID
            401, 403 -> if (write) Issue.UNKNOWN else Issue.DENIED
            404 -> Issue.NOT_OPEN
            409 -> Issue.CONFLICT
            422 -> if (request.path == "/v4/me/profile" && write && underAge(reply.body)) Issue.UNDER_AGE else bad
            429 -> Issue.LIMIT
            else -> if (write) Issue.UNKNOWN else Issue.UNAVAILABLE
        })
        val result = try {
            require(reply.header("Content-Type")?.substringBefore(';')?.trim().equals("application/json",true))
            val json = response(reply.body)
            val trace = requireNotNull(reply.header("X-Request-ID"))
            require(UUID.fromString(trace).toString() == trace)
            if (json.has("request_id")) json.one("request_id",trace)
            decode(json)
        } catch (_: IllegalArgumentException) {
            throw MeFailure(bad)
        } catch (_: DateTimeParseException) {
            throw MeFailure(bad)
        }
        if (!current()) throw MeFailure(if (write) Issue.UNKNOWN else Issue.SESSION)
        return result
    }

    private fun underAge(raw: ByteArray) = try {
        val error = response(raw).exact("failure", "min_age")
        error.str("failure") == "under_min_age" && error.number("min_age") in 13..120
    } catch (_: IllegalArgumentException) { false }
}
