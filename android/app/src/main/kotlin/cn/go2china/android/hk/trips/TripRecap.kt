package cn.go2china.android.hk.trips

import cn.go2china.android.journey.*
import java.time.LocalDate
import java.time.temporal.ChronoUnit

internal data class PlaceLabel(val zh: String, val en: String)

/** Export only public catalogue spellings. Never copy a traveler label, address or note. */
internal class RecapPlaces(bytes: ByteArray) {
    private val places = response(bytes).apply { wire("g2c-places-app.1") }.list("places")
        .filter { it.text("category") in setOf("attraction", "food") }
        .groupBy { it.text("city") to it.text("name_zh") }

    fun name(arrival: Arrival): PlaceLabel? {
        val city = arrival.city.cityName(false).lowercase().replace("'", "")
        val entry = places[city to arrival.stop.zh]?.singleOrNull() ?: return null
        val expected = if (arrival.stop.kind == "meal") "food" else "attraction"
        if (entry.text("category") != expected) return null
        return PlaceLabel(entry.text("name_zh"), entry.text("name_en"))
    }
}

internal class PrintedStamp(
    val number: Int, val city: String, val date: LocalDate, val label: PlaceLabel?,
) {
    fun serial(zh: Boolean) = if (zh) "第 $number 枚章 · STAMP $number" else "STAMP $number"
    val headline get() = label?.zh ?: city
    val subtitle get() = listOfNotNull(label?.en, city.cityName(false)).joinToString(" · ")
}

/** No itinerary, account, or arbitrary free text reaches the image renderer. */
internal class TripRecap(
    val start: LocalDate, val end: LocalDate, val planned: Int, val stamps: List<PrintedStamp>,
) {
    val dayCount = ChronoUnit.DAYS.between(start, end) + 1
    val cities = stamps.map { it.city }.distinct().size
    val publicPlaces = stamps.mapNotNull { it.label }
    fun days(zh: Boolean) = if (zh) "行程日历共 $dayCount 天"
        else "$dayCount " + (if (dayCount == 1L) "day" else "days") + " on your trip calendar"
    fun planLine(zh: Boolean) = if (zh) "原计划 $planned 站" else "$planned planned " + if (planned == 1) "stop" else "stops"
    fun marksLine(zh: Boolean) = when {
        stamps.isEmpty() -> if (zh) "没有本人标记的到访记录" else "No visits marked"
        zh -> "本人标记到访 ${stamps.size} 处 · $cities 座城市"
        else -> "${stamps.size} " + (if (stamps.size == 1) "visit" else "visits") + " marked in $cities " +
            if (cities == 1) "city" else "cities"
    }
}

internal class VisitPage(
    val source: TripGuide, val recap: TripRecap, val selected: PrintedStamp?,
) {
    // Public fields and dates only. A different source revision, visit list or language
    // must never reopen an image rendered for a prior screen.
    fun imageKey(zh: Boolean, demo: Boolean): String {
        val id = buildString {
            appendLine(source.revision.tripId)
            appendLine(source.revision.version)
            appendLine(source.revision.sha256)
            appendLine("${recap.start}/${recap.end}/$zh/$demo")
            for (stamp in if (selected == null) recap.stamps else listOf(selected)) {
                appendLine("${stamp === selected}/${stamp.city}/${stamp.date}/${stamp.number}/${stamp.label}")
            }
        }
        return id.encodeToByteArray().sha()
    }
}

internal fun Roadbook.visitPage(
    journey: Journey, guide: TripGuide, zone: java.time.ZoneId, places: RecapPlaces, selected: String? = null,
): VisitPage {
    require(journey.guide === guide)
    val records = if (selected == null) recap(guide, zone) else arrivals(guide, zone)
    val first = requireNotNull(guide.start)
    val last = requireNotNull(guide.end)
    val counts = mutableMapOf<String, Int>()
    var card: PrintedStamp? = null
    val stamps = records.map { mark ->
        val number = counts.getOrDefault(mark.city, 0) + 1
        counts[mark.city] = number
        PrintedStamp(number, mark.city, mark.date, places.name(mark)).also {
            if (mark.key == selected) card = it
        }
    }
    require(selected == null || card != null)
    guide.owner.active()
    return VisitPage(guide, TripRecap(first, last, guide.count, stamps), card)
}
