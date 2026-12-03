import CJTripClient
import Foundation
import Observation

/// #2297 (build 60 feedback, JT 2026-12-03): `G2CTripHomeServerTripsEnabled` in the build's Info.plist; off unless it
/// says YES. Off, the trip home shows the plans saved on this phone and nothing else, exactly as before, and reads
/// nothing from the network.
enum LioTripHomeServerTripsFeature {
    static let infoKey = "G2CTripHomeServerTripsEnabled"
    static func enabled(infoValue: Any?) -> Bool { infoValue as? String == "YES" }

    static var enabledInBuild: Bool { enabled(infoValue: Bundle.main.object(forInfoDictionaryKey: infoKey)) }
}

/// #2297: the account's trips on the server (the same library "All trips" lists), as plans the trip home can show
/// beside the ones saved on this phone. A trip the chat saved by itself, or one saved in a trip discussion, was only
/// reachable through "All trips"; the home never showed it.
///
/// Nothing here writes: the phone's saved plans stay the phone's, and the server's trips stay the server's. A list
/// that cannot be read keeps what was already shown; a trip whose detail cannot be read keeps the copy already
/// shown, or is left out. The home is never emptied by a failure.
@MainActor @Observable
final class LioServerTripPlans {
    /// Each trip costs one detail read. At most this many trips are shown from the server.
    static let maximumCount = 20
    /// The detail reads one visit to the Trips tab may make (the server is a small machine). A trip already read
    /// costs nothing while its version is unchanged, so later visits fill in the rest, up to `maximumCount`.
    static let readsPerRefresh = 5
    /// #2305: coming back to the Trips tab within this time reads nothing again, unless something the listing
    /// depends on changed (the phone's list, the open chat's trips, an undo).
    static let minimumInterval: Duration = .seconds(30)

    private(set) var plans: [LioPlanSummary] = []
    @ObservationIgnored private var owner: UUID?
    @ObservationIgnored private var attempt = 0
    @ObservationIgnored private var lastRead: (key: ReadKey, at: ContinuousClock.Instant)?

    private struct ReadKey: Equatable {
        let localIDs: Set<String>
        let recent: [String]
        let revision: Int
    }

    /// Reads the listing and then the trips that are not already saved on this phone (`localIDs`), the open chat's
    /// trips first (`recent`, oldest first), then in the listing's order. `owner` is the signed-in session: when it
    /// changes, the previous account's trips are dropped before anything is read. `revision` goes up when an undo
    /// changed what the server lists. A refresh within `minimumInterval` of the last complete one, with the same
    /// inputs, reads nothing.
    func refresh(library: LioTripLibrary?, localIDs: Set<String>, recent: [String] = [], revision: Int = 0, owner: UUID?,
                 now: ContinuousClock.Instant = .now) async {
        if owner != self.owner {
            self.owner = owner
            plans = []
            lastRead = nil
        }
        let key = ReadKey(localIDs: localIDs, recent: recent, revision: revision)
        if let lastRead, lastRead.key == key, now - lastRead.at < Self.minimumInterval { return }
        attempt += 1
        let mine = attempt
        guard let library else {
            plans = []
            return
        }
        let entries: [LioTripLibrary.Entry]
        do {
            entries = try await library.list()
        } catch {
            return
        }
        guard mine == attempt, !Task.isCancelled else { return }
        let wanted = entries.filter { !localIDs.contains($0.tripID) }
        let rank = Dictionary(recent.enumerated().map { ($0.element, $0.offset) }, uniquingKeysWith: { _, last in last })
        let chatFirst = wanted.filter { rank[$0.tripID] != nil }.sorted { rank[$0.tripID, default: 0] > rank[$1.tripID, default: 0] }
        var read: [String: LioPlanSummary] = [:]
        var reads = 0
        for entry in (chatFirst + wanted.filter { rank[$0.tripID] == nil }).prefix(Self.maximumCount) {
            let known = plans.first { $0.tripID == entry.tripID }
            if let known, let version = entry.version, known.tripVersion == Int64(version) {
                read[entry.tripID] = known
                continue
            }
            guard reads < Self.readsPerRefresh else {
                // Out of reads for this visit: an earlier copy stays; a trip not read yet waits for the next visit.
                read[entry.tripID] = known
                continue
            }
            reads += 1
            do {
                let record = try await library.detail(entry.tripID)
                // A read finished after the tab went away: stop here rather than read the rest.
                guard mine == attempt, !Task.isCancelled else { return }
                read[entry.tripID] = record.flatMap(LioPlanSummary.init(serverTrip:))
            } catch {
                // A read cut short (the tab went away) must not publish half a list.
                guard mine == attempt, !Task.isCancelled else { return }
                read[entry.tripID] = known
            }
        }
        guard mine == attempt, !Task.isCancelled else { return }
        plans = wanted.compactMap { read[$0.tripID] }
        lastRead = (key, now)
    }

    /// What the trip home lists. A trip saved on this phone is shown once, as the phone has it (its places may have
    /// been confirmed when it was saved). `recent` names the trips of the open chat, oldest first: a trip the chat
    /// just saved leads the list, because the home takes the first plan that fits as the newest. Then the phone's
    /// plans in their own order, then the server's other trips in the listing's order.
    static func merged(local: [LioPlanSummary], server: [LioPlanSummary], recent: [String]) -> [LioPlanSummary] {
        let localIDs = Set(local.map(\.tripID))
        var seen = localIDs
        let others = server.filter { seen.insert($0.tripID).inserted }
        guard !others.isEmpty else { return local }
        let rank = Dictionary(recent.enumerated().map { ($0.element, $0.offset) }, uniquingKeysWith: { _, last in last })
        let leading = others.filter { rank[$0.tripID] != nil }.sorted { rank[$0.tripID, default: 0] > rank[$1.tripID, default: 0] }
        return leading + local + others.filter { rank[$0.tripID] == nil }
    }
}

extension LioPlanSummary {
    /// A trip read from the server's library, as the chat's own plans are: names and times only, every place
    /// unconfirmed (no map marker, taxi or driver card). A trip without a single stop has nothing to show at home.
    init?(serverTrip record: LioTripLibrary.Record) {
        let itinerary: LioItinerary
        let version: Int
        switch record {
        case .legacy(let value):
            itinerary = LioItinerary(value)
            version = value.version
        case .calendar(let value):
            itinerary = LioItinerary(value)
            version = value.version
        }
        guard itinerary.days.contains(where: { !$0.stops.isEmpty }) else { return nil }
        let start: String?
        switch itinerary.calendar {
        case .dated(let date): start = date
        case .undated: start = nil
        case nil: start = itinerary.days.first?.date
        }
        self.init(tripID: itinerary.id, tripVersion: Int64(version), title: itinerary.title, startDate: start,
                  undated: start == nil, days: itinerary.days.map { day in
            Day(number: day.number, date: day.date, items: day.stops.map {
                Item(id: $0.id, label: $0.name, startTime: $0.time, endTime: $0.endTime, fixed: $0.fixed)
            })
        })
    }
}
