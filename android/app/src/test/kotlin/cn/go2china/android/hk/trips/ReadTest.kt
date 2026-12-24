package cn.go2china.android.hk.trips

import cn.go2china.android.journey.*
import org.junit.Assert.*
import org.junit.Test
import java.io.IOException
import java.util.Base64

class ReadTest {
    private val fake = Fake()
    private val api = fake.trips()
    private val hash = "a".repeat(64)
    private val cid = "lio-dialogue-" + "b".repeat(32)
    private val row = SavedTrip(api, Revision("trip", 2, hash), Edition.Rich, "Title", "structured.4")

    @Test fun allThreeStructuredPairsCheckContentHashAndCursorEvenWhenFiltered() {
        for (edition in Edition.entries) {
            val version = "structured.${edition.maxContent}"
            val content = """{"content_version":"$version","items":[{"id":"i","text":"Park"}],"title":"Title"}"""
            val ref = """"trip_id":"t","version":1,"content_sha256":"${content.encodeToByteArray().sha()}""""
            val wire = """"version":"${edition.contract}""""
            fake.reply("""{$wire,"trips":[{$ref,"title":"Title","content_version":"$version"}],"next_after":"u"}""")
            val page = api.listSaved(edition, "a:b", 2)
            assertEquals("/v${edition.wire}/trip-structured-list?limit=2&after=a%3Ab", fake.requests.last().path)
            val shown = page.rows.single()
            assertEquals("u", page.next)
            val detail = """{$wire,"trip":{$ref,"content":$content}}"""
            fake.reply(detail)
            assertEquals(listOf("Park"), api.detail(shown)!!.items)
            assertEquals("/v${edition.wire + 4}/trip-structured?trip_id=t", fake.requests.last().path)
            fake.reply(detail.replace("Park", "Wrong"))
            assertThrows(IllegalArgumentException::class.java) { api.detail(shown) }
            fake.reply("""{$wire,"trips":[],"next_after":"u"}""")
            assertThrows(IllegalArgumentException::class.java) { api.listSaved(edition, "u") }
            assertThrows(IllegalArgumentException::class.java) { Fake("other").trips().detail(shown) }
        }
    }

    @Test fun remindersRespectLocalOptOutLanguageVersionAndScope() {
        assertTrue(api.reminders(row, emptySet()).isEmpty())
        assertTrue(fake.requests.isEmpty())
        val trigger = """"version":"REMINDER-TRIGGER.1","kind":"closed_day","subject":{"trip_id":"trip","item_id":"i","key":"museum"},"day":"2026-12-25","level":"ask","fire_at":null,"dedupe_key":"closed_day:museum:2026-12-25","expires_at":"2026-12-25T23:59:59+08:00""""
        val words = """{"language":"en","title":"Closed","body":"Check the date","by":"template"}"""
        val reply = """{"version":"TRIP-REMINDERS.2","trip_id":"trip","trip_version":2,"triggers":[{$trigger,"text":$words}]}"""
        fake.reply(reply)
        val kinds = setOf(Kind.closed_day)
        assertEquals("Closed", api.reminders(row, kinds, "en").single().title)
        assertEquals("/v1/trip-reminders?trip_id=trip&kinds=closed_day&version=TRIP-REMINDERS.2&language=en", fake.requests.last().path)
        assertThrows(IllegalArgumentException::class.java) { api.reminders(row, kinds, "zh") }
        assertThrows(IllegalArgumentException::class.java) { api.reminders(row, kinds) }
        fake.reply(reply.replace("trip_version\":2", "trip_version\":3"))
        assertThrows(IllegalArgumentException::class.java) { api.reminders(row, kinds, "en") }
        fake.reply("""{"version":"TRIP-REMINDERS.1","trip_id":"trip","trip_version":2,"triggers":[{$trigger}]}""")
        assertNull(api.reminders(row, kinds, "en").single().title)
        assertNull(api.reminders(row, kinds).single().body)
    }

    @Test fun placeChecksExcludeOlderRevisionsAndPreviewNeedsOriginalConversation() {
        fake.reply("""{"version":"LIO-place-check.1","trip_id":"trip","trip_version":2,"checks":[{"trip_version":2,"item_id":"a","place_check":{"state":"unverified"}},{"trip_version":1,"item_id":"b","place_check":{"state":"matched","name":"Old"}}]}""")
        assertEquals(setOf("a"), api.placeChecks(row).keys)
        assertEquals("/v4/lio/trip/place-checks?trip_id=trip", fake.requests.last().path)
        fake.reply("""{"version":"LIO-itinerary-preview.1","conversation_id":"$cid","message_id":"m","preview":{"days":[{"day_index":1,"activities":[{"place_name":"Park","cancelled":false}]}]}}""")
        assertEquals(listOf(listOf("Park")), api.itineraryPreview(cid, "m"))
        assertEquals("/v2/lio/itinerary-preview?conversation_id=$cid&message_id=m", fake.requests.last().path)
        assertThrows(IllegalArgumentException::class.java) { api.itineraryPreview(cid, "wrong") }
    }

    @Test fun legacyHistoryAndUndoPreserveTheOriginalTargetAndConversation() {
        val raw = data("trip_id" to "trip".json(), "expected_version" to 2.json(), "original_hash" to hash.json())
        val target = Base64.getUrlEncoder().withoutPadding().encodeToString(raw.bytes())
        for (version in 1..3) {
            val conversation = cid.takeIf { version > 1 }
            val extra = if (conversation == null) "" else ""","conversation_id":"$conversation""""
            fun card(n: Int): String {
                val details = if (version < 3) "" else ""","version":"LIO-trip-card.2","trip_version":$n,"content_sha256":"$hash","content_version":"structured.2""""
                return """{"trip_id":"trip","title":"Test","days":[{"items":[{"label":"Stop"}]}]$details}"""
            }
            fake.reply("""{"version":"LIO-trip-history.$version"$extra,"current":${card(2)},"history":[${card(1)}],"undo_target":"$target","next_before":null}""")
            val history = api.history(version, conversation)
            val root = "/v$version/lio/trip"
            assertEquals(root + if (version == 1) "" else "?conversation_id=$conversation", fake.requests.last().path)
            val undo = history.undo!!
            fake.handler = { throw IOException() }
            assertThrows(IOException::class.java) { undo.confirm() }
            val original = fake.requests.last()
            assertEquals(if (version == 3) "$root-undos" else "$root/undo", original.path)
            val body = original.jsonBody()
            body.wire("LIO-trip-undo.$version")
            assertEquals(target, body.text("target"))
            val action = body.text("action_id")
            val receipt = """{"version":"LIO-trip-undo-receipt.$version"$extra,"committed":true,"action_id":"$action"}"""
            fake.reply(receipt.replace("true", "false"))
            assertThrows(Unresolved::class.java) { api.recover() }
            if (version > 1) {
                fake.reply(receipt.replace(cid, "other"))
                assertThrows(IllegalArgumentException::class.java) { api.recover() }
            }
            fake.reply(receipt)
            assertEquals(true, api.recover())
            val get = if (version == 3) "$root-undo-receipts" else "$root/undo"
            assertEquals("GET", fake.requests.last().method)
            assertEquals("$get?action_id=$action&target=$target" + if (version == 1) "" else "&conversation_id=$conversation", fake.requests.last().path)
            assertThrows(IllegalStateException::class.java) { undo.confirm() }
        }
    }

    @Test fun richHistoryDoesNotUseAnOldUndoOrAcceptWrongSnapshot() {
        fun card(n: Int) = """{"trip_id":"trip","title":"Test","days":[],"version":"LIO-trip-card.3","trip_version":$n,"content_sha256":"$hash","content_version":"structured.4"}"""
        val reply = """{"version":"LIO-trip-history.4","conversation_id":"$cid","current":${card(2)},"history":[${card(1)}],"undo_target":{"trip_id":"trip","expected_version":2,"original_hash":"$hash","content_version":"structured.4","restore_version":1,"restore_hash":"$hash","restore_content_version":"structured.4"},"next_before":null}"""
        fake.reply(reply)
        assertNull(api.history(4, cid).undo)
        assertEquals("/v4/lio/trip?conversation_id=$cid", fake.requests.single().path)
        fake.reply(reply.replace("restore_version\":1", "restore_version\":2"))
        assertThrows(IllegalArgumentException::class.java) { api.history(4, cid) }
        assertThrows(IllegalArgumentException::class.java) { api.history(4) }
        assertThrows(IllegalArgumentException::class.java) { api.history(1, cid) }
        assertTrue(fake.requests.all { it.method == "GET" })
    }

    private fun historyPage(first: Boolean, version: Int, trip: String = "trip"): String {
        fun card(n: Int): String {
            val meta = if (version == 1) "" else ""","version":"LIO-trip-card.2","content_version":"structured.2","trip_version":$n,"content_sha256":"$hash""""
            return """{"title":"Trip $n","trip_id":"$trip","days":[]$meta}"""
        }
        val owner = if (version == 1) "" else ""","conversation_id":"$cid""""
        return """{"version":"LIO-trip-history.$version"$owner,"current":${if (first) card(3) else "null"},"history":[${if (first) card(2) else card(1)}],"undo_target":null,"next_before":${if (first) "\"2\"" else "null"}}"""
    }

    @Test fun earlierPagesAppendUsingTheOriginalCursorAndReader() {
        for (v in listOf(1, 4)) {
            fake.reply(historyPage(true, v))
            val first = api.history(v, cid.takeIf { v == 4 })
            fake.reply(historyPage(false, v))
            val result = first.earlier(api)
            val path = if (v == 1) "/v1/lio/trip?before=2" else "/v4/lio/trip?conversation_id=$cid&before=2"
            assertEquals(path, fake.requests.last().path)
            assertSame(first.current, result.current)
            assertEquals(listOf("Trip 2", "Trip 1"), result.prior.map { it.title })
            assertNull(result.before)
            assertThrows(IllegalArgumentException::class.java) { result.earlier(api) }
        }
        assertTrue(fake.requests.all { it.method == "GET" })
    }

    @Test fun historyKeepsHeadWhenLookupFailsOrChangesTripOrConversation() {
        val reader = ConversationTrips(api) { TripTimeline(fake, 4, cid, emptyList()) }
        fake.reply(historyPage(true, 4))
        val first = reader.current()!!
        fake.reply("{}", 503)
        assertThrows(TripFailure::class.java) { reader.earlier(first) }
        fake.reply(historyPage(false, 4, "another"))
        assertThrows(IllegalArgumentException::class.java) { reader.earlier(first) }
        fake.reply(historyPage(false, 4).replace(cid, "wrong"))
        assertThrows(IllegalArgumentException::class.java) { reader.earlier(first) }
        fake.reply(historyPage(false, 4).replace("trip_version\":1", "trip_version\":2"))
        assertThrows(IllegalArgumentException::class.java) { reader.earlier(first) }
        assertEquals("Trip 3", first.current!!.title)
        assertEquals("Trip 2", first.prior.single().title)
        assertThrows(IllegalArgumentException::class.java) { first.earlier(Fake("other").trips()) }
        fake.reply(historyPage(false, 4))
        assertEquals(2, reader.earlier(first).prior.size)
        fake.reply("""{"version":"LIO-trip-history.4","conversation_id":"$cid","current":null,"history":[],"undo_target":null,"next_before":null}""")
        assertNull(reader.current()!!.current)
        assertThrows(IllegalArgumentException::class.java) { reader.earlier(first) }
    }
}
