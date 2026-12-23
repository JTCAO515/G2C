package cn.go2china.android.hk.lio

import cn.go2china.android.hk.core.*
import cn.go2china.android.hk.me.Food
import cn.go2china.android.journey.*
import com.google.gson.JsonObject
import org.junit.Assert.*
import org.junit.Rule
import org.junit.Test
import org.junit.rules.TemporaryFolder

class AnswerEvidenceTest {
    @get:Rule val temp = TemporaryFolder()
    private val client = Fake()
    private val fixtures = response(requireNotNull(javaClass.getResourceAsStream("/hk/lio/answer-cards.json")).use { it.readBytes() })

    private fun answer(index: Int) = fixtures.field(index.toString()).obj().text("answer")
    private fun rich(index: Int) = fixtures.field(index.toString()).obj().field("rich").obj().deepCopy()
    private fun current(index: Int): LioPage {
        val item = response(row("m").toByteArray())
        item.addProperty("answer", answer(index))
        return LioWire.decodeTimeline(page(item.toString()).toByteArray(), session = client)
    }

    private fun legacy(index: Int): String {
        val item = response(row("m", 2).toByteArray())
        item.addProperty("answer", answer(index))
        item.addProperty("layout", "single")
        item.add("rich", rich(index))
        return page(item.toString(), 2)
    }

    @Test fun exactOwnerAndOriginalAreRequired() {
        val visible = current(5)
        val selected = visible.messages.single()
        invalid { ReplyOrigin(Fake(client.scope), visible, selected) }
        invalid { ReplyOrigin(client, visible, current(5).messages.single()) }
        assertTrue(client.requests.isEmpty())
        val source = ReplyOrigin(client, visible, selected)
        client.handle = {
            assertEquals("GET", it.method)
            assertEquals("/v2/lio/timeline?conversation_id=$chat&accepts=LIO-answer-rich.2", it.path)
            ok(legacy(5))
        }
        val result = source.cards()!!
        assertEquals(listOf("故宫","景山公园","王府井"), result.places.map { it.name })
        assertTrue(result.cards.single() is AnswerCard.Metro)
        client.handle = { ok(legacy(2)) }
        invalid { source.cards() }
        client.handle = { ok(legacy(5).replace(chat, "lio-dialogue-" + "b".repeat(32))) }
        invalid { source.cards() }
        client.handle = { ok(legacy(5).replace("\"message_id\":\"m\"", "\"message_id\":\"other\"")) }
        assertNull(source.cards())
        client.handle = { client.active = false; ok(legacy(5)) }
        assertThrows(HkSessionLost::class.java) { source.cards() }
    }

    @Test fun invalidOptionalPartsDoNotAuthorizeAnActionOrHideOtherCards() {
        val value = rich(5)
        value.getAsJsonArray("entities")[0].obj().addProperty("end", 200001)
        assertEquals(listOf("景山公园", "王府井"), decodeEvidence(value, answer(5)).places.map { it.name })
        value.getAsJsonArray("cards").single().obj()["open"].obj().addProperty("tool", "other")
        assertTrue(decodeEvidence(value, answer(5)).cards.isEmpty())
        invalid { decodeEvidence(value.apply { addProperty("version", "LIO-answer-rich.3") }, answer(5)) }
        val ask = decodeEvidence(rich(2), answer(2)).cards.single() as AnswerCard.Phrase
        assertTrue(ask.zh.isNotBlank())
        val allergy = rich(9)
        assertEquals(listOf(Food.Peanut, Food.Sesame),
            (decodeEvidence(allergy, answer(9)).cards.single() as AnswerCard.Allergy).options)
        allergy["show"].obj()["cards"].asJsonArray.single().obj()["items"].asJsonArray.add("new")
        assertTrue(decodeEvidence(allergy, answer(9)).cards.isEmpty())
        assertTrue(client.requests.isEmpty())
    }

    @Test fun permissionIsReadAgainAndWithdrawalHidesTheTitle() {
        val visible = current(6)
        val origin = ReplyOrigin(client, visible, visible.messages.single())
        var allowed = true
        client.handle = {
            if (it.path.startsWith("/v2/lio/")) ok(legacy(6)) else {
                assertEquals("/v1/lio/memory/consent", it.path)
                val state = if (allowed) "granted" else "withdrawn"
                HkResponse(200, """{"version":"LIO-memory-consent.1","state":"$state","recorded":true,"changed_at":"2026-12-01T00:00:00Z","consent_text_version":"memory-2026-11"}""".toByteArray(),
                    mapOf("Content-Type" to "application/json","X-Request-ID" to "00000000-0000-4000-8000-000000000001"))
            }
        }
        assertEquals("节奏慢", origin.cards()!!.preferences.single().title)
        allowed = false
        val result = origin.cards()!!
        assertTrue(result.preferences.isEmpty() && result.hiddenMemory)
        assertEquals(4, client.requests.size)
        assertTrue(client.requests.all { it.method == "GET" })
    }

    @Test fun citationOnlyShowsPublicHttpsHostAndDate() {
        val row = JsonObject().apply {
            addProperty("title","Museum")
            addProperty("url","https://example.org/visit?opaque=ignored")
            addProperty("observed_at","2026-12-01T00:00:00Z")
        }
        assertEquals("example.org", row.answerSource().host)
        assertEquals("2026-12-01", row.answerSource().day.toString())
        for (url in listOf("javascript:bad", "file:///test", "https://x@example.org/", "not a URL")) {
            row.addProperty("url", url)
            assertNull(row.answerSource().host)
        }
        row.remove("url")
        row.addProperty("observed_at","2026-13-32")
        assertNull(row.answerSource().day)
        assertNull(row.answerSource().host)
    }

    @Test fun onlyTheExactTripRevisionAndMemberStopsAreShown() {
        val doc = response(requireNotNull(javaClass.getResourceAsStream("/journey.json")).use { it.readBytes() })
        val trip = doc["current"].obj()["trip"].obj()
        val content = trip["content"].obj()
        val rev = trip.revision()
        val days = content["days"].asJsonArray.map { day ->
            val dayIndex = day.obj().numberAt("day_index")
            content["items"].asJsonArray.map { it.obj() }.filter {
                it["schedule"].obj()["start"].obj().numberAt("day_index") == dayIndex
            }.map { TripStop(it.text("id"), it.text("text"), null) }
        }
        val plan = ChatItinerary(content.text("title"), days, rev, "structured.4")
        val msg = LioMessage("m","q","ok","completed",null,null,emptyList(), itinerary = plan)
        val source = ReplyOrigin(client, LioPage(chat, listOf(msg), null, client), msg)
        client.handle = {
            assertEquals("GET", it.method)
            assertEquals("/v7/trip-structured?trip_id=${rev.tripId}", it.path)
            ok("""{"version":"TRIP-structured-read.3","trip":$trip}""")
        }
        assertEquals(days.flatten().map { it.id }.toSet(), source.trip()!!.keys)
        trip.addProperty("version", rev.version + 1)
        invalid { source.trip() }
        trip.addProperty("version", rev.version)
        content.addProperty("title", "changed")
        invalid { source.trip() }
        client.handle = { ok("""{"version":"TRIP-structured-read.3","trip":null}""") }
        assertNull(source.trip())
    }

    @Test fun failedProgressDoesNotSendOrSubstituteADifferentQuestion() {
        val service = LioChat(client, temp.root)
        val item = row("m").replace("completed", "answering")
        val visible = LioWire.decodeTimeline(page(item).toByteArray(), session = client)
        client.handle = { HkResponse(503, byteArrayOf()) }
        assertThrows(HkFailure::class.java) { service.progress(visible) }
        assertFalse(visible.submitted.get())
        client.handle = { ok(page(row("another"))) }
        invalid { service.continueReading(visible) }
        client.handle = { ok(page(row("m"))) }
        assertEquals("completed", service.continueReading(visible).page!!.messages.single().status)
        assertTrue(client.requests.all { it.method == "GET" })
    }

    @Test fun onlyClosedToolActionsAcceptOriginalParameters() {
        val cards = response(requireNotNull(javaClass.getResourceAsStream("/hk/lio/tool-cards.json")).use { it.readBytes() })
        val result = decodeEvidence(cards, "answer")
        assertEquals(3, result.cards.size)
        assertEquals("39.918058,116.397026", (result.cards[0] as AnswerCard.Driver).drop)
        assertEquals("shanghai", (result.cards[1] as AnswerCard.Transport).to)
        assertEquals("USD", (result.cards[2] as AnswerCard.Currency).quote)
        val raw = cards["cards"].asJsonArray
        raw[0].obj()["open"].obj()["parameters"].obj().addProperty("lat", "-100")
        raw[1].obj()["open"].obj()["parameters"].obj().addProperty("to", "beijing")
        raw[2].obj()["open"].obj()["parameters"].obj().addProperty("link", "untrusted")
        assertTrue(decodeEvidence(cards, "answer").cards.isEmpty())
        assertTrue(client.requests.isEmpty())
    }

    @Test fun entityOffsetsMustMatchScalarBoundariesAndNames() {
        val doc = rich(5)
        val entities = doc["entities"].asJsonArray
        while (entities.size() > 1) entities.remove(1)
        entities[0].obj().apply {
            addProperty("start", 1)
            addProperty("end", 3)
        }
        assertEquals("故宫", decodeEvidence(doc, "😀故宫。").places.single().name)
        for (bad in listOf("😀故宫站", "😀故宫\u0301", "😀故宫\u200d", "😀**", "😀abcd")) {
            assertTrue(decodeEvidence(doc, bad).places.isEmpty())
        }
    }

    @Test fun calendarMemoryRequiresMatchingOriginalAndCurrentConsent() {
        val doc = response(requireNotNull(javaClass.getResourceAsStream("/hk/lio/exploration.json")).use { it.readBytes() })
        val timeline = doc["legacy_card2"].obj()
        val visible = LioWire.decodeTimeline(timeline.toString().toByteArray(), session = client)
        val origin = ReplyOrigin(client, visible, visible.messages.single())
        timeline.addProperty("version", "LIO-timeline.3")
        val item = timeline["messages"].asJsonArray.single().obj()
        for (key in listOf("segments","question_groups","profile","notices","exits","progress")) item.remove(key)
        item.add("rich", rich(6).apply { addProperty("version", "LIO-answer-rich.1") })
        client.handle = {
            if (it.path == "/v1/lio/memory/consent") HkResponse(503, byteArrayOf())
            else {
                assertEquals("/v3/lio/timeline?conversation_id=$chat&accepts=LIO-answer-rich.1", it.path)
                ok(timeline.toString())
            }
        }
        val result = origin.cards()!!
        assertTrue(result.hiddenMemory && result.preferences.isEmpty())
        item["trip"].obj().addProperty("trip_version", 21)
        invalid { origin.cards() }
        assertEquals(1, client.requests.count { it.path == "/v1/lio/memory/consent" })
    }
}
