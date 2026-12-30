package cn.go2china.android.hk.tools

import cn.go2china.android.hk.tools.Field.*
import cn.go2china.android.hk.trips.map.TripMapCoordinate
import cn.go2china.android.hk.trips.map.TripMapPoint
import com.google.gson.JsonArray
import com.google.gson.JsonObject
import java.time.LocalDate
import java.time.OffsetDateTime
import java.time.temporal.ChronoUnit

private fun JsonObject.place(language: String): String {
    expect("coordinate_system", "GCJ-02")
    coord("lat", 90)
    coord("lng", 180)
    val names = listOfNotNull(text("name_zh"), optional("address_zh"))
    val english = if (language == "en") listOfNotNull(optional("name_en"), optional("address_en")) else emptyList()
    return (english + names).joinToString("\n")
}

private fun Form.results(body: JsonObject, rows: List<Card>, note: String): Report {
    val omitted = if (body.has("omitted_items")) body.int("omitted_items", 1..100) else 0
    require(omitted == 0 || rows.isNotEmpty())
    val extra = if (omitted == 0) "" else say("\n已略去 $omitted 项", "\n$omitted omitted")
    return Report(listOf(Card(note + extra)) + rows.ifEmpty { listOf(Card(say("未找到结果", "No matches"))) })
}

internal fun Form.nearby(): Spec {
    if (tool == Tool.Reverse) {
        return Spec("nearby/reverse", "NEARBY.1", obj("center" to point(Center, 3, this[System]))) {
            it.expect("source", "Gaode")
            Report(listOf(Card("Gaode\n" + it.text("address_zh"))))
        }
    }
    val category = this[Category]
    val basic = category in Category.options.take(4)
    val metro = tool == Tool.Metro
    val fields = obj("categories" to array(category))
    val path: String
    val version: String
    if (metro) {
        require(basic && this[MetroCity].matches(Regex("[a-z]{2,20}")) && this[Station].matches(Regex("[a-z]{2}[0-9]{3}")))
        fields.addProperty("city_id", this[MetroCity])
        fields.addProperty("station_id", this[Station])
        fields.addProperty("language", language)
        path = "metro/nearby"
        version = "METRO-NEARBY.1"
    } else {
        fields.add("center", point(Center, 3, this[System]))
        fields.addProperty("radius_m", this[Radius].toInt())
        fields.addProperty("sort", "distance")
        path = "nearby/search"
        version = if (basic) "NEARBY.1" else "NEARBY.2"
    }
    return Spec(path, version, fields) { body ->
        body.expect("source", "Gaode")
        if (metro) {
            body.expect("city_id", this[MetroCity])
            body.expect("station_id", this[Station])
            body.int("radius_m", 800..800)
        }
        val items = body.rows("items", 25).map { row ->
            row.text("id")
            require(row.text("type_code").matches(Regex("[0-9]{6}")))
            val distance = row.field("distance_m").takeUnless { it.isJsonNull }?.integer(0..99999)
            Card(listOfNotNull(row.place(language), distance?.let { "$it m" }, row.optional("opening_hours")).joinToString("\n"))
        }
        val note = when (category) {
            "atm" -> say("请在机身确认外卡支持", "Check foreign card support at the ATM")
            "community", "luggage" -> say("按名称搜索，可能不全", "Name search, results may be incomplete")
            else -> toolLabel(category, language == "zh")
        }
        results(body, items, "Gaode · $note")
    }
}

internal fun Form.taxi(): Spec {
    if (tool == Tool.TaxiSearch) {
        val input = publicName(City, 50)
        val city = when (input.lowercase()) {
            "beijing" -> "北京"
            "shanghai" -> "上海"
            "chengdu" -> "成都"
            else -> input.removePrefix("中国").removePrefix("中國")
        }
        require(city.matches(Regex("""[\u4e00-\u9fff]{2,24}""")))
        val normalized = if (listOf("市", "自治州", "地区", "盟").any(city::endsWith)) city else city + "市"
        val fields = obj("city" to city, "query" to publicName(Place), "locale" to language)
        return Spec("taxi/search", "TAXI.1", fields, id = false) { body ->
            Report(body.rows("items", 20).map { row ->
                row.expect("city", normalized)
                val label = row.place(language)
                val nameZh = row.text("name_zh")
                val point = listOf("lat", "lng").joinToString(",") { k ->
                    row.field(k).asDouble.toBigDecimal().setScale(6, java.math.RoundingMode.HALF_EVEN).toPlainString()
                }
                Card("$label\nGCJ-02 · $point", taxiPoint = point,
                    driverAddress = listOfNotNull(nameZh, row.optional("address_zh")).joinToString("\n"),
                    mapPlaceName = nameZh, mapCity = city)
            })
        }
    }
    val start = point(Pickup, 6, "GCJ-02")
    val end = point(Drop, 6, "GCJ-02")
    require(start != end)
    val fields = obj("origin" to start, "destination" to end)
    if (tool == Tool.Estimate) {
        return Spec("taxi/estimate", "TAXI.1", fields, id = false) { body ->
            val observed = OffsetDateTime.parse(body.text("observed_at", 48))
            val cars = body.rows("vehicles", 32).map {
                it.expect("currency", "CNY")
                require(it.text("category").matches(Regex("[A-Za-z0-9_-]{1,48}")))
                if (it.has("price_min_minor") || it.has("price_max_minor")) {
                    val min = it.int("price_min_minor", 0..Int.MAX_VALUE)
                    it.int("price_max_minor", min..Int.MAX_VALUE)
                }
                Card("${it.text("name", 80)} · CNY ${it.text("price_display", 120)}")
            }
            require(cars.isNotEmpty())
            Report(listOf(Card(say("滴滴估价", "DiDi estimate") + " · $observed")) + cars)
        }
    }
    return Spec("taxi/link", "TAXI.1", fields, id = false) { body ->
        body.expect("link_type", "https")
        val url = body.text("url", 512)
        val prefix = "https://v.didi.cn/XvYQEWe?"
        require(url.startsWith(prefix))
        val expected = mapOf("slat" to start.field("lat"), "slng" to start.field("lng"),
            "dlat" to end.field("lat"), "dlng" to end.field("lng"))
        val pairs = url.removePrefix(prefix).split('&')
        require(pairs.size == 4 && pairs.map { it.substringBefore('=') }.toSet() == expected.keys)
        for (pair in pairs) {
            val value = pair.substringAfter('=')
            require(value.matches(Regex("""[0-9]{1,3}(\.[0-9]{1,6})?""")))
            require(value.toBigDecimal().compareTo(expected.getValue(pair.substringBefore('=')).asBigDecimal) == 0)
        }
        Report(listOf(Card(say("仅传递起终点，未叫车", "Route only. No ride requested."), Link("DiDi", url))))
    }
}

private val allowedHotelApiHost = Regex("^[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?(?:\\.[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?)*\\.go2china\\.space$")
private val hotelOutToken = Regex("^[a-zA-Z0-9_-]{22}$")

internal fun isValidHotelOutUrl(
    url: String,
    apiHost: String = cn.go2china.android.BuildConfig.G2C_API_HOST,
): Boolean {
    val normalizedHost = apiHost.trim().lowercase()
    if (normalizedHost.isEmpty() || !allowedHotelApiHost.matches(normalizedHost)) return false
    val prefix = "https://$normalizedHost/v1/tools/hotel/out/"
    if (!url.startsWith(prefix)) return false
    return hotelOutToken.matches(url.removePrefix(prefix))
}

internal fun Form.hotel(): Spec {
    val start = date(Day)
    val end = date(Checkout)
    require(ChronoUnit.DAYS.between(LocalDate.parse(start), LocalDate.parse(end)) in 1L..30L)
    val fields = obj("city" to publicName(City), "check_in" to start, "check_out" to end,
        "guests" to this[Guests].toInt().also { require(it in 1..10) }, "language" to language)
    if (this[Landmark].isNotEmpty()) fields.add("near", obj("query" to publicName(Landmark)))
    return Spec("hotel/search", "HOTEL.2", fields) { body ->
        body.expect("source", "Gaode")
        require(!body.flag("affiliate_links"))
        require(body.list("applied_filters", 1).map { it.str() } == listOf("near"))
        require(body.list("unapplied_filters", 4).map { it.str() }.toSet() == setOf("check_in", "check_out", "guests", "price"))
        val ids = mutableSetOf<String>()
        val hotels = body.rows("items", 20).map { row ->
            require(ids.add(row.text("id")))
            row.text("address_zh")
            row.expect("foreign_guests", "unknown")
            val url = row.text("booking_url")
            require(isValidHotelOutUrl(url))
            val price = if (row.has("price_cny") || row.has("price_kind")) {
                row.expect("price_kind", "reference")
                val amount = row.block("price_cny")
                val low = amount.int("min", 0..1000000)
                val high = amount.int("max", low..1000000)
                say("参考价", "Reference") + " · ¥$low" + if (low == high) "" else "–$high"
            } else null
            Card(listOfNotNull(row.place(language), price).joinToString("\n"), Link("Trip.com", url))
        }
        results(body, hotels, "Gaode · " + say("未按日期、人数或价格筛选。请在 Trip.com 确认房价及外宾接待。",
            "Dates, guests and price filters were not applied. Confirm rates and international guest policy on Trip.com."))
    }
}

internal fun Form.roadbook(): Spec {
    val city = publicName(City, 50)
    val place = publicName(Place)
    require(city.matches(Regex("""[\u4e00-\u9fff]+""")) && place.any { it in '\u4e00'..'\u9fff' })
    val stops = JsonArray().apply { add(obj("id" to "stop", "name_zh" to place, "city" to city)) }
    return Spec("roadbook/places", "ROADBOOK.1", obj("places" to stops), maxBody = 16384, maxReply = 524288) {
        val stop = it.rows("places", 1).singleOrNull() ?: throw IllegalArgumentException()
        stop.expect("id", "stop")
        val text = when (stop.text("status")) {
            "limited" -> say("已达当日限额", "Daily limit reached")
            "unavailable" -> say("暂无可用介绍", "No guide available")
            "ready" -> {
                stop.text("poi_id", 32)
                stop.rows("metro", 2)
                stop.rows("restaurants", 3)
                val content = stop.block("content")
                val fields = listOf("summary", "why_go", "time_needed", "hours_booking", "tickets", "getting_there", "food_tip", "notes")
                val versions = listOf("zh", "en").associateWith { lang ->
                    val entry = content.block(lang)
                    fields.joinToString("\n") { key -> entry.text(key, if (lang == "zh") 120 else 320) }
                }
                versions.getValue(language)
            }
            else -> throw IllegalArgumentException()
        }
        Report(listOf(Card("$place\n$text")))
    }
}

private val decimalCoordinate = Regex("""^[+-]?\d+(?:\.\d+)?$""")

// `taxiPoint` is formatted as "lat,lng" (GCJ-02), whereas TripMapCoordinate takes (longitude, latitude, crs).
internal fun Card.toVerifiedTripMapPoint(index: Int): TripMapPoint? {
    val raw = taxiPoint ?: return null
    val parts = raw.split(',')
    if (parts.size != 2) return null
    val latRaw = parts[0].trim()
    val lngRaw = parts[1].trim()
    if (!decimalCoordinate.matches(latRaw) || !decimalCoordinate.matches(lngRaw)) return null
    val lat = latRaw.toDoubleOrNull() ?: return null
    val lng = lngRaw.toDoubleOrNull() ?: return null
    if (!lat.isFinite() || !lng.isFinite()) return null
    if (lat !in -90.0..90.0 || lng !in -180.0..180.0) return null
    val name = (mapPlaceName ?: text.lineSequence().firstOrNull().orEmpty()).trim()
    if (name.isEmpty()) return null
    val coordinate = TripMapCoordinate(longitude = lngRaw, latitude = latRaw, crs = "GCJ-02")
    if (coordinate.position == null) return null
    return TripMapPoint(
        id = "tool-poi-$index",
        name = name,
        day = 1,
        city = mapCity?.trim()?.takeIf { it.isNotEmpty() },
        coordinate = coordinate,
        address = null,
    )
}
