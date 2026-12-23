package cn.go2china.android.hk.tools

import java.math.BigDecimal
import java.time.LocalDate

internal enum class ShopCategory(val cn: String, val en: String) {
    General("日用百货", "General item"),
    Electronics("数码电器", "Electronics"),
    Crafts("工艺品、茶叶、玉石", "Crafts, tea & jade"),
    Luxury("奢侈品", "Luxury goods"),
}

internal enum class ShopSpec(val cn: String, val en: String) {
    Brand("品牌", "Brand"),
    Model("型号 / 货号", "Model / SKU"),
    Edition("版本 / 地区", "Edition / region"),
    Capacity("容量 / 数量", "Capacity / quantity"),
    Accessories("配件", "Accessories"),
}

internal enum class ShopMatch { Unknown, Match, Different }
internal enum class ShopAnswer { Unknown, Yes, No }
internal enum class ShopTerm(val cn: String, val en: String) {
    Tax("报价含税", "Tax included"),
    Warranty("国际保修", "International warranty"),
    Invoice("正规发票", "Official invoice"),
}
internal enum class ShopOutcome { Incomplete, Different, Candidate }

private val cny = Regex("""(?:[¥￥]|(?:CNY|RMB)\s*)?([0-9]+(?:\.[0-9]{1,2})?)\s*元?""", RegexOption.IGNORE_CASE)

internal fun shopCny(raw: String): BigDecimal? {
    if (raw.length !in 1..32) return null
    val value = raw.trim()
    return cny.matchEntire(value)?.groupValues?.get(1)?.toBigDecimal()?.takeIf { it.signum() > 0 }
}

private val spaces = Regex("""[\p{Z}\s]+""")
private val controls = Regex("""[\p{Cc}\p{Cf}\p{Cs}]""")

// Keep a trailing space while typing, but never count invisible characters as a specification.
internal fun shopText(raw: String, limit: Int): String {
    val value = raw.replace(spaces, " ").replace(controls, "").replace(spaces, " ").trimStart()
    return if (value.codePointCount(0, value.length) <= limit) value else value.substring(0, value.offsetByCodePoints(0, limit))
}

/** Page-local state only. Neither photo nor any free text is included in a translation, chat or lookup. */
internal data class ShopComparison<Photo : Any>(
    val original: Photo? = null,
    val reference: Photo? = null,
    val category: ShopCategory = ShopCategory.General,
    val specs: Map<ShopSpec, String> = emptyMap(),
    val matches: Map<ShopSpec, ShopMatch> = emptyMap(),
    val quote: String = "",
    val referenceQuote: String = "",
    val source: String = "",
    val note: String = "",
    val terms: Map<ShopTerm, ShopAnswer> = emptyMap(),
    val returns: String = "",
    val delivery: LocalDate? = null,
) {
    val paired get() = original != null && reference != null

    fun replaceOriginal(photo: Photo?) = ShopComparison(original = photo)

    fun replaceReference(parent: Photo, photo: Photo?): ShopComparison<Photo> {
        if (original !== parent) return this
        return copy(reference = photo, matches = emptyMap(), referenceQuote = "", source = "",
            terms = emptyMap(), returns = "", delivery = null)
    }

    fun edit(key: ShopSpec, raw: String): ShopComparison<Photo> {
        val value = shopText(raw, 64)
        if (specs[key] == value) return this
        return copy(specs = specs + (key to value), matches = matches - key)
    }

    fun mark(key: ShopSpec, state: ShopMatch): ShopComparison<Photo> {
        if (!paired || state == ShopMatch.Match && specs[key].isNullOrBlank()) return this
        return copy(matches = matches + (key to state))
    }

    val differing get() = ShopSpec.entries.filter { matches[it] == ShopMatch.Different }
    val missing get() = ShopSpec.entries.filter {
        it != ShopSpec.Accessories && matches[it] != ShopMatch.Different &&
            (matches[it] != ShopMatch.Match || specs[it].isNullOrBlank())
    }
    val outcome get() = when {
        !paired -> ShopOutcome.Incomplete
        differing.isNotEmpty() -> ShopOutcome.Different
        missing.isNotEmpty() -> ShopOutcome.Incomplete
        else -> ShopOutcome.Candidate
    }

    val difference: BigDecimal?
        get() {
            if (!paired) return null
            val store = shopCny(quote) ?: return null
            val other = shopCny(referenceQuote) ?: return null
            return store - other
        }

    fun inquiryLead(barcode: String?): String {
        val item = ShopSpec.entries.filter { it != ShopSpec.Accessories }.mapNotNull { key ->
            val limit = if (key == ShopSpec.Brand || key == ShopSpec.Model) 32 else 24
            specs[key]?.let { shopText(it, limit).trim().ifEmpty { null } }
        }.joinToString(" ").ifEmpty { barcode?.let { "条码 $it" }.orEmpty() }
        val quoteLine = shopCny(quote)?.let { "报价 ¥${it.toPlainString()}" }
        val label = listOfNotNull(item.ifBlank { null }, quoteLine).joinToString(" · ")
        return if (label.isBlank()) "您好，我想确认这件商品：" else "您好，我想确认：$label"
    }

    override fun toString() = "ShopComparison"
}

internal val shopQuestions = listOf(
    "是否有官方小票或正规发票？" to "Is an official receipt or invoice included?",
    "这个价格是否含税？能否办理退税？" to "Is tax included? Is a tax refund available?",
    "是否支持国际保修或官方保修？" to "Is there an international or official warranty?",
    "退换货期限和条件是什么？" to "What are the time limits and conditions for returns or exchanges?",
)
