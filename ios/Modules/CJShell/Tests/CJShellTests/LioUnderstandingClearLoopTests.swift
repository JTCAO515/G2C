import CJLioUser
import Testing
@testable import CJShell

@MainActor struct LioUnderstandingClearLoopTests {
    @Test func deletesEverySavedMemoryOneByOne() async {
        var saved = ["a", "b", "c"], deleted: [String] = []
        let result = await LioUnderstandingClearLoop.run(remaining: { saved }, delete: { id in
            deleted.append(id); saved.removeAll { $0 == id }; return true
        })
        #expect(result == .cleared)
        #expect(deleted == ["a", "b", "c"])
    }

    @Test func nothingSavedDeletesNothing() async {
        var calls = 0
        let result = await LioUnderstandingClearLoop.run(remaining: { [] }, delete: { _ in calls += 1; return true })
        #expect(result == .cleared)
        #expect(calls == 0)
    }

    @Test func stopsAtTheFirstUnconfirmedDeletion() async {
        var saved = ["a", "b", "c"], attempted: [String] = []
        let result = await LioUnderstandingClearLoop.run(remaining: { saved }, delete: { id in
            attempted.append(id)
            guard id == "a" else { return false }
            saved.removeAll { $0 == id }; return true
        })
        #expect(result == .stopped(remaining: 2))
        #expect(attempted == ["a", "b"])
    }

    @Test func anUnreadableListIsNotReportedAsCleared() async {
        var calls = 0
        let result = await LioUnderstandingClearLoop.run(remaining: { nil }, delete: { _ in calls += 1; return true })
        #expect(result == .stopped(remaining: nil))
        #expect(calls == 0)
    }

    @Test func confirmedDeletionFollowedByUnreadableListNeedsOnlyARead() async {
        var attempted: [String] = []
        let result = await LioUnderstandingClearLoop.run(remaining: {
            attempted.isEmpty ? ["last"] : nil
        }, delete: { id in attempted.append(id); return true })
        #expect(attempted == ["last"])
        #expect(result == .awaitingList)
    }

    @Test func aDeletedMemoryThatIsListedAgainIsNotSentTwice() async {
        var attempted: [String] = []
        let result = await LioUnderstandingClearLoop.run(remaining: { ["a"] }, delete: { id in attempted.append(id); return true })
        #expect(result == .stopped(remaining: 1))
        #expect(attempted == ["a"])
    }
}
