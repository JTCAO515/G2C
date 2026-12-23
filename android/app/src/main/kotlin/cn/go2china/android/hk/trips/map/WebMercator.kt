package cn.go2china.android.hk.trips.map

import java.util.Locale
import kotlin.math.PI
import kotlin.math.abs
import kotlin.math.atan
import kotlin.math.cos
import kotlin.math.floor
import kotlin.math.hypot
import kotlin.math.ln
import kotlin.math.log2
import kotlin.math.max
import kotlin.math.min
import kotlin.math.pow
import kotlin.math.sin
import kotlin.math.sinh
import kotlin.math.sqrt
import kotlin.math.tan

/**
 * Pure Web Mercator (EPSG:3857 spherical) projection helpers for Trips → Map.
 *
 * Raw GCJ-02 snapshot strings remain untouched in [TripMapCoordinate]; this helper performs
 * planar projection only (no geocoding, no routing, no datum conversion).
 */
internal object WebMercator {
    const val EARTH_RADIUS_METERS = 6_378_137.0
    const val MAX_LATITUDE = 85.05112877980659
    /** Matches LioTripMapRegion.minimumSpan (~0.01° ≈ 0.85–1.1 km around China latitudes). */
    const val MIN_SPAN_DEGREES = 0.01
    const val MIN_WORLD_SPAN = MIN_SPAN_DEGREES / 360.0
    /** Threshold (~0.1 m) for treating two GCJ-02 stops as the exact same physical place. */
    const val SAME_PLACE_DEGREES = 1e-6

    private val NICE_METERS = doubleArrayOf(
        5.0, 10.0, 20.0, 50.0, 100.0, 200.0, 500.0,
        1_000.0, 2_000.0, 5_000.0, 10_000.0, 20_000.0, 50_000.0,
        100_000.0, 200_000.0, 500_000.0, 1_000_000.0, 2_000_000.0, 5_000_000.0,
    )

    private val NICE_DEGREES = doubleArrayOf(
        0.001, 0.002, 0.005, 0.01, 0.02, 0.05,
        0.1, 0.2, 0.5, 1.0, 2.0, 5.0, 10.0, 20.0,
    )

    fun clampLatitude(lat: Double): Double = lat.coerceIn(-MAX_LATITUDE, MAX_LATITUDE)

    fun normalizeLongitude(lon: Double): Double = lon.coerceIn(-180.0, 180.0)

    /** Normalized slippy-map X in [0.0, 1.0], west (-180°) = 0, east (+180°) = 1. */
    fun normX(lon: Double): Double = (normalizeLongitude(lon) + 180.0) / 360.0

    /** Normalized slippy-map Y in [0.0, 1.0], north (+85.05°) = 0, south (-85.05°) = 1. */
    fun normY(lat: Double): Double {
        val rad = Math.toRadians(clampLatitude(lat))
        return ((1.0 - ln(tan(PI / 4.0 + rad / 2.0)) / PI) / 2.0).coerceIn(0.0, 1.0)
    }

    fun lonFromNormX(x: Double): Double = (x.coerceIn(0.0, 1.0) * 360.0) - 180.0

    fun latFromNormY(y: Double): Double {
        val n = PI * (1.0 - 2.0 * y.coerceIn(0.0, 1.0))
        return Math.toDegrees(atan(sinh(n)))
    }

    fun isSamePlace(a: Position, b: Position): Boolean =
        abs(a.lat - b.lat) < SAME_PLACE_DEGREES && abs(a.lon - b.lon) < SAME_PLACE_DEGREES

    /** Great-circle distance in meters using the haversine formula. */
    fun haversineMeters(a: Position, b: Position): Double {
        val dLat = Math.toRadians(b.lat - a.lat)
        val dLon = Math.toRadians(b.lon - a.lon)
        val lat1 = Math.toRadians(a.lat)
        val lat2 = Math.toRadians(b.lat)
        val h = sin(dLat / 2.0).pow(2) + cos(lat1) * cos(lat2) * sin(dLon / 2.0).pow(2)
        return 2.0 * EARTH_RADIUS_METERS * atan(sqrt(h) / sqrt((1.0 - h).coerceAtLeast(0.0)))
    }

    fun metersPerPixel(basePixelsPerWorld: Double, zoom: Float, latitude: Double): Double {
        val safePx = (basePixelsPerWorld * zoom.coerceAtLeast(0.0001f)).coerceAtLeast(1e-9)
        val cosLat = cos(Math.toRadians(clampLatitude(latitude))).coerceAtLeast(0.01)
        return (2.0 * PI * EARTH_RADIUS_METERS * cosLat) / safePx
    }

    fun estimateZoomLevel(basePixelsPerWorld: Double, zoom: Float): Double {
        val total = (basePixelsPerWorld * zoom.coerceAtLeast(0.0001f)).coerceAtLeast(1.0)
        return log2(total / 256.0).coerceIn(0.0, 20.0)
    }

    fun buildProjection(stops: List<MapStop>, width: Float, height: Float): MercatorProjection? {
        val positions = stops.mapNotNull { it.position }
        if (positions.isEmpty()) return null
        val usableW = width.toDouble().coerceAtLeast(0.0)
        val usableH = height.toDouble().coerceAtLeast(0.0)
        val minX = positions.minOf { normX(it.lon) }
        val maxX = positions.maxOf { normX(it.lon) }
        // In Web Mercator, northernmost latitude yields the smallest normY.
        val minY = positions.minOf { normY(it.lat) }
        val maxY = positions.maxOf { normY(it.lat) }
        val centerNormX = (minX + maxX) / 2.0
        val centerNormY = (minY + maxY) / 2.0
        val spanX = max(maxX - minX, MIN_WORLD_SPAN)
        val spanY = max(maxY - minY, MIN_WORLD_SPAN)
        val pixelsPerWorld = if (usableW <= 0.0 || usableH <= 0.0) 0.0
        else min(usableW / spanX, usableH / spanY)
        val halfW = usableW / 2.0
        val halfH = usableH / 2.0
        val pins = stops.mapNotNull { stop ->
            val p = stop.position ?: return@mapNotNull null
            val px = ((normX(p.lon) - centerNormX) * pixelsPerWorld).coerceIn(-halfW, halfW)
            val py = ((normY(p.lat) - centerNormY) * pixelsPerWorld).coerceIn(-halfH, halfH)
            Pin(stop, px.toFloat(), py.toFloat())
        }
        return MercatorProjection(
            centerNormX = centerNormX,
            centerNormY = centerNormY,
            centerLatitude = latFromNormY(centerNormY),
            centerLongitude = lonFromNormX(centerNormX),
            basePixelsPerWorld = pixelsPerWorld,
            pins = pins,
            westLon = positions.minOf { normalizeLongitude(it.lon) },
            eastLon = positions.maxOf { normalizeLongitude(it.lon) },
            southLat = positions.minOf { clampLatitude(it.lat) },
            northLat = positions.maxOf { clampLatitude(it.lat) },
        )
    }

    fun scaleBarFor(
        projection: MercatorProjection,
        view: Viewport,
        canvasHeight: Float,
        maxBarWidthPx: Float,
    ): MercatorScaleBar? {
        if (projection.basePixelsPerWorld <= 0.0 || maxBarWidthPx <= 0f) return null
        val centerLat = projection.latitudeAtScreen(0f, 0f, view)
        val mpp = metersPerPixel(projection.basePixelsPerWorld, view.zoom, centerLat)
        if (!mpp.isFinite() || mpp <= 0.0) return null
        val maxMeters = mpp * maxBarWidthPx.toDouble()
        val chosen = NICE_METERS.lastOrNull { it <= maxMeters } ?: NICE_METERS.first()
        val widthPx = (chosen / mpp).toFloat().coerceIn(24f, max(24f, maxBarWidthPx))
        val label = if (chosen >= 1_000.0) {
            val km = (chosen / 1_000.0).toInt()
            "$km km"
        } else {
            "${chosen.toInt()} m"
        }
        // canvasHeight kept for parity when callers compute latitude at viewport center.
        val zoomZ = estimateZoomLevel(projection.basePixelsPerWorld, view.zoom)
        return MercatorScaleBar(meters = chosen, widthPx = widthPx, label = label, zoomLevel = zoomZ,
            centerLatitude = centerLat, validViewportHeight = canvasHeight > 0f)
    }

    fun graticuleFor(
        projection: MercatorProjection,
        view: Viewport,
        canvasWidth: Float,
        canvasHeight: Float,
        targetLines: Int = 4,
    ): MercatorGraticule {
        if (projection.basePixelsPerWorld <= 0.0 || canvasWidth <= 0f || canvasHeight <= 0f) {
            return MercatorGraticule(emptyList(), emptyList(), 0.0)
        }
        val west = projection.longitudeAtScreen(-canvasWidth / 2f, 0f, view)
        val east = projection.longitudeAtScreen(canvasWidth / 2f, 0f, view)
        val north = projection.latitudeAtScreen(0f, -canvasHeight / 2f, view)
        val south = projection.latitudeAtScreen(0f, canvasHeight / 2f, view)
        val lonSpan = abs(east - west).coerceAtLeast(1e-6)
        val latSpan = abs(north - south).coerceAtLeast(1e-6)
        val dominantSpan = max(lonSpan, latSpan)
        val desiredStep = dominantSpan / targetLines.coerceAtLeast(2)
        val step = NICE_DEGREES.firstOrNull { it >= desiredStep } ?: NICE_DEGREES.last()

        val meridians = mutableListOf<GraticuleLine>()
        val firstLon = floor(min(west, east) / step) * step
        var lon = firstLon
        var guard = 0
        while (lon <= max(west, east) + step * 0.001 && guard < 24) {
            if (lon in -180.0..180.0) {
                val x = projection.screenX(lon, view, canvasWidth)
                if (x in -1f..(canvasWidth + 1f)) {
                    meridians.add(GraticuleLine(lon, x, formatCoordLabel(lon, true, step)))
                }
            }
            lon += step
            guard++
        }

        val parallels = mutableListOf<GraticuleLine>()
        val firstLat = floor(min(south, north) / step) * step
        var lat = firstLat
        guard = 0
        while (lat <= max(south, north) + step * 0.001 && guard < 24) {
            if (lat in -MAX_LATITUDE..MAX_LATITUDE) {
                val y = projection.screenY(lat, view, canvasHeight)
                if (y in -1f..(canvasHeight + 1f)) {
                    parallels.add(GraticuleLine(lat, y, formatCoordLabel(lat, false, step)))
                }
            }
            lat += step
            guard++
        }

        return MercatorGraticule(meridians = meridians, parallels = parallels, stepDegrees = step)
    }

    fun formatCoordLabel(value: Double, isLongitude: Boolean, stepDegrees: Double): String {
        val decimals = when {
            stepDegrees >= 1.0 -> 0
            stepDegrees >= 0.1 -> 1
            stepDegrees >= 0.01 -> 2
            else -> 3
        }
        val hemi = if (isLongitude) {
            if (value >= 0.0) "E" else "W"
        } else {
            if (value >= 0.0) "N" else "S"
        }
        val formatted = String.format(Locale.US, "%.${decimals}f", abs(value))
        return if (abs(value) < 1e-9) formatted else "$formatted°$hemi"
    }

    /** Compute a viewport that zooms in to separate distinct stops in [cluster]. */
    fun zoomToCluster(cluster: PinCluster, current: Viewport): Viewport {
        if (cluster.isOverlappingExact || cluster.memberPins.size < 2) {
            return current.centered(cluster.anchor)
        }
        val xs = cluster.memberPins.map { it.x }
        val ys = cluster.memberPins.map { it.y }
        val spread = max(xs.max() - xs.min(), ys.max() - ys.min())
        val cx = (xs.min() + xs.max()) / 2f
        val cy = (ys.min() + ys.max()) / 2f
        val desiredZoom = if (spread > 0.001f) {
            (current.zoom * max(2f, 120f / (spread * current.zoom))).coerceIn(current.zoom, Viewport.MAX_ZOOM)
        } else {
            (current.zoom * 2f).coerceAtMost(Viewport.MAX_ZOOM)
        }
        return Viewport(zoom = desiredZoom, x = -cx * desiredZoom, y = -cy * desiredZoom)
    }
}

internal data class MercatorProjection(
    val centerNormX: Double,
    val centerNormY: Double,
    val centerLatitude: Double,
    val centerLongitude: Double,
    val basePixelsPerWorld: Double,
    val pins: List<Pin>,
    val westLon: Double,
    val eastLon: Double,
    val southLat: Double,
    val northLat: Double,
) {
    /** Converts a coordinate into zoom-1 plot offsets relative to the plot center. */
    fun projectOffset(position: Position): Pair<Float, Float> {
        val px = (WebMercator.normX(position.lon) - centerNormX) * basePixelsPerWorld
        val py = (WebMercator.normY(position.lat) - centerNormY) * basePixelsPerWorld
        return px.toFloat() to py.toFloat()
    }

    fun screenX(lon: Double, view: Viewport, canvasWidth: Float): Float {
        val px = (WebMercator.normX(lon) - centerNormX) * basePixelsPerWorld
        return (canvasWidth / 2.0 + px * view.zoom + view.x).toFloat()
    }

    fun screenY(lat: Double, view: Viewport, canvasHeight: Float): Float {
        val py = (WebMercator.normY(lat) - centerNormY) * basePixelsPerWorld
        return (canvasHeight / 2.0 + py * view.zoom + view.y).toFloat()
    }

    /** Screen offset relative to canvas center (used for inverse projection). */
    fun longitudeAtScreen(relativeX: Float, relativeY: Float, view: Viewport): Double {
        if (basePixelsPerWorld <= 0.0) return centerLongitude
        val px = (relativeX - view.x) / view.zoom.coerceAtLeast(0.0001f)
        // relativeY unused in cylindrical Web Mercator longitude inverse.
        val normX = centerNormX + px / basePixelsPerWorld
        return WebMercator.lonFromNormX(normX + relativeY * 0.0)
    }

    fun latitudeAtScreen(relativeX: Float, relativeY: Float, view: Viewport): Double {
        if (basePixelsPerWorld <= 0.0) return centerLatitude
        val py = (relativeY - view.y) / view.zoom.coerceAtLeast(0.0001f)
        val normY = centerNormY + py / basePixelsPerWorld
        return WebMercator.latFromNormY(normY + relativeX * 0.0)
    }

    fun spanKilometers(): Double = WebMercator.haversineMeters(
        Position(westLon, southLat),
        Position(eastLon, northLat),
    ) / 1000.0
}

internal data class MercatorScaleBar(
    val meters: Double,
    val widthPx: Float,
    val label: String,
    val zoomLevel: Double,
    val centerLatitude: Double,
    val validViewportHeight: Boolean = true,
)

internal data class GraticuleLine(val degrees: Double, val offsetPx: Float, val label: String)

internal data class MercatorGraticule(
    val meridians: List<GraticuleLine>,
    val parallels: List<GraticuleLine>,
    val stepDegrees: Double,
)

internal data class PinCluster(
    val anchor: Pin,
    val memberPins: List<Pin>,
    val members: List<MapStop>,
    val isOverlappingExact: Boolean,
) {
    val canZoomToSplit: Boolean get() = members.size > 1 && !isOverlappingExact
}

/**
 * Euclidean screen-pixel clustering keeping itinerary order inside every cluster.
 * Distinct from [groupPins] (kept intact for legacy axis-aligned spacing contracts).
 */
internal fun clusterPins(
    pins: List<Pin>,
    selected: MapStop?,
    radiusPx: Float,
    zoom: Float,
): List<PinCluster> {
    if (pins.isEmpty()) return emptyList()
    val safeRadius = radiusPx.coerceAtLeast(0f)
    val safeZoom = zoom.coerceAtLeast(0.0001f)
    val buckets = linkedMapOf<Pin, MutableList<Pin>>()
    pins.firstOrNull { it.stop == selected }?.let { buckets[it] = mutableListOf() }
    for (pin in pins) {
        val anchor = buckets.keys.firstOrNull { candidate ->
            val dx = (pin.x - candidate.x) * safeZoom
            val dy = (pin.y - candidate.y) * safeZoom
            hypot(dx.toDouble(), dy.toDouble()) < safeRadius
        } ?: pin
        buckets.getOrPut(anchor) { mutableListOf() }.add(pin)
    }
    return buckets.entries.map { (anchor, memberPins) ->
        val anchorPos = anchor.stop.position
        val exactOverlap = memberPins.size > 1 && anchorPos != null && memberPins.all { p ->
            val pos = p.stop.position
            pos != null && WebMercator.isSamePlace(anchorPos, pos)
        }
        PinCluster(
            anchor = anchor,
            memberPins = memberPins,
            members = memberPins.map { it.stop },
            isOverlappingExact = exactOverlap,
        )
    }
}

/** Connects consecutive placed stops within each day (straight geographic order lines, never invented routes). */
internal data class RouteLine(
    val from: Pin,
    val to: Pin,
    val day: Int,
    val skipsUnplaced: Boolean,
)

internal fun buildRouteLines(stops: List<MapStop>, pins: List<Pin>): List<RouteLine> {
    if (pins.size < 2) return emptyList()
    val pinByStopId = pins.associateBy { it.stop.point.id }
    val lines = mutableListOf<RouteLine>()
    val byDay = stops.groupBy { it.point.day }
    for ((day, dayStops) in byDay) {
        var previousPin: Pin? = null
        var sawUnplaced = false
        for (stop in dayStops) {
            val pin = pinByStopId[stop.point.id]
            if (pin == null) {
                if (previousPin != null) sawUnplaced = true
                continue
            }
            if (previousPin != null) {
                lines.add(RouteLine(previousPin, pin, day, skipsUnplaced = sawUnplaced))
            }
            previousPin = pin
            sawUnplaced = false
        }
    }
    return lines
}
