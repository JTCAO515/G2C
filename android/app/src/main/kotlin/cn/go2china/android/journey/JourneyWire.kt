package cn.go2china.android.journey

import com.google.gson.*
import com.google.gson.stream.JsonReader
import com.google.gson.stream.JsonToken
import java.io.IOException
import java.security.MessageDigest
import java.time.Instant
import java.time.format.DateTimeParseException

data class Revision(val tripId: String, val version: Long, val sha256: String)
data class Location(val day: Int, val time: String?, val name: String)
data class Stop(val id: String, val text: String, val location: Location)
data class Itinerary(val revision: Revision, val title: String, val stops: List<Stop>)
data class Offer(val ref: String, val baseVersion: Long, val expires: Instant)
data class Current(val journeyId: String?, val trip: Itinerary?, val offers: List<Offer>)
data class Replacement(
    val oldId: String, val newId: String, val before: Location, val after: Location,
    val timeCleared: Boolean, val marks: Set<String>,
)

// Use strict JSON types. Gson's ordinary object adapter silently keeps the last duplicate.
// Sorted keys preserve cj_trip.domain.packed for engine-generated structured.4 content.
private fun JsonReader.element(depth: Int = 0): JsonElement {
    require(depth <= 64)
    return when (peek()) {
        JsonToken.BEGIN_OBJECT -> {
            beginObject()
            val fields = sortedMapOf<String, JsonElement>()
            while (hasNext()) {
                val key = nextName()
                require(key !in fields)
                fields[key] = element(depth + 1)
            }
            endObject()
            JsonObject().also { fields.forEach(it::add) }
        }
        JsonToken.BEGIN_ARRAY -> {
            beginArray()
            val array = JsonArray()
            while (hasNext()) array.add(element(depth + 1))
            endArray()
            array
        }
        JsonToken.STRING, JsonToken.NUMBER, JsonToken.BOOLEAN, JsonToken.NULL -> JsonParser.parseReader(this)
        else -> throw IllegalArgumentException("Expected a JSON value")
    }
}

internal fun response(bytes: ByteArray): JsonObject {
    require(bytes.size in 1..2_000_000)
    try {
        JsonReader(bytes.decodeToString(throwOnInvalidSequence = true).reader()).use { reader ->
            reader.strictness = Strictness.STRICT
            val root = reader.element().obj()
            require(reader.peek() == JsonToken.END_DOCUMENT)
            return root
        }
    } catch (e: IOException) {
        throw IllegalArgumentException("Malformed JSON response", e)
    } catch (e: JsonParseException) {
        throw IllegalArgumentException("Invalid JSON value", e)
    }
}

internal fun JsonElement.obj() = apply { require(isJsonObject) }.asJsonObject
internal fun JsonObject.field(key: String): JsonElement = requireNotNull(get(key))
private fun JsonObject.array(key: String) = field(key).apply { require(isJsonArray) }.asJsonArray
private fun JsonElement.string(): String {
    require(isJsonPrimitive && asJsonPrimitive.isString)
    return asString.also { require(it.isNotBlank() && it.none { ch -> ch == '\u0000' }) }
}

internal fun JsonObject.text(key: String) = field(key).string()
private fun JsonObject.number(key: String): Long {
    val value = field(key)
    require(value.isJsonPrimitive && value.asJsonPrimitive.isNumber)
    return value.asString.toLong().also { require(it >= 0) }
}

internal fun JsonObject.expiry(): Instant {
    val raw = text("expires_at")
    require(raw.matches(Regex("""\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z""")))
    return try {
        Instant.parse(raw).also { require(it.toString() == raw) }
    } catch (e: DateTimeParseException) {
        throw IllegalArgumentException("Invalid expiry", e)
    }
}

internal fun JsonObject.revision() = Revision(
    text("trip_id"), number("version").also { require(it > 0) },
    text("content_sha256").also { require(it.matches(Regex("[a-f0-9]{64}"))) },
)

private const val CLOCK = "(?:[01][0-9]|2[0-3]):[0-5][0-9]"
private val localTime = Regex("$CLOCK(?::[0-5][0-9])?")
private val diffTime = Regex("$CLOCK(?:-$CLOCK)?")

private fun JsonObject.minute(): String? {
    val time = field("time").obj()
    if (time.text("state") != "known") return null
    return time.text("value").also { require(localTime.matches(it)) }.take(5)
}

private fun JsonObject.itinerary(): Itinerary {
    val rev = revision()
    val content = field("content").obj()
    require(content.text("content_version") == "structured.4")
    val packed = content.toString().encodeToByteArray()
    require(packed.size <= 1_000_000)
    val digest = MessageDigest.getInstance("SHA-256").digest(packed).joinToString("") { "%02x".format(it) }
    require(rev.sha256 == digest)
    val days = content.array("days")
    days.forEachIndexed { index, day -> require(day.obj().number("day_index") == index + 1L) }
    val items = content.array("items")
    require(items.size() in 1..60)
    val stops = items.map {
        val item = it.obj()
        val schedule = item.field("schedule").obj()
        val start = schedule.field("start").obj()
        val day = start.number("day_index").also { require(it in 1L..days.size().toLong()) }
        val end = schedule.field("end").obj()
        val lastDay = end.number("day_index").also { require(it in day..days.size().toLong()) }
        // trip_ops._time_text only publishes a range for a known start on the same day.
        val clock = if (day != lastDay) null else start.minute()?.let {
            listOfNotNull(it, end.minute()).joinToString("-")
        }
        val place = item.field("place")
        val title = item.text("text")
        val name = if (place.isJsonNull) title else place.obj().let { p ->
            p.text("name_zh") + " / " + p.text("name_en")
        }
        Stop(item.text("id"), title, Location(day.toInt(), clock, name))
    }
    require(stops.distinctBy { it.id }.size == stops.size)
    return Itinerary(rev, content.text("title"), stops)
}

internal fun JsonObject.current(now: Instant): Current {
    require(text("version") == "journey.1")
    val active = field("journey")
    val trip = field("trip")
    val proposals = array("proposals")
    if (active.isJsonNull) {
        require(trip.isJsonNull && field("facts").isJsonNull && array("wishes").size() == 0 && proposals.size() == 0)
        return Current(null, null, emptyList())
    }
    require(active.obj().text("state") == "active")
    val journeyId = active.obj().text("journey_id")
    if (trip.isJsonNull) return Current(journeyId, null, emptyList())
    val itinerary = trip.obj().itinerary()
    val offers = proposals.mapNotNull {
        val p = it.obj()
        val expires = p.expiry()
        if (expires <= now) return@mapNotNull null
        // No partial selection or implicit acceptance of dependent operations.
        val op = p.array("ops").singleOrNull()?.obj() ?: return@mapNotNull null
        val diff = op.array("diff").singleOrNull()?.obj() ?: return@mapNotNull null
        if (op.number("op") != 0L || op.array("depends_on").size() != 0 ||
            diff.text("kind") != "replace_item" || diff.number("op") != 0L) return@mapNotNull null
        val base = p.number("base_version")
        require(base in 1..itinerary.revision.version)
        Offer(p.text("proposal_ref"), base, expires)
    }
    require(offers.distinctBy { it.ref }.size == offers.size)
    return Current(journeyId, itinerary, offers)
}

private fun JsonObject.location(): Location {
    val day = number("day").also { require(it in 1..Int.MAX_VALUE.toLong()) }
    val time = field("time").takeUnless { it.isJsonNull }?.string()
    require(time == null || diffTime.matches(time))
    return Location(day.toInt(), time, text("name"))
}

internal fun JsonObject.replacement(): Replacement {
    val d = requireNotNull(array("diff").singleOrNull()).obj()
    require(d.number("op") == 0L && d.text("kind") == "replace_item")
    val cleared = d.get("time_cleared")?.let {
        require(it.isJsonPrimitive && it.asJsonPrimitive.isBoolean)
        it.asBoolean
    } ?: false
    val marks = if (d.has("marks")) d.array("marks").map { it.string() }.toSet() else emptySet()
    val before = d.field("before").obj().location()
    val after = d.field("after").obj().location()
    require(before.day == after.day && (!cleared || after.time == null))
    return Replacement(d.text("replaced"), d.text("item"), before, after,
        cleared, marks.intersect(setOf("user", "tombstone")))
}
