import CJTripClient
import Foundation
import Observation

/// U-4 (#2839): the change cards of the trip page, one per pending proposal of the journey. There is no switch of its
/// own: it follows the journey (`G2CJourneyEnabled`, reminders 719). With the journey off there is no store in the
/// environment, `make(journey:)` gives nil and nothing of it is drawn.
@MainActor @Observable
final class LioTripChangeBoard {
    private(set) var flows: [LioTripChangeFlow] = []
    @ObservationIgnored private let journey: any LioTripChangeJourney
    @ObservationIgnored private var language: LioLanguage

    init(journey: any LioTripChangeJourney, language: LioLanguage) {
        self.journey = journey
        self.language = language
    }

    /// nil without a journey: the section is not drawn at all.
    static func make(journey: LioJourneyStore?, language: LioLanguage) -> LioTripChangeBoard? {
        journey.map { LioTripChangeBoard(journey: $0, language: language) }
    }

    /// The cards on the trip page: only on the journey's canvas. A canvas of the phone's own (a plan that is not the
    /// journey's Trip) never shows them: its stops are not the Trip's items.
    static func shown(_ board: LioTripChangeBoard?, onJourneyCanvas: Bool) -> LioTripChangeBoard? {
        onJourneyCanvas ? board : nil
    }

    /// The language the cards speak; the page's language changing moves every card's words, refusals included.
    func use(_ language: LioLanguage) {
        self.language = language
        for flow in flows { flow.language = language }
    }

    /// Takes the journey's pending proposals (`snapshot.proposals`, in their order). A card already on screen keeps
    /// its state; a card the traveler acted on stays (its result shown) after the proposal leaves the list; a card
    /// nobody sent leaves with its proposal (expired, or decided elsewhere), changes only marked on it included.
    func receive(_ proposals: [JourneyV1.Proposal]) {
        let pending = Set(proposals.map(\.proposalRef))
        var kept = flows.filter { pending.contains($0.proposalRef) || $0.wasSent }
        // A kept card whose proposal left can send nothing more (#2939 review): a refused one would otherwise
        // still offer its buttons and its outlines.
        for flow in kept where !pending.contains(flow.proposalRef) { flow.end() }
        let known = Set(kept.map(\.proposalRef))
        for proposal in proposals where !known.contains(proposal.proposalRef) {
            kept.append(LioTripChangeFlow(proposal: proposal, journey: journey, language: language))
        }
        flows = kept
    }

    /// The stops to mark on the day list: those of every card still to decide. Once a card is sent its changes are
    /// no longer suggestions (accepted ones are the trip now), so it marks nothing.
    var touchedStops: Set<String> {
        flows.reduce(into: Set<String>()) { result, flow in
            if flow.isChoosing || { if case .review = flow.status { true } else { false } }() {
                result.formUnion(flow.touchedStops)
            }
        }
    }
}

extension LioTripChangeFlow {
    /// Something was sent from this card (whatever came of it): its result stays on the page.
    var wasSent: Bool {
        switch status {
        case nil, .review?: decisions.values.contains { $0 == .accepted || $0 == .notTaken }
        default: true
        }
    }
}

#if os(iOS)
import SwiftUI

/// U-4 (#2839): the cards on the trip page, under its header.
struct LioTripChangeSection: View {
    let board: LioTripChangeBoard
    let tripTitle: String
    let language: LioLanguage

    var body: some View {
        if !board.flows.isEmpty {
            VStack(alignment: .leading, spacing: LioTheme.Spacing.sm) {
                ForEach(board.flows, id: \.proposalRef) { flow in
                    LioTripChangeCard(flow: flow, summary: flow.summary, tripTitle: tripTitle, language: language)
                }
            }
            .accessibilityIdentifier("lio.trip-canvas.changes")
        }
    }
}
#endif
