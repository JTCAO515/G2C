package cn.go2china.android

import cn.go2china.android.hk.core.*
import cn.go2china.android.hk.tools.Field
import cn.go2china.android.hk.tools.Tool
import cn.go2china.android.hk.tools.Toolkit
import cn.go2china.android.hk.tools.perform
import cn.go2china.android.hk.trips.*
import cn.go2china.android.shell.AppNavigation
import kotlinx.coroutines.runBlocking
import cn.go2china.android.hk.trips.Journey as ReadJourney
import cn.go2china.android.journey.Outcome
import cn.go2china.android.journey.response
import org.junit.Assert.*
import org.junit.Test
import org.junit.Rule
import org.junit.rules.TemporaryFolder
import javax.crypto.KeyGenerator

class ProbeLinkTest {
    @get:Rule val folder = TemporaryFolder()

    @Test fun todayToolsUseTheInstalledOfflineHostAndRejectUnsupportedRoutes() {
        val a = ProbeClient(ProbeMode.Today)
        val kit = Toolkit(a, "en", AppNavigation(isProbe = true) { error("No external navigation") })
        val guide = ReadJourney(Trips(a))
        assertEquals(Outcome.Loaded, guide.refresh())
        val revision = guide.guide!!.revision
        for (tool in listOf(Tool.TaxiSearch, Tool.Nearby, Tool.Reverse, Tool.Transport, Tool.Flight, Tool.Translate)) {
            val fields = ProbeToolSamples.choices(tool, "en", false, false).first().fields
            val data = tool.fields.associateWith { it.default() } + fields + (Field.Source to "en")
            val receipt = runBlocking { kit.perform(tool, data, null) }
            assertNotNull(tool.name, receipt.report)
        }
        for (path in listOf("menu/explain", "translate/image-layout", "taxi/estimate", "metro/nearby")) {
            val request = HkRequest("POST", "/v1/tools/$path", "{}".encodeToByteArray(), "application/json")
            assertEquals(path, 400, a.execute(request).status)
        }
        assertEquals(404, a.execute(HkRequest("POST", "/v1/tools/taxi/link")).status)
        assertEquals(404, a.execute(HkRequest("GET", "/v1/tools/menu/explain")).status)
        assertEquals(Outcome.Loaded, guide.refresh())
        assertEquals(revision, guide.guide!!.revision)
    }

    @Test fun conflictHappensOnlyAfterConfirmationAndNeverReportsOurEditAsSaved() {
        val account = ProbeClient(ProbeMode.Conflict)
        val writes = mutableListOf<HkRequest>()
        val recording = object : HkClient by account {
            override fun execute(request: HkRequest): HkResponse {
                if (request.path.endsWith("/accept")) writes += request
                return account.execute(request)
            }
        }
        val api = Trips(recording, TripJournal())
        val journey = ReadJourney(api)
        assertEquals(Outcome.Loaded, journey.refresh())
        val original = journey.view!!.trip!!
        assertEquals(2L, original.revision.version)
        assertEquals(Outcome.ReviewReady, journey.preview(journey.view!!.offers.single()))
        assertEquals(Outcome.Loaded, journey.refresh())
        assertEquals(original, journey.view!!.trip)
        assertTrue(writes.isEmpty())
        assertEquals(Outcome.ReviewReady, journey.preview(journey.view!!.offers.single()))
        val display = journey.review!!
        assertEquals("14:30", display.change.after.time)
        assertTrue(display.change.after.name.contains("首都博物馆"))
        assertEquals(Outcome.Rejected("stale"), journey.accept(display))
        assertTrue(api.journal.journeys.isEmpty())
        val accepted = writes.single()
        val raw = accepted.body!!
        val input = response(raw)
        val action = input["client_action_id"].asString
        val lookup = HkRequest("GET", "/v1/journey/actions?id=$action")
        val receipt = account.execute(lookup)
        assertEquals(action, response(receipt.body)["action_id"].asString)
        assertEquals("not_saved", response(receipt.body)["state"].asString)
        assertEquals("stale", response(receipt.body)["reason"].asString)
        assertEquals(404, ProbeClient(ProbeMode.Beijing).execute(lookup).status)
        assertEquals(Outcome.Loaded, journey.refresh())
        val newest = journey.view!!.trip!!
        assertEquals(3L, newest.revision.version)
        assertEquals(original.revision.tripId, newest.revision.tripId)
        assertTrue(newest.stops[3].location.name.contains("什刹海"))
        assertEquals("14:30", newest.stops[3].location.time)
        assertEquals("18:30", newest.stops[4].location.time)
        assertEquals(original.stops.filterIndexed { i, _ -> i != 3 }, newest.stops.filterIndexed { i, _ -> i != 3 })
        assertTrue(journey.view!!.offers.isEmpty())
        assertEquals(newest.revision, api.detail(api.listSaved(Edition.Rich).rows.single())!!.revision)
        assertThrows(IllegalArgumentException::class.java) { journey.accept(display) }
        assertEquals(1, writes.size)

        // The transport returns the original result even for a repeated identical byte stream.
        assertArrayEquals(receipt.body, account.execute(accepted).body)
        input.addProperty("confirmation", "changed")
        val reused = account.execute(HkRequest("POST", accepted.path, input.toString().encodeToByteArray()))
        assertEquals("id_reused", response(reused.body)["reason"].asString)
        assertArrayEquals(receipt.body, account.execute(lookup).body)
        assertEquals(Outcome.Loaded, journey.refresh())
        assertEquals(newest, journey.view!!.trip)
    }

    @Test fun olderPagesHaveNoCurrentOrUndoAndOnlyBelongToTheirConversation() {
        val e = ProbeClient(ProbeMode.Beijing)
        val api = Trips(e)
        val cid = tripTimeline(e, 4).conversationId!!
        val viewer = ConversationTrips(api) { tripTimeline(e, it) }
        val initial = viewer.current()!!
        val joined = viewer.earlier(initial)
        assertSame(initial.current, joined.current)
        assertEquals(listOf(2L, 1L), joined.prior.map { it.revision!!.version })
        assertNull(joined.before)
        assertThrows(IllegalArgumentException::class.java) { joined.earlier(api) }
        assertThrows(IllegalArgumentException::class.java) { initial.earlier(Trips(ProbeClient(ProbeMode.Empty))) }
        val last = api.history(4, cid, initial.before!!)
        assertNull(last.current)
        assertNull(last.undo)
        assertNull(last.before)
        val cards = listOf(initial.current!!) + initial.prior + last.prior
        assertEquals(listOf(3L, 2L, 1L), cards.map { it.revision!!.version })
        assertEquals(1, cards.map { it.tripId }.distinct().size)
        assertEquals(3, cards.map { it.revision!!.sha256 }.distinct().size)
        assertTrue(last.prior.single().days.single().single().contains("前门"))
        assertThrows(TripFailure::class.java) { api.history(4, cid, 4) }
        val c = ProbeClient(ProbeMode.Upcoming)
        val other = tripTimeline(c, 4).conversationId!!
        assertNotEquals(cid, other)
        assertThrows(TripFailure::class.java) { Trips(c).history(4, cid, 2) }
        val upcoming = Trips(c).history(4, other)
        assertEquals(2L, upcoming.current!!.revision!!.version)
        assertEquals(1L, upcoming.prior.single().revision!!.version)
        assertNull(upcoming.before)
        val j = ProbeClient(ProbeMode.History)
        assertThrows(TripFailure::class.java) { Trips(j).history(4, cid, 2) }
        assertNull(Trips(j).history(4, tripTimeline(j, 4).conversationId).current)
        e.close()
        assertThrows(HkSessionLost::class.java) { api.history(4, cid, 2) }
        val legacy = Trips(ProbeClient(ProbeMode.Legacy))
        val old = legacy.history(1)
        assertEquals(2, old.earlier(legacy).prior.size)
        val end = legacy.history(1, before = old.before!!)
        assertNull(end.current)
        assertNull(end.undo)
        assertNull(end.before)
        assertTrue(end.prior.single().title.contains("初拟"))
        assertEquals(old.current!!.tripId, end.prior.single().tripId)
        assertNull(Trips(ProbeClient(ProbeMode.Empty)).history(1).current)
    }

    @Test fun remindersMatchTheRequestedKindsAndTheExactGreatWallStop() {
        val a = ProbeClient(ProbeMode.Today)
        val api = Trips(a)
        val row = api.listSaved(Edition.Rich).rows.single()
        val journey = ReadJourney(api)
        assertEquals(Outcome.Loaded, journey.refresh())
        val guide = journey.guide!!
        val path = "/v1/trip-reminders?trip_id=${row.revision.tripId}&kinds=booking_release&version=TRIP-REMINDERS.2&language=en"
        val triggers = api.read(path)["triggers"].asJsonArray
        assertEquals(2, triggers.size())
        assertTrue(triggers.all { it.asJsonObject["proposal"].asJsonArray.any { action -> action.asString == "mute_kind" } })
        for (language in listOf("zh", "en")) {
            assertTrue(api.reminders(row, setOf(Kind.closed_day), language).isEmpty())
            val active = api.reminders(row, setOf(Kind.booking_release), language).single()
            assertEquals(if (language == "zh") "核对长城门票" else "Check Great Wall tickets", active.title)
            val day = guide.reminderDay(active)!!
            assertEquals(3, day.number)
            assertEquals("慕田峪长城", day.stops.single { it.id == active.itemId }.zh)
        }
        assertEquals(404, a.execute(HkRequest("GET", path + "&language=zh")).status)
        val key = KeyGenerator.getInstance("AES").generateKey()
        val vault = Roadbook(api, folder.root) { key }
        val board = TripAlerts(journey, vault)
        val card = board.load(guide, "en").single()
        assertTrue(card.canMute && card.canDismiss)
        assertEquals("慕田峪长城", board.target(card).stop.zh)
        board.setMuted(Kind.booking_release, true, card)
        assertThrows(IllegalArgumentException::class.java) { board.target(card) }
        assertTrue(board.load(guide, "zh").isEmpty())
        val other = Roadbook(Trips(ProbeClient(ProbeMode.Upcoming)), folder.root) { key }
        assertTrue(other.alertChoices().muted.isEmpty())
        board.setMuted(Kind.booking_release, false)
        val restored = board.load(guide, "zh").single()
        board.dismiss(restored)
        assertTrue(board.load(guide, "en").isEmpty())
        val past = Trips(ProbeClient(ProbeMode.Completed))
        val old = past.listSaved(Edition.Rich).rows.single()
        assertTrue(past.reminders(old, setOf(Kind.booking_release), "en").isEmpty())
    }
}
