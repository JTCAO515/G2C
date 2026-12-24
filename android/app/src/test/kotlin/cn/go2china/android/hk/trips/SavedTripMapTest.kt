package cn.go2china.android.hk.trips

import cn.go2china.android.hk.core.HkSessionLost
import cn.go2china.android.hk.trips.map.MapNavigationHandoff
import cn.go2china.android.hk.trips.map.MapNavigationResult
import cn.go2china.android.hk.trips.map.MapStop
import cn.go2china.android.journey.*
import com.google.gson.JsonObject
import org.junit.Assert.*
import org.junit.Test
import java.io.IOException
import java.time.LocalDate

class SavedTripMapTest {
    private val fake = Fake()
    private val api = fake.trips()
    private val sample = response(javaClass.getResourceAsStream("/journey.json")!!.use { it.readBytes() })
    private val today = LocalDate.parse("2026-12-23")

    private fun structuredTrip(
        tripId: String = "saved-trip-1",
        version: Long = 5,
        contentVersion: String = "structured.4",
        edit: (JsonObject) -> Unit = {},
    ): Pair<JsonObject, SavedTrip> {
        val trip = sample.field("current").obj().field("trip").obj().deepCopy()
        trip.addProperty("trip_id", tripId)
        trip.addProperty("version", version)
        val content = trip.field("content").obj()
        content.addProperty("content_version", contentVersion)
        content.add("calendar", data("state" to "dated".json(), "start_date" to today.toString().json()))
        content.list("days").forEachIndexed { i, day -> day.addProperty("date", today.plusDays(i.toLong()).toString()) }
        val item = content.list("items")[3]
        item.add("place", data(
            "name_zh" to "北海公园".json(), "name_en" to "Beihai Park".json(), "state" to "matched".json(),
            "amap_id" to "B000A7BD6C".json(), "coordinate_role" to "entrance".json(), "address" to "示例私有街9号".json(),
            "source" to data(
                "provider" to "amap".json(), "kind" to "place".json(),
                "reference" to "test".json(), "sha256" to "f".repeat(64).json(),
            ),
            "coordinate" to data(
                "longitude" to "116.3885".json(), "latitude" to "39.9255".json(),
                "raw" to "116.3885,39.9255".json(), "crs" to "GCJ-02".json(),
            ),
        ))
        edit(content)
        val sha = response(content.bytes()).bytes().sha()
        trip.addProperty("content_sha256", sha)
        val edition = when (contentVersion) {
            "structured.1", "structured.2" -> Edition.Planning
            "structured.3" -> Edition.Calendar
            else -> Edition.Rich
        }
        val row = SavedTrip(api, Revision(tripId, version, sha), edition, content.text("title"), contentVersion)
        return trip to row
    }

    private fun replyDetail(trip: JsonObject, edition: Edition) =
        """{"version":"${edition.contract}","trip":$trip}"""

    @Test fun detailProjectsStructured4GuideWithVerifiedGcj02CoordinatesAndStrictHash() {
        val (trip, row) = structuredTrip()
        fake.reply(replyDetail(trip, row.edition))
        val detail = api.detail(row)!!
        assertEquals(row.revision, detail.revision)
        assertNotNull(detail.guide)
        assertSame(api, detail.guide!!.owner)
        assertTrue(detail.hasMappedStops(true))
        assertTrue(detail.hasMappedStops(false))

        val zhPoints = detail.guide!!.mapPoints(true)
        val mapped = zhPoints.single { it.coordinate != null }
        assertEquals("北海公园", mapped.name)
        assertEquals("GCJ-02", mapped.coordinate!!.crs)
        assertEquals("116.3885", mapped.coordinate!!.longitude)
        assertEquals("39.9255", mapped.coordinate!!.latitude)

        val enMapped = detail.guide!!.mapPoints(false).single { it.coordinate != null }
        assertEquals("Beihai Park", enMapped.name)
        assertEquals(detail.items.size, zhPoints.size)
        assertEquals(detail.labels.size, zhPoints.size)

        // Strict sha256 verification still fails closed on tampered content.
        val tampered = trip.deepCopy().apply {
            field("content").obj().list("items")[0].addProperty("text", "Tampered")
        }
        fake.reply(replyDetail(tampered, row.edition))
        assertThrows(IllegalArgumentException::class.java) { api.detail(row) }

        // Foreign Trips owner still fails closed.
        assertThrows(IllegalArgumentException::class.java) { Fake("other").trips().detail(row) }
        assertTrue(fake.requests.all { it.method == "GET" && it.path == "/v7/trip-structured?trip_id=${row.revision.tripId}" })
    }

    @Test fun detailSupportsStructured3WithoutPinsAndKeepsStructured2GuideNull() {
        val (trip2, row2) = structuredTrip(contentVersion = "structured.2") { content ->
            content.remove("lodging")
            content.remove("legs")
        }
        fake.reply(replyDetail(trip2, Edition.Planning))
        val detail2 = api.detail(row2)!!
        assertNull(detail2.guide)
        assertFalse(detail2.hasMappedStops(true))
        assertTrue(detail2.items.isNotEmpty())
        assertTrue(detail2.labels.isNotEmpty())

        val (trip3, row3) = structuredTrip(contentVersion = "structured.3") { content ->
            content.remove("lodging")
            content.remove("legs")
            content.list("days").forEach { it.remove("theme"); it.remove("area") }
            content.list("items").forEach { item ->
                listOf("kind", "place", "tip", "note", "reason_refs").forEach(item::remove)
            }
        }
        fake.reply(replyDetail(trip3, Edition.Calendar))
        val detail3 = api.detail(row3)!!
        assertNotNull(detail3.guide)
        assertEquals("structured.3", detail3.guide!!.format)
        assertTrue(detail3.guide!!.mapPoints(true).all { it.coordinate == null })
        assertFalse(detail3.hasMappedStops(true))
    }

    @Test fun detailFallsBackToNullGuideForIncompatibleStructured4WithoutSwallowingSystemErrors() {
        // Missing required guideFrom extension fields (calendar, days, lodging)
        val minimalContent = """{"content_version":"structured.4","items":[{"id":"i1","text":"Park"}],"title":"Minimal"}"""
        val minimalSha = minimalContent.encodeToByteArray().sha()
        val minimalRow = SavedTrip(api, Revision("minimal-trip", 1, minimalSha), Edition.Rich, "Minimal", "structured.4")
        fake.reply("""{"version":"${Edition.Rich.contract}","trip":{"trip_id":"minimal-trip","version":1,"content_sha256":"$minimalSha","content":$minimalContent}}""")
        val minimalDetail = api.detail(minimalRow)!!
        assertEquals(listOf("Park"), minimalDetail.items)
        assertEquals(mapOf("i1" to "Park"), minimalDetail.labels)
        assertNull(minimalDetail.guide)
        assertFalse(minimalDetail.hasMappedStops(true))

        // Invalid date string triggers DateTimeException inside guideFrom -> graceful null guide
        val (badDateTrip, badDateRow) = structuredTrip(tripId = "bad-date") { content ->
            content.field("calendar").obj().addProperty("start_date", "2026-99-99")
        }
        fake.reply(replyDetail(badDateTrip, Edition.Rich))
        val badDateDetail = api.detail(badDateRow)!!
        assertNull(badDateDetail.guide)
        assertEquals(badDateTrip.field("content").obj().itemLabels(), badDateDetail.items)

        // Unsupported CRS (WGS84) inside structured.4 place -> graceful null guide
        val (wgsTrip, wgsRow) = structuredTrip(tripId = "wgs-trip") { content ->
            content.list("items")[3].field("place").obj().field("coordinate").obj().addProperty("crs", "WGS84")
        }
        fake.reply(replyDetail(wgsTrip, Edition.Rich))
        val wgsDetail = api.detail(wgsRow)!!
        assertNull(wgsDetail.guide)
        assertTrue(wgsDetail.items.isNotEmpty())

        // IOException and HkSessionLost must propagate, never be swallowed.
        fake.handler = { throw IOException("offline") }
        assertThrows(IOException::class.java) { api.detail(minimalRow) }
        fake.active = false
        assertThrows(HkSessionLost::class.java) { api.detail(minimalRow) }
    }

    @Test fun savedMapGuideIsReadOnlySessionGatedAndPreservesNavigationHandoffSecurity() {
        val journey = Journey(api)
        fake.reply(sample.field("current").obj().toString())
        assertEquals(Outcome.Loaded, journey.refresh())
        val activeGuide = journey.guide!!
        val activeRevision = journey.view!!.trip!!.revision

        val (savedTripJson, savedRow) = structuredTrip(tripId = "other-saved-trip", version = 9)
        fake.reply(replyDetail(savedTripJson, Edition.Rich))
        val savedDetail = api.detail(savedRow)!!
        val savedGuide = savedDetail.guide!!
        val requestCountAfterRead = fake.requests.size

        // Resolve saved map inside Library: returns saved guide with day = null, never alters active Journey.
        val resolved = resolveActiveTripMap(
            api = api,
            isSessionCurrent = fake.isCurrent(),
            page = TripPage.Library,
            hasReview = false,
            unresolved = false,
            mapShown = false,
            mapDay = 2,
            activeGuide = activeGuide,
            savedMapGuide = savedGuide,
        )
        assertNotNull(resolved)
        assertSame(savedGuide, resolved!!.guide)
        assertNull(resolved.day)
        assertTrue(resolved.fromSaved)
        assertSame(activeGuide, journey.guide)
        assertEquals(activeRevision, journey.view!!.trip!!.revision)
        assertEquals(requestCountAfterRead, fake.requests.size)
        assertTrue(fake.requests.all { it.method == "GET" })

        // Verify external navigation handoff safety on the saved trip's mapped stop.
        val mappedPoint = savedGuide.mapPoints(true).single { it.coordinate != null }
        val target = MapNavigationHandoff.buildTarget(MapStop(mappedPoint, 1))!!
        assertTrue(target.geoUri.startsWith("geo:39.925500,116.388500?q=39.925500,116.388500("))
        assertFalse(target.geoUri.contains("示例私有街9号"))
        assertFalse(target.geoUri.contains(mappedPoint.id))
        assertEquals(
            MapNavigationResult.ConfirmationRequired,
            MapNavigationHandoff.dispatch(target, false, MapNavigationHandoff.HK_PACKAGE, false, true) { true },
        )
        assertEquals(
            MapNavigationResult.BlockedInProbe,
            MapNavigationHandoff.dispatch(target, true, MapNavigationHandoff.HK_PACKAGE, true, true) { true },
        )
        assertEquals(
            MapNavigationResult.BlockedPackageOrSession,
            MapNavigationHandoff.dispatch(target, true, MapNavigationHandoff.HK_PACKAGE, false, false) { true },
        )
        assertEquals(
            MapNavigationResult.Launched,
            MapNavigationHandoff.dispatch(target, true, MapNavigationHandoff.HK_PACKAGE, false, true) { true },
        )

        // Session logout, foreign owner, wrong page, review/unresolved all block savedMapGuide.
        assertNull(resolveActiveTripMap(api, false, TripPage.Library, false, false, false, null, activeGuide, savedGuide))
        val otherApi = Fake("other").trips()
        assertNull(resolveActiveTripMap(otherApi, true, TripPage.Library, false, false, false, null, null, savedGuide))
        for (page in listOf(TripPage.Home, TripPage.Manage, TripPage.Book, TripPage.Alerts)) {
            assertNull(resolveActiveTripMap(api, true, page, false, false, false, null, activeGuide, savedGuide))
        }
        assertNull(resolveActiveTripMap(api, true, TripPage.Library, true, false, false, null, activeGuide, savedGuide))
        assertNull(resolveActiveTripMap(api, true, TripPage.Library, false, true, false, null, activeGuide, savedGuide))

        // Main map and saved map are strictly mutually exclusive.
        val mainResolved = resolveActiveTripMap(api, true, TripPage.Library, false, false, true, 2, activeGuide, savedGuide)
        assertNotNull(mainResolved)
        assertSame(activeGuide, mainResolved!!.guide)
        assertEquals(2, mainResolved.day)
        assertFalse(mainResolved.fromSaved)
        assertNull(resolveActiveTripMap(otherApi, true, TripPage.Home, false, false, true, 2, activeGuide, savedGuide))
    }
}
