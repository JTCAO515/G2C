package cn.go2china.android.hk.lio.v4

import cn.go2china.android.hk.commerce.CommerceFulfillmentChannel
import cn.go2china.android.hk.commerce.CustomTabsL1Router
import cn.go2china.android.hk.commerce.L1AttributionConfig
import cn.go2china.android.hk.commerce.L1LinkResolution
import cn.go2china.android.hk.commerce.TripPassComplianceGate
import cn.go2china.android.hk.commerce.TripPassTier
import cn.go2china.android.hk.me.OfflineArtifactCleaner
import cn.go2china.android.hk.trips.BrightFaceHelpKind
import cn.go2china.android.hk.trips.BrightFaceRejectReason
import cn.go2china.android.hk.trips.BrightFaceResult
import cn.go2china.android.hk.trips.BrightFaceShowCard
import cn.go2china.android.hk.trips.PublicShowCardSanitizer
import cn.go2china.android.i18n.G2CCopy
import cn.go2china.android.i18n.G2CLocale
import com.google.gson.JsonParser
import org.junit.Assert.*
import org.junit.Test
import java.io.File
import java.nio.file.Files
import java.security.MessageDigest

class LioBlocks1AndMvpComplianceTest {
    private fun appDir(): File {
        val candidates = listOf(File("."), File("app"), File("android/app"))
        return candidates.firstOrNull { File(it, "build.gradle.kts").isFile }
            ?: error("Could not locate android/app directory from ${File(".").absolutePath}")
    }

    private fun sha256(text: String): String = MessageDigest.getInstance("SHA-256")
        .digest(text.toByteArray(Charsets.UTF_8))
        .joinToString("") { "%02x".format(it) }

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
        assertEquals(
            listOf("text", "trip_diff_card", "inline_tool_action", "memory_toast", "legacy_card"),
            payload.blocks.map { it.typeName },
        )

        val future = requireNotNull(LioBlocks1Parser.parsePayload("""{"version":"blocks.99","blocks":[{"type":"text","body":"hi"}]}"""))
        assertTrue(future.blocks.isEmpty())

        assertNull(LioBlocks1Parser.fromEffect("lio_show:{}"))
        val effect = LioBlocks1Parser.fromEffect("""lio_blocks:{"version":"blocks.1","blocks":[{"type":"text","body":"Hello"}]}""")
        assertEquals(1, effect?.blocks?.size)
        val oversized = "lio_blocks:" + " ".repeat(9000)
        assertNull(LioBlocks1Parser.fromEffect(oversized))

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
    fun blocks1RejectsInventedActionsUrlsMediaTraversalForbiddenShopClaimsZeroWidthAndStrictJsonAttacks() {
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
            // P0-2: zero-width, soft-hyphen, BOM, C1 control, NBSP, Hangul filler bypasses in shop_card & text
            "{\"type\":\"shop_card\",\"mode\":\"price_compare\",\"item_label\":\"假\u200B货\",\"price_verdict_scope\":\"local_only\",\"spec_checks\":[\"brand:unknown\"]}",
            "{\"type\":\"shop_card\",\"mode\":\"price_compare\",\"item_label\":\"f\u00ADake tea\",\"price_verdict_scope\":\"local_only\",\"spec_checks\":[\"brand:unknown\"]}",
            "{\"type\":\"shop_card\",\"mode\":\"price_compare\",\"item_label\":\"假\uFEFF货\",\"price_verdict_scope\":\"local_only\",\"spec_checks\":[\"brand:unknown\"]}",
            "{\"type\":\"shop_card\",\"mode\":\"price_compare\",\"item_label\":\"假\u3164货\",\"price_verdict_scope\":\"local_only\",\"spec_checks\":[\"brand:unknown\"]}",
            "{\"type\":\"shop_card\",\"mode\":\"price_compare\",\"item_label\":\"Tea\u00A0Set\",\"price_verdict_scope\":\"local_only\",\"spec_checks\":[\"brand:unknown\"]}",
            "{\"type\":\"shop_card\",\"mode\":\"price_compare\",\"item_label\":\"Tea\u0085Set\",\"price_verdict_scope\":\"local_only\",\"spec_checks\":[\"brand:unknown\"]}",
            "{\"type\":\"text\",\"body\":\"Hello\u200Bworld\"}",
            "{\"type\":\"text\",\"body\":\"Hello\u0085world\"}",
            "{\"type\":\"text\",\"body\":\"Hello\u3164world\"}",
            // P0-1: excessively percent-encoded URL in source card rejected fail-closed at parse time
            """{"type":"legacy_card","card":{"kind":"source","title":"Ticket Page","url":"https://example.org/%2525252525252525252561","observed_at":"2026-12-28","publisher":"Example","published_on":"2026-01-01"}}""",
        )
        for (raw in rejectedBlocks) {
            val parsed = LioBlocks1Parser.parseBlock(JsonParser.parseString(raw).asJsonObject)
            assertNull("Expected blocks.1 rejection for: $raw", parsed)
        }

        // P0-1: Direct access to Blocks1LegacyCard.Source.isOfficialExclusive must NEVER throw.
        val craftedUnsafe = Blocks1LegacyCard.Source(
            title = "Crafted",
            url = "https://example.org/%2525252525252525252561",
            host = "example.org",
            observedAt = "2026-12-28",
            publisher = "Test",
            publishedOn = "2026-01-01",
        )
        assertFalse(craftedUnsafe.isOfficialExclusive)

        // P2-4: Strict JSON parsing rejects duplicate keys, deep nesting, trailing tokens, and oversized payloads.
        assertNull(LioBlocks1Parser.parsePayload("""{"version":"blocks.1","version":"blocks.1","blocks":[]}"""))
        assertNull(LioBlocks1Parser.parsePayload("""{"version":"blocks.1","blocks":[]} trailing"""))
        val tooDeep = """{"version":"blocks.1","blocks":[{"type":"text","body":"ok","x":""" + "[".repeat(20) + "]".repeat(20) + "}]}"
        assertNull(LioBlocks1Parser.parsePayload(tooDeep))
        val oversizedPayload = """{"version":"blocks.1","blocks":[{"type":"text","body":"${"a".repeat(70_000)}"}]}"""
        assertNull(LioBlocks1Parser.parsePayload(oversizedPayload))
    }

    @Test
    fun blocks1LegacyCardsAlignWithBackendCardsPyBoundsAndContentGuards() {
        // P1-3: local_help channels up to 420 chars (421 rejected), numbers up to 16 chars (17 rejected).
        val validHelp = """{"type":"legacy_card","card":{"kind":"local_help","channels":["${"a".repeat(420)}"],"numbers":["${"1".repeat(16)}"]}}"""
        assertNotNull(LioBlocks1Parser.parseBlock(JsonParser.parseString(validHelp).asJsonObject))
        val longChannel = """{"type":"legacy_card","card":{"kind":"local_help","channels":["${"a".repeat(421)}"],"numbers":["120"]}}"""
        assertNull(LioBlocks1Parser.parseBlock(JsonParser.parseString(longChannel).asJsonObject))
        val longNumber = """{"type":"legacy_card","card":{"kind":"local_help","channels":["Emergency line"],"numbers":["${"1".repeat(17)}"]}}"""
        assertNull(LioBlocks1Parser.parseBlock(JsonParser.parseString(longNumber).asJsonObject))

        // P1-3: steps destination_zh max 40 chars (41 rejected) + coordinate/URL/fare/internal-ID rejection (`三元桥` allowed!).
        val validSteps = """{"type":"legacy_card","card":{"kind":"steps","destination_zh":"三元桥地铁站","steps":["在国贸乘10号线到三元桥下车","从C2口出站前往三元桥地铁站"]}}"""
        assertNotNull(LioBlocks1Parser.parseBlock(JsonParser.parseString(validSteps).asJsonObject))
        val longDest = """{"type":"legacy_card","card":{"kind":"steps","destination_zh":"${"北".repeat(41)}","steps":["步骤一","步骤二"]}}"""
        assertNull(LioBlocks1Parser.parseBlock(JsonParser.parseString(longDest).asJsonObject))

        val forbiddenSteps = listOf(
            """{"type":"legacy_card","card":{"kind":"steps","steps":["Go to 39.9180,116.3970","Arrive at gate"]}}""",
            """{"type":"legacy_card","card":{"kind":"steps","steps":["Open https://example.org/route","Walk north"]}}""",
            """{"type":"legacy_card","card":{"kind":"steps","steps":["Take metro (15元)","Walk 200m"]}}""",
            """{"type":"legacy_card","card":{"kind":"steps","steps":["Taxi fare about RMB 35","Drop at south gate"]}}""",
            """{"type":"legacy_card","card":{"kind":"steps","steps":["Route to pl_bj_gugong","Exit north"]}}""",
            """{"type":"legacy_card","card":{"kind":"steps","steps":["Supplier B000A83M61","Walk 5 min"]}}""",
            """{"type":"legacy_card","card":{"kind":"steps","steps":["Ref op-abcdef","Walk 5 min"]}}""",
            """{"type":"legacy_card","card":{"kind":"steps","destination_zh":"故宫 ¥60","steps":["步骤一","步骤二"]}}""",
        )
        for (raw in forbiddenSteps) {
            assertNull("Expected steps rejection for: $raw", LioBlocks1Parser.parseBlock(JsonParser.parseString(raw).asJsonObject))
        }

        // P1-3: ask.original allows multi-line >320 chars when already masked, rejects unmasked PII/numbers/emails.
        val longMaskedOriginal = ("Where is the nearest metro exit?\n" + "Please help me find Line 10. ".repeat(15)).trim()
        assertTrue(longMaskedOriginal.length > 320)
        val validAsk = """{"type":"legacy_card","card":{"kind":"ask","zh":"请问地铁站在哪里？","gloss":"Ask for the metro","original":${com.google.gson.Gson().toJson(longMaskedOriginal)}}}"""
        val parsedAsk = LioBlocks1Parser.parseBlock(JsonParser.parseString(validAsk).asJsonObject) as LioBlocks1Block.LegacyCard
        assertEquals(longMaskedOriginal, (parsedAsk.card as Blocks1LegacyCard.Ask).original)

        val unmaskedAsks = listOf(
            "My email is traveler@example.com please help",
            "My passport EA1234567 is missing",
            "Call me at 138 0013 8000",
            "Phone: 一三八零零一三八零零零",
            "电话：138·0013·8000",
            "138·0013·8000 电话",
        )
        for (rawOrig in unmaskedAsks) {
            val rawCard = """{"type":"legacy_card","card":{"kind":"ask","zh":"请问地铁站在哪里？","gloss":"Ask","original":${com.google.gson.Gson().toJson(rawOrig)}}}"""
            assertNull("Expected unmasked ask.original rejection for: $rawOrig", LioBlocks1Parser.parseBlock(JsonParser.parseString(rawCard).asJsonObject))
        }
        // P0-R2-2: End-of-string split digits without phone cue must NOT throw StringIndexOutOfBoundsException.
        val uncuedSplitDigits = """{"type":"legacy_card","card":{"kind":"ask","zh":"请问地铁站在哪里？","gloss":"Ask","original":"编号 138,0013,8000"}}"""
        val parsedUncued = LioBlocks1Parser.parseBlock(JsonParser.parseString(uncuedSplitDigits).asJsonObject) as LioBlocks1Block.LegacyCard
        assertEquals("编号 138,0013,8000", (parsedUncued.card as Blocks1LegacyCard.Ask).original)
    }

    @Test
    fun blocks1OfficialExclusiveVenuesEnforceAdr0018ZeroCommission() {
        val enabledAffiliateConfig = L1AttributionConfig(
            affiliateEnabled = true,
            partnerIds = mapOf("klook" to "aid-test-99"),
            subIdSecret = "test-secret",
        )
        assertEquals(30, CustomTabsL1Router.OFFICIAL_EXCLUSIVE_VENUES.size)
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
    fun brightFaceCardsEnforcePureSimplifiedChineseSingleThanksZeroPiiAndAllBundledPlaces() {
        fun verifyBrightFace(card: BrightFaceShowCard, label: String) {
            assertEquals("$label must have strictly single thanks == 1: ${card.renderedText}", 1, card.thanksCount)
            assertTrue("$label must have greetingCount <= 1: ${card.renderedText}", card.greetingCount <= 1)
            assertFalse(
                "$label leaked foreign script: ${card.renderedText}",
                BrightFaceShowCard.containsForeignScript(card.renderedText, allowChineseLandmarkCodes = card.allowsChineseLandmarkCodes),
            )
            assertFalse("$label leaked control/BiDi chars", BrightFaceShowCard.containsControlOrBidi(card.renderedText))
        }

        val driver = requireNotNull(BrightFaceShowCard.forDriver("故宫博物院", "北京市东城区景山前街4号", "午门", "请停在入口处"))
        verifyBrightFace(driver, "driver")
        assertEquals("故宫博物院", driver.mainZh)

        val hotel = requireNotNull(BrightFaceShowCard.forHotel("北京王府半岛酒店", "北京市东城区王府井金鱼胡同8号"))
        verifyBrightFace(hotel, "hotel")

        // P0-4: Every bundled place in LioPlaces.v1.json (335 places including M50/Moxy/Patina/Ensue/TIVANO) passes!
        val placesFile = File(appDir(), "src/main/assets/tf105h/LioPlaces.v1.json")
        val placesRoot = JsonParser.parseString(placesFile.readText()).asJsonObject
        val placesArr = placesRoot.getAsJsonArray("places")
        assertTrue("Expected >= 300 bundled places", placesArr.size() >= 300)
        for (el in placesArr) {
            val nameZh = el.asJsonObject.get("name_zh").asString
            val card = BrightFaceShowCard.forDriver(nameZh)
            assertNotNull("Bundled place '$nameZh' must not be false-rejected by BrightFace", card)
            verifyBrightFace(card!!, "place:$nameZh")
        }

        // P0-R2-1: Restaurant name containing "花生" (e.g. Xiamen landmark 黄则和花生汤) passes, while peanut allergy leak is blocked!
        val xiamenPeanutSoup = BrightFaceShowCard.forDriver("黄则和花生汤（中山路总店）")
        assertNotNull("Xiamen landmark 黄则和花生汤（中山路总店） must pass BrightFace", xiamenPeanutSoup)
        verifyBrightFace(xiamenPeanutSoup!!, "xiamenPeanutSoup")
        assertFalse(PublicShowCardSanitizer.containsPrivateLeak("黄则和花生汤（中山路总店）"))
        assertTrue(PublicShowCardSanitizer.containsPrivateLeak("对花生过敏"))
        assertTrue(PublicShowCardSanitizer.containsPrivateLeak("忌花生"))
        assertNull(BrightFaceShowCard.forDriver("对花生过敏"))

        // P0-4: Real mainland China terminal/mall/subway exit codes pass cleanly.
        for (landmark in listOf("北京首都国际机场T3航站楼", "成都国贸IFS", "上海K11购物艺术中心", "北京SKP", "望京SOHO", "北京国贸CBD", "王府井站A口", "国贸站B出口")) {
            val card = BrightFaceShowCard.forDriver(landmark)
            assertNotNull("Real Chinese landmark '$landmark' must pass BrightFace", card)
            verifyBrightFace(card!!, "landmark:$landmark")
        }

        for (helpKind in BrightFaceHelpKind.entries) {
            verifyBrightFace(BrightFaceShowCard.forHelp(helpKind), "help.$helpKind")
        }

        // P0-4: Zero double greeting for both "您好" and "你好" including "师傅您好，..."
        for (phrase in listOf(
            "请问地铁站在哪里？",
            "您好，请问地铁站在哪里，谢谢。",
            "师傅您好，请问故宫怎么走？",
            "你好，请问洗手间在哪里？",
            "非常感谢，请问可以开发票吗？谢谢！",
            "谢谢，谢谢！",
        )) {
            val card = requireNotNull(BrightFaceShowCard.forPhrase(phrase))
            verifyBrightFace(card, "phrase:$phrase")
        }

        // Confirmed allergy & menu order BrightFace cards.
        val allergy = requireNotNull(
            BrightFaceShowCard.forAllergy(
                allergenNamesZh = listOf("花生", "虾蟹贝类"),
                dietRequestsZh = listOf("请不要放辣椒，谢谢。"),
            ),
        )
        verifyBrightFace(allergy, "allergy")
        assertTrue(allergy.renderedText.contains("花生"))

        val menuCard = requireNotNull(
            BrightFaceShowCard.forMenuOrder(
                dishesZh = "宫保鸡丁 ×1\n麻婆豆腐 ×1",
                allergenNamesZh = listOf("花生"),
                dietRequestsZh = listOf("请不要放辣椒。"),
            ),
        )
        verifyBrightFace(menuCard, "menuOrder")
        assertTrue(menuCard.renderedText.contains("宫保鸡丁"))
        // P1-R2-1: Mixed-script dish line fails closed (returns null) instead of silently dropping a dish.
        assertNull(
            BrightFaceShowCard.forMenuOrder(
                dishesZh = "宫保鸡丁 ×1\nCoca-Cola ×1",
                allergenNamesZh = listOf("花生"),
            ),
        )

        // P0-4: Hardened PII blocks on allergy & driver/sanitizer (NA phone, colonless order, 备注, 802号房, 8楼 802, WeChat, zero-width).
        val piiSamples = listOf(
            "护照号EA1234567",
            "护\u200B照号EA1234567",
            "房号802",
            "802号房",
            "8楼 802",
            "手机13800138000",
            "(415) 555-1234",
            "订单12345678",
            "备注：私人密码",
            "微信号: g2c_traveler",
            "WeChat ID: travel_99",
        )
        for (pii in piiSamples) {
            assertTrue("PublicShowCardSanitizer must block PII: $pii", PublicShowCardSanitizer.containsPrivateLeak(pii))
            assertTrue("BrightFace must block identity/contact PII: $pii", BrightFaceShowCard.containsIdentityOrContactPii(pii))
            assertNull("Allergy BrightFace must reject PII: $pii", BrightFaceShowCard.forAllergy(listOf(pii)))
        }

        val scrubbed = requireNotNull(BrightFaceShowCard.forDriver("故宫博物院 (Room 1208)", "北京市东城区景山前街4号"))
        verifyBrightFace(scrubbed, "scrubbedDriver")
        assertEquals("故宫博物院", scrubbed.mainZh)
        assertFalse(scrubbed.renderedText.contains("1208"))

        // P0-4: Distinguish PII_DETECTED vs NON_CHINESE_UNSUPPORTED in buildDriverResult.
        val piiRes = BrightFaceShowCard.buildDriverResult("北京酒店 13800138000") as BrightFaceResult.Rejected
        assertEquals(BrightFaceRejectReason.PII_DETECTED, piiRes.reason)
        val nonZhRes = BrightFaceShowCard.buildDriverResult("The Palace Museum") as BrightFaceResult.Rejected
        assertEquals(BrightFaceRejectReason.NON_CHINESE_UNSUPPORTED, nonZhRes.reason)

        // P0-4: Reject foreign scripts including math Latin, circled Latin, enclosed Latin, Greek, Arabic, Thai, Kana, Hangul, Cyrillic.
        val foreignRejected = listOf(
            "The Palace Museum",
            "故宫博物院 Palace Museum",
            "故宫 \uD835\uDC0F\uD835\uDC1A\uD835\uDC25\uD835\uDC1A\uD835\uDC1C\uD835\uDC1E",
            "北京 \uD835\uDC133",
            "故宫 Ⓐ",
            "故宫 \uD83C\uDD70",
            "故宫 α",
            "故宫 مرحبا",
            "故宫 สวัสดี",
            "故宮・東京ホテル",
            "베이징 호텔",
            "Пекин отель",
            "T3",
            "IFS",
        )
        for (bad in foreignRejected) {
            assertNull("BrightFace driver must reject foreign/non-Chinese input: $bad", BrightFaceShowCard.forDriver(bad))
        }
    }

    @Test
    fun emergency120And12367AllergyNonClinicalAndLocalizedWireLabelsCoverAll8Locales() {
        val forbidden = TripPassComplianceGate.FORBIDDEN_MEMBERSHIP_COPY_TERMS + G2CCopy.FORBIDDEN_COMPLIANCE_TERMS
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

            // P2-1 & P2-3: Verify all newly localized labels are non-blank and free of raw "MoR:" / forbidden terms.
            val morCaption = G2CCopy.merchantOfRecordCaption("Trip.com", "verified", locale)
            assertFalse("Raw 'MoR:' must not appear in UI caption", morCaption.startsWith("MoR:"))
            val sampleStrings = buildList {
                add(G2CCopy.okButton(locale))
                add(G2CCopy.closeButton(locale))
                add(G2CCopy.brightFaceNonChineseNotice(locale))
                add(morCaption)
                add(G2CCopy.supportShowLocal(locale))
                add(G2CCopy.supportEmbassies(locale))
                add(G2CCopy.supportConsulates(locale))
                add(G2CCopy.supportOpenDialer(locale))
                LioV4FocusMode.entries.forEach { add(G2CCopy.focusModeLabel(it.wire, locale)) }
                LioV4PreferenceCategory.entries.forEach { add(G2CCopy.preferenceCategoryLabel(it.wire, locale)) }
                AnswerBlockV2CommerceCategory.entries.forEach { add(G2CCopy.commerceCategoryLabel(it.wire, locale)) }
                AnswerBlockV2Tool.entries.forEach { add(G2CCopy.toolLabel(it.wire, locale)) }
                Blocks1MediaPickAction.entries.forEach { add(G2CCopy.blocks1ActionLabel(it.wire, locale)) }
                Blocks1SpecCheckKey.entries.forEach { add(G2CCopy.specCheckKeyLabel(it.wire, locale)) }
                Blocks1SpecCheckStatus.entries.forEach { add(G2CCopy.specCheckStatusLabel(it.wire, locale)) }
                Blocks1TripDiffOp.entries.forEach { add(G2CCopy.tripDiffOpLabel(it.wire, locale)) }
            }
            for (s in sampleStrings) {
                assertTrue("Localized string must not be blank for ${locale.code}", s.isNotBlank())
                val low = s.lowercase()
                for (term in forbidden) {
                    assertFalse("Forbidden term '$term' in ${locale.code}: $s", term in low)
                }
            }
        }
    }

    @Test
    fun tripPassPolicyEnforcesGooglePlayBillingAndAdr0006FailClosedBoundaries() {
        assertFalse(TripPassComplianceGate.IN_APP_PLAY_BILLING_ENABLED)
        assertTrue(TripPassComplianceGate.ACTIVE_ANDROID_SKUS.isEmpty())
        assertFalse(TripPassComplianceGate.canShowExternalWebCheckoutForDigitalPass())

        val blockedWebCheckout = TripPassComplianceGate.validateOutboundUrl(
            channel = CommerceFulfillmentChannel.ACCOUNT_ENTITLEMENT_SYNC_ONLY,
            destinationUrl = "https://go2china.space/checkout/pass",
        )
        assertEquals(L1LinkResolution.Blocked("google_play_digital_goods_policy"), blockedWebCheckout)

        // P0-3: OFFICIAL_ZERO_COMMISSION_ONLY MUST fail-closed on non-official venues (NEVER fallback to Klook!).
        val blockedNonOfficial = TripPassComplianceGate.validateOutboundUrl(
            channel = CommerceFulfillmentChannel.OFFICIAL_ZERO_COMMISSION_ONLY,
            venueId = null,
            venueName = "Mutianyu Great Wall",
            destinationUrl = "https://www.klook.com/activity/999/",
        )
        assertEquals(L1LinkResolution.Blocked("official_exclusive_venue_required"), blockedNonOfficial)

        val blockedOverEncoded = TripPassComplianceGate.validateOutboundUrl(
            channel = CommerceFulfillmentChannel.OFFICIAL_ZERO_COMMISSION_ONLY,
            destinationUrl = "https://www.klook.com/%2525252525252525252561",
        )
        assertEquals(L1LinkResolution.Blocked("unsafe_destination_url"), blockedOverEncoded)

        val official = TripPassComplianceGate.validateOutboundUrl(
            channel = CommerceFulfillmentChannel.OFFICIAL_ZERO_COMMISSION_ONLY,
            venueId = "beijing.palace-museum",
            destinationUrl = "https://www.klook.com/activity/999/",
        ) as L1LinkResolution.OpenCustomTab
        assertTrue(official.officialOnly)
        assertFalse(official.affiliateActive)
        assertEquals("https://ticket.dpm.org.cn/", official.url)

        for (tier in TripPassTier.entries) {
            assertTrue(TripPassComplianceGate.isEmergencyAndOfficialRulesAlwaysFree(tier))
        }

        val forbidden = TripPassComplianceGate.FORBIDDEN_MEMBERSHIP_COPY_TERMS + G2CCopy.FORBIDDEN_COMPLIANCE_TERMS
        for (line in TripPassComplianceGate.complianceAuditStrings()) {
            val lowered = line.lowercase()
            for (term in forbidden) {
                assertFalse("Forbidden term '$term' found in Trip Pass copy: $line", term in lowered)
            }
        }
    }

    @Test
    fun offlineArtifactCleanerEnforcesAccountIsolationTraversalGuardsPrefsAndSymlinks() {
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
            val legacyCid = "lio-dialogue-" + "a".repeat(32)
            val legacyMid = "msg-legacy-1"

            // Path-traversal / multi-segment filenames rejected fail-closed.
            assertFalse(OfflineArtifactCleaner.isAccountOwnedRootFile("../cards-$digA", scopeA))
            assertFalse(OfflineArtifactCleaner.isAccountOwnedRootFile("sub/cards-$digA", scopeA))
            assertFalse(OfflineArtifactCleaner.isAccountOwnedTravelBookFile("..", scopeA))
            assertFalse(OfflineArtifactCleaner.isAccountOwnedPostcardFile("../invitation-$digA-1.png", scopeA))

            val filesA = listOf(
                File(noBackup, "cards-$digA"),
                File(noBackup, "ai-consent-v1-$digA"),
                File(noBackup, "ai-consent-v1-$digA.bak"),
                File(noBackup, "ai-consent-v1-$digA.new"),
                File(noBackup, "lio-$digA"),
                File(noBackup, "lio-draft-v1-$digA"),
                File(noBackup, "lio-draft-v2-$digA-${sha256(legacyCid)}"),
                File(noBackup, "lio-draft-v2-${sha256("$scopeA\u0000$legacyCid")}"),
                File(noBackup, "lio-stop-$digA-${sha256(legacyMid)}"),
                File(noBackup, "lio-stop-${sha256("$scopeA\u0000$legacyMid")}"),
                File(noBackup, "picks-wishes-v1-$digA-standalone"),
                File(travelBooks, "book-$digA"),
                File(travelBooks, "hotel-$digA-abc"),
                File(travelBooks, "reminders-$digA"),
                File(travelBooks, "print-$digA-beijing"),
                File(postcards, "invitation-$digA-12345.png"),
            )
            val filesB = listOf(
                File(noBackup, "cards-$digB"),
                File(noBackup, "ai-consent-v1-$digB.bak"),
                File(noBackup, "lio-draft-v1-$digB"),
                File(noBackup, "lio-draft-v2-$digB-${sha256(legacyCid)}"),
                File(travelBooks, "book-$digB"),
                File(travelBooks, "hotel-$digB-xyz"),
                File(postcards, "invitation-$digB-99999.png"),
            )
            (filesA + filesB).forEach { it.writeText("secret-ciphertext-payload") }

            val outsideTarget = File(root, "outside-sensitive.txt").apply { writeText("keep-me") }
            val symlinkCreated = runCatching {
                Files.createSymbolicLink(File(travelBooks, "arrivals-$digA-link").toPath(), outsideTarget.toPath())
                true
            }.getOrDefault(false)

            val deletedPrefs = mutableListOf<String>()
            val report = OfflineArtifactCleaner.purgeAccountArtifacts(
                noBackupDir = noBackup,
                cacheDir = cacheDir,
                accountScope = scopeA,
                legacyConversationIds = listOf(legacyCid),
                legacyMessageIds = listOf(legacyMid),
                deleteSharedPreferences = { name -> deletedPrefs.add(name); true },
            )
            assertEquals(filesA.size, report.removedFiles)
            assertEquals(0, report.failedFiles)
            assertEquals(2, report.removedPrefs)
            assertEquals(OfflineArtifactCleaner.accountArrivalPrefsNames(scopeA), deletedPrefs.toSet())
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

        val requiredKeepRules = listOf(
            "-keep class com.google.gson.reflect.TypeToken",
            "-keep class cn.go2china.android.hk.lio.v4.AnswerBlockV2*",
            "-keep class cn.go2china.android.hk.lio.v4.NeutralPlaceCandidate",
            "-keep class cn.go2china.android.hk.lio.v4.LioBlocks1*",
            "-keep class cn.go2china.android.hk.trips.BrightFaceShowCard",
            "-keep class cn.go2china.android.hk.trips.ScheduledReminder",
            "-keep class cn.go2china.android.hk.commerce.EsimFeatureConfig",
            "-keep class cn.go2china.android.hk.commerce.EsimPreflightChecklist",
            "-keep class cn.go2china.android.hk.commerce.EsimLpaParser\$LpaPayload",
            "-keep class cn.go2china.android.hk.commerce.L1PartnerSpec",
            "-keep class cn.go2china.android.hk.commerce.OfficialVenueUrlRule",
            "-keep class cn.go2china.android.hk.commerce.TripPassEntitlementSummary",
            "-keep class cn.go2china.android.hk.me.OfflineCleanupReport",
            "-keep class androidx.core.content.FileProvider",
            "android.util.Log",
        )
        for (rule in requiredKeepRules) {
            assertTrue("Missing R8 Full Mode keep rule: $rule", proguard.contains(rule))
        }
    }
}
