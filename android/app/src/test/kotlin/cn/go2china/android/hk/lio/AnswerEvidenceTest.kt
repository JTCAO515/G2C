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

    @Test fun fullCatalogCardsParsePositiveAndEnrichExistingFields() {
        val richA = response(
            """{
              "version": "LIO-answer-rich.2",
              "cards": [
                {
                  "type": "metro",
                  "label": "看地铁线路",
                  "open": {"tool": "metro-guide", "parameters": {}},
                  "data": {"city": {"id": "beijing", "zh": "北京", "en": "Beijing"}}
                },
                {
                  "type": "currency",
                  "label": "汇率换算",
                  "open": {"tool": "currency", "parameters": {}},
                  "data": {"quote": "USD", "cny_per_unit": "7.1234", "as_of": "2026-12-01"}
                }
              ],
              "show": {
                "version": "cards.1",
                "cards": [
                  {
                    "kind": "ask",
                    "zh": "请问洗手间在哪里？",
                    "gloss": "Ask staff nearby.",
                    "original": "Where is the restroom?"
                  },
                  {
                    "kind": "driver",
                    "destination_zh": "北京南站",
                    "address_zh": "永外大街12号",
                    "landmark": "南广场",
                    "pickup_note": "北侧落客区"
                  },
                  {
                    "kind": "source",
                    "title": "故宫官网",
                    "url": "https://www.dpm.org.cn/",
                    "observed_at": "2026-12-01",
                    "publisher": "故宫博物院",
                    "published_on": "2026-11-20"
                  },
                  {
                    "kind": "steps",
                    "destination_zh": "天安门东站",
                    "steps": ["A 口出站", "向北走 300 米"]
                  }
                ]
              }
            }""".toByteArray()
        )
        val parsedA = decodeEvidence(richA, "answer")
        assertEquals(6, parsedA.cards.size)
        val metro = parsedA.cards[0] as AnswerCard.Metro
        assertEquals("beijing", metro.cityId)
        val currency = parsedA.cards[1] as AnswerCard.Currency
        assertEquals("7.1234", currency.cnyPerUnit)
        assertEquals("2026-12-01", currency.asOf)
        val ask = parsedA.cards[2] as AnswerCard.Phrase
        assertEquals("Where is the restroom?", ask.original)
        val driver = parsedA.cards[3] as AnswerCard.Driver
        assertEquals("南广场", driver.landmark)
        assertEquals("北侧落客区", driver.pickupNote)
        val source = parsedA.cards[4] as AnswerCard.Source
        assertEquals("故宫博物院", source.publisher)
        assertEquals("2026-11-20", source.publishedOn)
        val steps = parsedA.cards[5] as AnswerCard.Steps
        assertEquals("天安门东站", steps.destinationZh)

        val richB = response(
            """{
              "version": "LIO-answer-rich.2",
              "show": {
                "version": "cards.1",
                "cards": [
                  {
                    "kind": "local_help",
                    "channels": ["可联系当地旅游咨询热线。"],
                    "numbers": ["12345"]
                  },
                  {
                    "kind": "pick_choice",
                    "primary_id": "pl_bj_gugong",
                    "primary_reason_keys": ["经典必去", "动线清晰"],
                    "tradeoff": "旺季需预约",
                    "alt_id": "pl_bj_jingshan",
                    "alt_when": "约满时改去",
                    "verified_status": "stale"
                  },
                  {
                    "kind": "save_phrase_hint",
                    "zh": "请问可以不放花生吗？",
                    "gloss": "No peanuts please.",
                    "phrase_kind": "inquiry"
                  },
                  {
                    "kind": "shop_assist",
                    "item_label": "保温杯 500ml",
                    "price_verdict_scope": "sample_compared",
                    "spec_checks": ["brand:match", "model:unknown", "warranty:mismatch"],
                    "barcode": "6901234567890",
                    "quoted_price_cny": "129.50",
                    "search_keywords_zh": ["保温杯", "500ml"],
                    "inquiry_zh": "请问有保修卡吗？"
                  }
                ]
              }
            }""".toByteArray()
        )
        val parsedB = decodeEvidence(richB, "answer")
        assertEquals(4, parsedB.cards.size)
        assertEquals(listOf("12345"), (parsedB.cards[0] as AnswerCard.LocalHelp).numbers)
        val pick = parsedB.cards[1] as AnswerCard.PickChoice
        assertEquals(VerifiedStatus.Stale, pick.verifiedStatus)
        assertEquals("pl_bj_jingshan", pick.altId)
        val phraseHint = parsedB.cards[2] as AnswerCard.SavePhraseHint
        assertEquals(PhraseKind.Inquiry, phraseHint.phraseKind)
        val shop = parsedB.cards[3] as AnswerCard.ShopAssist
        assertEquals(PriceVerdictScope.SampleCompared, shop.priceVerdictScope)
        assertEquals("6901234567890", shop.barcode)
        assertEquals("129.50", shop.quotedPriceCny)
        assertEquals(3, shop.specChecks.size)
    }

    @Test fun malformedCatalogCardsAndForbiddenShopClaimsAreRejected() {
        val negatives = listOf(
            """{"kind":"pick_choice","primary_id":"bad-id","primary_reason_keys":["a"],"tradeoff":"t","verified_status":"verified"}""",
            """{"kind":"pick_choice","primary_id":"pl_bj_a","primary_reason_keys":["a"],"tradeoff":"t","alt_id":"pl_bj_a","verified_status":"verified"}""",
            """{"kind":"pick_choice","primary_id":"pl_bj_a","primary_reason_keys":["a"],"tradeoff":"t","alt_when":"orphan","verified_status":"verified"}""",
            """{"kind":"pick_choice","primary_id":"pl_bj_a","primary_reason_keys":["a"],"tradeoff":"t","verified_status":"trusted"}""",
            """{"kind":"save_phrase_hint","zh":"你好","gloss":"Hi","phrase_kind":"custom_phrase","extra":"nope"}""",
            """{"kind":"local_help","channels":[],"numbers":["12345"]}""",
            """{"kind":"local_help","channels":["line"],"numbers":[]}""",
            """{"kind":"shop_assist","item_label":"假货排查","price_verdict_scope":"local_only","spec_checks":["brand:match"]}""",
            """{"kind":"shop_assist","item_label":"杯子","price_verdict_scope":"local_only","spec_checks":["brand:match"],"inquiry_zh":"100% authentic"}""",
            """{"kind":"shop_assist","item_label":"杯子","price_verdict_scope":"local_only","spec_checks":["brand:match"],"barcode":"bad-code!"}""",
            """{"kind":"shop_assist","item_label":"杯子","price_verdict_scope":"local_only","spec_checks":["brand:match"],"quoted_price_cny":"012.3"}""",
            """{"kind":"shop_assist","item_label":"杯子","price_verdict_scope":"local_only","spec_checks":["brand:match","brand:unknown"]}""",
            """{"kind":"shop_assist","item_label":"杯子","price_verdict_scope":"local_only","spec_checks":["brand:match"],"url":"https://example.org"}""",
            """{"kind":"source","title":"Bad date","url":"https://www.dpm.org.cn/","observed_at":"2026-12-01","publisher":"P","published_on":"2026-13-40"}""",
        )
        for (card in negatives) {
            val envelope = response("""{"version":"LIO-answer-rich.2","show":{"version":"cards.1","cards":[$card]}}""".toByteArray())
            assertTrue("Expected rejection for: $card", decodeEvidence(envelope, "answer").cards.isEmpty())
        }
        assertTrue(hasForbiddenShopClaim("Guaranteed\u200D authentic!"))
        assertTrue(hasForbiddenShopClaim("is_scam"))
        assertTrue(hasForbiddenShopClaim("ＡＢＣ ｆａｋｅ"))
        assertFalse(hasForbiddenShopClaim("保温杯 500ml"))
        assertFalse(hasForbiddenShopClaim("scampering fox"))
    }

    @Test fun actionRoutingDegradesGracefullyWhenOriginalsOrParametersAreInvalid() {
        val pickMissing = AnswerCard.PickChoice("pl_zz_missing", listOf("r"), "t", null, null, VerifiedStatus.Unknown)
        assertTrue(evaluateCardAction(pickMissing, knownPlaceIds = setOf("pl_bj_gugong")) is CardActionState.Degraded)
        assertSame(CardActionState.Actionable, evaluateCardAction(pickMissing, knownPlaceIds = setOf("pl_zz_missing")))

        val driverNoCoords = AnswerCard.Driver("故宫", "景山前街4号", drop = null)
        assertSame(CardActionState.ShowOnly, evaluateCardAction(driverNoCoords))
        val driverBadCoords = AnswerCard.Driver("故宫", "景山前街4号", drop = "99.0,116.3")
        assertTrue(evaluateCardAction(driverBadCoords) is CardActionState.Degraded)
        val driverValidCoords = AnswerCard.Driver("故宫", "景山前街4号", drop = "39.918058,116.397026")
        assertSame(CardActionState.Actionable, evaluateCardAction(driverValidCoords))

        val badMetro = AnswerCard.Metro("火星 · Mars", cityId = "mars")
        assertTrue(evaluateCardAction(badMetro) is CardActionState.Degraded)
        val goodMetro = AnswerCard.Metro("北京 · Beijing", cityId = "beijing")
        assertSame(CardActionState.Actionable, evaluateCardAction(goodMetro))

        val badTransport = AnswerCard.Transport("beijing", "beijing")
        assertTrue(evaluateCardAction(badTransport) is CardActionState.Degraded)
        val goodTransport = AnswerCard.Transport("beijing", "shanghai")
        assertSame(CardActionState.Actionable, evaluateCardAction(goodTransport))

        val badCurrency = AnswerCard.Currency("XXX")
        assertTrue(evaluateCardAction(badCurrency) is CardActionState.Degraded)
        assertSame(CardActionState.Actionable, evaluateCardAction(AnswerCard.Currency("USD")))

        val badSource = AnswerCard.Source(AnswerSource("Title", null, null))
        assertTrue(evaluateCardAction(badSource) is CardActionState.Degraded)
        val okSource = AnswerCard.Source(AnswerSource("Title", "www.dpm.org.cn", java.time.LocalDate.of(2026, 12, 1)))
        assertSame(CardActionState.ReadOnly, evaluateCardAction(okSource))

        val help = AnswerCard.LocalHelp(listOf("Hotline"), listOf("12345"))
        assertSame(CardActionState.ReadOnly, evaluateCardAction(help, canDial = false))
        assertSame(CardActionState.Actionable, evaluateCardAction(help, canDial = true))

        val hint = AnswerCard.SavePhraseHint("你好", "Hello", PhraseKind.CustomPhrase)
        assertSame(CardActionState.ShowOnly, evaluateCardAction(hint, canSavePhrase = false))
        assertSame(CardActionState.Actionable, evaluateCardAction(hint, canSavePhrase = true))

        assertTrue(evaluateTripStopAction(null) is CardActionState.Degraded)
        assertNull(verifiedPublicHttpsHost("https://127.0.0.1/secret"))
        assertNull(verifiedPublicHttpsHost("https://localhost/secret"))
        assertNull(verifiedPublicHttpsHost("https://user:pass@example.org/"))
        assertNull(verifiedPublicHttpsHost("http://example.org/"))
        assertEquals("www.dpm.org.cn", verifiedPublicHttpsHost("https://www.dpm.org.cn/path"))
    }
}
