package cn.go2china.android.hk.lio.v4

import cn.go2china.android.hk.core.HkHttps
import cn.go2china.android.hk.core.validate
import cn.go2china.android.i18n.G2CLocale
import com.google.gson.JsonParser
import org.junit.Assert.*
import org.junit.Test
import java.io.ByteArrayOutputStream

class LioV4FocusProtocolTest {
    @Test
    fun focusModesMapToCanonicalEpisodeKindsAndEnforceJourneyBinding() {
        assertEquals(LioV4EpisodeKind.EXPLORE, LioV4FocusMode.PREVIEW.episodeKind)
        assertEquals(LioV4EpisodeKind.EXPLORE, LioV4FocusMode.COMPARE.episodeKind)
        assertEquals(LioV4EpisodeKind.EXPLORE, LioV4FocusMode.CLARIFY.episodeKind)
        assertEquals(LioV4EpisodeKind.OBJECT, LioV4FocusMode.INSPECT.episodeKind)
        assertEquals(LioV4EpisodeKind.PLAN, LioV4FocusMode.APPEND.episodeKind)
        assertEquals(LioV4EpisodeKind.PLAN, LioV4FocusMode.REPLACE.episodeKind)
        assertEquals(LioV4EpisodeKind.PLAN, LioV4FocusMode.EDIT.episodeKind)
        assertEquals(LioV4EpisodeKind.HELP, LioV4FocusMode.HELP.episodeKind)

        val view = LioV4ViewGeneration("dev-android-1", "view-main", 1)
        for (mutating in listOf(LioV4FocusMode.APPEND, LioV4FocusMode.REPLACE, LioV4FocusMode.EDIT)) {
            assertTrue(mutating.requiresJourneyTarget)
            assertThrows(IllegalArgumentException::class.java) {
                LioV4FocusFrame(view = view, episodeId = "ep-1", journeyId = null, mode = mutating)
            }
            val valid = LioV4FocusFrame(view = view, episodeId = "ep-1", journeyId = "j-1234", mode = mutating)
            val stripped = valid.stripToNeutralPreview("ep-2")
            assertEquals(LioV4FocusMode.PREVIEW, stripped.mode)
            assertNull(stripped.journeyId)
            assertEquals(2, stripped.view.revision)
        }
    }

    @Test
    fun focusRefsRejectProseAndBasisScrubsSensitiveReasons() {
        assertThrows(IllegalArgumentException::class.java) {
            LioV4FocusRefs(subject = "has spaces not an opaque handle")
        }
        assertThrows(IllegalArgumentException::class.java) {
            LioV4FocusRefs(selection = "../traversal")
        }
        val refs = LioV4FocusRefs(subject = "menu:venue_123", selection = "dish_42", pace = "relaxed")
        assertEquals("menu:venue_123", refs.toWireJson().get("subject").asString)

        val basis = LioV4FocusBasis(
            tripDateLabel = "Dec 24 · dinner",
            objectLabel = "Peanut allergy epipen private note",
            preferenceCategories = listOf(LioV4PreferenceCategory.ALLERGEN_CHECK_NEEDED),
        )
        assertEquals("Dec 24 · dinner", basis.sanitizedTripDateLabel)
        assertNull("Sensitive prose must be scrubbed from Focus Basis", basis.sanitizedObjectLabel)
        assertFalse("Raw sensitive input must never appear in toString()", basis.toString().contains("Peanut"))

        // Generalized allergies, passport, phone, email, and fullwidth text are all scrubbed.
        for (sensitive in listOf(
            "Shellfish allergy severe",
            "Passport EA1234567",
            "Phone +86 13800138000",
            "Contact alice@example.com",
            "Ｒｏｏｍ　１２０８",
        )) {
            assertTrue("Expected sensitive prose detection: $sensitive", LioV4HandleValidator.containsSensitiveProse(sensitive))
            assertNull(LioV4FocusBasis(objectLabel = sensitive).sanitizedObjectLabel)
        }
    }

    @Test
    fun v2TurnsRequestsPassHkHttpsValidationAndParseSseAndSnapshot() {
        val frame = LioV4FocusFrame(
            view = LioV4ViewGeneration("dev-android-1", "view-main", 1),
            episodeId = "ep-explore-1",
            mode = LioV4FocusMode.PREVIEW,
            legs = listOf(LioV4FocusLeg(1, "CN_110000", "Beijing")),
            memoryEpoch = 0,
        )
        assertFalse(LioV4HandleValidator.epochEqual(null, 0))
        assertTrue(LioV4HandleValidator.epochEqual(0, 0))

        val req = LioV4TurnsWire.createTurnRequest(
            LioV4TurnCreateRequest(
                requestId = "req-1",
                frame = frame,
                locale = G2CLocale.DE,
                inputRef = "input-1",
                clientSentMonoMs = 1234.5,
            ),
        )
        req.validate()
        val out = ByteArrayOutputStream()
        HkHttps.write(req, out, "tok-test")
        assertTrue(out.toString().startsWith("POST /v2/turns HTTP/1.1"))

        val eventsReq = LioV4TurnsWire.eventsRequest("turn-abc-1", afterSeq = 0, acceptSse = true, lastEventId = 2)
        eventsReq.validate()
        val snapReq = LioV4TurnsWire.snapshotRequest("turn-abc-1")
        snapReq.validate()

        val ssePayload = """
            : heartbeat
            id: 1
            data: {"turn_id":"turn-abc-1","seq":1,"event_type":"status","cursor":"c1","tombstone":false,"redacted":false,"payload":{"stage":"thinking"}}

            id: 2
            data: {"turn_id":"turn-abc-1","seq":2,"event_type":"verified_block","cursor":"c2","tombstone":false,"redacted":false,"payload":{"text":"Visit the Palace Museum via Meridian Gate."}}

            id: 3
            data: {"turn_id":"turn-abc-1","seq":3,"event_type":"verified_block","cursor":"c3","tombstone":true,"redacted":false,"payload":null}

            id: 4
            data: {"turn_id":"turn-abc-1","seq":4,"event_type":"end","cursor":"c4","tombstone":false,"redacted":false,"payload":null}
        """.trimIndent()
        val events = LioV4TurnsWire.parseSseEvents(ssePayload)
        assertEquals(4, events.size)
        assertTrue(events[2].tombstone)
        assertNull(events[2].payload)

        // Monotonic T_useful iron rule: status & tombstone NEVER set tUsefulMs; verified prose DOES.
        val metrics = LioV4TurnMetrics(sentMonoMs = 1000.0)
        metrics.recordAppliedEvent(events[0], atMonoMs = 1100.0)
        assertNull(metrics.tUsefulMs)
        assertEquals(1, metrics.statusEventsCount)

        // Unverified or skeleton block must NOT count as useful!
        val fakeSkeleton = LioV4TurnWireEvent(
            turnId = "turn-abc-1",
            seq = 1,
            eventType = LioV4TurnEventType.VERIFIED_BLOCK,
            cursor = "c1b",
            payload = JsonParser.parseString("""{"skeleton":true,"text":"loading..."}""").asJsonObject,
        )
        metrics.recordAppliedEvent(fakeSkeleton, atMonoMs = 1150.0)
        assertNull(metrics.tUsefulMs)

        metrics.recordAppliedEvent(events[1], atMonoMs = 1420.0)
        assertEquals(420.0, metrics.tUsefulMs!!, 0.01)
        assertEquals(420.0, metrics.tTextMs!!, 0.01)
        assertEquals(2, metrics.firstUsefulSeq)

        metrics.recordAppliedEvent(events[2], atMonoMs = 1500.0)
        assertEquals(1, metrics.tombstoneCount)
        metrics.recordAppliedEvent(events[3], atMonoMs = 1600.0)
        assertEquals(600.0, metrics.tCompleteMs!!, 0.01)

        val snapJson = """
            {
              "turn_id":"turn-abc-1","run_ref":"run-1","episode_id":"ep-explore-1",
              "status":"completed","last_seq":4,"min_retained_seq":2,"memory_epoch":0,
              "events":[{"turn_id":"turn-abc-1","seq":2,"event_type":"verified_block","cursor":"c2","tombstone":false,"redacted":false,"payload":{"text":"Recovered snapshot"}}]
            }
        """.trimIndent().toByteArray(Charsets.UTF_8)
        val snap = LioV4TurnsWire.decodeSnapshot(snapJson)
        assertEquals(LioV4TurnStatus.COMPLETED, snap.status)
        assertEquals(2, snap.minRetainedSeq)
        assertEquals(1, snap.events.size)

        // P1-4: Redacted RECEIPT strips non-authoritative fields and sets canonical privacy-fence markers.
        val redactedReceiptObj = JsonParser.parseString(
            """
            {
              "turn_id":"turn-abc-1","seq":5,"event_type":"receipt","cursor":"c5",
              "tombstone":false,"redacted":true,
              "payload":{
                "action_id":"act-1","outcome":"SAVED","journey_id":"j-1","journey_version":3,
                "basis_id":"b-1","committed_at":"2026-12-28T10:00:00Z",
                "raw_user_note":"passport EA1234567","display_summary":"leaked"
              }
            }
            """.trimIndent(),
        ).asJsonObject
        val redactedEvent = LioV4TurnsWire.decodeWireEvent(redactedReceiptObj)
        val payload = requireNotNull(redactedEvent.payload)
        assertFalse(payload.has("raw_user_note"))
        assertEquals("SAVED", payload.get("outcome").asString)
        assertEquals("act-1", payload.get("action_id").asString)
        assertTrue(payload.get("display_redacted").asBoolean)
        assertEquals("[redacted by privacy fence]", payload.get("display_summary").asString)

        // P1-4: decodeSnapshot preserves JsonNull min_retained_seq as null & rejects out-of-bounds/non-object events.
        val nullMinRetSnap = LioV4TurnsWire.decodeSnapshot(
            snapJson.decodeToString().replace(""""min_retained_seq":2""", """"min_retained_seq":null""").toByteArray(),
        )
        assertNull(nullMinRetSnap.minRetainedSeq)
        assertThrows(IllegalArgumentException::class.java) {
            LioV4TurnsWire.decodeSnapshot(snapJson.decodeToString().replace(""""min_retained_seq":2""", """"min_retained_seq":0""").toByteArray())
        }
        assertThrows(IllegalArgumentException::class.java) {
            LioV4TurnsWire.decodeSnapshot(snapJson.decodeToString().replace(""""last_seq":4""", """"last_seq":-1""").toByteArray())
        }
        assertThrows(IllegalArgumentException::class.java) {
            LioV4TurnsWire.decodeSnapshot(snapJson.decodeToString().replace(""""memory_epoch":0""", """"memory_epoch":-1""").toByteArray())
        }
        assertThrows(IllegalArgumentException::class.java) {
            LioV4TurnsWire.decodeSnapshot(
                """{"turn_id":"t1","run_ref":"r1","episode_id":"e1","status":"completed","last_seq":1,"min_retained_seq":1,"memory_epoch":null,"events":[123]}""".toByteArray(),
            )
        }

        // P1-4: LioV4TurnMetrics strict integer parsing on change_count never throws NumberFormatException.
        val badDiffMetrics = LioV4TurnMetrics(sentMonoMs = 1000.0)
        for (badChangeCount in listOf("1.5", "999999999999999999999")) {
            val evt = LioV4TurnWireEvent(
                turnId = "turn-abc-1",
                seq = 1,
                eventType = LioV4TurnEventType.VERIFIED_BLOCK,
                cursor = "c-float",
                payload = JsonParser.parseString(
                    """{"blocks":[{"kind":"trip_diff_card","proposal_ref":"p1","change_count":$badChangeCount}]}""",
                ).asJsonObject,
            )
            badDiffMetrics.recordAppliedEvent(evt, atMonoMs = 1200.0)
            assertNull(badDiffMetrics.tUsefulMs)
        }

        // P1-4: HkHttps streaming path recognition handles %3A-encoded turn_id colons!
        assertTrue(cn.go2china.android.hk.core.isStreamingHkPath("/v2/turns/turn%3Aabc%3A1/events?after_seq=0"))
        assertTrue(cn.go2china.android.hk.core.isStreamingHkPath("/v2/turns/turn%3aabc%3a1/events"))
        assertFalse(cn.go2china.android.hk.core.isStreamingHkPath("/v2/turns/turn%3Aabc%3A1/snapshot"))
    }
}
