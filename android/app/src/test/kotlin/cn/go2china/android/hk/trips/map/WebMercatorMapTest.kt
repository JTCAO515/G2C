package cn.go2china.android.hk.trips.map

import org.junit.Assert.*
import org.junit.Test
import kotlin.math.abs

class WebMercatorMapTest {
    private val beijingPalace = TripMapPoint(
        "bj-1",
        "Forbidden City / 故宫博物院",
        1,
        "北京",
        "09:00",
        TripMapCoordinate("116.397128", "39.916527", "GCJ-02"),
    )
    private val beijingJingshan = TripMapPoint(
        "bj-2",
        "Jingshan Park / 景山公园",
        1,
        "北京",
        "12:00",
        TripMapCoordinate("116.396730", "39.925420", "GCJ-02"),
    )
    private val shanghaiBund = TripMapPoint(
        "sh-1",
        "The Bund — Very Long Scenic Waterfront Promenade Name For Ellipsis And Readability Verification",
        2,
        "上海",
        "18:00",
        TripMapCoordinate("121.490600", "31.239700", "GCJ-02"),
    )
    private val chengduPanda = TripMapPoint(
        "cd-1",
        "成都大熊猫繁育研究基地",
        3,
        "成都",
        "08:30",
        TripMapCoordinate("104.145600", "30.733600", "GCJ-02"),
    )
    private val xianTerracotta = TripMapPoint(
        "xa-1",
        "秦始皇帝陵博物院",
        4,
        "西安",
        "10:00",
        TripMapCoordinate("109.278500", "34.384100", "GCJ-02"),
    )
    private val unplacedStop = TripMapPoint(
        "bj-unplaced",
        "Local Café (Unconfirmed Coordinates)",
        1,
        "北京",
        "14:00",
        coordinate = null,
        address = "北京市东城区某胡同",
    )

    @Test fun mercatorForwardAndInverseRoundTripWithinSubMeterAccuracy() {
        val samples = listOf(
            Position(116.397128, 39.916527),
            Position(121.490600, 31.239700),
            Position(104.145600, 30.733600),
            Position(0.0, 0.0),
            Position(-73.9857, 40.7484),
            Position(151.2093, -33.8688),
        )
        for (pos in samples) {
            val nx = WebMercator.normX(pos.lon)
            val ny = WebMercator.normY(pos.lat)
            assertEquals(pos.lon, WebMercator.lonFromNormX(nx), 1e-9)
            assertEquals(pos.lat, WebMercator.latFromNormY(ny), 1e-9)
        }
    }

    @Test fun extremeLatitudesClampCleanlyWithoutNanOrInfinity() {
        val north = WebMercator.normY(90.0)
        val south = WebMercator.normY(-90.0)
        assertTrue(north.isFinite() && south.isFinite())
        assertEquals(0.0, north, 1e-9)
        assertEquals(1.0, south, 1e-9)
        assertEquals(WebMercator.MAX_LATITUDE, WebMercator.latFromNormY(north), 1e-5)
        assertEquals(-WebMercator.MAX_LATITUDE, WebMercator.latFromNormY(south), 1e-5)
    }

    @Test fun mercatorProjectionIsConformalAndNorthUpAcrossMultiCitySpan() {
        val trip = TripMap(listOf(beijingPalace, shanghaiBund, chengduPanda, xianTerracotta, unplacedStop))
        val stops = trip.inRange(MapRange.Trip)
        val projection = requireNotNull(WebMercator.buildProjection(stops, 360f, 520f))

        assertEquals(4, projection.pins.size)
        assertTrue(projection.spanKilometers() > 1_500.0)
        val bj = projection.pins.first { it.stop.point.id == "bj-1" }
        val sh = projection.pins.first { it.stop.point.id == "sh-1" }
        val cd = projection.pins.first { it.stop.point.id == "cd-1" }
        // North is smaller Y; west is smaller X.
        assertTrue(cd.x < bj.x && bj.x < sh.x)
        assertTrue(bj.y < sh.y && bj.y < cd.y)
        // Forward/inverse screen consistency.
        val screenX = projection.screenX(116.397128, Viewport(), 360f)
        val invLon = projection.longitudeAtScreen(screenX - 180f, 0f, Viewport())
        assertEquals(116.397128, invLon, 1e-6)
        val screenY = projection.screenY(39.916527, Viewport(), 520f)
        val invLat = projection.latitudeAtScreen(0f, screenY - 260f, Viewport())
        assertEquals(39.916527, invLat, 1e-6)
    }

    @Test fun dynamicScaleBarUsesNiceMetricStepsAndHalvesPerDoubleZoom() {
        val stops = TripMap(listOf(beijingPalace, beijingJingshan)).inRange(MapRange.Trip)
        val projection = requireNotNull(WebMercator.buildProjection(stops, 320f, 400f))
        val bar1 = requireNotNull(WebMercator.scaleBarFor(projection, Viewport(1f), 400f, 120f))
        val bar4 = requireNotNull(WebMercator.scaleBarFor(projection, Viewport(4f), 400f, 120f))
        val bar16 = requireNotNull(WebMercator.scaleBarFor(projection, Viewport(16f), 400f, 120f))

        assertTrue(bar1.meters > bar4.meters)
        assertTrue(bar4.meters >= bar16.meters)
        assertTrue(bar1.zoomLevel < bar4.zoomLevel)
        assertTrue(bar1.label.endsWith(" m") || bar1.label.endsWith(" km"))
        assertTrue(bar1.widthPx in 24f..120f)
    }

    @Test fun graticuleProducesOrderedLabeledMeridiansAndParallelsInsideViewport() {
        val stops = TripMap(listOf(beijingPalace, shanghaiBund)).inRange(MapRange.Trip)
        val projection = requireNotNull(WebMercator.buildProjection(stops, 360f, 480f))
        val grid = WebMercator.graticuleFor(projection, Viewport(), 360f, 480f, targetLines = 4)

        assertTrue(grid.meridians.isNotEmpty())
        assertTrue(grid.parallels.isNotEmpty())
        assertTrue(grid.meridians.all { it.label.endsWith("E") && it.offsetPx in -1f..361f })
        assertTrue(grid.parallels.all { it.label.endsWith("N") && it.offsetPx in -1f..481f })
        assertEquals(grid.meridians.sortedBy { it.degrees }, grid.meridians)
        assertEquals("116.40°E", WebMercator.formatCoordLabel(116.4, true, 0.05))
        assertEquals("39.9°N", WebMercator.formatCoordLabel(39.9, false, 0.1))
        assertEquals("120°E", WebMercator.formatCoordLabel(120.0, true, 2.0))
        assertEquals("0", WebMercator.formatCoordLabel(0.0, false, 1.0))
    }

    @Test fun clusteringDistinguishesExactOverlapsFromZoomableNearbyStops() {
        val hotelReturn = beijingPalace.copy(id = "bj-return", time = "20:00")
        val stops = TripMap(listOf(beijingPalace, hotelReturn, beijingJingshan, shanghaiBund)).inRange(MapRange.Trip)
        val projection = requireNotNull(WebMercator.buildProjection(stops, 300f, 400f))

        // At zoom 1 across Beijing-Shanghai, the three Beijing stops cluster together.
        val zoomedOut = clusterPins(projection.pins, stops[0], radiusPx = 44f, zoom = 1f)
        assertEquals(2, zoomedOut.size)
        val bjCluster = zoomedOut.first()
        assertEquals(3, bjCluster.members.size)
        assertFalse(bjCluster.isOverlappingExact)
        assertTrue(bjCluster.canZoomToSplit)

        // Zooming into the Beijing cluster splits Jingshan apart from the exact-overlap palace pair.
        val zoomedViewport = WebMercator.zoomToCluster(bjCluster, Viewport())
        assertTrue(zoomedViewport.zoom > 1f)
        val bjOnly = TripMap(listOf(beijingPalace, hotelReturn, beijingJingshan)).inRange(MapRange.Trip)
        val bjProjection = requireNotNull(WebMercator.buildProjection(bjOnly, 300f, 400f))
        val bjClusters = clusterPins(bjProjection.pins, null, radiusPx = 44f, zoom = 1f)
        assertEquals(2, bjClusters.size)
        val exactOverlap = bjClusters.first { it.members.size == 2 }
        assertTrue(exactOverlap.isOverlappingExact)
        assertFalse(exactOverlap.canZoomToSplit)
        assertEquals(listOf("bj-1", "bj-return"), exactOverlap.members.map { it.point.id })
    }

    @Test fun routeLinesStayWithinSameDayAndFlagSkippedUnplacedStops() {
        val stops = TripMap(listOf(beijingPalace, unplacedStop, beijingJingshan, shanghaiBund)).inRange(MapRange.Trip)
        val projection = requireNotNull(WebMercator.buildProjection(stops, 300f, 400f))
        val lines = buildRouteLines(stops, projection.pins)

        // Only Day 1 has >= 2 placed stops; Shanghai is Day 2 alone.
        assertEquals(1, lines.size)
        assertEquals(1, lines.single().day)
        assertEquals("bj-1", lines.single().from.stop.point.id)
        assertEquals("bj-2", lines.single().to.stop.point.id)
        assertTrue(lines.single().skipsUnplaced)
    }

    @Test fun singlePointAndAllUnplacedBoundariesRemainSafe() {
        val single = TripMap(listOf(beijingPalace)).inRange(MapRange.Trip)
        val singleProj = requireNotNull(WebMercator.buildProjection(single, 300f, 300f))
        assertEquals(1, singleProj.pins.size)
        assertEquals(0f, singleProj.pins.single().x, 1e-4f)
        assertEquals(0f, singleProj.pins.single().y, 1e-4f)
        val singleBar = requireNotNull(WebMercator.scaleBarFor(singleProj, Viewport(), 300f, 112f))
        assertTrue(singleBar.meters in 50.0..1000.0)

        val noCoords = TripMap(listOf(unplacedStop)).inRange(MapRange.Trip)
        assertNull(WebMercator.buildProjection(noCoords, 300f, 300f))
        assertTrue(buildRouteLines(noCoords, emptyList()).isEmpty())
        assertTrue(clusterPins(emptyList(), null, 44f, 1f).isEmpty())
        // Zero dimensions never produce NaN.
        val zeroProj = requireNotNull(WebMercator.buildProjection(single, 0f, 0f))
        assertTrue(abs(zeroProj.pins.single().x).isFinite())
    }

    @Test fun graticuleAndCaptionAvoidanceHelpersPreventCornerCompassAndScaleOverlaps() {
        // Meridians skip the top-left label corner and right edge.
        assertFalse(shouldShowMeridianLabel(offsetPx = 20f, canvasWidthPx = 320f, leftCornerAvoidPx = 68f, rightMarginPx = 32f))
        assertFalse(shouldShowMeridianLabel(offsetPx = 300f, canvasWidthPx = 320f, leftCornerAvoidPx = 68f, rightMarginPx = 32f))
        assertTrue(shouldShowMeridianLabel(offsetPx = 160f, canvasWidthPx = 320f, leftCornerAvoidPx = 68f, rightMarginPx = 32f))

        // Parallels skip the top compass capsule and bottom scale bar.
        assertFalse(shouldShowParallelLabel(offsetPx = 36f, canvasHeightPx = 360f, topCompassAvoidPx = 60f, bottomScaleAvoidPx = 56f))
        assertFalse(shouldShowParallelLabel(offsetPx = 330f, canvasHeightPx = 360f, topCompassAvoidPx = 60f, bottomScaleAvoidPx = 56f))
        assertTrue(shouldShowParallelLabel(offsetPx = 180f, canvasHeightPx = 360f, topCompassAvoidPx = 60f, bottomScaleAvoidPx = 56f))

        // Caption flips above when below collides with the scale bar, and non-required captions hide if both collide.
        val scaleBarRect = PlotLabelRect(0f, 308f, 120f, 360f)
        val (flipped, flippedRect) = chooseCaptionPlacement(
            centerX = 80f,
            centerY = 290f,
            captionWidthPx = 100f,
            captionHeightPx = 20f,
            pinOffsetPx = 29f,
            canvasWidthPx = 320f,
            canvasHeightPx = 360f,
            occupied = listOf(scaleBarRect),
            required = false,
        )
        assertEquals(CaptionPlacement.Above, flipped)
        assertNotNull(flippedRect)
        assertFalse(flippedRect!!.overlaps(scaleBarRect))

        val bothBlocked = listOf(
            PlotLabelRect(20f, 240f, 160f, 280f),
            PlotLabelRect(20f, 300f, 160f, 340f),
        )
        val (hidden, hiddenRect) = chooseCaptionPlacement(
            centerX = 90f,
            centerY = 290f,
            captionWidthPx = 100f,
            captionHeightPx = 20f,
            pinOffsetPx = 29f,
            canvasWidthPx = 320f,
            canvasHeightPx = 360f,
            occupied = bothBlocked,
            required = false,
        )
        assertEquals(CaptionPlacement.Hidden, hidden)
        assertNull(hiddenRect)

        val (forced, _) = chooseCaptionPlacement(
            centerX = 90f,
            centerY = 290f,
            captionWidthPx = 100f,
            captionHeightPx = 20f,
            pinOffsetPx = 29f,
            canvasWidthPx = 320f,
            canvasHeightPx = 360f,
            occupied = bothBlocked,
            required = true,
        )
        assertEquals(CaptionPlacement.Below, forced)
    }

    @Test fun geometryHelpersGuardNonFiniteInputsAndPreferLessOverlappingRequiredCaption() {
        val valid = PlotLabelRect(10f, 10f, 50f, 50f)
        val nanRect = PlotLabelRect(Float.NaN, 10f, 50f, 50f)
        val infRect = PlotLabelRect(10f, Float.POSITIVE_INFINITY, 50f, 80f)
        assertTrue(valid.isFinite())
        assertFalse(nanRect.isFinite())
        assertFalse(infRect.isFinite())
        assertFalse(valid.overlaps(nanRect))
        assertFalse(infRect.overlaps(valid))
        assertEquals(0f, nanRect.overlapArea(valid), 0f)

        assertFalse(shouldShowMeridianLabel(Float.NaN, 320f, 68f, 32f))
        assertFalse(shouldShowMeridianLabel(120f, Float.POSITIVE_INFINITY, 68f, 32f))
        assertFalse(shouldShowMeridianLabel(120f, 0f, 68f, 32f))
        assertFalse(shouldShowMeridianLabel(120f, 80f, 68f, 32f))

        assertFalse(shouldShowParallelLabel(Float.NEGATIVE_INFINITY, 220f, 60f, 56f))
        assertFalse(shouldShowParallelLabel(120f, Float.NaN, 60f, 56f))
        assertFalse(shouldShowParallelLabel(120f, -10f, 60f, 56f))
        assertFalse(shouldShowParallelLabel(120f, 100f, 60f, 56f))

        val (hiddenNan, rectNan) = chooseCaptionPlacement(
            centerX = Float.NaN,
            centerY = 120f,
            captionWidthPx = 100f,
            captionHeightPx = 22f,
            pinOffsetPx = 34f,
            canvasWidthPx = 320f,
            canvasHeightPx = 220f,
            occupied = listOf(valid),
            required = true,
        )
        assertEquals(CaptionPlacement.Hidden, hiddenNan)
        assertNull(rectNan)

        // Compact <240dp canvas: scale bar blocks below, required cluster caption flips cleanly above.
        val compactScaleBar = PlotLabelRect(0f, 156f, 144f, 220f)
        val (compactPlacement, compactRect) = chooseCaptionPlacement(
            centerX = 110f,
            centerY = 140f,
            captionWidthPx = 136f,
            captionHeightPx = 22f,
            pinOffsetPx = 34f,
            canvasWidthPx = 280f,
            canvasHeightPx = 220f,
            occupied = listOf(compactScaleBar, nanRect),
            required = true,
        )
        assertEquals(CaptionPlacement.Above, compactPlacement)
        assertNotNull(compactRect)
        assertFalse(compactRect!!.overlaps(compactScaleBar))

        // Required caption prefers the side with smaller overlap when both sides collide.
        val heavyBelow = PlotLabelRect(60f, 160f, 180f, 210f)
        val lightAbove = PlotLabelRect(150f, 95f, 180f, 125f)
        val (preferred, _) = chooseCaptionPlacement(
            centerX = 120f,
            centerY = 140f,
            captionWidthPx = 120f,
            captionHeightPx = 22f,
            pinOffsetPx = 34f,
            canvasWidthPx = 320f,
            canvasHeightPx = 360f,
            occupied = listOf(heavyBelow, lightAbove),
            required = true,
        )
        assertEquals(CaptionPlacement.Above, preferred)
    }
}
