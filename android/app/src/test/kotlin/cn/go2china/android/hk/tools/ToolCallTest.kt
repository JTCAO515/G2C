package cn.go2china.android.hk.tools

import cn.go2china.android.hk.core.*
import cn.go2china.android.hk.tools.Field.*
import com.google.gson.JsonObject
import com.google.gson.JsonParser
import org.junit.Assert.*
import org.junit.Test
import java.io.IOException
import java.nio.ByteBuffer
import java.nio.ByteOrder
import java.util.UUID

class ToolCallTest {
    private val trace = "00000000-0000-4000-8000-000000000001"
    private val rates = """{"version":"CURRENCY.1","source":"ECB","base":"EUR","date":"2024-01-02","rates":{"EUR":"1","USD":"1.25","CNY":"8.00"}}"""
    private val calls = mutableListOf<HkRequest>()
    private var current = true
    private fun reply(text: String, status: Int = 200, mime: String = "application/json") =
        HkResponse(status, text.encodeToByteArray(), mapOf("content-type" to mime, "X-Request-ID" to trace))

    private var send: () -> HkResponse = { reply(rates) }
    private val client = object : HkClient {
        override val scope = "synthetic"
        override fun isCurrent() = current
        override fun execute(request: HkRequest): HkResponse {
            calls += request
            return send()
        }
    }

    private fun form(tool: Tool, vararg values: Pair<Field, String>, media: ByteArray? = null) =
        Form(tool, "en", tool.fields.associateWith { it.default() } + values.toMap(), media, 100 to 100)

    private fun call(tool: Tool, vararg values: Pair<Field, String>) = ToolCall.prepare(client, form(tool, *values))
    private fun body(): JsonObject = JsonParser.parseString(calls.last().body!!.decodeToString()).asJsonObject
    private fun run(input: Form, path: String, data: String, version: String, id: Boolean = true): Report {
        send = { reply(data) }
        val result = ToolCall.prepare(client, input).execute()
        assertEquals("POST", calls.last().method)
        assertEquals("/v1/tools/$path", calls.last().path)
        assertEquals(HkAuth.Session, calls.last().auth)
        assertEquals("application/json", calls.last().contentType)
        assertEquals(mapOf("Accept" to "application/json"), calls.last().headers)
        assertEquals(version, body().text("version"))
        assertEquals(trace, result.trace)
        assertEquals(id, body().has("request_id"))
        if (id) assertEquals(result.requestId, UUID.fromString(body().text("request_id")).toString())
        assertNull(result.error)
        return result.report!!
    }

    @Test fun currencyIsLocalAndExact() {
        val result = run(form(Tool.Currency), "currency/rates", rates, "CURRENCY.1", false)
        assertEquals(setOf("version"), body().keySet())
        assertTrue("640.00 CNY" in result.cards.single().text)
        val half = run(form(Tool.Currency, Amount to "1.005", From to "EUR"), "currency/rates",
            rates.replace("8.00", "1"), "CURRENCY.1", false)
        assertTrue("1.01 CNY" in half.cards.single().text)
        for (amount in listOf("1e3", "0", "-1", "NaN", "1000000000000", "0.0000001"))
            assertThrows(IllegalArgumentException::class.java) { call(Tool.Currency, Amount to amount) }
        assertEquals(2, calls.size)
    }

    @Test fun noUnknownOrDuplicateSuccess() {
        for (text in listOf(rates.replace("8.00", "0"), rates.replace("\"1.25\"", "1.25"),
                rates.replace("CURRENCY.1", "CURRENCY.2"), rates.replace("\"USD\"", "\"USD\":\"9\",\"USD\""),
                rates.replace("2024", "9999"), rates + "{}", "{", "[]")) {
            send = { reply(text) }
            assertEquals("invalid_response", call(Tool.Currency).execute().error)
        }
        send = { HkResponse(200, rates.encodeToByteArray(), mapOf("Content-Type" to "application/json")) }
        assertEquals("invalid_response", call(Tool.Currency).execute().error)
        send = { reply("""{"error":"invalid_request"}""", 503) }
        assertEquals("unknown", call(Tool.Currency).execute().error)
        send = { reply(rates, mime = "text/event-stream") }
        assertEquals("invalid_response", call(Tool.Currency).execute().error)
        send = { reply("""{"error":"untrusted text"}""", 502) }
        assertEquals("unknown", call(Tool.Currency).execute().error)
    }

    @Test fun noRetryOrSessionTransfer() {
        val single = call(Tool.Translate, Words to "你好")
        send = { throw IOException() }
        assertEquals("unknown", single.execute().error)
        assertEquals("already_sent", single.execute().error)
        assertEquals(1, calls.size)
        val next = call(Tool.Translate, Words to "你好")
        assertNotEquals(single.requestId, next.requestId)
        send = { current = false; reply(rates) }
        val late = call(Tool.Currency).execute()
        assertNull(late.report)
        assertNull(late.trace)
        assertEquals("session_changed", late.error)
        assertEquals("session_changed", next.execute().error)
        assertEquals(2, calls.size)
    }

    @Test fun denialReplayAndUsage() {
        val errors = mapOf(401 to "sign_in_required", 403 to "not_enabled", 409 to "request_already_used",
            429 to "quota_exceeded", 504 to "supplier_timeout")
        for ((status, code) in errors) {
            send = { reply("""{"error":"$code"}""", status) }
            val request = call(Tool.Translate, Words to "你好")
            val received = request.execute()
            assertEquals(code, received.error)
            assertEquals(status, received.status)
            assertEquals(request.requestId, received.requestId)
            assertNull(received.report)
        }
        assertEquals(errors.size, calls.size)
    }

    @Test fun weatherChecksKindAndCredits() {
        val data = """{"version":"WEATHER.1","source":"QWeather","source_url":"https://www.qweather.com/","kind":"current","attributions":["QWeather"],"items":[{"at":"2026-01-01T08:00:00+08:00","condition":"Sunny","temperature_c":0}]}"""
        val report = run(form(Tool.Weather), "weather", data, "WEATHER.1", false)
        assertFalse(body().has("lat"))
        assertTrue("Sunny" in report.cards.last().text)
        assertEquals("invalid_response", call(Tool.Weather, Forecast to "alerts").execute().error)
        send = { reply(data.replace("[\"QWeather\"]", "[]")) }
        assertEquals("invalid_response", call(Tool.Weather).execute().error)
    }

    private val center = Center to "39.900478,116.41196"
    private val poi = """"id":"B1","name_zh":"公园","lat":39.9,"lng":116.4,"coordinate_system":"GCJ-02","address_zh":"街道""""
    @Test fun nearbyVersionsAndCoarseCoordinates() {
        val data = """{"version":"NEARBY.1","source":"Gaode","items":[{$poi,"type_code":"050000","distance_m":100}]}"""
        run(form(Tool.Nearby, center), "nearby/search", data, "NEARBY.1")
        assertEquals(116.412, body().block("center").coord("lng", 180), 0.0)
        run(form(Tool.Nearby, center, Category to "atm"), "nearby/search", data.replace(".1\"", ".2\""), "NEARBY.2")
        run(form(Tool.Reverse, center), "nearby/reverse",
            """{"version":"NEARBY.1","source":"Gaode","address_zh":"公园"}""", "NEARBY.1")
        assertThrows(IllegalArgumentException::class.java) { call(Tool.Reverse, Center to "90.00001,116") }
        val metro = form(Tool.Metro, MetroCity to "guangzhou", Station to "gz012")
        run(metro, "metro/nearby", """{"version":"METRO-NEARBY.1","city_id":"guangzhou","station_id":"gz012","source":"Gaode","radius_m":800,"items":[]}""", "METRO-NEARBY.1")
        assertFalse(body().has("center"))
        assertEquals("invalid_response", call(Tool.Metro, MetroCity to "guangzhou", Station to "gz011").execute().error)
    }

    private val points = arrayOf(Pickup to "39.9,116.4", Drop to "40.1,116.32")
    @Test fun taxiValidatesBothStopsAndAmounts() {
        val place = run(form(Tool.TaxiSearch, City to "北京", Place to "公园"), "taxi/search",
            """{"version":"TAXI.1","items":[{$poi,"city":"北京市"}]}""", "TAXI.1", false)
        assertEquals("39.900000,116.400000", place.cards.single().taxiPoint)
        val quote = """{"version":"TAXI.1","observed_at":"2026-01-01T08:00:00+08:00","vehicles":[{"category":"abc","name":"Taxi","currency":"CNY","price_display":"26-30"}]}"""
        run(form(Tool.Estimate, *points), "taxi/estimate", quote, "TAXI.1", false)
        send = { reply(quote.replace("CNY", "USD")) }
        assertEquals("invalid_response", call(Tool.Estimate, *points).execute().error)
        val url = "https://v.didi.cn/XvYQEWe?dlng=116.32&slat=39.9&slng=116.4&dlat=40.1"
        val link = """{"version":"TAXI.1","link_type":"https","url":"$url"}"""
        val result = run(form(Tool.TaxiLink, *points), "taxi/link", link, "TAXI.1", false)
        assertEquals(url, result.cards.single().link!!.url)
        for (bad in listOf(url.replace("40.1", "40.2"), url.replace(".cn/", ".cn.evil/"), "$url&dlng=116.32", "$url#bad")) {
            send = { reply(link.replace(url, bad)) }
            assertEquals("invalid_response", call(Tool.TaxiLink, *points).execute().error)
        }
    }

    @Test fun hotelHandoffIsExactAndNeverExecutedByClient() {
        val activeHost = cn.go2china.android.BuildConfig.G2C_API_HOST.ifBlank { "api-beta.go2china.space" }
        val url = "https://$activeHost/v1/tools/hotel/out/abcdefghijklmnopqrstuv"
        val data = """{"version":"HOTEL.2","source":"Gaode","affiliate_links":false,"applied_filters":["near"],"unapplied_filters":["price","check_in","check_out","guests"],"items":[{$poi,"foreign_guests":"unknown","booking_url":"$url","price_cny":{"min":500,"max":500},"price_kind":"reference"}]}"""
        val report = run(form(Tool.Hotel, City to "北京"), "hotel/search", data, "HOTEL.2")
        assertEquals(url, report.cards.last().link!!.url)
        assertTrue("Reference" in report.cards.last().text)
        assertEquals(1, calls.size)
        for (bad in listOf("$url?target=bad", url.dropLast(1), url.replace("space", "space@evil.invalid"))) {
            send = { reply(data.replace(url, bad)) }
            assertEquals("invalid_response", call(Tool.Hotel, City to "北京").execute().error)
        }
        assertTrue(isValidHotelOutUrl("https://api.go2china.space/v1/tools/hotel/out/abcdefghijklmnopqrstuv", "api.go2china.space"))
        assertTrue(isValidHotelOutUrl("https://api-beta.go2china.space/v1/tools/hotel/out/abcdefghijklmnopqrstuv", "api-beta.go2china.space"))
        assertFalse(isValidHotelOutUrl("https://api-beta.go2china.space/v1/tools/hotel/out/abcdefghijklmnopqrstuv", "api.go2china.space"))
        assertFalse(isValidHotelOutUrl("https://api-beta.go2china.space/v1/tools/hotel/out/abcdefghijklmnopqrstuv", ""))
        assertFalse(isValidHotelOutUrl("https://api-beta.go2china.space/v1/tools/hotel/out/abcdefghijklmnopqrstuv", "   "))
        assertFalse(isValidHotelOutUrl("https://-bad.go2china.space/v1/tools/hotel/out/abcdefghijklmnopqrstuv", "-bad.go2china.space"))
        assertFalse(isValidHotelOutUrl("https://bad-.go2china.space/v1/tools/hotel/out/abcdefghijklmnopqrstuv", "bad-.go2china.space"))
        assertFalse(isValidHotelOutUrl("https://evil.example.com/v1/tools/hotel/out/abcdefghijklmnopqrstuv", "evil.example.com"))
        assertThrows(IllegalArgumentException::class.java) { call(Tool.Hotel, City to "北京", Guests to "11") }
    }

    @Test fun roadbookUsesOnlyPublicPlaceAndPreservesLimited() {
        val result = run(form(Tool.Roadbook, City to "北京", Place to "公园"), "roadbook/places",
            """{"version":"ROADBOOK.1","places":[{"id":"stop","status":"limited"}]}""", "ROADBOOK.1")
        assertTrue("limit" in result.cards.first().text)
        assertEquals(setOf("id", "city", "name_zh"), body().rows("places", 1).single().keySet())
        assertThrows(IllegalArgumentException::class.java) { call(Tool.Roadbook, City to "北京", Place to "电话12345678") }
    }

    @Test fun transportKeepsPartialFailureAndMinorUnits() {
        val data = """{"version":"TRANSPORT.1","date":"${today()}","depart_period":"morning","origin":{"id":"beijing"},"destination":{"id":"shanghai"},
            "rail":{"status":"ok","source":"AMap","items":[{"number":"G2","depart_time":"08:00","arrive_time":"12:28","duration_min":268,
            "depart_station":{"name_zh":"北京南站"},"arrive_station":{"name_zh":"上海虹桥站"},"next_day":false,"availability":null,
            "seats":[{"class_zh":"二等座","class_en":"Second class","price_cny_minor":62601}]}]},
            "flight":{"status":"quota_exceeded","source":"VariFlight","items":[]},
            "links":[{"mode":"rail","provider":"12306","url":"https://www.12306.cn/en/index.html"}]}"""
        val input = form(Tool.Transport, Modes to "both")
        val report = run(input, "transport/search", data, "TRANSPORT.1", false)
        assertFalse(body().has("depart_period"))
        assertTrue(report.cards.any { "626.01" in it.text })
        assertTrue(report.cards.any { "quota_exceeded" in it.text })
        for (bad in listOf(data.replace("62601", "626.01"), data.replace("12306.cn", "12306.cn.evil"), data.replace("morning", "midday"))) {
            send = { reply(bad) }
            assertEquals("invalid_response", ToolCall.prepare(client, input).execute().error)
        }
    }

    @Test fun flightModesDoNotGuessMissingStatus() {
        val data = """{"version":"FLIGHTS.1","source":"VariFlight","date":"${today()}","more":false,"items":[{"flight_number":"MU5102","departure":"SHA","arrival":"PEK"}]}"""
        val result = run(form(Tool.Flight, Field.Number to "MU5102"), "flights", data, "FLIGHTS.1", false)
        assertTrue("N/A" in result.cards.last().text)
        assertFalse(body().has("departure"))
        run(form(Tool.Airports, Departure to "SHA", Arrival to "PEK"), "flights", data, "FLIGHTS.1", false)
        assertFalse(body().has("flight_number"))
        assertEquals("invalid_response", call(Tool.Flight, Field.Number to "CA1234").execute().error)
    }

    private fun wav(rate: Int) = ByteBuffer.allocate(48).order(ByteOrder.LITTLE_ENDIAN).apply {
        put("RIFF".toByteArray()).putInt(40).put("WAVEfmt ".toByteArray()).putInt(16).putShort(1).putShort(1)
        putInt(rate).putInt(rate * 2).putShort(2).putShort(16).put("data".toByteArray()).putInt(4).putInt(0)
    }.array()
    private val photo = byteArrayOf(-1, -40, -1, 0, 0, 0, -1, -39)

    @Test fun translationChecksKindAndLayoutBounds() {
        val pair = """"source_text":"你好","translated_text":"Hello""""
        for (kind in listOf("text", "image", "speech")) {
            val input = when (kind) {
                "text" -> form(Tool.Translate, Words to "你好")
                "image" -> form(Tool.Image, media = photo)
                else -> form(Tool.Speech, media = wav(16000))
            }
            run(input, "translate", """{"version":"TRANSLATION.1","kind":"$kind","items":[{$pair}]}""", "TRANSLATION.1")
            assertEquals(kind, body().text("kind"))
            assertEquals(kind == "text", body().has("text"))
            assertEquals(kind != "text", body().has("media"))
        }
        val input = form(Tool.Layout, media = photo)
        val data = """{"version":"IMAGE-LAYOUT.1","image_width":100,"image_height":100,"items":[{$pair,"location":[0,0,10,0,10,10,0,10]}]}"""
        run(input, "translate/image-layout", data, "IMAGE-LAYOUT.1")
        send = { reply(data.replace("10,10", "101,10")) }
        assertEquals("invalid_response", ToolCall.prepare(client, input).execute().error)
    }

    @Test fun wavOnlyOnSpeechSynthesis() {
        send = { HkResponse(200, wav(24000), mapOf("Content-Type" to "audio/wav", "X-Request-ID" to trace)) }
        val audio = call(Tool.Speak, Words to "你好").execute().report!!.pcm!!
        assertEquals("/v1/tools/tts", calls.single().path)
        assertEquals("TTS.1", body().text("version"))
        assertEquals(4, audio.size)
        assertEquals("invalid_response", call(Tool.Translate, Words to "你好").execute().error)
        assertThrows(IllegalArgumentException::class.java) { wavePcm(wav(24000).copyOf(46), 24000) }
    }

    @Test fun menuNeverSendsDietAndRejectsAssurances() {
        val input = form(Tool.Menu, media = photo)
        val data = """{"version":"MENU.1","truncated":true,"items":[{"id":"l0","kind":"unclear","price_text":null},
            {"id":"l1","kind":"dish","name_zh":"鸡丁","name_en":"Chicken","summary_en":"Stir fried","price_text":"¥38","contains":{"peanut":"possible"},"spice":1}]}"""
        val cards = run(input, "menu/explain", data, "MENU.1").cards
        assertEquals(setOf("media", "request_id", "version"), body().keySet())
        assertTrue(cards.first().text.contains("Partial menu"))
        assertTrue(cards.last().text.contains("May contain peanut"))
        for (claim in listOf("safe", "ｓａｆｅ", "no peanuts", "无坚果")) {
            send = { reply(data.replace("Stir fried", claim)) }
            assertEquals("invalid_response", ToolCall.prepare(client, input).execute().error)
        }
    }
}
