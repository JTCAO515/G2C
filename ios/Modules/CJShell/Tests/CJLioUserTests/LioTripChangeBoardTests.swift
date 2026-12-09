import CJTripClient
import Foundation
import Testing
@testable import CJLioUser

/// U-4 (#2839): the trip page's change cards. They follow the journey switch (reminders 719): without a store
/// nothing is drawn.
@MainActor
struct LioTripChangeBoardTests {
    private static func proposal(_ ref: String, item: String = "n1") throws -> JourneyV1.Proposal {
        let json = #"{"version":"journey.1","journey":{"journey_id":"j-1","state":"active","origin":"auto","created_at":"2026-12-09T03:00:00Z","last_active_at":"2026-12-09T03:00:00Z"},"trip":null,"facts":{"needs_version":0,"fields":{}},"wishes":[],"proposals":[{"proposal_ref":"\#(ref)","base_version":3,"expires_at":"2026-12-09T04:00:00Z","summary":"加天坛","ops":[{"op":0,"diff":[{"op":0,"kind":"add_item","item":"\#(item)","before":null,"after":{"day":2,"time":null,"name":"天坛 / Temple of Heaven"},"time_cleared":false}],"depends_on":[]}]}]}"#
        return try #require(try JourneyV1.snapshot(Data(json.utf8)).proposals.first)
    }

    @Test func withoutAJourneyThereIsNoSectionAtAll() {
        #expect(LioTripChangeBoard.make(journey: nil, language: .chinese) == nil,
                "the journey switch off: no store in the environment, nothing drawn")
    }

    @Test func cardsFollowTheProposalsAndKeepWhatTheTravelerDid() throws {
        let board = LioTripChangeBoard(journey: LioTripChangeFlowTests.Journey(), language: .chinese)
        board.receive([try Self.proposal("p-1"), try Self.proposal("p-2", item: "n2")])
        #expect(board.flows.map(\.proposalRef) == ["p-1", "p-2"])
        #expect(board.flows.first?.summary == "加天坛")
        #expect(board.touchedStops == ["n1", "n2"])
        let first = try #require(board.flows.first)
        first.choose(0)
        // Both leave the list (decided elsewhere, expired): the one the traveler touched stays, with its state.
        board.receive([try Self.proposal("p-3", item: "n3")])
        #expect(board.flows.map(\.proposalRef) == ["p-1", "p-3"])
        #expect(board.flows.first === first)
        // The same proposal read again keeps its card.
        board.receive([try Self.proposal("p-3", item: "n3")])
        #expect(board.flows.count == 2)
    }

    @Test func aDeclinedOrUndoneCardMarksNoStops() async throws {
        let journey = LioTripChangeFlowTests.Journey()
        journey.nextDecline = .saved(try LioTripChangeFlowTests.result("saved"))
        let board = LioTripChangeBoard(journey: journey, language: .chinese)
        board.receive([try Self.proposal("p-1")])
        await board.flows[0].declineAll()
        #expect(board.touchedStops.isEmpty)
    }
}
