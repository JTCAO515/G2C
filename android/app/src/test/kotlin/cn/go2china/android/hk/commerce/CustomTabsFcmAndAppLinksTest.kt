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

        // Rejects raw PII & non-opaque strings in session bucket.
        assertThrows(IllegalArgumentException::class.java) {
            CustomTabsL1Router.anonymousSubId("alice@example.com", "klook", "secret")
        }
        assertThrows(IllegalArgumentException::class.java) {
            CustomTabsL1Router.anonymousSubId("EA1234567", "klook", "secret")
        }
        assertThrows(IllegalArgumentException::class.java) {
            CustomTabsL1Router.anonymousSubId("13800138000", "klook", "secret")
        }
        assertThrows(IllegalArgumentException::class.java) {
            CustomTabsL1Router.anonymousSubId("has spaces", "klook", "secret")
        }
        assertEquals(
            L1LinkResolution.Blocked("invalid_session_bucket"),
            CustomTabsL1Router.resolve(
                partnerId = "klook",
                destinationUrl = "https://www.klook.com/activity/123/",
                opaqueSessionBucket = "EA1234567",
                config = enabledConfig,
            ),
        )

        // Fail-closed & active stripping: pre-existing affiliate params stripped case-insensitively regardless of flag!
        val strippedWhenOff = CustomTabsL1Router.resolve(
            partnerId = "klook",
            destinationUrl = "https://www.klook.com/activity/123/?AID=evil&Sub_Id=leaked&Allianceid=bad&SID=old&city=beijing",
        ) as L1LinkResolution.OpenCustomTab
        assertFalse(strippedWhenOff.affiliateActive)
        assertEquals("https://www.klook.com/activity/123/?city=beijing", strippedWhenOff.url)

        val strippedWhenOn = CustomTabsL1Router.resolve(
            partnerId = "klook",
            destinationUrl = "https://www.klook.com/activity/123/?AID=evil&SUB_ID=leaked&city=beijing",
            opaqueSessionBucket = "bucket-2026w52-anon",
            config = enabledConfig,
        ) as L1LinkResolution.OpenCustomTab
        assertTrue(strippedWhenOn.affiliateActive)
        assertFalse(strippedWhenOn.url.contains("evil"))
        assertFalse(strippedWhenOn.url.contains("leaked"))
        assertTrue(strippedWhenOn.url.contains("city=beijing"))
        assertTrue(strippedWhenOn.url.contains("aid=g2c-aid-99"))

        // Unsafe / non-HTTPS / non-443 port / unallowlisted hosts / excessive encoding strictly blocked!
        assertTrue(CustomTabsL1Router.resolve("klook", "http://www.klook.com/") is L1LinkResolution.Blocked)
        assertTrue(CustomTabsL1Router.resolve("klook", "https://www.klook.com:8443/activity/123") is L1LinkResolution.Blocked)
        assertTrue(CustomTabsL1Router.resolve("klook", "https://evil.example.com/") is L1LinkResolution.Blocked)
        assertTrue(CustomTabsL1Router.resolve("klook", "https://user:pass@www.klook.com/") is L1LinkResolution.Blocked)
        assertTrue(CustomTabsL1Router.resolve("unknown_partner", "https://www.klook.com/") is L1LinkResolution.Blocked)
        assertTrue(
            CustomTabsL1Router.resolve(
                "klook",
                "https://www.klook.com/activity/%2525252525252525252520test",
            ) is L1LinkResolution.Blocked,
        )
        assertTrue(CustomTabsL1Router.resolve("klook", "https://www.klook.com:443/activity/123") is L1LinkResolution.OpenCustomTab)

        // All 30 official-exclusive attractions MUST return officialOnly=true, affiliateActive=false via venueId OR placeRef!
        assertEquals(30, CustomTabsL1Router.OFFICIAL_EXCLUSIVE_VENUES.size)
        for (rule in CustomTabsL1Router.OFFICIAL_EXCLUSIVE_VENUES) {
            val resById = CustomTabsL1Router.resolve(
                partnerId = "klook",
                destinationUrl = "https://www.klook.com/activity/999/",
                venueId = rule.venueId,
                config = enabledConfig,
            ) as L1LinkResolution.OpenCustomTab
            assertTrue("Expected officialOnly=true for ${rule.venueId}", resById.officialOnly)
            assertFalse("Expected affiliateActive=false for ${rule.venueId}", resById.affiliateActive)
            assertEquals(rule.officialUrl, resById.url)

            val resByPlaceRef = CustomTabsL1Router.resolve(
                partnerId = "klook",
                destinationUrl = "https://www.klook.com/activity/999/",
                targetRef = cn.go2china.android.hk.lio.v4.AnswerBlockV2Identity.placeRef(rule.placeId),
                config = enabledConfig,
            ) as L1LinkResolution.OpenCustomTab
            assertTrue("Expected officialOnly=true via placeRef for ${rule.placeId}", resByPlaceRef.officialOnly)
            assertFalse(resByPlaceRef.affiliateActive)
            assertEquals(rule.officialUrl, resByPlaceRef.url)
        }

        // R11 URL-inspection & 8-language alias parity across all 30 venues (including diacritics, encoded aliases & curly quotes)!
        val urlBypassAttempts = listOf(
            "https://www.klook.com/activity/palace_museum-tickets/" to "https://ticket.dpm.org.cn/",
            "https://www.klook.com/activity/forbiddencity-tour/" to "https://ticket.dpm.org.cn/",
            "https://www.klook.com/activity/palacemuseum/" to "https://ticket.dpm.org.cn/",
            "https://www.klook.com/search?q=%25E6%2595%2585%25E5%25AE%25AB" to "https://ticket.dpm.org.cn/",
            "https://www.klook.com/redirect?url=https%3A%2F%2Fticket.dpm.org.cn%2F" to "https://ticket.dpm.org.cn/",
            "https://www.klook.com/activity/tian%E2%80%99anmen-rostrum/" to "https://www.tiananmenchenglou.com/",
            "https://www.klook.com/activity/chairman-mao-mausoleum/" to "https://cpc.people.com.cn/GB/143527/143528/index.html",
            "https://www.klook.com/activity/%E7%A2%91%E6%9E%97/" to "https://www.beilin-museum.com/",
            "https://www.klook.com/activity/sanxingdui-museum-tickets/" to "https://www.sxd.cn/SocialEducation?type=203",
            "https://www.klook.com/activity/mogao-caves-dunhuang/" to "https://www.mgk.org.cn/",
            "https://www.klook.com/activity/potala-palace-lhasa/" to "https://www.xizang.gov.cn/zwgk/xxfb/gsgg_428/201902/t20190223_61151.html",
            "https://www.klook.com/activity/gulangyu-ferry-ticket/" to "https://www.xmferry.com/wybm/wshlk/wlgpp/index.htm",
            "https://www.klook.com/activity/three-gorges-museum/" to "https://www.3gmuseum.cn/",
        )
        for ((attemptUrl, expectedOfficialUrl) in urlBypassAttempts) {
            val res = CustomTabsL1Router.resolve(
                partnerId = "klook",
                destinationUrl = attemptUrl,
                config = enabledConfig,
            ) as L1LinkResolution.OpenCustomTab
            assertTrue("Expected officialOnly=true for URL bypass $attemptUrl", res.officialOnly)
            assertFalse("Expected affiliateActive=false for URL bypass $attemptUrl", res.affiliateActive)
            assertEquals("Expected official URL for $attemptUrl", expectedOfficialUrl, res.url)
        }

        // 8-language diacritic / non-Latin alias & zero-width format-char bypass checks across official-exclusive venues.
        for ((alias, expectedVenueId) in listOf(
            "Cité Interdite" to "beijing.palace-museum",
            "Verbotene Stadt" to "beijing.palace-museum",
            "Запретный город" to "beijing.palace-museum",
            "자금성" to "beijing.palace-museum",
            "故\u200B宫" to "beijing.palace-museum",
            "Palace\u200BMuseum" to "beijing.palace-museum",
            "Palace\u00ADMuseum" to "beijing.palace-museum",
            "三\uFEFF星堆" to "deyang.sanxingdui-museum",
            "Musée de Sanxingdui" to "deyang.sanxingdui-museum",
            "삼성퇴박물관" to "deyang.sanxingdui-museum",
            "Grottes de Mogao" to "dunhuang.mogao-caves",
            "ポタラ宮" to "lhasa.potala-palace",
            "Drei-Schluchten-Museum" to "chongqing.three-gorges-museum",
            "Lamatempel" to "beijing.lama-temple",
            "XMU" to "xiamen.xiamen-university",
            "X\u200BMU" to "xiamen.xiamen-university",
            "厦大" to "xiamen.xiamen-university",
            "南博" to "nanjing.nanjing-museum",
            "湖南博物院" to "changsha.hunan-museum",
            "河南博物院" to "zhengzhou.henan-museum",
            "湘博" to "changsha.hunan-museum",
            "豫博" to "zhengzhou.henan-museum",
            "鄂博" to "wuhan.hubei-provincial-museum",
            "粤博" to "guangzhou.guangdong-museum",
            "国博" to "beijing.national-museum",
            "成博" to "chengdu.museum",
            "雍和宫" to "beijing.lama-temple",
        )) {
            val matched = CustomTabsL1Router.matchOfficialExclusive(venueName = alias)
            assertEquals("Expected exact venueId match for '$alias'", expectedVenueId, matched?.venueId)
        }

        // Exact-keyword URL segment/query matching catches short-word URLs without false-positiving on distinct venues!
        assertEquals(
            "xiamen.xiamen-university",
            CustomTabsL1Router.matchOfficialExclusive(destinationUrl = "https://www.klook.com/search?q=XMU")?.venueId,
        )
        assertEquals(
            "suzhou.suzhou-museum-main",
            CustomTabsL1Router.matchOfficialExclusive(destinationUrl = "https://www.klook.com/activity/suzhou-museum/")?.venueId,
        )
        assertNull(
            CustomTabsL1Router.matchOfficialExclusive(destinationUrl = "https://www.klook.com/activity/suzhou-museum-west/"),
        )
        assertNull(
            CustomTabsL1Router.matchOfficialExclusive(destinationUrl = "https://www.klook.com/activity/nanjing-museum-of-paleontology/"),
        )

        // Partner-eligible & distinct non-official venues MUST NEVER falsely trigger officialOnly!
        for (nonOfficialVenue in listOf(
            "Shanghai Museum (People's Square)",
            "Terracotta Warriors",
            "Summer Palace",
            "Mutianyu Great Wall",
            "Chengdu Panda Base",
            "Suzhou Museum, West Branch",
            "Nanjing Museum of Paleontology",
            "Guangdong Museum of Art",
            "Guangdong Museum of Art (Bai'etan)",
            "良渚博物院",
            "京兆尹（雍和宫店）",
        )) {
            assertNull(
                "Non-official venue '$nonOfficialVenue' must not falsely trigger officialOnly",
                CustomTabsL1Router.matchOfficialExclusive(venueName = nonOfficialVenue),
            )
        }

        // SSOT parity check against knowledge/attractions/booking-rules.v1.json and 335-place LioPlaces.v1.json.
        val appDir = listOf(java.io.File("."), java.io.File("app"), java.io.File("android/app"))
            .firstOrNull { java.io.File(it, "build.gradle.kts").isFile }
        if (appDir != null) {
            val ssotFile = java.io.File(appDir, "../../knowledge/attractions/booking-rules.v1.json")
            if (ssotFile.isFile) {
                val rulesArr = JsonParser.parseString(ssotFile.readText(Charsets.UTF_8)).asJsonObject.getAsJsonArray("rules")
                var officialCount = 0
                for (el in rulesArr) {
                    val obj = el.asJsonObject
                    val vid = obj.get("id").asString
                    val nameObj = obj.getAsJsonObject("name")
                    val zh = nameObj.get("zh").asString
                    val en = nameObj.get("en").asString
                    val aliases = obj.getAsJsonArray("aliases")?.map { it.asString }.orEmpty()
                    val isOfficial = obj.get("official_only")?.asBoolean == true || obj.get("partner_links")?.asBoolean == false
                    if (isOfficial) {
                        officialCount++
                        assertEquals("SSOT zh mismatch for $vid", vid, CustomTabsL1Router.matchOfficialExclusive(venueName = zh)?.venueId)
                        assertEquals("SSOT en mismatch for $vid", vid, CustomTabsL1Router.matchOfficialExclusive(venueName = en)?.venueId)
                        for (alias in aliases) {
                            assertEquals("SSOT alias '$alias' mismatch for $vid", vid, CustomTabsL1Router.matchOfficialExclusive(venueName = alias)?.venueId)
                        }
                        val officialUrl = obj.getAsJsonObject("official_channel")?.get("url")?.asString
                        if (!officialUrl.isNullOrBlank()) {
                            assertEquals("SSOT official_channel.url mismatch for $vid", vid, CustomTabsL1Router.matchOfficialExclusive(destinationUrl = officialUrl)?.venueId)
                        }
                    } else {
                        assertNull("Partner venue $vid zh falsely matched", CustomTabsL1Router.matchOfficialExclusive(venueName = zh))
                        assertNull("Partner venue $vid en falsely matched", CustomTabsL1Router.matchOfficialExclusive(venueName = en))
                        for (alias in aliases) {
                            assertNull("Partner venue $vid alias '$alias' falsely matched", CustomTabsL1Router.matchOfficialExclusive(venueName = alias))
                        }
                    }
                }
                assertEquals(30, officialCount)
            }

            val placesFile = java.io.File(appDir, "src/main/assets/tf105h/LioPlaces.v1.json")
            if (placesFile.isFile) {
                val officialPlaceIds = CustomTabsL1Router.OFFICIAL_EXCLUSIVE_VENUES.map { it.placeId }.toSet()
                val placesEl = JsonParser.parseString(placesFile.readText(Charsets.UTF_8))
                val placesArr = if (placesEl.isJsonObject) placesEl.asJsonObject.getAsJsonArray("places") else placesEl.asJsonArray
                for (el in placesArr) {
                    val p = el.asJsonObject
                    val pid = p.get("id").asString
                    if (pid in officialPlaceIds) continue
                    val pzh = p.get("name_zh")?.takeIf { it.isJsonPrimitive }?.asString.orEmpty()
                    val pen = p.get("name_en")?.takeIf { it.isJsonPrimitive }?.asString.orEmpty()
                    assertNull("Non-official place $pid ($pzh) falsely matched", CustomTabsL1Router.matchOfficialExclusive(venueName = pzh))
                    assertNull("Non-official place $pid ($pen) falsely matched", CustomTabsL1Router.matchOfficialExclusive(venueName = pen))
                }
            }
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

        // Account-scoped topics MUST carry scope_sha256 and match activeScopeDigest!
        for (scopedTopic in listOf("trip_reminder", "payment_receipt", "journey_update", "silent_sync")) {
            val missingScope = G2CPushMessageRouter.route(
                data = mapOf(
                    "message_id" to "msg-missing-$scopedTopic",
                    "topic" to scopedTopic,
                    "title" to "Reminder",
                    "body" to "Check your schedule",
                ),
                activeScopeDigest = scopeDigest,
                now = now,
            )
            assertEquals(
                "Topic $scopedTopic must require scope_sha256",
                PushDispatchDecision.Dropped("missing_scope_digest"),
                missingScope,
            )
            val nullActiveScope = G2CPushMessageRouter.route(
                data = mapOf(
                    "message_id" to "msg-nullactive-$scopedTopic",
                    "topic" to scopedTopic,
                    "title" to "Reminder",
                    "body" to "Check your schedule",
                    "scope_sha256" to scopeDigest,
                ),
                activeScopeDigest = null,
                now = now,
            )
            assertEquals(
                "Topic $scopedTopic must reject null activeScopeDigest",
                PushDispatchDecision.Dropped("account_scope_mismatch"),
                nullActiveScope,
            )
        }

        // Timezone offset (+08:00) parsing in expires_at works cleanly (10:00Z == 18:00+08:00).
        val validOffset = G2CPushMessageRouter.route(
            data = mapOf(
                "message_id" to "msg-offset-ok",
                "topic" to "trip_reminder",
                "title" to "Departure soon",
                "body" to "Head to Beijing South Station.",
                "scope_sha256" to scopeDigest,
                "expires_at" to "2026-12-28T20:00:00+08:00",
            ),
            activeScopeDigest = scopeDigest,
            now = now,
        )
        assertTrue(validOffset is PushDispatchDecision.ShowNotification)

        val expiredOffset = G2CPushMessageRouter.route(
            data = mapOf(
                "message_id" to "msg-offset-exp",
                "topic" to "trip_reminder",
                "title" to "Old alert",
                "body" to "Head to station.",
                "scope_sha256" to scopeDigest,
                "expires_at" to "2026-12-28T17:00:00+08:00",
            ),
            activeScopeDigest = scopeDigest,
            now = now,
        )
        assertEquals(PushDispatchDecision.Dropped("expired"), expiredOffset)

        // PII in push notification body is strictly dropped!
        val piiLeak = G2CPushMessageRouter.route(
            data = mapOf(
                "message_id" to "msg-3",
                "topic" to "trip_reminder",
                "title" to "Hotel check-in",
                "body" to "Room 1208 passport EA1234567 confirmed",
                "scope_sha256" to scopeDigest,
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
                "scope_sha256" to scopeDigest,
                "expires_at" to "2026-12-28T09:00:00Z",
            ),
            activeScopeDigest = scopeDigest,
            now = now,
        )
        assertEquals(PushDispatchDecision.Dropped("expired"), expired)

        // Silent sync routes without notification banner when scope matches.
        val silent = G2CPushMessageRouter.route(
            data = mapOf("message_id" to "msg-5", "topic" to "silent_sync", "scope_sha256" to scopeDigest),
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
        if (!cn.go2china.android.BuildConfig.DEBUG) {
            assertEquals("api.go2china.space", cn.go2china.android.BuildConfig.G2C_API_HOST)
        }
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
        assertEquals(
            AppLinkDestination.ChinaReadyStart,
            AppLinkRouter.parse("https://go2china.space:443/start"),
        )
        assertEquals(
            AppLinkDestination.ChinaSim,
            AppLinkRouter.parse("https://go2china.space/sim"),
        )

        // P1-3 & Phase 2 hardening: dangerous schemes, non-443 ports, fragments, non-ASCII/BiDi, unallowlisted queries & PII rejected!
        for (dangerous in listOf(
            "javascript:alert(1)",
            "intent://go2china.space/start#Intent;scheme=https;end",
            "file:///etc/passwd",
            "content://space.go2china.app.share/secret",
            "data:text/html,<script>alert(1)</script>",
            "tel:110",
            "mailto:alice@example.com",
            "https://go2china.space/start#passport=EA1234567",
            "https://go2china.space/sim#section",
            "https://go2china.space/start\u202E",
            "https://go2china.space/t/beijing\u0000",
            "https://go2china.space:8443/start",
            "https://go2china.space/t/beijing-5d?foo=bar",
            "https://go2china.space/plan?city=CN_110000&utm_source=evil",
            "https://go2china.space/plan?city=EA1234567",
            "https://go2china.space/t/Room%201208",
            "https://go2china.space/t/13800138000",
            "https://go2china.space/start?%65mail=alice%40example.com",
        )) {
            assertNull("Expected strict AppLink rejection for: $dangerous", AppLinkRouter.parse(dangerous))
        }
    }
}
