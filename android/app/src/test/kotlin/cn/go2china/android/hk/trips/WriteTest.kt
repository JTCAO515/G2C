package cn.go2china.android.hk.trips

import cn.go2china.android.hk.core.*
import cn.go2china.android.journey.*
import com.google.gson.*
import org.junit.Assert.*
import org.junit.Test
import java.io.IOException
import java.util.Base64

class WriteTest {
    private val fake = Fake()
    private val api = fake.trips()
    private val context = "d".repeat(32)
    private val hash = "c".repeat(64)
    private val content = """{"items":[{"evidence":[],"id":"a","text":"Park","verification":"pending"}],"title":"Visit"}"""
    private val deadline = api.clock().epochSecond + 180
    private fun String.encoded() = Base64.getEncoder().encodeToString(encodeToByteArray())
    private val document = """"document":$content,"content_utf8_base64":"${content.encoded()}""""
    private val snapshot = """"proposal_id":"p","candidate_hash":"$hash","trip_id":"t","expected_version":2,"status":"pending","expires_at":$deadline"""
    private val formal = """{$snapshot,$document,"basis_version":"v1"}"""

    @Test fun travelContextBindsIdentityVersionAndOriginalReceipt() {
        fake.reply("""{"version":"TRAVEL-context.1","travel_context":{"id":"$context","version":2,"active":true,"created_at":"2026-12-23T10:00:00Z"}}""")
        val prior = api.context(context)
        assertEquals("/v1/travel-contexts/$context", fake.requests.single().path)
        assertThrows(IllegalArgumentException::class.java) { Fake("two").trips().changeContext(TravelOperation.advance, prior) }
        for (operation in TravelOperation.entries) {
            val create = operation == TravelOperation.create
            val decision = api.changeContext(operation, if (create) null else prior)
            fake.handler = { throw IOException() }
            assertThrows(IOException::class.java) { decision.confirm() }
            val original = fake.requests.last()
            assertEquals("/v1/travel-context-actions", original.path)
            val input = original.jsonBody()
            input.wire("TRAVEL-context-action.1")
            assertEquals(create, input.field("travel_context").isJsonNull)
            val id = input.text("action_id")
            val active = operation != TravelOperation.deactivate
            val reply = """{"receipt":{"version":"TRAVEL-context-receipt.1","action_id":"$id","operation":"$operation","travel_context":{"id":"$context","active":$active,"version":${if (create) 1 else 3}}}}"""
            fake.reply(reply.replace(id, "wrong"))
            assertThrows(IllegalArgumentException::class.java) { api.recover() }
            fake.reply(reply)
            assertEquals(active, (api.recover() as TravelContext).active)
            assertEquals("/v1/travel-context-actions/$id", fake.requests.last().path)
            assertThrows(IllegalStateException::class.java) { decision.confirm() }
        }
    }

    @Test fun travelConflictRequiresOriginalLookupEvenOn409() {
        fake.reply("""{"version":"TRAVEL-context.1","travel_context":{"id":"$context","version":2,"active":true,"created_at":"2026-12-23T10:00:00Z"}}""")
        val prior = api.context(context)
        val decision = api.changeContext(TravelOperation.advance, prior)
        fake.reply("""{"error":{"code":"TRAVEL_CONTEXT_CONFLICT","outcome":"failed","recovery":"reconcile_original"}}""", 409)
        assertTrue(assertThrows(TripFailure::class.java) { decision.confirm() }.checkOriginal)
        val action = fake.requests.last().jsonBody().text("action_id")
        fake.reply("""{"receipt":null}""")
        assertThrows(Unresolved::class.java) { api.recover() }
        assertEquals("/v1/travel-context-actions/$action", fake.requests.last().path)
        assertThrows(IllegalStateException::class.java) { decision.confirm() }
        assertEquals(1, fake.requests.count { it.method == "POST" })
    }

    private val fields = """{"party_size":{"state":"known","value":2}}"""
    private val facts = """"needs_id":"n","version":1,"fields":$fields,"content_utf8_base64":"${fields.encoded()}","source_kind":"user_provided""""
    private fun needs(): Needs {
        fake.reply("""{"needs":{$facts}}""")
        return api.needs("n")!!
    }

    @Test fun needsHistoricalReadDoesNotAuthorizeEditsAndLostReceiptDoesNotAllowReplay() {
        val current = needs()
        assertEquals("/v1/needs?needs_id=n", fake.requests.single().path)
        val input = """{"needs_id":"n","expected_version":0,"action_id":"old"}"""
        fake.reply("""{"revision":{$facts,"action_id":"old","original_input_utf8_base64":"${input.encoded()}"}}""")
        val old = api.needs("n", 1)!!
        assertEquals("/v1/needs-revisions?needs_id=n&version=1", fake.requests.last().path)
        assertThrows(IllegalArgumentException::class.java) { api.partySize("n", old, 4, "4") }
        fake.reply("{}", 503)
        assertEquals(503, assertThrows(TripFailure::class.java) { api.feasibility(current) }.status)
        assertEquals("/v1/needs-feasibility?needs_id=n", fake.requests.last().path)
        val edit = api.partySize("n", current, 3, "3")
        assertThrows(TripFailure::class.java) { edit.confirm() }
        assertEquals("/v1/needs-actions", fake.requests.last().path)
        val command = fake.requests.last().jsonBody()
        assertEquals(1, command.num("expected_version"))
        val action = command.text("action_id")
        assertThrows(IllegalStateException::class.java) { api.partySize("n", current, 3, "3").confirm() }
        fake.reply("""{"receipt":null}""")
        assertThrows(Unresolved::class.java) { api.recover() }
        assertEquals("/v1/needs-action-receipts?action_id=$action", fake.requests.last().path)
        fake.reply("""{"receipt":{"operation":"manual_patch","action_id":"$action","version":2,"needs_id":"n"}}""")
        assertEquals(2L, api.recover())
        assertThrows(IllegalStateException::class.java) { edit.confirm() }
    }

    private fun receipt(action: String, wire: String? = null, kind: String = "accept"): String {
        val version = if (wire == null) "" else """"version":"$wire","""
        val committed = if (kind == "accept") "3" else "null"
        return """{${version}"receipt":{"action_id":"$action","proposal_id":"p","kind":"$kind","candidate_hash":"$hash","trip_id":"t","committed_version":$committed}}"""
    }

    @Test fun formalTripUsesSignedOriginalBytesOnlyAfterExplicitAcceptance() {
        val trip = """{"trip_id":"t","version":2,$document}"""
        fake.reply("""{"trips":[$trip],"next_after":"t","representation":"provenance.1"}""")
        assertEquals("Visit", api.listTrips(source = true).rows.single().title)
        assertEquals("/v1/trips?limit=20", fake.requests.last().path)
        assertEquals("provenance.1", fake.requests.last().headers["X-CJ-Trip-Content"])
        fake.reply("""{"trip":$trip}""")
        val original = api.tripDetail("t")!!
        assertEquals("/v1/trip-details?trip_id=t", fake.requests.last().path)
        fake.reply("{}", 503)
        assertThrows(TripFailure::class.java) { api.previewTitle(original, "Next") }
        assertEquals("/v1/trip-manual-previews", fake.requests.last().path)
        fake.reply("""{"proposal":$formal}""")
        val shown = api.proposal("p")
        assertEquals("/v1/trip-proposals?proposal_id=p", fake.requests.last().path)
        var action = ""
        var bytes = ""
        fake.handler = {
            assertEquals("/v1/trip-confirmations", it.path)
            assertEquals("application/json", it.contentType)
            action = it.jsonBody().text("action_id")
            bytes = """["$action","accept","p","$hash","tc1.$deadline.$hash"]"""
            ok("""{"proposal":$formal,"expires_at":$deadline,"action_utf8_base64":"${bytes.encoded()}"}""")
        }
        assertThrows(IllegalArgumentException::class.java) { api.reviewCandidate(shown, Choice.reject) }
        val decision = api.reviewCandidate(shown, Choice.accept)
        assertFalse(fake.requests.any { it.path == "/v1/trip-actions" })
        fake.handler = {
            assertEquals("/v1/trip-actions", it.path)
            assertEquals("application/octet-stream", it.contentType)
            assertArrayEquals(bytes.encodeToByteArray(), it.body)
            throw IOException()
        }
        assertThrows(IOException::class.java) { decision.confirm() }
        fake.reply(receipt(action).replace(hash, "a".repeat(64)))
        assertThrows(IllegalArgumentException::class.java) { api.recover() }
        fake.reply(receipt(action))
        assertEquals(3L, api.recover())
        assertEquals("/v1/trip-action-receipts?action_id=$action", fake.requests.last().path)
        assertThrows(IllegalStateException::class.java) { decision.confirm() }
    }

    @Test fun planningEditsArePreparedReviewedSavedAndReconciledUnderSeparateVersions() {
        for (bound in listOf(false, true)) {
            val facts = if (bound) needs() else null
            val wire = if (bound) "TRIP-needs-result.1" else "TRIP-manual-result.1"
            val path = if (bound) "/v1/trip-needs-edits" else "/v1/trip-manual-preparations"
            val before = """{"content_version":"structured.${if (bound) 2 else 1}","items":[{"id":"i","text":"Stop"}],"sources":[],"title":"Old"}"""
            val after = before.replace("Old", "New")
            fake.reply("""{"version":"$wire","trip":{"trip_id":"t","version":2,"content":$before}}""")
            val trip = api.planningTrip("t", bound)!!
            assertEquals("/v${if (bound) 4 else 3}/trip-structured?trip_id=t", fake.requests.last().path)
            val prepare = api.prepareTitle(trip, "New", facts)
            fake.handler = { throw IOException() }
            assertThrows(IOException::class.java) { prepare.confirm() }
            val post = fake.requests.last()
            assertEquals(path, post.path)
            assertArrayEquals(post.body, post.jsonBody().bytes())
            val edit = if (bound) post.jsonBody().field("edit").obj() else post.jsonBody()
            val request = edit.text("request_id")
            assertEquals(before.encodeToByteArray().sha(), edit.text("original_hash"))
            val diff = """{"request_id":"$request","trip_id":"t","expected_version":2,"before":$before,"after":$after}"""
            fake.reply("""{"version":"$wire","preparation":{$snapshot,"content":$after,"diff":$diff,"feasibility":{"status":"UNKNOWN"}}}""")
            val candidate = api.recover() as Candidate
            assertEquals("$path?request_id=$request", fake.requests.last().path)
            val decision = api.reviewCandidate(candidate, Choice.accept)
            fake.handler = { throw IOException() }
            assertThrows(IOException::class.java) { decision.confirm() }
            val save = fake.requests.last()
            assertEquals(if (bound) "/v1/trip-needs-saves" else "/v1/trip-manual-saves", save.path)
            assertArrayEquals(save.body, save.jsonBody().bytes())
            val action = save.jsonBody().text("action_id")
            fake.reply(receipt(action, wire))
            assertEquals(3L, api.recover())
            val query = if (bound) "/v1/trip-needs-action-receipts" else "/v1/trip-manual-receipts"
            assertEquals("$query?action_id=$action", fake.requests.last().path)
        }
    }

    @Test fun discoveryAndNeedsPlanRejectDoNotInventACommittedVersion() {
        val current = needs()
        val wire = "TRIP-needs-result.1"
        val candidate = """{$snapshot,"content":$content}"""
        val ref = """{"version":"MESSAGE-travel-reference.1","run_id":"r","message_id":"m+1","conversation_id":"c"}"""
        fake.reply("""{"version":"TRIP-needs-discovery.1","discovery":{"reference":$ref,"state":"published","run_status":"completed","needs_reference":{"id":"n","expected_version":1},"proposal":$candidate}}""")
        assertThrows(IllegalArgumentException::class.java) { api.discover("m+1", "r", "other", current) }
        val found = api.discover("m+1", "r", "c", current).proposal!!
        assertEquals("/v1/trip-needs-discovery?message_id=m%2B1&run_id=r", fake.requests.last().path)
        fake.reply("""{"version":"$wire","proposal":$candidate}""")
        val shown = api.needsProposal(found.proposal)
        assertEquals("/v2/trip-needs-proposals?proposal_id=p", fake.requests.last().path)
        val decision = api.reviewCandidate(shown, Choice.reject)
        fake.handler = {
            assertEquals("/v1/trip-needs-actions", it.path)
            assertArrayEquals(it.body, it.jsonBody().bytes())
            it.jsonBody().wire("TRIP-needs-action.1")
            ok(receipt(it.jsonBody().text("action_id"), wire, "reject"))
        }
        assertNull(decision.confirm())
    }
}
