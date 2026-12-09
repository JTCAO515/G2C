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
    @ObservationIgnored private let language: LioLanguage

    init(journey: any LioTripChangeJourney, language: LioLanguage) {
        self.journey = journey
        self.language = language
    }

    /// nil without a journey: the section is not drawn at all.
    static func make(journey: LioJourneyStore?, language: LioLanguage) -> LioTripChangeBoard? {
        journey.map { LioTripChangeBoard(journey: $0, language: language) }
    }

    /// Takes the journey's pending proposals (`snapshot.proposals`, in their order). A card already on screen keeps
    /// its state; a card the traveler acted on stays (its result shown) after the proposal leaves the list; a card
    /// nobody touched leaves with its proposal (expired, or decided elsewhere).
    func receive(_ proposals: [JourneyV1.Proposal]) {
        let pending = Set(proposals.map(\.proposalRef))
        var kept = flows.filter { pending.contains($0.proposalRef) || $0.wasActedOn }
        let known = Set(kept.map(\.proposalRef))
        for proposal in proposals where !known.contains(proposal.proposalRef) {
            kept.append(LioTripChangeFlow(proposal: proposal, journey: journey, language: language))
        }
        flows = kept
    }

    /// The stops to mark on the day list: those of every card still to decide or just accepted.
    var touchedStops: Set<String> {
        flows.reduce(into: Set<String>()) { result, flow in
            if flow.status != .undone, flow.status != .declined { result.formUnion(flow.touchedStops) }
        }
    }
}

extension LioTripChangeFlow {
    /// The traveler chose or sent something on this card.
    var wasActedOn: Bool { status != nil || decisions.values.contains { $0 != .open } }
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
