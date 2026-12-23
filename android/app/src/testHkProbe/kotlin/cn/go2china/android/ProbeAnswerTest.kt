package cn.go2china.android

import cn.go2china.android.hk.auth.RecoveryPractice
import cn.go2china.android.hk.auth.SavedBook
import cn.go2china.android.hk.auth.readSessionBook
import cn.go2china.android.hk.core.*
import cn.go2china.android.hk.lio.*
import cn.go2china.android.hk.me.ConsentKind
import cn.go2china.android.hk.trips.Trips
import cn.go2china.android.hk.trips.TripFailure
import cn.go2china.android.hk.trips.Journey as CurrentTrip
import cn.go2china.android.hk.trips.Roadbook
import cn.go2china.android.journey.Outcome
import javax.crypto.KeyGenerator
import cn.go2china.android.hk.trips.history
import cn.go2china.android.journey.response
import org.junit.Assert.*
import org.junit.Rule
import org.junit.Test
import org.junit.rules.TemporaryFolder

class ProbeAnswerTest {
    @get:Rule val folder = TemporaryFolder()

    @Test fun cardsRequireTheOriginalOwnerAndExplicitReadOfTheMatchingV2Conversation() {
        val n = ProbeClient(ProbeMode.Answers)
        val view = response(n.execute(LioWire.timeline()).body)
        val cid = view["conversation_id"].asString
        val query = HkRequest("GET", "/v2/lio/timeline?conversation_id=$cid&accepts=LIO-answer-rich.2")
        val page = LioChat(n, folder.root).refresh().page!!
        val legacy = response(n.execute(query).body)
        val rows = legacy["messages"].asJsonArray
        assertEquals(4, rows.size())
        assertEquals(4, page.messages.map { it.messageId }.distinct().size)
        assertEquals(cid, legacy["conversation_id"].asString)
        rows.forEachIndexed { i, item ->
            val original = item.asJsonObject
            val projected = view["messages"].asJsonArray[i].asJsonObject
            for (field in listOf("message_id", "text", "answer", "sources", "memory")) {
                assertEquals(original[field], projected[field])
            }
            assertFalse(projected.has("rich") || projected.has("layout"))
            assertEquals("LIO-answer-rich.2", original["rich"].asJsonObject["version"].asString)
            assertFalse(original["rich"].asJsonObject.has("trip_receipt"))
        }
        val cards = page.messages.map { ReplyOrigin(n, page, it).cards()!! }
        assertTrue(cards[0].hiddenMemory)
        assertTrue(cards[0].preferences.isEmpty())
        assertTrue(cards[1].cards.single() is AnswerCard.Phrase)
        assertEquals(2, (cards[2].cards.single() as AnswerCard.Allergy).options.size)
        assertEquals(listOf("故宫", "景山公园", "王府井"), cards[3].places.map { it.name })
        assertTrue(cards[3].cards.single() is AnswerCard.Metro)
        assertTrue(page.messages.first().sources.isEmpty())
        assertEquals(1, page.messages.last().sources.size)
        assertFalse(view.toString().contains("mem-71c2"))
        val consent = response(n.execute(HkRequest("GET", ConsentKind.MEMORY.path)).body)
        assertEquals("withdrawn", consent["state"].asString)
        assertEquals(400, ProbeClient(ProbeMode.Answers).execute(query).status)
        assertNotEquals(200, ProbeClient(ProbeMode.Empty).execute(query).status)
        assertEquals(400, n.execute(HkRequest("GET", query.path.replace(".2", ".1"))).status)
        n.close()
        assertThrows(HkSessionLost::class.java) { n.execute(query) }
    }

    @Test fun progressFailureCannotManufactureAReplyOrChangeTheOriginalMessage() {
        val o = ProbeClient(ProbeMode.Progress)
        val requests = mutableListOf<HkRequest>()
        val client = object : HkClient by o {
            override fun execute(request: HkRequest): HkResponse {
                requests.add(request)
                return o.execute(request)
            }
        }
        val service = LioChat(client, folder.root)
        val initial = service.refresh().page!!
        val cid = initial.conversationId!!
        val pending = initial.messages.last()
        assertEquals("unavailable", initial.messages.first().failure)
        assertEquals("failed", service.details(initial, initial.messages.first()).status)
        assertEquals("running", service.details(initial, pending).status)
        assertTrue(pending.pending && pending.answer.isEmpty())
        assertEquals(503, assertThrows(HkFailure::class.java) { service.progress(initial) }.status)
        assertNull(service.refresh().page!!.messages.last().itinerary)
        val first = service.progress(initial).page!!
        var page = first
        val phases = mutableSetOf<String>()
        repeat(16) {
            page = service.continueReading(page).page!!
            val record = page.messages.last()
            assertEquals(pending.messageId, record.messageId)
            assertEquals(2, page.messages.size)
            assertEquals(cid, page.conversationId)
            if (record.activity == "checking_places") phases += "places"
            if (record.pending && record.answer.isNotBlank()) phases += "stream"
            if (record.pending) assertNull(record.itinerary)
        }
        assertEquals(setOf("places", "stream"), phases)
        val done = page.messages.last()
        assertEquals("completed", service.details(page, done).status)
        assertNull(done.progress)
        assertNotNull(done.itinerary)
        val stops = ReplyOrigin(client, page, done).trip()!!
        assertEquals(7, stops.size)
        assertTrue(stops.values.single { it.zh == "故宫博物院" }.address!!.contains("景山"))
        val c = ProbeClient(ProbeMode.Upcoming)
        val stale = LioChat(c, folder.root).page()
        assertEquals(404, assertThrows(TripFailure::class.java) {
            ReplyOrigin(c, stale, stale.messages.single()).trip()
        }.status)
        val latest = service.probe(cid)!!
        assertTrue(latest.settled)
        assertEquals(2L, latest.position)
        assertEquals(pending.messageId, latest.messageId)
        assertTrue(requests.all { it.method == "GET" })
        val api = Trips(client)
        val ref = api.history(4, cid).current!!.revision!!
        val card = response(o.execute(LioWire.timeline()).body)["messages"].asJsonArray.last().asJsonObject["trip"].asJsonObject
        val detail = api.read("/v7/trip-structured?trip_id=${ref.tripId}")["trip"].asJsonObject
        assertEquals(ref.version, detail["version"].asLong)
        assertEquals(ref.sha256, detail["content_sha256"].asString)
        assertEquals(card["trip_id"], detail["trip_id"])
        assertEquals(card["trip_version"], detail["version"])
        assertEquals(card["content_sha256"], detail["content_sha256"])
        assertEquals(card["days"].asJsonArray.size(), detail["content"].asJsonObject["days"].asJsonArray.size())
        val b = ProbeClient(ProbeMode.Empty)
        assertNotEquals(200, b.execute(LioWire.timeline(cid)).status)
        assertNotEquals(200, b.execute(HkRequest("GET", "/v4/lio/timeline/status?conversation_id=$cid")).status)
        o.close()
        assertThrows(HkSessionLost::class.java) { service.probe(cid) }
    }

    @Test fun onlyExplicitStopAffectsTheCurrentPendingRunAndItCannotResume() {
        val o = ProbeClient(ProbeMode.Progress)
        val service = LioChat(o, folder.root)
        val page = service.refresh().page!!
        val run = service.details(page, page.messages.last())
        run.progress()
        assertEquals("running", run.status)
        val foreign = HkRequest("POST", "/v2/run-cancellations",
            """{"version":"RUN-cancel.2","message_id":"different"}""".encodeToByteArray(), "application/json")
        assertEquals(400, o.execute(foreign).status)
        run.refresh()
        assertTrue(run.active)
        run.stop()
        assertEquals("cancelled", run.status)
        assertFalse(run.checkingStop)
        run.refresh()
        assertEquals("cancelled", run.status)
        repeat(16) {
            val row = service.page().messages.last()
            assertEquals("unavailable", row.failure)
            assertNull(row.itinerary)
        }
        assertEquals("failed", service.details(page, page.messages.first()).status)
    }

    @Test fun recoveryUsesOnlyTheActiveOwnersExplicitlySavedOfflineCopy() {
        val key = KeyGenerator.getInstance("AES").generateKey()
        fun book(api: Trips) = Roadbook(api, folder.root) { key }
        val p = ProbeClient(ProbeMode.Recovery, "tf105-offline-Recovery")
        val api = Trips(p)
        val journey = CurrentTrip(api)
        val privateCopy = book(api)
        val preview = RecoveryPractice(p)
        assertNull((readSessionBook(p, privateCopy::open) as SavedBook.Loaded).copy)
        assertEquals(Outcome.Loaded, journey.refresh())
        val guide = journey.guide!!
        assertNull(privateCopy.open())
        privateCopy.keep(journey, guide)
        assertTrue((readSessionBook(p, privateCopy::open) as SavedBook.Loaded).copy!!.matches(guide))
        assertNull(book(Trips(ProbeClient(ProbeMode.Today, "tf105-offline-Today"))).open())
        preview.expire(p::close)
        assertSame(SavedBook.Expired, readSessionBook(p) { error("Expired viewer cannot unlock a book") })
        preview.returnToDemo { error("Expired session cannot reopen a tab") }
        assertThrows(HkSessionLost::class.java) { privateCopy.open() }
        assertThrows(HkSessionLost::class.java) { p.execute(LioWire.timeline()) }
    }

    @Test fun richNegativeSamplesClassifyRejectedAndDegradedWithoutFalseAcceptance() {
        val samples = RichMarkdownAndCatalogSamples.negativeSamples()
        assertEquals(7, samples.size)
        val expectedRejected = setOf(
            "unknown_kind",
            "extra_field",
            "forbidden_shop_claim",
            "bad_taxi_coords",
            "bad_source_url",
            "same_city_transport",
        )
        for (key in expectedRejected) {
            val outcome = evaluateNegativeSample(requireNotNull(samples[key]))
            assertEquals("Expected $key to be rejected", NegativeSampleOutcome.Rejected, outcome)
            assertEquals("rejected", outcome.displayLabel(zh = false))
            assertEquals("已拦截", outcome.displayLabel(zh = true))
        }
        val missingPick = evaluateNegativeSample(requireNotNull(samples["missing_pick_place"]))
        assertEquals(NegativeSampleOutcome.Degraded, missingPick)
        assertEquals("degraded (missing original)", missingPick.displayLabel(zh = false))
        assertEquals("已降级（原件缺失）", missingPick.displayLabel(zh = true))
        // Positive fixture must not be misclassified as rejected/degraded.
        assertEquals(
            NegativeSampleOutcome.UnexpectedlyAccepted,
            evaluateNegativeSample(RichMarkdownAndCatalogSamples.toolCardsGroupA()),
        )
    }
}
