package cn.go2china.android.hk.trips

import cn.go2china.android.journey.*
import com.google.gson.JsonObject
import java.time.LocalDate
import java.time.LocalDateTime
import java.time.LocalTime

// City display names from the 105 bundled Metro cityInfo entries. Unrecognized areas keep their original label.
private val cities = mapOf(
    "北京" to "Beijing", "长春" to "Changchun", "长沙" to "Changsha", "常州" to "Changzhou",
    "成都" to "Chengdu", "重庆" to "Chongqing", "大连" to "Dalian", "东莞" to "Dongguan",
    "佛山" to "Foshan", "福州" to "Fuzhou", "广州" to "Guangzhou", "贵阳" to "Guiyang",
    "哈尔滨" to "Harbin", "杭州" to "Hangzhou", "合肥" to "Hefei", "呼和浩特" to "Hohhot",
    "济南" to "Jinan", "昆明" to "Kunming", "兰州" to "Lanzhou", "洛阳" to "Luoyang",
    "南昌" to "Nanchang", "南京" to "Nanjing", "南宁" to "Nanning", "南通" to "Nantong",
    "宁波" to "Ningbo", "青岛" to "Qingdao", "上海" to "Shanghai", "绍兴" to "Shaoxing",
    "沈阳" to "Shenyang", "深圳" to "Shenzhen", "石家庄" to "Shijiazhuang", "苏州" to "Suzhou",
    "太原" to "Taiyuan", "天津" to "Tianjin", "武汉" to "Wuhan", "乌鲁木齐" to "Ürümqi",
    "无锡" to "Wuxi", "厦门" to "Xiamen", "西安" to "Xi'an", "徐州" to "Xuzhou", "郑州" to "Zhengzhou",
)

private val cityNames = cities.mapValues { Regex("\\b${Regex.escape(it.value)}\\b", RegexOption.IGNORE_CASE) }
private fun String.knownCity() = cityNames.filter { (zh, en) -> contains(zh) || en.containsMatchIn(this) }.keys.singleOrNull()
internal fun String.cityName(zh: Boolean) = if (zh) this else cities[this] ?: this

internal class GuidePoint(val lon: String, val lat: String)
internal class GuideStop(
    val id: String, val zh: String, val en: String, val time: String?, val point: GuidePoint?,
    val address: String?, val note: String?, val tip: String?, val kind: String,
) {
    fun name(chinese: Boolean) = if (chinese) zh else en
}
internal class GuideDay(
    val number: Int, val date: LocalDate?, val area: String, val theme: String, val stops: List<GuideStop>,
)
internal class Stay(val name: String, val booked: Boolean, val address: String?)
internal class GuideCity(val city: String, val days: List<GuideDay>, val stay: Stay?, val suggestion: String?) {
    val first = days.first().number

    fun stampKey(stop: GuideStop): String? {
        if (city !in cities || stop.point == null || !stop.zh.containsHan() ||
            stop.kind !in setOf("sight", "meal")) return null
        return (city + "\u0000" + stop.zh.trim().lowercase()).encodeToByteArray().sha()
    }
}

internal class TripGuide(
    val owner: Trips, val revision: Revision, val title: String, val days: List<GuideDay>, val sections: List<GuideCity>,
    val format: String, val document: String, val needsVersion: Long?,
) {
    val start = days.first().date
    val end = days.last().date
    val count = days.sumOf { it.stops.size }
    fun today(now: LocalDate) = days.singleOrNull { it.date == now }
    fun upcoming(now: LocalDateTime): List<GuideStop> {
        val day = today(now.toLocalDate()) ?: return emptyList()
        val overnight = day.number < days.size && now.hour < 5
        val minute = now.toLocalTime().withSecond(0).withNano(0)
        return day.stops.dropWhile { stop ->
            val start = stop.time?.let(LocalTime::parse)
            if (start == null) overnight else start < minute || (overnight && start.hour >= 5)
        }
    }

    fun reminderDay(record: Reminder): GuideDay? = reminderTarget(record)?.day

    fun reminderTarget(record: Reminder): ReminderTarget? {
        if (record.owner !== owner || record.revision != revision || record.expires <= owner.clock()) return null
        val day = days.singleOrNull { it.date == record.day } ?: return null
        val stop = day.stops.singleOrNull { it.id == record.itemId } ?: return null
        return ReminderTarget(day, stop)
    }
}

private fun JsonObject.maybeText(key: String) = optional(key)?.let { text(key) }
private fun JsonObject.point(): GuidePoint? {
    if (text("state") != "matched") return null
    val source = field("source").obj()
    source.expect("kind", "place")
    source.expect("provider", "amap")
    source.text("reference")
    source.digest("sha256")
    require(text("coordinate_role") in setOf("poi_center", "entrance", "exit"))
    text("amap_id")
    val point = field("coordinate").obj()
    point.expect("crs", "GCJ-02")
    val lon = point.text("longitude")
    val lat = point.text("latitude")
    point.expect("raw", "$lon,$lat")
    require(point.text("raw").matches(Regex("""-?[0-9]{1,3}(?:\.[0-9]{1,12})?,-?[0-9]{1,2}(?:\.[0-9]{1,12})?""")))
    require(lon.toDouble() in -180.0..180.0 && lat.toDouble() in -90.0..90.0)
    return GuidePoint(lon, lat)
}

private fun JsonObject.guideStop(rich: Boolean): GuideStop {
    val start = field("schedule").obj().field("start").obj().field("time").obj()
    val time = if (start.text("state") == "known") LocalTime.parse(start.text("value")).toString().take(5) else null
    val place = if (rich) optional("place")?.obj() else null
    val point = place?.point()
    val label = text("text")
    val zh = place?.text("name_zh") ?: label
    val en = place?.text("name_en") ?: label
    val bilingual = zh == en && zh.count { it == '/' } == 1 && " / " in zh &&
        zh.substringBefore(" / ").containsHan() && zh.substringAfter(" / ").any { it.isLetter() && it.code < 128 }
    return GuideStop(id(text("id")), if (bilingual) zh.substringBefore(" / ") else zh,
        if (bilingual) en.substringAfter(" / ") else en, time, point,
        if (point != null) place.maybeText("address") else null,
        if (rich) maybeText("note") else null, if (rich) optional("tip")?.obj()?.text("text") else null,
        if (rich) text("kind") else "")
}

internal fun String.containsHan() = any { Character.UnicodeScript.of(it.code) == Character.UnicodeScript.HAN }

/** Also used for a decrypted snapshot. Only the server's original, hash-bound Trip is projected. */
internal fun Trips.guideFrom(
    trip: JsonObject, fields: JsonObject? = null, verified: Revision? = null, needsVersion: Long? = null,
): TripGuide {
    val revision = verified ?: trip.revision()
    val content = trip.field("content").obj()
    if (verified == null) require(content.bytes().sha() == revision.sha256)
    val version = content.text("content_version")
    require(version == "structured.4" || version == "structured.3")
    val rich = version == "structured.4"
    val calendar = content.field("calendar").obj()
    val start = when (calendar.text("state")) {
        "dated" -> LocalDate.parse(calendar.text("start_date"))
        "undated" -> null
        else -> throw IllegalArgumentException()
    }
    val allDays = content.list("days")
    require(allDays.isNotEmpty())
    if (!rich) {
        require(content.keySet() == setOf("content_version", "title", "calendar", "days", "items", "sources", "date_checks"))
        require(allDays.all { it.keySet() == if (start == null) setOf("day_index") else setOf("day_index", "date") })
    }
    val items = content.list("items")
    require(items.size in 1..60 && items.distinctBy { it.text("id") }.size == items.size)
    val byDay = items.groupBy { item ->
        if (!rich) require(item.keySet() == setOf("id", "text", "verification", "evidence", "schedule", "fixed", "source_category", "source_refs"))
        val schedule = item.field("schedule").obj()
        val first = schedule.field("start").obj().num("day_index")
        require(schedule.field("end").obj().num("day_index") in first..allDays.size.toLong())
        first.toInt()
    }
    val title = content.text("title")
    val days = allDays.mapIndexed { index, day ->
        require(day.num("day_index") == index + 1L)
        val date = start?.plusDays(index.toLong())
        if (date == null) require(!day.has("date")) else day.expect("date", date.toString())
        GuideDay(index + 1, date, if (rich) day.text("area") else title.knownCity().orEmpty(),
            if (rich) day.text("theme") else "", byDay[index + 1].orEmpty().map { it.guideStop(rich) })
    }
    val grouped = mutableListOf<Pair<String, MutableList<GuideDay>>>()
    for (day in days) {
        val city = day.area.knownCity() ?: day.area
        if (grouped.lastOrNull()?.first != city) grouped.add(city to mutableListOf())
        grouped.last().second.add(day)
    }
    val hotels = if (fields?.has("fixed_items") == true) fields.list("fixed_items").mapNotNull { item ->
        if (item.text("kind") != "hotel") return@mapNotNull null
        val status = item.field("booking_status").obj()
        val claim = if (status.text("state") == "known") status.text("value") else null
        val place = item.get("start")?.obj()?.get("place")?.obj()
        val address = if (place?.text("state") == "known") place.text("value") else null
        if (claim == "cancelled") null else Stay(item.text("description"), claim == "booked", address)
    } else emptyList()
    val lodging = if (rich) content.field("lodging").obj() else null
    val sections = grouped.map { (city, rows) ->
        val stay = hotels.firstOrNull {
            grouped.size == 1 || (it.name.knownCity() ?: it.address?.knownCity()) == city
        }
        val suggestion = lodging?.takeIf { grouped.size == 1 || it.text("area").knownCity() == city }
            ?.list("recommendations")?.firstOrNull()?.field("place")?.obj()?.text("name_zh")
        GuideCity(city, rows, stay, suggestion)
    }
    val document = data("trip_id" to revision.tripId.json(), "version" to revision.version.json(),
        "content_sha256" to revision.sha256.json(), "content" to content).toString()
    return TripGuide(this, revision, title, days, sections, version, document, needsVersion)
}
