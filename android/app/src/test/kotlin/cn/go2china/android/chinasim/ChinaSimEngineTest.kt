package cn.go2china.android.chinasim

import cn.go2china.android.i18n.G2CCopy
import cn.go2china.android.i18n.G2CLocale
import org.junit.Assert.*
import org.junit.Test

class ChinaSimEngineTest {
    @Test
    fun fullFiveLevelPlaythroughCoversAllTrapsAndSplitFeeBonus() {
        var state = ChinaSimEngine.start(ChinaSimMode.FULL_FIVE)
        assertEquals(5, state.levels.size)
        assertEquals(ChinaSimLevel.PAY_SCAN, state.currentLevel)
        assertFalse(state.isCompleted)

        // Level 1: cash trap -> ¥28 QR -> single ¥240 trap -> ¥120+¥120 split bonus
        state = ChinaSimEngine.apply(ChinaSimAction.PayTryCash, state)
        assertEquals(1, state.mistakes)
        assertEquals(ChinaSimFeedbackCode.PAY_CASH_NO_CHANGE, state.feedbackCode)

        state = ChinaSimEngine.apply(ChinaSimAction.PayConfirm28, state)
        assertEquals(1, state.subStep)
        assertEquals(ChinaSimConstants.BREAKFAST_VOICE_ZH, state.voiceSubtitleZh)

        state = ChinaSimEngine.apply(ChinaSimAction.PaySingle240, state)
        assertEquals(ChinaSimFeedbackCode.PAY_240_FEE_TRAP, state.feedbackCode)

        state = ChinaSimEngine.apply(ChinaSimAction.PaySplit240, state)
        assertEquals(ChinaSimConstants.FEE_SAVED_RMB, state.splitFeeSavedRmb, 0.001)
        assertTrue(state.records.getValue(ChinaSimLevel.PAY_SCAN).bonusUnlocked)
        assertEquals(ChinaSimLevel.HSR_GATE, state.currentLevel)

        // Level 2: Mainland ID blocked -> Passport lane -> wrong color -> Green marker
        state = ChinaSimEngine.apply(ChinaSimAction.HsrChooseMainlandIdLane, state)
        assertEquals(ChinaSimFeedbackCode.HSR_MAINLAND_ID_BLOCKED, state.feedbackCode)
        state = ChinaSimEngine.apply(ChinaSimAction.HsrChoosePassportLane, state)
        assertEquals(1, state.subStep)
        state = ChinaSimEngine.apply(ChinaSimAction.HsrChoosePlatformColor(PlatformColor.BLUE), state)
        assertEquals(ChinaSimFeedbackCode.HSR_WRONG_COLOR_ZONE, state.feedbackCode)
        state = ChinaSimEngine.apply(ChinaSimAction.HsrChoosePlatformColor(PlatformColor.GREEN), state)
        assertEquals(ChinaSimLevel.MENU_DECODE, state.currentLevel)

        // Level 3: blind pick blocked -> Lio lens -> peanut/lard traps -> ¥8 fee guard -> BrightFace
        state = ChinaSimEngine.apply(ChinaSimAction.MenuChooseSafeDish, state)
        assertEquals(ChinaSimFeedbackCode.MENU_USE_LENS_FIRST, state.feedbackCode)
        state = ChinaSimEngine.apply(ChinaSimAction.MenuActivateLens, state)
        assertTrue(state.menuLensActive)
        state = ChinaSimEngine.apply(ChinaSimAction.MenuChoosePeanutDish, state)
        assertEquals(ChinaSimFeedbackCode.MENU_PEANUT_TRAP, state.feedbackCode)
        state = ChinaSimEngine.apply(ChinaSimAction.MenuChooseLardDish, state)
        assertEquals(ChinaSimFeedbackCode.MENU_LARD_TRAP, state.feedbackCode)
        state = ChinaSimEngine.apply(ChinaSimAction.MenuChooseSafeDish, state)
        assertEquals(ChinaSimFeedbackCode.MENU_TEA_FEE_STILL_CHECKED, state.feedbackCode)
        state = ChinaSimEngine.apply(ChinaSimAction.MenuToggleTeaFee, state)
        assertTrue(state.menuTeaFeeRemoved)
        state = ChinaSimEngine.apply(ChinaSimAction.MenuChooseSafeDish, state)
        assertEquals(1, state.subStep)
        state = ChinaSimEngine.apply(ChinaSimAction.MenuConfirmBrightFaceShown, state)
        assertTrue(state.menuBrightFaceShown)
        assertEquals(ChinaSimLevel.RIDE_CODE, state.currentLevel)

        // Level 4: tail-4 digits & virtual plate
        state = ChinaSimEngine.apply(ChinaSimAction.RideChooseTail4("3729"), state)
        assertEquals(ChinaSimFeedbackCode.RIDE_TAIL4_MISMATCH, state.feedbackCode)
        state = ChinaSimEngine.apply(ChinaSimAction.RideChooseTail4(ChinaSimConstants.VIRTUAL_TAIL4), state)
        assertEquals(1, state.subStep)
        state = ChinaSimEngine.apply(ChinaSimAction.RideChoosePlate("沪B·D8829"), state)
        assertEquals(ChinaSimFeedbackCode.RIDE_PLATE_MISMATCH, state.feedbackCode)
        state = ChinaSimEngine.apply(ChinaSimAction.RideChoosePlate(ChinaSimConstants.VIRTUAL_PLATE_ZH), state)
        assertEquals(ChinaSimLevel.AIRPORT_NIA, state.currentLevel)

        // Level 5: fake NIA phishing + Customs instant refund release
        state = ChinaSimEngine.apply(ChinaSimAction.NiaChooseFakePaid49, state)
        assertEquals(ChinaSimFeedbackCode.NIA_FAKE_PAID_PHISHING, state.feedbackCode)
        state = ChinaSimEngine.apply(ChinaSimAction.NiaChooseOfficialFree, state)
        assertEquals(1, state.subStep)
        state = ChinaSimEngine.apply(ChinaSimAction.TaxChooseSkipCustoms, state)
        assertEquals(ChinaSimFeedbackCode.TAX_CLAWBACK_TRAP, state.feedbackCode)
        state = ChinaSimEngine.apply(ChinaSimAction.TaxChoosePackCheckedFirst, state)
        assertEquals(ChinaSimFeedbackCode.TAX_CHECKED_BAG_TRAP, state.feedbackCode)
        state = ChinaSimEngine.apply(ChinaSimAction.TaxChooseCustomsBeforeBagDrop, state)
        assertTrue(state.isCompleted)
        assertEquals(5, state.clearedCount)
        assertNotNull(state.weakestLevel)
    }

    @Test
    fun quickFourCleanRunAwardsSRank() {
        var state = ChinaSimEngine.start(ChinaSimMode.QUICK_FOUR)
        state = ChinaSimEngine.advanceClock(state, 35)
        state = ChinaSimEngine.apply(ChinaSimAction.PayConfirm28, state)
        state = ChinaSimEngine.apply(ChinaSimAction.PaySplit240, state)
        state = ChinaSimEngine.apply(ChinaSimAction.HsrChoosePassportLane, state)
        state = ChinaSimEngine.apply(ChinaSimAction.HsrChoosePlatformColor(PlatformColor.GREEN), state)
        state = ChinaSimEngine.apply(ChinaSimAction.MenuActivateLens, state)
        state = ChinaSimEngine.apply(ChinaSimAction.MenuToggleTeaFee, state)
        state = ChinaSimEngine.apply(ChinaSimAction.MenuChooseSafeDish, state)
        state = ChinaSimEngine.apply(ChinaSimAction.MenuConfirmBrightFaceShown, state)
        state = ChinaSimEngine.apply(ChinaSimAction.RideChooseTail4("7392"), state)
        state = ChinaSimEngine.apply(ChinaSimAction.RideChoosePlate("沪A·D8829"), state)

        assertTrue(state.isCompleted)
        assertEquals(0, state.mistakes)
        assertEquals(ChinaSimRank.S, state.rank)
        assertNull(state.weakestLevel)
        assertEquals(4, state.clearedCount)
    }

    @Test
    fun brightFaceAllergyCardIsStrictlyPureSimplifiedChinese() {
        val zh = ChinaSimConstants.BRIGHT_FACE_ALLERGY_ZH
        assertTrue(zh.any { it.code in 0x4E00..0x9FFF })
        assertFalse(
            zh.any { ch ->
                ch.code in 0x41..0x5A ||
                    ch.code in 0x61..0x7A ||
                    ch.code in 0x3040..0x30FF ||
                    ch.code in 0xAC00..0xD7AF ||
                    ch.code in 0x0400..0x052F
            },
        )
    }

    @Test
    fun zeroPiiSanitizerAndUniversalLinkAttributionFailClosed() {
        val leakyInputs = listOf(
            "alex@example.com",
            "john.smith@company.com",
            "john.smith@company",
            "My cell is 13812345678",
            "Traveler_01 E12345678",
            "１３８１２３４５６７８",
            "alex＠example.com",
            "Ｅ１２３４５６７８",
            "６２２２０２０２１２３４５６７８",
            "138\u00AD1234\u00AD5678",
            "+1.415.555.0199",
            "+44 7700–900077",
            "6222.0202.1234.567",
            "wxid_abc12345",
            "wechat: my_handle",
            "vx: traveler99",
            "v信abc123",
            "微信号12345",
            "+86 138 1234 5678",
            "Passport E12345678",
            "Room 1204",
            "https://evil.example",
        )
        for (leaky in leakyInputs) {
            assertTrue("Expected PII block for $leaky", ChinaSimSanitizer.containsPii(leaky))
            val blocked = ChinaSimSanitizer.sanitize(leaky, leaky)
            assertTrue("Expected sanitize to block full untruncated PII: $leaky", blocked.piiBlocked)
            assertEquals("Explorer", blocked.nickname)
            assertEquals("Shanghai", blocked.departureCity)
        }

        // Code-point safe Emoji truncation (never splits UTF-16 surrogate pairs)
        val emojiNick = "🐼🍜🚄🎉🌟🚀✈️🏯🏮🎋🌸🐉🥟🍵🎊✨🎇🎆🎈🎁"
        val emojiSan = ChinaSimSanitizer.sanitize(emojiNick, "Tokyo")
        assertFalse(emojiSan.piiBlocked)
        assertEquals(18, emojiSan.nickname.codePointCount(0, emojiSan.nickname.length))
        assertFalse(emojiSan.nickname.any { Character.isHighSurrogate(it) && emojiSan.nickname.indexOf(it) == emojiSan.nickname.lastIndex })

        val stamp = ChinaSimStampSummary.make(ChinaSimEngine.start(), G2CLocale.DE, "Lukas", "Berlin")
        assertTrue(stamp.universalLinkUrl.startsWith("https://go2china.space/r/sim?"))
        assertTrue(stamp.universalLinkUrl.contains("l=de"))
        assertFalse(stamp.universalLinkUrl.contains("Lukas"))
        assertFalse(stamp.universalLinkUrl.contains("Berlin"))
        assertEquals(10, stamp.anonymousRef.length)
    }

    @Test
    fun allEightLanguagesHaveCompleteCompliantCopyAndDisclaimer() {
        for (locale in G2CLocale.entries) {
            val disclaimer = ChinaSimCopy.disclaimer(locale)
            assertTrue(disclaimer.contains("Alipay") && disclaimer.contains("WeChat") && disclaimer.contains("12306"))
            val samples = buildList {
                add(ChinaSimCopy.title(locale))
                add(ChinaSimCopy.subtitle(locale))
                add(ChinaSimCopy.lede(locale))
                add(disclaimer)
                add(ChinaSimCopy.completedHeading(locale))
                add(ChinaSimCopy.shareButton(locale))
                add(ChinaSimCopy.audioToggle(true, locale))
                add(ChinaSimCopy.audioToggle(false, locale))
                add(ChinaSimCopy.playVoice(locale))
                add(ChinaSimCopy.playAgain(locale))
                add(ChinaSimCopy.metricLevel(locale))
                add(ChinaSimCopy.metricTime(locale))
                add(ChinaSimCopy.metricScore(locale))
                add(ChinaSimCopy.metricMistakes(locale))
                add(ChinaSimCopy.l1Pay28(locale))
                add(ChinaSimCopy.l1TryCash(locale))
                add(ChinaSimCopy.l1Split240(locale))
                add(ChinaSimCopy.l1Single240(locale))
                add(ChinaSimCopy.l2MainlandIdLane(locale))
                add(ChinaSimCopy.l2PassportLane(locale))
                PlatformColor.entries.forEach { add(ChinaSimCopy.platformColorLabel(it, locale)) }
                add(ChinaSimCopy.l3LensButton(false, locale))
                add(ChinaSimCopy.l3LensButton(true, locale))
                add(ChinaSimCopy.l3TeaFeeToggle(locale))
                (0..2).forEach { add(ChinaSimCopy.l3DishDecoded(it, locale)) }
                add(ChinaSimCopy.l3ShowBrightFace(locale))
                add(ChinaSimCopy.l3BrightFaceConfirm(locale))
                add(ChinaSimCopy.l5FakePaid(locale))
                add(ChinaSimCopy.l5OfficialFree(locale))
                add(ChinaSimCopy.l5TerminalTout(locale))
                add(ChinaSimCopy.l5CustomsVerify(locale))
                add(ChinaSimCopy.l5PackChecked(locale))
                add(ChinaSimCopy.l5SkipCustoms(locale))
                add(ChinaSimCopy.nicknameLabel(locale))
                add(ChinaSimCopy.cityLabel(locale))
                add(ChinaSimCopy.piiBlockedNotice(locale))
                ChinaSimMode.entries.forEach { add(ChinaSimCopy.modeLabel(it, locale)) }
                ChinaSimLevel.entries.forEach { lv ->
                    add(ChinaSimCopy.levelTitle(lv, locale))
                    add(ChinaSimCopy.prompt(lv, 0, locale))
                    add(ChinaSimCopy.prompt(lv, 1, locale))
                }
                ChinaSimFeedbackCode.entries.forEach { add(ChinaSimCopy.feedback(it, locale)) }
            }
            for (text in samples) {
                assertTrue("Blank text for ${locale.code}", text.isNotBlank())
                val lower = text.lowercase()
                for (forbidden in G2CCopy.FORBIDDEN_COMPLIANCE_TERMS) {
                    assertFalse("Forbidden term '$forbidden' in ${locale.code}: $text", forbidden in lower)
                }
            }
            if (locale != G2CLocale.EN) {
                assertNotEquals(ChinaSimCopy.l1Pay28(G2CLocale.EN), ChinaSimCopy.l1Pay28(locale))
                assertNotEquals(ChinaSimCopy.l2PassportLane(G2CLocale.EN), ChinaSimCopy.l2PassportLane(locale))
                assertNotEquals(ChinaSimCopy.l5CustomsVerify(G2CLocale.EN), ChinaSimCopy.l5CustomsVerify(locale))
                assertNotEquals(ChinaSimCopy.playAgain(G2CLocale.EN), ChinaSimCopy.playAgain(locale))
            }
        }
    }
}
