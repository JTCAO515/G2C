package cn.go2china.android.hk.tools

import cn.go2china.android.hk.core.*
import cn.go2china.android.shell.AppNavigation
import com.google.gson.JsonParser
import kotlinx.coroutines.runBlocking
import org.junit.Assert.*
import org.junit.Test
import java.io.File
import java.net.URI
import java.time.LocalDate

class Toolkit105Test {
    private fun resource(name: String) = File("src/main/assets/tf105d/$name.json").bufferedReader().use {
        JsonParser.parseReader(it)
    }

    @Test fun allPublishedMetroMapsResolveEveryEdgeWithoutCoordinates() {
        val cities = resource("cities").asJsonArray
        assertEquals(41, cities.size())
        var count = 0
        for (city in cities) {
            val key = city.asJsonArray[0].asString
            val raw = resource("metro/$key").asJsonObject
            assertTrue(raw.field("stations").asJsonArray.none { it.asJsonObject.has("geo") })
            val map = Network(raw, false)
            assertEquals(key, map.city)
            assertTrue(map.width > 0 && map.height > 0)
            count += map.stops.size
            for (leg in map.legs) {
                assertTrue(leg.from in map.stops && leg.to in map.stops)
                assertTrue(leg.line in map.at(leg.to))
                assertTrue(leg.line in map.at(leg.from))
                assertTrue(leg.line.color.matches(Regex("#[A-Fa-f0-9]{6}")))
            }
            assertTrue(map.stops.values.all { it.x.isFinite() && it.y.isFinite() })
        }
        assertEquals(6564, count)
    }

    @Test fun routeIncludesLoopClosureAndSupportsBilingualSearch() {
        val map = Network(resource("metro/beijing").asJsonObject, true)
        val loop = map.lines.first { it.segments.singleOrNull()?.let { s -> s.first() == s.last() } == true }
        val stops = loop.segments.single()
        val start = stops.first()
        val end = stops[stops.lastIndex - 1]
        assertEquals(1, map.route(start, end)!!.size)
        assertEquals(1, map.route(end, start)!!.size)
        assertNull(map.route(start, "xx999"))
        val origin = map.stops.getValue(start)
        assertTrue(origin in map.find(origin.zh, loop))
        assertTrue(origin in map.find(origin.en.lowercase(), null))
        assertTrue(map.find("天安门", null).isNotEmpty())
    }

    @Test fun offlineGuidesAndExpiry() {
        val rules = resource("sights").asJsonObject
        assertEquals(30, rules.int("review_days", 1..365))
        val sights = rules.rows("rules", 64)
        assertEquals(15, sights.size)
        for (rule in sights) {
            val checked = LocalDate.parse(rule.text("checked_on"))
            assertTrue(freshRule(checked, checked.plusDays(29)))
            assertFalse(freshRule(checked, checked.plusDays(30)))
            assertFalse(freshRule(checked, checked.minusDays(1)))
            val link = URI(rule.block("official_channel").text("url"))
            assertTrue(link.scheme == "https" && link.host != null && link.rawUserInfo == null && link.port == -1)
            for (lang in listOf("zh", "en")) {
                assertTrue(rule.block("name").text(lang).isNotBlank())
                assertTrue(rule.block("limits").field(lang).isJsonArray)
                assertTrue(rule.block("notes").field(lang).isJsonArray)
            }
        }
        val hubs = resource("hubs").asJsonObject
        hubs.expect("status", "approved")
        assertEquals(45, hubs.rows("places", 64).size)
        assertEquals(178, resource("embassies").asJsonObject.field("embassies").asJsonArray.size())
        val cards = resource("phrases").asJsonArray
        assertEquals(29, cards.size())
        assertEquals(4, cards.count { it.asJsonArray[0].asString.startsWith("help-") })
    }

    @Test fun replacingOrRemovingAnImageInvalidatesInFlightDecode() {
        val slot = Selection()
        val slow = slot.replace()
        val latest = slot.replace()
        assertFalse(slot.accepts(slow))
        assertTrue(slot.accepts(latest))
        slot.replace()
        assertFalse(slot.accepts(latest))
        for (dimension in listOf(2048, 2049, 4097, 16384)) {
            val sample = photoSample(dimension, 1200)
            assertTrue((dimension + sample - 1) / sample <= 2048)
        }
        assertThrows(IllegalArgumentException::class.java) { photoSample(0, 1200) }
        assertThrows(IllegalArgumentException::class.java) { photoSample(1200, 16385) }
    }

    @Test fun shopBarcodeNeedsValidParityAndCheckDigit() {
        // Standard EAN-13 example 4006381333931, rendered as alternating dark/light modules.
        val bits = "101" + "0001101" + "0100111" + "0101111" + "0111101" + "0001001" + "0110011" +
            "01010" + "1000010".repeat(3) + "1110100" + "1000010" + "1100110" + "101"
        fun row(text: String) = ("0".repeat(12) + text + "0".repeat(12)).flatMap {
            List(3) { _ -> if (it == '1') 10 else 239 }
        }.toIntArray()
        assertEquals("4006381333931", ShopBarcode.readRow(row(bits)))
        assertEquals("4006381333931", ShopBarcode.readRow(row(bits.reversed())))
        assertNull(ShopBarcode.readRow(row(bits.dropLast(10) + "1110010101")))
        assertNull(ShopBarcode.readRow(IntArray(1024)))
    }

    @Test fun noEstimatedMenuSubtotalForWeightsOrUnknowns() {
        assertEquals("12.50", Dish("菜", "¥12.50/份").unitPrice!!.toPlainString())
        for (text in listOf(null, "18/斤", "18/位", "18/两", "free", "0.0003")) {
            assertNull(Dish("菜", text).unitPrice)
        }
    }

    @Test fun aiPermissionAppliesBeforeDispatchAndNeverChangesUserChoice() {
        val client = object : HkClient {
            override val scope = "synthetic"
            override fun isCurrent() = true
            override fun execute(request: HkRequest): HkResponse = error("Unauthorized dispatch")
        }
        val nav = AppNavigation { error("No automatic navigation") }
        val kit = Toolkit(client, "en", nav)
        assertTrue(kit.allowed(Tool.Currency))
        for (tool in listOf(Tool.Translate, Tool.Speech, Tool.Image, Tool.Layout, Tool.Speak, Tool.Menu, Tool.Roadbook,
            Tool.Hotel, Tool.Metro, Tool.TaxiSearch)) assertFalse(kit.allowed(tool))
        val result = runBlocking { kit.perform(Tool.Translate, mapOf(Field.Source to "en", Field.Words to "Hello"), null) }
        assertEquals("ai_disabled", result.error)
        assertFalse(nav.canSendToLio)
        assertTrue(Toolkit(client, "zh", nav).allowed(Tool.Metro))
    }
}
