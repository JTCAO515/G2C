import Foundation
import Testing
@testable import CJLioUser

struct LioMeUnderstandingTests {
    private func memory(_ id: String, _ text: String, _ category: String, _ seconds: TimeInterval = 0,
                        deactivated: Bool = false) -> LioUnderstandingMemoryItem {
        .init(id: id, text: text, category: category, recordedAt: Date(timeIntervalSince1970: seconds),
              deactivated: deactivated)
    }

    @Test func flagIsOffUnlessTheBuildSaysYes() {
        #expect(!LioMeUnderstandingFeature.enabled(infoValue: nil))
        #expect(!LioMeUnderstandingFeature.enabled(infoValue: ""))
        #expect(!LioMeUnderstandingFeature.enabled(infoValue: "NO"))
        #expect(LioMeUnderstandingFeature.enabled(infoValue: "YES"))
    }

    @Test func nothingKnownSaysSoAndHasNoGroups() {
        #expect(LioMeUnderstanding.groups(profile: nil, memories: [], language: .english).isEmpty)
        #expect(LioMeUnderstanding.narrative(profile: nil, memories: [], language: .english)
            == ["Lio doesn’t know anything about you yet. Tell Lio what you like when you chat."])
        #expect(LioMeUnderstanding.narrative(profile: LioMeProfile(), memories: [], language: .chinese)
            == ["Lio 还不了解你。聊天时告诉 Lio 你喜欢什么。"])
    }

    @Test(arguments: 1...12) func narrativeHasThreeToSixSentencesOnceSomethingIsKnown(count: Int) {
        let memories = (0..<count).map { memory("\($0)", "text \($0)", "category \($0)") }
        for profile in [nil, LioMeProfile(preferredName: "Emma"),
                        LioMeProfile(preferredName: "Emma", birthYearMonth: "1994-03", helpWith: ["food"], needs: ["halal"])] {
            let sentences = LioMeUnderstanding.narrative(profile: profile, memories: memories, language: .english)
            #expect((3...6).contains(sentences.count))
            #expect(sentences.last == "You can change or delete any of it below.")
        }
    }

    @Test func oneProfileFieldAloneStillMakesThreeSentences() {
        let sentences = LioMeUnderstanding.narrative(profile: LioMeProfile(preferredName: "Emma"), memories: [], language: .english)
        #expect(sentences == ["You asked to be called Emma.", "These are only saved in your account. Lio doesn’t use them when answering.",
                              "You can change or delete any of it below."])
    }

    @Test func deactivatedMemoriesAreListedButNotNarrated() {
        let items = [memory("a", "I avoid spicy food", "Food"), memory("b", "I like museums", "Interests", deactivated: true)]
        let narrative = LioMeUnderstanding.narrative(profile: nil, memories: items, language: .english).joined()
        #expect(narrative.contains("I avoid spicy food"))
        #expect(!narrative.contains("museums"))
        #expect(!narrative.contains("Interests"))
        let groups = LioMeUnderstanding.groups(profile: nil, memories: items, language: .english)
        #expect(groups.map(\.kind) == [.preferences])
        #expect(groups[0].rows.map(\.memoryID) == ["a", "b"])
        #expect(groups[0].rows.map(\.deactivated) == [false, true])
    }

    @Test func onlyDeactivatedMemoriesNarrateAsUnknown() {
        let items = [memory("b", "I like museums", "Interests", deactivated: true)]
        let narrative = LioMeUnderstanding.narrative(profile: nil, memories: items, language: .english)
        #expect(narrative.count == 1)
        #expect(!narrative[0].contains("museums"))
    }

    @Test func groupsFollowThePlanOrder() {
        let profile = LioMeProfile(preferredName: "小安", birthYearMonth: "1994-03", helpWith: ["translate"],
                                   needs: ["with_seniors", "halal", "reduced_mobility"], needsOther: "晕车")
        let groups = LioMeUnderstanding.groups(profile: profile, memories: [memory("a", "不吃辣", "饮食")], language: .chinese)
        #expect(groups.map(\.kind) == [.basics, .help, .health, .travel, .preferences])
        #expect(groups[0].rows.map(\.text) == ["称呼：小安", "出生年月：1994 年 3 月"])
        #expect(groups[2].rows.map(\.text) == ["清真", "晕车"])
        #expect(groups[3].rows.map(\.text) == ["带老人", "行动不便"])
    }

    @Test func unknownCodesAndMalformedDatesAreNotShown() {
        let profile = LioMeProfile(birthYearMonth: "1994-13", helpWith: ["future_code"], needs: ["future_need"])
        #expect(LioMeUnderstanding.groups(profile: profile, memories: [], language: .english).isEmpty)
    }

    @Test func removingARowChangesOnlyThatField() {
        let profile = LioMeProfile(preferredName: "Emma", birthYearMonth: "1994-03", helpWith: ["food", "translate"],
                                   needs: ["halal", "reduced_mobility", "other"], needsOther: "car sick")
        var expected = profile
        expected.birthYearMonth = nil
        #expect(LioMeUnderstanding.removing(.birth, from: profile) == expected)
        expected = profile
        expected.helpWith = ["translate"]
        #expect(LioMeUnderstanding.removing(.helpWith("food"), from: profile) == expected)
        expected = profile
        expected.needs = ["halal", "other"]
        #expect(LioMeUnderstanding.removing(.need("reduced_mobility"), from: profile) == expected)
        expected = profile
        expected.needs = ["halal", "reduced_mobility"]
        expected.needsOther = nil
        #expect(LioMeUnderstanding.removing(.needsOther, from: profile) == expected)
        #expect(LioMeUnderstanding.removing(.name, from: profile).preferredName == nil)
    }

    @Test func updatedAtIsTheNewestOfProfileAndMemories() {
        let items = [memory("a", "a", "c", 100), memory("b", "b", "c", 300)]
        #expect(LioMeUnderstanding.updatedAt(profile: nil, memories: []) == nil)
        #expect(LioMeUnderstanding.updatedAt(profile: nil, memories: items) == Date(timeIntervalSince1970: 300))
        #expect(LioMeUnderstanding.updatedAt(profile: LioMeProfile(updatedAt: Date(timeIntervalSince1970: 500)), memories: items)
            == Date(timeIntervalSince1970: 500))
    }

    @Test func timestampIsToTheMinuteInTheGivenTimeZone() throws {
        let date = Date(timeIntervalSince1970: 1_797_316_320)
        #expect(LioMeUnderstanding.timestamp(date, timeZone: try #require(TimeZone(identifier: "Asia/Shanghai"))) == "2026-12-15 14:32")
        #expect(LioMeUnderstanding.timestamp(date, timeZone: try #require(TimeZone(identifier: "UTC"))) == "2026-12-15 06:32")
    }

    @Test func namesAreOneToThirtyCharactersOnOneLine() {
        #expect(LioMeUnderstanding.validName("  Emma ") == "Emma")
        #expect(LioMeUnderstanding.validName("   ") == nil)
        #expect(LioMeUnderstanding.validName("a\nb") == nil)
        #expect(LioMeUnderstanding.validName(String(repeating: "安", count: 30)) != nil)
        #expect(LioMeUnderstanding.validName(String(repeating: "安", count: 31)) == nil)
    }

    @MainActor @Test func aFailedSaveKeepsWhatTheServiceLastAnswered() async {
        struct Refused: Error {}
        let model = LioMeProfileModel()
        await model.load(LioMeProfileSource(load: { LioMeProfile(preferredName: "Emma") }, save: { _ in throw Refused() }))
        #expect(model.editable)
        let saved = await model.change { var next = $0; next.preferredName = "Ann"; return next }
        #expect(!saved)
        #expect(model.failed)
        #expect(model.profile?.preferredName == "Emma")
    }

    @MainActor @Test func withoutASourceNothingIsEditable() async {
        let model = LioMeProfileModel()
        await model.load(nil)
        #expect(!model.editable)
        let saved = await model.change { $0 }
        #expect(!saved)
    }
}
