package cn.go2china.android.hk.tools

import com.google.gson.JsonObject
import java.util.ArrayDeque

/** City diagrams, not geographic coordinates. The service resolves stations by immutable ID. */
internal class Stop(val id: String, val zh: String, val en: String, val x: Float, val y: Float, val nearby: Boolean)
internal class Line(val id: String, val name: String, val color: String, val segments: List<List<String>>)
internal class Leg(val from: String, val to: String, val line: Line)
internal class Network(raw: JsonObject, zh: Boolean) {
    val city = raw.text("city")
    val width = raw.block("canvas").field("width").asFloat
    val height = raw.block("canvas").field("height").asFloat
    private val lang = if (zh) "ZH" else "EN"
    val credit = raw.block("source").let {
        (it.optional("provider$lang") ?: it.text("operator$lang")) + " · " + it.text("checkedOn")
    }
    val stops = raw.field("stations").asJsonArray.map { item ->
        val row = item.asJsonObject
        Stop(row.text("id"), row.text("nameZH"), row.text("nameEN"),
            row.field("x").asFloat, row.field("y").asFloat, row.flag("nearby"))
    }.associateBy { it.id }
    val lines = raw.field("lines").asJsonArray.map { item ->
        val row = item.asJsonObject
        val pieces = row.field("segments").asJsonArray
        Line(row.text("id"), row.text("name$lang"), row.text("color"), pieces.map { part ->
            val ids = part.asJsonArray.map { it.asString }
            if (row.flag("loop") && pieces.size() == 1) ids + ids.first() else ids
        })
    }
    val legs = lines.flatMap { line -> line.segments.flatMap { it.zipWithNext { a, b -> Leg(a, b, line) } } }
    private val links = (legs + legs.map { Leg(it.to, it.from, it.line) }).groupBy { it.from }

    private val serving = links.mapValues { (_, legs) -> legs.map { it.line }.distinct() }
    fun at(id: String) = serving[id].orEmpty()
    fun find(text: String, line: Line?) = stops.values.filter {
        (line == null || line in at(it.id)) &&
            (it.zh.contains(text.trim()) || it.en.contains(text.trim(), ignoreCase = true) || it.id == text.trim())
    }

    /** Fewest stops on the published lines. No timetable, fares or operating status are inferred. */
    fun route(from: String, to: String): List<Leg>? {
        if (from !in stops || to !in stops || from == to) return null
        val parents = mutableMapOf<String, Leg>()
        val queue = ArrayDeque<String>()
        queue.add(from)
        while (queue.isNotEmpty()) {
            val here = queue.removeFirst()
            if (here == to) {
                val route = mutableListOf<Leg>()
                var key = to
                while (key != from) {
                    val leg = parents.getValue(key)
                    route += leg
                    key = leg.from
                }
                return route.asReversed()
            }
            for (leg in links[here].orEmpty()) if (leg.to != from && leg.to !in parents) {
                parents[leg.to] = leg
                queue.add(leg.to)
            }
        }
        return null
    }
}
