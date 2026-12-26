import Foundation
import Observation

/// The taxi page's "trip places" (#1741): the confirmed places of the formal saved trip (saved plans v2, their
/// `itinerary`), not the chat's draft itineraries. A place is a destination only when it was matched to a real
/// place with a checked coordinate (`LioTaxiPlace(itineraryPlace:)` reads `mapPoint`, which is nil unless matched);
/// unmatched names are never offered, since the driver would be sent to a guess.
enum LioTaxiTripPlaces {
    /// Host supplies the live projection for one session and conversation generation.
    /// A retired scope stays retired. Never capture a copied array as the current list.
    @MainActor struct SelectedScope: Equatable {
        let generation: UUID
        let session: UUID
        let storeID: UUID
        let ready: Bool
        let conversationID: String?
        let project: @MainActor (LioSavedPlansModel) -> [LioPlanSummary]?

        init(generation: UUID, session: UUID, storeID: UUID, ready: Bool = true, conversationID: String? = nil,
             project: @escaping @MainActor (LioSavedPlansModel) -> [LioPlanSummary]?) {
            self.generation = generation
            self.session = session
            self.storeID = storeID
            self.ready = ready
            self.conversationID = conversationID
            self.project = project
        }

        nonisolated static func == (lhs: Self, rhs: Self) -> Bool {
            lhs.generation == rhs.generation
                && lhs.session == rhs.session
                && lhs.storeID == rhs.storeID
                && lhs.ready == rhs.ready
                && lhs.conversationID == rhs.conversationID
        }

        func plans(_ saved: LioSavedPlansModel) -> [LioPlanSummary] {
            guard saved.storeID == storeID, saved.available, !saved.unreadable else { return [] }
            return project(saved) ?? []
        }
    }

    struct Reference: Sendable, Equatable {
        enum Item: Equatable, Sendable { case stop(String), hotel(String) }
        struct Key: Equatable, Sendable {
            let session: UUID?
            let owner: LioJourneyClient.Owner?
            let journeyID: String?
            let localStore: UUID?
            let tripID: String
            let version: Int64
            let item: Item
            var selection: UUID? = nil
        }
        let key: Key
        // One picker row can represent several stops. Each keeps its own value and live check.
        fileprivate var otherPlaces: [LioTaxiPlace] = []
        let isCurrent: @MainActor @Sendable (LioTaxiPlace) -> Bool

        init(key: Key, isCurrent: @escaping @MainActor @Sendable (LioTaxiPlace) -> Bool) {
            self.key = key
            self.isCurrent = isCurrent
        }

        static func == (lhs: Self, rhs: Self) -> Bool { lhs.key == rhs.key }
    }

    /// SwiftUI can coalesce a refusal and a recovery. Observe the main-actor source directly
    /// so a selection cannot become current again without another explicit choice.
    @MainActor private final class Continuity {
        private let matches: @MainActor () -> Bool
        private(set) var ended = false

        init(matches: @escaping @MainActor () -> Bool) {
            self.matches = matches
            observe()
        }

        var current: Bool { !ended && matches() }

        private func observe() {
            guard !ended else { return }
            // Observation fires before mutation. Check the outgoing state before every subsequent
            // change, including the one restoring access. The caller also checks the live state.
            let valid = withObservationTracking { matches() } onChange: { [weak self] in
                MainActor.assumeIsolated { self?.observe() }
            }
            if !valid { ended = true }
        }
    }

    /// Start watching a local row when the picker first validates it. Rebuilding the list should
    /// not subscribe every stop. Keep only the value here: the bound place owns this closure.
    @MainActor private static func localReference(
        key: Reference.Key, matches: @escaping @MainActor @Sendable (LioTaxiPlace) -> Bool
    ) -> Reference {
        var selection: (place: LioTaxiPlace, continuity: Continuity)?
        return Reference(key: key) { selected in
            if let selection { return selected == selection.place && selection.continuity.current }
            let point = selected.independent
            let continuity = Continuity { matches(point) }
            selection = (point, continuity)
            return !continuity.ended // Initial observation already checked this value.
        }
    }

    /// #1723: Tools can open before Trips has bound the Journey for this session.
    @MainActor static func forTools(saved: LioSavedPlansModel, store: LioSavedPlans?,
                                    source: LioJourneySource, client: LioJourneyClient?,
                                    session: LioSessionAvailability?, selectedScope: SelectedScope? = nil,
                                    isCurrent: @escaping @MainActor () -> Bool) -> [LioTaxiPlace] {
        let journey = source.displayStore(client: client, session: session?.revision)
        let plans = plansForTools(saved: saved, store: store, source: source, client: client,
                                  journey: journey, session: session, selectedScope: selectedScope, isCurrent: isCurrent())
        let binding = journey.map(ObjectIdentifier.init)
        let identity = journey?.displayIdentity
        let continuity = journey.map { store in
            Continuity { [weak store, weak source] in
                guard let store, let source, source.displayStore(client: client, session: session?.revision) === store
                else { return false }
                return store.displayIdentity == identity
            }
        }
        return confirmed(in: plans) { plan, item in
            let fromJourney = identity?.trip?.tripID == plan.tripID
            // A conversation switch must not retire an unrelated local template.
            let chatScope = client == nil && plan.source == .chat ? selectedScope : nil
            let selectedPlan = chatScope == nil ? nil : plan
            let key = Reference.Key(session: session?.revision, owner: client?.owner,
                                    journeyID: fromJourney ? identity?.journeyID : nil,
                                    localStore: fromJourney ? nil : saved.storeID, tripID: plan.tripID,
                                    version: plan.tripVersion, item: item, selection: chatScope?.generation)
            let needsJourney = client != nil && (fromJourney || plan.source != .template)
            let matches: @MainActor @Sendable (LioTaxiPlace) -> Bool = { [weak source, weak saved] selected in
                let active = isCurrent()
                guard active, let source, let saved, !needsJourney || continuity?.current == true else { return false }
                // The callback can still hold the old candidates. Resolve the actual plan again,
                // including Journey precedence, adoption, withdrawal and session binding.
                let bound = source.displayStore(client: client, session: session?.revision)
                // An already bound session must not fall back to first-open rules after rebinding.
                if let binding, bound.map(ObjectIdentifier.init) != binding { return false }
                let visible = plansForTools(saved: saved, store: store, source: source, client: client,
                                            journey: bound, session: session, selectedScope: chatScope, isCurrent: active)
                guard let live = visible.first(where: { $0.tripID == key.tripID }), live.tripVersion == key.version,
                      (bound?.visibleSnapshot?.trip?.tripID == key.tripID) == fromJourney else { return false }
                if let selectedPlan, live != selectedPlan { return false }
                let value: LioRichItinerary.Place?
                switch item {
                case .stop(let id):
                    value = live.itinerary.days.lazy.flatMap(\.stops).first { $0.id == id }?.place
                case .hotel(let id):
                    value = live.itinerary.hotels.first { $0.id == id }?.place
                }
                return value.flatMap(LioTaxiPlace.init(itineraryPlace:)) == selected
            }
            if fromJourney { return Reference(key: key, isCurrent: matches) }
            return localReference(key: key, matches: matches)
        }
    }

    @MainActor private static func plansForTools(saved: LioSavedPlansModel, store: LioSavedPlans?,
                                                 source: LioJourneySource, client: LioJourneyClient?,
                                                 journey: LioJourneyStore?, session: LioSessionAvailability?,
                                                 selectedScope: SelectedScope?, isCurrent: Bool) -> [LioPlanSummary] {
        guard let client else {
            guard let selectedScope else { return saved.plans }
            guard isCurrent, session?.available == true, session?.revision == selectedScope.session,
                  store?.id == selectedScope.storeID, store?.current == true else { return [] }
            return selectedScope.plans(saved)
        }
        guard isCurrent, session?.available == true, let owner = client.owner else { return [] }
        // The host scopes the store to <environment>/<account>/saved-plans. SwiftUI may still
        // hold the previous model while the host is replacing the session, even for the same folder.
        guard let store, saved.storeID == store.id, !saved.unreadable,
              belongs(store, to: owner) else { return journey?.displayPlans([]) ?? [] }
        let local = saved.plans
        // A successful read can have no Journey or no Trip. Trips still shows the phone's saved plans.
        if let journey, journey.visibleSnapshot != nil {
            return journey.displayPlans(local)
        }
        // A matching name or ID alone cannot turn a chat plan into a checked template.
        let withdrawn = source.withdrawnTripIDs(for: client)
        return local.filter { !withdrawn.contains($0.tripID) && templates.contains($0) }
    }

    @MainActor private static func belongs(_ store: LioSavedPlans, to owner: LioJourneyClient.Owner) -> Bool {
        let folder = store.directory.deletingLastPathComponent()
        return UUID(uuidString: folder.lastPathComponent) == owner.account
            && UUID(uuidString: folder.deletingLastPathComponent().lastPathComponent) == owner.environment
    }

    private static let templates = [LioLanguage.chinese, .english].flatMap { language in
        LioRoadbookTemplates.all(language).map(LioPlanSummary.init(template:))
    }

    /// Match the exact stop and its complete value, including when a different stop owns the row.
    static func reference(for place: LioTaxiPlace, in candidates: [LioTaxiPlace],
                          matching matches: (Reference.Key) -> Bool) -> Reference? {
        for row in candidates where row.id == place.id {
            guard let primary = row.tripReference else { continue }
            if row == place, matches(primary.key) {
                // A route carries only its chosen stop, never the rest of the picker row.
                return Reference(key: primary.key, isCurrent: primary.isCurrent)
            }
            for other in primary.otherPlaces where other == place {
                if let reference = other.tripReference, matches(reference.key) { return reference }
            }
        }
        return nil
    }

    /// Stops in day order, then the stays, for each saved plan newest first; each place once.
    static func confirmed(in plans: [LioPlanSummary]) -> [LioTaxiPlace] {
        confirmed(in: plans) { _, _ in nil }
    }

    private static func confirmed(in plans: [LioPlanSummary],
                                  reference: (LioPlanSummary, Reference.Item) -> Reference?) -> [LioTaxiPlace] {
        var indices: [LioTaxiPlace.ID: Int] = [:]
        var result: [LioTaxiPlace] = []
        for plan in plans {
            func append(_ value: LioRichItinerary.Place, _ item: Reference.Item) {
                guard var place = LioTaxiPlace(itineraryPlace: value) else { return }
                place.tripReference = reference(plan, item)
                if let index = indices[place.id] {
                    result[index].tripReference?.otherPlaces.append(place)
                } else {
                    indices[place.id] = result.count
                    result.append(place)
                }
            }
            for day in plan.itinerary.days {
                for stop in day.stops { append(stop.place, .stop(stop.id)) }
            }
            for hotel in plan.itinerary.hotels { append(hotel.place, .hotel(hotel.id)) }
        }
        return result
    }
}

/// A route and its driver card can only use the selection the traveller actually made.
/// Discard an expired endpoint rather than substituting the newest address.
struct LioTaxiEndpoints {
    let pickup: LioTaxiPlace?
    let destination: LioTaxiPlace?
    let expired: Bool

    @MainActor init(pickup: LioTaxiPlace?, destination: LioTaxiPlace?, candidates: [LioTaxiPlace]) {
        self.pickup = pickup.flatMap { $0.usable(in: candidates) ? $0 : nil }
        self.destination = destination.flatMap { $0.usable(in: candidates) ? $0 : nil }
        expired = (pickup != nil && self.pickup == nil) || (destination != nil && self.destination == nil)
    }

    var route: LioTaxiRoute? {
        guard let pickup, let destination else { return nil }
        return LioTaxiRoute(pickup: pickup, destination: destination)
    }

    @MainActor func driver(_ selected: LioTaxiPlace?) -> LioTaxiPlace? {
        guard let selected, selected.sameSelection(as: destination) else { return nil }
        return selected
    }

    @MainActor func accepts(_ operation: LioTaxiRequestState.Operation, in requests: LioTaxiRequestState) -> Bool {
        requests.accepts(operation, route: route)
            && operation.route.destination.sameSelection(as: destination)
            && operation.route.pickup.sameSelection(as: pickup)
    }
}
