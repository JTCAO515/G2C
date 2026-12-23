package cn.go2china.android.journey

import com.google.gson.JsonObject
import com.google.gson.JsonParser
import java.time.Instant
import org.junit.Assert.*
import org.junit.Test

class JourneyProtocolTest {
    private val sample = JsonParser.parseString(checkNotNull(javaClass.getResourceAsStream("/journey.json"))
        .bufferedReader().use { it.readText() }).asJsonObject
    private var time = Instant.parse("2026-12-23T10:00:01Z")
    private val client = JourneyProtocol { time }.apply { bind("A") }

    private fun fixture(key: String) = sample.getAsJsonObject(key).deepCopy()
    private fun JsonObject.bytes() = toString().encodeToByteArray()
    private fun Request.bodyJson() = JsonParser.parseString(body!!.decodeToString()).asJsonObject
    private fun receive(call: Request, value: JsonObject, owner: String = "A") =
        client.receive(owner, call, 200, value.bytes())

    private fun read(key: String = "current") = receive(client.refresh(), fixture(key))
    private fun requestReview(): Request {
        assertEquals(Outcome.Loaded, read())
        return client.confirmation(client.current!!.offers.single())
    }
    private fun review(): Review {
        assertEquals(Outcome.ReviewReady, receive(requestReview(), fixture("issued")))
        return client.review!!
    }
    private fun action() = client.accept(review())
    private fun id(call: Request) = call.bodyJson()["client_action_id"].asString
    private fun receipt(call: Request) = fixture("receipt").apply { addProperty("action_id", id(call)) }

    @Test fun noJourneyAndActiveWithoutTripRemainDistinctAndReadOnly() {
        val get = client.refresh()
        assertEquals("GET", get.method)
        assertEquals("/v1/journey", get.path)
        assertNull(get.body)
        assertEquals(Outcome.Loaded, receive(get, fixture("empty")))
        assertEquals(Current(null, null, emptyList()), client.current)
        assertEquals(Outcome.Loaded, read("withoutTrip"))
        assertNotNull(client.current!!.journeyId)
        assertNull(client.current!!.trip)
        assertTrue(client.current!!.offers.isEmpty())
    }

    @Test fun reviewUsesRecomputedDiffAndOnlyExplicitAcceptanceCreatesAnAction() {
        val issue = requestReview()
        val before = client.current!!
        assertEquals(2L, before.trip!!.revision.version)
        assertEquals(1L, before.offers.single().baseVersion)
        assertEquals("/v1/journey/proposals/confirmation", issue.path)
        assertEquals("POST", issue.method)
        assertEquals("application/octet-stream", issue.contentType)
        val body = issue.bodyJson()
        assertEquals(setOf("journey_id", "proposal_ref", "op_ids"), body.keySet())
        assertEquals(before.journeyId, body["journey_id"].asString)
        assertEquals(before.offers.single().ref, body["proposal_ref"].asString)
        assertEquals("[0]", body["op_ids"].toString())
        assertTrue(fixture("current")["proposals"].toString().contains("14:00"))
        val issued = fixture("issued")
        assertEquals(Outcome.ReviewReady, receive(issue, issued))
        val card = client.review!!
        assertEquals("14:30", card.change.before.time)
        assertEquals("14:30", card.change.after.time)
        assertTrue(card.change.before.name.contains("Beihai Park"))
        assertTrue(card.change.after.name.contains("Capital Museum"))
        assertEquals(setOf("user"), card.change.marks)
        assertFalse(card.change.timeCleared)
        assertSame(before, client.current)
        val call = client.accept(card)
        assertEquals("/v1/journey/proposals/accept", call.path)
        assertTrue(id(call).startsWith("app-"))
        body.addProperty("client_action_id", id(call))
        body.add("confirmation", issued["confirmation"])
        assertEquals(body, call.bodyJson())
        assertThrows(IllegalStateException::class.java) { client.accept(card) }
        assertEquals(Outcome.ReadCurrent, receive(call, receipt(call)))
        assertSame(before, client.current)
        assertEquals(Outcome.Verified, read("saved"))
        val verified = client.current!!.trip!!
        assertEquals(3L, verified.revision.version)
        assertEquals(card.change.after, verified.stops[3].location)
        assertEquals(before.trip.stops[4], verified.stops[4])
        assertEquals("18:30", verified.stops[4].location.time)
    }

    @Test fun delayedReadsOrCardsCannotCrossAccountOrSessionBoundaries() {
        val old = review()
        val pending = client.refresh()
        client.bind("B")
        assertNull(client.current)
        assertNull(client.review)
        assertEquals(Outcome.Ignored, receive(pending, fixture("current")))
        val b = client.refresh()
        assertEquals(Outcome.Ignored, receive(b, fixture("current")))
        assertEquals(Outcome.Loaded, receive(b, fixture("empty"), "B"))
        assertNull(client.current!!.trip)
        client.bind("A")
        review()
        assertThrows(IllegalArgumentException::class.java) { client.accept(old) }
        val late = client.refresh()
        assertEquals(Outcome.Loaded, read("saved"))
        assertEquals(Outcome.Ignored, receive(late, fixture("current")))
        assertEquals(Outcome.Invalid, read("current"))
        assertEquals(3L, client.current!!.trip!!.revision.version)
    }

    @Test fun rotatingAccountWhileAcceptIsOutstandingPreservesOnlyOriginalLookup() {
        val write = action()
        client.bind("B")
        assertEquals(Outcome.Ignored, receive(write, receipt(write)))
        val b = client.refresh()
        assertEquals("/v1/journey", b.path)
        assertEquals(Outcome.Loaded, receive(b, fixture("withoutTrip"), "B"))
        client.bind("A")
        val check = client.refresh()
        assertEquals("/v1/journey/actions?id=${id(write)}", check.path)
        assertEquals(Outcome.ReadCurrent, receive(check, receipt(write)))
        assertNull(client.current)
        assertEquals(Outcome.Verified, read("saved"))
    }

    @Test fun loss404UnknownAndWrongIdsNeverAuthorizeNewWrites() {
        val write = action()
        val original = client.current
        assertEquals(Outcome.CheckOriginal, client.receive("A", write, null, null))
        fun lookup(): Request = client.refresh().also {
            assertEquals("GET", it.method)
            assertEquals("/v1/journey/actions?id=${id(write)}", it.path)
        }
        assertEquals(Outcome.CheckOriginal, client.receive("A", lookup(), 404, """{"failure":"unknown_action"}""".encodeToByteArray()))
        assertEquals(Outcome.CheckOriginal, client.receive("A", lookup(), 503, null))
        assertEquals(Outcome.CheckOriginal, receive(lookup(), fixture("receipt")))
        for (state in listOf("unknown", "proposed", "future")) {
            val response = receipt(write).apply { addProperty("state", state) }
            assertEquals(Outcome.CheckOriginal, receive(lookup(), response))
        }
        assertThrows(IllegalStateException::class.java) { client.confirmation(original!!.offers.single()) }
        assertSame(original, client.current)
        assertEquals(Outcome.ReadCurrent, receive(lookup(), receipt(write)))
        assertEquals(Outcome.Verified, read("saved"))
    }

    @Test fun staleAndExpiredProposalsCannotBeAccepted() {
        val issued = review()
        time = issued.expires
        assertThrows(IllegalArgumentException::class.java) { client.accept(issued) }
        assertEquals(Outcome.Rejected("expired"), receive(requestReview(), fixture("issued")))
        assertNull(client.review)
        time = time.plusSeconds(1800)
        assertEquals(Outcome.Loaded, read())
        assertTrue(client.current!!.offers.isEmpty())
    }

    @Test fun refusalsNeverAdvanceTripOrReuseAnActionId() {
        val refused = JsonParser.parseString("""{"state":"not_saved","action_id":null,"reason":"stale","trip":null}""").asJsonObject
        assertEquals(Outcome.Rejected("stale"), receive(requestReview(), refused))
        assertNull(client.review)
        val first = action()
        refused.addProperty("action_id", id(first))
        refused.addProperty("reason", "version")
        assertEquals(Outcome.Rejected("version"), receive(first, refused))
        assertNull(client.review)
        assertNotEquals(id(first), id(action()))
    }

    @Test fun onlyMatchedDefiniteBusyAllowsIdenticalExplicitRetry() {
        val write = action()
        val bytes = write.body!!.copyOf()
        val busy = JsonParser.parseString("""{"action_id":"${id(write)}","state":"not_saved","reason":"busy","needs_version":null,"trip":null,"diff":[],"summary":""}""").asJsonObject
        assertEquals(Outcome.Busy, receive(write, busy))
        client.bind("B")
        assertThrows(IllegalStateException::class.java) { client.retryBusy() }
        client.bind("A")
        val retry = client.retryBusy()
        assertArrayEquals(bytes, retry.body)
        assertEquals(Outcome.Ignored, receive(write, busy))
        assertEquals(Outcome.CheckOriginal, client.receive("A", retry, 503, null))
        assertThrows(IllegalStateException::class.java) { client.retryBusy() }
        assertEquals(Outcome.CheckOriginal, receive(client.refresh(), busy))
        assertThrows(IllegalStateException::class.java) { client.retryBusy() }
        assertEquals(Outcome.ReadCurrent, receive(client.refresh(), receipt(retry)))
        assertEquals(Outcome.Verified, read("saved"))
    }

    @Test fun malformedWritesAndWrongReadbacksAreNotSuccess() {
        val write = action()
        val wrong = receipt(write)
        wrong.getAsJsonObject("trip").addProperty("trip_id", "other")
        assertEquals(Outcome.CheckOriginal, receive(write, wrong))
        val altered = receipt(write)
        altered.getAsJsonArray("diff")[0].asJsonObject.addProperty("item", "other")
        assertEquals(Outcome.CheckOriginal, receive(client.refresh(), altered))
        assertEquals(Outcome.ReadCurrent, receive(client.refresh(), receipt(write)))
        assertEquals(Outcome.Invalid, read("current"))
        val corrupted = fixture("saved")
        corrupted.getAsJsonObject("trip").getAsJsonObject("content").addProperty("title", "substituted")
        assertEquals(Outcome.Invalid, receive(client.refresh(), corrupted))
        assertEquals(2L, client.current!!.trip!!.revision.version)
        assertEquals(Outcome.Verified, read("saved"))
    }

    @Test fun newerCurrentOrDifferentJourneyDoesNotVerifyAnOlderReceipt() {
        val write = action()
        assertEquals(Outcome.ReadCurrent, receive(write, receipt(write)))
        val newer = fixture("saved")
        newer.getAsJsonObject("trip").addProperty("version", 4)
        assertEquals(Outcome.Superseded, receive(client.refresh(), newer))
        assertEquals(4L, client.current!!.trip!!.revision.version)
        client.bind("A")
        val second = action()
        assertEquals(Outcome.ReadCurrent, receive(second, receipt(second)))
        assertEquals(Outcome.Superseded, read("empty"))
        assertNull(client.current!!.trip)
    }

    @Test fun unknownMarksAreIgnoredAndBadClockOrStaleItemCannotBeDisplayed() {
        val issued = fixture("issued")
        val change = issued["diff"].asJsonArray[0].asJsonObject
        change["marks"].asJsonArray.add("future")
        assertEquals(Outcome.ReviewReady, receive(requestReview(), issued))
        assertEquals(setOf("user"), client.review!!.change.marks)
        change["after"].asJsonObject.addProperty("time", "25:99")
        assertEquals(Outcome.Invalid, receive(requestReview(), issued))
        assertNull(client.review)
        val stale = fixture("issued")
        stale["diff"].asJsonArray[0].asJsonObject.addProperty("replaced", "removed")
        assertEquals(Outcome.Rejected("stale"), receive(requestReview(), stale))
        assertNull(client.review)
    }

    @Test fun changedVersionInvalidatesDisplayedCardAndDifferentReceiptHashCannotVerifyIt() {
        val old = review()
        assertEquals(Outcome.Loaded, read("saved"))
        assertThrows(IllegalArgumentException::class.java) { client.accept(old) }
        client.bind("A")
        val call = action()
        val mismatch = receipt(call)
        mismatch["trip"].asJsonObject.addProperty("content_sha256", "0".repeat(64))
        assertEquals(Outcome.ReadCurrent, receive(call, mismatch))
        assertEquals(Outcome.Invalid, read("saved"))
        assertEquals(2L, client.current!!.trip!!.revision.version)
    }

    @Test fun malformedUnsupportedAndDeniedResponsesFailClosed() {
        val bad = listOf(fixture("empty").toString().replaceFirst("{", """{"version":"journey.1","""),
            fixture("current").toString().replace("\"version\":2", "\"version\":\"2\""),
            fixture("empty").toString() + "{}", "{", "null")
        for (raw in bad) {
            assertEquals(Outcome.Invalid, client.receive("A", client.refresh(), 200, raw.encodeToByteArray()))
        }
        val future = fixture("current")
        future.addProperty("future_field", true)
        future["proposals"].asJsonArray[0].asJsonObject["ops"].asJsonArray.add(JsonObject())
        assertEquals(Outcome.Loaded, receive(client.refresh(), future))
        assertTrue(client.current!!.offers.isEmpty())
        val untrusted = fixture("issued").apply { addProperty("confirmation", "tc1.wrong") }
        assertEquals(Outcome.Invalid, receive(requestReview(), untrusted))
        assertNull(client.review)
        assertEquals(Outcome.Denied, client.receive("A", client.refresh(), 403, null))
        assertNull(client.current)
        assertThrows(IllegalStateException::class.java) { client.refresh() }
    }
}
