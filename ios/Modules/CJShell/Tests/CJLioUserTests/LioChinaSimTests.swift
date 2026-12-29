import Foundation
import Testing
@testable import CJLioUser

/// Build 111-A (#B05 China Sim) test suite:
/// - Deterministic 5-level & quick 4-level state machine coverage
/// - ¥240 split fee rescue (¥7.20 saved), 12306 passport gate + 5-color marker,
///   Lio lens + ¥8 fee removal + pure Simplified Chinese BrightFace red line,
///   ride tail-4 & plate check, fake NIA phishing rejection & Customs instant refund release
/// - Zero-PII stamp sanitizer & non-PII Universal Link attribution
/// - Complete 8-language (`en/zh-Hans/fr/ja/ru/es/ko/de`) copy symmetry, disclaimer & registry metadata
struct LioChinaSimTests {
    private static func containsHan(_ text: String) -> Bool {
        text.unicodeScalars.contains { (0x4E00...0x9FFF).contains($0.value) }
    }

    private static func containsNonChineseScript(_ text: String) -> Bool {
        text.unicodeScalars.contains { s in
            (0x41...0x5A).contains(s.value)
                || (0x61...0x7A).contains(s.value)
                || (0x3040...0x30FF).contains(s.value)
                || (0xAC00...0xD7AF).contains(s.value)
                || (0x0400...0x052F).contains(s.value)
        }
    }

    @Test func fullFiveLevelPlaythroughCoversEveryTrapAndBonus() {
        var state = LioChinaSimEngine.start(mode: .fullFive)
        #expect(state.levels.count == 5)
        #expect(state.currentLevel == .breakfastScanPay)
        #expect(!state.isCompleted)

        // Level 1: cash trap -> ¥28 QR -> single ¥240 trap -> ¥120+¥120 split Easter egg
        state = LioChinaSimEngine.apply(.payTryCash, to: state)
        #expect(state.mistakes == 1)
        #expect(state.feedbackCode == .payCashNoChange)

        state = LioChinaSimEngine.apply(.payConfirm28, to: state)
        #expect(state.subStep == 1)
        #expect(state.voiceSubtitleZH == LioChinaSimConstants.breakfastVoiceZH)

        state = LioChinaSimEngine.apply(.paySingle240, to: state)
        #expect(state.mistakes == 2)
        #expect(state.feedbackCode == .pay240FeeTrap)

        state = LioChinaSimEngine.apply(.paySplit240, to: state)
        #expect(state.splitFeeSavedRMB == LioChinaSimConstants.feeSavedRMB)
        #expect(state.records[.breakfastScanPay]?.completed == true)
        #expect(state.records[.breakfastScanPay]?.bonusUnlocked == true)
        #expect(state.currentLevel == .highSpeedRailGate)

        // Level 2: Mainland ID blocked -> Passport lane -> wrong color -> Green marker
        state = LioChinaSimEngine.apply(.hsrChooseMainlandIDLane, to: state)
        #expect(state.feedbackCode == .hsrMainlandIDBlocked)
        state = LioChinaSimEngine.apply(.hsrChoosePassportLane, to: state)
        #expect(state.subStep == 1)
        state = LioChinaSimEngine.apply(.hsrChoosePlatformColor(.blue), to: state)
        #expect(state.feedbackCode == .hsrWrongColorZone)
        state = LioChinaSimEngine.apply(.hsrChoosePlatformColor(.green), to: state)
        #expect(state.records[.highSpeedRailGate]?.completed == true)
        #expect(state.currentLevel == .tableMenuDecode)

        // Level 3: blind pick blocked -> Lio lens -> peanut/lard traps -> ¥8 fee guard -> BrightFace
        state = LioChinaSimEngine.apply(.menuChooseSafeDish, to: state)
        #expect(state.feedbackCode == .menuUseLensFirst)
        state = LioChinaSimEngine.apply(.menuActivateLens, to: state)
        #expect(state.menuLensActive)
        state = LioChinaSimEngine.apply(.menuChoosePeanutDish, to: state)
        #expect(state.feedbackCode == .menuPeanutTrap)
        state = LioChinaSimEngine.apply(.menuChooseLardDish, to: state)
        #expect(state.feedbackCode == .menuLardTrap)
        state = LioChinaSimEngine.apply(.menuChooseSafeDish, to: state)
        #expect(state.feedbackCode == .menuTeaFeeStillChecked)
        state = LioChinaSimEngine.apply(.menuToggleTeaFee, to: state)
        #expect(state.menuTeaFeeRemoved)
        state = LioChinaSimEngine.apply(.menuChooseSafeDish, to: state)
        #expect(state.subStep == 1)
        state = LioChinaSimEngine.apply(.menuConfirmBrightFaceShown, to: state)
        #expect(state.menuBrightFaceShown)
        #expect(state.records[.tableMenuDecode]?.completed == true)
        #expect(state.currentLevel == .rideTailCode)

        // Level 4: tail-4 code & virtual plate
        state = LioChinaSimEngine.apply(.rideChooseTail4("3729"), to: state)
        #expect(state.feedbackCode == .rideTail4Mismatch)
        state = LioChinaSimEngine.apply(.rideChooseTail4(LioChinaSimConstants.virtualTail4), to: state)
        #expect(state.subStep == 1)
        state = LioChinaSimEngine.apply(.rideChoosePlate("沪B·D8829"), to: state)
        #expect(state.feedbackCode == .ridePlateMismatch)
        state = LioChinaSimEngine.apply(.rideChoosePlate(LioChinaSimConstants.virtualPlateZH), to: state)
        #expect(state.records[.rideTailCode]?.completed == true)
        #expect(state.currentLevel == .airportTaxAndNia)

        // Level 5: fake NIA phishing + Customs instant refund release
        state = LioChinaSimEngine.apply(.niaChooseFakePaid49, to: state)
        #expect(state.feedbackCode == .niaFakePaidPhishing)
        state = LioChinaSimEngine.apply(.niaChooseTerminalTout, to: state)
        #expect(state.feedbackCode == .niaTerminalTout)
        state = LioChinaSimEngine.apply(.niaChooseOfficialFree, to: state)
        #expect(state.subStep == 1)
        state = LioChinaSimEngine.apply(.taxChooseSkipCustoms, to: state)
        #expect(state.feedbackCode == .taxClawbackTrap)
        state = LioChinaSimEngine.apply(.taxChoosePackCheckedFirst, to: state)
        #expect(state.feedbackCode == .taxCheckedBagTrap)
        state = LioChinaSimEngine.apply(.taxChooseCustomsBeforeBagDrop, to: state)
        #expect(state.isCompleted)
        #expect(state.clearedCount == 5)
        #expect(state.weakestLevel != nil)
    }

    @Test func quickFourLevelCleanPlayAwardsSRank() {
        var state = LioChinaSimEngine.start(mode: .quickFour)
        #expect(state.levels.count == 4)
        state = LioChinaSimEngine.advanceClock(state, by: 30)
        state = LioChinaSimEngine.apply(.payConfirm28, to: state)
        state = LioChinaSimEngine.apply(.paySplit240, to: state)
        state = LioChinaSimEngine.apply(.hsrChoosePassportLane, to: state)
        state = LioChinaSimEngine.apply(.hsrChoosePlatformColor(.green), to: state)
        state = LioChinaSimEngine.apply(.menuActivateLens, to: state)
        state = LioChinaSimEngine.apply(.menuToggleTeaFee, to: state)
        state = LioChinaSimEngine.apply(.menuChooseSafeDish, to: state)
        state = LioChinaSimEngine.apply(.menuConfirmBrightFaceShown, to: state)
        state = LioChinaSimEngine.apply(.rideChooseTail4("7392"), to: state)
        state = LioChinaSimEngine.apply(.rideChoosePlate("沪A·D8829"), to: state)

        #expect(state.isCompleted)
        #expect(state.mistakes == 0)
        #expect(state.rank == .s)
        #expect(state.weakestLevel == nil)
        #expect(state.clearedCount == 4)
    }

    @Test func brightFaceAllergyCardIsStrictlyPureSimplifiedChinese() {
        let zh = LioChinaSimConstants.brightFaceAllergyZH
        #expect(Self.containsHan(zh))
        #expect(!Self.containsNonChineseScript(zh))
        #expect(zh.contains("花生") && zh.contains("猪油"))
    }

    @Test func zeroPIISanitizerAndAttributionURLFailClosed() {
        for sample in [
            "alex@example.com",
            "john.smith@company.com",
            "john.smith@company",
            "My cell is 13812345678",
            "Traveler_01 E12345678",
            "１３８１２３４５６７８",
            "alex＠example.com",
            "Ｅ１２３４５６７８",
            "６２２２０２０２１２３４５６７８",
            "138\u{00AD}1234\u{00AD}5678",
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
            "我的护照号12345678",
            "https://evil.example",
        ] {
            #expect(LioChinaSimSanitizer.containsPII(sample), "Should block PII: \(sample)")
            let san = LioChinaSimSanitizer.sanitize(nickname: sample, city: sample)
            #expect(san.piiBlocked, "Must block untruncated PII before slicing: \(sample)")
            #expect(san.nickname == "Explorer")
            #expect(san.departureCity == "Shanghai")
        }

        let clean = LioChinaSimSanitizer.sanitize(nickname: "Lukas", city: "Berlin")
        #expect(!clean.piiBlocked)
        #expect(clean.nickname == "Lukas")
        #expect(clean.departureCity == "Berlin")

        // Emoji truncation safety
        let emojiSan = LioChinaSimSanitizer.sanitize(nickname: "🐼🍜🚄🎉🌟🚀✈️🏯🏮🎋🌸🐉🥟🍵🎊✨🎇🎆🎈", city: "Tokyo")
        #expect(!emojiSan.piiBlocked)
        #expect(emojiSan.nickname.count == 18)

        let state = LioChinaSimEngine.start(mode: .fullFive)
        let stamp = LioChinaSimStampSummary.make(from: state, language: .german, rawNickname: "Lukas", rawCity: "Berlin")
        #expect(stamp.universalLinkURL.hasPrefix("https://go2china.space/r/sim?"))
        #expect(stamp.universalLinkURL.contains("l=de"))
        #expect(!stamp.universalLinkURL.contains("Lukas"))
        #expect(!stamp.universalLinkURL.contains("Berlin"))
        #expect(stamp.anonymousRef.count == 10)
    }

    @Test func allEightLanguagesAreCompleteDistinctAndCarryTrademarkDisclaimer() {
        #expect(LioTool.chinaSim.identifier == "lio.tools.china-sim")
        #expect(LioToolRegistry.chinaSimEntry.tool == .chinaSim)

        for language in LioLanguage.allCases {
            #expect(!LioTool.chinaSim.name(language).isEmpty)
            #expect(!LioTool.chinaSim.summary(language).isEmpty)
            #expect(!LioChinaSimCopy.introLede(language).isEmpty)
            let disclaimer = LioChinaSimCopy.disclaimer(language)
            #expect(disclaimer.contains("Alipay") && disclaimer.contains("WeChat") && disclaimer.contains("12306"))

            for level in LioChinaSimLevel.allCases {
                #expect(!LioChinaSimCopy.levelTitle(level, language).isEmpty)
                #expect(!LioChinaSimCopy.prompt(for: level, subStep: 0, language).isEmpty)
                #expect(!LioChinaSimCopy.prompt(for: level, subStep: 1, language).isEmpty)
            }
            for code in LioChinaSimFeedbackCode.allCases {
                #expect(!LioChinaSimCopy.feedback(code, language).isEmpty)
            }
            for color in LioChinaSimPlatformColor.allCases {
                #expect(!LioChinaSimCopy.platformColorLabel(color, language).isEmpty)
            }
            for rank in LioChinaSimRank.allCases {
                #expect(!LioChinaSimCopy.rankHeadline(rank, language).isEmpty)
            }
            if language != .english {
                #expect(LioChinaSimCopy.introLede(language) != LioChinaSimCopy.introLede(.english))
                #expect(LioChinaSimCopy.completedHeading(language) != LioChinaSimCopy.completedHeading(.english))
            }
        }
    }
}
