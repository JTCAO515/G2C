import CJMessageHTTP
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
    /// ADR-0014 and migration 0068 reserve trip-j- for Journey trips and adopted copies.
    /// Only restrict actions with this prefix. It never establishes ownership or grants access.
    static func restricted(_ tripID: String, accessRefused: Bool) -> Bool {
        accessRefused && tripID.hasPrefix("trip-j-")
    }

    /// The journey's Trip first, then the phone's plans. A phone plan is left out when it is the same trip, or the
    /// old Trip this journey's was copied from (`adopted_from`, #2831 review): adoption copies a Trip under a new
    /// id, and the copy is the one that changes from now on.
    static func merged(journey: JourneyV1.Snapshot?, local: [LioPlanSummary]) -> [LioPlanSummary] {
        guard let journey, let plan = plan(of: journey) else { return local }
        let adopted = journey.journey?.adoptedFrom?.tripID
        return [plan] + local.filter { $0.tripID != plan.tripID && $0.tripID != adopted }
    }

    /// nil: no journey, no Trip yet, or a Trip with nothing this build may show.
    ///
    /// A structured.4 Trip is shown whole (places, kinds, notes, legs) when every text in it may be shown
    /// (`LioPublicDisplay`); otherwise, as structured.3 and older Trips always are, as names and times (#2831 review:
    /// a note the display rules refuse no longer hides the whole trip). Names and times go through the same rules
    /// (`LioTripDisplayText`): a refused title is replaced, a refused stop name falls back to the stop's other name and,
    /// when that is refused too, the stop is not listed.
    static func plan(of snapshot: JourneyV1.Snapshot) -> LioPlanSummary? {
        guard snapshot.journey != nil, let trip = snapshot.trip else { return nil }
        let plain: LioPlanSummary?
        switch trip.content {
        case .rich(let document):
            if let whole = try? LioPlanSummary(chatTripID: trip.tripID, version: Int64(trip.version), document: document) {
                return whole
            }
            plain = namesAndTimes(of: document, tripID: trip.tripID, version: trip.version)
        case .calendar(let document):
            plain = LioPlanSummary(serverTrip: .calendar(CalendarStructuredTripRecord(
                tripID: trip.tripID, version: trip.version, content: .calendar(document))))
        case .legacy(let document):
            plain = LioPlanSummary(serverTrip: .calendar(CalendarStructuredTripRecord(
                tripID: trip.tripID, version: trip.version, content: .legacy(document))))
        }
        return plain.flatMap(screened)
    }

    private static func namesAndTimes(of document: RichStructuredTripDocument, tripID: String, version: Int) -> LioPlanSummary {
        let start: String?
        switch document.calendar { case .dated(let date): start = date; case .undated: start = nil }
        return LioPlanSummary(tripID: tripID, tripVersion: Int64(version), title: document.title, startDate: start,
                              undated: start == nil, days: document.days.map { day in
            LioPlanSummary.Day(number: day.index, date: day.date, items: document.items
                .filter { $0.calendarItem.startDayIndex == day.index }
                .map { item in
                    let value = item.calendarItem.value
                    let name = [item.place.nameZH, value.text].first(where: LioPublicDisplay.permitsText) ?? ""
                    return LioPlanSummary.Item(id: value.id, label: name, startTime: value.start.time.lioValue,
                                               endTime: value.end.time.lioValue, fixed: value.fixed.lioValue)
                })
        })
    }

    private static func screened(_ plan: LioPlanSummary) -> LioPlanSummary? {
        let days = plan.days.map { day in
            LioPlanSummary.Day(number: day.number, date: day.date,
                               items: day.items.filter { !$0.label.isEmpty && LioPublicDisplay.permitsText($0.label) })
        }
        guard days.contains(where: { !$0.items.isEmpty }) else { return nil }
        return LioPlanSummary(tripID: plan.tripID, tripVersion: plan.tripVersion,
                              title: LioTripDisplayText.title(plan.title),
                              startDate: plan.startDate, undated: plan.undated, days: days)
    }
}

extension LioJourneyStore {
    /// The same read feeds Trips, the roadbook and the tools. Keep unrelated phone plans.
    func displayPlans(_ local: [LioPlanSummary]) -> [LioPlanSummary] {
        LioJourneyPlans.merged(journey: visibleSnapshot, local: local).filter {
            !withdrawnTripIDs.contains($0.tripID)
                && !($0.source == .chat && LioJourneyPlans.restricted($0.tripID, accessRefused: accessRefused))
        }
    }
}

/// #2831 review: the journey store of the signed-in account. The host builds a new client whenever it rebuilds the
/// session (a resume from the background, a retry): the same account keeps its store — the last read stays on
/// screen, offline too, and writes not settled yet are reconciled — now sending through the new client. Another
/// account, or a client that does not say its account, gets a new store.
@MainActor @Observable
final class LioJourneySource {
    private(set) var store: LioJourneyStore?
    private var account: LioJourneyClient.Owner?
    private var session: UUID?
    /// What the store knows as its owner: one per account, kept across that account's sessions.
    @ObservationIgnored private var owner = UUID()

    var snapshot: JourneyV1.Snapshot? { store?.snapshot }

    /// The view can rebuild with another client before its refresh task runs.
    func displayStore(client: LioJourneyClient?, session: UUID?) -> LioJourneyStore? {
        guard let session, session == self.session, let owner = client?.owner, owner == account else { return nil }
        return environmentStore(client: client)
    }

    /// Same-account offline books stay read-only even before Trips binds the next session.
    /// Only the exclusions follow the account. Showing a snapshot still requires the bound session.
    func withdrawnTripIDs(for client: LioJourneyClient) -> Set<String> {
        guard let owner = client.owner, owner == account else { return [] }
        return store?.withdrawnTripIDs ?? []
    }

    /// A new session of the same account inherits a refusal until it reads successfully.
    /// No snapshot or archive contents are exposed while waiting for that binding.
    func accessRefused(for client: LioJourneyClient?) -> Bool {
        guard let owner = client?.owner, owner == account else { return false }
        return store?.accessRefused == true
    }

    /// The store for the host's current session, and the owner to read it as (nil: no session, signed out). The same
    /// session keeps its store; a new session of the same account keeps it too, sending through the new client.
    func store(client: LioJourneyClient, session: UUID?) -> (store: LioJourneyStore, owner: UUID?) {
        if let store, session == self.session, client.owner == account { return (store, session == nil ? nil : owner) }
        if let store, let account = client.owner, account == self.account {
            store.rebind(client: client)
            self.session = session
            return (store, session == nil ? nil : owner)
        }
        let fresh = LioJourneyStore(client: client)
        store = fresh
        account = client.owner
        self.session = session
        owner = UUID()
        return (fresh, session == nil ? nil : owner)
    }

    /// Reads the journey for the host's current session and settles earlier writes.
    func refresh(client: LioJourneyClient, session: UUID?) async {
        guard !Task.isCancelled else { return }
        let (store, owner) = store(client: client, session: session)
        await store.refresh(owner: owner)
        guard store === self.store, session == self.session, !Task.isCancelled else { return }
        await store.reconcile()
    }
}
