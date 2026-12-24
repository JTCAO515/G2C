package cn.go2china.android

import cn.go2china.android.hk.core.HkClient
import cn.go2china.android.hk.core.HkRequest
import cn.go2china.android.hk.core.HkResponse
import cn.go2china.android.hk.tools.picks.*
import cn.go2china.android.hk.trips.Journey as ReadJourney
import cn.go2china.android.hk.trips.Trips
import cn.go2china.android.journey.Outcome
import org.junit.Assert.*
import org.junit.Test
import java.io.File
import java.io.IOException

class WishlistContextTest {
    private val read = HkRequest("GET", "/v1/journey")

    @Test fun onlyAnObservedCurrentPlanCanSelectTheTripAndCity() {
        val client = ProbeClient(ProbeMode.Today)
        val context = WishlistContext(client, ::probeCatalogId)
        assertNull(context.target)
        val journey = ReadJourney(Trips(context))
        assertEquals(Outcome.Loaded, journey.refresh())
        val target = context.target!!
        assertEquals(journey.guide!!.revision.tripId, target.tripId)
        assertEquals(7, target.stopCount)
        assertEquals("beijing", target.cityId)
        val list = WishList(target, emptyList())
        val catalog = readPicks(File("src/main/assets", PICKS_FILE).readBytes(), emptySet()).associateBy { it.id }
        assertEquals(WishStatus.InTrip, list.status(catalog.getValue("pl_bj_gugong")))
        assertEquals(WishStatus.Available, list.status(catalog.getValue("pl_bj_badaling")))
        client.close()
        assertNull(context.target)
    }

    @Test fun noCityIsInferredFromACompletedJourneyOrAnUnknownArea() {
        val completed = WishlistContext(ProbeClient(ProbeMode.Completed))
        completed.execute(read)
        assertNull(completed.target!!.cityId)
        val upcoming = WishlistContext(ProbeClient(ProbeMode.Upcoming))
        upcoming.execute(read)
        assertEquals("beijing", upcoming.target!!.cityId)
        assertNull(WishTarget("trip", city = "not in the directory").cityId)
    }

    @Test fun aVerifiedEmptyAccountCanUseAPersonalListWhileANetworkFailureCannot() {
        val empty = ProbeClient()
        var fail = false
        val client = object : HkClient by empty {
            override fun execute(request: HkRequest): HkResponse {
                if (fail) throw IOException("offline")
                return empty.execute(request)
            }
        }
        val context = WishlistContext(client)
        assertNull(context.target)
        context.execute(read)
        assertEquals(WishTarget(null), context.target)
        fail = true
        assertThrows(IOException::class.java) { context.execute(read) }
        assertNull(context.target)
    }

    @Test fun anOlderReadCannotReviveATargetAfterAWriteStarts() {
        val source = ProbeClient(ProbeMode.Today)
        lateinit var context: WishlistContext
        var invalidate = false
        val delayed = object : HkClient by source {
            override fun execute(request: HkRequest): HkResponse {
                val result = source.execute(request)
                if (invalidate && request === read) context.execute(HkRequest("POST", "/v1/journey/ops", byteArrayOf()))
                return result
            }
        }
        context = WishlistContext(delayed)
        context.execute(read)
        assertNotNull(context.target)
        invalidate = true
        context.execute(read)
        assertNull(context.target)
    }

    @Test fun aCopiedPlaceNameOrBadDigestCannotEstablishAContext() {
        val source = ProbeClient(ProbeMode.Today)
        val noCatalog = WishlistContext(source)
        noCatalog.execute(read)
        assertTrue(noCatalog.target!!.placeIds.isEmpty())
        val changed = object : HkClient by source {
            override fun execute(request: HkRequest): HkResponse {
                val reply = source.execute(request)
                val json = probeJson(reply.body.decodeToString())
                json.getAsJsonObject("trip").addProperty("content_sha256", "0".repeat(64))
                return probeReply(json)
            }
        }
        val context = WishlistContext(changed)
        context.execute(read)
        assertNull(context.target)
    }
}
