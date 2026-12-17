import Foundation
import Testing
@testable import CJLioUser

/// #3375: the profile and the saved memories in one card.
@MainActor struct LioMeOneCardTests {
    private let profile = LioMeProfile(preferredName: "Emma", birthYearMonth: "1994-03", helpWith: ["food"], needs: ["halal", "with_seniors"])

    private func memory(_ id: String) -> LioUnderstandingMemoryItem {
        LioUnderstandingMemoryItem(id: id, text: "不吃辣", category: "饮食", recordedAt: .now, deactivated: false)
    }

    private func ids(_ profile: LioMeProfile?, _ state: LioUnderstandingMemoryState) -> [String] {
        LioMeUnderstanding.card(profile: profile, memory: state, language: .chinese).map(\.id)
    }

    @Test func whatWasFilledInComesFirstThenWhatLioRemembers() {
        #expect(ids(profile, .loaded([memory("a"), memory("b")], complete: true)) == [
            "part.filledIn",
            "group.basics", "profile.name", "profile.birth",
            "group.help", "profile.help.food",
            "group.health", "profile.need.halal",
            "group.travel", "profile.need.with_seniors",
            "answer-use",
            "part.remembers", "memory.a", "memory.b",
        ])
    }

    @Test func theNotUsedLineIsAboutTheProfileOnly() throws {
        let both = ids(profile, .loaded([memory("a")], complete: true))
        #expect(try #require(both.firstIndex(of: "answer-use")) < #require(both.firstIndex(of: "part.remembers")))
        #expect(!ids(nil, .loaded([memory("a")], complete: true)).contains("answer-use"))
        #expect(!ids(LioMeProfile(), .loaded([memory("a")], complete: true)).contains("answer-use"))
        #expect(LioProfileAnswerUse.notUsed.note(.chinese) == "上面「你填的」这些只保存在你的账号里，Lio 回答时不会用到。")
        #expect(LioProfileAnswerUse.notUsed.note(.english).hasPrefix("What you filled in above"))
    }

    @Test func aProfileThatCouldNotBeShownLeavesTheMemories() {
        #expect(ids(nil, .loaded([memory("a")], complete: true)) == ["part.remembers", "memory.a"])
    }

    @Test func memoriesThatCouldNotBeShownAreNotCalledNone() {
        let shown = ids(profile, .failed)
        #expect(shown.last == "failed")
        #expect(!shown.contains("empty"))
    }

    @Test func onlyACompleteEmptyListSaysNothingIsRemembered() {
        #expect(ids(nil, .loaded([], complete: true)) == ["part.remembers", "empty"])
        #expect(ids(nil, .loaded([], complete: false)) == ["part.remembers", "loading"])
        #expect(ids(nil, .loading) == ["part.remembers", "loading"])
    }

    @Test func everyLineHasItsOwnIdentity() {
        let all = ids(profile, .loaded([memory("a"), memory("b")], complete: true))
        #expect(Set(all).count == all.count)
    }
}
