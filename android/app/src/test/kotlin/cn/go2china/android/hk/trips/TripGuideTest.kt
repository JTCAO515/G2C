package cn.go2china.android.hk.trips

import cn.go2china.android.hk.core.HkSessionLost
import cn.go2china.android.journey.*
import com.google.gson.JsonObject
import org.junit.Assert.*
import org.junit.Rule
import org.junit.Test
import org.junit.rules.TemporaryFolder
import java.time.*
import javax.crypto.AEADBadTagException
import javax.crypto.KeyGenerator

class TripGuideTest {
    @get:Rule val disk = TemporaryFolder()
    private val key = KeyGenerator.getInstance("AES").apply { init(256) }.generateKey()
    private val fake = Fake()
    private val zone = ZoneId.of("Asia/Shanghai")
    private var time = Instant.parse("2026-12-23T02:00:00Z")
    private val api = Trips(fake, TripJournal()) { time }
    private val journey = Journey(api)
    private val sample = response(javaClass.getResourceAsStream("/journey.json")!!.use { it.readBytes() })
    private val today = LocalDate.parse("2026-12-23")
    private fun vault(trips: Trips = api) = Roadbook(trips, disk.root) { key }

    private fun snapshot(edit: (JsonObject) -> Unit = {}): JsonObject {
        val base = sample.field("current").obj().deepCopy()
        val content = base.field("trip").obj().field("content").obj()
        content.add("calendar", data("state" to "dated".json(), "start_date" to today.minusDays(1).toString().json()))
        content.list("days").forEachIndexed { i, day -> day.addProperty("date", today.plusDays(i - 1L).toString()) }
        content.list("days").last().addProperty("area", "Shanghai")
        val item = content.list("items")[3]
        item.add("place", data(
            "name_zh" to "北海公园".json(), "name_en" to "Beihai Park".json(), "state" to "matched".json(),
            "amap_id" to "test".json(), "coordinate_role" to "entrance".json(), "address" to "示例街".json(),
            "source" to data("provider" to "amap".json(), "kind" to "place".json(),
                "reference" to "test".json(), "sha256" to "f".repeat(64).json()),
            "coordinate" to data("longitude" to "116.38".json(), "latitude" to "39.92".json(),
                "raw" to "116.38,39.92".json(), "crs" to "GCJ-02".json()),
        ))
        edit(content)
        base.field("trip").obj().addProperty("content_sha256", response(content.bytes()).bytes().sha())
        return response(base.bytes())
    }

    private fun load(root: JsonObject = snapshot()): TripGuide {
        fake.reply(root.toString())
        assertEquals(Outcome.Loaded, journey.refresh())
        return journey.guide!!
    }

    @Test fun projectionsShareConfirmedRevisionDayOrderAndOnlyVerifiedCoordinates() {
        val guide = load()
        assertEquals(journey.view!!.trip!!.revision, guide.revision)
        assertEquals(listOf("北京", "上海"), guide.sections.map { it.city })
        assertEquals(2, guide.today(today)!!.number)
        assertEquals(listOf("Beihai Park", "Peking duck dinner"), guide.upcoming(today.atTime(14, 30)).map { it.en })
        assertEquals("Peking duck dinner", guide.upcoming(today.atTime(14, 31)).single().en)
        assertTrue(guide.upcoming(today.atTime(3, 0)).isEmpty())
        assertTrue(guide.upcoming(today.atTime(20, 0)).isEmpty())
        val points = guide.mapPoints(false)
        assertEquals(journey.view!!.trip!!.stops.map { it.id }, points.map { it.id })
        assertEquals("116.38", points.single { it.coordinate != null }.coordinate!!.longitude)
        assertEquals("Shanghai", points.last().city)
        assertNull(points.first().coordinate)
        assertEquals(1, fake.requests.size)
    }

    @Test fun olderCalendarJourneyIsReadOnlyAndCannotReplaceNewerRevision() {
        val old = snapshot { content ->
            content.addProperty("content_version", "structured.3")
            content.remove("lodging")
            content.remove("legs")
            content.list("days").forEach { it.remove("theme"); it.remove("area") }
            content.list("items").forEach { item ->
                listOf("kind", "place", "tip", "note", "reason_refs").forEach(item::remove)
            }
        }
        val guide = load(old)
        assertNull(journey.view)
        assertTrue(guide.mapPoints(true).all { it.coordinate == null })
        assertEquals(guide.revision, vault().keep(journey, guide).guide.revision)
        assertThrows(IllegalArgumentException::class.java) { journey.rename("Other") }
        old.field("trip").obj().addProperty("version", 1)
        fake.reply(old.toString())
        assertThrows(IllegalArgumentException::class.java) { journey.refresh() }
        assertNull(journey.guide)
        assertTrue(fake.requests.all { it.method == "GET" })
    }

    @Test fun undatedAndUnknownTimeDoNotInventADateOrClock() {
        val undated = load(sample.field("current").obj())
        assertNull(undated.today(today))
        assertTrue(undated.upcoming(today.atStartOfDay()).isEmpty())
        val raw = snapshot { content ->
            content.list("items")[2].field("schedule").obj().field("start").obj()
                .add("time", data("state" to "unknown".json()))
        }
        val guide = api.guideFrom(raw.field("trip").obj())
        val upcoming = guide.upcoming(today.atTime(11, 0))
        assertEquals(3, upcoming.size)
        assertNull(upcoming.first().time)
    }

    @Test fun calendarAndSourceMismatchFailClosed() {
        val raw = snapshot { it.list("days")[1].addProperty("date", "2027-01-01") }
        assertThrows(IllegalArgumentException::class.java) { load(raw) }
        assertNull(journey.view)
        val wrong = snapshot { it.list("items")[3].field("place").obj().field("coordinate").obj().addProperty("crs", "WGS84") }
        assertThrows(IllegalArgumentException::class.java) { api.guideFrom(wrong.field("trip").obj()) }
        val changed = snapshot()
        changed.field("trip").obj().field("content").obj().addProperty("title", "Wrong")
        assertThrows(IllegalArgumentException::class.java) { api.guideFrom(changed.field("trip").obj()) }
    }

    @Test fun offlineCopySurvivesFreshSessionButNotAccountSwapOrTamper() {
        val book = vault()
        val trip = load()
        assertNull(book.open())
        book.keep(journey, trip)
        val file = disk.root.listFiles()!!.single()
        assertFalse(file.readBytes().decodeToString().contains("Beihai"))
        val other = vault(Fake("other").trips())
        assertNull(other.open())
        assertThrows(IllegalArgumentException::class.java) { other.keep(journey, trip) }
        val same = Fake()
        val reopened = vault(same.trips())
        assertEquals(trip.revision, reopened.open()!!.guide.revision)
        assertTrue(same.requests.isEmpty())
        fake.active = false
        assertThrows(HkSessionLost::class.java) { book.open() }
        val raw = file.readBytes()
        raw[raw.lastIndex] = (raw.last().toInt() xor 1).toByte()
        file.writeBytes(raw)
        assertThrows(AEADBadTagException::class.java) { reopened.open() }
    }

    @Test fun staleOrReplacedJourneyCannotOverwriteNewerBook() {
        val book = vault()
        val trip = load()
        val earlier = book.keep(journey, trip)
        val saved = load(sample.field("saved").obj())
        assertThrows(IllegalArgumentException::class.java) { book.keep(journey, trip) }
        val newer = book.keep(journey, saved)
        assertThrows(IllegalArgumentException::class.java) { book.removeCopy(earlier) }
        val olderClient = Fake()
        olderClient.reply(snapshot().toString())
        val second = olderClient.trips()
        val old = Journey(second)
        old.refresh()
        assertThrows(IllegalArgumentException::class.java) { vault(second).keep(old, old.guide!!) }
        assertEquals(newer.guide.revision, book.open()!!.guide.revision)
        book.removeCopy(newer)
        assertNull(book.open())
    }

    @Test fun staysRequireExplicitChineseCardAndNeverPromoteSuggestions() {
        val raw = snapshot()
        raw.field("facts").obj().field("fields").obj().add("fixed_items",
            response("""{"rows":[{"kind":"hotel","description":"北京分店","booking_status":{"state":"known","value":"booked"},"start":{"place":{"state":"known","value":"北京市示例路"}}}]}""".encodeToByteArray()).field("rows"))
        val trip = load(raw)
        val beijing = trip.sections.first()
        assertTrue(beijing.stay!!.booked)
        assertNull(trip.sections.last().stay)
        assertNull(vault().loadHotel(trip, beijing))
        assertThrows(IllegalArgumentException::class.java) { HotelCard("Sample", "No address") }
        val accepted = HotelCard("北京分店", "北京市示例路")
        val book = vault()
        val confirmed = book.saveHotel(trip, beijing, accepted)
        assertEquals(accepted.address, vault(Fake().trips()).savedHotels().single().address)
        assertTrue(vault(Fake("other").trips()).savedHotels().isEmpty())
        assertNull(book.loadHotel(trip, trip.sections.last()))
        book.removeHotel(trip, beijing, confirmed)
        assertTrue(book.savedHotels().isEmpty())
    }

    private fun hotelSnapshot(status: String, version: Long): JsonObject {
        val raw = snapshot { content ->
            val lodging = content.field("lodging").obj()
            lodging.addProperty("area", "北京")
            lodging.list("recommendations").first().field("place").obj().addProperty("name_zh", "北京分店")
        }
        raw.field("facts").obj().apply {
            addProperty("needs_version", version)
            field("fields").obj().add("fixed_items",
                response("""{"rows":[{"item_id":"hotel-1","kind":"hotel","description":"北京分店","booking_status":{"state":"known","value":"$status"}}]}""".encodeToByteArray()).field("rows"))
        }
        return raw
    }

    @Test fun oldRoadbookAndSameNameDriverCardNeverSupplyBookingStatus() {
        val legacy = load(hotelSnapshot("booked", 1).apply { add("facts", com.google.gson.JsonNull.INSTANCE) })
        val store = vault()
        store.keep(journey, legacy) // No facts: original encrypted saved + trip shape.
        store.saveHotel(legacy, legacy.sections.first(), HotelCard("北京分店", "北京示例街"))
        val live = load(hotelSnapshot("booked", 1))
        val old = store.open()!!
        assertNull(old.needsVersion)
        assertTrue(old.booked.isEmpty())
        assertFalse(old.matches(live))
        val city = old.guide.sections.first()
        assertEquals("北京分店", city.suggestion)
        assertEquals("住宿建议 · 离线副本不含预订状态", city.stayCaption(true, true, null))
        assertEquals("北京分店", store.savedHotels().single().name)
        assertNull(vault(Fake("other").trips()).open())
    }

    @Test fun offlineMarkBelongsToOriginalCityTimeAndNeedsVersionUntilExplicitResave() {
        val store = vault()
        val guide = load(hotelSnapshot("booked", 3))
        val saved = store.keep(journey, guide)
        time = time.plusSeconds(120)
        val cancelled = load(hotelSnapshot("cancelled", 4))
        val snapshot = vault(Fake().trips()).open()!!
        assertEquals(saved.saved, snapshot.saved)
        assertEquals(3L, snapshot.needsVersion)
        assertEquals(mapOf(1 to "北京分店"), snapshot.booked)
        assertEquals("保存时本人标记已订", snapshot.guide.sections.first().stayCaption(true, true, snapshot.booked[1]))
        assertNull(snapshot.guide.sections.first().stay)
        assertFalse(snapshot.matches(cancelled))
        assertEquals(saved.guide.revision, cancelled.revision)
        assertTrue(store.keep(journey, cancelled).booked.isEmpty())
        val stale = load(hotelSnapshot("booked", 3))
        assertThrows(IllegalArgumentException::class.java) { store.keep(journey, stale) }
        val intended = load(hotelSnapshot("intended", 5))
        assertTrue(store.keep(journey, intended).booked.isEmpty())
    }

    @Test fun remindersOnlyLinkToTheDisplayedDayItemAndVersion() {
        val trip = load()
        val item = trip.days[1].stops.first().id
        val response = """{"version":"TRIP-REMINDERS.1","trip_id":"${trip.revision.tripId}","trip_version":2,"triggers":[{"version":"REMINDER-TRIGGER.1","kind":"closed_day","subject":{"trip_id":"${trip.revision.tripId}","item_id":"$item","key":"place"},"day":"2026-12-23","dedupe_key":"closed_day:place:2026-12-23","level":"ask","fire_at":null,"expires_at":"2026-12-23T23:59:59+08:00"}]}"""
        fake.reply(response)
        val reminder = api.tripReminders(trip, "zh").single()
        assertEquals(2, trip.reminderDay(reminder)!!.number)
        fake.reply(response.replace(item, "other"))
        assertTrue(api.tripReminders(trip, "zh").isEmpty())
        fake.reply(response.replace("trip_version\":2", "trip_version\":1"))
        assertThrows(IllegalArgumentException::class.java) { api.tripReminders(trip, "zh") }
        time = time.plusSeconds(86400)
        fake.reply(response)
        assertTrue(api.tripReminders(trip, "zh").isEmpty())
    }

    @Test fun visitsRequireAnExplicitEligibleStopAndRecapOnlyAfterEnd() {
        val guide = load()
        val store = vault()
        val city = guide.sections.first()
        val stop = city.days[1].stops[1]
        assertThrows(IllegalArgumentException::class.java) { store.recap(guide, zone) }
        assertThrows(IllegalArgumentException::class.java) { store.stamp(journey, guide, city, city.days.first().stops.first(), zone) }
        assertTrue(disk.root.listFiles()!!.isEmpty())
        val mark = store.stamp(journey, guide, city, stop, zone)
        time = time.plusSeconds(86400)
        assertEquals(mark.date, store.stamp(journey, guide, city, stop, zone).date)
        time = time.plusSeconds(86400)
        val arrived = store.recap(guide, zone).single()
        assertEquals(today, arrived.date)
        assertEquals(stop.zh, arrived.stop.zh)
        assertThrows(IllegalArgumentException::class.java) { store.stamp(journey, guide, city, stop, zone) }
    }
    private val publicCatalog = RecapPlaces("""{"version":"g2c-places-app.1","places":[
        {"city":"beijing","name_zh":"北海公园","name_en":"Beihai Park","category":"attraction"},
        {"city":"beijing","name_zh":"故宫博物院","name_en":"The Palace Museum","category":"attraction"},
        {"city":"beijing","name_zh":"私人酒店","name_en":"Private hotel","category":"hotel"}
    ]}""".encodeToByteArray())

    @Test fun emptyRecapDoesNotTreatPlannedStopsAsVisits() {
        val plan = load()
        val store = vault()
        assertThrows(IllegalArgumentException::class.java) { store.visitPage(journey, plan, zone, publicCatalog) }
        val city = plan.sections.first()
        val place = city.stampKey(city.days[1].stops[1])!!
        assertThrows(IllegalArgumentException::class.java) { store.visitPage(journey, plan, zone, publicCatalog, place) }
        time = time.plusSeconds(2 * 86400)
        val result = store.visitPage(journey, plan, zone, publicCatalog).recap
        assertTrue(result.stamps.isEmpty())
        assertTrue(result.publicPlaces.isEmpty())
        assertEquals(3, result.dayCount)
        assertEquals(6, result.planned)
        assertEquals("No visits marked", result.marksLine(false))
        assertTrue(disk.root.listFiles()!!.isEmpty())
    }

    @Test fun recapUsesFirstVisitOrderAndPublishesOnlyCatalogueSpellings() {
        val guide = load(snapshot { content ->
            content.addProperty("title", "Private itinerary")
            val rows = content.list("items")
            rows[3].addProperty("note", "Private room")
            rows[3].field("place").obj().addProperty("name_en", "Private English text")
            rows[0].add("place", rows[3].field("place").obj().deepCopy().apply {
                addProperty("name_zh", "故宫博物院")
                addProperty("name_en", "Private title")
            })
        })
        val store = vault()
        val city = guide.sections.first()
        val first = store.stamp(journey, guide, city, city.days[1].stops[1], zone)
        val page = store.visitPage(journey, guide, zone, publicCatalog, first.key)
        assertEquals("Beihai Park", page.selected!!.label!!.en)
        assertEquals("Beihai Park · Beijing", page.selected!!.subtitle)
        time = time.plusSeconds(3600)
        store.stamp(journey, guide, city, city.days[0].stops[0], zone)
        val again = store.stamp(journey, guide, city, city.days[1].stops[1], zone)
        assertEquals(first.at, again.at)
        time = time.plusSeconds(2 * 86400)
        val ended = store.visitPage(journey, guide, zone, publicCatalog)
        assertEquals(listOf("Beihai Park", "The Palace Museum"), ended.recap.publicPlaces.map { it.en })
        assertEquals(listOf(1, 2), ended.recap.stamps.map { it.number })
        assertEquals("本人标记到访 2 处 · 1 座城市", ended.recap.marksLine(true))
        assertEquals(2, ended.recap.stamps.size)
        assertEquals(6, ended.recap.planned)
        assertFalse(ended.recap.publicPlaces.toString().contains("Private"))
        assertEquals(page.imageKey(true, true), VisitPage(guide, ended.recap, ended.recap.stamps.first()).imageKey(true, true))
    }

    @Test fun unknownOrPrivateLabelsNeverBecomePrintText() {
        val guide = load(snapshot { content ->
            content.list("items")[3].field("place").obj().apply {
                addProperty("name_zh", "私人住址九号")
                addProperty("name_en", "Private home")
            }
        })
        val city = guide.sections.first()
        val store = vault()
        val record = store.stamp(journey, guide, city, city.days[1].stops[1], zone)
        val image = store.visitPage(journey, guide, zone, publicCatalog, record.key)
        assertNull(image.selected!!.label)
        assertEquals("北京", image.selected!!.headline)
        assertEquals("Beijing", image.selected!!.subtitle)
        assertTrue(image.recap.publicPlaces.isEmpty())
        for (kind in listOf("hotel", "transport")) {
            val stop = GuideStop("private", "私人酒店", "Private", null, record.stop.point, null, null, null, kind)
            assertNull(city.stampKey(stop))
        }
    }

    @Test fun archivedImageNeedsSameOwnerLanguageModeAndCurrentVersion() {
        val store = vault()
        val guide = load()
        val city = guide.sections.first()
        store.stamp(journey, guide, city, city.days[1].stops[1], zone)
        time = time.plusSeconds(2 * 86400)
        val page = store.visitPage(journey, guide, zone, publicCatalog)
        val bytes = "private image payload".encodeToByteArray()
        store.savePrint(journey, page, true, true, bytes)
        assertArrayEquals(bytes, store.savedPrint(journey, page, true, true))
        assertNull(store.savedPrint(journey, page, false, true))
        assertNull(store.savedPrint(journey, page, true, false))
        val file = disk.root.listFiles()!!.single { it.name.startsWith("print-") }
        assertFalse(file.readBytes().decodeToString().contains("private image payload"))
        val other = Trips(Fake("other"), TripJournal()) { time }
        assertThrows(IllegalArgumentException::class.java) { vault(other).savedPrint(journey, page, true, true) }
        val refreshed = load(snapshot().apply { field("trip").obj().addProperty("version", 3) })
        assertThrows(IllegalArgumentException::class.java) { store.savedPrint(journey, page, true, true) }
        val current = store.visitPage(journey, refreshed, zone, publicCatalog)
        assertNull(store.savedPrint(journey, current, true, true))
        fake.active = false
        assertThrows(HkSessionLost::class.java) { store.savePrint(journey, current, true, true, bytes) }
    }

    @Test fun sameNameAcrossCitiesKeepsBothBoundaryDaysAndIndependentOrdinals() {
        val guide = load(snapshot { content ->
            val rows = content.list("items")
            for (index in listOf(0, rows.lastIndex)) {
                rows[index].add("place", rows[3].field("place").deepCopy())
            }
        })
        val store = vault()
        val firstCity = guide.sections.first()
        val lastCity = guide.sections.last()
        time = guide.start!!.atStartOfDay(zone).toInstant()
        store.stamp(journey, guide, firstCity, firstCity.days.first().stops.first(), zone)
        time = guide.end!!.plusDays(1).atStartOfDay(zone).toInstant().minusSeconds(1)
        store.stamp(journey, guide, lastCity, lastCity.days.last().stops.last(), zone)
        assertThrows(IllegalArgumentException::class.java) { store.visitPage(journey, guide, zone, publicCatalog) }
        time = time.plusSeconds(1)
        val result = store.visitPage(journey, guide, zone, publicCatalog).recap
        assertEquals(listOf(guide.start, guide.end), result.stamps.map { it.date })
        assertEquals(listOf("北京", "上海"), result.stamps.map { it.city })
        assertEquals(listOf(1, 1), result.stamps.map { it.number })
        assertEquals(2, result.cities)
        assertEquals("Beihai Park", result.publicPlaces.single().en)
        assertNull(result.stamps.last().label)
    }

    @Test fun futureOutsideOrCorruptStampIsNeverReportedAsAValidVisit() {
        val guide = load()
        val store = vault()
        val city = guide.sections.first()
        val mark = store.stamp(journey, guide, city, city.days[1].stops[1], zone)
        time = time.minusSeconds(60)
        assertTrue(store.arrivals(guide, zone).isEmpty())
        assertThrows(IllegalArgumentException::class.java) { store.visitPage(journey, guide, zone, publicCatalog, mark.key) }
        time = time.plusSeconds(2 * 86400)
        val alteredDates = snapshot { content ->
            content.field("calendar").obj().addProperty("start_date", today.minusDays(8).toString())
            content.list("days").forEachIndexed { i, day -> day.addProperty("date", today.minusDays(8L - i).toString()) }
        }
        alteredDates.field("trip").obj().addProperty("version", 3)
        val changed = load(alteredDates)
        assertTrue(store.recap(changed, zone).isEmpty())
        val file = disk.root.listFiles()!!.single()
        file.writeBytes(file.readBytes().apply { this[lastIndex] = (last().toInt() xor 1).toByte() })
        assertThrows(AEADBadTagException::class.java) { store.visitPage(journey, changed, zone, publicCatalog) }
    }

    private fun alertReply(guide: TripGuide, action: String = """["dismiss","mute_kind"]"""): String {
        val item = guide.days[1].stops[1]
        return """{"version":"TRIP-REMINDERS.1","trip_id":"${guide.revision.tripId}","trip_version":${guide.revision.version},"triggers":[{"version":"REMINDER-TRIGGER.1","kind":"booking_release","subject":{"trip_id":"${guide.revision.tripId}","item_id":"${item.id}","key":"tickets"},"day":"$today","dedupe_key":"booking_release:tickets:$today","level":"notify","fire_at":null,"expires_at":"${today}T23:59:59+08:00","proposal":$action}]}"""
    }

    @Test fun remindersReachTheExactStopAndMuteOnlyOnThisAccount() {
        val plan = load()
        val storage = vault()
        val board = TripAlerts(journey, storage)
        fake.reply(alertReply(plan))
        val row = board.load(plan, "zh").single()
        val target = board.target(row)
        assertSame(plan.days[1], target.day)
        assertSame(plan.days[1].stops[1], target.stop)
        assertEquals(setOf(Kind.closed_day), board.setMuted(row.kind, true, row).enabled)
        assertThrows(IllegalArgumentException::class.java) { board.target(row) }
        assertEquals(setOf(Kind.booking_release), vault(Fake().trips()).alertChoices().muted)
        assertTrue(vault(Fake("other").trips()).alertChoices().muted.isEmpty())
        board.setMuted(row.kind, false)
        assertThrows(IllegalArgumentException::class.java) { board.target(row) }
        board.setMuted(row.kind, true)
        fake.reply("""{"version":"TRIP-REMINDERS.1","trip_id":"${plan.revision.tripId}","trip_version":2,"triggers":[]}""")
        assertTrue(board.load(plan, "zh").isEmpty())
        assertTrue(fake.requests.last().path.contains("&kinds=closed_day&version="))
        storage.setMuted(Kind.closed_day, true)
        val calls = fake.requests.size
        assertTrue(board.load(plan, "zh").isEmpty())
        assertEquals(calls, fake.requests.size)
        storage.setMuted(Kind.booking_release, false)
        fake.reply(alertReply(plan))
        val restored = board.load(plan, "zh").single()
        assertTrue(fake.requests.last().path.contains("&kinds=booking_release&version="))
        assertThrows(IllegalArgumentException::class.java) { board.setMuted(row.kind, true, row) }
        board.dismiss(restored)
        assertTrue(TripAlerts(journey, vault()).load(plan, "zh").isEmpty())
        assertTrue(fake.requests.all { it.method == "GET" })
    }

    @Test fun expiredUnadvertisedOrSupersededCardsCannotMuteOrOpen() {
        val plan = load()
        val storage = vault()
        val board = TripAlerts(journey, storage)
        fake.reply(alertReply(plan, "[]"))
        val readOnly = board.load(plan, "en").single()
        assertThrows(IllegalArgumentException::class.java) { board.setMuted(readOnly.kind, true, readOnly) }
        assertThrows(IllegalArgumentException::class.java) { board.dismiss(readOnly) }
        fake.reply(alertReply(plan))
        val card = board.load(plan, "en").single()
        time = card.expires
        assertThrows(IllegalArgumentException::class.java) { board.target(card) }
        assertThrows(IllegalArgumentException::class.java) { board.setMuted(card.kind, true, card) }
        assertTrue(board.load(plan, "en").isEmpty())
        time = time.minusSeconds(60)
        val before = board.load(plan, "en").single()
        val newer = load(snapshot().apply { field("trip").obj().addProperty("version", 3) })
        assertNull(newer.reminderDay(before))
        assertThrows(IllegalArgumentException::class.java) { board.target(before) }
        assertThrows(IllegalArgumentException::class.java) { board.dismiss(before) }
        assertEquals(AlertChoices(), storage.alertChoices())
    }

    @Test fun reminderErrorsInvalidateOldCardsAndNeverResetDamagedChoices() {
        val plan = load()
        val storage = vault()
        val board = TripAlerts(journey, storage)
        fake.reply(alertReply(plan))
        val before = board.load(plan, "en").single()
        fake.reply("{}", 503)
        assertEquals(503, assertThrows(TripFailure::class.java) { board.load(plan, "en") }.status)
        assertThrows(IllegalArgumentException::class.java) { board.target(before) }
        storage.setMuted(Kind.closed_day, true)
        val file = disk.root.listFiles()!!.single()
        file.writeBytes(file.readBytes().apply { this[lastIndex] = (last().toInt() xor 1).toByte() })
        val calls = fake.requests.size
        assertThrows(AEADBadTagException::class.java) { board.load(plan, "zh") }
        assertEquals(calls, fake.requests.size)
    }
}
