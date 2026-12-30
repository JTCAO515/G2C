package cn.go2china.android.hk.lio.v4

import cn.go2china.android.hk.commerce.CommerceFulfillmentChannel
import cn.go2china.android.hk.commerce.CustomTabsL1Router
import cn.go2china.android.hk.commerce.L1AttributionConfig
import cn.go2china.android.hk.commerce.L1LinkResolution
import cn.go2china.android.hk.commerce.TripPassComplianceGate
import cn.go2china.android.hk.commerce.TripPassTier
import cn.go2china.android.hk.me.OfflineArtifactCleaner
import cn.go2china.android.hk.trips.BrightFaceHelpKind
import cn.go2china.android.hk.trips.BrightFaceShowCard
import cn.go2china.android.i18n.G2CCopy
import cn.go2china.android.i18n.G2CLocale
import com.google.gson.JsonParser
import org.junit.Assert.*
import org.junit.Test
import java.io.File
import java.nio.file.Files

class LioBlocks1AndMvpComplianceTest {
    private fun appDir(): File {
        val candidates = listOf(File("."), File("app"), File("android/app"))
        return candidates.firstOrNull { File(it, "build.gradle.kts").isFile }
            ?: error("Could not locate android/app directory from ${File(".").absolutePath}")
    }

    @Test
    fun blocks1DecodesAllEightTypesAndEnforcesPrimaryCardCapAndUnknownSkipping() {
        val json = """
            {
              "version": "blocks.1",
              "blocks": [
                {"type": "future_unknown_block", "foo": "bar"},
                {
                  "type": "text",
                  "lead": "I would pick Hangzhou for you.",
                  "body": "Slow mornings by West Lake and tea hills in the afternoon.",
                  "entity_refs": [{"start": 17, "end": 26, "place_id": "pl_hz_west_lake"}]
                },
                {
                  "type": "trip_diff_card",
                  "summary": "Swap Day 2 afternoon indoors",
                  "changes": [{"op": "replace", "label": "Shanghai Museum", "day_label": "Day 2"}],
                  "status": "proposed",
                  "actions": ["preview_itinerary", "confirm_change", "discard_change"]
                },
                {
                  "type": "driver_action_card",
                  "destination_zh": "豫园",
                  "primary_action": "show_fullscreen",
                  "secondary_actions": ["play_audio"]
                },
                {
                  "type": "inline_tool_action",
                  "action": "save_to_cards",
                  "label": "Save to My Cards"
                },
                {
                  "type": "memory_toast",
                  "toast_id": "toast_r1",
                  "summary": "Remembered relaxed pace.",
                  "scope": "long_term",
                  "subject": "self",
                  "actions": ["undo", "dismiss"]
                },
                {
                  "type": "legacy_card",
                  "card": {
                    "kind": "source",
                    "title": "NIA Entry Policy",
                    "url": "https://www.nia.gov.cn/",
                    "observed_at": "2026-12-01",
                    "publisher": "NIA",
                    "published_on": "2024-12-17"
                  }
                }
              ]
            }
        """.trimIndent()

        val payload = requireNotNull(LioBlocks1Parser.parsePayload(json))
        assertEquals("blocks.1", payload.version)
        // Unknown block skipped, second primary visual card (driver_action_card) dropped, trip_diff_card coexists cleanly.
        assertEquals(
            listOf("text", "trip_diff_card", "inline_tool_action", "memory_toast", "legacy_card"),
            payload.blocks.map { it.typeName },
        )

        // Unknown protocol version returns empty blocks without throwing.
        val future = requireNotNull(LioBlocks1Parser.parsePayload("""{"version":"blocks.99","blocks":[{"type":"text","body":"hi"}]}"""))
        assertTrue(future.blocks.isEmpty())

        // lio_blocks: effect prefix parsing & 8192-byte budget.
        assertNull(LioBlocks1Parser.fromEffect("lio_show:{}"))
        val effect = LioBlocks1Parser.fromEffect("""lio_blocks:{"version":"blocks.1","blocks":[{"type":"text","body":"Hello"}]}""")
        assertEquals(1, effect?.blocks?.size)
        val oversized = "lio_blocks:" + " ".repeat(9000)
        assertNull(LioBlocks1Parser.fromEffect(oversized))

        // Driver, media_pick_card, and shop_card validate independently.
        val driver = LioBlocks1Parser.parseBlock(
            JsonParser.parseString(
                """{"type":"driver_action_card","destination_zh":"豫园","address_zh":"福佑路168号","primary_action":"show_fullscreen","secondary_actions":["play_audio","get_a_ride"]}""",
            ).asJsonObject,
        ) as LioBlocks1Block.DriverActionCard
        assertEquals("豫园", driver.destinationZh)
        val bright = requireNotNull(driver.toBrightFace())
        assertEquals(1, bright.thanksCount)
        assertTrue(bright.greetingCount <= 1)
        assertFalse(BrightFaceShowCard.containsForeignScript(bright.renderedText))

        val shop = LioBlocks1Parser.parseBlock(
            JsonParser.parseString(
                """{"type":"shop_card","mode":"price_compare","item_label":"West Lake Tea Set","price_verdict_scope":"sample_compared","spec_checks":["brand:match","qty:unknown"],"quoted_price_cny":"320","sample_min_cny":"180","sample_max_cny":"260","sample_count":12,"observed_at":"2026-12-20","actions":["compare_prices","ask_seller"]}""",
            ).asJsonObject,
        ) as LioBlocks1Block.ShopCard
        assertFalse(shop.sizeUnconfirmed)
        assertEquals("320", shop.quotedPriceCny)
    }

    @Test
    fun blocks1RejectsInventedActionsUrlsMediaTraversalForbiddenShopClaimsAndInvalidEnums() {
        val rejectedBlocks = listOf(
            """{"type":"inline_tool_action","action":"open_arbitrary_url"}""",
            """{"type":"inline_tool_action","action":"scan_tag","url":"https://evil.example"}""",
            """{"type":"driver_action_card","destination_zh":"豫园","primary_action":"show_fullscreen","media_key":"https://evil.example/img.png"}""",
            """{"type":"driver_action_card","destination_zh":"豫园","primary_action":"show_fullscreen","media_key":"../secrets/file"}""",
            """{"type":"driver_action_card","destination_zh":"豫园","primary_action":"show_fullscreen","media_key":"thumbs//yu_garden"}""",
            """{"type":"driver_action_card","destination_zh":"豫园"}""",
            """{"type":"driver_action_card","destination_zh":"豫园","primary_action":null}""",
            """{"type":"shop_card","mode":"price_compare","item_label":"Tea set","price_verdict_scope":"local_only","spec_checks":["brand:unknown"],"is_fake":true}""",
            """{"type":"shop_card","mode":"price_compare","item_label":"Fake designer bag","price_verdict_scope":"local_only","spec_checks":["brand:mismatch"]}""",
            """{"type":"shop_card","mode":"price_compare","item_label":"Tea set","price_verdict_scope":"sample_compared","spec_checks":["brand:match"],"sample_min_cny":"300","sample_max_cny":"200"}""",
            """{"type":"shop_card","mode":"similar_items","item_label":"Tea set","price_verdict_scope":"local_only","spec_checks":["brand:unknown"],"size_unconfirmed":null}""",
            """{"type":"trip_diff_card","summary":"Add Yu Garden","changes":[{"op":"add","label":"Yu Garden"}],"status":"booked"}""",
            """{"type":"trip_diff_card","summary":"Add Yu Garden","changes":[{"op":"add","label":"Yu Garden"}],"status":null}""",
            """{"type":"memory_toast","toast_id":"t1","summary":"Companion note","scope":"long_term","subject":"companion"}""",
            """{"type":"text","body":"Yu Garden","entity_refs":[{"start":0,"end":10,"place_id":"pl_sh_yu_garden"}]}""",
        )
        for raw in rejectedBlocks {
            val parsed = LioBlocks1Parser.parseBlock(JsonParser.parseString(raw).asJsonObject)
            assertNull("Expected blocks.1 rejection for: $raw", parsed)
        }
    }

    @Test
    fun blocks1OfficialExclusiveVenuesEnforceAdr0018ZeroCommission() {
        val enabledAffiliateConfig = L1AttributionConfig(
            affiliateEnabled = true,
            partnerIds = mapOf("klook" to "aid-test-99"),
            subIdSecret = "test-secret",
        )
        assertEquals(10, CustomTabsL1Router.OFFICIAL_EXCLUSIVE_VENUES.size)
        for (rule in CustomTabsL1Router.OFFICIAL_EXCLUSIVE_VENUES) {
            val pick = LioBlocks1Parser.parseBlock(
                JsonParser.parseString(
                    """{"type":"media_pick_card","subject_kind":"place","primary_id":"${rule.placeId}","title":"${rule.nameEn}","subtitle":"${rule.nameZh}","primary_reason_keys":["iconic_heritage"],"tradeoff":"Advance booking required","verified_status":"verified"}""",
                ).asJsonObject,
            ) as LioBlocks1Block.MediaPickCard
            assertTrue("Expected official-exclusive flag for ${rule.placeId}", pick.isOfficialExclusiveVenue)

            val resolved = LioBlocks1OfficialGate.resolveBookingChannel(
                partnerId = "klook",
                venueId = rule.venueId,
                destinationUrl = "https://www.klook.com/activity/999/",
                config = enabledAffiliateConfig,
            ) as L1LinkResolution.OpenCustomTab
            assertTrue("Expected officialOnly=true for ${rule.venueId}", resolved.officialOnly)
            assertFalse("Expected affiliateActive=false for ${rule.venueId}", resolved.affiliateActive)
            assertEquals(rule.officialUrl, resolved.url)
        }

        val officialSource = LioBlocks1Parser.parseBlock(
            JsonParser.parseString(
                """{"type":"legacy_card","card":{"kind":"source","title":"The Palace Museum Official Tickets","url":"https://ticket.dpm.org.cn/","observed_at":"2026-12-28","publisher":"Palace Museum","published_on":"2026-01-01"}}""",
            ).asJsonObject,
        ) as LioBlocks1Block.LegacyCard
        val source = officialSource.card as Blocks1LegacyCard.Source
        assertTrue(source.isOfficialExclusive)
    }

    @Test
    fun brightFaceCardsEnforcePureSimplifiedChineseSingleThanksAndZeroPii() {
        fun verifyBrightFace(card: BrightFaceShowCard, label: String) {
            assertEquals("$label must have strictly single thanks == 1: ${card.renderedText}", 1, card.thanksCount)
            assertTrue("$label must have greetingCount <= 1: ${card.renderedText}", card.greetingCount <= 1)
            assertFalse("$label leaked foreign script: ${card.renderedText}", BrightFaceShowCard.containsForeignScript(card.renderedText))
            assertFalse("$label leaked control/BiDi chars", BrightFaceShowCard.containsControlOrBidi(card.renderedText))
        }

        // Driver & hotel cards.
        val driver = requireNotNull(BrightFaceShowCard.forDriver("故宫博物院", "北京市东城区景山前街4号", "午门", "请停在入口处"))
        verifyBrightFace(driver, "driver")
        assertEquals("故宫博物院", driver.mainZh)

        val hotel = requireNotNull(BrightFaceShowCard.forHotel("北京王府半岛酒店", "北京市东城区王府井金鱼胡同8号"))
        verifyBrightFace(hotel, "hotel")

        // All 4 help cards.
        for (helpKind in BrightFaceHelpKind.entries) {
            verifyBrightFace(BrightFaceShowCard.forHelp(helpKind), "help.$helpKind")
        }

        // Phrase deduplication: 0 thanks, 1 thanks, 2 thanks, greeting under greeting.
        val phraseZero = requireNotNull(BrightFaceShowCard.forPhrase("请问地铁站在哪里？"))
        verifyBrightFace(phraseZero, "phraseZero")
        val phraseOne = requireNotNull(BrightFaceShowCard.forPhrase("您好，请问地铁站在哪里，谢谢。"))
        verifyBrightFace(phraseOne, "phraseOne")
        val phraseDouble = requireNotNull(BrightFaceShowCard.forPhrase("非常感谢，请问可以开发票吗？谢谢！"))
        verifyBrightFace(phraseDouble, "phraseDouble")
        val phraseThanksOnly = requireNotNull(BrightFaceShowCard.forPhrase("谢谢，谢谢！"))
        verifyBrightFace(phraseThanksOnly, "phraseThanksOnly")

        // Confirmed allergy BrightFace: pure Chinese, single thanks == 1, allows confirmed allergens, blocks identity PII.
        val allergy = requireNotNull(
            BrightFaceShowCard.forAllergy(
                allergenNamesZh = listOf("花生", "虾蟹贝类"),
                dietRequestsZh = listOf("请不要放辣椒，谢谢。"),
            ),
        )
        verifyBrightFace(allergy, "allergy")
        assertTrue(allergy.renderedText.contains("花生"))
        assertNull(BrightFaceShowCard.forAllergy(listOf("护照号EA1234567")))
        assertNull(BrightFaceShowCard.forAllergy(listOf("房号802")))
        assertNull(BrightFaceShowCard.forAllergy(listOf("手机13800138000")))
        assertNull(BrightFaceShowCard.forAllergy(listOf("Peanut allergy")))

        // Bracketed room number scrubbed while retaining pure Chinese destination; pure PII or foreign script fails closed!
        val scrubbed = requireNotNull(BrightFaceShowCard.forDriver("故宫博物院 (Room 1208)", "北京市东城区景山前街4号"))
        verifyBrightFace(scrubbed, "scrubbedDriver")
        assertEquals("故宫博物院", scrubbed.mainZh)
        assertFalse(scrubbed.renderedText.contains("1208"))

        assertNull(BrightFaceShowCard.forDriver("The Palace Museum"))
        assertNull(BrightFaceShowCard.forDriver("故宫博物院 Palace Museum"))
        assertNull(BrightFaceShowCard.forDriver("Passport EA1234567"))
        assertNull(BrightFaceShowCard.forDriver("北京酒店 13800138000"))
        assertNull(BrightFaceShowCard.forDriver("北京酒店 房号802"))
        assertNull(BrightFaceShowCard.forDriver("故宮・東京ホテル"))
        assertNull(BrightFaceShowCard.forDriver("베이징 호텔"))
        assertNull(BrightFaceShowCard.forDriver("Пекин отель"))
    }

    @Test
    fun emergency120And12367AllergyAndNonClinicalBannersCoverAll8Locales() {
        for (locale in G2CLocale.entries) {
            val numbers = G2CCopy.emergencyNumbers(locale)
            val n120 = numbers.single { it.number == "120" }
            val n12367 = numbers.single { it.number == "12367" }
            assertTrue(n120.title.isNotBlank() && n120.note.isNotBlank())
            assertTrue(n12367.title.isNotBlank() && n12367.note.isNotBlank())
            val note12367 = G2CCopy.emergency12367NonEmergencyNote(locale)
            assertTrue("12367 note must mention 120 in ${locale.code}", "120" in note12367)
            assertTrue("12367 note must mention 110 in ${locale.code}", "110" in note12367)

            val allergyBanner = G2CCopy.allergyCrossContaminationBanner(locale)
            val nonClinical = G2CCopy.nonClinicalDisclaimerBanner(locale)
            assertTrue(allergyBanner.length >= 25)
            assertTrue("Non-clinical banner must direct emergencies to 120 in ${locale.code}", "120" in nonClinical)
            if (locale != G2CLocale.EN) {
                assertNotEquals(G2CCopy.allergyCrossContaminationTitle(G2CLocale.EN), G2CCopy.allergyCrossContaminationTitle(locale))
                assertNotEquals(G2CCopy.nonClinicalDisclaimerTitle(G2CLocale.EN), G2CCopy.nonClinicalDisclaimerTitle(locale))
            }
        }
    }

    @Test
    fun tripPassPolicyEnforcesGooglePlayBillingAndAdr0006Boundaries() {
        assertFalse(TripPassComplianceGate.IN_APP_PLAY_BILLING_ENABLED)
        assertTrue(TripPassComplianceGate.ACTIVE_ANDROID_SKUS.isEmpty())
        assertFalse(TripPassComplianceGate.canShowExternalWebCheckoutForDigitalPass())

        // Digital Trip Pass external web checkout is strictly blocked.
        val blockedWebCheckout = TripPassComplianceGate.validateOutboundUrl(
            channel = CommerceFulfillmentChannel.ACCOUNT_ENTITLEMENT_SYNC_ONLY,
            destinationUrl = "https://go2china.space/checkout/pass",
        )
        assertEquals(L1LinkResolution.Blocked("google_play_digital_goods_policy"), blockedWebCheckout)

        // Official-exclusive venue still routes zero-commission official channel only.
        val official = TripPassComplianceGate.validateOutboundUrl(
            channel = CommerceFulfillmentChannel.OFFICIAL_ZERO_COMMISSION_ONLY,
            venueId = "beijing.palace-museum",
            destinationUrl = "https://www.klook.com/activity/999/",
        ) as L1LinkResolution.OpenCustomTab
        assertTrue(official.officialOnly)
        assertFalse(official.affiliateActive)
        assertEquals("https://ticket.dpm.org.cn/", official.url)

        // P0 emergency & L0 rules are permanently free in every tier.
        for (tier in TripPassTier.entries) {
            assertTrue(TripPassComplianceGate.isEmergencyAndOfficialRulesAlwaysFree(tier))
        }

        // Zero forbidden membership/connectivity wording across all 8 locales.
        val forbidden = TripPassComplianceGate.FORBIDDEN_MEMBERSHIP_COPY_TERMS + G2CCopy.FORBIDDEN_COMPLIANCE_TERMS
        for (line in TripPassComplianceGate.complianceAuditStrings()) {
            val lowered = line.lowercase()
            for (term in forbidden) {
                assertFalse("Forbidden term '$term' found in Trip Pass copy: $line", term in lowered)
            }
        }
    }

    @Test
    fun offlineArtifactCleanerEnforcesAccountIsolationAndRejectsSymlinks() {
        val root = Files.createTempDirectory("g2c-offline-clean").toFile()
        try {
            val noBackup = File(root, "no_backup").apply { mkdirs() }
            val travelBooks = File(noBackup, "travel-books").apply { mkdirs() }
            val cacheDir = File(root, "cache").apply { mkdirs() }
            val postcards = File(cacheDir, "tf105-postcards").apply { mkdirs() }

            val scopeA = "acct-alpha-scope"
            val scopeB = "acct-beta-scope"
            val digA = OfflineArtifactCleaner.ownerDigest(scopeA)
            val digB = OfflineArtifactCleaner.ownerDigest(scopeB)

            val filesA = listOf(
                File(noBackup, "cards-$digA"),
                File(noBackup, "ai-consent-v1-$digA"),
                File(noBackup, "lio-$digA"),
                File(noBackup, "lio-draft-v1-$digA"),
                File(noBackup, "picks-wishes-v1-$digA-standalone"),
                File(travelBooks, "book-$digA"),
                File(travelBooks, "hotel-$digA-abc"),
                File(travelBooks, "reminders-$digA"),
                File(travelBooks, "print-$digA-beijing"),
                File(postcards, "share-1.png"),
            )
            val filesB = listOf(
                File(noBackup, "cards-$digB"),
                File(noBackup, "lio-draft-v1-$digB"),
                File(travelBooks, "book-$digB"),
                File(travelBooks, "hotel-$digB-xyz"),
            )
            (filesA + filesB).forEach { it.writeText("secret-ciphertext-payload") }

            // Symlink escape test inside travel-books for Account A -> skipped fail-closed, target untouched.
            val outsideTarget = File(root, "outside-sensitive.txt").apply { writeText("keep-me") }
            val symlinkCreated = runCatching {
                Files.createSymbolicLink(File(travelBooks, "arrivals-$digA-link").toPath(), outsideTarget.toPath())
                true
            }.getOrDefault(false)

            val report = OfflineArtifactCleaner.purgeAccountArtifacts(noBackup, cacheDir, scopeA)
            assertEquals(filesA.size, report.removedFiles)
            assertEquals(0, report.failedFiles)
            filesA.forEach { assertFalse("Expected removed: ${it.name}", it.exists()) }
            filesB.forEach { assertTrue("Account B file must remain intact: ${it.name}", it.exists()) }
            if (symlinkCreated) {
                assertEquals(1, report.skippedSymlinks)
                assertTrue(outsideTarget.exists())
                assertEquals("keep-me", outsideTarget.readText())
            }
        } finally {
            root.deleteRecursively()
        }
    }

    @Test
    fun releaseManifestGradleAndProguardEnforceGooglePlayHardening() {
        val dir = appDir()
        val mainManifest = File(dir, "src/main/AndroidManifest.xml").readText()
        val releaseManifest = File(dir, "src/release/AndroidManifest.xml").readText()
        val gradle = File(dir, "build.gradle.kts").readText()
        val proguard = File(dir, "proguard-rules.pro").readText()

        assertTrue(mainManifest.contains("android:usesCleartextTraffic=\"false\""))
        assertTrue(mainManifest.contains("android:allowBackup=\"false\""))
        assertTrue(releaseManifest.contains("android:usesCleartextTraffic=\"false\""))
        assertTrue(releaseManifest.contains("android:allowBackup=\"false\""))
        assertFalse(releaseManifest.contains("android:debuggable=\"true\""))
        assertTrue(releaseManifest.contains("android:authorities=\"\${applicationId}.share\""))

        assertTrue(gradle.contains("isMinifyEnabled = true"))
        assertTrue(gradle.contains("isShrinkResources = true"))
        assertTrue(gradle.contains("isDebuggable = false"))
        assertTrue(gradle.contains("\"space.go2china.app\""))
        assertTrue(gradle.contains("\"api.go2china.space\""))
        assertTrue(gradle.contains("releaseApiHost == \"api-beta.go2china.space\""))

        assertTrue(proguard.contains("com.google.gson.reflect.TypeToken"))
        assertTrue(proguard.contains("cn.go2china.android.hk.lio.v4.AnswerBlockV2*"))
        assertTrue(proguard.contains("cn.go2china.android.hk.lio.v4.LioBlocks1*"))
        assertTrue(proguard.contains("cn.go2china.android.hk.trips.BrightFaceShowCard"))
        assertTrue(proguard.contains("cn.go2china.android.hk.commerce.TripPassEntitlementSummary"))
        assertTrue(proguard.contains("androidx.core.content.FileProvider"))
        assertTrue(proguard.contains("android.util.Log"))
    }
}
