package cn.go2china.android.hk.tools.picks

import cn.go2china.android.hk.tools.*
import cn.go2china.android.journey.response
import java.text.Collator
import java.util.Locale

internal const val PICKS_FILE = "tf105h/LioPlaces.v1.json"

internal data class Label(val zh: String, val en: String) {
    operator fun invoke(chinese: Boolean) = if (chinese) zh else en
}

internal enum class Category(val title: Label) {
    ForYou(Label("为你推荐", "For you")),
    Hotels(Label("酒店", "Hotels")),
    Food(Label("美食", "Food")),
    Sights(Label("景点", "Sights")),
}

internal val cities = linkedMapOf(
    "beijing" to Label("北京", "Beijing"), "shanghai" to Label("上海", "Shanghai"),
    "guangzhou" to Label("广州", "Guangzhou"), "shenzhen" to Label("深圳", "Shenzhen"),
    "chengdu" to Label("成都", "Chengdu"), "chongqing" to Label("重庆", "Chongqing"),
    "guilin" to Label("桂林", "Guilin"), "hangzhou" to Label("杭州", "Hangzhou"),
    "kunming" to Label("昆明", "Kunming"), "nanjing" to Label("南京", "Nanjing"),
    "qingdao" to Label("青岛", "Qingdao"), "suzhou" to Label("苏州", "Suzhou"),
    "xiamen" to Label("厦门", "Xiamen"), "xian" to Label("西安", "Xi’an"),
)

internal val kinds = mapOf(
    "hotel" to Label("酒店", "Hotel"), "international_brand" to Label("国际连锁", "International brand"),
    "local_cuisine" to Label("本地菜", "Local cuisine"), "local_restaurant" to Label("本地餐馆", "Local restaurant"),
    "western" to Label("西餐", "Western"), "halal" to Label("清真", "Halal"),
    "vegetarian" to Label("素食", "Vegetarian"), "history" to Label("历史古迹", "Historic site"),
    "museum" to Label("博物馆", "Museum"), "park" to Label("公园", "Park"),
    "street" to Label("街区", "Street"), "landmark" to Label("地标", "Landmark"),
    "experience" to Label("体验", "Experience"),
)

internal val bands = linkedMapOf(
    "<500" to Label("¥500 以下", "Under ¥500"),
    "500-1000" to Label("¥500–1000", "¥500–1,000"),
    "1000-2000" to Label("¥1000–2000", "¥1,000–2,000"),
    ">2000" to Label("¥2000 以上", "Over ¥2,000"),
)

internal class Pick(
    val id: String, val category: Category, val city: String, val kind: String,
    val name: Label, val intro: Label, val band: String?, val thumbnail: String?,
    val backup: Boolean, val rank: Int?,
) {
    fun guidePrice(zh: Boolean) = band?.let { (if (zh) "参考 " else "Guide ") + bands.getValue(it)(zh) }

    fun comparison(first: Pick, zh: Boolean): String? {
        if (band == null || first.band == null || band == first.band) return null
        return if (bands.keys.indexOf(band) < bands.keys.indexOf(first.band)) {
            if (zh) "参考价位更低" else "Lower guide price"
        } else {
            if (zh) "参考价位更高" else "Higher guide tier"
        }
    }
}

private val placeId = Regex("pl_[a-z0-9_]{1,100}")

// Projection of 105's g2c-places-app.1. No map identifiers, coordinates, sample pack or remote overlays.
internal fun readPicks(bytes: ByteArray, artwork: Set<String>): List<Pick> {
    val doc = response(bytes)
    doc.expect("version", "g2c-places-app.1")
    val seen = mutableSetOf<String>()
    return doc.rows("places", 1000).mapNotNull { row ->
        val id = row.text("id")
        require(placeId.matches(id) && seen.add(id))
        val category = when (row.text("category")) {
            "hotel" -> Category.Hotels
            "food" -> Category.Food
            "attraction" -> Category.Sights
            else -> throw IllegalArgumentException("Unknown picks category")
        }
        if (category == Category.Hotels && !row.field("accepts_foreigners").isJsonNull &&
            !row.flag("accepts_foreigners")) return@mapNotNull null
        val city = row.text("city")
        val kind = row.text("kind")
        val tier = row.text("tier")
        val band = row.optional("price_band")
        require(city in cities && kind in kinds && tier in setOf("main", "backup"))
        require(band == null || (category == Category.Hotels && band in bands))
        Pick(
            id, category, city, kind,
            Label(row.text("name_zh"), row.text("name_en")),
            Label(row.text("intro_short_zh"), row.text("intro_short_en")),
            band, row.optional("thumb")?.takeIf { it == id + "_thumb.png" }
                ?.removeSuffix(".png")?.plus(".jpg")?.takeIf { it in artwork },
            tier == "backup", row.field("rank").takeUnless { it.isJsonNull }?.integer(1..Int.MAX_VALUE),
        )
    }.sortedWith(compareBy({ it.backup }, { it.rank ?: Int.MAX_VALUE }, { it.id }))
}

internal data class Selection(
    val category: Category, val city: String? = null, val kind: String? = null,
    val band: String? = null, val keyword: String = "", val byName: Boolean = false,
    val recommendedOnly: Boolean = false,
) {
    fun changeCity(value: String?) = copy(city = value, kind = null)

    fun inCategory(pick: Pick) = category == Category.ForYou || pick.category == category

    fun inCity(pick: Pick) = inCategory(pick) && (city == null || city == pick.city)

    fun results(places: List<Pick>, zh: Boolean): List<Pick> {
        val term = keyword.trim()
        // 105 has no bundled editorial overlay. Main tier or foreign-guest eligibility is not a badge.
        if (category == Category.Hotels && recommendedOnly) return emptyList()
        val matches = places.filter { pick ->
            inCity(pick) && when (category) {
                Category.Hotels -> (band == null || pick.band == band) &&
                    (term.isEmpty() || pick.name.zh.contains(term, true) || pick.name.en.contains(term, true))
                Category.Food, Category.Sights -> kind == null || kind == pick.kind
                Category.ForYou -> true
            }
        }
        if (!byName || category == Category.ForYou) return matches
        val collator = Collator.getInstance(if (zh) Locale.CHINA else Locale.ENGLISH)
        return matches.sortedWith(compareBy<Pick, String>(collator) { it.name(zh) }.thenBy { it.id })
    }
}

internal fun Pick.question(zh: Boolean): String {
    val cityName = cities.getValue(city)(zh)
    if (category == Category.Food) {
        return if (zh) "我在考虑去${cityName}的${name.zh}，能帮我用中文点餐吗？"
            else "Could you help me order in Chinese at ${name.en} in $cityName?"
    }
    return if (zh) "我想去${cityName}的${name.zh}，出发前有哪些需要确认的事？"
        else "I’m interested in ${name.en} in $cityName. What should I check before I go?"
}
