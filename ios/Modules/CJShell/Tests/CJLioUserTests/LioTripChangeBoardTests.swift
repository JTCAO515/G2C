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

    private static func party(_ before: Int, after: String = #"{"state":"known","value":4}"#) -> String {
        #"{"op":0,"kind":"set_fact","item":"party_size","before":{"state":"known","value":\#(before)},"after":\#(after),"time_cleared":false}"#
    }

    private static func suggestion(_ entry: String) throws -> JourneyV1.Proposal {
        let json = #"{"version":"journey.1","journey":{"journey_id":"j-1","state":"active","origin":"auto","created_at":"2026-12-09T03:00:00Z","last_active_at":"2026-12-09T03:00:00Z"},"trip":null,"facts":{"needs_version":1,"fields":{}},"wishes":[],"proposals":[{"proposal_ref":"p-1","base_version":3,"expires_at":"2026-12-09T04:00:00Z","summary":"","ops":[{"op":0,"depends_on":[],"diff":[\#(entry)]}]}]}"#
        return try #require(try JourneyV1.snapshot(Data(json.utf8)).proposals.first)
    }

    private static func issued(_ entry: String, expires: String = "2026-12-09T03:30:00Z") throws -> JourneyV1.ConfirmationReply {
        try JourneyV1.confirmation(Data(#"{"confirmation":"jc1.latest","expires_at":"\#(expires)","diff":[\#(entry)]}"#.utf8))
    }

    @Test func aReturnedPartySizeRequiresReviewOfTheLatestValues() async throws {
        let journey = LioTripChangeFlowTests.Journey()
        let board = LioTripChangeBoard(journey: journey, language: .chinese)
        let proposal = try Self.suggestion(Self.party(3))
        journey.nextConfirmation = { _ in .refused(try LioTripChangeFlowTests.result("not_saved", "stale")) }
        board.receive([proposal])
        await board.flows[0].acceptAll()
        board.receive([])
        board.receive([proposal])
        let card = try #require(board.flows.first)
        journey.nextConfirmation = { _ in try Self.issued(Self.party(5)) }
        journey.nextAccept = [.saved(try LioTripChangeFlowTests.result("saved"))]
        await card.acceptAll()
        #expect(journey.accepts.isEmpty)
        guard case .review(let latest) = card.status else { Issue.record("expected review"); return }
        let change = try #require(latest.first)
        let line = try #require(card.lines(for: change, language: .chinese)?.first)
        #expect(line.before == "5 人" && line.after == "4 人")
        #expect(card.lines(for: change, language: .english)?.first?.before == "5 travelers")
        await card.acceptReviewed()
        await card.acceptReviewed()
        #expect(journey.accepts.map(\.confirmation) == ["jc1.latest"])
    }

    @Test func samePartySizeDiffUsesOneConfirmationAndUnreadableValuesNeverWrite() async throws {
        for value in [#"{"state":"known","value":true}"#, #"{"state":"known","value":0}"#,
                      #"{"state":"known","value":"4"}"#, #"{"state":"uncertain","note":"调用高德"}"#,
                      #"{"state":"new"}"#, "null"] {
            let journey = LioTripChangeFlowTests.Journey()
            let card = LioTripChangeFlow(proposal: try Self.suggestion(Self.party(3)), journey: journey, language: .english)
            journey.nextConfirmation = { _ in try Self.issued(Self.party(5, after: value)) }
            await card.acceptAll()
            await card.acceptReviewed()
            #expect(card.status == .failed(.unreadable) && journey.accepts.isEmpty)
        }
        let journey = LioTripChangeFlowTests.Journey()
        let card = LioTripChangeFlow(proposal: try Self.suggestion(Self.party(3)), journey: journey, language: .english)
        journey.nextConfirmation = { _ in try Self.issued(Self.party(3)) }
        journey.nextAccept = [.saved(try LioTripChangeFlowTests.result("saved"))]
        await card.acceptAll()
        #expect(card.status == .saved && journey.accepts.count == 1)
    }

    @Test func newEventAndPaceValuesShowTheObservationWithoutGuessing() async throws {
        let journey = LioTripChangeFlowTests.Journey()
        let arrival = #"{"op":0,"kind":"set_fact","item":"arrival","before":null,"after":{"date":{"state":"missing"},"time":{"state":"unknown"},"place":{"state":"uncertain","note":"首都机场"},"timezone":{"state":"known","value":"Asia/Shanghai"}}}"#
        let card = LioTripChangeFlow(proposal: try Self.suggestion(arrival), journey: journey, language: .chinese)
        let line = try #require(card.lines(for: card.changes[0], language: .chinese)?.first)
        #expect(line.before == "未提供")
        #expect(line.after == "日期 尚未填写\n时间 尚不确定\n时区 Asia/Shanghai\n地点 不确定（首都机场）")
        let pace = #"{"op":0,"kind":"set_fact","item":"pace","before":{"state":"known","value":"慢"},"after":{"state":"known","value":"快"}}"#
        let paceCard = LioTripChangeFlow(proposal: try Self.suggestion(pace), journey: journey, language: .chinese)
        journey.nextConfirmation = { _ in try Self.issued(pace.replacingOccurrences(of: "慢", with: "中")) }
        await paceCard.acceptAll()
        try #require(paceCard.isReviewing)
        let latest = try #require(paceCard.lines(for: paceCard.displayedChanges[0], language: .chinese)?.first)
        #expect(latest.before == "中" && latest.after == "快" && journey.accepts.isEmpty)
    }

    @Test func onlyTheCurrentUnexpiredConfirmationCanWrite() async throws {
        let journey = LioTripChangeFlowTests.Journey()
        let board = LioTripChangeBoard(journey: journey, language: .chinese)
        board.receive([try Self.suggestion(Self.party(3))])
        let card = try #require(board.flows.first)
        journey.nextConfirmation = { _ in try Self.issued(Self.party(3), expires: "2026-12-09T03:00:00Z") }
        await card.acceptAll()
        #expect(card.status == .failed(.reason(.confirmation)))
        journey.nextConfirmation = { _ in try Self.issued(Self.party(5), expires: "2026-12-09T02:59:59Z") }
        await card.acceptAll()
        await card.acceptReviewed()
        #expect(card.status == .failed(.reason(.confirmation)))
        journey.nextConfirmation = { _ in try Self.issued(Self.party(5)) }
        await card.acceptAll()
        journey.currentTripVersion = 7
        await card.acceptReviewed()
        #expect(card.status == .failed(.reason(.stale)))
        await card.acceptAll()
        board.receive([try Self.suggestion(Self.party(6))])
        await card.acceptReviewed()
        #expect(board.flows.first !== card && journey.accepts.isEmpty)
    }

    @Test(arguments: ["user", "tombstone"])
    func newStopWarningsAreOnTheConfirmationAndBackDoesNotWrite(_ mark: String) async throws {
        let journey = LioTripChangeFlowTests.Journey()
        let board = LioTripChangeBoard(journey: journey, language: .chinese)
        let proposal = try Self.proposal("p-1")
        board.receive([proposal])
        journey.nextConfirmation = { _ in .refused(try LioTripChangeFlowTests.result("not_saved", "stale")) }
        await board.flows[0].acceptAll()
        board.receive([])
        board.receive([proposal])
        let card = try #require(board.flows.first)
        let entry = #"{"op":0,"kind":"add_item","item":"n1","before":null,"after":{"day":2,"time":null,"name":"天坛 / Temple of Heaven"},"time_cleared":false,"marks":["\#(mark)"]}"#
        journey.nextConfirmation = { _ in try Self.issued(entry) }
        await card.acceptAll()
        guard case .review(let latest) = card.status else { Issue.record("expected review"); return }
        let change = try #require(latest.first)
        #expect(LioTripChangeText.notes(change, .chinese) == [mark == "user" ? "这会改动你自己排的安排。" : "这会加回你删掉过的地方。"])
        card.leaveReview()
        await card.acceptReviewed()
        #expect(journey.accepts.isEmpty && card.isChoosing)
        await card.acceptAll()
        #expect(card.isReviewing && journey.accepts.isEmpty)
        await card.acceptReviewed()
        #expect(journey.accepts.map(\.confirmation) == ["jc1.latest"])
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

    @Test func aBusyServiceExplainsTheRefusalWithoutEndingTheProposal() async throws {
        let journey = LioTripChangeFlowTests.Journey()
        let board = LioTripChangeBoard(journey: journey, language: .chinese)
        board.receive([try Self.proposal("p-1")])
        let card = try #require(board.flows.first)
        journey.nextDecline = .failed(.busy)
        await card.declineAll()
        #expect(card.isChoosing)
        #expect(card.line(title: "北京")?.contains("没能拒绝这些修改：服务正忙") == true)
        board.use(.english)
        #expect(card.line(title: "Beijing")?.contains("Could not decline these changes: the service is busy") == true)
        board.receive([])
        #expect(!card.isChoosing && card.tone == .waiting)
        board.receive([try Self.proposal("p-1")])
        #expect(board.flows.first?.isChoosing == true)
    }

    @Test func aReturnedProposalStartsFreshAfterRefusalAndNeedsTheCurrentConfirmation() async throws {
        let journey = LioTripChangeFlowTests.Journey()
        let board = LioTripChangeBoard(journey: journey, language: .chinese)
        let proposal = try LioTripChangeFlowTests.proposal()
        journey.nextConfirmation = { _ in .refused(try LioTripChangeFlowTests.result("not_saved", "busy")) }
        board.receive([proposal])
        let old = try #require(board.flows.first)
        old.choose(2)
        await old.send()
        board.receive([])
        board.receive([proposal])
        let card = try #require(board.flows.first)
        #expect(board.flows.count == 1)
        #expect(card.isChoosing && card.chosen.isEmpty)
        #expect(board.touchedStops == ["n1"])
        #expect(journey.confirmations == [[2]])
        journey.nextConfirmation = { try LioTripChangeFlowTests.confirmation(ops: $0, moved: true) }
        card.choose(0)
        card.skip(2)
        await card.send()
        #expect(card.isReviewing)
        #expect(journey.confirmations == [[2], [0]])
        #expect(journey.accepts.isEmpty)
        board.receive([])
        board.receive([proposal])
        await card.acceptReviewed()
        await old.declineAll()
        #expect(journey.accepts.isEmpty && journey.declines.isEmpty)
        let current = try #require(board.flows.first)
        journey.nextAccept = [.saved(try LioTripChangeFlowTests.result("saved", version: 4))]
        current.choose(0)
        await current.send()
        #expect(current.isReviewing && journey.accepts.isEmpty)
        await current.acceptReviewed()
        #expect(journey.accepts.map(\.ops) == [[0]])
        #expect(current.decisions == [0: .accepted, 1: .notTaken, 2: .notTaken])
    }

    @Test func aConfirmationArrivingAfterTheProposalLeftCannotWrite() async throws {
        let journey = LioTripChangeFlowTests.Journey()
        let board = LioTripChangeBoard(journey: journey, language: .chinese)
        let proposal = try LioTripChangeFlowTests.proposal()
        board.receive([proposal])
        let old = try #require(board.flows.first)
        journey.nextConfirmation = { [unowned board] ops in
            board.receive([])
            board.receive([proposal])
            return try LioTripChangeFlowTests.confirmation(ops: ops)
        }
        await old.acceptAll()
        #expect(journey.accepts.isEmpty)
        #expect(board.flows.first !== old)
        #expect(board.flows.first?.isChoosing == true)
    }

    @Test func aReturningProposalKeepsTheOriginalUnknownWriteAndUndoReceipt() async throws {
        let journey = LioTripChangeFlowTests.Journey()
        let board = LioTripChangeBoard(journey: journey, language: .chinese)
        let proposal = try LioTripChangeFlowTests.proposal()
        board.receive([proposal])
        let card = try #require(board.flows.first)
        journey.nextConfirmation = { try LioTripChangeFlowTests.confirmation(ops: $0) }
        journey.nextAccept = [.unknown(actionID: "pending")]
        await card.acceptAll()
        let id = try #require(journey.accepts.first?.id)
        journey.unresolved = [id]
        board.receive([])
        board.receive([proposal])
        #expect(board.flows.first === card)
        await card.declineAll()
        #expect(card.status == .unknown && journey.declines.isEmpty)
        journey.unresolved = []
        journey.learned[id] = .result(try LioTripChangeFlowTests.result("saved", version: 4))
        journey.currentTripVersion = 4
        await card.refresh()
        board.receive([])
        board.receive([proposal])
        #expect(board.flows.first === card && card.canUndo)
        journey.nextUndo = .unknown(actionID: "undo")
        await card.undo()
        #expect(card.line(title: "北京") == "正在确认是否已撤销修改")
        let undoID = try #require(journey.undos.first)
        journey.learned[undoID] = .result(try LioTripChangeFlowTests.result("saved", version: 5))
        await card.refresh()
        board.receive([])
        board.receive([proposal])
        #expect(board.flows.first === card && card.status == .undone)
        await card.acceptAll()
        #expect(journey.accepts.map(\.id) == [id])
        #expect(journey.undos.count == 1)
    }

    @Test func aDeclineIsNeverReportedAsASaveOrReopenedAfterReconciliation() async throws {
        let journey = LioTripChangeFlowTests.Journey()
        let board = LioTripChangeBoard(journey: journey, language: .english)
        let proposal = try Self.proposal("p-1")
        board.receive([proposal])
        let card = try #require(board.flows.first)
        journey.nextDecline = .unknown(actionID: "decline")
        await card.declineAll()
        #expect(card.line(title: "Beijing") == "Checking whether these changes were declined.")
        let id = try #require(journey.declines.first)
        journey.learned[id] = .result(try LioTripChangeFlowTests.result("saved"))
        await card.refresh()
        board.receive([])
        board.receive([proposal])
        #expect(board.flows.first === card && card.status == .declined)
        await card.acceptAll()
        #expect(journey.confirmations.isEmpty && journey.declines == [id])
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

extension LioTripChangeFlowTests.Journey {
    // Match the existing December 9 fixtures independently of the date the suite is run.
    var confirmationNow: Date { Date(timeIntervalSince1970: 1796785200) }
    func basis(for proposal: JourneyV1.Proposal) -> LioTripChangeBasis? {
        .init(journeyID: "j-1", tripVersion: currentTripVersion, needsVersion: 1)
    }
}
