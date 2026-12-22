import Foundation
import Observation
import Testing
@testable import CJLioUser

@MainActor struct LioMeRecoveryTests {
    let owner = LioProfileSetupClient.Owner(environment: UUID(), account: UUID())
    let first = LioSessionAvailability(revision: UUID(), available: true)
    let next = LioSessionAvailability(revision: UUID(), available: true)

    @Test func firstSignedInLoadInvalidatesThePlaceholder() async {
        let model = LioMeProfileModel()
        let source = LioMeProfileSource(owner: owner, load: { .init(preferredName: "A") },
                                        save: { _, wanted in wanted })
        var changes = 0
        let editable = withObservationTracking {
            model.visibleProfile(for: owner) != nil && model.editable
        } onChange: {
            MainActor.assumeIsolated { changes += 1 }
        }
        #expect(!editable)
        await model.load(source, session: first)
        #expect(model.visibleProfile(for: owner)?.preferredName == "A")
        #expect(model.editable)
        #expect(changes == 1)
    }

    @Test func switchingOwnersAndSuspendingNeverExposeThePreviousProfile() async {
        let model = LioMeProfileModel()
        let other = LioProfileSetupClient.Owner(environment: owner.environment, account: UUID())
        let original = LioMeProfileSource(owner: owner, load: { .init(preferredName: "A") },
                                          save: { _, wanted in wanted })
        await model.load(original, session: first)
        #expect(model.visibleProfile(for: other) == nil)
        let replacement = LioMeProfileSource(owner: other, load: {
            #expect(model.visibleProfile(for: other) == nil)
            #expect(model.visibleProfile(for: self.owner) == nil)
            return .init(preferredName: "B")
        }, save: { _, wanted in wanted })
        await model.load(replacement, session: next)
        #expect(model.visibleProfile(for: owner) == nil)
        #expect(model.visibleProfile(for: other)?.preferredName == "B")
        await model.load(replacement, session: .init(revision: next.revision, available: false))
        #expect(model.visibleProfile(for: other) == nil)
        #expect(!model.editable)
    }

    @Test func suspendedThenReconnectedKeepsDraftButUsesTheNewSource() async throws {
        let offline = LioSessionAvailability(revision: first.revision, available: false)
        let model = LioMeProfileModel()
        var saved = 0
        let old = LioMeProfileSource(owner: owner, load: { .init(preferredName: "A") }, save: { _, wanted in
            Issue.record("Retired source used")
            return wanted
        })
        let fresh = LioMeProfileSource(owner: owner, load: { .init(preferredName: "A") }, save: { _, wanted in
            saved += 1
            return wanted
        })
        let key = LioMeReadKey(owner: owner, session: first, active: true)
        #expect(key != LioMeReadKey(owner: owner, session: offline, active: true))
        #expect(key != LioMeReadKey(owner: owner, session: next, active: true))
        await model.load(old, session: first)
        var edit = LioMeEditSession()
        edit.take(model.profile)
        let shown = try #require(edit.opened)
        edit.draft.name = "B"
        let wanted = edit.draft.wanted(from: shown)
        await model.load(old, session: offline)
        #expect(!model.editable)
        #expect(!(await model.saveEdits(from: shown, to: wanted)))
        await model.load(fresh, session: next)
        edit.take(model.profile)
        #expect(edit.draft.name == "B" && model.isCurrent(shown))
        #expect(saved == 0)
        #expect(await model.saveEdits(from: shown, to: wanted))
        #expect(saved == 1 && model.profile?.preferredName == "B")
    }

    @Test(arguments: [false, true])
    func lateReadAndSaveCannotReplaceRestoredValues(_ fail: Bool) async throws {
        let model = LioMeProfileModel()
        let restored = next
        let fresh = LioMeProfileSource(owner: owner, load: { .init(preferredName: "fresh") },
                                       save: { _, value in value })
        let late = LioMeProfileSource(owner: owner, load: {
            await model.load(fresh, session: restored)
            if fail { throw LioProfileFailure.off }
            return .init(preferredName: "retired")
        }, save: { _, value in value })
        await model.load(late, session: first)
        #expect(model.profile?.preferredName == "fresh")
        let old = LioMeProfileSource(owner: owner, load: { .init(preferredName: "old") }, save: { _, value in
            await model.load(fresh, session: restored)
            if fail { throw LioProfileFailure.off }
            return value
        })
        await model.load(old, session: first)
        let shown = try #require(model.profile)
        #expect(!(await model.change(from: shown) { _ in .init(preferredName: "late") }))
        #expect(model.profile?.preferredName == "fresh" && model.editable && !model.saving)
        #expect(!model.failed && !model.conflicted && model.isCurrent(shown))
        #expect(!model.shouldReportFailure(for: shown))
    }

    @Test(arguments: [false, true])
    func editorReportsOnlyCurrentSaveFailures(_ reconnect: Bool) async throws {
        let model = LioMeProfileModel()
        let fresh = LioMeProfileSource(owner: owner, load: { .init(preferredName: "fresh") },
                                       save: { _, value in value })
        let restored = next
        let old = LioMeProfileSource(owner: owner, load: { .init(preferredName: "old") }, save: { _, _ in
            if reconnect { await model.load(fresh, session: restored) }
            throw LioProfileFailure.unavailable
        })
        await model.load(old, session: first)
        var edit = LioMeEditSession()
        edit.take(model.profile)
        let shown = try #require(edit.opened)
        edit.draft.name = "draft"
        #expect(!(await model.saveEdits(from: shown, to: edit.draft.wanted(from: shown))))
        edit.take(model.profile)
        #expect(edit.draft.name == "draft" && model.isCurrent(shown))
        #expect(model.shouldReportFailure(for: shown) == !reconnect)
    }

    @Test func onlyConfirmedDeletionsCanResumeFromACompleteList() throws {
        let empty = LioUnderstandingMemoryState.loaded([], complete: true)
        let read = try #require(LioMeClearReview(.awaitingList, owner: owner, action: nil))
        #expect(read.waiting(owner: owner, confirmed: nil))
        #expect(read.waiting(owner: owner, confirmed: nil, after: .failed))
        #expect(read.waiting(owner: owner, confirmed: nil, after: .loaded([], complete: false)))
        #expect(!read.waiting(owner: owner, confirmed: nil, after: empty))

        let unknown = try #require(LioMeClearReview(.stopped(remaining: nil), owner: owner, action: nil))
        #expect(unknown.waiting(owner: owner, confirmed: nil, after: empty))
        let action = Data("original".utf8)
        let lost = try #require(LioMeClearReview(.stopped(remaining: 1), owner: owner, action: action))
        #expect(lost.waiting(owner: owner, confirmed: nil, after: empty))
        #expect(lost.waiting(owner: owner, confirmed: Data("other".utf8), after: empty))
        #expect(!lost.waiting(owner: owner, confirmed: action, after: empty))
    }

    @Test func interruptedClearRequiresTheSameOriginalReceipt() throws {
        let other = LioProfileSetupClient.Owner(environment: owner.environment, account: UUID())
        let action = Data("action-A".utf8)
        let mismatch = Data("action-B".utf8)
        for count in [nil, 1, 2] {
            let review = try #require(LioMeClearReview(.stopped(remaining: count), owner: owner, action: action))
            #expect(review.waiting(owner: owner, confirmed: nil))
            #expect(review.waiting(owner: owner, confirmed: mismatch))
            #expect(!review.waiting(owner: owner, confirmed: action))
            #expect(!review.waiting(owner: other, confirmed: nil))
        }
        let unknown = try #require(LioMeClearReview(.stopped(remaining: nil), owner: owner, action: nil))
        #expect(unknown.waiting(owner: owner, confirmed: nil))
        #expect(unknown.waiting(owner: owner, confirmed: action))
        #expect(LioMeClearReview(.cleared, owner: owner, action: nil) == nil)
    }
}
