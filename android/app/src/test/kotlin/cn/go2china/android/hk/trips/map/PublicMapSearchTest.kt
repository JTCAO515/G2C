package cn.go2china.android.hk.trips.map

import org.junit.Assert.*
import org.junit.Test

class PublicMapSearchTest {
    private val venue = """{"category":"attraction","city":"beijing","name_zh":"恭王府博物馆","name_en":"Prince Kung's Palace Museum"}"""
    private val food = """{"category":"food","city":"beijing","name_zh":"便宜坊烤鸭（鲜鱼口店）","name_en":"Bianyifang Roast Duck (Xianyukou)"}"""
    private val hotel = """{"category":"hotel","city":"beijing","name_zh":"北京华尔道夫酒店","name_en":"Waldorf Astoria Beijing"}"""
    private fun catalog(vararg places: String) = PublicMapSearch.Catalog(
        """{"version":"g2c-places-app.1","places":[${places.joinToString()}]}""".encodeToByteArray()
    )
    private val picks = catalog(venue, food, hotel)
    private val point = TripMapPoint("private-stop-id", "Prince Kung's Palace Museum", 2, "Beijing", "14:30",
        TripMapCoordinate("116.386315", "39.937222", "GCJ-02"), "Private address, room 405")
    private val hk = "cn.go2china.android.sandbox.hk"

    @Test fun outgoingTextUsesOnlyCanonicalCityAndPoiEvenForEnglishDisplay() {
        val query = requireNotNull(picks.find(MapStop(point, 2)))
        assertSame(query, picks.find(MapStop(point.copy(city = "北京", name = "恭王府博物馆"), 2)))
        assertEquals("北京", query.city)
        assertEquals("恭王府博物馆", query.name)
        var launched: String? = null
        assertTrue(query.openConfirmed(hk, false) { launched = it; true })
        assertEquals("geo:0,0?q=%E5%8C%97%E4%BA%AC%20%E6%81%AD%E7%8E%8B%E5%BA%9C%E5%8D%9A%E7%89%A9%E9%A6%86", launched)
        assertEquals("便宜坊烤鸭（鲜鱼口店）", picks.find(MapStop(point.copy(name = "Bianyifang Roast Duck (Xianyukou)"), 1))?.name)
    }

    @Test fun unmatchedPrivateStaleOrAmbiguousLabelsHaveNoExternalSearch() {
        val invalid = listOf(
            point.copy(city = null), point.copy(city = "Shanghai"), point.copy(city = "Beijing, room 405"),
            point.copy(name = "Home"), point.copy(name = "Waldorf Astoria Beijing"),
            point.copy(name = "恭王府博物馆&address=room405"), point.copy(name = "恭王府博物馆\nPrivate note"),
            point.copy(coordinate = null), point.copy(coordinate = point.coordinate!!.copy(crs = "WGS-84")),
        )
        for (p in invalid) assertNull(picks.find(MapStop(p, 2)))
        assertNull(catalog(venue, venue).find(MapStop(point, 2)))
    }

    @Test fun invalidBundleIsRejected() {
        assertThrows(IllegalArgumentException::class.java) { PublicMapSearch.Catalog("""{"version":"unknown","places":[]}""".encodeToByteArray()) }
        assertThrows(IllegalArgumentException::class.java) { catalog("""{"category":"food","city":"beijing"}""") }
    }

    @Test fun probeCannotDispatchEvenWithIncorrectShellFlagAndViceVersa() {
        val query = requireNotNull(picks.find(MapStop(point, 2)))
        for ((packageName, probe) in listOf(hk to true, hk + "probe" to false, hk + "probe" to true, "other" to false)) {
            assertFalse(query.openConfirmed(packageName, probe) { error("Unexpected map launch") })
        }
    }

    @Test fun unavailableHandlerDoesNotRetryOrChangeTheLocalSelection() {
        val stop = MapStop(point, 2)
        val query = requireNotNull(picks.find(stop))
        var attempts = 0
        assertFalse(query.openConfirmed(hk, false) { attempts++; false })
        assertEquals(1, attempts)
        assertSame(query, picks.find(stop))
        assertEquals("Private address, room 405", stop.point.address)
    }
}
