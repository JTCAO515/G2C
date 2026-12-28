package cn.go2china.android.hk.tools

import java.math.BigDecimal
import java.time.LocalDate
import java.time.LocalDateTime
import java.time.LocalTime

/** Owned by the composition on the UI thread. Old picker and service completions cannot replace newer ones. */
internal class Selection {
    private var revision = 0L
    fun replace() = ++revision
    fun accepts(ticket: Long) = ticket == revision
}

internal fun photoSample(width: Int, height: Int): Int {
    require(width in 15..16384 && height in 15..16384)
    var sample = 1
    while (maxOf(width, height) > 2048 * sample) sample *= 2
    return sample
}

internal class Dish(
    val name: String, val printed: String?,
    val spice: Int? = null, val contains: Map<String,MenuCertainty> = emptyMap(),
) {
    // Weight, per-person and unclear units cannot be added as a single portion.
    val unitPrice: BigDecimal? = printed?.let {
        Regex("""¥?\s*([0-9]{1,4}(?:\.[0-9]{1,2})?)\s*元?\s*(?:/\s*份)?""")
            .matchEntire(it.trim())?.groupValues?.get(1)?.toBigDecimal()?.takeIf { price -> price.signum() > 0 }
    }
}

internal class Translation(val original: String, val translated: String)

internal const val DEFAULT_REVIEW_DAYS = 30L

internal fun freshRule(checked: LocalDate, now: LocalDate, reviewDays: Long = DEFAULT_REVIEW_DAYS) =
    reviewDays > 0 && !now.isBefore(checked) && now < checked.plusDays(reviewDays)

internal val cityNames = linkedMapOf(
    "beijing" to "北京", "shanghai" to "上海", "guangzhou" to "广州", "shenzhen" to "深圳",
    "chengdu" to "成都", "chongqing" to "重庆", "xian" to "西安", "hangzhou" to "杭州",
    "nanjing" to "南京", "wuhan" to "武汉", "guilin" to "桂林", "kunming" to "昆明",
)

internal fun String.cityLabel(zh: Boolean) = if (zh) cityNames.getValue(this)
    else if (this == "xian") "Xi’an" else replaceFirstChar { it.uppercase() }

// Keep the Chinese address attached to this exact selection. Manually edited coordinates have no verified label.
internal class RidePoint(val coordinates: String, val address: String? = null) {
    val label get() = address?.substringBefore('\n') ?: coordinates
}

/** The order is a local display only. Keys are the individual rows in this reading, even if names coincide. */
internal class MenuOrder(private val lines: Map<Dish, Int> = emptyMap()) {
    fun quantity(dish: Dish) = lines[dish] ?: 0
    fun adjust(dish: Dish, delta: Int): MenuOrder {
        val number = quantity(dish) + delta
        if (number !in 0..20) return this
        return MenuOrder(if (number == 0) lines - dish else lines + (dish to number))
    }
    val empty get() = lines.isEmpty()
    val unpriced get() = lines.entries.sumOf { (dish, count) -> if (dish.unitPrice == null) count else 0 }
    val subtotal get() = lines.mapNotNull { (dish, count) -> dish.unitPrice?.times(count.toBigDecimal()) }
        .reduceOrNull { sum, price -> sum + price }
    val chinese get() = lines.entries.joinToString("\n") { (dish, count) -> "${dish.name} × $count" }
}

/** Local release preview in China time. Never schedule or claim inventory. */
internal class ReleasePreview(val day: LocalDate, val time: LocalTime?, val checkAt: LocalDateTime)

internal fun releasePreview(
    checked: LocalDate,
    visit: LocalDate,
    window: Long,
    time: LocalTime?,
    now: LocalDateTime,
    reviewDays: Long = DEFAULT_REVIEW_DAYS,
): ReleasePreview? {
    if (visit < now.toLocalDate() || !freshRule(checked, now.toLocalDate(), reviewDays)) return null
    val day = visit.minusDays(window)
    val check = time?.let { day.atTime(it).minusMinutes(10) } ?: day.atTime(9, 0)
    if (!freshRule(checked, check.toLocalDate(), reviewDays) && check > now) return null
    return ReleasePreview(day, time, check)
}

private val labels = mapOf(
    "food" to "美食", "coffee" to "咖啡", "sights" to "景点", "shopping" to "购物",
    "atm" to "取款机", "pharmacy" to "药房", "toilet" to "洗手间", "luggage" to "寄存",
    "community" to "社区服务", "rail" to "火车", "flight" to "飞机", "both" to "火车与飞机",
    "morning" to "早上", "midday" to "中午", "evening" to "晚上",
    "current" to "实况", "hourly" to "逐小时", "daily" to "逐日", "alerts" to "预警",
)

internal fun isBlankToolInput(tool: Tool, values: Map<Field, String>): Boolean =
    (tool == Tool.Translate || tool == Tool.Speak) && values[Field.Words].orEmpty().isBlank()

private val trainNumberPattern = Regex("[GCDZTKYLPS]?[0-9]{1,5}")

/** Validates a Chinese rail train number without inventing timetable or availability claims. */
internal fun validateTrainNumber(raw: String): String? {
    val normalized = raw.trim().uppercase()
    return normalized.takeIf(trainNumberPattern::matches)
}

/** Clearly separates unqueried state from empty results and provider/feature unavailability. */
internal fun travelStatusLabel(status: String?, zh: Boolean): String = when (status) {
    null, "not_queried" -> if (zh) "尚未查询" else "Not searched yet"
    "ok" -> if (zh) "已查到班次" else "Options found"
    "empty" -> if (zh) "没有匹配班次" else "No matches"
    "quota_exceeded" -> if (zh) "查询额度已用完" else "Quota reached"
    "not_enabled" -> if (zh) "暂未开放" else "Not enabled"
    "unavailable", "provider_unavailable", "supplier_unavailable", "supplier_timeout" ->
        if (zh) "暂时无法查询（不可用）" else "Temporarily unavailable"
    else -> if (zh) "暂时无法查询" else "Temporarily unavailable"
}

internal fun toolLabel(code: String, zh: Boolean): String = when (code) {
    "zh" -> if (zh) "中文" else "Chinese"
    "en" -> if (zh) "英语" else "English"
    "both" -> if (zh) "火车与飞机" else "Rail and flights"
    "atm" -> if (zh) "取款机" else "ATM"
    in cityNames -> code.cityLabel(zh)
    in labels -> if (zh) labels.getValue(code) else code.replaceFirstChar { it.uppercase() }
    else -> code
}
