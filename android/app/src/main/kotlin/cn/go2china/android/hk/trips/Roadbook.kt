package cn.go2china.android.hk.trips

import cn.go2china.android.journey.*
import java.io.File
import java.io.IOException
import java.nio.file.Files
import java.nio.file.StandardCopyOption
import java.time.Instant
import java.time.LocalDate
import java.time.ZoneId
import javax.crypto.Cipher
import javax.crypto.SecretKey
import javax.crypto.spec.GCMParameterSpec

internal class HotelCard(val name: String, val address: String) {
    init {
        require(name.length in 1..120 && name.containsHan() && name.none(Char::isISOControl))
        require(address.length in 1..300 && address.containsHan() && address.none(Char::isISOControl))
    }
}

// Trip content has no booking authority. Only snapshot the explicit fixed-item mark, never
// the address, driver card or the rest of NEEDS. The first day binds it to its original segment.
private fun TripGuide.bookedAtSave(): Map<Int, String> =
    if (needsVersion == null || needsVersion == 0L) emptyMap()
    else sections.mapNotNull { city -> city.stay?.takeIf { it.booked }?.let { city.first to it.name } }.toMap()

internal class OfflineCopy(
    val guide: TripGuide, val saved: Instant, val needsVersion: Long?, val booked: Map<Int, String>,
) {
    fun matches(current: TripGuide) = guide.revision == current.revision &&
        needsVersion == current.needsVersion && booked == current.bookedAtSave()
}

/** Encrypted private files. A saved copy is display-only, never a Journey or a confirmation source. */
internal class Roadbook(
    private val api: Trips, private val directory: File, private val key: (Boolean) -> SecretKey,
) {
    private val owner = api.scope.encodeToByteArray().sha()
    private val book = "book-$owner"

    private fun hotel(trip: TripGuide, city: GuideCity): String {
        require(trip.owner === api && city in trip.sections)
        return "hotel-$owner-" + (trip.revision.tripId + "\u0000" + city.city).encodeToByteArray().sha()
    }

    fun keep(journey: Journey, guide: TripGuide): OfflineCopy {
        require(guide.owner === api && journey.guide === guide)
        require(guide.format == "structured.3" || journey.view?.trip?.revision == guide.revision)
        check(api.scope !in api.journal.pending.keys && api.scope !in api.journal.journeys.keys)
        val previous = open()
        if (previous != null && previous.guide.revision.tripId == guide.revision.tripId) {
            require(previous.guide.revision == guide.revision || previous.guide.revision.version < guide.revision.version)
        }
        if (previous?.guide?.revision == guide.revision && previous.needsVersion != null) {
            require(previous.matches(guide) || requireNotNull(guide.needsVersion) > previous.needsVersion)
        }
        val saved = api.clock()
        val entry = data("saved" to saved.toString().json(), "trip" to response(guide.document.encodeToByteArray()))
        guide.needsVersion?.let { version ->
            entry.addProperty("needs_version", version)
            entry.add("booked_at_save", data().apply {
                guide.bookedAtSave().forEach { (day, name) -> addProperty(day.toString(), name) }
            })
        }
        write(book, entry.bytes())
        val copy = requireNotNull(open())
        require(copy.saved == saved && copy.matches(guide))
        return copy
    }

    fun open(): OfflineCopy? {
        val stored = read(book) ?: return null
        val entry = response(stored)
        val guide = api.guideFrom(entry.field("trip").obj())
        val saved = Instant.parse(entry.text("saved"))
        // Pre-R3 copies have neither field. Do not backfill them from current account state.
        if (!entry.has("needs_version") && !entry.has("booked_at_save")) {
            return OfflineCopy(guide, saved, null, emptyMap())
        }
        val version = entry.num("needs_version", 0)
        val rows = entry.field("booked_at_save").obj()
        val booked = rows.keySet().associate { key ->
            val city = requireNotNull(guide.sections.singleOrNull { it.first.toString() == key })
            require(version > 0)
            city.first to rows.text(key)
        }
        return OfflineCopy(guide, saved, version, booked)
    }

    fun saveHotel(trip: TripGuide, city: GuideCity, card: HotelCard): HotelCard {
        write(hotel(trip, city), data("name" to card.name.json(), "address" to card.address.json()).bytes())
        return requireNotNull(loadHotel(trip, city)).also {
            require(it.name == card.name && it.address == card.address)
        }
    }

    fun loadHotel(trip: TripGuide, city: GuideCity): HotelCard? {
        val fields = response(read(hotel(trip, city)) ?: return null)
        return HotelCard(fields.text("name"), fields.text("address"))
    }

    fun removeCopy(shown: OfflineCopy) {
        val actual = requireNotNull(open())
        require(shown.guide.owner === api && shown.guide.revision == actual.guide.revision && shown.saved == actual.saved)
        require(shown.needsVersion == actual.needsVersion && shown.booked == actual.booked)
        api.active()
        Files.delete(File(directory, book).toPath())
    }

    fun removeHotel(trip: TripGuide, city: GuideCity, shown: HotelCard) {
        val actual = requireNotNull(loadHotel(trip, city))
        require(actual.name == shown.name && actual.address == shown.address)
        api.active()
        Files.delete(File(directory, hotel(trip, city)).toPath())
    }

    fun savedHotels(): List<HotelCard> {
        api.active()
        if (Files.notExists(directory.toPath())) return emptyList()
        val all = directory.listFiles() ?: throw IOException()
        return all.filter { it.name.startsWith("hotel-$owner-") }.sortedByDescending { it.lastModified() }
            .map { file ->
                val row = response(requireNotNull(read(file.name)))
                HotelCard(row.text("name"), row.text("address"))
            }
    }

    private val alerts = "reminders-$owner"

    fun alertChoices(): AlertChoices {
        val stored = read(alerts) ?: return AlertChoices()
        return AlertChoices.decode(stored).also { api.active() }
    }

    private fun changeAlerts(record: Reminder?, update: (AlertChoices) -> AlertChoices): AlertChoices {
        val choices = alertChoices()
        val now = api.clock()
        if (record != null) require(record.owner === api && choices.includes(record, now))
        val next = update(choices.copy(dismissed = choices.dismissed.filterValues { it > now }))
        write(alerts, next.bytes())
        return alertChoices().also { require(it == next) }
    }

    fun setMuted(kind: Kind, muted: Boolean, record: Reminder? = null): AlertChoices {
        require(kind in tripKinds)
        if (record != null) require(record.canMute && record.kind == kind && muted)
        return changeAlerts(record) { old ->
            old.copy(muted = if (muted) old.muted + kind else old.muted - kind)
        }
    }

    fun dismiss(record: Reminder): AlertChoices {
        require(record.canDismiss)
        return changeAlerts(record) { old ->
            old.copy(dismissed = old.dismissed + (record.dismissKey to record.expires))
        }
    }

    private fun stamps(guide: TripGuide) = "arrivals-$owner-" + guide.revision.tripId.encodeToByteArray().sha()

    private fun readVisits(guide: TripGuide): Map<String, Instant> {
        require(guide.owner === api)
        val row = response(read(stamps(guide)) ?: return emptyMap())
        row.expect("trip", guide.revision.tripId)
        val marks = row.list("marks")
        require(marks.distinctBy { it.digest("place") }.size == marks.size)
        return marks.associate { it.digest("place") to Instant.parse(it.text("at")) }
    }

    fun arrivals(guide: TripGuide, zone: ZoneId): List<Arrival> {
        api.active()
        val marks = readVisits(guide)
        val now = api.clock()
        return guide.sections.flatMap { city ->
            city.days.flatMap { day ->
                day.stops.mapNotNull { stop ->
                    val place = city.stampKey(stop) ?: return@mapNotNull null
                    val time = marks[place] ?: return@mapNotNull null
                    val date = time.atZone(zone).toLocalDate()
                    if (guide.start == null || guide.end == null || date !in guide.start..guide.end) return@mapNotNull null
                    if (time > now) return@mapNotNull null
                    Arrival(city.city, stop, date, time, place)
                }
            }
        }.distinctBy { it.key }.sortedWith(compareBy({ it.at }, { it.key }))
    }

    fun recap(guide: TripGuide, zone: ZoneId): List<Arrival> {
        require(guide.end?.isBefore(api.clock().atZone(zone).toLocalDate()) == true)
        return arrivals(guide, zone)
    }

    fun stamp(journey: Journey, guide: TripGuide, city: GuideCity, stop: GuideStop, zone: ZoneId): Arrival {
        require(journey.guide === guide && journey.view?.trip?.revision == guide.revision && city in guide.sections)
        val place = requireNotNull(city.stampKey(stop))
        val day = city.days.single { stop in it.stops }
        val now = api.clock()
        val today = now.atZone(zone).toLocalDate()
        require(day.date != null && today >= day.date && today <= requireNotNull(guide.end))
        val marks = readVisits(guide)
        if (place !in marks) {
            val list = com.google.gson.JsonArray()
            (marks + (place to now)).forEach { (k, at) -> list.add(data("place" to k.json(), "at" to at.toString().json())) }
            write(stamps(guide), data("trip" to guide.revision.tripId.json(), "marks" to list).bytes())
        }
        val recorded = requireNotNull(readVisits(guide)[place])
        val date = recorded.atZone(zone).toLocalDate()
        require(recorded <= now && date in requireNotNull(guide.start)..guide.end)
        return Arrival(city.city, stop, date, recorded, place)
    }

    private fun imageName(journey: Journey, page: VisitPage, zh: Boolean, demo: Boolean): String {
        api.active()
        require(page.source.owner === api && journey.guide === page.source)
        return "print-$owner-" + page.imageKey(zh, demo)
    }

    fun savedPrint(journey: Journey, page: VisitPage, zh: Boolean, demo: Boolean): ByteArray? =
        read(imageName(journey, page, zh, demo))

    fun savePrint(journey: Journey, page: VisitPage, zh: Boolean, demo: Boolean, png: ByteArray) {
        val name = imageName(journey, page, zh, demo)
        write(name, png)
        require(png.contentEquals(savedPrint(journey, page, zh, demo)))
    }

    private fun read(name: String): ByteArray? {
        api.active()
        val file = File(directory, name)
        if (Files.notExists(file.toPath())) return null
        require(file.length() in 29..2_000_028)
        val bytes = file.readBytes()
        val cipher = Cipher.getInstance("AES/GCM/NoPadding")
        cipher.init(Cipher.DECRYPT_MODE, key(false), GCMParameterSpec(128, bytes, 0, 12))
        cipher.updateAAD(name.encodeToByteArray())
        return cipher.doFinal(bytes, 12, bytes.size - 12).also { api.active() }
    }

    private fun write(name: String, bytes: ByteArray) {
        api.active()
        require(bytes.size in 1..2_000_000)
        val cipher = Cipher.getInstance("AES/GCM/NoPadding")
        cipher.init(Cipher.ENCRYPT_MODE, key(true))
        cipher.updateAAD(name.encodeToByteArray())
        require(cipher.iv.size == 12)
        val encrypted = cipher.iv + cipher.doFinal(bytes)
        if (!directory.isDirectory && !directory.mkdirs()) throw IOException()
        val pending = File.createTempFile("local-", ".tmp", directory)
        try {
            pending.outputStream().use { it.write(encrypted); it.fd.sync() }
            api.active()
            Files.move(pending.toPath(), File(directory, name).toPath(),
                StandardCopyOption.ATOMIC_MOVE, StandardCopyOption.REPLACE_EXISTING)
        } finally {
            Files.deleteIfExists(pending.toPath())
        }
    }
}

internal class Arrival(
    val city: String, val stop: GuideStop, val date: LocalDate, val at: Instant, val key: String,
)
