import Foundation

/// The taxi page's "trip places" (#1741): the confirmed places of the formal saved trip (saved plans v2, their
/// `itinerary`), not the chat's draft itineraries. A place is a destination only when it was matched to a real
/// place with a checked coordinate (`LioTaxiPlace(itineraryPlace:)` reads `mapPoint`, which is nil unless matched);
/// unmatched names are never offered, since the driver would be sent to a guess.
enum LioTaxiTripPlaces {
    /// #1723: Tools can open before Trips has bound the Journey for this session.
    @MainActor static func forTools(saved: LioSavedPlansModel, store: LioSavedPlans?,
                                    source: LioJourneySource, client: LioJourneyClient?,
                                    session: LioSessionAvailability?, isCurrent: Bool) -> [LioTaxiPlace] {
        guard let client else { return confirmed(in: saved.plans) }
        guard isCurrent, let session, session.available, let owner = client.owner else { return [] }
        let journey = source.displayStore(client: client, session: session.revision)
        // The host scopes the store to <environment>/<account>/saved-plans. SwiftUI may still
        // hold the previous model while the host is replacing the session, even for the same folder.
        guard let store, saved.storeID == store.id, !saved.unreadable,
              belongs(store, to: owner) else { return confirmed(in: journey?.displayPlans([]) ?? []) }
        let local = saved.plans
        // A successful read can have no Journey or no Trip. Trips still shows the phone's saved plans.
        if let journey, journey.visibleSnapshot != nil {
            return confirmed(in: journey.displayPlans(local))
        }
        // A matching name or ID alone cannot turn a chat plan into a checked template.
        let withdrawn = source.withdrawnTripIDs(for: client)
        return confirmed(in: local.filter { !withdrawn.contains($0.tripID) && templates.contains($0) })
    }

    @MainActor private static func belongs(_ store: LioSavedPlans, to owner: LioJourneyClient.Owner) -> Bool {
        let folder = store.directory.deletingLastPathComponent()
        return UUID(uuidString: folder.lastPathComponent) == owner.account
            && UUID(uuidString: folder.deletingLastPathComponent().lastPathComponent) == owner.environment
    }

    private static let templates = [LioLanguage.chinese, .english].flatMap { language in
        LioRoadbookTemplates.all(language).map(LioPlanSummary.init(template:))
    }

    /// Stops in day order, then the stays, for each saved plan newest first; each place once.
    static func confirmed(in plans: [LioPlanSummary]) -> [LioTaxiPlace] {
        var seen = Set<LioTaxiPlace.ID>()
        return plans.flatMap { plan in
            plan.itinerary.days.flatMap { $0.stops.map(\.place) } + plan.itinerary.hotels.map(\.place)
        }
        .compactMap(LioTaxiPlace.init(itineraryPlace:))
        .filter { seen.insert($0.id).inserted }
    }
}
