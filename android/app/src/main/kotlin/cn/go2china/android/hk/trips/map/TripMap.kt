package cn.go2china.android.hk.trips.map

import kotlin.math.abs
import kotlin.math.cos
import kotlin.math.min

// Journey supplies the current revision's ordered stops and matched place snapshots only.
internal data class TripMapPoint(
    val id: String,
    val name: String,
    val day: Int,
    val city: String? = null,
    val time: String? = null,
    val coordinate: TripMapCoordinate? = null,
    val address: String? = null,
)

internal data class TripMapCoordinate(val longitude: String, val latitude: String, val crs: String) {
    // Keep the snapshot strings intact. Unknown systems and malformed positions are list-only.
    val position: Position? = if (crs == "GCJ-02") {
        val lon = longitude.toDoubleOrNull()
        val lat = latitude.toDoubleOrNull()
        if (lon != null && lat != null && lon in -180.0..180.0 && lat in -90.0..90.0)
            Position(lon, lat) else null
    } else null
}

internal data class Position(val lon: Double, val lat: Double)

internal sealed interface MapRange {
    data object Trip : MapRange
    data class City(val name: String) : MapRange
    data class Day(val number: Int) : MapRange
}

internal data class MapStop(val point: TripMapPoint, val number: Int) {
    val position = point.coordinate?.position
}

internal class TripMap(points: List<TripMapPoint>) {
    private val stops: List<MapStop>
    val cities = points.mapNotNull { it.city?.trim()?.ifEmpty { null } }.distinct().map(MapRange::City)
    val days = points.map { it.day }.distinct().map(MapRange::Day)

    init {
        val counts = mutableMapOf<Int, Int>()
        stops = points.map { point ->
            val number = counts.getOrDefault(point.day, 0) + 1
            counts[point.day] = number
            MapStop(point, number)
        }
    }

    fun initial(day: Int?): MapRange = days.firstOrNull { it.number == day } ?: MapRange.Trip

    fun inRange(range: MapRange) = when (range) {
        MapRange.Trip -> stops
        is MapRange.Day -> stops.filter { it.point.day == range.number }
        is MapRange.City -> stops.filter { it.point.city?.trim() == range.name }
    }
}

internal fun List<MapStop>.preferred(id: String?): MapStop? =
    firstOrNull { it.point.id == id } ?: firstOrNull { it.position != null } ?: firstOrNull()

// Screen offsets relative to the centre of the plot. No geocoding, routes or datum changes.
internal data class Pin(val stop: MapStop, val x: Float, val y: Float)

// Anchor each group at a real stop, preferring the selection. Keep the itinerary order
// inside the picker even when the selected stop occurs later in the day.
internal fun groupPins(pins: List<Pin>, selected: MapStop?, spacing: Float): Map<Pin, List<MapStop>> {
    val groups = linkedMapOf<Pin, MutableList<MapStop>>()
    pins.firstOrNull { it.stop == selected }?.let { groups[it] = mutableListOf() }
    for (pin in pins) {
        val anchor = groups.keys.firstOrNull {
            abs(pin.x - it.x) < spacing && abs(pin.y - it.y) < spacing
        } ?: pin
        groups.getOrPut(anchor) { mutableListOf() }.add(pin.stop)
    }
    return groups
}

internal fun fitPins(stops: List<MapStop>, width: Float, height: Float): List<Pin> {
    val places = stops.mapNotNull { it.position }
    if (places.isEmpty()) return emptyList()
    val west = places.minOf { it.lon }
    val east = places.maxOf { it.lon }
    val south = places.minOf { it.lat }
    val north = places.maxOf { it.lat }
    val mid = (north + south) / 2
    val aspect = cos(Math.toRadians(mid))
    val scale = min(width / ((east - west) * aspect).coerceAtLeast(0.01),
                    height / (north - south).coerceAtLeast(0.01))
    return stops.mapNotNull { stop ->
        val p = stop.position ?: return@mapNotNull null
        Pin(stop, ((p.lon - (east + west) / 2) * aspect * scale).toFloat(), ((mid - p.lat) * scale).toFloat())
    }
}

internal data class Viewport(val zoom: Float = 1f, val x: Float = 0f, val y: Float = 0f) {
    fun transform(factor: Float, dx: Float, dy: Float, focusX: Float, focusY: Float,
                  width: Float, height: Float): Viewport {
        val next = (zoom * factor).coerceIn(1f, MAX_ZOOM)
        val ratio = next / zoom
        fun axis(origin: Float, delta: Float, focus: Float, size: Float): Float {
            val limit = size * next / 2
            return ((origin - focus) * ratio + focus + delta).coerceIn(-limit, limit)
        }
        return Viewport(next, axis(x, dx, focusX, width), axis(y, dy, focusY, height))
    }

    fun zoomBy(factor: Float): Viewport {
        val next = (zoom * factor).coerceIn(1f, MAX_ZOOM)
        if (next == 1f) return Viewport()
        return Viewport(next, x * (next / zoom), y * (next / zoom))
    }

    fun centered(pin: Pin) = copy(x = -pin.x * zoom, y = -pin.y * zoom)

    companion object {
        const val MAX_ZOOM = 64f
    }
}
