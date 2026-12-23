package cn.go2china.android.hk.tools

import java.math.BigDecimal
import java.time.LocalDate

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

internal class Dish(val name: String, val printed: String?) {
    // Weight, per-person and unclear units cannot be added as a single portion.
    val unitPrice: BigDecimal? = printed?.let {
        Regex("""¥?\s*([0-9]{1,4}(?:\.[0-9]{1,2})?)\s*元?\s*(?:/\s*份)?""")
            .matchEntire(it.trim())?.groupValues?.get(1)?.toBigDecimal()
    }
}

internal class Translation(val original: String, val translated: String)

internal fun freshRule(checked: LocalDate, now: LocalDate) = !now.isBefore(checked) && now < checked.plusDays(30)

internal val cityNames = linkedMapOf(
    "beijing" to "北京", "shanghai" to "上海", "guangzhou" to "广州", "shenzhen" to "深圳",
    "chengdu" to "成都", "chongqing" to "重庆", "xian" to "西安", "hangzhou" to "杭州",
    "nanjing" to "南京", "wuhan" to "武汉", "guilin" to "桂林", "kunming" to "昆明",
)

internal fun String.cityLabel(zh: Boolean) = if (zh) cityNames.getValue(this)
    else if (this == "xian") "Xi’an" else replaceFirstChar { it.uppercase() }
