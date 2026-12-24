package cn.go2china.android.hk.tools

import cn.go2china.android.hk.core.HkClient
import cn.go2china.android.hk.core.HkRequest
import cn.go2china.android.hk.core.HkResponse
import cn.go2china.android.hk.tools.Field.City
import cn.go2china.android.hk.tools.Field.Place
import cn.go2china.android.hk.trips.map.MapNavigationHandoff
import cn.go2china.android.hk.trips.map.MapNavigationResult
import cn.go2china.android.hk.trips.map.MapRange
import cn.go2china.android.hk.trips.map.TripMap
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test
import java.net.URLDecoder
import java.nio.charset.StandardCharsets

class ToolPlaceMapTest {
    private val trace = "00000000-0000-4000-8000-000000000011"
    private val streetAddress = "景山前街4号院测试地址"
    private val englishAddress = "4 Jingshanqian St Example"

    private fun parseTaxiSearchCard(language: String, cityInput: String = "beijing"): Card {
        val body = """{"version":"TAXI.1","items":[{"id":"B000A8UIN8","name_zh":"故宫博物院","name_en":"Palace Museum","lat":39.916527,"lng":116.397128,"coordinate_system":"GCJ-02","address_zh":"$streetAddress","address_en":"$englishAddress","city":"北京市"}]}"""
        val client = object : HkClient {
            override val scope = "synthetic"
            override fun isCurrent() = true
            override fun execute(request: HkRequest) = HkResponse(
                200,
                body.encodeToByteArray(),
                mapOf("Content-Type" to "application/json", "X-Request-ID" to trace),
            )
        }
        val form = Form(Tool.TaxiSearch, language, mapOf(City to cityInput, Place to "故宫博物院"))
        val receipt = ToolCall.prepare(client, form).execute()
        assertNull(receipt.error)
        return receipt.report!!.cards.single()
    }

    @Test
    fun taxiSearchCardMapsVerifiedGcj02WithoutSwappingLatLonOrLeakingAddress() {
        for (language in listOf("zh", "en")) {
            val card = parseTaxiSearchCard(language)
            assertEquals("39.916527,116.397128", card.taxiPoint)
            assertEquals("故宫博物院", card.mapPlaceName)
            assertEquals("北京", card.mapCity)

            val point = card.toVerifiedTripMapPoint(0)
            assertNotNull(point)
            point!!
            assertEquals("tool-poi-0", point.id)
            assertEquals("故宫博物院", point.name)
            assertEquals(1, point.day)
            assertEquals("北京", point.city)
            assertNull(point.address)
            assertFalse(point.name.contains(streetAddress))
            assertFalse(point.name.contains(englishAddress))

            val coordinate = point.coordinate!!
            assertEquals("GCJ-02", coordinate.crs)
            assertEquals("39.916527", coordinate.latitude)
            assertEquals("116.397128", coordinate.longitude)
            val position = coordinate.position!!
            assertEquals(39.916527, position.lat, 0.0)
            assertEquals(116.397128, position.lon, 0.0)
        }
    }

    @Test
    fun malformedOutOfRangeOrUnnamedCardsFailClosedWithoutFabricatingCoordinates() {
        assertNull(Card(text = "故宫博物院", taxiPoint = null, mapPlaceName = "故宫博物院", mapCity = "北京").toVerifiedTripMapPoint(0))

        val invalidPoints = listOf(
            "",
            "39.916527",
            "39.916527,116.397128,0",
            "abc,116.397128",
            "39.916527,xyz",
            "NaN,116.397128",
            "39.916527,NaN",
            "Infinity,116.397128",
            "-Infinity,116.397128",
            "39.916527d,116.397128",
            "1e1,116.397128",
            "95.0,116.397128",
            "-90.000001,116.397128",
            "39.916527,180.000001",
            "39.916527,-181.0",
        )
        for (bad in invalidPoints) {
            assertNull(
                "Expected null for taxiPoint=$bad",
                Card(text = "故宫博物院", taxiPoint = bad, mapPlaceName = "故宫博物院", mapCity = "北京").toVerifiedTripMapPoint(1),
            )
        }

        // Empty or whitespace-only name must fail closed even when coordinates are valid.
        assertNull(Card(text = "故宫博物院", taxiPoint = "39.916527,116.397128", mapPlaceName = "", mapCity = "北京").toVerifiedTripMapPoint(2))
        assertNull(Card(text = "故宫博物院", taxiPoint = "39.916527,116.397128", mapPlaceName = "   ", mapCity = "北京").toVerifiedTripMapPoint(2))
        assertNull(Card(text = "   \nGCJ-02 · 39.916527,116.397128", taxiPoint = "39.916527,116.397128").toVerifiedTripMapPoint(2))

        // Valid coordinates with whitespace around the comma remain parseable and preserve exact order.
        val trimmed = Card(text = "故宫博物院", taxiPoint = " 39.916527 , 116.397128 ", mapPlaceName = "故宫博物院", mapCity = " 北京 ")
            .toVerifiedTripMapPoint(3)!!
        assertEquals("tool-poi-3", trimmed.id)
        assertEquals("北京", trimmed.city)
        assertEquals(39.916527, trimmed.coordinate!!.position!!.lat, 0.0)
        assertEquals(116.397128, trimmed.coordinate!!.position!!.lon, 0.0)
    }

    @Test
    fun verifiedPointBuildsSafeGeoUriAndPreservesAllNavigationHandoffGates() {
        val point = parseTaxiSearchCard("zh").toVerifiedTripMapPoint(0)!!
        val map = TripMap(listOf(point))
        val stop = map.inRange(MapRange.Day(1)).single()
        val target = MapNavigationHandoff.buildTarget(stop)
        assertNotNull(target)
        target!!
        assertEquals("GCJ-02", target.crs)
        assertEquals(39.916527, target.latitude, 0.0)
        assertEquals(116.397128, target.longitude, 0.0)
        assertEquals(
            "geo:39.916527,116.397128?q=39.916527,116.397128(故宫博物院)",
            target.geoUri,
        )
        assertFalse(target.geoUri.contains('%'))
        assertTrue(MapNavigationHandoff.isSafeGeoUri(target.geoUri))

        val decodedUri = URLDecoder.decode(target.geoUri, StandardCharsets.UTF_8.name())
        assertTrue(decodedUri.contains("故宫博物院"))
        assertFalse(decodedUri.contains(streetAddress))
        assertFalse(decodedUri.contains(englishAddress))
        assertFalse(decodedUri.contains(point.id))

        val launched = mutableListOf<String>()
        assertEquals(
            MapNavigationResult.ConfirmationRequired,
            MapNavigationHandoff.dispatch(target, false, MapNavigationHandoff.HK_PACKAGE, false, true) {
                launched += it
                true
            },
        )
        assertEquals(
            MapNavigationResult.BlockedInProbe,
            MapNavigationHandoff.dispatch(target, true, MapNavigationHandoff.HK_PACKAGE, true, true) {
                launched += it
                true
            },
        )
        assertEquals(
            MapNavigationResult.BlockedPackageOrSession,
            MapNavigationHandoff.dispatch(target, true, "cn.go2china.android.sandbox.hkprobe", false, true) {
                launched += it
                true
            },
        )
        assertEquals(
            MapNavigationResult.BlockedPackageOrSession,
            MapNavigationHandoff.dispatch(target, true, MapNavigationHandoff.HK_PACKAGE, false, false) {
                launched += it
                true
            },
        )
        assertTrue(launched.isEmpty())

        assertEquals(
            MapNavigationResult.Launched,
            MapNavigationHandoff.dispatch(target, true, MapNavigationHandoff.HK_PACKAGE, false, true) {
                launched += it
                true
            },
        )
        assertEquals(listOf(target.geoUri), launched)
    }
}
