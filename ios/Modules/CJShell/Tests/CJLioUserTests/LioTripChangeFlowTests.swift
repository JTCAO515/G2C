import CJTripClient
import Foundation
import Testing
@testable import CJLioUser

/// U-4 (#2839): the change card's flow. Each accept asks for a confirmation first and shows the changes again when
/// the trip moved; an unknown write keeps its id; skipping everything declines the proposal; undo is the latest
/// version only.
@MainActor
struct LioTripChangeFlowTests {
    /// Op 0 adds 天坛; op 1 moves it (needs 0); op 2 renames the trip.
    static let proposalJSON = #"{"proposal_ref":"p-1","base_version":3,"expires_at":"2026-12-09T04:00:00Z","summary":"加天坛","ops":[{"op":0,"diff":[{"op":0,"kind":"add_item","item":"n1","before":null,"after":{"day":2,"time":"10:00-11:00","name":"天坛 / Temple of Heaven"},"time_cleared":false}],"depends_on":[]},{"op":1,"diff":[{"op":1,"kind":"move_item","item":"n1","before":{"day":2,"time":"10:00-11:00","name":"天坛 / Temple of Heaven"},"after":{"day":3,"time":null,"name":"天坛 / Temple of Heaven"},"time_cleared":true,"marks":["user"]}],"depends_on":[0]},{"op":2,"diff":[{"op":2,"kind":"rename_trip","before":"北京","after":"北京三日","time_cleared":false}],"depends_on":[]}]}"#

    static func proposal() throws -> JourneyV1.Proposal {
        let snapshot = #"{"version":"journey.1","journey":{"journey_id":"j-1","state":"active","origin":"auto","created_at":"2026-12-09T03:00:00Z","last_active_at":"2026-12-09T03:00:00Z"},"trip":null,"facts":{"needs_version":0,"fields":{}},"wishes":[],"proposals":[\#(proposalJSON)]}"#
        return try #require(try JourneyV1.snapshot(Data(snapshot.utf8)).proposals.first)
    }

    static func result(_ state: String, _ reason: String? = nil, version: Int? = nil) throws -> JourneyV1.WriteResult {
        let trip = version.map { #"{"trip_id":"trip-j-1","version":\#($0),"content_sha256":"\#(String(repeating: "a", count: 64))"}"# } ?? "null"
        return try JourneyV1.writeResult(Data(#"{"action_id":"x","state":"\#(state)","reason":\#(reason.map { "\"\($0)\"" } ?? "null"),"trip":\#(trip),"needs_version":null,"diff":[],"summary":""}"#.utf8))
    }

    /// A confirmation whose diff is the proposal's own ops (nothing moved) or a changed one.
    static func confirmation(ops: [Int], moved: Bool = false) throws -> JourneyV1.ConfirmationReply {
        if moved {
            let changed = #"{"confirmation":"jc1.m","expires_at":"2026-12-10T03:00:00Z","diff":[{"op":0,"kind":"add_item","item":"n1","before":null,"after":{"day":2,"time":"14:00-15:00","name":"天坛 / Temple of Heaven"},"time_cleared":false}]}"#
            return try JourneyV1.confirmation(Data(changed.utf8))
        }
        let entries = try JSONSerialization.jsonObject(with: Data(proposalJSON.utf8)) as! [String: Any]
        let rows = (entries["ops"] as! [[String: Any]]).filter { ops.contains($0["op"] as! Int) }.flatMap { $0["diff"] as! [[String: Any]] }
        let body: [String: Any] = ["confirmation": "jc1.ok", "expires_at": "2026-12-10T03:00:00Z", "diff": rows]
        return try JourneyV1.confirmation(JSONSerialization.data(withJSONObject: body))
    }

    final class Journey: LioTripChangeJourney {
        var currentTripVersion: Int?
        var unresolved: [String] = []
        var confirmations: [[Int]] = []
        var accepts: [(ops: [Int], confirmation: String, id: String)] = []
        var declines: [String] = []
        var undos: [String] = []
        var nextConfirmation: (([Int]) throws -> JourneyV1.ConfirmationReply)?
        var nextAccept: [LioJourneyStore.Outcome] = []
        var nextDecline: LioJourneyStore.Outcome = .failed(.unavailable)
        var nextUndo: LioJourneyStore.Outcome = .failed(.unavailable)
        var reconciled = 0

        func confirmation(proposalRef: String, opIDs: [Int]?) async -> Result<JourneyV1.ConfirmationReply, LioJourneyFailure> {
            confirmations.append(opIDs ?? [])
            guard let make = nextConfirmation, let reply = try? make(opIDs ?? []) else { return .failure(.unavailable) }
            return .success(reply)
        }
        func accept(proposalRef: String, opIDs: [Int], confirmation: String, actionID: String) async -> LioJourneyStore.Outcome {
            accepts.append((opIDs, confirmation, actionID))
            return nextAccept.isEmpty ? .failed(.unavailable) : nextAccept.removeFirst()
        }
        func decline(proposalRef: String, actionID: String) async -> LioJourneyStore.Outcome {
            declines.append(actionID)
            return nextDecline
        }
        func undo(actionID: String) async -> LioJourneyStore.Outcome {
            undos.append(actionID)
            return nextUndo
        }
        /// Runs while `reconcile()` is on its way (for example: the card refreshes again meanwhile).
        var duringReconcile: (@MainActor () async -> Void)?
        func reconcile() async {
            reconciled += 1
            if let hook = duringReconcile {
                duringReconcile = nil
                await hook()
            }
        }
        var learned: [String: LioJourneyStore.Settled] = [:]
        func takeSettled(_ id: String) -> LioJourneyStore.Settled? { learned.removeValue(forKey: id) }
    }

    private func flow(_ journey: Journey) throws -> LioTripChangeFlow {
        var n = 0
        return LioTripChangeFlow(proposal: try Self.proposal(), journey: journey, language: .chinese,
                                 makeID: { n += 1; return "id-\(n)" })
    }

    @Test func choosingOneTakesWhatItNeedsAndSendingAcceptsOnlyTheChosen() async throws {
        let journey = Journey()
        journey.nextConfirmation = { try Self.confirmation(ops: $0) }
        journey.nextAccept = [.saved(try Self.result("saved", version: 4))]
        journey.currentTripVersion = 4
        let flow = try flow(journey)
        flow.choose(1)
        #expect(flow.decisions == [0: .chosen, 1: .chosen, 2: .open], "the move needs the addition")
        #expect(journey.confirmations.isEmpty, "choosing sends nothing")
        await flow.send()
        #expect(journey.confirmations == [[0, 1]])
        #expect(journey.accepts.map(\.ops) == [[0, 1]])
        #expect(journey.accepts.first?.confirmation == "jc1.ok")
        #expect(flow.decisions == [0: .accepted, 1: .accepted, 2: .notTaken], "the rest ends with the proposal")
        #expect(flow.status == .saved)
        #expect(flow.line(title: "北京") == "已保存「北京」")
        #expect(flow.canUndo)
        #expect(flow.touchedStops == ["n1"])
    }

    /// U-5 (#2840): each result of saving a change reads and looks as the status table says for a trip save, in both
    /// languages. P4's `.saved`, `.unknown` and `.failed` / `.refused` are the table's done, submitted-unknown and
    /// failed; a proposal waiting for the traveler is the change card itself. `stopping` has no trip-change case.
    @Test func eachSaveResultReadsAsTheStatusTable() async throws {
        let outcomes: [(LioJourneyStore.Outcome, LioWriteState, String)] = [
            (.saved(try Self.result("saved", version: 4)), .done, ""),
            (.unknown(actionID: "id-1"), .submittedUnknown, ""),
            (.notSaved(try Self.result("not_saved", "expired")), .failed, "expired"),
            (.failed(.unavailable), .failed, ""),
        ]
        for (outcome, state, code) in outcomes {
            for language in [LioLanguage.chinese, .english] {
                let journey = Journey()
                journey.nextConfirmation = { try Self.confirmation(ops: $0) }
                journey.nextAccept = [outcome]
                let flow = try flow(journey)
                flow.language = language
                flow.choose(2)
                await flow.send()
                var reason = ""
                if case .failed(let refusal)? = flow.status { reason = refusal.text(language) }
                #expect(code.isEmpty || !reason.isEmpty, "a known code is said in words")
                #expect(flow.line(title: "北京") == LioStatusCopy.line(.tripSave, state, label: "北京", reason: reason, language))
                #expect(flow.tone == LioStatusCopy.tone(state))
            }
        }
    }

    @Test func theProposalIsSentOnceAndCannotBeChosenFromAgain() async throws {
        let journey = Journey()
        journey.nextConfirmation = { try Self.confirmation(ops: $0) }
        journey.nextAccept = [.saved(try Self.result("saved", version: 4))]
        journey.currentTripVersion = 4
        let flow = try flow(journey)
        flow.choose(2)
        await flow.send()
        #expect(!flow.isChoosing)
        flow.choose(0)
        await flow.send()
        await flow.acceptAll()
        await flow.declineAll()
        #expect(journey.accepts.count == 1)
        #expect(journey.declines.isEmpty)
        #expect(flow.decisions[0] == .notTaken)
        // Undone: the proposal stays decided; nothing opens again.
        journey.nextUndo = .saved(try Self.result("saved", version: 5))
        await flow.undo()
        #expect(flow.status == .undone)
        #expect(!flow.isChoosing)
        #expect(flow.decisions == [0: .notTaken, 1: .notTaken, 2: .accepted])
    }

    @Test func whenTheTripMovedTheChangesAreShownAgainBeforeAccepting() async throws {
        let journey = Journey()
        journey.nextConfirmation = { try Self.confirmation(ops: $0, moved: true) }
        journey.nextAccept = [.saved(try Self.result("saved", version: 5))]
        let flow = try flow(journey)
        flow.choose(0)
        await flow.send()
        guard case .review(let now) = flow.status else { Issue.record("expected review"); return }
        #expect(now.first?.entries.first?.after?.time == "14:00-15:00")
        #expect(journey.accepts.isEmpty, "nothing is accepted before the traveler looks again")
        flow.leaveReview()
        #expect(flow.status == nil)
        #expect(flow.isChoosing)
        await flow.send()
        await flow.acceptReviewed()
        #expect(journey.accepts.map(\.confirmation) == ["jc1.m"])
        #expect(flow.status == .saved)
        #expect(flow.changes.first?.entries.first?.after?.time == "14:00-15:00", "the card shows what was saved")
    }

    @Test func anUnknownWriteKeepsItsIdAndIsSettledBySendingTheSameOne() async throws {
        let journey = Journey()
        journey.nextConfirmation = { try Self.confirmation(ops: $0) }
        journey.nextAccept = [.unknown(actionID: "id-1")]
        let flow = try flow(journey)
        flow.choose(2)
        await flow.send()
        #expect(flow.status == .unknown)
        #expect(flow.line(title: "北京") == "正在确认「北京」是否已保存")
        // Tapping again while the store still does not know: nothing new is sent.
        journey.unresolved = ["id-1"]
        await flow.send()
        await flow.acceptAll()
        await flow.declineAll()
        #expect(journey.accepts.count == 1)
        #expect(journey.confirmations.count == 1)
        #expect(journey.declines.isEmpty)
        #expect(journey.reconciled == 3)
        // Settled: the same request with the same id brings back what the server recorded.
        journey.unresolved = []
        journey.nextAccept = [.saved(try Self.result("saved", version: 4))]
        await flow.refresh()
        #expect(journey.accepts.map(\.id) == ["id-1", "id-1"])
        #expect(flow.decisions[2] == .accepted)
    }

    @Test func anUnknownUndoIsSettledByWhatTheStoreLearnedNotByTheTripVersion() async throws {
        let journey = Journey()
        journey.nextConfirmation = { try Self.confirmation(ops: $0) }
        journey.nextAccept = [.saved(try Self.result("saved", version: 4))]
        journey.currentTripVersion = 4
        let flow = try flow(journey)
        await flow.acceptAll()
        journey.nextUndo = .unknown(actionID: "id-2")
        await flow.undo()
        #expect(flow.status == .unknown)
        journey.unresolved = ["id-2"]
        await flow.undo()
        #expect(journey.undos.count == 1)
        // Another write moved the trip meanwhile, but the store learned the undo was not saved.
        journey.unresolved = []
        journey.currentTripVersion = 5
        journey.learned["id-2"] = .result(try Self.result("not_saved", "undo_unavailable"))
        await flow.refresh()
        #expect(journey.undos.count == 1, "an undo is never sent again: its body names the version it undoes")
        #expect(flow.status == .undoFailed(.reason(.undoUnavailable)))
        #expect(flow.line(title: "北京") == "没能撤销这次修改：之后行程又改过，没法撤销了")
        #expect(flow.tone == .failed)
        #expect(flow.decisions.values.allSatisfy { $0 == .accepted })
    }

    @Test func anUnknownUndoTheStoreFoundSavedIsUndoneEvenIfTheReadFailed() async throws {
        let journey = Journey()
        journey.nextConfirmation = { try Self.confirmation(ops: $0) }
        journey.nextAccept = [.saved(try Self.result("saved", version: 4))]
        journey.currentTripVersion = 4
        let flow = try flow(journey)
        await flow.acceptAll()
        journey.nextUndo = .unknown(actionID: "id-2")
        await flow.undo()
        // The trip was not read again (still version 4), but the outcome was learned.
        journey.learned["id-2"] = .result(try Self.result("saved", version: 5))
        await flow.refresh()
        #expect(flow.status == .undone)
    }

    @Test func anAcceptNotFoundAfterTheWindowIsNotSavedAndMaySendAgainWithANewID() async throws {
        let journey = Journey()
        journey.nextConfirmation = { try Self.confirmation(ops: $0) }
        journey.nextAccept = [.unknown(actionID: "id-1")]
        let flow = try flow(journey)
        flow.choose(2)
        await flow.send()
        journey.learned["id-1"] = .missing
        await flow.refresh()
        #expect(flow.status == .failed(.failure(.unknownAction)))
        #expect(flow.isChoosing)
        #expect(journey.accepts.count == 1, "nothing sent again by itself")
        journey.nextAccept = [.saved(try Self.result("saved", version: 4))]
        await flow.send()
        #expect(journey.accepts.map(\.id) == ["id-1", "id-2"])
        #expect(flow.status == .saved)
    }

    @Test func anAcceptTheStoreLearnedIsShownWithoutSendingAgain() async throws {
        let journey = Journey()
        journey.nextConfirmation = { try Self.confirmation(ops: $0) }
        journey.nextAccept = [.unknown(actionID: "id-1")]
        let flow = try flow(journey)
        flow.choose(2)
        await flow.send()
        journey.learned["id-1"] = .result(try Self.result("saved", version: 4))
        await flow.refresh()
        #expect(journey.accepts.count == 1)
        #expect(flow.decisions[2] == .accepted)
        #expect(flow.status == .saved)
    }

    @Test func twoRefreshesAtOnceSendNothingTwiceAndDoNotStick() async throws {
        let journey = Journey()
        journey.nextConfirmation = { try Self.confirmation(ops: $0) }
        journey.nextAccept = [.unknown(actionID: "id-1")]
        let flow = try flow(journey)
        flow.choose(2)
        await flow.send()
        journey.nextAccept = [.saved(try Self.result("saved", version: 4))]
        journey.duringReconcile = { await flow.refresh() }
        await flow.refresh()
        #expect(journey.reconciled == 1, "the second refresh waits for the first")
        #expect(journey.accepts.count == 2, "sent again once, with the same id")
        #expect(flow.status == .saved)
    }

    @Test func skippingEverythingThenSendingDeclinesTheProposal() async throws {
        let journey = Journey()
        journey.nextDecline = .saved(try Self.result("saved"))
        let flow = try flow(journey)
        flow.skip(0)
        #expect(flow.decisions[1] == .skipped, "the move needs the addition")
        await flow.send()
        #expect(journey.declines.isEmpty, "op 2 is still to decide")
        flow.skip(2)
        await flow.send()
        #expect(journey.declines == ["id-1"])
        #expect(flow.status == .declined)
        #expect(flow.decisions.values.allSatisfy { $0 == .notTaken })
        #expect(flow.touchedStops.isEmpty)
    }

    @Test func skippingAChangeTakesWhatNeedsItThroughAnotherOne() async throws {
        let json = #"{"version":"journey.1","journey":{"journey_id":"j-1","state":"active","origin":"auto","created_at":"2026-12-09T03:00:00Z","last_active_at":"2026-12-09T03:00:00Z"},"trip":null,"facts":{"needs_version":0,"fields":{}},"wishes":[],"proposals":[{"proposal_ref":"p-2","base_version":1,"expires_at":"2026-12-09T04:00:00Z","summary":"","ops":[{"op":0,"diff":[],"depends_on":[]},{"op":1,"diff":[],"depends_on":[0]},{"op":2,"diff":[],"depends_on":[1]},{"op":3,"diff":[],"depends_on":[]}]}]}"#
        let proposal = try #require(try JourneyV1.snapshot(Data(json.utf8)).proposals.first)
        let flow = LioTripChangeFlow(proposal: proposal, journey: Journey(), language: .chinese)
        flow.choose(2)
        #expect(flow.chosen == [0, 1, 2], "op 2 needs op 1, which needs op 0")
        flow.skip(0)
        #expect(flow.decisions == [0: .skipped, 1: .skipped, 2: .skipped, 3: .open])
        flow.reset(1)
        #expect(flow.decisions[1] == .open)
    }

    @Test func aChangeWithNoDiffInTheConfirmationIsNotTakenAsMoved() async throws {
        let journey = Journey()
        journey.nextConfirmation = { _ in
            try JourneyV1.confirmation(Data(#"{"confirmation":"jc1.e","expires_at":"2026-12-10T03:00:00Z","diff":[]}"#.utf8))
        }
        journey.nextAccept = [.saved(try Self.result("saved", version: 4))]
        let json = #"{"version":"journey.1","journey":{"journey_id":"j-1","state":"active","origin":"auto","created_at":"2026-12-09T03:00:00Z","last_active_at":"2026-12-09T03:00:00Z"},"trip":null,"facts":{"needs_version":0,"fields":{}},"wishes":[],"proposals":[{"proposal_ref":"p-3","base_version":1,"expires_at":"2026-12-09T04:00:00Z","summary":"","ops":[{"op":0,"diff":[],"depends_on":[]}]}]}"#
        let proposal = try #require(try JourneyV1.snapshot(Data(json.utf8)).proposals.first)
        let flow = LioTripChangeFlow(proposal: proposal, journey: journey, language: .chinese)
        await flow.acceptAll()
        #expect(flow.status == .saved)
    }

    @Test func undoIsOnlyForTheLatestVersion() async throws {
        let journey = Journey()
        journey.nextConfirmation = { try Self.confirmation(ops: $0) }
        journey.nextAccept = [.saved(try Self.result("saved", version: 4))]
        journey.currentTripVersion = 4
        let flow = try flow(journey)
        await flow.acceptAll()
        #expect(journey.accepts.map(\.ops) == [[0, 1, 2]])
        journey.currentTripVersion = 5
        #expect(!flow.canUndo, "the trip changed since")
        await flow.undo()
        #expect(journey.undos.isEmpty)
        journey.currentTripVersion = 4
        journey.nextUndo = .saved(try Self.result("saved", version: 5))
        await flow.undo()
        #expect(journey.undos.count == 1)
        #expect(flow.status == .undone)
        #expect(flow.line(title: "北京") == "已撤销，行程回到修改之前的样子。")
    }

    @Test func aRefusalIsSaidInTheTravelersWordsAndTheChoiceStays() async throws {
        let journey = Journey()
        journey.nextConfirmation = { try Self.confirmation(ops: $0) }
        journey.nextAccept = [.notSaved(try Self.result("not_saved", "expired"))]
        let flow = try flow(journey)
        flow.choose(2)
        await flow.send()
        #expect(flow.status == .failed(.reason(.expired)))
        #expect(flow.line(title: "北京") == "没能保存「北京」：这条建议已经过期，请再问一次 Lio")
        #expect(flow.tone == .failed)
        #expect(flow.isChoosing, "not saved: the traveler may send again")
        #expect(flow.decisions[2] == .chosen)
        // An unknown reason code is never shown.
        #expect(LioTripChangeFlow.reason(.other("weird_code"), .chinese).isEmpty)
        #expect(LioTripChangeFlow.reason(nil, .english).isEmpty)
    }

    @Test func eachChangeReadsAsWhatItWasAndWhatItBecomes() throws {
        let changes = LioTripChange.changes(of: try Self.proposal())
        let add = LioTripChangeText.line(try #require(changes[0].entries.first), .chinese)
        #expect(add == .init(title: "加一站", before: nil, after: "第 2 天 · 10:00-11:00 · 天坛"))
        let move = LioTripChangeText.line(try #require(changes[1].entries.first), .english)
        #expect(move == .init(title: "Move a stop", before: "Day 2 · 10:00-11:00 · Temple of Heaven", after: "Day 3 · Temple of Heaven"))
        let rename = LioTripChangeText.line(try #require(changes[2].entries.first), .chinese)
        #expect(rename == .init(title: "改行程名", before: "北京", after: "北京三日"))
        #expect(LioTripChangeText.notes(changes[1], .chinese) == ["这会改动你自己排的安排。", "要和这张卡上的另一项一起改。"])
        #expect(LioTripChangeText.notes(changes[2], .chinese).isEmpty)
    }
}
