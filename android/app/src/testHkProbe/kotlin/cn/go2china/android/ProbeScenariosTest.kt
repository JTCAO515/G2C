package cn.go2china.android

import cn.go2china.android.hk.core.HkRequest
import cn.go2china.android.hk.lio.Accepted
import cn.go2china.android.hk.lio.LioChat
import cn.go2china.android.hk.lio.LioSend
import cn.go2china.android.hk.lio.LioWire
import cn.go2china.android.hk.lio.OriginalRun
import cn.go2china.android.hk.me.ConsentKind
import cn.go2china.android.hk.me.MeApi
import cn.go2china.android.hk.me.PrivacyDecision
import cn.go2china.android.hk.me.choose
import cn.go2china.android.hk.me.memories
import cn.go2china.android.hk.trips.*
import cn.go2china.android.hk.trips.Journey as HkJourney
import cn.go2china.android.journey.Outcome
import cn.go2china.android.journey.response
import org.junit.Assert.*
import org.junit.Rule
import org.junit.Test
import org.junit.rules.TemporaryFolder

class ProbeScenariosTest {
    @get:Rule val folder = TemporaryFolder()
    private val client = ProbeClient(ProbeMode.Beijing)

    @Test fun recomputedTripVerifiedOnReadbackOnly() {
        val trips = Trips(client)
        val current = HkJourney(trips)
        assertEquals(Outcome.Loaded, current.refresh())
        val old = current.view!!.trip!!
        val snapshot = trips.detail(trips.listSaved(Edition.Rich).rows.single())!!
        assertEquals(old.revision, snapshot.revision)
        assertEquals("故宫博物院", trips.placeChecks(snapshot)[old.stops.first().id])
        assertEquals(Outcome.ReviewReady, current.preview(current.view!!.offers.single()))
        assertEquals("14:30", current.review!!.change.after.time)
        assertEquals(2L, current.view!!.trip!!.revision.version)
        assertEquals(Outcome.ReadCurrent, current.accept(current.review!!))
        assertEquals(Outcome.Verified, current.refresh())
        assertEquals(3L, current.view!!.trip!!.revision.version)
        assertEquals(old.stops[4], current.view!!.trip!!.stops[4])
        assertTrue(current.view!!.offers.isEmpty())
    }

    @Test fun manualRecordRecoveryAndImportAreSeparate() {
        val trips = Trips(client)
        val id = "manual-trip"
        val old = trips.needs(id)!!
        assertEquals(1L, old.version)
        assertEquals(old.hash, trips.needs(id, 1)!!.hash)
        val edit = trips.partySize(id, old, 3, "3")
        assertEquals(503, assertThrows(TripFailure::class.java) { edit.confirm() }.status)
        assertThrows(IllegalStateException::class.java) { edit.confirm() }
        assertEquals(2L, trips.recover())
        assertEquals(2L, trips.needs(id)!!.version)
        assertEquals(old.hash, trips.needs(id, 1)!!.hash)
        val current = HkJourney(trips)
        current.refresh()
        assertThrows(IllegalArgumentException::class.java) { current.importPartySize(4, false) }
        assertEquals("saved", current.importPartySize(4, true).confirm())
        current.refresh()
        assertEquals(409, assertThrows(TripFailure::class.java) { current.importPartySize(4, true).confirm() }.status)
        assertEquals(2L, trips.needs(id)!!.version)
    }

    @Test fun freshManualReviewCanConfirmAndCheckTheSecondOriginal() {
        val trips = Trips(client)
        val editor = ManualNeeds(trips)
        val first = editor.open("manual-trip")!!
        editor.revision(first)
        assertThrows(TripFailure::class.java) { editor.save(first, "3") }
        assertEquals(2L, trips.recover())
        val second = editor.open("manual-trip")!!
        assertEquals(3, editor.revision(second).party())
        assertEquals(3L, editor.save(second, "4"))
        assertEquals(3L, editor.receipt())
    }

    @Test fun messageReceiptUsesOuterBytesWhileRunUsesItsOwnOriginal() {
        val chat = LioChat(client, folder.root)
        val page = chat.refresh().page!!
        val cid = page.conversationId!!
        assertEquals("explore-en", page.messages.first().messageId)
        val source = ConversationTrips(Trips(client)) { tripTimeline(client, it) }
        val history = source.current()!!
        assertEquals("Synthetic S4 summary", history.current!!.title)
        assertTrue(source.places(history.current!!).isEmpty())
        assertThrows(TripFailure::class.java) { source.previous() }
        assertFalse(chat.supportOffered(page, page.messages.first()))
        val q = LioSend.create("probe-question", "help", "en")
        assertEquals(cid, q.confirm(client.execute(q.post()).body))
        assertEquals(cid, q.confirmLookup(client.execute(q.lookup()).body))
        val latest = chat.refresh().page!!
        assertTrue(chat.supportOffered(latest, latest.messages.last()))
        val details = chat.details(latest, latest.messages.last())
        assertFalse(details.active)
        assertEquals("not_requested", details.draft().outcome)
        val display = response(client.execute(HkRequest("GET", "/v6/run-display?message_id=${q.messageId}")).body)
        val original = display["reference"].asJsonObject.deepCopy()
        listOf("version", "message_version", "selection_epoch", "context_kind", "context_id", "context_version")
            .forEach { original.remove(it) }
        assertNotEquals(q.digest, original["input_sha256"].asString)
        val run = OriginalRun(Accepted(client, original, 2))
        assertEquals("completed", run.display(true).status)
        assertEquals("not_requested", run.draftStatus().outcome)
        assertEquals(404, client.execute(HkRequest("GET", "/v6/run-display?message_id=other")).status)
        assertEquals(404, client.execute(LioWire.timeline(version = 2)).status)
    }

    @Test fun explicitLegacySampleNeverBorrowsV4Context() {
        val legacy = ProbeClient(ProbeMode.Legacy)
        val source = ConversationTrips(Trips(legacy)) { tripTimeline(legacy, it) }
        val page = source.previous()
        assertTrue(source.preview(page, 0)!!.single().single().contains("Jingshan"))
        assertEquals(404, legacy.execute(LioWire.timeline()).status)
        assertEquals(404, client.execute(HkRequest("GET",
            "/v2/lio/itinerary-preview?conversation_id=${page.conversationId}&message_id=legacy-preview")).status)
    }

    @Test fun privacyChoicesAreScopedAndNoIrreversibleRouteExists() {
        val api = MeApi(client)
        for (kind in ConsentKind.entries) {
            val before = api.consent(kind)
            assertFalse(before.recorded)
            assertTrue(api.choose(kind, before, PrivacyDecision.AGREE).granted)
            if (kind == ConsentKind.MEMORY) assertTrue(api.memories().rows.isEmpty())
            assertFalse(api.choose(kind, api.consent(kind), PrivacyDecision.WITHDRAW).granted)
        }
        assertEquals(404, client.execute(HkRequest("POST", "/v1/memory-erasures", byteArrayOf())).status)
        client.close()
        val next = MeApi(ProbeClient(ProbeMode.Beijing))
        assertFalse(next.consent(ConsentKind.REVIEW).recorded)
        assertFalse(next.consent(ConsentKind.MEMORY).recorded)
    }
}
