package cn.go2china.android.hk.tools

import cn.go2china.android.hk.core.*
import cn.go2china.android.shell.AppNavigation
import org.junit.Assert.*
import org.junit.Test
import java.time.Instant
import java.time.LocalDate
import java.time.ZoneId

class ToolkitArrivalTest {
    private class Owner(override val scope: String) : HkClient {
        var current = true
        override fun isCurrent() = current
        override fun execute(request: HkRequest): HkResponse = error("The arrival feature must never query a service")
    }

    private val session = Owner("synthetic-owner")
    private val zone = ZoneId.of("Asia/Shanghai")
    private val day = LocalDate.parse("2026-12-23")
    private val first = day.atStartOfDay(zone).toInstant()
    private val midnight = day.plusDays(1).atStartOfDay(zone).toInstant()
    private val now = first.plusSeconds(900)
    private fun context(client: Owner = session, id: String = "synthetic-trip", arrival: LocalDate = day,
        observed: Instant = first, expires: Instant = midnight, probe: Boolean = true) =
        ToolkitArrival(client, id, arrival, observed, expires, probe)

    @Test fun aCurrentSessionAndMatchingChannelAreRequired() {
        val evidence = context()
        assertEquals(midnight, evidence.validUntil(session, true, now, zone))
        assertNull(evidence.validUntil(session, false, now, zone))
        assertNull(context(probe = false).validUntil(session, true, now, zone))
        assertNull(evidence.validUntil(Owner("other-owner"), true, now, zone))
        assertNull(evidence.validUntil(Owner(session.scope), true, now, zone))
        assertNull(context(id = "  ").validUntil(session, true, now, zone))
        session.current = false
        assertNull(evidence.validUntil(session, true, now, zone))
    }

    @Test fun noAutomaticPromotionFromAPlannedOrExpiredArrival() {
        assertNull(context(arrival = day.plusDays(1)).validUntil(session, true, now, zone))
        assertNull(context(arrival = day.minusDays(1)).validUntil(session, true, now, zone))
        assertNull(context(observed = first.minusSeconds(1)).validUntil(session, true, now, zone))
        assertNull(context(observed = now.plusNanos(1)).validUntil(session, true, now, zone))
        assertNull(context(expires = now).validUntil(session, true, now, zone))
        val early = now.plusSeconds(30)
        assertEquals(early, context(expires = early).validUntil(session, true, now, zone))
    }

    @Test fun localDateBoundaryCapsEvenAnOverlongSourceLifetime() {
        val evidence = context(expires = midnight.plusSeconds(3600))
        assertEquals(midnight, evidence.validUntil(session, true, midnight.minusNanos(1), zone))
        assertNull(evidence.validUntil(session, true, midnight, zone))
        assertNull(evidence.validUntil(session, true, now, ZoneId.of("UTC")))
    }

    @Test fun localProgressSurvivesNavigationButCannotReopenOrWriteAfterExpiry() {
        val evidence = context()
        var time = now
        var local = ""
        fun view() = Checklist(evidence.dayKey, { local }, { local = it }) {
            evidence.validUntil(session, true, time, zone) != null
        }
        val page = view()
        assertEquals(0, page.marks.count)
        assertFalse(page.collapsed)
        for (step in ArrivalStep.entries) page.toggle(step)
        assertEquals(6, page.marks.count)
        page.toggle(ArrivalStep.Taxi)
        assertEquals(5, page.marks.count)
        page.dismiss()
        assertTrue(page.collapsed)
        page.restore()
        assertFalse(page.collapsed)
        val reopened = view()
        assertTrue(reopened.collapsed)
        assertEquals(5, reopened.marks.count)
        assertFalse(reopened.marks.checked(ArrivalStep.Taxi))
        val before = local
        time = midnight
        reopened.restore()
        reopened.toggle(ArrivalStep.Taxi)
        assertTrue(reopened.collapsed)
        assertEquals(before, local)
        assertFalse(local.contains("synthetic"))
        assertFalse(local.contains(day.toString()))
    }

    @Test fun ownerTripAndDateNeverShareProgress() {
        val key = context().dayKey
        val marks = ArrivalMarks.load(key, "").toggle(ArrivalStep.Entry).dismiss()
        val stored = marks.stored(key, "")
        for (other in listOf(context(client = Owner("other")), context(id = "other-trip"),
            context(arrival = day.plusDays(1)), context(probe = false))) {
            val state = ArrivalMarks.load(other.dayKey, stored)
            assertFalse(state.dismissed)
            assertEquals(0, state.count)
        }
        assertEquals(key, context(client = Owner(session.scope)).dayKey)
        assertEquals(0, ArrivalMarks.load(key, "$key:65535").count)
        assertFalse(ArrivalMarks.load(key, "$key:64\n$key:65").dismissed)
    }

    @Test fun essentialsSearchKeepsCategoryAndCoordinatesWithoutChangingTaxiStops() {
        val kit = Toolkit(session, "en", AppNavigation { error("No external route") })
        kit.open(Page.Essentials)
        kit.path.last().nearbyFilters = mapOf(Field.Category to "pharmacy", Field.Radius to "500")
        kit.request(Tool.TaxiSearch)
        val search = kit.path.last()
        kit.chooseCentre(search, "39.921467,116.390678")
        val page = kit.path.single()
        assertEquals(Page.Essentials, page.page)
        assertEquals("pharmacy", page.initial[Field.Category])
        assertEquals("500", page.initial[Field.Radius])
        val wire = Form(Tool.Nearby, "en", page.initial).spec()
        assertEquals("NEARBY.2", wire.version)
        val point = wire.fields.block("center")
        assertEquals("GCJ-02", point.text("coordinate_system"))
        assertEquals(39.921, point.coord("lat", 90), 0.0)
        assertTrue(kit.taxi.isEmpty())
        kit.chooseCentre(search, "0,0")
        assertSame(page, kit.path.single())
        kit.request(Tool.TaxiSearch)
        kit.chooseCentre(kit.path.last(), "39.9,116.4")
        assertEquals("pharmacy", kit.path.single().initial[Field.Category])
        kit.request(Tool.TaxiSearch)
        session.current = false
        kit.chooseCentre(kit.path.last(), "0,0")
        assertEquals(Tool.TaxiSearch, kit.path.last().tool)
    }

    @Test fun onlyThirtyRecentTripKeysAreRetained() {
        var records = ""
        for (i in 1..31) {
            val key = context(id = "trip-$i").dayKey
            records = ArrivalMarks.load(key, records).dismiss().stored(key, records)
        }
        assertEquals(30, records.lines().size)
        assertFalse(ArrivalMarks.load(context(id = "trip-1").dayKey, records).dismissed)
        assertTrue(ArrivalMarks.load(context(id = "trip-2").dayKey, records).dismissed)
    }

    private fun eventJson(
        source: String = ArrivalEventContract.SOURCE_VERIFIED,
        confirmed: Boolean = true,
        probeOnly: Boolean = false,
        arrivalDay: String = "2026-12-23",
        observedAt: String = "2026-12-23T00:05:00+08:00",
        expiresAt: String = "2026-12-23T23:59:59+08:00",
        evidenceRef: String = "ev-123",
        version: String = ArrivalEventContract.VERSION,
    ) = """{"version":"$version","trip_id":"trip-1","arrival_day":"$arrivalDay","source_kind":"$source","confirmed":$confirmed,"observed_at":"$observedAt","expires_at":"$expiresAt","probe_only":$probeOnly,"evidence_ref":"$evidenceRef"}"""

    @Test fun arrivalEventContractDistinguishesTrustedUnconfirmedExpiredAndMalformed() {
        val owner = Owner("arr-owner")
        val ok = ArrivalEventContract.parse(eventJson(), owner, isProbe = false, now = now, zone = zone)
        assertTrue(ok is ArrivalEventParseResult.Trusted)
        assertEquals(ArrivalTrustSource.VERIFIED_TRAVEL_EVENT, (ok as ArrivalEventParseResult.Trusted).arrival.trustSource)

        val probeOk = ArrivalEventContract.parse(
            eventJson(source = ArrivalEventContract.SOURCE_PROBE, probeOnly = true),
            owner, isProbe = true, now = now, zone = zone,
        )
        assertTrue(probeOk is ArrivalEventParseResult.Trusted)
        assertEquals(ArrivalTrustSource.PROBE_FIXTURE, (probeOk as ArrivalEventParseResult.Trusted).arrival.trustSource)

        // Probe source cannot inject into live channel, and vice versa.
        assertTrue(ArrivalEventContract.parse(
            eventJson(source = ArrivalEventContract.SOURCE_PROBE, probeOnly = false),
            owner, isProbe = false, now = now, zone = zone,
        ) is ArrivalEventParseResult.Rejected)
        assertTrue(ArrivalEventContract.parse(
            eventJson(source = ArrivalEventContract.SOURCE_VERIFIED, probeOnly = true),
            owner, isProbe = true, now = now, zone = zone,
        ) is ArrivalEventParseResult.Unconfirmed)

        // Unconfirmed / non-arrival sources strictly rejected as Unconfirmed.
        for (source in listOf("planned_itinerary", "manual_flight", "boarding_time", "device_gps", "unconfirmed", "predicted")) {
            assertTrue(source, ArrivalEventContract.parse(
                eventJson(source = source), owner, isProbe = false, now = now, zone = zone,
            ) is ArrivalEventParseResult.Unconfirmed)
        }
        assertTrue(ArrivalEventContract.parse(
            eventJson(confirmed = false), owner, isProbe = false, now = now, zone = zone,
        ) is ArrivalEventParseResult.Unconfirmed)
        assertTrue(ArrivalEventContract.parse(
            eventJson(evidenceRef = "   "), owner, isProbe = false, now = now, zone = zone,
        ) is ArrivalEventParseResult.Unconfirmed)

        // Malformed / wrong version / duplicate key / inactive session rejected.
        assertTrue(ArrivalEventContract.parse("not-json", owner, false, now, zone) is ArrivalEventParseResult.Rejected)
        assertTrue(ArrivalEventContract.parse(eventJson(version = "ARRIVAL-EVENT.2"), owner, false, now, zone) is ArrivalEventParseResult.Rejected)
        assertTrue(ArrivalEventContract.parse(eventJson().replace("{", "{\"confirmed\":true,"), owner, false, now, zone) is ArrivalEventParseResult.Rejected)
        owner.current = false
        assertTrue(ArrivalEventContract.parse(eventJson(), owner, false, now, zone) is ArrivalEventParseResult.Rejected)
    }

    @Test fun arrivalEventContractEnforcesMidnightAndTimezoneSwitchBoundaries() {
        val owner = Owner("tz-owner")
        val shanghai = ZoneId.of("Asia/Shanghai")
        val utc = ZoneId.of("UTC")
        val raw = eventJson(
            observedAt = "2026-12-23T01:00:00+08:00",
            expiresAt = "2026-12-24T04:00:00+08:00",
        )
        // 23:59:59.999+08:00 is active and capped to local midnight 2026-12-24T00:00:00+08:00.
        val justBeforeMidnight = Instant.parse("2026-12-23T15:59:59.999Z")
        val beforeResult = ArrivalEventContract.parse(raw, owner, false, justBeforeMidnight, shanghai) as ArrivalEventParseResult.Trusted
        assertEquals(midnight, beforeResult.validUntil)

        // Exact midnight expires immediately.
        val atMidnight = Instant.parse("2026-12-23T16:00:00Z")
        assertTrue(ArrivalEventContract.parse(raw, owner, false, atMidnight, shanghai) is ArrivalEventParseResult.Expired)

        // Switching timezone to UTC shifts observedAt (2026-12-22T17:00Z) onto prior day -> rejected!
        assertTrue(ArrivalEventContract.parse(raw, owner, false, justBeforeMidnight, utc) is ArrivalEventParseResult.Expired)

        // Pre-midnight observation (2026-12-22T23:59:59+08:00) cannot promote on 2026-12-23.
        val preTrip = eventJson(
            observedAt = "2026-12-22T23:59:59+08:00",
            expiresAt = "2026-12-23T12:00:00+08:00",
        )
        assertTrue(ArrivalEventContract.parse(preTrip, owner, false, now, shanghai) is ArrivalEventParseResult.Expired)

        // DST boundary check (spring-forward day 2026-03-08 in America/New_York: 23-hour local day).
        val ny = ZoneId.of("America/New_York")
        val dstRaw = eventJson(
            arrivalDay = "2026-03-08",
            observedAt = "2026-03-08T01:30:00-05:00",
            expiresAt = "2026-03-09T06:00:00-04:00",
        )
        val dstActive = ArrivalEventContract.parse(dstRaw, owner, false, Instant.parse("2026-03-08T12:00:00Z"), ny) as ArrivalEventParseResult.Trusted
        assertEquals(Instant.parse("2026-03-09T04:00:00Z"), dstActive.validUntil)
        assertTrue(ArrivalEventContract.parse(dstRaw, owner, false, Instant.parse("2026-03-09T04:00:00Z"), ny) is ArrivalEventParseResult.Expired)
    }
}
