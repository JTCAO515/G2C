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
        LioMeUnderstanding.card(profile: profile, memory: state, language: .chinese)
            .map { String(decoding: $0.id, as: UTF8.self) }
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

    @Test func equivalentUnicodeSpellingsKeepDistinctRowsAndOriginalActionTargets() throws {
        let keys = ["cafe\u{301}", "café"]
        let items = LioMeUnderstanding.card(profile: profile, memory: .loaded(keys.map(memory), complete: true),
                                            language: .english)
        #expect(Set(items.map(\.id)).count == items.count)
        let rows = items.suffix(2)
        #expect(rows.map(\.id) == keys.map { Data("memory.\($0)".utf8) })
        for (item, key) in zip(rows, keys) {
            guard case .row(let row) = item else { Issue.record("Expected a memory row"); return }
            let target = try #require(row.memoryID)
            #expect(Data(target.utf8) == Data(key.utf8))
            #expect(Data(row.id.utf8) == Data("memory.\(key)".utf8))
            #expect(!LioMeUnderstanding.showsDeleteButton(row, editable: true))
        }
    }

    @Test func missingHostIsNotAConfirmedEmptyList() {
        @MainActor final class Host: LioUnderstandingMemoryControlling {
            var state = LioUnderstandingMemoryState.loading
            func appear() async {}
            func disappear() {}
            func prepareDeletion(of id: String) async -> Bool { false }
            func clearAll() async -> LioUnderstandingClearResult { .stopped(remaining: nil) }
        }

        let missing = LioUnderstandingMemoryState.forCard(nil)
        #expect(ids(nil, missing) == ["part.remembers", "failed"])
        #expect(ids(profile, missing).suffix(3) == ["answer-use", "part.remembers", "failed"])
        let host = Host()
        #expect(ids(nil, .forCard(host)) == ["part.remembers", "loading"])
        host.state = .loaded([], complete: true)
        #expect(ids(nil, .forCard(host)) == ["part.remembers", "empty"])
        host.state = .loaded([memory("a")], complete: true)
        #expect(ids(nil, .forCard(host)) == ["part.remembers", "memory.a"])
    }

    @Test func everyLineHasItsOwnIdentity() {
        let all = ids(profile, .loaded([memory("a"), memory("b")], complete: true))
        #expect(Set(all).count == all.count)
    }

    @Test func failedReadsAndEmptyResultsKeepTheSectionsIndependent() async {
        let model = LioMeProfileModel()
        await model.load(.init(load: { throw LioProfileFailure.unavailable }, save: { $0 }))
        #expect(!model.editable)
        #expect(ids(model.profile, .loaded([memory("a")], complete: true)) == ["part.remembers", "memory.a"])
        #expect(ids(model.profile, .failed) == ["part.remembers", "failed"])
        await model.load(.init(load: { LioMeProfile() }, save: { $0 }))
        #expect(model.editable)
        #expect(ids(model.profile, .loaded([], complete: true)) == ["part.remembers", "empty"])
        #expect(ids(profile, .failed).suffix(3) == ["answer-use", "part.remembers", "failed"])
    }

    @Test func cardEditorsStayReadOnlyDuringSave() async {
        let model = LioMeProfileModel()
        await model.load(.init(load: { .init(preferredName: "A") }, save: { wanted in
            #expect(LioMeCardActions.editingDisabled(profile: model, clearing: false))
            return wanted
        }))
        #expect(await model.change { _ in .init(preferredName: "B") })
        #expect(!LioMeCardActions.editingDisabled(profile: model, clearing: false))
        #expect(LioMeCardActions.editingDisabled(profile: model, clearing: true))
    }

    @Test(arguments: ["edit", "rename", "delete", "memory"])
    func memoryRequestWaitsForDismissalAndOpensTheLatestTargetOnce(_ sheet: String) throws {
        let router = LioRouter(tab: .me, toolsShown: true)
        func take(_ active: String?, afterEditing: Bool = false) -> LioRouter.MemoryRequest? {
            LioMeCardActions.takeMemoryRequest(from: router, afterEditing: afterEditing,
                                                editingProfile: active == "edit", renaming: active == "rename",
                                                deleting: active == "delete", showingMemory: active == "memory")
        }
        router.openMemory(itemID: "mem-1")
        #expect(take(sheet) == nil)
        #expect(router.memoryRequest?.itemID == "mem-1")
        router.openMemory(itemID: "mem-2")
        let latest = try #require(router.memoryRequest)
        #expect(take(sheet) == nil)
        #expect(take(nil, afterEditing: sheet == "edit") == latest)
        #expect(router.memoryRequest == nil)
        #expect(take(nil) == nil)
        let list = try #require(take(nil, afterEditing: true))
        #expect(list.itemID == nil)
    }
}
