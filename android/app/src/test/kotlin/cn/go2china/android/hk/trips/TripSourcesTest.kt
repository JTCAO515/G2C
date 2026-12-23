package cn.go2china.android.hk.trips

import cn.go2china.android.hk.core.HkSessionLost
import cn.go2china.android.journey.*
import org.junit.Assert.*
import org.junit.Test
import java.io.IOException
import java.util.Base64

class TripSourcesTest {
    private val fake = Fake()
    private val api = fake.trips()
    private val page = Journey(api)
    private val cid = "lio-dialogue-" + "b".repeat(32)
    private val current = response(javaClass.getResourceAsStream("/journey.json")!!.use { it.readBytes() }).field("current").obj()
    private val editor = ManualNeeds(api)
    private val key = "manual-trip"
    private val fields = """{"party_size":{"state":"known","value":2}}"""
    private fun String.base64() = Base64.getEncoder().encodeToString(encodeToByteArray())
    private fun row(content: String) = """"needs_id":"$key","version":1,"source_kind":"user_provided","fields":$content,"content_utf8_base64":"${content.base64()}""""
    private fun read(): Needs {
        fake.reply("""{"needs":{${row(fields)}}}""")
        return editor.open(key)!!
    }

    private fun revision(content: String = fields, origin: String = "manual") {
        val input = """{"needs_id":"$key","expected_version":0,"action_id":"old","source":{"kind":"$origin","text":"2"},"changes":$content}"""
        fake.reply("""{"revision":{${row(content)},"action_id":"old","original_input_utf8_base64":"${input.base64()}"}}""")
    }

    private fun receipt(action: String) =
        """{"receipt":{"action_id":"$action","needs_id":"$key","operation":"manual_patch","version":2}}"""

    @Test fun localCountCannotUploadWithoutConsentOrAgainstReplacedJourney() {
        fake.reply(current.toString())
        assertEquals(Outcome.Loaded, page.refresh())
        val shown = page.view!!
        for (bad in listOf("0", "01", "1.2", "0003", "1e2", "100001", "-1", "")) {
            assertThrows(IllegalArgumentException::class.java) { page.draftParty(shown, bad) }
        }
        val draft = page.draftParty(shown, "3")
        assertThrows(IllegalArgumentException::class.java) { page.importDraft(draft, false) }
        assertEquals(Outcome.Loaded, page.refresh())
        assertThrows(IllegalArgumentException::class.java) { page.importDraft(draft, true) }
        val facts = current.field("facts").obj()
        facts.addProperty("needs_version", 1)
        facts.add("fields", response(fields.encodeToByteArray()))
        fake.reply(current.toString())
        page.refresh()
        assertEquals(2, page.partySize)
        assertFalse(page.canImport)
        assertThrows(IllegalArgumentException::class.java) { page.draftParty(page.view!!, "4") }
        assertTrue(fake.requests.all { it.method == "GET" })
    }

    @Test fun importUsesShownFactsAndOnlyRecoversByOriginalId() {
        current.field("facts").obj().addProperty("needs_version", 4)
        fake.reply(current.toString())
        page.refresh()
        val draft = page.draftParty(page.view!!, "3")
        fake.handler = { throw IOException() }
        assertThrows(IOException::class.java) { page.importDraft(draft, true) }
        assertEquals("/v1/journey/device-import", fake.requests.last().path)
        val sent = fake.requests.last().jsonBody()
        require(sent.flag("consent"))
        assertEquals(4L, sent.num("expected_needs_version"))
        val action = sent.text("client_action_id")
        assertThrows(IllegalStateException::class.java) { page.importDraft(draft, true) }
        val saved = """{"state":"saved","action_id":"$action","reason":null,"trip":null,"needs_version":5,"diff":[{"op":0,"kind":"set_fact","item":"party_size","after":{"state":"known","value":3}}]}"""
        fake.reply(saved)
        assertEquals("saved", api.recover())
        assertEquals("/v1/journey/actions?id=$action", fake.requests.last().path)
        assertEquals(1, fake.requests.count { it.method == "POST" })
    }

    @Test fun alreadyImportedCannotBeReportedAsSaved() {
        fake.reply(current.toString())
        page.refresh()
        val draft = page.draftParty(page.view!!, "3")
        fake.reply("""{"failure":"already_imported"}""", 409)
        val refusal = assertThrows(TripFailure::class.java) { page.importDraft(draft, true) }
        assertEquals(409, refusal.status)
        assertTrue(refusal.alreadyImported)
        assertTrue(api.journal.pending.isEmpty())
        assertEquals(1, fake.requests.count { it.method == "POST" })
    }

    @Test fun manualRevisionAndReceiptBindToExactRecordAndRequest() {
        val record = read()
        assertEquals(2, record.party())
        assertEquals("/v1/needs?needs_id=$key", fake.requests.single().path)
        assertThrows(IllegalArgumentException::class.java) { editor.save(record, "3") }
        revision()
        assertEquals(2, editor.revision(record).party())
        assertEquals("/v1/needs-revisions?needs_id=$key&version=1", fake.requests.last().path)
        assertThrows(IllegalArgumentException::class.java) { editor.save(record, "2") }
        fake.handler = { request ->
            assertEquals("/v1/needs-actions", request.path)
            val command = request.jsonBody()
            command.expect("needs_id", key)
            assertEquals(1L, command.num("expected_version"))
            assertEquals(3L, command.field("changes").obj().field("party_size").obj().num("value"))
            ok(receipt(command.text("action_id")))
        }
        assertEquals(2L, editor.save(record, "3"))
        val action = fake.requests.last().jsonBody().text("action_id")
        fake.reply(receipt("wrong"))
        assertThrows(IllegalArgumentException::class.java) { editor.receipt() }
        fake.reply(receipt(action))
        assertEquals(2L, editor.receipt())
        assertEquals("/v1/needs-action-receipts?action_id=$action", fake.requests.last().path)
        assertThrows(IllegalArgumentException::class.java) { editor.save(record, "3") }
        assertEquals(1, fake.requests.count { it.method == "POST" })
    }

    @Test fun missingReservedOrMismatchedRecordsCannotBeWritten() {
        for (forbidden in listOf("journey-j-1", "lio-a", "a/b", "")) {
            assertThrows(IllegalArgumentException::class.java) { editor.open(forbidden) }
        }
        assertTrue(fake.requests.isEmpty())
        fake.reply("""{"needs":null}""")
        assertNull(editor.open(key))
        val shown = read()
        revision(origin = "system")
        assertThrows(IllegalArgumentException::class.java) { editor.revision(shown) }
        revision(fields.replace("2", "4"))
        assertThrows(IllegalArgumentException::class.java) { editor.revision(shown) }
        assertThrows(IllegalArgumentException::class.java) { editor.save(shown, "3") }
        assertTrue(fake.requests.all { it.method == "GET" })
    }

    @Test fun unknownManualSaveOnlyChecksOriginalAfterSameOwnerReturns() {
        val shown = read()
        revision()
        editor.revision(shown)
        fake.handler = { throw IOException() }
        assertThrows(IOException::class.java) { editor.save(shown, "4") }
        val action = fake.requests.last().jsonBody().text("action_id")
        fake.active = false
        val other = Fake("two")
        assertThrows(Unresolved::class.java) { other.trips(api.journal).recover() }
        assertTrue(other.requests.isEmpty())
        val same = Fake()
        same.reply(receipt(action))
        assertEquals(2L, same.trips(api.journal).recover())
        assertEquals("/v1/needs-action-receipts?action_id=$action", same.requests.single().path)
    }

    @Test fun previewOnlyUsesSelectedCompletedOriginalAndRejectsVersionMixing() {
        val source = TripTimeline(fake, 2, cid, listOf("m+1" to "A walk"))
        val trips = ConversationTrips(api) { source }
        assertThrows(IllegalArgumentException::class.java) { trips.current() }
        val selected = trips.previous()
        val other = TripTimeline(fake, 2, cid, selected.completed)
        assertThrows(IllegalArgumentException::class.java) { trips.preview(other, 0) }
        assertTrue(fake.requests.isEmpty())
        fake.reply("""{"version":"LIO-itinerary-preview.1","conversation_id":"$cid","message_id":"m+1","preview":{"days":[{"day_index":1,"activities":[{"place_name":"Park","cancelled":false}]}]}}""")
        assertEquals("Park", trips.preview(selected, 0)!!.single().single())
        assertEquals("/v2/lio/itinerary-preview?conversation_id=$cid&message_id=m%2B1", fake.requests.single().path)
        fake.reply("{}", 403)
        assertThrows(TripFailure::class.java) { trips.preview(selected, 0) }
        assertEquals(2, fake.requests.size)
        assertTrue(fake.requests.all { it.path.startsWith("/v2/") })
        assertThrows(IllegalArgumentException::class.java) { ConversationTrips(api) { TripTimeline(fake, 4, cid, emptyList()) }.previous() }
    }

    @Test fun currentHistoryAndPlacesUseOnlyCurrentCardIdsAndVersion() {
        val trips = ConversationTrips(api) { TripTimeline(fake, 4, cid, emptyList()) }
        val digest = "c".repeat(64)
        val card = """{"version":"LIO-trip-card.3","trip_id":"trip","trip_version":1,"content_version":"structured.4","content_sha256":"$digest","title":"Trip","days":[{"items":[{"item_id":"p","label":"Palace"}]}]}"""
        fake.reply("""{"version":"LIO-trip-history.4","conversation_id":"$cid","current":$card,"history":[],"undo_target":null,"next_before":null}""")
        val current = trips.current()!!.current!!
        assertEquals("/v4/lio/trip?conversation_id=$cid", fake.requests.single().path)
        val matched = """{"state":"matched","name":"Palace","provider":"amap","checked_at":"2026-12-23T09:00:00Z","amap_id":"P","coordinate":{"longitude":"116","latitude":"39","crs":"GCJ-02","raw":"116,39"},"address":null}"""
        val result = """{"version":"LIO-place-check.1","trip_id":"trip","trip_version":1,"checks":[{"item_id":"p","trip_version":1,"place_check":$matched},{"item_id":"other","trip_version":1,"place_check":$matched}]}"""
        fake.reply(result)
        assertEquals(listOf("Palace" to "Palace"), trips.places(current))
        assertEquals("/v4/lio/trip/place-checks?trip_id=trip", fake.requests.last().path)
        fake.reply(result.replace("GCJ-02", "wrong"))
        assertThrows(IllegalArgumentException::class.java) { trips.places(current) }
        fake.reply(result.replace("\"trip_version\":1", "\"trip_version\":2"))
        assertTrue(trips.places(current).isEmpty())
    }

    @Test fun noHistoryRequestForAbsentOrOutOfSessionSource() {
        assertNull(ConversationTrips(api) { TripTimeline(fake, 4, null, emptyList()) }.current())
        assertThrows(IllegalArgumentException::class.java) {
            ConversationTrips(api) { TripTimeline(Fake(), 4, cid, emptyList()) }.current()
        }
        assertThrows(HkSessionLost::class.java) {
            ConversationTrips(api) { fake.active = false; TripTimeline(fake, 4, cid, emptyList()) }.current()
        }
        assertTrue(fake.requests.isEmpty())
    }
}
