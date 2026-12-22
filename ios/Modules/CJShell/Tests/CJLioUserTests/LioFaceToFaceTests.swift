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
}
