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

    @Test func onlyTheJourneysCanvasShowsTheCards() {
        let board = LioTripChangeBoard(journey: LioTripChangeFlowTests.Journey(), language: .chinese)
        #expect(LioTripChangeBoard.shown(board, onJourneyCanvas: true) === board)
        #expect(LioTripChangeBoard.shown(board, onJourneyCanvas: false) == nil, "a canvas of the phone's own")
        #expect(LioTripChangeBoard.shown(nil, onJourneyCanvas: true) == nil)
    }

    @Test func thePagesGetAStoreOnlyWithAJourneyClient() async {
        let source = LioJourneySource()
        let client = LioJourneyClient(baseURL: URL(string: "https://api-beta.go2china.space")!, isCurrent: { true },
                                      bearer: { nil }) { _ in throw URLError(.notConnectedToInternet) }
        let (store, _) = source.store(client: client, session: UUID())
        #expect(source.environmentStore(client: client) === store)
        #expect(source.environmentStore(client: nil) == nil, "the journey switch off: no client, no store, no cards")
        #expect(LioJourneySource().environmentStore(client: client) == nil, "no store built yet")
    }

    @Test func cardsFollowTheProposalsAndKeepWhatTheTravelerDid() throws {
        let board = LioTripChangeBoard(journey: LioTripChangeFlowTests.Journey(), language: .chinese)
        board.receive([try Self.proposal("p-1"), try Self.proposal("p-2", item: "n2")])
        #expect(board.flows.map(\.proposalRef) == ["p-1", "p-2"])
        #expect(board.flows.first?.summary == "加天坛")
        #expect(board.touchedStops == ["n1", "n2"])
        let first = try #require(board.flows.first)
        first.choose(0)
        // Both leave the list (decided elsewhere, expired): nothing was sent from either, so both go, the one only
        // marked on the phone too.
        board.receive([try Self.proposal("p-3", item: "n3")])
        #expect(board.flows.map(\.proposalRef) == ["p-3"])
        #expect(board.touchedStops == ["n3"])
        // The same proposal read again keeps its card (and what was marked on it).
        let third = try #require(board.flows.first)
        third.choose(0)
        board.receive([try Self.proposal("p-3", item: "n3")])
        #expect(board.flows.count == 1)
        #expect(board.flows.first === third)
        #expect(third.decisions[0] == .chosen)
    }

    @Test func aRefusedCardWhoseProposalLeftCanSendNothingMore() async throws {
        let journey = LioTripChangeFlowTests.Journey()
        journey.nextConfirmation = { _ in .refused(try LioTripChangeFlowTests.result("not_saved", "busy")) }
        let board = LioTripChangeBoard(journey: journey, language: .chinese)
        board.receive([try Self.proposal("p-1", item: "n1")])
        let flow = board.flows[0]
        await flow.acceptAll()
        #expect(flow.isChoosing, "refused while pending: it may be sent again")
        #expect(board.touchedStops == ["n1"])
        board.receive([])
        #expect(board.flows.map(\.proposalRef) == ["p-1"], "what came of the send stays on the page")
        #expect(!flow.isChoosing, "no buttons")
        #expect(board.touchedStops.isEmpty, "no outlines")
        #expect(flow.line(title: "北京") == "这条建议已经结束。还想这样改的话，请再问一次 Lio。")
        let sends = journey.confirmations
        await flow.acceptAll()
        #expect(journey.confirmations == sends, "nothing is sent again")
        #expect(flow.tone == .waiting, "not a failure of the traveler's: the suggestion is over")
    }

    @Test func aCardShownAgainWhoseProposalLeftCannotBeAccepted() async throws {
        let journey = LioTripChangeFlowTests.Journey()
        journey.nextConfirmation = { try LioTripChangeFlowTests.confirmation(ops: $0, moved: true) }
        let board = LioTripChangeBoard(journey: journey, language: .chinese)
        board.receive([try LioTripChangeFlowTests.proposal()])
        let flow = board.flows[0]
        await flow.acceptAll()
        #expect(flow.isReviewing, "the trip moved: shown again first")
        // Still unsent, so the card leaves with its proposal; one ended while shown again accepts nothing.
        flow.end()
        #expect(!flow.isReviewing)
        #expect(board.touchedStops.isEmpty)
        #expect(flow.line(title: "北京") == "这条建议已经结束。还想这样改的话，请再问一次 Lio。")
        let accepts = journey.accepts.count
        await flow.acceptReviewed()
        #expect(journey.accepts.count == accepts, "nothing is sent")
    }

    @Test func aSentCardStaysAfterItsProposalLeavesAndMarksNothing() async throws {
        let journey = LioTripChangeFlowTests.Journey()
        journey.nextConfirmation = { _ in
            try JourneyV1.confirmation(Data(#"{"confirmation":"jc1.ok","expires_at":"2026-12-10T03:00:00Z","diff":[{"op":0,"kind":"add_item","item":"n1","before":null,"after":{"day":2,"time":null,"name":"天坛 / Temple of Heaven"},"time_cleared":false}]}"#.utf8))
        }
        journey.nextAccept = [.saved(try LioTripChangeFlowTests.result("saved", version: 4))]
        let board = LioTripChangeBoard(journey: journey, language: .chinese)
        board.receive([try Self.proposal("p-1")])
        await board.flows[0].acceptAll()
        #expect(board.flows[0].status == .saved)
        #expect(board.touchedStops.isEmpty, "accepted: the trip now, no longer a suggestion")
        board.receive([])
        #expect(board.flows.map(\.proposalRef) == ["p-1"], "its result stays on the page")
    }

    @Test func aWishPutOnADayIsMarkedButARemovedWishIsNot() throws {
        let json = #"{"version":"journey.1","journey":{"journey_id":"j-1","state":"active","origin":"auto","created_at":"2026-12-09T03:00:00Z","last_active_at":"2026-12-09T03:00:00Z"},"trip":null,"facts":{"needs_version":0,"fields":{}},"wishes":[],"proposals":[{"proposal_ref":"p-w","base_version":3,"expires_at":"2026-12-09T04:00:00Z","summary":"","ops":[{"op":0,"diff":[{"op":0,"kind":"wish_to_day","item":"w-1","before":{"wish":"w-1","text":"北海"},"after":{"day":2,"time":null,"name":"北海"},"time_cleared":false}],"depends_on":[]},{"op":1,"diff":[{"op":1,"kind":"wish_remove","item":"w-2","before":{"wish":"w-2","text":"798"},"after":null,"time_cleared":false}],"depends_on":[]}]}]}"#
        let proposal = try #require(try JourneyV1.snapshot(Data(json.utf8)).proposals.first)
        let board = LioTripChangeBoard(journey: LioTripChangeFlowTests.Journey(), language: .chinese)
        board.receive([proposal])
        // "Want to go" rows are points too, with the wish id: the one put on a day is outlined there.
        #expect(board.touchedStops == ["w-1"])
    }

    @Test func theCardsSpeakThePagesLanguageRefusalsIncluded() async throws {
        let journey = LioTripChangeFlowTests.Journey()
        journey.nextConfirmation = { _ in .refused(try LioTripChangeFlowTests.result("not_saved", "expired")) }
        let board = LioTripChangeBoard(journey: journey, language: .chinese)
        board.receive([try Self.proposal("p-1")])
        await board.flows[0].acceptAll()
        #expect(board.flows[0].line(title: "北京") == "没能保存「北京」：这条建议已经过期，请再问一次 Lio")
        board.use(.english)
        #expect(board.flows[0].line(title: "Beijing")?.contains("this suggestion has expired; ask Lio again") == true)
        board.receive([try Self.proposal("p-2")])
        #expect(board.flows.last?.language == .english, "a card made later speaks it too")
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
