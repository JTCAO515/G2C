package cn.go2china.android.hk.tools

import cn.go2china.android.hk.core.*
import cn.go2china.android.shell.AppNavigation
import com.google.gson.JsonParser
import kotlinx.coroutines.runBlocking
import org.junit.Assert.*
import org.junit.Test
import java.io.File
import java.net.URI
import java.time.LocalDate

class Toolkit105Test {
    private fun resource(name: String) = File("src/main/assets/tf105d/$name.json").bufferedReader().use {
        JsonParser.parseReader(it)
    }

    @Test fun allPublishedMetroMapsResolveEveryEdgeWithoutCoordinates() {
        val cities = resource("cities").asJsonArray
        assertEquals(41, cities.size())
        var count = 0
        for (city in cities) {
            val key = city.asJsonArray[0].asString
            val raw = resource("metro/$key").asJsonObject
            assertTrue(raw.field("stations").asJsonArray.none { it.asJsonObject.has("geo") })
            val map = Network(raw, false)
            assertEquals(key, map.city)
            assertTrue(map.width > 0 && map.height > 0)
            count += map.stops.size
            for (leg in map.legs) {
                assertTrue(leg.from in map.stops && leg.to in map.stops)
                assertTrue(leg.line in map.at(leg.to))
                assertTrue(leg.line in map.at(leg.from))
                assertTrue(leg.line.color.matches(Regex("#[A-Fa-f0-9]{6}")))
            }
            assertTrue(map.stops.values.all { it.x.isFinite() && it.y.isFinite() })
        }
        assertEquals(6564, count)
    }

    @Test fun routeIncludesLoopClosureAndSupportsBilingualSearch() {
        val map = Network(resource("metro/beijing").asJsonObject, true)
        val loop = map.lines.first { it.segments.singleOrNull()?.let { s -> s.first() == s.last() } == true }
        val stops = loop.segments.single()
        val start = stops.first()
        val end = stops[stops.lastIndex - 1]
        assertEquals(1, map.route(start, end)!!.size)
        assertEquals(1, map.route(end, start)!!.size)
        assertNull(map.route(start, "xx999"))
        val origin = map.stops.getValue(start)
        assertTrue(origin in map.find(origin.zh, loop))
        assertTrue(origin in map.find(origin.en.lowercase(), null))
        assertTrue(map.find("天安门", null).isNotEmpty())
    }

    @Test fun offlineGuidesAndExpiry() {
        val rules = resource("sights").asJsonObject
        val reviewDays = rules.int("review_days", 1..90).toLong()
        assertEquals(30L, reviewDays)
        val sights = rules.rows("rules", 64)
        assertEquals(15, sights.size)
        for (rule in sights) {
            val checked = LocalDate.parse(rule.text("checked_on"))
            assertTrue(freshRule(checked, checked.plusDays(reviewDays - 1), reviewDays))
            assertFalse(freshRule(checked, checked.plusDays(reviewDays), reviewDays))
            assertFalse(freshRule(checked, checked.minusDays(1), reviewDays))
            assertNull(
                releasePreview(
                    checked,
                    checked.plusDays(reviewDays + 5),
                    7L,
                    java.time.LocalTime.of(20, 0),
                    checked.plusDays(reviewDays).atTime(9, 0),
                    reviewDays,
                )
            )
            val link = URI(rule.block("official_channel").text("url"))
            assertTrue(link.scheme == "https" && link.host != null && link.rawUserInfo == null && link.port == -1)
            for (lang in listOf("zh", "en")) {
                assertTrue(rule.block("name").text(lang).isNotBlank())
                assertTrue(rule.block("limits").field(lang).isJsonArray)
                assertTrue(rule.block("notes").field(lang).isJsonArray)
            }
        }
        val panda = sights.single { it.text("id") == "chengdu.panda-base" }
        assertEquals("2026-12-26", panda.text("checked_on"))
        val pandaLimitsEn = panda.block("limits").field("en").asJsonArray.map { it.asString }
        assertTrue(pandaLimitsEn.any { it.contains("80,000") })
        assertTrue(pandaLimitsEn.none { it.contains("85,000") })
        val hubs = resource("hubs").asJsonObject
        hubs.expect("status", "approved")
        assertEquals(45, hubs.rows("places", 64).size)
        assertEquals(178, resource("embassies").asJsonObject.field("embassies").asJsonArray.size())
        val cards = resource("phrases").asJsonArray
        assertEquals(29, cards.size())
        assertEquals(4, cards.count { it.asJsonArray[0].asString.startsWith("help-") })
    }

    @Test fun replacingOrRemovingAnImageInvalidatesInFlightDecode() {
        val slot = Selection()
        val slow = slot.replace()
        val latest = slot.replace()
        assertFalse(slot.accepts(slow))
        assertTrue(slot.accepts(latest))
        slot.replace()
        assertFalse(slot.accepts(latest))
        for (dimension in listOf(2048, 2049, 4097, 16384)) {
            val sample = photoSample(dimension, 1200)
            assertTrue((dimension + sample - 1) / sample <= 2048)
        }
        assertThrows(IllegalArgumentException::class.java) { photoSample(0, 1200) }
        assertThrows(IllegalArgumentException::class.java) { photoSample(1200, 16385) }
    }

    @Test fun shopBarcodeNeedsValidParityAndCheckDigit() {
        // Standard EAN-13 example 4006381333931, rendered as alternating dark/light modules.
        val bits = "101" + "0001101" + "0100111" + "0101111" + "0111101" + "0001001" + "0110011" +
            "01010" + "1000010".repeat(3) + "1110100" + "1000010" + "1100110" + "101"
        fun row(text: String) = ("0".repeat(12) + text + "0".repeat(12)).flatMap {
            List(3) { _ -> if (it == '1') 10 else 239 }
        }.toIntArray()
        assertEquals("4006381333931", ShopBarcode.readRow(row(bits)))
        assertEquals("4006381333931", ShopBarcode.readRow(row(bits.reversed())))
        assertNull(ShopBarcode.readRow(row(bits.dropLast(10) + "1110010101")))
        assertNull(ShopBarcode.readRow(IntArray(1024)))
    }

    @Test fun noEstimatedMenuSubtotalForWeightsOrUnknowns() {
        assertEquals("12.50", Dish("菜", "¥12.50/份").unitPrice!!.toPlainString())
        for (text in listOf(null, "18/斤", "18/位", "18/两", "free", "0.0003")) {
            assertNull(Dish("菜", text).unitPrice)
        }
    }

    @Test fun aiPermissionAppliesBeforeDispatchAndNeverChangesUserChoice() {
        val client = object : HkClient {
            override val scope = "synthetic"
            override fun isCurrent() = true
            override fun execute(request: HkRequest): HkResponse = error("Unauthorized dispatch")
        }
        val nav = AppNavigation { error("No automatic navigation") }
        val kit = Toolkit(client, "en", nav)
        assertTrue(kit.allowed(Tool.Currency))
        for (tool in listOf(Tool.Translate, Tool.Speech, Tool.Image, Tool.Layout, Tool.Speak, Tool.Menu, Tool.Roadbook,
            Tool.Hotel, Tool.Metro, Tool.TaxiSearch)) assertFalse(kit.allowed(tool))
        val result = runBlocking { kit.perform(Tool.Translate, mapOf(Field.Source to "en", Field.Words to "Hello"), null) }
        assertEquals("ai_disabled", result.error)
        assertFalse(nav.canSendToLio)
        assertTrue(Toolkit(client, "zh", nav).allowed(Tool.Metro))
    }

    @Test fun translationBlankInputTrainNumberAndTravelStatusDistinction() {
        assertTrue(isBlankToolInput(Tool.Translate, mapOf(Field.Words to "")))
        assertTrue(isBlankToolInput(Tool.Translate, mapOf(Field.Words to "   \n\t ")))
        assertTrue(isBlankToolInput(Tool.Speak, mapOf(Field.Words to "  ")))
        assertFalse(isBlankToolInput(Tool.Translate, mapOf(Field.Words to "你好")))
        assertFalse(isBlankToolInput(Tool.Transport, emptyMap()))

        assertEquals("G6101", validateTrainNumber(" g6101 "))
        assertEquals("D321", validateTrainNumber("d321"))
        assertEquals("1461", validateTrainNumber("1461"))
        assertEquals("Z10", validateTrainNumber("Z10"))
        for (bad in listOf("", "  ", "AA123", "G123456", "G-12", "PEK")) {
            assertNull(bad, validateTrainNumber(bad))
        }

        // Explicitly distinguish unqueried vs empty vs unavailable vs quota vs not enabled vs ok.
        val notQueriedZh = travelStatusLabel(null, true)
        val emptyZh = travelStatusLabel("empty", true)
        val unavailableZh = travelStatusLabel("unavailable", true)
        val quotaZh = travelStatusLabel("quota_exceeded", true)
        val notEnabledZh = travelStatusLabel("not_enabled", true)
        val okZh = travelStatusLabel("ok", true)
        assertEquals(6, setOf(notQueriedZh, emptyZh, unavailableZh, quotaZh, notEnabledZh, okZh).size)
        assertTrue(notQueriedZh.contains("尚未查询"))
        assertTrue(emptyZh.contains("没有匹配"))
        assertTrue(unavailableZh.contains("不可用"))

        assertEquals("Not searched yet", travelStatusLabel(null, false))
        assertEquals("Not searched yet", travelStatusLabel("not_queried", false))
        assertEquals("No matches", travelStatusLabel("empty", false))
        assertEquals("Temporarily unavailable", travelStatusLabel("unavailable", false))
        assertEquals("Quota reached", travelStatusLabel("quota_exceeded", false))
        assertEquals("Not enabled", travelStatusLabel("not_enabled", false))
        assertEquals("Options found", travelStatusLabel("ok", false))
    }

    @Test fun sightBookingReminderSchedulingAndLimitCheck() {
        val scheduler = cn.go2china.android.hk.trips.InMemoryReminderScheduler()
        val now = java.time.Instant.parse("2026-12-23T02:00:00Z")
        val visit = LocalDate.parse("2026-12-30")
        val expires = visit.plusDays(1).atStartOfDay(cn.go2china.android.hk.trips.REMINDER_CHINA_ZONE).toInstant()
        fun item(i: Int, scope: String = "owner-a"): cn.go2china.android.hk.trips.ScheduledReminder {
            val sightId = "sight.$i"
            val id = cn.go2china.android.hk.trips.ReminderIds.forSightBooking(scope, sightId, visit)
            val link = cn.go2china.android.hk.trips.ReminderDeepLink.create(
                accountScope = scope,
                tripId = "sight-booking",
                dayIndex = 1,
                stopId = sightId,
                reminderId = cn.go2china.android.hk.trips.ReminderIds.accountHash("sight/$sightId/$visit"),
                kind = cn.go2china.android.hk.trips.Kind.booking_release,
                scheduledDay = visit,
                expiresAt = expires,
                targetType = cn.go2china.android.hk.trips.ReminderTargetType.SightBooking,
            )
            return cn.go2china.android.hk.trips.ScheduledReminder(
                id = id,
                accountScopeHash = link.accountScopeHash,
                kind = cn.go2china.android.hk.trips.Kind.booking_release,
                title = "Tickets $i",
                body = "Check release $visit",
                triggerAt = now.plusSeconds(60),
                expiresAt = expires,
                deepLink = link,
            )
        }
        val first = item(1)
        scheduler.simulatedPermission = cn.go2china.android.hk.trips.NotificationPermissionState.Denied
        assertTrue(scheduler.schedule(first, now) is cn.go2china.android.hk.trips.ScheduleOutcome.Denied)
        scheduler.simulatedPermission = cn.go2china.android.hk.trips.NotificationPermissionState.Granted
        assertTrue(scheduler.schedule(first, now) is cn.go2china.android.hk.trips.ScheduleOutcome.Scheduled)
        assertTrue(scheduler.isScheduled(first.id, "owner-a"))
        assertFalse(scheduler.isScheduled(first.id, "owner-b"))
        for (i in 2..60) assertTrue(scheduler.schedule(item(i), now) is cn.go2china.android.hk.trips.ScheduleOutcome.Scheduled)
        assertSame(cn.go2china.android.hk.trips.ScheduleOutcome.LimitReached, scheduler.schedule(item(61), now))
        assertEquals(60, scheduler.cancelAllForAccount("owner-a"))
        assertTrue(scheduler.pending("owner-a").isEmpty())
    }
}
