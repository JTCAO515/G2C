package cn.go2china.android.hk.trips.map

import org.junit.Assert.*
import org.junit.Test

class MapNavigationHandoffTest {
    private val hk = MapNavigationHandoff.HK_PACKAGE
    private val validStop = MapStop(
        TripMapPoint(
            id = "private-id-123",
            name = "Forbidden City (North Gate)",
            day = 1,
            city = "北京",
            time = "09:00",
            coordinate = TripMapCoordinate("116.397128", "39.916527", "GCJ-02"),
            address = "Private room 405, secret note",
        ),
        number = 1,
    )

    @Test fun buildsSafeGeoUriWithoutPrivateAddressOrStopIdAndEncodesDelimiters() {
        val target = requireNotNull(MapNavigationHandoff.buildTarget(validStop))
        assertEquals("39.916527", target.geoUri.substringAfter("geo:").substringBefore(","))
        assertTrue(target.geoUri.startsWith("geo:39.916527,116.397128?q=39.916527,116.397128("))
        assertTrue(target.geoUri.endsWith(")"))
        assertFalse(target.geoUri.contains("private-id-123"))
        assertFalse(target.geoUri.contains("405"))
        assertFalse(target.geoUri.contains("secret"))
        assertTrue(MapNavigationHandoff.isSafeGeoUri(target.geoUri))
        // Snapshot strings stay intact.
        assertEquals("116.397128", validStop.point.coordinate?.longitude)
        assertEquals("39.916527", validStop.point.coordinate?.latitude)
    }

    @Test fun sanitizesControlCharactersAndTruncatesLongNames() {
        val dirty = validStop.copy(
            point = validStop.point.copy(
                name = "Place\nName\t&inject=1#frag " + "A".repeat(120),
            ),
        )
        val target = requireNotNull(MapNavigationHandoff.buildTarget(dirty))
        assertTrue(target.label.length <= 80)
        assertFalse(target.label.contains('\n'))
        assertFalse(target.label.contains('\t'))
        assertTrue(MapNavigationHandoff.isSafeGeoUri(target.geoUri))
        assertFalse(target.geoUri.contains('#'))
        assertFalse(target.geoUri.contains('&'))
    }

    @Test fun rejectsMissingOrNonGcj02OrMalformedCoordinates() {
        val invalidCoords = listOf(
            null,
            TripMapCoordinate("116.39", "39.91", "WGS-84"),
            TripMapCoordinate("200", "39.91", "GCJ-02"),
            TripMapCoordinate("116.39", "-95", "GCJ-02"),
            TripMapCoordinate("NaN", "39.91", "GCJ-02"),
            TripMapCoordinate("", "39.91", "GCJ-02"),
        )
        for (coord in invalidCoords) {
            val stop = MapStop(validStop.point.copy(coordinate = coord), 1)
            assertNull(MapNavigationHandoff.buildTarget(stop))
        }
        assertEquals(
            MapNavigationResult.BlockedUnverifiedTarget,
            MapNavigationHandoff.dispatch(null, true, hk, false, true) { error("Must not launch") },
        )
    }

    @Test fun requiresExplicitConfirmationAndBlocksProbeWrongPackageAndEndedSession() {
        val target = requireNotNull(MapNavigationHandoff.buildTarget(validStop))
        assertEquals(
            MapNavigationResult.ConfirmationRequired,
            MapNavigationHandoff.dispatch(target, confirmed = false, hk, isProbe = false, isSessionCurrent = true) {
                error("Unconfirmed launch")
            },
        )
        assertEquals(
            MapNavigationResult.BlockedInProbe,
            MapNavigationHandoff.dispatch(target, confirmed = true, hk, isProbe = true, isSessionCurrent = true) {
                error("Probe launch")
            },
        )
        assertEquals(
            MapNavigationResult.BlockedPackageOrSession,
            MapNavigationHandoff.dispatch(target, confirmed = true, "${hk}probe", isProbe = false, isSessionCurrent = true) {
                error("Wrong package launch")
            },
        )
        assertEquals(
            MapNavigationResult.BlockedPackageOrSession,
            MapNavigationHandoff.dispatch(target, confirmed = true, hk, isProbe = false, isSessionCurrent = false) {
                error("Ended session launch")
            },
        )
    }

    @Test fun dispatchesOnceOnConfirmationAndReturnsUnavailableGracefully() {
        val target = requireNotNull(MapNavigationHandoff.buildTarget(validStop))
        var launchedUri: String? = null
        var calls = 0
        assertEquals(
            MapNavigationResult.Launched,
            MapNavigationHandoff.dispatch(target, true, hk, false, true) {
                calls += 1
                launchedUri = it
                true
            },
        )
        assertEquals(1, calls)
        assertEquals(target.geoUri, launchedUri)

        var failCalls = 0
        assertEquals(
            MapNavigationResult.HandlerUnavailable,
            MapNavigationHandoff.dispatch(target, true, hk, false, true) {
                failCalls += 1
                false
            },
        )
        assertEquals(1, failCalls)
    }

    @Test fun safeGeoUriCheckRejectsForeignSchemesAndInjection() {
        assertFalse(MapNavigationHandoff.isSafeGeoUri("https://example.com"))
        assertFalse(MapNavigationHandoff.isSafeGeoUri("geo:39.9,116.4?q=39.9,116.4&extra=1"))
        assertFalse(MapNavigationHandoff.isSafeGeoUri("geo:95.0,116.4?q=95.0,116.4"))
        assertFalse(MapNavigationHandoff.isSafeGeoUri("geo:39.9,116.4?q=http://evil"))
        assertTrue(MapNavigationHandoff.isSafeGeoUri("geo:39.916527,116.397128?q=39.916527,116.397128"))
    }
}
