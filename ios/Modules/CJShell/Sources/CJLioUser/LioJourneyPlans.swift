import CJTripClient
import Foundation
import Observation

/// #2644 P4-g2: what the trip home and the tools' travel profile list while the journey is the source
/// (`G2CJourneyEnabled`). The journey's Trip leads, as the account's one trip; the plans saved on this phone follow,
/// as before, and the same trip is never shown twice. The server's other trips stay under "All trips".
///
/// A structured.4 Trip keeps what the server has for every place (address, coordinate, kind: #1723), as a chat
/// trip's newer version does; a structured.3 Trip has names and times only, every place unconfirmed.
enum LioJourneyPlans {
    static func merged(journey: JourneyV1.Snapshot?, local: [LioPlanSummary]) -> [LioPlanSummary] {
        guard let plan = journey.flatMap(plan(of:)) else { return local }
        return [plan] + local.filter { $0.tripID != plan.tripID }
    }

    /// nil: no journey, no Trip yet, or a Trip this build cannot show (it is then left out, never half shown).
    static func plan(of snapshot: JourneyV1.Snapshot) -> LioPlanSummary? {
        guard snapshot.journey != nil, let trip = snapshot.trip else { return nil }
        switch trip.content {
        case .rich(let document):
            return try? LioPlanSummary(chatTripID: trip.tripID, version: Int64(trip.version), document: document)
        case .calendar(let document):
            return LioPlanSummary(serverTrip: .calendar(CalendarStructuredTripRecord(
                tripID: trip.tripID, version: trip.version, content: .calendar(document))))
        case .legacy(let document):
            return LioPlanSummary(serverTrip: .calendar(CalendarStructuredTripRecord(
                tripID: trip.tripID, version: trip.version, content: .legacy(document))))
        }
    }
}

/// #2831 review: the journey store of the host's current session. The host builds a new client whenever it
/// rebuilds the session (sign-in, a resume from the background, a retry); a store kept from before would hold a
/// client that is no longer current and read nothing. A new session gets a new store with the current client.
@MainActor @Observable
final class LioJourneySource {
    private(set) var store: LioJourneyStore?
    @ObservationIgnored private var binding: UUID?

    var snapshot: JourneyV1.Snapshot? { store?.snapshot }

    /// The store for `session`: the same one while the session is the same, else a new one with `client`.
    func store(client: LioJourneyClient, session: UUID?) -> LioJourneyStore {
        if let store, binding == session { return store }
        let fresh = LioJourneyStore(client: client)
        store = fresh
        binding = session
        return fresh
    }
}
