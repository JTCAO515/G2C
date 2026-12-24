package cn.go2china.android

import cn.go2china.android.hk.core.HkRequest
import cn.go2china.android.hk.trips.Journey as ReadJourney
import cn.go2china.android.hk.trips.Trips
import cn.go2china.android.journey.Outcome
import org.junit.Assert.*
import org.junit.Test
import java.time.Instant
import java.time.LocalDate
import java.time.ZoneId

class ArrivalContextTest {
    @Test fun onlyTheExplicitArrivedSceneSuppliesCurrentSameSessionEvidence() {
        val source = ProbeClient(ProbeMode.Arrived)
        val context = WishlistContext(source, ::probeCatalogId)
        assertNull(context.target)
        val trip = ReadJourney(Trips(context))
        assertEquals(Outcome.Loaded, trip.refresh())
        val id = context.target!!.tripId!!
        assertEquals(trip.guide!!.revision.tripId, id)
        val verified = source.arrival(id)!!
        val zone = ZoneId.systemDefault()
        val midnight = LocalDate.now(zone).plusDays(1).atStartOfDay(zone).toInstant()
        assertEquals(midnight, verified.validUntil(source, true, Instant.now(), zone))
        assertNull(verified.validUntil(source, false, Instant.now(), zone))
        assertNull(verified.validUntil(source, true, midnight, zone))
        assertNull(verified.validUntil(ProbeClient(ProbeMode.Arrived, source.scope), true, Instant.now(), zone))
        assertNull(source.arrival("not-this-trip"))
        assertEquals(Outcome.Loaded, trip.refresh())
        assertEquals(verified.dayKey, source.arrival(id)!!.dayKey)
        context.execute(HkRequest("POST", "/v1/journey/ops", byteArrayOf()))
        assertNull(context.target)
        source.close()
        assertNull(verified.validUntil(source, true, Instant.now(), zone))
    }

    @Test fun aFutureArrivalAndAnOrdinaryTripDoNotProveArrival() {
        for (mode in listOf(ProbeMode.PreArrival, ProbeMode.Today, ProbeMode.Upcoming, ProbeMode.Completed)) {
            val source = ProbeClient(mode)
            val context = WishlistContext(source)
            val journey = ReadJourney(Trips(context))
            assertEquals(Outcome.Loaded, journey.refresh())
            assertNull(source.arrival(context.target!!.tripId!!))
            if (mode == ProbeMode.PreArrival) assertEquals(LocalDate.now().plusDays(1), journey.guide!!.start)
        }
    }
}
