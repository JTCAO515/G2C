package cn.go2china.android

import cn.go2china.android.hk.core.*
import cn.go2china.android.hk.tools.*
import cn.go2china.android.hk.tools.Field.*
import cn.go2china.android.shell.AppNavigation
import com.google.gson.JsonParser
import kotlinx.coroutines.runBlocking
import org.junit.Assert.*
import org.junit.Test
import java.io.File

/** Calls the traveller form/decoder and the same dispatcher installed in the probe host. */
class ProbeToolFlowTest {
    private class Session : HkClient {
        override val scope = "tool-test"
        var active = true
        val requests = mutableListOf<HkRequest>()
        override fun isCurrent() = active
        override fun execute(request: HkRequest): HkResponse {
            requests += request
            return probeTool(request)
        }
    }
    private val client = Session()
    private val kit = Toolkit(client, "en", AppNavigation(isProbe = true) { error("No navigation") })
    private fun choices(tool: Tool, essentials: Boolean = false, source: String = "en") =
        ProbeToolSamples.choices(tool, source, false, essentials)

    private fun send(tool: Tool, fields: Map<Field, String>, media: Media? = null, current: Toolkit = kit) =
        runBlocking { current.perform(tool, tool.fields.associateWith { it.default() } + fields, media) }

    private fun Receipt.texts() = requireNotNull(report) { error ?: "missing report" }.cards.joinToString("\n") { it.text }

    @Test fun rideUsesSelectedStopsAndDoesNotBookOrKeepAManualAddress() {
        val found = send(Tool.TaxiSearch, choices(Tool.TaxiSearch).single().fields).report!!.cards
        assertEquals(3, found.size)
        val stops = found.map { RidePoint(it.taxiPoint!!, it.driverAddress!!) }
        kit.selectStop(Pickup, stops[0])
        kit.selectStop(Drop, stops[1])
        kit.farePage(Tool.Estimate, stops)
        assertEquals(stops, kit.path.last().rideChoices)
        fun fare() = send(Tool.Estimate, kit.taxi.mapValues { it.value.coordinates })
        assertTrue("26–32" in fare().texts())
        assertEquals("示例博物馆\n演示路二号南门", kit.taxi[Drop]!!.address)
        kit.selectStop(Drop, stops[2])
        val unavailable = fare()
        assertEquals("supplier_unavailable", unavailable.error)
        assertNull(unavailable.report)
        assertEquals("示例码头\n演示路三号西门", kit.taxi[Drop]!!.address)
        kit.selectStop(Drop, RidePoint("39.920,116.430"))
        assertNull(kit.taxi[Drop]!!.address)
        kit.selectStop(Drop, stops[0])
        assertEquals("invalid_input", fare().error)
        assertEquals(listOf("taxi/search", "taxi/estimate", "taxi/estimate"),
            client.requests.map { it.path.removePrefix("/v1/tools/") })
        client.active = false
        kit.selectStop(Drop, stops[1])
        assertSame(stops[0], kit.taxi[Drop])
    }

    @Test fun nearbySeparatesNormalEmptyUnsupportedAndInvalidCoordinates() {
        val essentials = choices(Tool.Nearby, true)
        assertTrue("示例药房" in send(Tool.Nearby, essentials[0].fields).texts())
        assertTrue("foreign card" in send(Tool.Nearby, essentials[1].fields).texts())
        assertTrue("No matches" in send(Tool.Nearby, essentials[2].fields).texts())
        val regular = choices(Tool.Nearby)
        assertTrue("示例小馆" in send(Tool.Nearby, regular[0].fields).texts())
        assertTrue("No matches" in send(Tool.Nearby, regular[1].fields).texts())
        assertEquals(404, send(Tool.Nearby, regular[0].fields + (Field.System to "WGS-84")).status)
        assertNull(send(Tool.Nearby, regular[0].fields + (Center to "0,0")).report)
        val before = client.requests.size
        assertEquals("invalid_input", send(Tool.Nearby, regular[0].fields + (Center to "+91,0")).error)
        assertEquals(before, client.requests.size)
        assertTrue("东门" in send(Tool.Reverse, choices(Tool.Reverse).single().fields).texts())
    }

    @Test fun metroResultsBelongOnlyToTheSelectedStation() {
        fun search(city: String, station: String) = send(Tool.Metro, mapOf(MetroCity to city, Station to station))
        assertTrue("示例小馆" in search("beijing", "bj047").texts())
        assertTrue("No matches" in search("beijing", "bj042").texts())
        assertEquals(404, search("shanghai", "bj047").status)
        fun map(city: String) = File("src/main/assets/tf105d/metro/$city.json").bufferedReader().use {
            Network(JsonParser.parseReader(it).asJsonObject, false)
        }
        val beijing = map("beijing")
        val shanghai = map("shanghai")
        assertTrue(beijing.route("bj042", "bj015")!!.map { it.line.id }.distinct().size >= 2)
        assertTrue(shanghai.route("sh031", "sh117")!!.map { it.line.id }.distinct().size >= 2)
        assertNull(shanghai.route("bj042", "sh031"))
        val tianjin = map("tianjin")
        assertEquals("刘园", tianjin.stops.getValue("ti001").zh)
        assertEquals("寨上", tianjin.stops.getValue("ti073").zh)
        assertNull(tianjin.route("ti001", "ti073"))
    }

    @Test fun compareAndFlightSamplesRespectModeDayAndPartialResults() {
        val routes = choices(Tool.Transport)
        val both = send(Tool.Transport, routes.first().fields)
        val text = both.texts()
        assertTrue("626.00" in text && "G6101" in text && DEMO_FLIGHT in text)
        val partial = send(Tool.Transport, routes[1].fields)
        assertTrue("G6101" in partial.texts())
        assertEquals(listOf("ok", "unavailable"), partial.report!!.cards.mapNotNull { it.travelStatus })
        assertEquals(listOf("empty", "empty"), send(Tool.Transport, routes[2].fields).report!!.cards.mapNotNull { it.travelStatus })
        assertEquals(404, send(Tool.Transport, routes.first().fields + (Day to today().plusDays(1).toString())).status)
        assertEquals("invalid_input", send(Tool.Transport, routes.first().fields + (End to "beijing")).error)
        assertEquals("invalid_input", send(Tool.Transport, routes.first().fields + (Day to today().plusDays(61).toString())).error)
        val flights = choices(Tool.Flight)
        assertTrue("PEK → SHA" in send(Tool.Flight, flights.first().fields).texts())
        assertTrue("No flights" in send(Tool.Flight, flights.last().fields).texts())
        assertTrue(DEMO_FLIGHT in send(Tool.Airports, choices(Tool.Airports).single().fields).texts())
        assertEquals(404, send(Tool.Flight, mapOf(Field.Number to "AA1234")).status)
        assertTrue(client.requests.all { it.method == "POST" && it.path.startsWith("/v1/tools/") })
    }

    @Test fun bothDirectionsUseTheOriginalTextAndFreshIds() {
        val pairs = listOf("en" to "Hello", "zh" to "谢谢")
        val receipts = pairs.map { (source, text) ->
            val choice = choices(Tool.Translate, source = source).single { it.label == text }
            send(Tool.Translate, choice.fields + (Source to source))
        }
        assertEquals("你好", receipts[0].report!!.cards.single().translation!!.translated)
        assertEquals("Thank you", receipts[1].report!!.cards.single().translation!!.translated)
        assertNotEquals(receipts[0].requestId, receipts[1].requestId)
        assertNull(send(Tool.Translate, mapOf(Source to "en", Words to "unavailable example")).report)
        assertEquals("invalid_input", send(Tool.Translate, mapOf(Source to "en", Words to " ")).error)
    }

    // As in LioMenuOrderRelayTests, use distinct wire sentinels, not camera or decoder evidence.
    private fun image(example: ExampleImage): Media {
        val bytes = byteArrayOf(-1, -40, -1, -32) + ByteArray(64) { example.ordinal.toByte() } + byteArrayOf(-1, -39)
        return example.preview(bytes, null)
    }

    @Test fun photoNeedsBothTheExplicitSampleOriginAndItsExactBytes() {
        val sample = image(ExampleImage.Menu)
        val userCopy = Media(sample.bytes.copyOf(), sample.dimensions)
        val live = Toolkit(client, "zh", AppNavigation { error("no navigation") })
        assertEquals("unsupported_media", send(Tool.Menu, emptyMap(), userCopy).error)
        assertEquals("unsupported_media", send(Tool.Menu, emptyMap(), sample, live).error)
        assertTrue(client.requests.isEmpty())
        val other = image(ExampleImage.English)
        assertEquals(404, send(Tool.Menu, emptyMap(), other).status)
        val changed = sample.bytes.copyOf().apply { this[60] = (this[60].toInt() xor 1).toByte() }
        assertNull(send(Tool.Menu, emptyMap(), Media(changed, sample.dimensions, example = true)).report)
        val result = send(Tool.Menu, emptyMap(), sample)
        assertTrue("Confirm allergies" in result.texts())
        val dishes = result.report!!.cards.mapNotNull { it.dish }
        assertEquals(3, dishes.size)
        assertEquals("60", dishes.mapNotNull { it.unitPrice }.sumOf { it }.toPlainString())
        assertNull(dishes.last().unitPrice)
        assertTrue(result.report.cards.any { it.dish == null && "Unclear" in it.text })
        val wire = JsonParser.parseString(client.requests.last().body!!.decodeToString()).asJsonObject
        assertEquals(setOf("version", "request_id", "media"), wire.keySet())
        assertEquals("MENU.1", wire.text("version"))
    }

    @Test fun photoDirectionAndLayoutCannotBeReplayedAsAnotherSample() {
        val sample = image(ExampleImage.Chinese)
        assertEquals(404, send(Tool.Layout, mapOf(Source to "en"), sample).status)
        val layout = send(Tool.Layout, mapOf(Source to "zh"), sample)
        assertTrue("Metro entrance" in layout.texts())
        assertEquals(2, layout.report!!.cards.size)
        val en = image(ExampleImage.English)
        assertTrue("请左转" in send(Tool.Image, mapOf(Source to "en"), en).texts())
        assertEquals(404, send(Tool.Image, mapOf(Source to "en"), image(ExampleImage.Product)).status)
        client.active = false
        val before = client.requests.size
        assertEquals("session_changed", send(Tool.Image, mapOf(Source to "en"), en).error)
        assertEquals(before, client.requests.size)
    }

    @Test fun menuSpiceCoversZeroToThreeAndUnknownEndToEnd() {
        val sample = image(ExampleImage.MenuSpice)
        val userCopy = Media(sample.bytes.copyOf(), sample.dimensions)
        val live = Toolkit(client, "zh", AppNavigation { error("no navigation") })
        assertEquals("unsupported_media", send(Tool.Menu, emptyMap(), userCopy).error)
        assertEquals("unsupported_media", send(Tool.Menu, emptyMap(), sample, live).error)
        assertTrue(client.requests.isEmpty())
        val changed = sample.bytes.copyOf().apply { this[60] = (this[60].toInt() xor 1).toByte() }
        assertNull(send(Tool.Menu, emptyMap(), Media(changed, sample.dimensions, example = true)).report)

        val result = send(Tool.Menu, emptyMap(), sample)
        assertTrue("Confirm allergies" in result.texts())
        val dishes = result.report!!.cards.mapNotNull { it.dish }
        assertEquals(5, dishes.size)
        assertEquals(listOf(0, 1, 2, 3, null), dishes.map { it.spice })
        assertEquals(
            listOf(
                "Spice: none (0/3)",
                "Spice: mild (1/3)",
                "Spice: medium (2/3)",
                "Spice: hot (3/3)",
                "Spice: unknown",
            ),
            dishes.map { it.spiceLabel(zh = false) },
        )
        assertEquals(
            listOf(
                "辣度：不辣（0/3）",
                "辣度：微辣（1/3）",
                "辣度：中辣（2/3）",
                "辣度：重辣（3/3）",
                "辣度：未知",
            ),
            dishes.map { it.spiceLabel(zh = true) },
        )
        assertTrue(result.report.cards.any { it.dish == null && "Unclear" in it.text })
        val wire = JsonParser.parseString(client.requests.last().body!!.decodeToString()).asJsonObject
        assertEquals(setOf("version", "request_id", "media"), wire.keySet())
        assertEquals("MENU.1", wire.text("version"))
    }

    @Test fun exactMethodAndVersionOnly() {
        val raw = """{"version":"TAXI.1","city":"北京","query":"示例","locale":"en"}"""
        fun post(text: String, path: String = "/v1/tools/taxi/search") =
            probeTool(HkRequest("POST", path, text.encodeToByteArray(), "application/json"))
        assertEquals(200, post(raw).status)
        assertEquals(404, post(raw, "/v2/tools/taxi/search").status)
        assertEquals(404, probeTool(HkRequest("GET", "/v1/tools/taxi/search")).status)
        assertEquals(400, post(raw.replace("TAXI.1", "TAXI.2")).status)
        assertEquals(400, post(raw.replace("{", """{"unexpected":true,""")).status)
        assertEquals(404, post(raw.replace("示例", "unlisted")).status)
    }
}
