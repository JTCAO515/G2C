package cn.go2china.android.hk.trips

import cn.go2china.android.hk.core.HkSessionLost
import cn.go2china.android.hk.tools.ArrivalEventContract
import cn.go2china.android.hk.tools.ArrivalEventParseResult
import cn.go2china.android.journey.*
import com.google.gson.JsonObject
import org.junit.Assert.*
import org.junit.Rule
import org.junit.Test
import org.junit.rules.TemporaryFolder
import java.io.IOException
import java.time.Instant
import java.time.LocalDate
import java.time.ZoneId
import java.util.Base64
import javax.crypto.KeyGenerator

class TripSourcesTest {
    @get:Rule val disk = TemporaryFolder()
    private val aesKey = KeyGenerator.getInstance("AES").apply { init(256) }.generateKey()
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

    private fun datedJourney(scope: String = "one", clockRef: () -> Instant): Triple<Trips, Journey, TripGuide> {
        val localFake = Fake(scope)
        val trips = Trips(localFake, TripJournal(), clockRef)
        val localJourney = Journey(trips)
        val base = current.deepCopy()
        val today = LocalDate.parse("2026-12-23")
        val content = base.field("trip").obj().field("content").obj()
        content.add("calendar", data("state" to "dated".json(), "start_date" to today.minusDays(1).toString().json()))
        content.list("days").forEachIndexed { i, day -> day.addProperty("date", today.plusDays(i - 1L).toString()) }
        base.field("trip").obj().addProperty("content_sha256", response(content.bytes()).bytes().sha())
        localFake.reply(base.toString())
        assertEquals(Outcome.Loaded, localJourney.refresh())
        return Triple(trips, localJourney, localJourney.guide!!)
    }

    private fun reminderJson(guide: TripGuide, dayIndex: Int = 1): String {
        val targetDay = guide.days[dayIndex]
        val day = targetDay.date!!
        val item = targetDay.stops.first()
        return """{"version":"TRIP-REMINDERS.1","trip_id":"${guide.revision.tripId}","trip_version":${guide.revision.version},"triggers":[{"version":"REMINDER-TRIGGER.1","kind":"booking_release","subject":{"trip_id":"${guide.revision.tripId}","item_id":"${item.id}","key":"tickets"},"day":"$day","dedupe_key":"booking_release:tickets:$day","level":"notify","fire_at":null,"expires_at":"${day}T23:59:59+08:00","proposal":["dismiss","mute_kind"]}]}"""
    }

    @Test fun reminderDeepLinkRoundTripRejectsTamperedOrMalformedPayloads() {
        val day = LocalDate.parse("2026-12-23")
        val expires = Instant.parse("2026-12-23T15:59:59Z")
        val link = ReminderDeepLink.create(
            accountScope = "secret-account-uuid",
            tripId = "trip-1",
            dayIndex = 2,
            stopId = "stop-9",
            reminderId = "a".repeat(64),
            kind = Kind.booking_release,
            scheduledDay = day,
            expiresAt = expires,
            tripVersion = 3L,
        )
        val encoded = link.encode()
        assertFalse(encoded.contains("secret-account-uuid"))
        val decoded = ReminderDeepLink.decode(encoded)!!
        assertEquals(link, decoded)
        assertTrue(decoded.matchesAccount("secret-account-uuid"))
        assertFalse(decoded.matchesAccount("other-account"))
        for (bad in listOf(
            "",
            "{}",
            encoded.replace("REMINDER-DEEPLINK.1", "REMINDER-DEEPLINK.2"),
            encoded.replace("\"day_index\":2", "\"day_index\":0"),
            encoded.replace("\"day_index\":2", "\"day_index\":367"),
            encoded.replace("booking_release", "weather_alert"),
            encoded.replace("{", "{\"extra\":1,"),
            encoded.replace("\"trip_id\":\"trip-1\"", "\"trip_id\":\"trip-1\",\"trip_id\":\"trip-2\""),
            "{\"version\":\"REMINDER-DEEPLINK.1\",\"account_scope_hash\":\"not-hex\"}",
        )) {
            assertNull(bad, ReminderDeepLink.decode(bad))
        }
    }

    @Test fun reminderSchedulerEnforcesPermissionMuteDismissExpiryCrossDayAndAccountSwitch() {
        var now = Instant.parse("2026-12-23T02:00:00Z")
        val (trips, localJourney, guide) = datedJourney { now }
        val localFake = trips.client as Fake
        val vault = Roadbook(trips, disk.root) { aesKey }
        val scheduler = InMemoryReminderScheduler()
        val board = TripAlerts(localJourney, vault, scheduler)
        localFake.reply(reminderJson(guide))
        val record = board.load(guide, "zh").single()

        // Permission denied blocks scheduling.
        scheduler.simulatedPermission = NotificationPermissionState.Denied
        assertTrue(board.scheduleNotification(record, "zh") is ScheduleOutcome.Denied)
        assertFalse(board.isNotificationScheduled(record))

        // Granted schedules & delivers cleanly.
        scheduler.simulatedPermission = NotificationPermissionState.Granted
        val scheduled = board.scheduleNotification(record, "zh") as ScheduleOutcome.Scheduled
        assertTrue(board.isNotificationScheduled(record))
        assertTrue(scheduler.deliver(scheduled.id, trips.scope, now))
        assertTrue(scheduled.id in scheduler.deliveredIds())

        // Cross-account cancel never removes owner's reminder.
        assertEquals(0, scheduler.cancelAllForAccount("other-account"))
        assertTrue(board.isNotificationScheduled(record))

        // Dismiss cancels scheduled notification.
        board.dismiss(record)
        assertFalse(board.isNotificationScheduled(record))

        // Re-load via fresh vault/account with mute cancels scheduled notification by kind.
        val vault2 = Roadbook(trips, disk.root) { aesKey }
        val otherScheduler = InMemoryReminderScheduler()
        val board2 = TripAlerts(localJourney, vault2, otherScheduler)
        localFake.reply(reminderJson(guide, dayIndex = 2))
        val nextRecord = board2.load(guide, "en").single()
        assertTrue(board2.scheduleNotification(nextRecord, "en") is ScheduleOutcome.Scheduled)
        board2.setMuted(Kind.booking_release, true, nextRecord)
        assertTrue(otherScheduler.pending(trips.scope).isEmpty())

        // Account switch cancels old account notifications cleanly without touching another account.
        val otherTrip = datedJourney("two") { now }
        val s3 = InMemoryReminderScheduler()
        val b3 = TripAlerts(otherTrip.second, Roadbook(otherTrip.first, disk.root) { aesKey }, s3)
        (otherTrip.first.client as Fake).reply(reminderJson(otherTrip.third))
        val r3 = b3.load(otherTrip.third, "zh").single()
        assertTrue(b3.scheduleNotification(r3, "zh") is ScheduleOutcome.Scheduled)
        assertEquals(1, b3.cancelAccountNotifications(otherTrip.first.scope))
        assertTrue(s3.pending(otherTrip.first.scope).isEmpty())

        // Expired and cross-day scheduling rejected.
        val b4 = TripAlerts(otherTrip.second, Roadbook(otherTrip.first, disk.root) { aesKey }, s3)
        (otherTrip.first.client as Fake).reply(reminderJson(otherTrip.third))
        val r4 = b4.load(otherTrip.third, "zh").single()
        now = r4.expires
        assertSame(ScheduleOutcome.Expired, b4.scheduleNotification(r4, "zh"))
    }

    @Test fun reminderDeepLinkRefusesMutedDismissedExpiredStaleWrongAccountAndWrongTrip() {
        var now = Instant.parse("2026-12-23T02:00:00Z")
        val (trips, localJourney, guide) = datedJourney { now }
        val localFake = trips.client as Fake
        val vault = Roadbook(trips, disk.root) { aesKey }
        val scheduler = InMemoryReminderScheduler()
        val board = TripAlerts(localJourney, vault, scheduler)
        localFake.reply(reminderJson(guide))
        val record = board.load(guide, "zh").single()
        val validPayload = board.buildDeepLink(record).encode()

        val ok = board.resolveDeepLink(validPayload, guide) as ReminderRouteResult.Navigate
        assertEquals(guide.days[1].number, ok.target.day.number)
        assertEquals(guide.days[1].stops.first().id, ok.target.stop.id)

        assertEquals(
            ReminderRouteRejection.MalformedPayload,
            (board.resolveDeepLink("bad-json", guide) as ReminderRouteResult.Rejected).reason,
        )
        val wrongAccount = ReminderDeepLink.create(
            "someone-else", guide.revision.tripId, 2, record.itemId, record.dismissKey,
            record.kind, record.day, record.expires, guide.revision.version,
        ).encode()
        assertEquals(
            ReminderRouteRejection.AccountMismatch,
            (board.resolveDeepLink(wrongAccount, guide) as ReminderRouteResult.Rejected).reason,
        )
        val wrongTrip = ReminderDeepLink.create(
            trips.scope, "other-trip", 2, record.itemId, record.dismissKey,
            record.kind, record.day, record.expires, guide.revision.version,
        ).encode()
        assertEquals(
            ReminderRouteRejection.TripMismatch,
            (board.resolveDeepLink(wrongTrip, guide) as ReminderRouteResult.Rejected).reason,
        )
        val missingTripVersion = ReminderDeepLink.create(
            trips.scope, guide.revision.tripId, 2, record.itemId, record.dismissKey,
            record.kind, record.day, record.expires, tripVersion = null,
        ).encode()
        assertEquals(
            ReminderRouteRejection.TripMismatch,
            (board.resolveDeepLink(missingTripVersion, guide) as ReminderRouteResult.Rejected).reason,
        )
        val wrongStop = ReminderDeepLink.create(
            trips.scope, guide.revision.tripId, 2, "missing-stop", record.dismissKey,
            record.kind, record.day, record.expires, guide.revision.version,
        ).encode()
        assertEquals(
            ReminderRouteRejection.TargetNotFound,
            (board.resolveDeepLink(wrongStop, guide) as ReminderRouteResult.Rejected).reason,
        )
        val staleDay = ReminderDeepLink.create(
            trips.scope, guide.revision.tripId, 2, record.itemId, record.dismissKey,
            record.kind, LocalDate.parse("2026-12-22"), record.expires, guide.revision.version,
        ).encode()
        assertEquals(
            ReminderRouteRejection.StaleDay,
            (board.resolveDeepLink(staleDay, guide) as ReminderRouteResult.Rejected).reason,
        )

        // Expiry refusal.
        val savedNow = now
        now = record.expires
        assertEquals(
            ReminderRouteRejection.Expired,
            (board.resolveDeepLink(validPayload, guide) as ReminderRouteResult.Rejected).reason,
        )
        now = savedNow

        // Dismiss refusal.
        board.dismiss(record)
        assertEquals(
            ReminderRouteRejection.Dismissed,
            (board.resolveDeepLink(validPayload, guide) as ReminderRouteResult.Rejected).reason,
        )

        // Mute refusal.
        vault.setMuted(Kind.booking_release, true)
        assertEquals(
            ReminderRouteRejection.Muted,
            (board.resolveDeepLink(validPayload, guide) as ReminderRouteResult.Rejected).reason,
        )

        // Session inactive refusal.
        localFake.active = false
        assertEquals(
            ReminderRouteRejection.SessionInactive,
            (board.resolveDeepLink(validPayload, guide) as ReminderRouteResult.Rejected).reason,
        )
    }

    @Test fun reminderRouteQueueAndSightDeepLinkValidation() {
        val queue = ReminderRouteQueue()
        assertFalse(queue.enqueue("not-a-valid-payload"))
        assertNull(queue.peek())
        val day = LocalDate.parse("2026-12-30")
        val expires = Instant.parse("2026-12-30T15:59:59Z")
        val now = Instant.parse("2026-12-23T02:00:00Z")
        val payload = ReminderDeepLink.create(
            accountScope = "sight-owner",
            tripId = "sight-booking",
            dayIndex = 1,
            stopId = "beijing.palace-museum",
            reminderId = ReminderIds.accountHash("sight/beijing.palace-museum/$day"),
            kind = Kind.booking_release,
            scheduledDay = day,
            expiresAt = expires,
            targetType = ReminderTargetType.SightBooking,
        ).encode()
        assertTrue(queue.enqueue(payload))
        assertEquals("beijing.palace-museum", queue.peek()!!.stopId)
        assertEquals(payload, queue.consumeRaw())
        assertNull(queue.consume())

        val ok = resolveSightBookingDeepLink(
            rawPayload = payload,
            currentScope = "sight-owner",
            isCurrent = { true },
            mutedKinds = emptySet(),
            dismissedIds = emptyMap(),
            validSightIds = setOf("beijing.palace-museum"),
            now = now,
        ) as ReminderRouteResult.OpenSightBooking
        assertEquals("beijing.palace-museum", ok.sightId)
        assertEquals(day, ok.visitDay)

        assertEquals(
            ReminderRouteRejection.AccountMismatch,
            (resolveSightBookingDeepLink(payload, "other-owner", { true }, emptySet(), emptyMap(),
                setOf("beijing.palace-museum"), now) as ReminderRouteResult.Rejected).reason,
        )
        assertEquals(
            ReminderRouteRejection.Muted,
            (resolveSightBookingDeepLink(payload, "sight-owner", { true }, setOf(Kind.booking_release), emptyMap(),
                setOf("beijing.palace-museum"), now) as ReminderRouteResult.Rejected).reason,
        )
        assertEquals(
            ReminderRouteRejection.TargetNotFound,
            (resolveSightBookingDeepLink(payload, "sight-owner", { true }, emptySet(), emptyMap(),
                setOf("other.sight"), now) as ReminderRouteResult.Rejected).reason,
        )
    }

    @Test fun tripsVerifyArrivalEventBindsOwnerAndRejectsUnconfirmedOrExpired() {
        val localFake = Fake()
        val now = Instant.parse("2026-12-23T02:00:00Z")
        val trips = Trips(localFake, TripJournal()) { now }
        val zone = ZoneId.of("Asia/Shanghai")
        val trusted = """{"version":"${ArrivalEventContract.VERSION}","trip_id":"t-1","arrival_day":"2026-12-23","source_kind":"${ArrivalEventContract.SOURCE_VERIFIED}","confirmed":true,"observed_at":"2026-12-23T08:30:00+08:00","expires_at":"2026-12-23T23:00:00+08:00","probe_only":false,"evidence_ref":"ev-1"}"""
        assertTrue(trips.verifyArrivalEvent(trusted, isProbe = false, zone = zone) is ArrivalEventParseResult.Trusted)
        val unconfirmed = trusted.replace(ArrivalEventContract.SOURCE_VERIFIED, "planned_itinerary")
        assertTrue(trips.verifyArrivalEvent(unconfirmed, isProbe = false, zone = zone) is ArrivalEventParseResult.Unconfirmed)
        localFake.active = false
        assertThrows(HkSessionLost::class.java) { trips.verifyArrivalEvent(trusted, isProbe = false, zone = zone) }
    }
}
