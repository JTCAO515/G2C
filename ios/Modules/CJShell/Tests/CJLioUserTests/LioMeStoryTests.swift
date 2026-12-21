import Foundation
import Testing
@testable import CJLioUser

@MainActor struct LioMeStoryTests {
    @Test func onlyKnownFieldsAndApproximateAge() throws {
        let now = try Date("2026-06-15T12:00:00Z", strategy: .iso8601)
        let profile = LioMeProfile(birthYearMonth: "1990-07", helpWith: ["translate", "unknown"])
        let text = LioMeUnderstanding.paragraphs(profile: profile, memories: [], language: .english, now: now)
        #expect(text == ["You’re about 35.", "You’d like my help with translation."])
        let birthdayMonth = LioMeProfile(birthYearMonth: "1990-06")
        #expect(LioMeUnderstanding.paragraphs(profile: birthdayMonth, memories: [], language: .english,
                                             now: now) == ["You’re about 35."])
        let future = LioMeProfile(birthYearMonth: "2026-07", needs: ["unknown"])
        #expect(LioMeUnderstanding.paragraphs(profile: future, memories: [], language: .chinese, now: now).isEmpty)
    }

    @Test func unknownSubjectsAndDisabledItemsStayOutOfTheStory() {
        let fullText = String(repeating: "不要辣。", count: 80)
        let items = [
            LioUnderstandingMemoryItem(id: "a", text: "private", category: "", recordedAt: .now, deactivated: false),
            LioUnderstandingMemoryItem(id: "b", text: "paused", category: "", recordedAt: .now, deactivated: true,
                                       personalLongTerm: true),
            LioUnderstandingMemoryItem(id: "c", text: fullText, category: "", recordedAt: .now, deactivated: false,
                                       personalLongTerm: true)
        ]
        #expect(LioMeUnderstanding.paragraphs(profile: nil, memories: items, language: .chinese) == ["你说过「\(fullText)」"])
    }

    @Test func unavailableProfileIsNotAnEmptyProfile() async {
        let model = LioMeProfileModel()
        await model.load(LioMeProfileSource(load: { throw LioProfileFailure.unavailable }, save: { $0 }))
        #expect(model.readFailed)
        #expect(model.profile == nil)
        await model.load(LioMeProfileSource(load: { LioMeProfile() }, save: { $0 }))
        #expect(!model.readFailed)
        #expect(model.profile != nil)
    }

    @Test func onlySavedChangesReachTheStoryAndOnlyForTheOwner() async throws {
        let owner = LioProfileSetupClient.Owner(environment: UUID(), account: UUID())
        let model = LioMeProfileModel()
        let source = LioMeProfileSource(owner: owner, load: { .init(helpWith: ["translate"]) },
                                        save: { _, next in next })
        await model.load(source)
        let shown = try #require(model.visibleProfile(for: owner))
        var draft = LioMeProfileDraft(shown)
        draft.help = ["food"]
        #expect(model.visibleProfile(for: owner) == shown)
        let saved = await model.saveEdits(from: shown, to: draft.wanted(from: shown))
        #expect(saved)
        #expect(LioMeUnderstanding.paragraphs(profile: model.visibleProfile(for: owner), memories: [],
                                             language: .english) == ["You’d like my help with food recommendations."])
        #expect(model.visibleProfile(for: nil) == nil)
    }
}
