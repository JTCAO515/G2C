package cn.go2china.android.hk.trips

import cn.go2china.android.hk.core.*
import cn.go2china.android.journey.*
import com.google.gson.*
import java.io.IOException
import java.net.URLEncoder
import java.security.MessageDigest
import java.time.Instant
import java.util.Base64
import java.util.UUID
import java.util.concurrent.ConcurrentHashMap

internal fun id(value: String) = value.also { require(it.matches(Regex("[A-Za-z0-9][A-Za-z0-9_.:-]{0,127}"))) }
internal fun actionId() = "app-" + UUID.randomUUID()
internal fun data(vararg values: Pair<String, JsonElement?>) = JsonObject().apply {
    values.sortedBy { it.first }.forEach { (key, value) -> add(key, value) }
}
internal fun String.json() = JsonPrimitive(this)
internal fun Number.json() = JsonPrimitive(this)
internal fun JsonElement.bytes() = toString().encodeToByteArray(throwOnInvalidSequence = true)
internal fun JsonObject.list(key: String) = field(key).also { require(it.isJsonArray) }.asJsonArray.map { it.obj() }
internal fun JsonObject.optional(key: String) = field(key).takeUnless { it.isJsonNull }
internal fun JsonObject.flag(key: String) = field(key).also {
    require(it.isJsonPrimitive && it.asJsonPrimitive.isBoolean)
}.asBoolean
internal fun JsonObject.num(key: String, min: Long = 1) = field(key).also {
    require(it.isJsonPrimitive && it.asJsonPrimitive.isNumber)
}.asString.toLong().also { require(it >= min) }
internal fun JsonObject.digest(key: String) = text(key).also { require(it.matches(Regex("[a-f0-9]{64}"))) }
internal fun JsonObject.raw(key: String): ByteArray {
    val encoded = text(key)
    return Base64.getDecoder().decode(encoded).also { require(Base64.getEncoder().encodeToString(it) == encoded) }
}
internal fun ByteArray.sha() = MessageDigest.getInstance("SHA-256").digest(this).joinToString("") { "%02x".format(it) }
internal fun String.param() = URLEncoder.encode(this, "UTF-8").replace("+", "%20")
internal fun JsonObject.expect(key: String, expected: String) { require(text(key) == expected) }
internal fun JsonObject.wire(version: String) = expect("version", version)

internal class TripFailure(
    val status: Int, val checkOriginal: Boolean = false, val alreadyImported: Boolean = false,
) : IOException()
internal class Unresolved : IOException()
internal class NotSaved(val reason: String) : IOException()

/** Keep only an account's original lookup across screen and login changes. No automatic resend. */
internal class Lookup<T>(val get: HkRequest, val decode: (JsonObject) -> T)
internal class TripJournal {
    val pending = ConcurrentHashMap<String, Lookup<*>>()
    val journeys = ConcurrentHashMap<String, JourneyProtocol>()
    companion object { val foreground = TripJournal() }
}

internal class Trips(
    val client: HkClient, val journal: TripJournal = TripJournal.foreground,
    val clock: () -> Instant = Instant::now,
) {
    val scope = client.scope
    fun active() { if (!client.isCurrent() || client.scope != scope) throw HkSessionLost() }

    fun read(path: String, headers: Map<String, String> = emptyMap()) = call(HkRequest("GET", path, headers = headers))
    fun call(request: HkRequest): JsonObject {
        active()
        val reply = client.execute(request)
        active()
        if (reply.status != 200) {
            if (reply.status == 409 && request.path == "/v1/journey/device-import") {
                response(reply.body).expect("failure", "already_imported")
                throw TripFailure(reply.status, alreadyImported = true)
            }
            // A TRAVEL_CONTEXT_CONFLICT specifically requires original-action lookup, even on 409.
            val conflict = reply.status == 409 && request.path == "/v1/travel-context-actions"
            throw TripFailure(reply.status, conflict)
        }
        return response(reply.body)
    }

    fun recover(): Any? {
        active()
        val original = journal.pending[scope] ?: throw Unresolved()
        return resolve(original, original.get)
    }

    fun <T> resolve(original: Lookup<T>, request: HkRequest): T {
        val value = try {
            original.decode(call(request))
        } catch (error: TripFailure) {
            // A refused initial request is distinct from a failed lookup of a lost write.
            if (request.method == "POST" && !error.checkOriginal && error.status in setOf(400, 404, 409, 413, 415, 422)) {
                journal.pending.remove(scope, original)
            }
            throw error
        } catch (error: NotSaved) {
            journal.pending.remove(scope, original)
            throw error
        }
        active()
        if (!journal.pending.remove(scope, original)) throw Unresolved()
        return value
    }
}

/** Constructing a review never submits it. Only a tap on that exact review calls confirm. */
internal class Decision<T>(
    private val api: Trips, private val post: HkRequest, lookup: String,
    private val valid: () -> Boolean = { true }, decode: (JsonObject) -> T,
) {
    private val original = Lookup(HkRequest("GET", lookup), decode)
    private var used = false
    private var acknowledged = false

    @Synchronized fun verifyReceipt(): T {
        check(acknowledged)
        return original.decode(api.call(original.get))
    }

    @Synchronized fun confirm(): T {
        api.active()
        check(!used && valid())
        require(requireNotNull(post.body).size <= post.maxRequestBytes)
        synchronized(api.journal) {
            check(!api.journal.journeys.containsKey(api.scope))
            check(api.journal.pending.putIfAbsent(api.scope, original) == null)
        }
        used = true
        return try {
            api.resolve(original, post).also { acknowledged = true }
        } catch (error: NotSaved) {
            // Only the exact same decision can retry a definite JOURNEY busy refusal.
            if (error.reason == "busy") used = false
            throw error
        }
    }
}
