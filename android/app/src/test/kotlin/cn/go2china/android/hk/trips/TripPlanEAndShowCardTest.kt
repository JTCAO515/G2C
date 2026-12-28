package cn.go2china.android.hk.trips

import cn.go2china.android.i18n.G2CLocale
import cn.go2china.android.journey.*
import com.google.gson.JsonParser
import org.junit.Assert.*
import org.junit.Test
import java.time.Instant

class TripPlanEAndShowCardTest {
    @Test
    fun planESegmentsLocalizeAcrossAll8LanguagesAndLockAcrossRefreshes() {
        for (locale in G2CLocale.entries) {
            val nowLabel = TripPlanESegment.NOW.title(locale)
            val fullLabel = TripPlanESegment.FULL_PLAN.title(locale)
            assertTrue(nowLabel.isNotBlank())
            assertTrue(fullLabel.isNotBlank())
            assertNotEquals(nowLabel, fullLabel)
            if (locale != G2CLocale.EN) {
                assertNotEquals("Untranslated Full Plan for ${locale.code}", "Full Plan", fullLabel)
            }
        }

        // Before arrival -> defaults to Full Plan; Arrival/InChina/Ended/No trip -> Now.
        assertEquals(TripPlanESegment.FULL_PLAN, TripPlanEInitialSegment.resolve(TripPlanEPhase.BEFORE_TRIP, hasTrip = true))
        assertEquals(TripPlanESegment.NOW, TripPlanEInitialSegment.resolve(TripPlanEPhase.BEFORE_TRIP, hasTrip = false))
        assertEquals(TripPlanESegment.NOW, TripPlanEInitialSegment.resolve(TripPlanEPhase.ARRIVAL_DAY, hasTrip = true))
        assertEquals(TripPlanESegment.NOW, TripPlanEInitialSegment.resolve(TripPlanEPhase.IN_CHINA, hasTrip = true))
        assertEquals(TripPlanESegment.NOW, TripPlanEInitialSegment.resolve(TripPlanEPhase.ENDED, hasTrip = true))

        // In-session lock: background refresh/phase change MUST NOT jump user away from Full Plan!
        var session = TripPlanESession(accountScope = "acct-a")
            .sync(tripId = "trip-1", accountScope = "acct-a", phase = TripPlanEPhase.BEFORE_TRIP, hasTrip = true)
        assertTrue(session.hasUserOrSessionSelectedMode)
        assertEquals(TripPlanESegment.FULL_PLAN, session.activeSegment(TripPlanEPhase.BEFORE_TRIP, true))

        // Tick to IN_CHINA with same tripId & accountScope -> stays locked to FULL_PLAN!
        session = session.sync(tripId = "trip-1", accountScope = "acct-a", phase = TripPlanEPhase.IN_CHINA, hasTrip = true)
        assertEquals(TripPlanESegment.FULL_PLAN, session.activeSegment(TripPlanEPhase.IN_CHINA, true))

        // Opening fullscreen map overlay does not alter locked segment.
        session = session.openMapDay(2)
        assertTrue(session.isMapOverlayPresented)
        assertEquals(TripPlanEMapScope.Day(2), session.mapScope)
        assertEquals(TripPlanESegment.FULL_PLAN, session.lockedSegment)

        // Switching to a different trip resets the lock cleanly.
        session = session.sync(tripId = "trip-2", accountScope = "acct-a", phase = TripPlanEPhase.IN_CHINA, hasTrip = true)
        assertFalse(session.isMapOverlayPresented)
        assertEquals(TripPlanESegment.NOW, session.activeSegment(TripPlanEPhase.IN_CHINA, true))
    }

    @Test
    fun historicalJourneyReadEnforcesStrictIdAndReadOnlyIsolation() {
        assertTrue(JourneyHistoryRead.isValidHistoryJourneyId("j-" + "1".repeat(32)))
        assertFalse(JourneyHistoryRead.isValidHistoryJourneyId("not-a-journey"))
        assertFalse(JourneyHistoryRead.isValidHistoryJourneyId("j-abc?x=1"))
        assertFalse(JourneyHistoryRead.isValidHistoryJourneyId("j-../escape"))
        assertFalse(JourneyHistoryRead.isValidHistoryJourneyId("j-" + "a".repeat(130)))

        val fake = Fake()
        val api = Trips(fake, TripJournal()) { Instant.parse("2026-12-28T08:00:00Z") }
        val j1 = "j-" + "1".repeat(32)
        val sample = response(javaClass.getResourceAsStream("/journey.json")!!.use { it.readBytes() })
        val tripObj = sample.field("current").obj().field("trip").obj()
        val historyReply = """
            {
              "version":"journey.1",
              "journey":{"journey_id":"$j1","state":"ended","ended_reason":"user_ended","ended_at":"2026-12-20T09:00:00Z","read_only":true},
              "trip":$tripObj,
              "facts":null,
              "wishes":[{"wish_id":"w-1","text":"Try Peking duck"}],
              "proposals":[]
            }
        """.trimIndent()
        fake.reply(historyReply)

        val snap = JourneyHistoryRead.fetch(api, j1)
        assertEquals("/v1/journey/history/$j1", fake.requests.single().path)
        assertEquals("GET", fake.requests.single().method)
        assertTrue(snap.readOnly)
        assertEquals("user_ended", snap.endedReason)
        assertNotNull(snap.guide)
        assertEquals("Try Peking duck", snap.wishes.single().text)

        // Cross-account 404 isolation fails closed with TripFailure(404).
        fake.reply("""{"failure":"unknown_journey"}""", 404)
        val err404 = assertThrows(TripFailure::class.java) { JourneyHistoryRead.fetch(api, j1) }
        assertEquals(404, err404.status)

        // Non-ended or non-readonly payload is rejected fail-closed.
        fake.reply(historyReply.replace(""""read_only":true""", """"read_only":false"""))
        assertThrows(IllegalArgumentException::class.java) { JourneyHistoryRead.fetch(api, j1) }
    }

    @Test
    fun tripRemindersAcceptAll8LocalesViaLegacyBilingualWire() {
        val sample = response(javaClass.getResourceAsStream("/journey.json")!!.use { it.readBytes() })
        val tripObj = sample.field("current").obj().field("trip").obj().deepCopy()
        val content = tripObj.field("content").obj()
        val startDate = java.time.LocalDate.parse("2026-12-22")
        content.add("calendar", data("state" to "dated".json(), "start_date" to startDate.toString().json()))
        content.list("days").forEachIndexed { i, day -> day.addProperty("date", startDate.plusDays(i.toLong()).toString()) }
        tripObj.addProperty("content_sha256", content.bytes().sha())

        for (locale in G2CLocale.entries) {
            val expectedWire = locale.toLegacyBilingualWire()
            val fake = Fake()
            val api = Trips(fake, TripJournal()) { Instant.parse("2026-12-22T02:00:00Z") }
            val guide = api.guideFrom(tripObj)
            val stop = guide.days.first().stops.first()
            val dayStr = requireNotNull(guide.start).toString()
            val reply = """
                {
                  "version":"TRIP-REMINDERS.2",
                  "trip_id":"${guide.revision.tripId}",
                  "trip_version":${guide.revision.version},
                  "triggers":[
                    {
                      "version":"REMINDER-TRIGGER.1",
                      "kind":"closed_day",
                      "day":"$dayStr",
                      "dedupe_key":"closed_day:place:$dayStr",
                      "level":"notify",
                      "subject":{"trip_id":"${guide.revision.tripId}","item_id":"${stop.id}","key":"place"},
                      "fire_at":null,
                      "expires_at":"${dayStr}T23:59:59+08:00",
                      "text":{"language":"$expectedWire","by":"template","title":"Check hours","body":"Verify opening time"}
                    }
                  ]
                }
            """.trimIndent()
            fake.reply(reply)
            val list = api.tripReminders(guide, locale.code, setOf(Kind.closed_day))
            assertEquals("Expected 1 reminder for locale ${locale.code}", 1, list.size)
            assertTrue(
                "Expected &language=$expectedWire in ${fake.requests.single().path}",
                fake.requests.single().path.contains("&language=$expectedWire"),
            )
        }
    }

    @Test
    fun r12ShowCardSanitizerBlocksAllPiiLeaksAndAllowsCleanDestinations() {
        val alignment = JsonParser.parseString(
            javaClass.getResourceAsStream("/contracts/ui/android-mvp-golden-alignment.v1.json")!!.use { it.readBytes().decodeToString() },
        ).asJsonObject
        val tripPlanE = alignment.getAsJsonObject("trip_plan_e")

        for (sample in tripPlanE.getAsJsonArray("r12_showcard_leak_samples")) {
            val raw = sample.asString
            assertTrue("Expected leak detection for: $raw", PublicShowCardSanitizer.containsPrivateLeak(raw))
        }

        // Bracketed room number gets stripped while preserving public destination name.
        val scrubbed = PublicShowCardSanitizer.makePublicShowCard(
            id = "c1",
            placeNameZh = "故宫博物院 (Room 1208)",
            placeNameEn = "The Palace Museum",
            addressZh = "北京市东城区景山前街4号",
            publicTransitCode = "G1",
        )
        assertNotNull(scrubbed)
        assertEquals("故宫博物院", scrubbed!!.placeNameZh)
        assertEquals("G1", scrubbed.publicTransitCode)
        assertFalse(scrubbed.containsHistory)
        assertFalse(scrubbed.containsPrivateNotes)

        // Pure PII input fails closed (returns null).
        assertNull(
            PublicShowCardSanitizer.makePublicShowCard(
                id = "c2",
                placeNameZh = "Passport No: EA1234567 · +86 13800138000",
                addressZh = "Room 802 · alice@example.com",
            ),
        )

        for (validCode in tripPlanE.getAsJsonArray("r12_public_transit_valid")) {
            assertEquals(validCode.asString, PublicShowCardSanitizer.sanitizePublicTransitCode(validCode.asString))
        }
        for (invalidCode in tripPlanE.getAsJsonArray("r12_public_transit_invalid")) {
            assertNull("Must reject non-transit code ${invalidCode.asString}", PublicShowCardSanitizer.sanitizePublicTransitCode(invalidCode.asString))
        }

        // P0-3 hardening: NFKC fullwidth, zero-width chars, alpha/hyphen room numbers, colon-less orders, dot/0086 phones!
        val hardenedLeaks = listOf(
            "Ｒｏｏｍ　１２０８",
            "北京酒店 １３８００１３８０００",
            "Ｐａｓｓｐｏｒｔ：ＥＡ１２３４５６７",
            "P\u200Bassport EA1234567",
            "Room A1208",
            "房号A802",
            "Room 12-08",
            "A802室",
            "12-08室",
            "Order 987654321",
            "Voucher 123456",
            "Ref AB12345",
            "订单: 12345678",
            "订单 12345678",
            "138.0013.8000",
            "0086 138 0013 8000",
            "0086-13800138000",
        )
        for (sample in hardenedLeaks) {
            assertTrue("Expected hardened leak detection for: $sample", PublicShowCardSanitizer.containsPrivateLeak(sample))
        }

        // Clean hotel/destination cards remain allowed (no false positives).
        val cleanHotel = PublicShowCardSanitizer.makePublicShowCard(
            id = "h-clean",
            requestZh = PublicShowCardSanitizer.DEFAULT_HOTEL_REQUEST_ZH,
            placeNameZh = "北京王府半岛酒店",
            addressZh = "北京市东城区王府井金鱼胡同8号",
        )
        assertNotNull(cleanHotel)
        assertEquals("北京王府半岛酒店", cleanHotel!!.placeNameZh)
        assertEquals("北京市东城区王府井金鱼胡同8号", cleanHotel.addressZh)
        assertFalse(PublicShowCardSanitizer.containsPrivateLeak("Order food near Wangfujing"))
        assertFalse(PublicShowCardSanitizer.containsPrivateLeak("Room service available"))
    }
}
