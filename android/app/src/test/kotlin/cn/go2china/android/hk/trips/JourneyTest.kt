package cn.go2china.android.hk.trips

import cn.go2china.android.hk.core.*
import cn.go2china.android.journey.*
import com.google.gson.JsonObject
import org.junit.Assert.*
import org.junit.Test
import java.io.IOException
import java.time.Instant

internal class Fake(override val scope: String = "one") : HkClient {
    val requests = mutableListOf<HkRequest>()
    var active = true
    var handler: (HkRequest) -> HkResponse = { error("Unexpected request") }
    override fun isCurrent() = active
    override fun execute(request: HkRequest): HkResponse {
        check(active)
        requests.add(request)
        return handler(request)
    }
    fun reply(body: String, status: Int = 200) { handler = { HkResponse(status, body.encodeToByteArray()) } }
    fun trips(journal: TripJournal = TripJournal()) = Trips(this, journal) { Instant.parse("2026-12-23T10:00:01Z") }
}
internal fun HkRequest.jsonBody() = response(requireNotNull(body))
internal fun ok(json: JsonObject) = HkResponse(200, json.bytes())
internal fun ok(body: String) = HkResponse(200, body.encodeToByteArray())

class JourneyTest {
    private val fake = Fake()
    private val api = fake.trips()
    private val page = Journey(api)
    private val fixtures = response(javaClass.getResourceAsStream("/journey.json")!!.use { it.readBytes() })
    private fun sample(key: String) = fixtures.field(key).obj().deepCopy()
    private fun load(key: String = "current") {
        fake.reply(sample(key).toString())
        assertEquals(Outcome.Loaded, page.refresh())
    }
    private fun review(): Review {
        load()
        fake.reply(sample("issued").toString())
        assertEquals(Outcome.ReviewReady, page.preview(page.view!!.offers.single()))
        assertEquals("/v1/journey/proposals/confirmation", fake.requests.last().path)
        assertEquals(2, fake.requests.size)
        return page.review!!.also { assertEquals("14:30", it.change.before.time) }
    }

    @Test fun reviewLabelsCollapseOnlyWholeIdenticalPairsWithoutChangingTheDiff() {
        val card = review()
        val before = card.change.before
        assertEquals("北海公园 / Beihai Park", before.reviewName())
        assertEquals("首都博物馆 / Capital Museum", card.change.after.reviewName())
        assertEquals("北海公园 / Beihai Park / 北海公园 / Beihai Park", before.name)
        for (name in listOf("A / B", "A / B / A", "A / B / A / b", "A / B / C / B", "A / B / A / B ")) {
            assertEquals(name, before.copy(name = name).reviewName())
        }
        assertSame(card, page.review)
    }

    @Test fun reconcileOnlyOriginalAcrossReentryAndIdentitySwitch() {
        val shown = review()
        fake.handler = { throw IOException() }
        assertThrows(IOException::class.java) { page.accept(shown) }
        val write = fake.requests.last()
        assertEquals("/v1/journey/proposals/accept", write.path)
        val action = write.jsonBody().text("client_action_id")
        assertThrows(IllegalArgumentException::class.java) { page.accept(shown) }
        fake.active = false
        val other = Fake("two")
        other.reply(sample("empty").toString())
        Journey(other.trips(api.journal)).refresh()
        assertEquals("/v1/journey", other.requests.single().path)
        val same = Fake()
        val resumed = Journey(same.trips(api.journal))
        same.reply("""{"failure":"unknown_action"}""", 404)
        assertThrows(TripFailure::class.java) { resumed.refresh() }
        same.reply(sample("receipt").toString())
        assertEquals(Outcome.CheckOriginal, resumed.refresh())
        same.reply(sample("receipt").apply { addProperty("action_id", action) }.toString())
        assertEquals(Outcome.ReadCurrent, resumed.refresh())
        assertTrue(same.requests.all { it.method == "GET" && it.path == "/v1/journey/actions?id=$action" })
        same.reply(sample("saved").toString())
        assertEquals(Outcome.Verified, resumed.refresh())
        assertEquals(3, resumed.view!!.trip!!.revision.version)
        assertTrue(api.journal.journeys.isEmpty())
    }

    @Test fun expiredOrReplacedCardAndLateSessionCannotWrite() {
        val card = review()
        load()
        assertThrows(IllegalArgumentException::class.java) { page.accept(card) }
        fake.handler = { fake.active = false; ok(sample("current")) }
        assertThrows(HkSessionLost::class.java) { page.refresh() }
        assertNull(page.view)
        assertFalse(fake.requests.any { it.path.endsWith("/accept") })
    }

    @Test fun deniedAcceptanceInvalidatesReviewAndNeverFallsBackToAnotherRoute() {
        val shown = review()
        fake.reply("""{"failure":"denied"}""", 403)
        assertEquals(403, assertThrows(TripFailure::class.java) { page.accept(shown) }.status)
        assertNull(page.review)
        assertTrue(api.journal.journeys.isEmpty())
        assertEquals(3, fake.requests.size)
        load()
        assertEquals("/v1/journey", fake.requests.last().path)
        assertThrows(IllegalArgumentException::class.java) { page.accept(shown) }
    }

    @Test fun ensureIsExplicitAndNeverAutomaticallyReplayed() {
        load("empty")
        val create = page.ensure()
        assertEquals("GET", fake.requests.single().method)
        fake.handler = { throw IOException() }
        assertThrows(IOException::class.java) { create.confirm() }
        assertEquals("/v1/journey/ensure", fake.requests.last().path)
        assertEquals("{}", fake.requests.last().jsonBody().toString())
        assertThrows(IllegalStateException::class.java) { create.confirm() }
        fake.reply(sample("withoutTrip").toString())
        assertNotNull((api.recover() as Current).journeyId)
        assertEquals("/v1/journey", fake.requests.last().path)
    }

    @Test fun undoDeclineEndAndConsentAreBoundToTheShownVersion() {
        load()
        assertThrows(IllegalArgumentException::class.java) { page.importPartySize(3, false) }
        fun success(path: String, decision: Decision<String>, verify: (JsonObject) -> Unit) {
            fake.handler = { request ->
                assertEquals("/v1/journey/$path", request.path)
                val body = request.jsonBody()
                verify(body)
                val receipt = data("action_id" to body.field("client_action_id"), "state" to "saved".json(),
                    "reason" to null, "trip" to null, "needs_version" to null, "diff" to com.google.gson.JsonArray())
                if (path == "undo") receipt.add("trip", sample("receipt").field("trip"))
                if (path == "device-import") {
                    receipt.addProperty("needs_version", 1)
                    receipt.add("diff", response("""{"changes":[{"op":0,"kind":"set_fact","item":"party_size","after":{"state":"known","value":3}}]}""".encodeToByteArray()).field("changes"))
                    receipt.addProperty("device_import_at", "2026-12-23T10:00:00Z")
                }
                ok(receipt)
            }
            assertEquals("saved", decision.confirm())
            assertThrows(IllegalStateException::class.java) { decision.confirm() }
        }
        val revision = page.view!!.trip!!.revision
        success("undo", page.undo()) { assertEquals(revision.sha256, it.text("content_sha256")); assertEquals(2, it.num("expected_version")) }
        load()
        val offer = page.view!!.offers.single()
        success("proposals/decline", page.decline(offer)) { assertEquals(offer.ref, it.text("proposal_ref")) }
        load()
        success("device-import", page.importPartySize(3, true)) { assertTrue(it.flag("consent")); assertEquals(0, it.num("expected_needs_version", 0)) }
        load()
        success("end", page.end()) { assertEquals(setOf("journey_id", "client_action_id"), it.keySet()) }
    }

    @Test fun unknownWishAfterLostWriteOnlyResolvesForMatchingDiff() {
        load("withoutTrip")
        val add = page.addWish("Museum")
        fake.handler = { throw IOException() }
        assertThrows(IOException::class.java) { add.confirm() }
        val original = fake.requests.last().jsonBody()
        assertTrue(original.field("trip_id").isJsonNull)
        assertEquals(0, original.num("expected_version", 0))
        val action = original.text("client_action_id")
        val reply = """{"action_id":"$action","state":"saved","reason":null,"trip":null,"needs_version":null,"diff":[{"op":0,"kind":"wish_add","after":{"text":"Museum"}}]}"""
        fake.reply(reply.replace("Museum", "Other"))
        assertThrows(IllegalArgumentException::class.java) { api.recover() }
        fake.reply(reply)
        assertEquals("saved", api.recover())
        assertEquals("/v1/journey/actions?id=$action", fake.requests.last().path)
        assertEquals(1, fake.requests.count { it.method == "POST" })
    }

    @Test fun onlyBusyCanRetrySameBytesAndVersionConflictEndsTheDecision() {
        load()
        val edit = page.rename("New title")
        var reason = "busy"
        fake.handler = {
            val action = it.jsonBody().text("client_action_id")
            ok("""{"action_id":"$action","state":"not_saved","reason":"$reason","trip":null,"needs_version":null,"diff":[]}""")
        }
        assertThrows(NotSaved::class.java) { edit.confirm() }
        assertEquals("/v1/journey/ops", fake.requests.last().path)
        reason = "version"
        assertThrows(NotSaved::class.java) { edit.confirm() }
        assertArrayEquals(fake.requests[1].body, fake.requests[2].body)
        assertThrows(IllegalStateException::class.java) { edit.confirm() }
        assertNull(page.view)
    }

    @Test fun staleOriginalIsRejectedAndCannotOverwriteAnUpdatedTrip() {
        val card = review()
        fake.handler = { request ->
            val id = request.jsonBody().text("client_action_id")
            ok("""{"action_id":"$id","state":"not_saved","reason":"stale","trip":null,"needs_version":null,"diff":[],"summary":""}""")
        }
        assertEquals(Outcome.Rejected("stale"), page.accept(card))
        assertNull(page.review)
        assertNull(page.view)
        assertNull(page.guide)
        assertTrue(api.journal.journeys.isEmpty())
        load("saved")
        assertEquals(3, page.view!!.trip!!.revision.version)
        assertEquals(sample("current").field("trip").obj().field("content").obj().list("items")[4].text("id"),
            page.view!!.trip!!.stops[4].id)
        assertThrows(IllegalArgumentException::class.java) { page.accept(card) }
        assertEquals(1, fake.requests.count { it.path.endsWith("/accept") })
    }

    @Test fun lateReviewOrRefusalCannotReplaceNewerVersion() {
        for (status in listOf(200, 403)) {
            val client = Fake()
            val screen = Journey(client.trips())
            client.reply(sample("current").toString())
            screen.refresh()
            val offer = screen.view!!.offers.single()
            client.handler = {
                client.reply(sample("saved").toString())
                assertEquals(Outcome.Loaded, screen.refresh())
                HkResponse(status, sample("issued").bytes())
            }
            assertEquals(Outcome.Ignored, screen.preview(offer))
            assertNull(screen.review)
            assertEquals(3, screen.guide!!.revision.version)
            client.reply(sample("current").toString())
            assertEquals(Outcome.Invalid, screen.refresh())
            assertTrue(client.requests.none { it.path.endsWith("/accept") })
        }
    }

    @Test fun deadlineAtTheConfirmationBoundaryBlocksWrite() {
        var now = api.clock()
        val screen = Journey(Trips(fake, TripJournal()) { now })
        fake.reply(sample("current").toString())
        screen.refresh()
        fake.reply(sample("issued").toString())
        screen.preview(screen.view!!.offers.single())
        val card = screen.review!!
        now = card.expires
        assertThrows(IllegalArgumentException::class.java) { screen.accept(card) }
        assertFalse(fake.requests.any { it.path.endsWith("/accept") })
    }
}
