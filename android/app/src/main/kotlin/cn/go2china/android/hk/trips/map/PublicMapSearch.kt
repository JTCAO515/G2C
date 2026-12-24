package cn.go2china.android.hk.trips.map

import cn.go2china.android.hk.trips.list
import cn.go2china.android.hk.trips.param
import cn.go2china.android.journey.response
import cn.go2china.android.journey.text

// Only the shipped Picks catalogue can supply the outgoing text. Journey names are lookup keys,
// never query fragments. Cities use the 105 Picks identifiers, including the Xi'an UI spelling.
private val cities = mapOf(
    "beijing" to "北京", "shanghai" to "上海", "guangzhou" to "广州", "shenzhen" to "深圳",
    "chengdu" to "成都", "chongqing" to "重庆", "guilin" to "桂林", "hangzhou" to "杭州",
    "kunming" to "昆明", "nanjing" to "南京", "qingdao" to "青岛", "suzhou" to "苏州",
    "xiamen" to "厦门", "xian" to "西安",
)

internal class PublicMapSearch private constructor(val city: String, val name: String) {
    // Android geo text search uses a fixed 0,0 placeholder. Do not pass GCJ-02 as a GPS point.
    fun openConfirmed(packageName: String, probe: Boolean, launch: (String) -> Boolean): Boolean {
        if (probe || packageName != "cn.go2china.android.sandbox.hk") return false
        return launch("geo:0,0?q=" + "$city $name".param())
    }

    class Catalog(bytes: ByteArray) {
        private val entries = response(bytes).apply {
            require(text("version") == "g2c-places-app.1")
        }.list("places").mapNotNull { row ->
            when (row.text("category")) {
                "food", "attraction" -> {
                    val city = row.text("city")
                    val zh = cities[city] ?: return@mapNotNull null
                    Entry(city, row.text("name_en"), PublicMapSearch(zh, row.text("name_zh")))
                }
                else -> null
            }
        }

        fun find(stop: MapStop): PublicMapSearch? {
            if (stop.position == null) return null
            val city = stop.point.city ?: return null
            val name = stop.point.name
            return entries.singleOrNull {
                val matchesCity = city == it.search.city || city.equals(it.cityId, ignoreCase = true) ||
                    (it.cityId == "xian" && city in setOf("Xi'an", "Xi’an"))
                matchesCity && (name == it.search.name || name == it.english)
            }?.search
        }

        private class Entry(val cityId: String, val english: String, val search: PublicMapSearch)
    }
}
