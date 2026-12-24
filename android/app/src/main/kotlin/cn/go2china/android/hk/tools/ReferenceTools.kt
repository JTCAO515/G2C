package cn.go2china.android.hk.tools

import cn.go2china.android.hk.tools.Field.*
import java.math.BigDecimal
import java.math.RoundingMode
import java.time.LocalDate
import java.time.OffsetDateTime
import java.time.ZoneId

internal fun Form.currency(): Spec {
    val from = this[From].uppercase()
    val to = this[To].uppercase()
    val code = Regex("[A-Z]{3}")
    require(from != to && code.matches(from) && code.matches(to))
    val amount = this[Amount].also { require(it.matches(Regex("""[0-9]{1,12}(\.[0-9]{1,6})?"""))) }
        .toBigDecimal().also { require(it.signum() > 0) }
    return Spec("currency/rates", "CURRENCY.1", obj(), id = false, maxReply = 65536) { body ->
        body.expect("source", "ECB")
        body.expect("base", "EUR")
        val day = LocalDate.parse(body.text("date", 10))
        require(day <= LocalDate.now(ZoneId.of("Europe/Berlin")))
        val rates = body.block("rates").entrySet().associate { (key, raw) ->
            val value = raw.str(22)
            require(code.matches(key) && Regex("""[0-9]{1,9}(\.[0-9]{1,12})?""").matches(value))
            key to value.toBigDecimal().also { require(it.signum() > 0) }
        }
        require(rates["EUR"] == BigDecimal.ONE && "CNY" in rates)
        val text = if (from !in rates || to !in rates) say("暂不支持此币种", "Unsupported currency")
        else {
            val converted = (amount * rates.getValue(to)).divide(rates.getValue(from), 2, RoundingMode.HALF_UP)
            "$amount $from ≈ ${converted.toPlainString()} $to"
        }
        Report(listOf(Card("$text\nECB · $day\n" + say("当日参考价，非实时成交价", "Daily reference only"))))
    }
}

internal fun Form.weather(): Spec {
    val kind = this[Forecast]
    val city = this[WeatherCity]
    return Spec("weather", "WEATHER.1", obj("kind" to kind, "city" to city, "language" to language),
        id = false, maxReply = 1024 * 1024) { body ->
        body.expect("kind", kind)
        body.expect("source", "QWeather")
        body.expect("source_url", "https://www.qweather.com/")
        val credits = body.list("attributions", 16).map { it.str(1500) }
        require(credits.isNotEmpty())
        val items = body.rows("items", when (kind) {
            "current" -> 1
            "hourly" -> 24
            "daily" -> 7
            else -> 50
        })
        require(items.isNotEmpty() || kind == "alerts")
        val cards = items.map { row ->
            if (kind == "alerts") {
                val issued = OffsetDateTime.parse(row.text("issued_at", 40))
                val expires = row.optional("expires_at", 40)?.let(OffsetDateTime::parse)
                row.text("id", 160)
                Card(listOfNotNull(row.text("headline"), row.optional("message_type"), row.optional("sender"),
                    issued.toString(), expires?.let { say("到期 ", "Expires ") + it },
                    row.text("description", 12000), row.optional("instruction", 12000)).joinToString("\n"))
            } else {
                val at = OffsetDateTime.parse(row.text("at", 40))
                fun degrees(k: String) = row.coord(k, 100).also { require(it <= 80) }
                val temperature = if (kind == "daily") {
                    val min = degrees("min_c")
                    val max = degrees("max_c")
                    require(min <= max)
                    "$min – $max"
                } else degrees("temperature_c").toString()
                Card("$at\n${row.text("condition", 160)} · $temperature °C")
            }
        }
        Report(listOf(Card("$city · QWeather\n" + credits.joinToString("\n"))) +
            cards.ifEmpty { listOf(Card(say("本次未返回预警", "No alerts returned"))) })
    }
}
