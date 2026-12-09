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
        func reconcile() async { reconciled += 1 }
    }

    private func flow(_ journey: Journey) throws -> LioTripChangeFlow {
        var n = 0
        return LioTripChangeFlow(proposal: try Self.proposal(), journey: journey, language: .chinese,
                                 makeID: { n += 1; return "id-\(n)" })
    }

    @Test func acceptingOneTakesWhatItNeedsAfterAConfirmation() async throws {
        let journey = Journey()
        journey.nextConfirmation = { try Self.confirmation(ops: $0) }
        journey.nextAccept = [.saved(try Self.result("saved", version: 4))]
        journey.currentTripVersion = 4
        let flow = try flow(journey)
        await flow.accept(1)
        #expect(journey.confirmations == [[0, 1]], "the move needs the addition")
        #expect(journey.accepts.map(\.ops) == [[0, 1]])
        #expect(journey.accepts.first?.confirmation == "jc1.ok")
        #expect(flow.decisions == [0: .accepted, 1: .accepted, 2: .open])
        #expect(flow.status == .saved)
        #expect(flow.line(title: "北京") == "已保存「北京」")
        #expect(flow.canUndo)
        #expect(flow.touchedStops == ["n1"])
    }

    @Test func whenTheTripMovedTheChangesAreShownAgainBeforeAccepting() async throws {
        let journey = Journey()
        journey.nextConfirmation = { try Self.confirmation(ops: $0, moved: true) }
        journey.nextAccept = [.saved(try Self.result("saved", version: 5))]
        let flow = try flow(journey)
        await flow.accept(0)
        guard case .review(let now) = flow.status else { Issue.record("expected review"); return }
        #expect(now.first?.entries.first?.after?.time == "14:00-15:00")
        #expect(journey.accepts.isEmpty, "nothing is accepted before the traveler looks again")
        await flow.acceptReviewed()
        #expect(journey.accepts.map(\.confirmation) == ["jc1.m"])
        #expect(flow.status == .saved)
    }

    @Test func anUnknownWriteKeepsItsIdAndIsSettledBySendingTheSameOne() async throws {
        let journey = Journey()
        journey.nextConfirmation = { try Self.confirmation(ops: $0) }
        journey.nextAccept = [.unknown(actionID: "id-1")]
        let flow = try flow(journey)
        await flow.accept(2)
        #expect(flow.status == .unknown)
        #expect(flow.line(title: "北京") == "正在确认「北京」是否已保存")
        // Tapping again while the store still does not know: nothing new is sent.
        journey.unresolved = ["id-1"]
        await flow.accept(2)
        await flow.acceptAll()
        #expect(journey.accepts.count == 1)
        #expect(journey.confirmations.count == 1)
        #expect(journey.reconciled == 2)
        // Settled: the same request with the same id brings back what the server recorded.
        journey.unresolved = []
        journey.nextAccept = [.saved(try Self.result("saved", version: 4))]
        await flow.refresh()
        #expect(journey.accepts.map(\.id) == ["id-1", "id-1"])
        #expect(flow.decisions[2] == .accepted)
    }

    @Test func skippingEverythingDeclinesTheProposalAndTakesDependentsAlong() async throws {
        let journey = Journey()
        journey.nextDecline = .saved(try Self.result("saved"))
        let flow = try flow(journey)
        await flow.skip(0)
        #expect(flow.decisions[1] == .skipped, "the move needs the addition")
        #expect(journey.declines.isEmpty)
        await flow.skip(2)
        #expect(journey.declines == ["id-1"])
        #expect(flow.status == .declined)
        #expect(flow.touchedStops.isEmpty)
    }

    @Test func skippingTheRestAfterAnAcceptDeclinesNothing() async throws {
        let journey = Journey()
        journey.nextConfirmation = { try Self.confirmation(ops: $0) }
        journey.nextAccept = [.saved(try Self.result("saved", version: 4))]
        let flow = try flow(journey)
        await flow.accept(2)
        await flow.skip(0)
        #expect(journey.declines.isEmpty)
        #expect(flow.open.isEmpty)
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
        journey.currentTripVersion = 4
        journey.nextUndo = .saved(try Self.result("saved", version: 5))
        await flow.undo()
        #expect(journey.undos.count == 1)
        #expect(flow.status == .undone)
        #expect(flow.decisions.values.allSatisfy { $0 == .open })
    }

    @Test func aRefusalIsSaidInTheTravelersWords() async throws {
        let journey = Journey()
        journey.nextConfirmation = { try Self.confirmation(ops: $0) }
        journey.nextAccept = [.notSaved(try Self.result("not_saved", "expired"))]
        let flow = try flow(journey)
        await flow.accept(2)
        #expect(flow.status == .failed(reason: "这条建议已经过期，请再问一次 Lio"))
        #expect(flow.line(title: "北京") == "没能保存「北京」：这条建议已经过期，请再问一次 Lio")
        #expect(flow.tone == .failed)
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
