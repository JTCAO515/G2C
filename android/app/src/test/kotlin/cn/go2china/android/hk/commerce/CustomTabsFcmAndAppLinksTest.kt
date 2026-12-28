package cn.go2china.android.hk.commerce

import cn.go2china.android.hk.links.AppLinkDestination
import cn.go2china.android.hk.links.AppLinkRouter
import cn.go2china.android.hk.push.G2CPushMessageRouter
import cn.go2china.android.hk.push.PushDispatchDecision
import cn.go2china.android.hk.push.UnconfiguredFcmBridge
import com.google.gson.JsonParser
import org.junit.Assert.*
import org.junit.Test
import java.time.Instant

class CustomTabsFcmAndAppLinksTest {
    @Test
    fun customTabsL1DefaultsFailClosedAndEnforces10OfficialExclusiveZeroCommission() {
        // Fail-closed default: zero tracking parameters added.
        val defaultRes = CustomTabsL1Router.resolve(
            partnerId = "klook",
            destinationUrl = "https://www.klook.com/activity/123/",
        ) as L1LinkResolution.OpenCustomTab
        assertFalse(defaultRes.affiliateActive)
        assertFalse(defaultRes.officialOnly)
        assertEquals("https://www.klook.com/activity/123/", defaultRes.url)

        // Explicitly enabled with partner ID + secret -> anonymous zero-PII HMAC sub_id.
        val enabledConfig = L1AttributionConfig(
            affiliateEnabled = true,
            partnerIds = mapOf("klook" to "g2c-aid-99"),
            subIdSecret = "test-only-hmac-secret",
        )
        val attributed = CustomTabsL1Router.resolve(
            partnerId = "klook",
            destinationUrl = "https://www.klook.com/activity/123/",
            opaqueSessionBucket = "bucket-2026w52-anon",
            config = enabledConfig,
        ) as L1LinkResolution.OpenCustomTab
        assertTrue(attributed.affiliateActive)
        assertTrue(attributed.url.contains("aid=g2c-aid-99"))
        assertTrue(attributed.url.contains("sub_id="))

        // Rejects raw PII in session bucket.
        assertThrows(IllegalArgumentException::class.java) {
            CustomTabsL1Router.anonymousSubId("alice@example.com", "klook", "secret")
        }

        // Unsafe / non-HTTPS / unallowlisted hosts strictly blocked!
        assertTrue(CustomTabsL1Router.resolve("klook", "http://www.klook.com/") is L1LinkResolution.Blocked)
        assertTrue(CustomTabsL1Router.resolve("klook", "https://evil.example.com/") is L1LinkResolution.Blocked)
        assertTrue(CustomTabsL1Router.resolve("klook", "https://user:pass@www.klook.com/") is L1LinkResolution.Blocked)
        assertTrue(CustomTabsL1Router.resolve("unknown_partner", "https://www.klook.com/") is L1LinkResolution.Blocked)

        // All 10 official-exclusive attractions MUST return officialOnly=true, affiliateActive=false even when enabled!
        assertEquals(10, CustomTabsL1Router.OFFICIAL_EXCLUSIVE_VENUES.size)
        for (rule in CustomTabsL1Router.OFFICIAL_EXCLUSIVE_VENUES) {
            val res = CustomTabsL1Router.resolve(
                partnerId = "klook",
                destinationUrl = "https://www.klook.com/activity/forbidden/",
                venueId = rule.venueId,
                config = enabledConfig,
            ) as L1LinkResolution.OpenCustomTab
            assertTrue("Expected officialOnly=true for ${rule.venueId}", res.officialOnly)
            assertFalse("Expected affiliateActive=false for ${rule.venueId}", res.affiliateActive)
            assertEquals(rule.officialUrl, res.url)
        }
    }

    @Test
    fun fcmPushSkeletonOperatesSafelyWithoutFirebaseSecretsAndBlocksPiiAndCrossAccount() {
        assertFalse(UnconfiguredFcmBridge.isConfigured)
        assertFalse(UnconfiguredFcmBridge.registerDeviceToken("scope-a", "dummy-token"))

        val now = Instant.parse("2026-12-28T10:00:00Z")
        val scopeDigest = "a".repeat(64)

        val valid = G2CPushMessageRouter.route(
            data = mapOf(
                "message_id" to "msg-1",
                "topic" to "ticket_release",
                "title" to "Palace Museum tickets open soon",
                "body" to "Official booking opens at 20:00 Beijing time.",
                "scope_sha256" to scopeDigest,
                "expires_at" to "2026-12-28T12:00:00Z",
                "deep_link" to "https://go2china.space/tickets/palace-museum",
            ),
            activeScopeDigest = scopeDigest,
            now = now,
        )
        assertTrue(valid is PushDispatchDecision.ShowNotification)
        val shown = (valid as PushDispatchDecision.ShowNotification).message
        assertEquals(AppLinkDestination.OfficialTicketGuide("palace-museum"), shown.deepLink)

        // Cross-account scope mismatch dropped fail-closed.
        val crossAccount = G2CPushMessageRouter.route(
            data = mapOf(
                "message_id" to "msg-2",
                "topic" to "trip_reminder",
                "title" to "Reminder",
                "body" to "Check your schedule",
                "scope_sha256" to "b".repeat(64),
            ),
            activeScopeDigest = scopeDigest,
            now = now,
        )
        assertEquals(PushDispatchDecision.Dropped("account_scope_mismatch"), crossAccount)

        // PII in push notification body is strictly dropped!
        val piiLeak = G2CPushMessageRouter.route(
            data = mapOf(
                "message_id" to "msg-3",
                "topic" to "trip_reminder",
                "title" to "Hotel check-in",
                "body" to "Room 1208 passport EA1234567 confirmed",
            ),
            activeScopeDigest = scopeDigest,
            now = now,
        )
        assertEquals(PushDispatchDecision.Dropped("pii_detected_in_push"), piiLeak)

        // Expired push dropped.
        val expired = G2CPushMessageRouter.route(
            data = mapOf(
                "message_id" to "msg-4",
                "topic" to "trip_reminder",
                "title" to "Old alert",
                "body" to "Already passed",
                "expires_at" to "2026-12-28T09:00:00Z",
            ),
            activeScopeDigest = scopeDigest,
            now = now,
        )
        assertEquals(PushDispatchDecision.Dropped("expired"), expired)

        // Silent sync routes without notification banner.
        val silent = G2CPushMessageRouter.route(
            data = mapOf("message_id" to "msg-5", "topic" to "silent_sync"),
            activeScopeDigest = scopeDigest,
            now = now,
        )
        assertTrue(silent is PushDispatchDecision.SilentRefresh)
    }

    @Test
    fun buildConfigCommerceSwitchesDefaultFailClosed() {
        assertFalse(cn.go2china.android.BuildConfig.G2C_COMMERCE_ESIM_ENABLED)
        assertFalse(cn.go2china.android.BuildConfig.G2C_COMMERCE_L1_AFFILIATE_ENABLED)
        assertTrue(cn.go2china.android.BuildConfig.G2C_API_HOST.endsWith(".go2china.space"))
    }

    @Test
    fun androidAppLinksMatchGoldenVectorsAndRejectUnsafeUrls() {
        val alignment = JsonParser.parseString(
            javaClass.getResourceAsStream("/contracts/ui/android-mvp-golden-alignment.v1.json")!!.use { it.readBytes().decodeToString() },
        ).asJsonObject
        val links = alignment.getAsJsonObject("android_app_links")

        for (valid in links.getAsJsonArray("valid_urls")) {
            assertNotNull("Expected valid App Link: ${valid.asString}", AppLinkRouter.parse(valid.asString))
        }
        for (rejected in links.getAsJsonArray("rejected_urls")) {
            assertNull("Expected App Link rejection: ${rejected.asString}", AppLinkRouter.parse(rejected.asString))
        }

        assertEquals(
            AppLinkDestination.SharedTrip("beijing-5d-abc123"),
            AppLinkRouter.parse("https://go2china.space/t/beijing-5d-abc123"),
        )
        assertEquals(
            AppLinkDestination.PlanHandoff("CN_110000"),
            AppLinkRouter.parse("https://www.go2china.space/plan?city=CN_110000"),
        )
        assertEquals(
            AppLinkDestination.WalletHandoff("esim", "ord_1001"),
            AppLinkRouter.parse("https://go2china.space/wallet/esim/ord_1001"),
        )
    }
}
