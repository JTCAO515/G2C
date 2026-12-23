import Foundation
import Testing
@testable import CJLioUser

/// #1796 Face-to-face translation: who speaks what, what each panel shows, and the switch.
struct LioFaceToFaceTests {
    @Test func theTravellerSpeaksTheAppLanguageAndTheOtherPersonTheOther() {
        let english = LioFaceToFaceConversation(appLanguage: .english)
        #expect(english.language(of: .me) == .english)
        #expect(english.language(of: .other) == .chinese)
        #expect(english.route(for: .me) == (source: .english, target: .chinese))
        #expect(english.route(for: .other) == (source: .chinese, target: .english))
        let chinese = LioFaceToFaceConversation(appLanguage: .chinese)
        #expect(chinese.language(of: .me) == .chinese)
        #expect(chinese.route(for: .me) == (source: .chinese, target: .english))
    }

    @Test func eachPanelShowsTheLatestTurnInItsOwnLanguage() {
        var conversation = LioFaceToFaceConversation(appLanguage: .english)
        #expect(conversation.latest == nil)
        let first = conversation.add(speaker: .me, original: "Where is the station?", translated: "车站在哪里？")
        #expect(first.text(for: .me) == "Where is the station?")
        #expect(first.text(for: .other) == "车站在哪里？")
        let second = conversation.add(speaker: .other, original: "往前走。", translated: "Go straight.")
        #expect(conversation.latest == second)
        #expect(second.text(for: .me) == "Go straight.")
        #expect(second.text(for: .other) == "往前走。")
    }

    @Test func aLongConversationKeepsOnlyTheLatestTurns() {
        var conversation = LioFaceToFaceConversation(appLanguage: .english)
        for number in 0..<(LioFaceToFaceConversation.maximumTurns + 5) {
            conversation.add(speaker: number.isMultiple(of: 2) ? .me : .other, original: "o\(number)", translated: "t\(number)")
        }
        #expect(conversation.turns.count == LioFaceToFaceConversation.maximumTurns)
        #expect(conversation.turns.first?.original == "o5")
        #expect(conversation.latest?.original == "o\(LioFaceToFaceConversation.maximumTurns + 4)")
    }

    @Test func swappingLanguagesClearsTheTurnsThatWouldReadBackwards() {
        var conversation = LioFaceToFaceConversation(appLanguage: .english)
        conversation.add(speaker: .me, original: "Hello", translated: "你好")
        conversation.swapLanguages()
        #expect(conversation.turns.isEmpty)
        #expect(conversation.language(of: .me) == .chinese)
        #expect(conversation.language(of: .other) == .english)
        conversation.swapLanguages()
        #expect(conversation.language(of: .me) == .english)
    }

    @Test func everyFailureHasWordsInBothLanguages() {
        let failures: [LioTranslationFailure] = [.network, .quota, .service, .timedOut, .signInRequired, .accessDenied,
                                                 .alreadyAccepted, .noRecognizedText(.speech), .invalidRecording]
        for language in [LioLanguage.english, .chinese] {
            for failure in failures {
                #expect(!LioFaceToFaceCopy.problem(failure, language).isEmpty, "\(failure)")
            }
        }
        #expect(LioFaceToFaceCopy.problem(.network, .english) == "You're offline. Connect to the internet to translate.")
        #expect(LioFaceToFaceCopy.problem(.noRecognizedText(.speech), .chinese) == "没有听清，请再说一遍")
    }

    @Test func theToolIsOffUnlessTheBuildSaysYesAndHasAGroupAndBadge() {
        #expect(LioFaceToFaceFeature.infoKey == "G2CFaceToFaceEnabled")
        #expect(LioTool.faceToFace.identifier == "lio.tools.face-to-face")
        #expect(LioToolCatalog.groupsByTool[.faceToFace] == .talkPay)
        #expect(LioToolCatalog.badgeKeyByTool[.faceToFace] != nil)
        #expect(!LioToolCatalog.visible(.init()).contains(.faceToFace))
        var on = LioToolCatalog.Availability()
        on.enabled = [.faceToFace]
        #expect(LioToolCatalog.visible(on).contains(.faceToFace))
        #expect(LioToolCatalog.cards(on).contains(.faceToFace))
        #expect(LioTool.faceToFace.name(.chinese) == "面对面翻译")
    }

    @Test func clearingTranscriptEmptiesTurnsWithoutChangingLanguages() {
        var conversation = LioFaceToFaceConversation(appLanguage: .english)
        conversation.add(speaker: .me, original: "Where is the exit?", translated: "出口在哪里？")
        conversation.add(speaker: .other, original: "向前走。", translated: "Walk straight ahead.")
        conversation.clear()
        #expect(conversation.turns.isEmpty)
        #expect(conversation.latest == nil)
        #expect(conversation.language(of: .me) == .english)
        #expect(conversation.language(of: .other) == .chinese)
    }

    @Test func translateSurfaceHidesFaceToFaceUnlessFlagAndRelayAreActive() {
        #expect(!LioFaceToFaceFeature.enabled(infoValue: nil))
        #expect(!LioFaceToFaceFeature.enabled(infoValue: "NO"))
        #expect(!LioFaceToFaceFeature.enabled(infoValue: "$(G2C_FACE_TO_FACE_ENABLED)"))
        #expect(LioFaceToFaceFeature.enabled(infoValue: "YES"))

        // Switch off with a valid relay stays strictly on Translate.
        #expect(!LioTranslationSurfaceGate.showsFaceToFace(flagEnabled: false, hasRelay: true, onPhoneOnly: false))
        #expect(LioTranslationSurfaceGate.effectiveMode(.faceToFace, flagEnabled: false, hasRelay: true, onPhoneOnly: false) == .translate)

        // Switch on with relay == nil stays strictly on Translate.
        #expect(!LioTranslationSurfaceGate.showsFaceToFace(flagEnabled: true, hasRelay: false, onPhoneOnly: false))
        #expect(LioTranslationSurfaceGate.effectiveMode(.faceToFace, flagEnabled: true, hasRelay: false, onPhoneOnly: false) == .translate)

        // Offline / on-phone-only stays strictly on Translate even when flag and relay are present.
        #expect(!LioTranslationSurfaceGate.showsFaceToFace(flagEnabled: true, hasRelay: true, onPhoneOnly: true))
        #expect(LioTranslationSurfaceGate.effectiveMode(.faceToFace, flagEnabled: true, hasRelay: true, onPhoneOnly: true) == .translate)

        // Switch on with a valid relay enables switching while keeping Translate reachable.
        #expect(LioTranslationSurfaceGate.showsFaceToFace(flagEnabled: true, hasRelay: true, onPhoneOnly: false))
        #expect(LioTranslationSurfaceGate.effectiveMode(.faceToFace, flagEnabled: true, hasRelay: true, onPhoneOnly: false) == .faceToFace)
        #expect(LioTranslationSurfaceGate.effectiveMode(.translate, flagEnabled: true, hasRelay: true, onPhoneOnly: false) == .translate)

        // Unified Translate merges Scan while respecting Face-to-Face and offline gates.
        #expect(LioUnifiedTranslationPaneGate.availablePanes(faceToFaceEnabled: false, hasRelay: true, onPhoneOnly: false, hasScan: true) == [.translate, .scan])
        #expect(LioUnifiedTranslationPaneGate.availablePanes(faceToFaceEnabled: true, hasRelay: true, onPhoneOnly: false, hasScan: true) == [.translate, .faceToFace, .scan])
        #expect(LioUnifiedTranslationPaneGate.availablePanes(faceToFaceEnabled: true, hasRelay: true, onPhoneOnly: true, hasScan: true) == [.translate])
        #expect(LioUnifiedTranslationPaneGate.effectivePane(.scan, faceToFaceEnabled: true, hasRelay: true, onPhoneOnly: true, hasScan: true) == .translate)
        #expect(LioUnifiedTranslationPaneGate.effectivePane(.scan, faceToFaceEnabled: false, hasRelay: false, onPhoneOnly: false, hasScan: true) == .scan)
        for appLang in LioLanguage.allCases {
            #expect(!LioTranslationCopy.scanTab(appLang).isEmpty)
            #expect(!LioTranslationCopy.quickPhotoScan(appLang).isEmpty)
            #expect(!LioTranslationCopy.quickLibraryScan(appLang).isEmpty)
            #expect(!LioTranslationCopy.quickMenuScan(appLang).isEmpty)
            #expect(!LioTranslationCopy.quickScanHint(appLang).isEmpty)
        }
    }

    @Test func typedInputValidationAndSourceEchoChecksMatchContract() {
        #expect(LioFaceToFaceValidation.echoesSource(expected: "Hello", actual: "Hello"))
        #expect(!LioFaceToFaceValidation.echoesSource(expected: "Hello", actual: "Hello "))
        #expect(!LioFaceToFaceValidation.echoesSource(expected: "Hello", actual: nil))
        #expect(!LioFaceToFaceValidation.echoesSource(expected: "e\u{0301}", actual: "\u{00e9}"))

        #expect(LioFaceToFaceValidation.canSendTypedInput(
            trimmedText: "你好", enabled: true, busy: false, hasRelay: true, isCurrent: true
        ))
        #expect(!LioFaceToFaceValidation.canSendTypedInput(
            trimmedText: "", enabled: true, busy: false, hasRelay: true, isCurrent: true
        ))
        #expect(!LioFaceToFaceValidation.canSendTypedInput(
            trimmedText: "你好", enabled: false, busy: false, hasRelay: true, isCurrent: true
        ))
        #expect(!LioFaceToFaceValidation.canSendTypedInput(
            trimmedText: "你好", enabled: true, busy: true, hasRelay: true, isCurrent: true
        ))
        #expect(!LioFaceToFaceValidation.canSendTypedInput(
            trimmedText: "你好", enabled: true, busy: false, hasRelay: false, isCurrent: true
        ))
        #expect(!LioFaceToFaceValidation.canSendTypedInput(
            trimmedText: "你好", enabled: true, busy: false, hasRelay: true, isCurrent: false
        ))
        #expect(!LioFaceToFaceValidation.canSendTypedInput(
            trimmedText: "你好", enabled: true, busy: false, hasRelay: true, isCurrent: true, oppositeRecording: true
        ))
    }

    @Test func allSixNonChineseLanguagesPairBidirectionallyWithChineseAndSwapPreservesPair() {
        let nonChinese: [(LioLanguage, LioTranslationLanguage)] = [
            (.english, .english),
            (.french, .french),
            (.japanese, .japanese),
            (.russian, .russian),
            (.spanish, .spanish),
            (.korean, .korean),
        ]
        for (appLang, spoken) in nonChinese {
            var conversation = LioFaceToFaceConversation(appLanguage: appLang)
            #expect(conversation.language(of: .me) == spoken)
            #expect(conversation.language(of: .other) == .chinese)
            #expect(conversation.route(for: .me) == (source: spoken, target: .chinese))
            #expect(conversation.route(for: .other) == (source: .chinese, target: spoken))

            conversation.add(speaker: .me, original: "orig", translated: "译文")
            conversation.swapLanguages()
            #expect(conversation.turns.isEmpty)
            #expect(conversation.language(of: .me) == .chinese)
            #expect(conversation.language(of: .other) == spoken)
            #expect(conversation.route(for: .me) == (source: .chinese, target: spoken))
            #expect(conversation.route(for: .other) == (source: spoken, target: .chinese))

            conversation.swapLanguages()
            #expect(conversation.language(of: .me) == spoken)
            #expect(conversation.language(of: .other) == .chinese)
        }

        var chinese = LioFaceToFaceConversation(appLanguage: .chinese)
        #expect(chinese.language(of: .me) == .chinese)
        #expect(chinese.language(of: .other) == .english)
        chinese.swapLanguages()
        #expect(chinese.language(of: .me) == .english)
        #expect(chinese.language(of: .other) == .chinese)
    }

    @Test func faceToFaceCopyCoversAllSevenLanguagesWithoutChineseFallback() {
        let failures: [LioTranslationFailure] = [
            .network, .quota, .service, .timedOut, .signInRequired, .accessDenied,
            .alreadyAccepted, .noRecognizedText(.speech), .invalidRecording, .unreadableImage, .tooLong,
        ]
        for appLang in LioLanguage.allCases {
            let spoken = LioTranslationLanguage(appLanguage: appLang)
            #expect(!LioFaceToFaceCopy.title(appLang).isEmpty)
            #expect(!LioFaceToFaceCopy.summary(appLang).isEmpty)
            #expect(!LioFaceToFaceCopy.holdToTalk(spoken, appLang).isEmpty)
            #expect(!LioFaceToFaceCopy.holdToTalkInOwnLanguage(spoken).isEmpty)
            #expect(!LioFaceToFaceCopy.waitingForYou(appLang, spoken: spoken).isEmpty)
            #expect(!LioFaceToFaceCopy.waiting(spoken).isEmpty)
            #expect(!LioFaceToFaceCopy.listen(spoken).isEmpty)
            #expect(!LioFaceToFaceCopy.translating(appLang).isEmpty)
            #expect(!LioFaceToFaceCopy.sameDirection(appLang).isEmpty)
            #expect(!LioFaceToFaceCopy.faceEachOther(appLang).isEmpty)
            #expect(!LioFaceToFaceCopy.readingAloudOn(appLang).isEmpty)
            #expect(!LioFaceToFaceCopy.readingAloudOff(appLang).isEmpty)
            #expect(!LioFaceToFaceCopy.transcript(appLang).isEmpty)
            #expect(!LioFaceToFaceCopy.typePlaceholder(appLang).isEmpty)
            #expect(!LioFaceToFaceCopy.cancel(appLang).isEmpty)
            #expect(!LioFaceToFaceCopy.swapLanguages(appLang).isEmpty)
            #expect(!LioFaceToFaceCopy.typeInstead(appLang).isEmpty)
            #expect(!LioFaceToFaceCopy.transcriptEmpty(appLang).isEmpty)
            #expect(!LioFaceToFaceCopy.you(appLang).isEmpty)
            #expect(!LioFaceToFaceCopy.otherPerson(appLang).isEmpty)
            #expect(!LioFaceToFaceCopy.clear(appLang).isEmpty)
            for failure in failures {
                #expect(!LioFaceToFaceCopy.problem(failure, appLang).isEmpty)
            }
            if appLang != .chinese {
                #expect(LioFaceToFaceCopy.title(appLang) != LioFaceToFaceCopy.title(.chinese))
                #expect(LioFaceToFaceCopy.holdToTalkInOwnLanguage(spoken) != LioFaceToFaceCopy.holdToTalkInOwnLanguage(.chinese))
                #expect(LioFaceToFaceCopy.problem(.network, appLang) != LioFaceToFaceCopy.problem(.network, .chinese))
            }
        }
    }
}
