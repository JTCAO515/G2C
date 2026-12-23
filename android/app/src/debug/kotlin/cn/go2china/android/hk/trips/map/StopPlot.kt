package cn.go2china.android.hk.trips.map

import androidx.compose.foundation.*
import androidx.compose.foundation.gestures.detectTransformGestures
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clipToBounds
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.input.pointer.pointerInput
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.semantics.*
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.*
import androidx.compose.ui.zIndex
import kotlin.math.roundToInt

// LioTripMapPalette light day slots in itinerary order.
private val dayColors = listOf(0xFFC0352B, 0xFF2B5EA7, 0xFF145C42, 0xFF8A3F8F, 0xFF866116, 0xFF4F6272)

@Composable
internal fun StopNumber(stop: MapStop, selected: Boolean = false, count: Int = 1) {
    val color = if (count > 1) MaterialTheme.colorScheme.primary else Color(dayColors[(stop.point.day - 1) % dayColors.size])
    val ring = if (selected) Modifier.border(2.dp, color, CircleShape) else Modifier
    Box(ring.padding(4.dp).background(color, CircleShape).size(32.dp), contentAlignment = Alignment.Center) {
        Text(if (count > 1) "×$count" else stop.number.toString(), color = Color.White, fontWeight = FontWeight.Bold,
            fontSize = with(LocalDensity.current) { 14.dp.toSp() })
    }
}

@Composable
internal fun StopPlot(
    stops: List<MapStop>, zh: Boolean, modifier: Modifier,
    selected: MapStop? = null, centerSelection: Boolean = false, onTap: ((List<MapStop>) -> Unit)? = null,
) {
    val ink = MaterialTheme.colorScheme.primary
    val density = LocalDensity.current
    val interactive = onTap != null
    Row(modifier.background(MaterialTheme.colorScheme.primaryContainer.copy(alpha = .57f)),
        verticalAlignment = Alignment.CenterVertically) {
        var view by remember(stops) { mutableStateOf(Viewport()) }
        val inset = if (interactive) Modifier else Modifier.padding(bottom = 36.dp, end = 48.dp)
        BoxWithConstraints(Modifier.fillMaxHeight().weight(1f).then(inset).clipToBounds()) {
            val width = constraints.maxWidth.toFloat()
            val height = constraints.maxHeight.toFloat()
            val padding = with(density) { 56.dp.toPx() }
            val pins = remember(stops, width, height, padding) {
                fitPins(stops, (width - padding).coerceAtLeast(0f), (height - padding).coerceAtLeast(0f))
            }
            LaunchedEffect(pins, selected, centerSelection) {
                if (centerSelection) pins.firstOrNull { it.stop == selected }?.let { view = view.centered(it) }
            }
            val gestures = if (!interactive) Modifier else Modifier.pointerInput(width, height) {
                detectTransformGestures { focus, pan, factor, _ ->
                    view = view.transform(factor, pan.x, pan.y, focus.x - width / 2, focus.y - height / 2, width, height)
                }
            }
            Box(Modifier.fillMaxSize().then(gestures), contentAlignment = Alignment.Center) {
                Canvas(Modifier.fillMaxSize()) {
                    val step = 20.dp.toPx()
                    var x = (center.x + view.x) % step
                    while (x < size.width) {
                        var y = (center.y + view.y) % step
                        while (y < size.height) {
                            drawCircle(ink.copy(alpha = .16f), 1.dp.toPx(), Offset(x, y))
                            y += step
                        }
                        x += step
                    }
                }
                val spacing = with(density) { 48.dp.roundToPx() } / view.zoom
                val groups = remember(pins, selected, spacing) { groupPins(pins, selected, spacing) }
                for ((pin, members) in groups) key(pin.stop.point.id) {
                    val active = selected == pin.stop
                    val p = pin.stop.point
                    val touch = if (onTap == null) Modifier else Modifier
                        .clickable(role = Role.Button) { onTap(members) }
                        .semantics {
                            this.selected = active
                            contentDescription = when {
                                members.size > 1 && zh -> "${members.size} 个地点，点按选择"
                                members.size > 1 -> "${members.size} stops, tap to choose"
                                zh -> "第 ${p.day} 天，第 ${pin.stop.number} 站，${p.name}"
                                else -> "Day ${p.day}, stop ${pin.stop.number}, ${p.name}"
                            }
                        }
                    Box(Modifier.offset {
                        IntOffset((pin.x * view.zoom + view.x).roundToInt(), (pin.y * view.zoom + view.y).roundToInt())
                    }.then(if (active) Modifier.zIndex(1f) else Modifier).size(48.dp).then(touch),
                        contentAlignment = Alignment.Center) {
                        Surface(shape = CircleShape, color = Color.White, shadowElevation = if (active) 5.dp else 2.dp) {
                            StopNumber(pin.stop, active, members.size)
                        }
                    }
                }
            }
            if (interactive) Text(if (zh) "↑ 北" else "↑ N", Modifier.padding(6.dp),
                color = ink, style = MaterialTheme.typography.labelSmall)
        }
        if (interactive) {
            Surface(Modifier.padding(end = 6.dp), shape = RoundedCornerShape(24.dp), shadowElevation = 2.dp) {
                Column(Modifier.verticalScroll(rememberScrollState())) {
                    IconButton({ view = Viewport() }) {
                        ExpandIcon(Modifier.semantics { contentDescription = if (zh) "显示全图" else "Fit all" })
                    }
                    IconButton({ view = view.zoomBy(2f) }, enabled = view.zoom < Viewport.MAX_ZOOM) {
                        Text("+", Modifier.clearAndSetSemantics { contentDescription = if (zh) "放大" else "Zoom in" }, fontSize = 24.sp)
                    }
                    IconButton({ view = view.zoomBy(.5f) }, enabled = view.zoom > 1f) {
                        Text("−", Modifier.clearAndSetSemantics { contentDescription = if (zh) "缩小" else "Zoom out" }, fontSize = 24.sp)
                    }
                }
            }
        }
    }
}

@Composable
internal fun ExpandIcon(modifier: Modifier) {
    val ink = MaterialTheme.colorScheme.primary
    Canvas(modifier.size(20.dp)) {
        val edge = size.width * .4f
        val stroke = 2.dp.toPx()
        val end = Offset(size.width, size.height)
        drawLine(ink, Offset.Zero, end, stroke)
        for (side in listOf(Offset(edge, 0f), Offset(0f, edge))) {
            drawLine(ink, Offset.Zero, side, stroke)
            drawLine(ink, end, end - side, stroke)
        }
    }
}
