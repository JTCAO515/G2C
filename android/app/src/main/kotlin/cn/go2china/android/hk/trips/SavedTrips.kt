package cn.go2china.android.hk.trips

import cn.go2china.android.journey.*
import com.google.gson.JsonObject
import java.time.DateTimeException
import java.time.LocalDate
import java.time.OffsetDateTime

internal enum class Edition(val wire: Int, val maxContent: Int) {
    Planning(1, 2), Calendar(2, 3), Rich(3, 4);
    val contract get() = "TRIP-structured-read.$wire"
}

internal class SavedTrip(val owner: Trips, val revision: Revision, val edition: Edition,
                         val title: String, val contentVersion: String, val items: List<String> = emptyList(),
                         val labels: Map<String, String> = emptyMap(), val guide: TripGuide? = null)
internal class Page<T>(val rows: List<T>, val next: String?)

private fun JsonObject.structure(edition: Edition): String = text("content_version").also {
    require(it in (1..edition.maxContent).map { n -> "structured.$n" })
}

internal fun Trips.listSaved(edition: Edition, after: String? = null, limit: Int = 20): Page<SavedTrip> {
    require(limit in 1..100)
    val cursor = after?.let { "&after=" + id(it).param() }.orEmpty()
    val reply = read("/v${edition.wire}/trip-structured-list?limit=$limit$cursor")
    reply.wire(edition.contract)
    val rows = reply.list("trips").map {
        SavedTrip(this, it.revision(), edition, it.text("title"), it.structure(edition))
    }
    val ids = rows.map { id(it.revision.tripId) }
    require(ids.size <= limit && ids == ids.distinct().sorted() && ids.all { it > after.orEmpty() })
    // Cursor advances over scanned rows, including legacy rows omitted from this representation.
    val next = reply.optional("next_after")?.let { id(reply.text("next_after")) }
    if (next != null) require(next > after.orEmpty() && ids.all { it <= next })
    return Page(rows, next)
}

internal fun Trips.detail(row: SavedTrip): SavedTrip? {
    require(row.owner === this)
    val trip = row.revision.tripId.param()
    val reply = read("/v${row.edition.wire + 4}/trip-structured?trip_id=$trip")
    reply.wire(row.edition.contract)
    val saved = reply.optional("trip")?.obj() ?: return null
    val revision = saved.revision()
    require(revision == row.revision)
    val content = saved.field("content").obj()
    require(content.bytes().sha() == revision.sha256 && content.structure(row.edition) == row.contentVersion)
    content.expect("title", row.title)
    val labels = content.itemLabels()
    val keys = content.list("items").map { id(it.text("id")) }
    val guide = if (row.contentVersion == "structured.3" || row.contentVersion == "structured.4") {
        try {
            guideFrom(saved, verified = revision)
        } catch (_: IllegalArgumentException) {
            null
        } catch (_: DateTimeException) {
            null
        }
    } else null
    return SavedTrip(this, revision, row.edition, row.title, row.contentVersion, labels, keys.zip(labels).toMap(), guide)
}

internal fun JsonObject.itemLabels(): List<String> {
    val rows = list("items")
    require(rows.isNotEmpty() && rows.distinctBy { it.text("id") }.size == rows.size)
    return rows.map { it.text("text") }
}

internal enum class Kind {
    visa_stay, closed_day, last_service, booking_release, train_check, leave, weather_alert, flight_change
}
internal class Reminder(
    val kind: Kind, val day: LocalDate, val title: String?, val body: String?, val itemId: String,
    val expires: java.time.Instant, val owner: Trips, val revision: Revision, key: String,
    val canMute: Boolean, val canDismiss: Boolean,
) {
    val dismissKey = "${revision.tripId}/${revision.version}/${revision.sha256}/$itemId/$key".encodeToByteArray().sha()
}

internal fun Trips.reminders(row: SavedTrip, enabled: Set<Kind>, language: String? = null): List<Reminder> {
    require(row.owner === this)
    val wireLanguage = language?.let {
        require(it.isNotBlank())
        cn.go2china.android.i18n.G2CLocale.normalize(it).toLegacyBilingualWire()
    }
    return reminderRecords(row.revision, enabled, wireLanguage)
}

internal fun Trips.tripReminders(
    guide: TripGuide, language: String, enabled: Set<Kind> = tripKinds,
): List<Reminder> {
    require(guide.owner === this && language.isNotBlank())
    val wireLanguage = cn.go2china.android.i18n.G2CLocale.normalize(language).toLegacyBilingualWire()
    return reminderRecords(guide.revision, enabled, wireLanguage)
        .filter { guide.reminderDay(it) != null }
}

private fun Trips.reminderRecords(ref: Revision, enabled: Set<Kind>, language: String?): List<Reminder> {
    if (enabled.isEmpty()) return emptyList()
    val words = if (language == null) "" else "&version=TRIP-REMINDERS.2&language=$language"
    val reply = read("/v1/trip-reminders?trip_id=${ref.tripId.param()}&kinds=${enabled.joinToString(",")}$words")
    reply.expect("trip_id", ref.tripId)
    val rich = when (reply.text("version")) {
        "TRIP-REMINDERS.1" -> false
        "TRIP-REMINDERS.2" -> { require(language != null); true }
        else -> throw IllegalArgumentException()
    }
    val records = reply.list("triggers")
    if (reply.optional("trip_version") == null) {
        require(records.isEmpty())
        return emptyList()
    }
    require(reply.num("trip_version") == ref.version)
    val seen = mutableSetOf<String>()
    return records.mapNotNull { record ->
        record.wire("REMINDER-TRIGGER.1")
        val kind = Kind.valueOf(record.text("kind"))
        val subject = record.field("subject").obj()
        subject.expect("trip_id", ref.tripId)
        val day = LocalDate.parse(record.text("day"))
        require(kind in enabled && seen.add(record.text("dedupe_key")))
        val base = "$kind:${subject.text("key")}:$day"
        val key = record.text("dedupe_key")
        require(key == base || (kind == Kind.last_service && key == "$base:unverified"))
        require(record.text("level") in setOf("ask", "notify"))
        val itemId = subject.text("item_id")
        record.optional("fire_at")?.let {
            val fire = OffsetDateTime.parse(record.text("fire_at"))
            require(fire.offset.totalSeconds == 28800 && kind != Kind.weather_alert)
        }
        val end = OffsetDateTime.parse(record.text("expires_at"))
        require(end.offset.totalSeconds == 28800)
        if (!end.toInstant().isAfter(clock())) return@mapNotNull null
        val wordsForCard = if (rich) record.optional("text")?.obj() else null
        if (wordsForCard != null) {
            wordsForCard.expect("language", requireNotNull(language))
            require(wordsForCard.text("by") in setOf("template", "model"))
        }
        // Without an explicit proposal a trigger may be read, but it grants no card actions.
        val actions = record.get("proposal")?.let { raw ->
            require(raw.isJsonArray)
            raw.asJsonArray.map { value ->
                require(value.isJsonPrimitive && value.asJsonPrimitive.isString)
                value.asString
            }
        }.orEmpty()
        Reminder(kind, day, wordsForCard?.text("title"), wordsForCard?.text("body"), itemId,
            end.toInstant(), this, ref, key, "mute_kind" in actions, "dismiss" in actions)
    }
}

internal fun Trips.placeChecks(row: SavedTrip): Map<String, String?> {
    require(row.owner === this)
    return checkedPlaces(row.revision)
}

internal fun Map<String, String?>.forItems(labels: Map<String, String>) =
    mapNotNull { (item, name) -> labels[item]?.let { label -> label to name } }

internal fun Trips.checkedPlaces(ref: Revision): Map<String, String?> {
    val reply = read("/v4/lio/trip/place-checks?trip_id=${ref.tripId.param()}")
    reply.wire("LIO-place-check.1")
    reply.expect("trip_id", ref.tripId)
    val checks = reply.list("checks")
    require(checks.distinctBy { it.text("item_id") }.size == checks.size)
    require(reply.optional("trip_version")?.let { reply.num("trip_version") } == checks.maxOfOrNull { it.num("trip_version") })
    require(checks.size <= 20 * 60)
    return checks.filter { it.num("trip_version") == ref.version }.associate {
        val place = it.field("place_check").obj()
        it.text("item_id") to when (place.text("state")) {
            "matched" -> {
                place.expect("provider", "amap")
                require(place.text("amap_id").matches(Regex("[A-Za-z0-9_-]{1,200}")))
                val checked = place.text("checked_at")
                require(java.time.Instant.parse(checked).toString() == checked)
                val point = place.field("coordinate").obj()
                point.expect("crs", "GCJ-02")
                val lon = point.text("longitude")
                val lat = point.text("latitude")
                point.expect("raw", "$lon,$lat")
                require(lon.toDouble() in -180.0..180.0 && lat.toDouble() in -90.0..90.0)
                place.text("name").also { name -> require(name.length <= 500) }
            }
            "unverified" -> null
            else -> throw IllegalArgumentException()
        }
    }
}
