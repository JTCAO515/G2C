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
import java.util.WeakHashMap

// Only legacy fixtures implement this. Irreversible actions require a separate one-use journal.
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

// A new screen may be created for the same login. Never reset the privacy fence on tab changes.
// No state below references the key client, so signing out releases this in-memory session.
private val sessions = WeakHashMap<HkClient, PrivacyState>()
private class PrivacyState {
    val sent = mutableSetOf<String>()
    var memoryAllowed = false
    val withdrawals = mutableSetOf<ConsentKind>()
    val observed = mutableMapOf<ConsentKind,Consent>()
    var memoryGeneration = 0L
    val stopped = mutableSetOf<String>()
    val viewed = mutableMapOf<String,String>()
    var retired = false
    @Volatile var pending: MemoryProof? = null
}

internal class MeApi(internal val client: HkClient) {
    private val owner = client.scope
    private val session = synchronized(sessions) { sessions.getOrPut(client) { PrivacyState() } }

    fun current() = owner.isNotBlank() && owner == client.scope && client.isCurrent()
    val isolated get() = client is IsolatedMeClient

    fun checkOwner(source: MeApi) {
        if (source !== this || !current()) throw MeFailure(Issue.SESSION)
    }

    // Serialize the permission read and every related dispatch on this session. A stale GET
    // after an uncertain withdrawal must never re-enable memory, even if the server says granted.
    fun consent(kind: ConsentKind, change: ConsentChoice? = null): Consent = synchronized(session) {
        val memory = kind == ConsentKind.MEMORY
        if (change != null) {
            checkOwner(change.api)
            require(change.kind == kind)
            if (change.reviewed == null && !isolated) throw MeFailure(Issue.ISOLATED_ONLY)
            if (change.reviewed != null && session.observed[kind] !== change.reviewed) throw MeFailure(Issue.STALE)
        }
        session.observed.remove(kind)
        if (memory) {
            session.memoryAllowed = false
            if (change?.grant == false) session.memoryGeneration++
        }
        if (change?.grant == false) {
            session.withdrawals.add(kind)
            if (memory) {
                session.viewed.clear()
                if (session.pending is TagProof) session.pending = null
            }
        }
        val state = send(
            if (change == null) HkRequest("GET", kind.path)
            else HkRequest("PUT", kind.path, change.body), change?.action
        ) { decodeConsent(it, kind, change) }
        if (change?.grant == true) session.withdrawals.remove(kind)
        if (state.granted && kind in session.withdrawals) throw MeFailure(Issue.UNKNOWN)
        if (memory) {
            if (!state.granted) session.memoryGeneration++
            session.memoryAllowed = state.granted
        }
        session.observed[kind] = state
        return state
    }

    fun requireMemory(): Long = synchronized(session) {
        checkOwner(this)
        if (!session.memoryAllowed) throw MeFailure(Issue.CONSENT)
        return session.memoryGeneration
    }

    // Only an item matching the last server projection can be reviewed. Never retain its text here.
    fun observed(row: MemoryItem) = synchronized(session) {
        session.viewed[row.id.toByteArray().sha()] = row.projectionHash
    }

    fun requireObserved(row: MemoryItem) = synchronized(session) {
        checkOwner(row.api)
        if (session.viewed[row.id.toByteArray().sha()] != row.projectionHash ||
            row.generation != session.memoryGeneration || row.id in session.stopped) throw MeFailure(Issue.STALE)
    }

    fun visible(item: String) = synchronized(session) { item !in session.stopped }

    fun <T> send(
        request: HkRequest, action: String? = null, usesMemory: Boolean = false,
        stop: String? = null, retire: Boolean = false, generation: Long? = null, itemId: String? = null,
        proof: MemoryProof? = null, recorded: RecordedRequest? = null,
        approval: ProtectedChange? = null, decode: (JsonObject) -> T,
    ): T = synchronized(session) {
        checkOwner(this)
        val write = action != null
        if (request.needsDecision() != (approval != null)) throw MeFailure(Issue.DENIED)
        recorded?.verify(this,request)
        if (!isolated && request.method != "GET") {
            val allowed = when (request.method) {
                "PUT" -> write && (request.path in setOf("/v4/me/profile","/v4/me/avatar") ||
                    ConsentKind.entries.any { it.path == request.path })
                "POST" -> (write && (recorded != null || approval != null)) || (request.path == "/v1/feedback" && write) ||
                    (request.path == "/v1/lio/memory/receipt" && !write) ||
                    (write && proof != null && request.path in setOf("/v2/memories","/v2/memory-management-actions",
                        "/v1/lio/memory/actions"))
                else -> false
            }
            if (!allowed) throw MeFailure(Issue.ISOLATED_ONLY)
        }
        if (session.retired && request.auth == HkAuth.Session) throw MeFailure(Issue.STALE)
        if (usesMemory) requireMemory()
        if ((generation != null && generation != session.memoryGeneration) || itemId in session.stopped) throw MeFailure(Issue.STALE)
        if (action in session.sent) throw MeFailure(Issue.STALE)
        if (proof != null && session.pending != null) throw MeFailure(Issue.PENDING)
        approval?.consume(this,request,action)
        if (action != null) {
            session.sent.add(action)
            if (stop != null) session.stopped.add(stop)
            if (retire) session.retired = true
        }
        if (proof != null) session.pending = proof
        val bad = if (write) Issue.UNKNOWN else Issue.INVALID_REPLY
        val reply = try {
            client.execute(request)
        } catch (_: IOException) {
            throw MeFailure(if (write) Issue.UNKNOWN else if (current()) Issue.UNAVAILABLE else Issue.SESSION)
        }
        if (!current()) throw MeFailure(if (write) Issue.UNKNOWN else Issue.SESSION)
        if (reply.status != 200) {
            val issue = when (reply.status) {
                400, 413, 415 -> Issue.INVALID
                401, 403 -> if (write) Issue.UNKNOWN else Issue.DENIED
                404 -> Issue.NOT_OPEN
                409 -> Issue.CONFLICT
                422 -> if (request.path == "/v4/me/profile" && write && underAge(reply.body)) Issue.UNDER_AGE else bad
                429 -> Issue.LIMIT
                else -> if (write) Issue.UNKNOWN else Issue.UNAVAILABLE
            }
            if (proof != null && issue != Issue.UNKNOWN) session.pending = null
            throw MeFailure(issue)
        }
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
        if (proof != null) session.pending = null
        return result
    }

    fun hasPendingMemory() = session.pending != null

    fun checkMemoryReceipt(): String = synchronized(session) {
        readOriginal(session.pending ?: throw MeFailure(Issue.STALE))
    }

    fun readOriginal(proof: MemoryProof): String = synchronized(session) {
        val receipt = proof.read(this)
        if (session.pending === proof) session.pending = null
        receipt
    }

    private fun underAge(raw: ByteArray) = try {
        val error = response(raw).exact("failure", "min_age")
        error.str("failure") == "under_min_age" && error.number("min_age") in 13..120
    } catch (_: IllegalArgumentException) { false }
}
