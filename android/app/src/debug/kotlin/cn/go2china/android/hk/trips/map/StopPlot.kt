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
import androidx.compose.ui.draw.shadow
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.PathEffect
import androidx.compose.ui.graphics.StrokeCap
import androidx.compose.ui.input.pointer.pointerInput
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.semantics.*
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.*
import androidx.compose.ui.zIndex
import java.util.Locale
import kotlin.math.roundToInt

// LioTripMapPalette light day slots in itinerary order.
private val dayColors = listOf(0xFFC0352B, 0xFF2B5EA7, 0xFF145C42, 0xFF8A3F8F, 0xFF866116, 0xFF4F6272)

internal fun dayColor(day: Int): Color = Color(dayColors[((day - 1).coerceAtLeast(0)) % dayColors.size])

@Composable
internal fun StopNumber(stop: MapStop, selected: Boolean = false, count: Int = 1) {
    val color = if (count > 1) MaterialTheme.colorScheme.primary else dayColor(stop.point.day)
    val ring = if (selected) Modifier.border(2.5.dp, color, CircleShape) else Modifier
    Box(ring.padding(3.dp).background(color, CircleShape).size(30.dp), contentAlignment = Alignment.Center) {
        Text(
            if (count > 1) "×$count" else stop.number.toString(),
            color = Color.White,
            fontWeight = FontWeight.Bold,
            fontSize = with(LocalDensity.current) { 13.dp.toSp() },
            maxLines = 1,
        )
    }
}

// Pure geometry helpers for non-overlapping graticule labels and pin captions.
internal data class PlotLabelRect(val left: Float, val top: Float, val right: Float, val bottom: Float) {
    fun isFinite(): Boolean =
        left.isFinite() && top.isFinite() && right.isFinite() && bottom.isFinite()

    fun overlapArea(other: PlotLabelRect): Float {
        if (!isFinite() || !other.isFinite()) return 0f
        if (right <= left || bottom <= top || other.right <= other.left || other.bottom <= other.top) return 0f
        val dx = minOf(right, other.right) - maxOf(left, other.left)
        val dy = minOf(bottom, other.bottom) - maxOf(top, other.top)
        return if (dx > 0f && dy > 0f) dx * dy else 0f
    }

    fun overlaps(other: PlotLabelRect): Boolean = overlapArea(other) > 0f
}

internal enum class CaptionPlacement { Below, Above, Hidden }

internal fun shouldShowMeridianLabel(
    offsetPx: Float,
    canvasWidthPx: Float,
    leftCornerAvoidPx: Float,
    rightMarginPx: Float,
): Boolean {
    if (!offsetPx.isFinite() || !canvasWidthPx.isFinite() || !leftCornerAvoidPx.isFinite() || !rightMarginPx.isFinite()) {
        return false
    }
    if (canvasWidthPx <= 0f) return false
    val maxOffset = canvasWidthPx - rightMarginPx
    return maxOffset >= leftCornerAvoidPx && offsetPx in leftCornerAvoidPx..maxOffset
}

internal fun shouldShowParallelLabel(
    offsetPx: Float,
    canvasHeightPx: Float,
    topCompassAvoidPx: Float,
    bottomScaleAvoidPx: Float,
): Boolean {
    if (!offsetPx.isFinite() || !canvasHeightPx.isFinite() || !topCompassAvoidPx.isFinite() || !bottomScaleAvoidPx.isFinite()) {
        return false
    }
    if (canvasHeightPx <= 0f) return false
    val maxOffset = canvasHeightPx - bottomScaleAvoidPx
    return maxOffset >= topCompassAvoidPx && offsetPx in topCompassAvoidPx..maxOffset
}

internal fun chooseCaptionPlacement(
    centerX: Float,
    centerY: Float,
    captionWidthPx: Float,
    captionHeightPx: Float,
    pinOffsetPx: Float,
    canvasWidthPx: Float,
    canvasHeightPx: Float,
    occupied: List<PlotLabelRect>,
    required: Boolean,
): Pair<CaptionPlacement, PlotLabelRect?> {
    if (!centerX.isFinite() || !centerY.isFinite() ||
        !captionWidthPx.isFinite() || !captionHeightPx.isFinite() ||
        !pinOffsetPx.isFinite() || !canvasWidthPx.isFinite() || !canvasHeightPx.isFinite()
    ) {
        return CaptionPlacement.Hidden to null
    }
    if (captionWidthPx <= 0f || captionHeightPx <= 0f || canvasWidthPx <= 0f || canvasHeightPx <= 0f) {
        return CaptionPlacement.Hidden to null
    }
    val validOccupied = occupied.filter { it.isFinite() }
    fun rectAt(yOffset: Float): PlotLabelRect {
        val halfW = captionWidthPx / 2f
        val left = (centerX - halfW).coerceIn(2f, (canvasWidthPx - captionWidthPx - 2f).coerceAtLeast(2f))
        val top = centerY + yOffset - captionHeightPx / 2f
        return PlotLabelRect(left, top, left + captionWidthPx, top + captionHeightPx)
    }
    val below = rectAt(pinOffsetPx)
    val belowInBounds = below.top >= 2f && below.bottom <= canvasHeightPx - 2f
    val belowOverlap = validOccupied.sumOf { it.overlapArea(below).toDouble() }
    if (belowInBounds && belowOverlap == 0.0) return CaptionPlacement.Below to below
    val above = rectAt(-pinOffsetPx)
    val aboveInBounds = above.top >= 2f && above.bottom <= canvasHeightPx - 2f
    val aboveOverlap = validOccupied.sumOf { it.overlapArea(above).toDouble() }
    if (aboveInBounds && aboveOverlap == 0.0) return CaptionPlacement.Above to above
    if (required) {
        return if (aboveOverlap < belowOverlap || (!belowInBounds && aboveInBounds)) {
            CaptionPlacement.Above to above
        } else {
            CaptionPlacement.Below to below
        }
    }
    return CaptionPlacement.Hidden to null
}

@Composable
internal fun StopPlot(
    stops: List<MapStop>,
    zh: Boolean,
    modifier: Modifier,
    selected: MapStop? = null,
    centerSelection: Boolean = false,
    requestedZoomViewport: Viewport? = null,
    onViewportConsumed: () -> Unit = {},
    userLocation: TripLocationState.Resolved? = null,
    showsUserDot: Boolean = false,
    onLocateClick: (() -> Unit)? = null,
    onTap: ((PinCluster) -> Unit)? = null,
) {
    val ink = MaterialTheme.colorScheme.primary
    val surfaceColor = MaterialTheme.colorScheme.surface
    val onSurfaceVariant = MaterialTheme.colorScheme.onSurfaceVariant
    val density = LocalDensity.current
    val interactive = onTap != null
    val placedCount = remember(stops) { stops.count { it.position != null } }

    Row(
        modifier.background(MaterialTheme.colorScheme.surfaceContainerLowest),
        verticalAlignment = Alignment.CenterVertically,
    ) {
        var view by remember(stops) { mutableStateOf(Viewport()) }
        val inset = if (interactive) Modifier else Modifier.padding(bottom = 36.dp, end = 48.dp)
        BoxWithConstraints(Modifier.fillMaxHeight().weight(1f).then(inset).clipToBounds()) {
            val width = constraints.maxWidth.toFloat()
            val height = constraints.maxHeight.toFloat()
            val compactCanvas = height < with(density) { 260.dp.toPx() }
            val horizontalPadding = with(density) { if (interactive) 88.dp.toPx() else 44.dp.toPx() }
            val verticalPadding = with(density) {
                when {
                    !interactive -> 44.dp.toPx()
                    compactCanvas -> 96.dp.toPx()
                    else -> 136.dp.toPx()
                }
            }
            val projection = remember(stops, width, height, horizontalPadding, verticalPadding) {
                WebMercator.buildProjection(
                    stops,
                    (width - horizontalPadding).coerceAtLeast(0f),
                    (height - verticalPadding).coerceAtLeast(0f),
                )
            }
            val pins = projection?.pins.orEmpty()
            val routeLines = remember(stops, pins) { buildRouteLines(stops, pins) }
            val graticule = remember(projection, view, width, height) {
                projection?.let { WebMercator.graticuleFor(it, view, width, height, targetLines = if (interactive) 4 else 2) }
            }
            val scaleBar = remember(projection, view, height) {
                projection?.let {
                    WebMercator.scaleBarFor(it, view, height, with(density) { 112.dp.toPx() })
                }
            }

            LaunchedEffect(pins, selected, centerSelection) {
                if (centerSelection) pins.firstOrNull { it.stop == selected }?.let { view = view.centered(it) }
            }
            LaunchedEffect(requestedZoomViewport) {
                if (requestedZoomViewport != null) {
                    view = requestedZoomViewport
                    onViewportConsumed()
                }
            }

            val gestures = if (!interactive) Modifier else Modifier.pointerInput(width, height) {
                detectTransformGestures { focus, pan, factor, _ ->
                    view = view.transform(
                        factor,
                        pan.x,
                        pan.y,
                        focus.x - width / 2f,
                        focus.y - height / 2f,
                        width,
                        height,
                    )
                }
            }

            Box(Modifier.fillMaxSize().then(gestures), contentAlignment = Alignment.Center) {
                Canvas(Modifier.fillMaxSize()) {
                    // Subtle Web Mercator backdrop wash
                    drawRect(ink.copy(alpha = 0.045f))

                    // Geographic graticule (meridians & parallels)
                    graticule?.let { grid ->
                        val gridColor = ink.copy(alpha = if (interactive) 0.14f else 0.10f)
                        val strokeW = 1.dp.toPx()
                        for (m in grid.meridians) {
                            drawLine(gridColor, Offset(m.offsetPx, 0f), Offset(m.offsetPx, size.height), strokeW)
                        }
                        for (p in grid.parallels) {
                            drawLine(gridColor, Offset(0f, p.offsetPx), Offset(size.width, p.offsetPx), strokeW)
                        }
                    }

                    // Same-day stop order polylines with white casing (matching iOS LioMapKitTripLayer)
                    val casingW = (if (interactive) 6.5.dp else 4.5.dp).toPx()
                    val lineW = (if (interactive) 3.5.dp else 2.5.dp).toPx()
                    val dashEffect = PathEffect.dashPathEffect(floatArrayOf(10f, 8f), 0f)
                    for (line in routeLines) {
                        val from = Offset(
                            center.x + line.from.x * view.zoom + view.x,
                            center.y + line.from.y * view.zoom + view.y,
                        )
                        val to = Offset(
                            center.x + line.to.x * view.zoom + view.x,
                            center.y + line.to.y * view.zoom + view.y,
                        )
                        if (from == to) continue
                        drawLine(surfaceColor.copy(alpha = 0.92f), from, to, casingW, cap = StrokeCap.Round)
                        drawLine(
                            color = dayColor(line.day).copy(alpha = 0.85f),
                            start = from,
                            end = to,
                            strokeWidth = lineW,
                            cap = StrokeCap.Round,
                            pathEffect = if (line.skipsUnplaced) dashEffect else null,
                        )
                    }

                    // Optional user device location dot (WGS-84 raw fix, only when consented & Resolved)
                    if (showsUserDot && userLocation != null && projection != null) {
                        val ux = projection.screenX(userLocation.longitude, view, size.width)
                        val uy = projection.screenY(userLocation.latitude, view, size.height)
                        val mpp = WebMercator.metersPerPixel(
                            projection.basePixelsPerWorld,
                            view.zoom,
                            userLocation.latitude,
                        )
                        if (ux in -size.width..(size.width * 2) && uy in -size.height..(size.height * 2)) {
                            val accRadius = ((userLocation.accuracyMeters / mpp).toFloat())
                                .coerceIn(10.dp.toPx(), 120.dp.toPx())
                            drawCircle(Color(0xFF1A73E8).copy(alpha = 0.16f), accRadius, Offset(ux, uy))
                            drawCircle(Color.White, 8.dp.toPx(), Offset(ux, uy))
                            drawCircle(Color(0xFF1A73E8), 5.5.dp.toPx(), Offset(ux, uy))
                        }
                    }
                }

                // Graticule coordinate labels along top and left edges, clearing corner, compass and scale bar.
                if (interactive && graticule != null) {
                    val textStyle = MaterialTheme.typography.labelSmall.copy(fontSize = 10.sp)
                    val leftCornerAvoidPx = with(density) { 68.dp.toPx() }
                    val rightMarginPx = with(density) { 32.dp.toPx() }
                    val topCompassAvoidPx = with(density) { 60.dp.toPx() }
                    val bottomScaleAvoidPx = with(density) { 56.dp.toPx() }
                    for (m in graticule.meridians) {
                        val dpX = with(density) { (m.offsetPx - width / 2f).toDp() }
                        if (shouldShowMeridianLabel(m.offsetPx, width, leftCornerAvoidPx, rightMarginPx)) {
                            Text(
                                m.label,
                                modifier = Modifier
                                    .align(Alignment.TopCenter)
                                    .offset(x = dpX, y = 4.dp)
                                    .background(surfaceColor.copy(alpha = 0.78f), RoundedCornerShape(4.dp))
                                    .padding(horizontal = 2.dp),
                                color = onSurfaceVariant.copy(alpha = 0.9f),
                                style = textStyle,
                                maxLines = 1,
                            )
                        }
                    }
                    for (p in graticule.parallels) {
                        val dpY = with(density) { (p.offsetPx - height / 2f).toDp() }
                        if (shouldShowParallelLabel(p.offsetPx, height, topCompassAvoidPx, bottomScaleAvoidPx)) {
                            Text(
                                p.label,
                                modifier = Modifier
                                    .align(Alignment.CenterStart)
                                    .offset(x = 4.dp, y = dpY)
                                    .background(surfaceColor.copy(alpha = 0.78f), RoundedCornerShape(4.dp))
                                    .padding(horizontal = 2.dp),
                                color = onSurfaceVariant.copy(alpha = 0.9f),
                                style = textStyle,
                                maxLines = 1,
                            )
                        }
                    }
                }

                // Screen-pixel Euclidean clustering
                val clusterRadiusPx = with(density) { (if (interactive) 44.dp else 28.dp).toPx() }
                val clusters = remember(pins, selected, clusterRadiusPx, view.zoom) {
                    clusterPins(pins, selected, clusterRadiusPx, view.zoom)
                }

                // Pre-compute non-overlapping caption placements (active & larger clusters win priority).
                val captionPlacements = remember(clusters, selected, view, width, height, interactive, placedCount, scaleBar, compactCanvas, zh, density) {
                    if (!interactive) emptyMap() else with(density) {
                        val fixedOccupied = mutableListOf<PlotLabelRect>()
                        // Avoid top-left compass capsule
                        fixedOccupied += PlotLabelRect(0f, 0f, 68.dp.toPx(), 60.dp.toPx())
                        // Avoid bottom-left scale bar card (expanded margin on compact <260dp canvases)
                        if (scaleBar != null) {
                            val scaleW = maxOf(
                                scaleBar.widthPx + 32.dp.toPx(),
                                if (compactCanvas) 144.dp.toPx() else 128.dp.toPx(),
                            )
                            val scaleH = if (compactCanvas) 64.dp.toPx() else 58.dp.toPx()
                            fixedOccupied += PlotLabelRect(0f, height - scaleH, scaleW, height)
                        }
                        // Avoid overlapping any OTHER pin's circular badge (generous 24dp half-width clearance)
                        val pinHalfPx = 24.dp.toPx()
                        val pinBadges = clusters.associate { cluster ->
                            val cx = width / 2f + cluster.anchor.x * view.zoom + view.x
                            val cy = height / 2f + cluster.anchor.y * view.zoom + view.y
                            cluster.anchor.stop.point.id to PlotLabelRect(
                                cx - pinHalfPx,
                                cy - pinHalfPx,
                                cx + pinHalfPx,
                                cy + pinHalfPx,
                            )
                        }
                        val placedCaptions = mutableListOf<PlotLabelRect>()
                        val ordered = clusters.sortedWith(
                            compareByDescending<PinCluster> {
                                selected == it.anchor.stop || (it.members.size > 1 && it.members.any { m -> m == selected })
                            }.thenByDescending { it.members.size }
                        )
                        val captionH = 22.dp.toPx()
                        val pinOffset = 34.dp.toPx()
                        val result = mutableMapOf<String, CaptionPlacement>()
                        for (cluster in ordered) {
                            val pin = cluster.anchor
                            val stopId = pin.stop.point.id
                            val active = selected == pin.stop || (cluster.members.size > 1 && cluster.members.any { it == selected })
                            val eligible = placedCount <= 8 || active
                            if (!eligible) {
                                result[stopId] = CaptionPlacement.Hidden
                                continue
                            }
                            val text = if (cluster.members.size > 1) {
                                if (zh) "${cluster.members.size} 站 · ${pin.stop.point.name}"
                                else "${cluster.members.size} stops · ${pin.stop.point.name}"
                            } else pin.stop.point.name
                            val estWidth = minOf(152.dp.toPx(), (text.length * 6.5f + 18f).dp.toPx())
                            val cx = width / 2f + pin.x * view.zoom + view.x
                            val cy = height / 2f + pin.y * view.zoom + view.y
                            val occupiedForCluster = ArrayList<PlotLabelRect>(fixedOccupied.size + placedCaptions.size + pinBadges.size)
                            occupiedForCluster.addAll(fixedOccupied)
                            occupiedForCluster.addAll(placedCaptions)
                            for ((otherId, badgeRect) in pinBadges) {
                                if (otherId != stopId) occupiedForCluster.add(badgeRect)
                            }
                            val (placement, rect) = chooseCaptionPlacement(
                                centerX = cx,
                                centerY = cy,
                                captionWidthPx = estWidth,
                                captionHeightPx = captionH,
                                pinOffsetPx = pinOffset,
                                canvasWidthPx = width,
                                canvasHeightPx = height,
                                occupied = occupiedForCluster,
                                required = active,
                            )
                            result[stopId] = placement
                            if (rect != null && placement != CaptionPlacement.Hidden) {
                                placedCaptions += rect
                            }
                        }
                        result
                    }
                }

                for (cluster in clusters) key(cluster.anchor.stop.point.id) {
                    val pin = cluster.anchor
                    val members = cluster.members
                    val active = selected == pin.stop || (members.size > 1 && members.any { it == selected })
                    val p = pin.stop.point
                    val placement = captionPlacements[p.id] ?: CaptionPlacement.Hidden
                    val touch = if (onTap == null) Modifier else Modifier
                        .clickable(role = Role.Button) { onTap(cluster) }
                        .semantics {
                            this.selected = active
                            contentDescription = when {
                                members.size > 1 && cluster.isOverlappingExact && zh ->
                                    "${members.size} 个同坐标地点，点按选择"
                                members.size > 1 && cluster.isOverlappingExact ->
                                    "${members.size} stops at same coordinates, tap to choose"
                                members.size > 1 && zh ->
                                    "${members.size} 个邻近地点，点按查看或放大拆分"
                                members.size > 1 ->
                                    "${members.size} nearby stops, tap to choose or zoom in"
                                zh -> "第 ${p.day} 天，第 ${pin.stop.number} 站，${p.name}"
                                else -> "Day ${p.day}, stop ${pin.stop.number}, ${p.name}"
                            }
                        }

                    Box(
                        Modifier
                            .offset {
                                IntOffset(
                                    (pin.x * view.zoom + view.x).roundToInt(),
                                    (pin.y * view.zoom + view.y).roundToInt(),
                                )
                            }
                            .then(if (active) Modifier.zIndex(2f) else if (members.size > 1) Modifier.zIndex(1f) else Modifier),
                        contentAlignment = Alignment.Center,
                    ) {
                        Box(
                            Modifier.size(48.dp).then(touch),
                            contentAlignment = Alignment.Center,
                        ) {
                            Surface(
                                shape = CircleShape,
                                color = Color.White,
                                shadowElevation = if (active) 6.dp else 2.dp,
                            ) {
                                StopNumber(pin.stop, active, members.size)
                            }
                        }
                        if (placement != CaptionPlacement.Hidden) {
                            val captionText = if (members.size > 1) {
                                if (zh) "${members.size} 站 · ${p.name}" else "${members.size} stops · ${p.name}"
                            } else p.name
                            val yOffset = if (placement == CaptionPlacement.Above) (-34).dp else 34.dp
                            Surface(
                                modifier = Modifier
                                    .offset(y = yOffset)
                                    .widthIn(max = 152.dp)
                                    .shadow(2.dp, RoundedCornerShape(999.dp)),
                                shape = RoundedCornerShape(999.dp),
                                color = surfaceColor.copy(alpha = 0.94f),
                                border = BorderStroke(0.5.dp, ink.copy(alpha = 0.18f)),
                            ) {
                                Text(
                                    captionText,
                                    Modifier.padding(horizontal = 7.dp, vertical = 2.dp),
                                    style = MaterialTheme.typography.labelSmall.copy(fontSize = 10.sp),
                                    fontWeight = if (active) FontWeight.SemiBold else FontWeight.Medium,
                                    maxLines = 1,
                                    overflow = TextOverflow.Ellipsis,
                                )
                            }
                        }
                    }
                }
            }

            // North-up compass / reset button
            if (interactive) {
                Surface(
                    onClick = { view = Viewport() },
                    modifier = Modifier
                        .align(Alignment.TopStart)
                        .padding(start = 8.dp, top = 22.dp)
                        .zIndex(3f)
                        .semantics { contentDescription = if (zh) "正北朝上，点按重置视角" else "North up, tap to reset view" },
                    shape = CircleShape,
                    color = surfaceColor.copy(alpha = 0.92f),
                    shadowElevation = 2.dp,
                ) {
                    Row(
                        Modifier.padding(horizontal = 8.dp, vertical = 5.dp),
                        verticalAlignment = Alignment.CenterVertically,
                        horizontalArrangement = Arrangement.spacedBy(2.dp),
                    ) {
                        Text(
                            if (zh) "北" else "N",
                            color = ink,
                            style = MaterialTheme.typography.labelSmall,
                            fontWeight = FontWeight.Bold,
                        )
                        CompassArrow(ink)
                    }
                }

                // Dynamic metric scale bar + approximate slippy-map Z level
                scaleBar?.let { bar ->
                    val barDp = with(density) { bar.widthPx.toDp() }
                    Surface(
                        modifier = Modifier.align(Alignment.BottomStart).padding(8.dp).zIndex(3f),
                        shape = RoundedCornerShape(8.dp),
                        color = surfaceColor.copy(alpha = 0.92f),
                        border = BorderStroke(0.5.dp, ink.copy(alpha = 0.16f)),
                        shadowElevation = 1.dp,
                    ) {
                        Column(
                            Modifier.padding(horizontal = 8.dp, vertical = 4.dp),
                            verticalArrangement = Arrangement.spacedBy(2.dp),
                        ) {
                            Text(
                                "${bar.label} · Z${String.format(Locale.US, "%.1f", bar.zoomLevel)}",
                                style = MaterialTheme.typography.labelSmall.copy(fontSize = 10.sp),
                                color = onSurfaceVariant,
                                maxLines = 1,
                            )
                            Canvas(Modifier.width(barDp).height(5.dp)) {
                                val stroke = 1.5.dp.toPx()
                                drawLine(ink, Offset(0f, size.height), Offset(size.width, size.height), stroke)
                                drawLine(ink, Offset(0f, 0f), Offset(0f, size.height), stroke)
                                drawLine(ink, Offset(size.width, 0f), Offset(size.width, size.height), stroke)
                            }
                        }
                    }
                }
            }
        }

        if (interactive) {
            Surface(
                Modifier.padding(end = 6.dp),
                shape = RoundedCornerShape(24.dp),
                shadowElevation = 2.dp,
            ) {
                Column(Modifier.verticalScroll(rememberScrollState())) {
                    if (onLocateClick != null) {
                        IconButton(onLocateClick) {
                            LocateReticleIcon(
                                tint = if (showsUserDot) Color(0xFF1A73E8) else ink,
                                modifier = Modifier.semantics {
                                    contentDescription = if (zh) "定位到当前位置" else "My location"
                                },
                            )
                        }
                    }
                    IconButton({ view = Viewport() }) {
                        ExpandIcon(Modifier.semantics { contentDescription = if (zh) "显示全图" else "Fit all" })
                    }
                    IconButton({ view = view.zoomBy(2f) }, enabled = view.zoom < Viewport.MAX_ZOOM) {
                        Text(
                            "+",
                            Modifier.clearAndSetSemantics { contentDescription = if (zh) "放大" else "Zoom in" },
                            fontSize = 24.sp,
                        )
                    }
                    IconButton({ view = view.zoomBy(.5f) }, enabled = view.zoom > 1f) {
                        Text(
                            "−",
                            Modifier.clearAndSetSemantics { contentDescription = if (zh) "缩小" else "Zoom out" },
                            fontSize = 24.sp,
                        )
                    }
                }
            }
        }
    }
}

@Composable
private fun CompassArrow(ink: Color) {
    Canvas(Modifier.size(10.dp)) {
        val midX = size.width / 2f
        val stroke = 1.6.dp.toPx()
        drawLine(ink, Offset(midX, size.height), Offset(midX, 1f), stroke, cap = StrokeCap.Round)
        drawLine(ink, Offset(midX, 1f), Offset(1f, size.height * 0.45f), stroke, cap = StrokeCap.Round)
        drawLine(ink, Offset(midX, 1f), Offset(size.width - 1f, size.height * 0.45f), stroke, cap = StrokeCap.Round)
    }
}

@Composable
private fun LocateReticleIcon(tint: Color, modifier: Modifier) {
    Canvas(modifier.size(20.dp)) {
        val r = size.minDimension * 0.3f
        val stroke = 1.8.dp.toPx()
        val c = Offset(size.width / 2f, size.height / 2f)
        drawCircle(tint, r, c, style = androidx.compose.ui.graphics.drawscope.Stroke(stroke))
        drawCircle(tint, 2.dp.toPx(), c)
        drawLine(tint, Offset(c.x, 1f), Offset(c.x, c.y - r), stroke, cap = StrokeCap.Round)
        drawLine(tint, Offset(c.x, c.y + r), Offset(c.x, size.height - 1f), stroke, cap = StrokeCap.Round)
        drawLine(tint, Offset(1f, c.y), Offset(c.x - r, c.y), stroke, cap = StrokeCap.Round)
        drawLine(tint, Offset(c.x + r, c.y), Offset(size.width - 1f, c.y), stroke, cap = StrokeCap.Round)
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
