package cn.go2china.android.hk.tools

import cn.go2china.android.hk.tools.Field.*
import com.google.gson.JsonObject
import java.time.LocalDate

private val flightNumber = Regex("[A-Z0-9]{2,3}[0-9]{1,4}[A-Z]?")
private val airport = Regex("[A-Z]{3}")
private val cities = mapOf("beijing" to "bjs", "shanghai" to "sha", "guangzhou" to "can", "shenzhen" to "szx",
    "chengdu" to "ctu", "chongqing" to "ckg", "xian" to "sia", "hangzhou" to "hgh", "nanjing" to "nkg",
    "wuhan" to "wuh", "guilin" to "kwl", "kunming" to "kmg")

internal fun Form.flights(): Spec {
    val date = date(Day)
    val fields = obj("date" to date)
    if (tool == Tool.Flight) {
        val number = this[Field.Number].uppercase()
        require(number.matches(flightNumber))
        fields.addProperty("flight_number", number)
    } else {
        val departure = this[Departure].uppercase()
        val arrival = this[Arrival].uppercase()
        require(departure.matches(airport) && arrival.matches(airport) && departure != arrival)
        fields.addProperty("departure", departure)
        fields.addProperty("arrival", arrival)
    }
    return Spec("flights", "FLIGHTS.1", fields, id = false, maxReply = 524288) { body ->
        body.expect("source", "VariFlight")
        body.expect("date", date)
        val more = body.flag("more")
        val flights = body.rows("items", 100).map { row ->
            val id = row.text("flight_number")
            require(id.matches(flightNumber))
            if (tool == Tool.Flight) fields.expect("flight_number", id)
            val missing = say("暂无", "N/A")
            fun detail(key: String) = row.optional(key, 120) ?: missing
            fun code(key: String): String {
                val value = row.optional(key) ?: return missing
                require(value.matches(airport))
                if (tool == Tool.Airports) fields.expect(key, value)
                return value
            }
            Card(listOf("$id · ${detail("status")}", "${code("departure")} → ${code("arrival")}",
                say("计划", "Planned") + " · ${detail("planned_departure")} → ${detail("planned_arrival")}",
                say("实际", "Actual") + " · ${detail("actual_departure")} → ${detail("actual_arrival")}",
                say("登机口", "Gate") + " · ${detail("gate")}").joinToString("\n"))
        }
        val note = if (more) say(" · 仅显示前 100 条", " · First 100 only") else ""
        Report(listOf(Card("VariFlight · $date$note")) + flights.ifEmpty { listOf(Card(say("暂无航班", "No flights"))) })
    }
}

private fun Form.journey(row: JsonObject, rail: Boolean): Card {
    val number = row.text("number")
    require(number.matches(if (rail) Regex("[A-Z]{0,2}[0-9]{1,5}") else flightNumber))
    val type = if (rail) "station" else "airport"
    fun name(key: String): String {
        val stop = row.block("${key}_$type")
        if (!rail) require(stop.text("iata").matches(airport))
        return stop.optional("name_$language") ?: stop.text("name_zh")
    }
    fun time(key: String) = row.text(key).also { require(it.matches(Regex("([01][0-9]|2[0-3]):[0-5][0-9]"))) }
    val duration = row.int("duration_min", 1..10080)
    val next = if (row.flag("next_day")) " +1" else ""
    val seats = if (rail) {
        require(row.field("availability").isJsonNull)
        row.rows("seats", 9).map { seat ->
            val price = seat.int("price_cny_minor", 1..10000000).toBigDecimal().movePointLeft(2)
            "${seat.text("class_$language")} ¥$price"
        }
    } else emptyList()
    return Card((listOf("$number · ${name("depart")} → ${name("arrive")}",
        "${time("depart_time")} → ${time("arrive_time")}$next · $duration min") + seats).joinToString("\n"))
}

internal fun Form.transport(): Spec {
    val from = this[Start].lowercase()
    val to = this[End].lowercase()
    require(from != to && from in cities && to in cities)
    val day = date(Day)
    val now = today()
    require(LocalDate.parse(day) in now..now.plusDays(60))
    val modes = if (this[Modes] == "both") listOf("rail", "flight") else listOf(this[Modes])
    val period = if ("rail" in modes) this[Period] else "morning"
    val fields = obj("origin" to from, "destination" to to, "date" to day, "modes" to array(*modes.toTypedArray()))
    if (period != "morning") fields.addProperty("depart_period", period)
    return Spec("transport/search", "TRANSPORT.1", fields, id = false) { body ->
        body.expect("date", day)
        body.block("origin").expect("id", from)
        body.block("destination").expect("id", to)
        if (period != "morning" || body.has("depart_period")) body.expect("depart_period", period)
        val cards = mutableListOf(Card("${from.cityLabel(language == "zh")} → ${to.cityLabel(language == "zh")} · $day"))
        for (mode in modes) {
            val rail = mode == "rail"
            val section = body.block(mode)
            section.expect("source", if (rail) "AMap" else "VariFlight")
            val status = section.text("status")
            val items = section.rows("items", 20)
            require(status in setOf("ok", "empty", "unavailable", "not_enabled", "quota_exceeded"))
            require((status == "ok") == items.isNotEmpty())
            val note = if (rail) say("仅部分车次，余票以 12306 为准", "Selected trains only. Check availability on 12306.")
                else say("机票价格以订票页为准", "Check fares when booking.")
            cards.add(Card("${section.text("source")} · $status\n$note", travelStatus = status))
            cards.addAll(items.map { journey(it, rail) })
        }
        val allowed = mapOf(
            ("rail" to "12306") to "https://www.12306.cn/en/index.html",
            ("rail" to "trip.com") to "https://www.trip.com/trains/china/route/$from-to-$to/",
            ("flight" to "trip.com") to ("https://www.trip.com/flights/showfarefirst?dcity=${cities[from]}" +
                "&acity=${cities[to]}&ddate=$day&triptype=ow&class=y&quantity=1"),
        )
        for (link in body.rows("links", 3)) {
            val mode = link.text("mode")
            val provider = link.text("provider")
            val url = link.text("url")
            require(mode in modes && allowed[mode to provider] == url)
            cards.add(Card(if (mode == "rail") say("铁路", "Rail") else say("航班", "Flights"), Link(provider, url)))
        }
        Report(cards)
    }
}
