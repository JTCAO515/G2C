package cn.go2china.android.hk.tools

import android.graphics.Paint
import androidx.compose.foundation.*
import androidx.compose.foundation.gestures.detectTapGestures
import androidx.compose.foundation.gestures.detectTransformGestures
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.StrokeCap
import androidx.compose.ui.graphics.drawscope.Stroke
import androidx.compose.ui.graphics.nativeCanvas
import androidx.compose.ui.input.pointer.pointerInput
import androidx.compose.ui.unit.dp

@Composable
internal fun Toolkit.MetroGuide() {
    var city by remember { mutableStateOf("beijing") }
    Bundled("cities", { data ->
        data.asJsonArray.associate { it.asJsonArray[0].asString to it.asJsonArray[if (zh) 1 else 2].asString }
    }) { names ->
        Choice(t("城市", "City"), city, names.keys.toList(), title = names::getValue) { city = it }
        Bundled("metro/$city", { Network(it.asJsonObject, zh) }) { map ->
            var selected by remember { mutableStateOf<Stop?>(null) }
            var start by remember { mutableStateOf<Stop?>(null) }
            var line by remember { mutableStateOf<Line?>(null) }
            var query by remember { mutableStateOf("") }
            fun Stop.name() = if (this@MetroGuide.zh) this.zh else "$en · ${this.zh}"
            val route = remember(selected, start) {
                start?.let { a -> selected?.let { b -> map.route(a.id, b.id) } }
            }
            Choice(t("线路", "Line"), line?.id.orEmpty(), listOf("") + map.lines.map { it.id },
                title = { id -> map.lines.find { it.id == id }?.name ?: t("全部线路", "All lines") }) { id ->
                line = map.lines.find { it.id == id }
                selected = null
                query = ""
            }
            OutlinedTextField(query, { query = it }, Modifier.fillMaxWidth(), label = { Text(t("查车站", "Find a station")) },
                shape = RoundedCornerShape(16.dp), singleLine = true)
            if (query.isNotBlank() || line != null) {
                val matching = remember(query, line) { map.find(query, line) }
                if (matching.isEmpty()) Note(t("请换个站名或线路。", "Try another station or line."))
                Row(Modifier.horizontalScroll(rememberScrollState()), horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                    matching.take(50).forEach { station ->
                        FilterChip(selected == station, { selected = station }, { Text(station.name()) })
                    }
                }
                if (matching.size > 50) Note(t("显示前 50 站，请继续输入站名。", "Showing 50 stations. Type more to refine."))
            }
            Diagram(map, selected, line, route.orEmpty()) { selected = it }
            Note(t("双指缩放，点站选中。线路与站点参考 ", "Pinch to zoom. Tap a stop. Network source · ") + map.credit)
            start?.let { a ->
                TextButton({ start = null }) { Text(t("起点 ", "From ") + a.name() + "  ×") }
            }
            selected?.let { stop ->
                Section(stop.name())
                Text(map.at(stop.id).joinToString(" · ") { it.name })
                if (start != null && start != stop) {
                    if (route == null) Note(t("随包图中没有连通线路。", "No connection on this map."))
                    else {
                        val steps = route.filterIndexed { i, leg -> i == 0 || leg.line != route[i - 1].line }
                        Note(t("按站数计算，共 ${route.size} 站。请核对运营公告及方向。",
                            "Fewest stops · ${route.size}. Verify service and direction at the station."))
                        for (leg in steps) Text(map.stops.getValue(leg.from).name() + " → " + leg.line.name)
                        Text("→ " + stop.name())
                    }
                }
                OutlinedButton({ start = stop; query = ""; line = null }) { Text(t("设为起点，再选终点", "Start here, then pick destination")) }
                if (stop.nearby) Entry(t("车站周边", "Near this station"), t("步行圈参考 · 800 米", "Within 800 m")) {
                    if (client.isCurrent()) path.add(Route(Page.Request, Tool.Metro,
                        mapOf(Field.Station to stop.id, Field.MetroCity to map.city), stationName = stop.name()))
                } else Note(t("此站没有可用的周边查询。", "Nearby search unavailable at this station."))
            }
            Entry(t("输入已有车站编号", "Already have a station ID?")) { request(Tool.Metro, Field.MetroCity to city) }
        }
    }
}

@Composable
private fun Toolkit.Diagram(map: Network, selected: Stop?, line: Line?, route: List<Leg>, select: (Stop) -> Unit) {
    var zoom by remember { mutableFloatStateOf(1f) }
    var pan by remember { mutableStateOf(Offset.Zero) }
    val ink = MaterialTheme.colorScheme.onSurface
    val paper = MaterialTheme.colorScheme.surface
    val colors = remember(map) { map.lines.associateWith { Color(android.graphics.Color.parseColor(it.color)) } }
    val routePairs = remember(route) { route.flatMap { listOf(it.from to it.to, it.to to it.from) }.toSet() }
    val bg = remember { Paint().apply { color = 0xeaffffff.toInt() } }
    val center = Offset(map.width / 2f, map.height / 2f)
    fun point(stop: Stop, middle: Offset, ratio: Float) =
        middle + pan + (Offset(stop.x, stop.y) - center) * (ratio * zoom)
    fun fit(w: Float, h: Float) = minOf(w / map.width, h / map.height) * .94f
    val text = remember { Paint(Paint.ANTI_ALIAS_FLAG) }
    Canvas(Modifier.fillMaxWidth().height(270.dp).clip(RoundedCornerShape(18.dp))
        .background(MaterialTheme.colorScheme.surfaceContainerLow)
        .pointerInput(map) {
            detectTransformGestures { centroid, move, change, _ ->
                val next = (zoom * change).coerceIn(1f, 14f)
                val focal = centroid - Offset(size.width / 2f, size.height / 2f)
                val offset = focal + move - (focal - pan) * (next / zoom)
                val dx = (next - 1) * size.width / 2f
                val dy = (next - 1) * size.height / 2f
                pan = Offset(offset.x.coerceIn(-dx, dx), offset.y.coerceIn(-dy, dy))
                zoom = next
            }
        }.pointerInput(map, line) {
            detectTapGestures { tap ->
                val middle = Offset(size.width / 2f, size.height / 2f)
                val ratio = fit(middle.x * 2, middle.y * 2)
                fun distance(stop: Stop) = (point(stop, middle, ratio) - tap).getDistance()
                map.find("", line).minByOrNull(::distance)?.takeIf { distance(it) < 24.dp.toPx() }?.let(select)
            }
        }) {
        val middle = Offset(size.width / 2f, size.height / 2f)
        val ratio = fit(size.width, size.height)
        fun pos(id: String) = point(map.stops.getValue(id), middle, ratio)
        for (leg in map.legs) {
            val highlighted = if (routePairs.isEmpty()) line == null || leg.line == line else leg.from to leg.to in routePairs
            drawLine(colors.getValue(leg.line).copy(alpha = if (highlighted) 1f else .16f),
                pos(leg.from), pos(leg.to), if (highlighted) 2.5.dp.toPx() else 1.dp.toPx(), StrokeCap.Round)
        }
        text.textSize = 12.dp.toPx()
        text.color = android.graphics.Color.rgb(53, 38, 55)
        val occupied = mutableListOf<android.graphics.RectF>()
        for (stop in map.stops.values) {
            val position = pos(stop.id)
            if (position.x !in 0f..size.width || position.y !in 0f..size.height) continue
            val lines = map.at(stop.id)
            if (stop != selected && line != null && line !in lines) continue
            val radius = (if (stop == selected) 6 else if (lines.size > 1) 3 else 1).dp.toPx()
            drawCircle(paper, radius, position)
            drawCircle(ink, radius, position, style = Stroke(1.dp.toPx()))
            if (stop != selected && zoom < 2f && lines.size < 2 && line == null) continue
            val label = if (zh) stop.zh else stop.en
            val rect = android.graphics.RectF(position.x + radius, position.y - text.textSize,
                position.x + radius + text.measureText(label), position.y + text.textSize * .3f)
            if (rect.right < size.width && rect.top > 0 && occupied.none { android.graphics.RectF.intersects(it, rect) }) {
                drawContext.canvas.nativeCanvas.drawRect(rect, bg)
                drawContext.canvas.nativeCanvas.drawText(label, rect.left, position.y, text)
                occupied.add(rect)
            }
        }
    }
    Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.SpaceBetween) {
        TextButton({ zoom = maxOf(1f, zoom / 2); pan = if (zoom == 1f) Offset.Zero else pan / 2f }) { Text("−") }
        TextButton({ zoom = 1f; pan = Offset.Zero }) { Text(t("全图", "Fit map")) }
        TextButton({ val next = minOf(14f, zoom * 2f); pan *= next / zoom; zoom = next }) { Text("+") }
    }
}
