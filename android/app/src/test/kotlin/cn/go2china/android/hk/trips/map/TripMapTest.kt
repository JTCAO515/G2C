package cn.go2china.android.hk.trips.map

import org.junit.Assert.*
import org.junit.Test

class TripMapTest {
    private val first = TripMapPoint("1", "One", 1, " 北京 ")
    private val second = TripMapPoint("2", "Two", 1, "北京", coordinate = TripMapCoordinate("116.40", "39.90", "GCJ-02"))
    private val third = TripMapPoint("3", "Three", 2, "上海", coordinate = TripMapCoordinate("121.47", "31.23", "GCJ-02"))
    private val fourth = first.copy(id = "4", day = 3)
    private val trip = TripMap(listOf(first, second, third, fourth))
    private val all = trip.inRange(MapRange.Trip)

    @Test fun rangesKeepOrderAndStopNumbersIncludingUnplacedStops() {
        assertEquals(listOf(MapRange.City("北京"), MapRange.City("上海")), trip.cities)
        assertEquals(listOf(1, 2, 3), trip.days.map { it.number })
        assertEquals(listOf(first, second, fourth), trip.inRange(trip.cities.first()).map { it.point })
        assertEquals(MapRange.Day(1), trip.initial(1))
        assertEquals(listOf(1, 2), trip.inRange(trip.initial(1)).map { it.number })
        assertEquals(listOf(1, 2, 1, 1), all.map { it.number })
        assertEquals(MapRange.Trip, trip.initial(5))
        assertEquals(MapRange.Trip, trip.initial(null))
        assertTrue(trip.inRange(MapRange.Day(5)).isEmpty())
    }

    @Test fun selectionStaysInCurrentRangeAndPrefersAPinUnlessTravelerPickedAListItem() {
        assertEquals(second, all.preferred(null)?.point)
        assertEquals(first, all.preferred(first.id)?.point)
        assertEquals(third, trip.inRange(MapRange.Day(2)).preferred(second.id)?.point)
        assertEquals(fourth, trip.inRange(MapRange.Day(3)).preferred(null)?.point)
        assertNull(TripMap(emptyList()).inRange(MapRange.Trip).preferred(first.id))
    }

    @Test fun unknownCrsMissingAndInvalidCoordinatesNeverCreatePins() {
        val coords = listOf(null, TripMapCoordinate("116", "39", "WGS-84"), TripMapCoordinate("181", "39", "GCJ-02"),
            TripMapCoordinate("-180", "91", "GCJ-02"), TripMapCoordinate("NaN", "39", "GCJ-02"),
            TripMapCoordinate("116", "-Infinity", "GCJ-02"), TripMapCoordinate("", "39", "GCJ-02"))
        val stops = TripMap(coords.mapIndexed { i, c -> first.copy(id = i.toString(), coordinate = c) }).inRange(MapRange.Trip)
        assertEquals(coords.size, stops.size)
        assertTrue(fitPins(stops, 200f, 110f).isEmpty())
        assertEquals("116.40", second.coordinate?.longitude)
    }

    @Test fun fitUsesNorthUpAndKeepsEveryPinInsideBothViewportShapes() {
        for ((w, h) in listOf(200f to 100f, 250f to 430f)) {
            val pins = fitPins(all, w, h)
            assertEquals(listOf(second, third), pins.map { it.stop.point })
            assertTrue(pins.first().x < pins.last().x && pins.first().y < pins.last().y)
            assertTrue(pins.all { it.x in -w/2..w/2 && it.y in -h/2..h/2 })
        }
    }

    @Test fun repeatedPlacesRemainIndividuallySelectableWithoutMovingCoordinates() {
        val stops = TripMap(listOf(second, second.copy(id = "return"))).inRange(MapRange.Trip)
        assertEquals(listOf(1, 2), fitPins(stops, 180f, 180f).map { it.stop.number })
        assertTrue(fitPins(stops, 180f, 180f).all { it.x == 0f && it.y == 0f })
        assertEquals(2, stops.preferred("return")?.number)
    }

    @Test fun denseStopsUseSelectedAnchorWithoutReorderingOrRenumbering() {
        val stops = TripMap(listOf(first, second, second.copy(id = "return"), third)).inRange(MapRange.Trip)
        val pins = fitPins(stops, 200f, 300f)
        val groups = groupPins(pins, stops[2], 48f)
        assertEquals(2, groups.size)
        assertEquals(listOf(stops[1], stops[2]), groups[pins[1]])
        assertEquals(listOf(2, 3), groups.getValue(pins[1]).map { it.number })
        assertEquals(listOf(stops[3]), groups[pins[2]])
        assertEquals(groups, groupPins(pins, stops[2], 48f / Viewport.MAX_ZOOM))
        assertTrue(groupPins(emptyList(), null, 48f).isEmpty())
    }

    @Test fun touchTargetsSplitOnZoomAndNeverMergeDistantStopsThroughAChain() {
        val stops = TripMap((1..4).map { second.copy(id = "stop$it") }).inRange(MapRange.Trip)
        val pins = stops.mapIndexed { i, stop -> Pin(stop, i * 24f, 0f) }
        val groups = groupPins(pins, null, 48f)
        assertEquals(listOf(pins[0], pins[2]), groups.keys.toList())
        assertEquals(stops, groups.values.flatten())
        assertEquals(listOf(pins[1], pins[3]), groupPins(pins, stops[1], 48f).keys.toList())
        assertEquals(pins, groupPins(pins, null, 48f / 2).keys.toList())
    }

    @Test fun buttonsRespectFractionalPinchZoomAndCanReturnToFit() {
        val view = Viewport(48f, 12f, -6f)
        assertEquals(Viewport(64f, 16f, -8f), view.zoomBy(2f))
        assertEquals(Viewport(), Viewport(1.4f, 42f, -19f).zoomBy(.5f))
    }

    @Test fun pinchKeepsAnchorThenPanAndListSelectionRecenterAtCurrentZoom() {
        val zoomed = Viewport().transform(2f, 3f, 5f, 22f, -10f, 200f, 100f)
        assertEquals(Viewport(2f, -19f, 15f), zoomed)
        val pin = fitPins(all, 200f, 100f).first()
        val view = zoomed.centered(pin)
        assertEquals(0f, view.x + pin.x * view.zoom, .001f)
        assertEquals(0f, view.y + pin.y * view.zoom, .001f)
        assertEquals(Viewport.MAX_ZOOM, view.transform(100f, 0f, 0f, 0f, 0f, 200f, 100f).zoom)
        assertEquals(Viewport(1f, 100f, -50f), view.transform(.01f, 900f, -900f, 0f, 0f, 200f, 100f))
    }
}
