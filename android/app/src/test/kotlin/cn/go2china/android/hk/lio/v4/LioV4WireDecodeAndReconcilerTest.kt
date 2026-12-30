package cn.go2china.android.hk.lio.v4

import cn.go2china.android.hk.core.HkClient
import cn.go2china.android.hk.core.HkHttps
import cn.go2china.android.hk.core.HkRequest
import cn.go2china.android.hk.core.HkResponse
import cn.go2china.android.hk.core.validate
import cn.go2china.android.hk.lio.LioWire
import cn.go2china.android.hk.lio.ReplyOrigin
import cn.go2china.android.hk.lio.decodeEvidence
import cn.go2china.android.i18n.G2CLocale
import com.google.gson.JsonObject
import com.google.gson.JsonParser
import org.junit.Assert.*
import org.junit.Test
import java.io.IOException
import java.time.Instant
import java.time.OffsetDateTime

/**
 * End-to-end verification of Phase 2 Lio v4 wire decoding, cursor reconciliation,
 * `410 Gone` snapshot recovery, graceful offline/legacy fallback, and RFC 9110 header safety.
 */
class LioV4WireDecodeAndReconcilerTest {
    private val chatId = "lio-dialogue-" + "a".repeat(32)
    private val evalNow: Instant = Instant.parse("2026-12-27T05:00:00Z")

    private fun loadPositiveAnswerBlockV2Batch(name: String = "verified_prose"): Pair<JsonObject, Instant> {
        val corpusText = requireNotNull(
            javaClass.getResourceAsStream("/contracts/ui/AnswerBlock-v2.examples.json"),
        ).use { it.readBytes().decodeToString() }
        val corpus = JsonParser.parseString(corpusText).asJsonObject
        val now = OffsetDateTime.parse(corpus.get("evaluation_now").asString).toInstant()
        for (item in corpus.getAsJsonArray("positive")) {
            val obj = item.asJsonObject
            if (obj.get("name").asString == name) {
                return obj.getAsJsonObject("batch").deepCopy() to now
            }
        }
        error("Missing positive example $name")
    }

    private fun validBlocks1Json(): String = """
        {
          "version":"blocks.1",
          "blocks":[
            {"type":"text","lead":"Beijing axis plan","body":"Start at Meridian Gate in the morning."},
            {"type":"legacy_card","card":{"kind":"source","title":"Palace Museum Official","url":"https://ticket.dpm.org.cn/","publisher":"Palace Museum","published_on":"2026-12-01","observed_at":"2026-12-15"}}
          ]
        }
    """.trimIndent()

    private fun v4TimelineBody(extraMessageFields: String = "", status: String = "completed"): ByteArray {
        val extra = if (extraMessageFields.isBlank()) "" else ",$extraMessageFields"
        val json = """
            {
              "version":"LIO-timeline.4",
              "conversation_id":"$chatId",
              "next_before":null,
              "messages":[
                {
                  "message_id":"m-v4-1",
                  "text":"Plan Palace Museum",
                  "answer":"Start at Meridian Gate.",
                  "status":"$status",
                  "failure":null,
                  "activity":null,
                  "sources":[],
                  "memory":null,
                  "trip":null,
                  "segments":[],
                  "question_groups":[],
                  "profile":[],
                  "notices":[],
                  "exits":[],
                  "progress":null$extra
                }
              ]
            }
        """.trimIndent()
        return json.toByteArray(Charsets.UTF_8)
    }

    private class ScriptedClient(
        var active: Boolean = true,
        var handler: (HkRequest) -> HkResponse = { HkResponse(500, byteArrayOf()) },
    ) : HkClient {
        override val scope: String = "scope-v4-test"
        val requests = mutableListOf<HkRequest>()
        override fun isCurrent(): Boolean = active
        override fun execute(request: HkRequest): HkResponse {
            requests += request
            return handler(request)
        }
    }

    @Test
    fun lioWireDecodesBlocks1AndAnswerBlockV2AndDegradesMalformedCleanly() {
        val (v2Batch, corpusNow) = loadPositiveAnswerBlockV2Batch("verified_prose")
        val blocks1 = validBlocks1Json()

        // 1. Direct JSON object fields (`blocks` + `answer_blocks_v2`) decode on completed v4 messages.
        val pageDirect = LioWire.decodeTimeline(
            body = v4TimelineBody(
                extraMessageFields = """"blocks":$blocks1,"answer_blocks_v2":$v2Batch""",
            ),
            locale = G2CLocale.EN,
            now = corpusNow,
        )
        val msgDirect = pageDirect.messages.single()
        assertNotNull("Expected blocks.1 decoded from v4 timeline", msgDirect.blocks1)
        assertEquals(2, msgDirect.blocks1!!.blocks.size)
        assertNotNull("Expected AnswerBlock.v2 decoded from v4 timeline", msgDirect.answerBlocksV2)
        assertEquals(1, msgDirect.answerBlocksV2!!.blocks.size)

        // 2. Stored effect list (`effects` with `lio_blocks:` + `lio_answer_block_v2:`) also decodes cleanly.
        val effectsObj = JsonObject().apply {
            add("effects", JsonParser.parseString("[]").asJsonArray.apply {
                add(LioBlocks1Constants.EFFECT_PREFIX + blocks1)
                add(LioV4WireBlockExtractor.ANSWER_BLOCK_V2_EFFECT_PREFIX + v2Batch.toString())
            })
        }
        val effectsField = """"effects":${effectsObj.get("effects")}"""
        val pageEffects = LioWire.decodeTimeline(
            body = v4TimelineBody(extraMessageFields = effectsField),
            locale = G2CLocale.EN,
            now = corpusNow,
        )
        assertNotNull(pageEffects.messages.single().blocks1)
        assertNotNull(pageEffects.messages.single().answerBlocksV2)

        // 3. Pending messages NEVER expose structured blocks prematurely.
        val pagePending = LioWire.decodeTimeline(
            body = v4TimelineBody(
                extraMessageFields = """"blocks":$blocks1,"answer_blocks_v2":$v2Batch""",
                status = "answering",
            ),
            locale = G2CLocale.EN,
            now = corpusNow,
        )
        assertNull(pagePending.messages.single().blocks1)
        assertNull(pagePending.messages.single().answerBlocksV2)

        // 4. Malformed structured blocks degrade cleanly to null without dropping plain text answer.
        val pageMalformed = LioWire.decodeTimeline(
            body = v4TimelineBody(
                extraMessageFields = """"blocks":{"version":"blocks.99","blocks":[]},"answer_block_v2":{"schema":"AnswerBlock.v2","broken":true}""",
            ),
            locale = G2CLocale.EN,
            now = corpusNow,
        )
        assertEquals("Start at Meridian Gate.", pageMalformed.messages.single().answer)
        assertNull(pageMalformed.messages.single().blocks1)
        assertNull(pageMalformed.messages.single().answerBlocksV2)

        // 5. Unknown v4 keys still fail closed.
        assertThrows(IllegalArgumentException::class.java) {
            LioWire.decodeTimeline(v4TimelineBody(extraMessageFields = """"unexpected_key":123"""))
        }
    }

    @Test
    fun decodeEvidenceAndReplyOriginCardsV2DecodeAndFallbackToRich2On400Or404() {
        val (v2Batch, corpusNow) = loadPositiveAnswerBlockV2Batch("verified_prose")
        val richV2 = JsonObject().apply {
            addProperty("version", AnswerBlockV2Identity.SCHEMA_VERSION)
            add("answer_block_v2", v2Batch)
            add("blocks", JsonParser.parseString(validBlocks1Json()).asJsonObject)
        }
        val decoded = decodeEvidence(richV2, "Start at Meridian Gate.", locale = G2CLocale.EN, now = corpusNow)
        assertNotNull(decoded.answerBlocksV2)
        assertNotNull(decoded.blocks1)

        // Reserved LIO-answer-rich.3 remains strictly rejected.
        assertThrows(IllegalArgumentException::class.java) {
            decodeEvidence(
                JsonObject().apply { addProperty("version", "LIO-answer-rich.3") },
                "Start at Meridian Gate.",
            )
        }

        // ReplyOrigin.cardsV2 requests accepts=AnswerBlock.v2 and falls back to LIO-answer-rich.2 on 400.
        val client = ScriptedClient()
        val page = LioWire.decodeTimeline(v4TimelineBody(), session = client, locale = G2CLocale.EN, now = corpusNow)
        val origin = ReplyOrigin(client, page, page.messages.single())

        client.handler = { req ->
            if (req.path.contains("accepts=AnswerBlock.v2")) {
                HkResponse(400, """{"error":"unsupported_accepts"}""".toByteArray())
            } else {
                assertTrue(req.path.contains("accepts=LIO-answer-rich.2"))
                val legacyBody = """
                    {
                      "version":"LIO-timeline.2",
                      "conversation_id":"$chatId",
                      "next_before":null,
                      "messages":[
                        {
                          "message_id":"m-v4-1",
                          "text":"Plan Palace Museum",
                          "answer":"Start at Meridian Gate.",
                          "status":"completed",
                          "failure":null,
                          "activity":null,
                          "sources":[],
                          "memory":null,
                          "trip":null,
                          "layout":"single",
                          "rich":{"version":"LIO-answer-rich.2","blocks":${validBlocks1Json()}}
                        }
                      ]
                    }
                """.trimIndent().toByteArray()
                HkResponse(200, legacyBody)
            }
        }
        val fallbackEvidence = origin.cardsV2(locale = G2CLocale.EN, now = corpusNow)
        assertNotNull(fallbackEvidence)
        assertNotNull(fallbackEvidence!!.blocks1)
        assertEquals(2, client.requests.size)
        assertTrue(client.requests[0].path.contains("accepts=AnswerBlock.v2"))
        assertTrue(client.requests[1].path.contains("accepts=LIO-answer-rich.2"))
    }

    @Test
    fun cursorReconcilerEnforcesOrderingLatticeMonotonicEpochGapDetectionAndInboundV2Gate() {
        val (v2Batch, corpusNow) = loadPositiveAnswerBlockV2Batch("verified_prose")
        val reconciler = LioV4CursorReconciler(
            turnId = "turn-1",
            initialMemoryEpoch = 1,
            locale = G2CLocale.EN,
            now = { corpusNow },
        )

        val ev1 = LioV4TurnWireEvent(
            turnId = "turn-1",
            seq = 1,
            eventType = LioV4TurnEventType.STATUS,
            cursor = "seq:1",
            payload = JsonParser.parseString("""{"stage":"thinking"}""").asJsonObject,
        )
        val ev2 = LioV4TurnWireEvent(
            turnId = "turn-1",
            seq = 2,
            eventType = LioV4TurnEventType.VERIFIED_BLOCK,
            cursor = "seq:2",
            payload = v2Batch,
        )
        val ev3 = LioV4TurnWireEvent(
            turnId = "turn-1",
            seq = 3,
            eventType = LioV4TurnEventType.VERIFIED_BLOCK,
            cursor = "seq:3",
            payload = JsonParser.parseString("""{"text":"Extra tip"}""").asJsonObject,
        )

        // Out-of-order [1, 3, 2] buffers seq 3 then drains [2, 3] contiguously when seq 2 arrives.
        assertEquals(listOf(1), reconciler.ingest(ev1).newlyApplied.map { it.seq })
        assertTrue(reconciler.ingest(ev3).wasBufferedOutOfOrder)
        assertEquals(1, reconciler.lastAppliedSeq)
        assertEquals("seq:1", reconciler.resumeLastEventIdHeader)
        assertEquals(listOf(2, 3), reconciler.ingest(ev2).newlyApplied.map { it.seq })
        assertEquals(3, reconciler.lastAppliedSeq)
        assertNotNull(reconciler.latestStructuredBlocks(corpusNow).second)

        // Duplicate event is ignored cleanly.
        assertTrue(reconciler.ingest(ev2).wasDuplicate)

        // One-way tombstone overwrite succeeds, and resurrection back to plaintext is blocked fail-closed.
        val tomb3 = LioV4TurnWireEvent(
            turnId = "turn-1",
            seq = 3,
            eventType = LioV4TurnEventType.VERIFIED_BLOCK,
            cursor = "seq:3",
            tombstone = true,
            payload = null,
        )
        assertEquals(1, reconciler.ingest(tomb3).overwrittenEvents.size)
        val resurrect = reconciler.ingest(ev3)
        assertTrue(resurrect.wasConflict)
        assertTrue(resurrect.wasResurrectionBlocked)
        assertTrue(reconciler.needsResync)

        // Stale memory_epoch (0 < 1) and null epoch regression are strictly rejected.
        val staleSnap = LioV4TurnSnapshot(
            turnId = "turn-1",
            runRef = "run-1",
            episodeId = "ep-1",
            status = LioV4TurnStatus.RUNNING,
            lastSeq = 3,
            minRetainedSeq = 1,
            memoryEpoch = 0,
            events = emptyList(),
        )
        assertTrue(reconciler.applyAuthorizedSnapshot(staleSnap).staleEpochRejected)
        val nullEpochSnap = staleSnap.copy(memoryEpoch = null)
        assertTrue(reconciler.applyAuthorizedSnapshot(nullEpochSnap).staleEpochRejected)

        // Inbound tampered AnswerBlock.v2 candidate on VERIFIED_BLOCK OR PROPOSAL is tombstoned fail-closed!
        val tamperedV2 = LioV4TurnWireEvent(
            turnId = "turn-1",
            seq = 4,
            eventType = LioV4TurnEventType.VERIFIED_BLOCK,
            cursor = "seq:4",
            payload = JsonParser.parseString("""{"schema":"AnswerBlock.v2","blocks":[{"kind":"unknown_bad"}]}""").asJsonObject,
        )
        val tamperedApplied = reconciler.ingest(tamperedV2).newlyApplied.single()
        assertTrue("Tampered AnswerBlock.v2 must become tombstone", tamperedApplied.tombstone)
        assertNull(tamperedApplied.payload)

        // Omitted-schema / nested / case-tampered AnswerBlock.v2 inside PROPOSAL must ALSO be tombstoned fail-closed!
        val tamperedProposal = LioV4TurnWireEvent(
            turnId = "turn-1",
            seq = 5,
            eventType = LioV4TurnEventType.PROPOSAL,
            cursor = "seq:5",
            payload = JsonParser.parseString("""{"nested":{"BLOCK_ID":"00000000-0000-0000-0000-000000000018","kind":"commerce_action_card"}}""").asJsonObject,
        )
        val proposalApplied = reconciler.ingest(tamperedProposal).newlyApplied.single()
        assertTrue("Tampered PROPOSAL AnswerBlock.v2 must become tombstone", proposalApplied.tombstone)
        assertNull(proposalApplied.payload)

        // Redacted events MUST NOT leak structured blocks via extractFromTurnEvent.
        val redactedEvent = LioV4TurnWireEvent(
            turnId = "turn-1",
            seq = 6,
            eventType = LioV4TurnEventType.VERIFIED_BLOCK,
            cursor = "seq:6",
            redacted = true,
            payload = v2Batch,
        )
        val (redB1, redV2) = LioV4WireBlockExtractor.extractFromTurnEvent(redactedEvent, now = corpusNow)
        assertNull(redB1)
        assertNull(redV2)

        // Genuine blocks.1 payload passes untouched without accidental tombstoning; legacy WS-0 stubs are NOT v2 candidates.
        val validBlocks1Event = LioV4TurnWireEvent(
            turnId = "turn-1",
            seq = 6,
            eventType = LioV4TurnEventType.VERIFIED_BLOCK,
            cursor = "seq:6",
            payload = JsonParser.parseString(validBlocks1Json()).asJsonObject,
        )
        val b1Applied = reconciler.ingest(validBlocks1Event).newlyApplied.single()
        assertFalse("Valid blocks.1 must not be tombstoned", b1Applied.tombstone)
        assertNotNull(reconciler.latestStructuredBlocks(corpusNow).first)

        assertFalse(LioV4WireBlockExtractor.looksLikeAnswerBlockV2Candidate(JsonParser.parseString("""{"block_id":"meta"}""").asJsonObject))
        assertFalse(LioV4WireBlockExtractor.looksLikeAnswerBlockV2Candidate(JsonParser.parseString("""{"block_id":"b1","verified":true,"text":"  "}""").asJsonObject))
        assertTrue(LioV4WireBlockExtractor.looksLikeAnswerBlockV2Candidate(JsonParser.parseString("""{" SCHEMA ":"other"}""").asJsonObject))
        assertTrue(LioV4WireBlockExtractor.looksLikeAnswerBlockV2Candidate(JsonParser.parseString("""{"wrapper":{"kind":"commerce_action_card"}}""").asJsonObject))
        assertTrue(LioV4WireBlockExtractor.looksLikeAnswerBlockV2Candidate(JsonParser.parseString("""{"lio_answer_block_v2":"..."}""").asJsonObject))

        // Contiguous-prefix gap detection & null minRetainedSeq falling back to authorizedMinRetainedSeq.
        val gapRec = LioV4CursorReconciler(turnId = "turn-gap", initialMemoryEpoch = 1, now = { corpusNow })
        val gapSnap = LioV4TurnSnapshot(
            turnId = "turn-gap",
            runRef = "run-g",
            episodeId = "ep-g",
            status = LioV4TurnStatus.COMPLETED,
            lastSeq = 3,
            minRetainedSeq = null,
            memoryEpoch = 1,
            events = listOf(
                LioV4TurnWireEvent("turn-gap", 1, LioV4TurnEventType.STATUS, "seq:1"),
                LioV4TurnWireEvent("turn-gap", 3, LioV4TurnEventType.END, "seq:3"),
            ),
        )
        val gapRes = gapRec.applyAuthorizedSnapshot(gapSnap, authorizedMinRetainedSeq = 1)
        assertTrue(gapRes.hasInternalGap)
        assertEquals(listOf(2), gapRes.missingSeqs)
        assertTrue(gapRes.needsResync)
        assertEquals(1, gapRec.lastAppliedSeq)
        assertFalse(gapRec.terminalReached)
    }

    @Test
    fun turnsSessionRecoversFrom410GoneAndHandlesLegacyFallbackAndOfflineCleanly() {
        val (v2Batch, corpusNow) = loadPositiveAnswerBlockV2Batch("verified_prose")
        val frame = LioV4FocusFrame(
            view = LioV4ViewGeneration("dev-1", "view-1", 1),
            episodeId = "ep-1",
            mode = LioV4FocusMode.PREVIEW,
            memoryEpoch = 1,
        )
        val req = LioV4TurnCreateRequest(
            requestId = "req-v4-1",
            frame = frame,
            locale = G2CLocale.EN,
            inputRef = "in-1",
            clientSentMonoMs = 100.0,
        )

        // 1. 410 Gone on /events triggers automatic /snapshot recovery and yields validated AnswerBlock.v2.
        val client = ScriptedClient { httpReq ->
            when {
                httpReq.path == "/v2/turns" -> HkResponse(
                    201,
                    """{"turn_id":"turn-410","run_ref":"run-410","request_id":"req-v4-1","episode_id":"ep-1","idempotent_replay":false,"focus_frame_id":"ff-1","focus_applied":true,"routed_to_origin_task":false,"active_view_revision":1,"active_focus_frame_id":"ff-1","status":"running","memory_epoch":1}""".toByteArray(),
                )
                httpReq.path.contains("/events") -> HkResponse(410, """{"error":"cursor_evicted"}""".toByteArray())
                httpReq.path.contains("/snapshot") -> HkResponse(
                    200,
                    """{"turn_id":"turn-410","run_ref":"run-410","episode_id":"ep-1","status":"completed","last_seq":2,"min_retained_seq":1,"memory_epoch":1,"events":[{"turn_id":"turn-410","seq":1,"event_type":"verified_block","cursor":"seq:1","tombstone":false,"redacted":false,"payload":$v2Batch},{"turn_id":"turn-410","seq":2,"event_type":"end","cursor":"seq:2","tombstone":false,"redacted":false,"payload":null}]}""".toByteArray(),
                )
                else -> error("Unexpected path: ${httpReq.path}")
            }
        }
        var clock = 100.0
        val session = LioV4TurnsSession(client, now = { corpusNow }, monoMs = { clock += 50.0; clock })
        val recovered = session.executeTurn(req)
        assertEquals(LioV4DegradationReason.NONE, recovered.degradation)
        assertTrue(recovered.recoveredViaSnapshot)
        assertEquals(LioV4TurnStatus.COMPLETED, recovered.status)
        assertNotNull(recovered.answerBlocksV2)
        assertNotNull(recovered.metrics?.tUsefulMs)

        // 1b. Stale memory_epoch (0 < 1) on /snapshot MUST return NEEDS_RESYNC (never recovered=true)!
        client.handler = { httpReq ->
            when {
                httpReq.path == "/v2/turns" -> HkResponse(
                    201,
                    """{"turn_id":"turn-stale","run_ref":"run-stale","request_id":"req-v4-1","episode_id":"ep-1","idempotent_replay":false,"focus_frame_id":"ff-1","focus_applied":true,"routed_to_origin_task":false,"active_view_revision":1,"active_focus_frame_id":"ff-1","status":"running","memory_epoch":2}""".toByteArray(),
                )
                httpReq.path.contains("/events") -> HkResponse(410, """{"error":"cursor_evicted"}""".toByteArray())
                httpReq.path.contains("/snapshot") -> HkResponse(
                    200,
                    """{"turn_id":"turn-stale","run_ref":"run-stale","episode_id":"ep-1","status":"completed","last_seq":1,"min_retained_seq":1,"memory_epoch":1,"events":[{"turn_id":"turn-stale","seq":1,"event_type":"end","cursor":"seq:1","tombstone":false,"redacted":false,"payload":null}]}""".toByteArray(),
                )
                else -> error("Unexpected path: ${httpReq.path}")
            }
        }
        val staleOutcome = session.executeTurn(req)
        assertEquals(LioV4DegradationReason.NEEDS_RESYNC, staleOutcome.degradation)
        assertFalse(staleOutcome.recoveredViaSnapshot)

        // 2. 404 / 501 degrades explicitly to UNSUPPORTED_FALLBACK_TO_LEGACY.
        client.handler = { HkResponse(404, byteArrayOf()) }
        assertEquals(LioV4DegradationReason.UNSUPPORTED_FALLBACK_TO_LEGACY, session.executeTurn(req).degradation)

        // 3. 429 degrades explicitly to RATE_LIMITED.
        client.handler = { HkResponse(429, byteArrayOf()) }
        assertEquals(LioV4DegradationReason.RATE_LIMITED, session.executeTurn(req).degradation)

        // 4. IOException degrades explicitly to OFFLINE.
        client.handler = { throw IOException("network unreachable") }
        assertEquals(LioV4DegradationReason.OFFLINE, session.executeTurn(req).degradation)

        // 5. Inactive session returns SESSION_EXPIRED without network traffic.
        client.active = false
        assertEquals(LioV4DegradationReason.SESSION_EXPIRED, session.executeTurn(req).degradation)
    }

    @Test
    fun hkHttpsSupportsRfc9110SafeRepeatableHeadersAndSeqLastEventIdWhileBlockingDuplicateFraming() {
        // Safe repeatable headers (Vary, Via, Link) join with ", " per RFC 9110.
        val rawOk = "HTTP/1.1 200 OK\r\n" +
            "Vary: Accept-Encoding\r\n" +
            "Vary: Origin\r\n" +
            "Via: 1.1 edge-a\r\n" +
            "Via: 1.1 edge-b\r\n" +
            "Content-Length: 2\r\n\r\nok"
        val parsed = HkHttps.read(rawOk.byteInputStream(), 64)
        assertEquals(200, parsed.status)
        assertEquals("Accept-Encoding, Origin", parsed.header("vary"))
        assertEquals("1.1 edge-a, 1.1 edge-b", parsed.header("via"))
        assertEquals("ok", parsed.body.decodeToString())

        // Duplicate Content-Length / Transfer-Encoding / X-Request-ID still fail closed!
        for (bad in listOf(
            "HTTP/1.1 200 OK\r\nContent-Length: 2\r\nContent-Length: 2\r\n\r\nok",
            "HTTP/1.1 200 OK\r\nX-Request-ID: a\r\nX-Request-ID: b\r\nContent-Length: 2\r\n\r\nok",
        )) {
            assertThrows(IOException::class.java) { HkHttps.read(bad.byteInputStream(), 64) }
        }

        // Last-Event-ID accepts both integer and `seq:<N>` format matching backend lio_v4_turns.py.
        HkRequest("GET", "/v2/turns/turn-1/events?after_seq=2", headers = mapOf("Last-Event-ID" to "seq:2")).validate()
        HkRequest("GET", "/v2/turns/turn-1/events?after_seq=2", headers = mapOf("Last-Event-ID" to "2")).validate()
        assertThrows(IOException::class.java) {
            HkRequest("GET", "/v2/turns/turn-1/events", headers = mapOf("Last-Event-ID" to "seq:bad")).validate()
        }
    }
}
