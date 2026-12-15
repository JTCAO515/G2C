import CJMessageHTTP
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
    /// costs nothing while its version and listing hash are unchanged, so later visits fill in the rest, up to `maximumCount`.
    static let readsPerRefresh = 5
    /// #2305: coming back to the Trips tab within this time reads nothing again, unless something the listing
    /// depends on changed (the phone's list, the open chat's trips, an undo).
    static let minimumInterval: Duration = .seconds(30)

    private let placesEnabled: Bool

    init(placesEnabled: Bool = LioChatTripPlacesFeature.enabledInBuild) {
        self.placesEnabled = placesEnabled
    }

    private(set) var plans: [LioPlanSummary] = []
    /// Only a completed detail read with an explicit null withdraws a trip's destinations.
    /// An absent candidate, a failed list or a network error is not such a read.
    private var missingVersions: [String: Int64] = [:]

    func missingDetails(for session: UUID?) -> Set<String> {
        guard let session, session == owner else { return [] }
        return Set(missingVersions.keys).union(withdrawn)
    }

    /// #1723 / #2136: one verified conversation, not a replacement for the account's library.
    /// The host supplies a first-page read bound to the same lease as the detail reader.
    enum SelectedRead: Equatable {
        case none, reading, failed, withdrawn
        case current(LioPlanSummary)
    }

    private struct Selection {
        let conversationID: String
        let isCurrent: @MainActor () -> Bool
        var tripID: String?
        var read: SelectedRead
    }

    private var selection: Selection?
    @ObservationIgnored private var selectedRequest = UUID()
    @ObservationIgnored private var selectedVersions: [String: Int64] = [:]
    private var withdrawn: Set<String> = []

    private func bind(_ session: UUID?) {
        guard owner != session else { return }
        attempt += 1
        selectedRequest = UUID()
        selection = nil
        selectedVersions = [:]
        withdrawn = []
        missingVersions = [:]
        plans = []
        bindings = [:]
        lastRead = nil
        owner = session
    }

    /// Check ownership on use too: the view can switch conversations before its new task starts.
    func selectedRead(session: UUID?, conversationID: String?) -> SelectedRead {
        guard let session, session == owner, let selection, selection.conversationID == conversationID,
              selection.isCurrent() else { return .none }
        return selection.read
    }

    /// isCurrent must capture the original session and selected conversation, not
    /// merely whether somebody is signed in. No history client is retained.
    func refreshSelected(session: LioSessionAvailability?, conversationID: String?,
                         places: LioChatTripPlaces, isCurrent: @escaping @MainActor () -> Bool,
                         history: @MainActor (String) async throws -> LioTripHistoryWire.SnapshotPage) async {
        guard !Task.isCancelled, isCurrent() else { return }
        bind(session?.revision)
        let mine = UUID()
        selectedRequest = mine
        guard session?.available == true, placesEnabled, places.enabled,
              let conversationID, !conversationID.isEmpty else {
            selection = nil
            return
        }
        let previous = selection?.conversationID == conversationID ? selection?.tripID : nil
        selection = Selection(conversationID: conversationID, isCurrent: isCurrent, tripID: previous, read: .reading)
        func active() -> Bool { !Task.isCancelled && isCurrent() && selectedRequest == mine }
        defer {
            // A cancelled read has no result. It cannot clear its successor.
            if selectedRequest == mine, selection?.read == .reading { selection?.read = .none }
        }
        do {
            let page = try await history(conversationID)
            guard active() else { return }
            guard page.conversationID == conversationID else { throw LioChatTripPlaces.Failure.invalid }
            guard let card = page.current, let ref = LioChatTripReference(card) else {
                selection?.read = .none
                return
            }
            selection?.tripID = ref.tripID
            guard ref.tripVersion >= selectedVersions[ref.tripID, default: 0] else {
                throw LioChatTripPlaces.Failure.invalid
            }
            selectedVersions[ref.tripID] = ref.tripVersion
            let plan = try await places.selectedPlan(ref)
            guard active() else { return }
            guard let plan else {
                withdrawn.insert(ref.tripID)
                selection?.read = .withdrawn
                return
            }
            withdrawn.remove(ref.tripID)
            selection?.read = .current(plan)
        } catch {
            if active() { selection?.read = .failed }
        }
    }

    /// Project over the normal list without saving, moving a local row, or changing a
    /// picked trip. Never use an old matching chat copy for an unverified destination.
    func displayPlans(local: [LioPlanSummary], recent: [String], session: UUID?,
                      conversationID: String?) -> [LioPlanSummary] {
        guard let session, session == owner else { return [] }
        if let selection, selection.conversationID == conversationID, !selection.isCurrent() { return [] }
        let read = selectedRead(session: session, conversationID: conversationID)
        var result = Self.merged(local: local, server: plans, recent: recent)
        let unavailable = missingDetails(for: session)
        result.removeAll { $0.source == .chat && unavailable.contains($0.tripID) }
        guard case .current(let current) = read else {
            if let selection, selection.conversationID == conversationID {
                result.removeAll { $0.source == .chat && $0.tripID == selection.tripID }
            }
            return result
        }
        guard !unavailable.contains(current.tripID) else { return result }
        if let i = result.firstIndex(where: { $0.tripID == current.tripID }) {
            guard result[i].source == .chat else { return result }
            if result[i].tripVersion <= current.tripVersion { result[i] = current }
        } else {
            result.insert(current, at: 0)
        }
        return result
    }

    /// A legacy summary with no listing hash can be reused as text only. A temporary summary after
    /// a conflict, rollback or failed read has no cache entry, even if its version later matches.
    private enum Binding: Equatable {
        case summary
        case digest(String)
    }
    @ObservationIgnored private var bindings: [String: Binding] = [:]
    // Observe session changes even on a cold read where there are no plans to publish.
    private var owner: UUID?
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
        guard !Task.isCancelled else { return }
        // Even a visit served from cache supersedes an older request with different inputs.
        bind(owner)
        attempt += 1
        let mine = attempt
        let key = ReadKey(localIDs: localIDs, recent: recent, revision: revision)
        if let lastRead, lastRead.key == key, now - lastRead.at < Self.minimumInterval { return }
        guard let library else {
            plans = []
            bindings = [:]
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
        var nextBindings: [String: Binding] = [:]
        var recovered: [String] = []
        var reads = 0
        for entry in (chatFirst + wanted.filter { rank[$0.tripID] == nil }).prefix(Self.maximumCount) {
            let known = plans.first { $0.tripID == entry.tripID }
            let binding = entry.contentSHA256.map(Binding.digest) ?? .summary
            if let known, let version = entry.version, known.tripVersion == Int64(version),
               bindings[entry.tripID] == binding {
                read[entry.tripID] = known
                nextBindings[entry.tripID] = binding
                continue
            }
            // A changed or unknown version can keep the earlier schedule, never its old taxi destinations.
            let earlier = known.map { plan in
                LioPlanSummary(tripID: plan.tripID, tripVersion: plan.tripVersion, title: plan.title,
                               startDate: plan.startDate, undated: plan.undated, days: plan.days)
            }
            guard reads < Self.readsPerRefresh else {
                // Out of reads for this visit: an earlier copy stays; a trip not read yet waits for the next visit.
                read[entry.tripID] = earlier
                continue
            }
            reads += 1
            do {
                let record = try await library.detail(entry.tripID)
                // A read finished after the tab went away: stop here rather than read the rest.
                guard mine == attempt, !Task.isCancelled else { return }
                guard let record else {
                    // A confirmed absence must survive cancellation while reading the next trip.
                    // Withdraw just this ID now. New and recovered destinations wait for the whole list.
                    let id = entry.tripID
                    let version = entry.version.map(Int64.init) ?? 0
                    missingVersions[id] = max(version, known?.tripVersion ?? 0, missingVersions[id] ?? 0)
                    bindings.removeValue(forKey: id)
                    plans.removeAll { $0.tripID == id }
                    lastRead = nil
                    continue
                }
                let matches = entry.contentSHA256 == record.contentSHA256
                let includePlaces = placesEnabled && owner != nil && entry.version != nil && matches
                guard let plan = try LioPlanSummary(serverTrip: record, includePlaces: includePlaces) else { continue }
                // A detail can race a listing. Never attach it to a different trip or version.
                guard plan.tripID == entry.tripID, entry.version == nil || entry.version == Int(plan.tripVersion) else {
                    read[entry.tripID] = earlier
                    continue
                }
                if let known, plan.tripVersion < known.tripVersion {
                    read[entry.tripID] = earlier
                    continue
                }
                if let withdrawnVersion = missingVersions[entry.tripID] {
                    guard matches, entry.version != nil, plan.tripVersion >= withdrawnVersion else { continue }
                    recovered.append(entry.tripID)
                }
                if entry.contentSHA256 == nil || matches {
                    nextBindings[entry.tripID] = binding
                }
                read[entry.tripID] = plan
            } catch {
                // A read cut short (the tab went away) must not publish half a list.
                guard mine == attempt, !Task.isCancelled else { return }
                read[entry.tripID] = earlier
            }
        }
        guard mine == attempt, !Task.isCancelled else { return }
        plans = wanted.compactMap { read[$0.tripID] }
        for id in recovered { missingVersions.removeValue(forKey: id) }
        bindings = nextBindings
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

private extension LioTripLibrary.Record {
    var contentSHA256: String {
        switch self {
        case .legacy(let record): record.document.contentSHA256
        case .calendar(let record): record.content.contentSHA256
        }
    }

    /// #1723: the same validated source snapshots as All Trips, never a lookup by display name.
    func serverPlaces() throws -> [TripPlaceProjection] {
        switch self {
        case .legacy(let value):
            try TripPlaceProjection.read(from: value.document)
        case .calendar(let value):
            switch value.content {
            case .legacy(let document): try TripPlaceProjection.read(from: document)
            case .calendar(let document): try TripPlaceProjection.read(from: document)
            }
        }
    }
}

extension LioPlanSummary {
    /// The Journey's legacy display and builds without place reads keep names and times only.
    init?(serverTrip record: LioTripLibrary.Record) {
        self.init(serverTrip: record, places: [])
    }

    fileprivate init?(serverTrip record: LioTripLibrary.Record, includePlaces: Bool) throws {
        let places: [TripPlaceProjection]
        do {
            places = includePlaces ? try record.serverPlaces() : []
        } catch TripFailure.invalidResponse {
            // A malformed place must not hide the schedule or become a confirmed address.
            self.init(serverTrip: record)
            return
        }
        self.init(serverTrip: record, places: places)
    }

    private init?(serverTrip record: LioTripLibrary.Record, places: [TripPlaceProjection]) {
        let itinerary: LioItinerary
        let version: Int
        switch record {
        case .legacy(let value):
            itinerary = LioItinerary(value, places: places)
            version = value.version
        case .calendar(let value):
            itinerary = LioItinerary(value, places: places)
            version = value.version
        }
        guard itinerary.days.contains(where: { !$0.stops.isEmpty }) else { return nil }
        let start: String?
        switch itinerary.calendar {
        case .dated(let date): start = date
        case .undated: start = nil
        case nil: start = itinerary.days.first?.date
        }
        let days = itinerary.days.map { day in
            LioRichItinerary.Day(number: day.number, date: day.date, theme: "", area: "",
                                 stops: day.stops.map { $0.serverStop }, legs: [])
        }
        self.init(tripID: itinerary.id, tripVersion: Int64(version), source: .chat, startDate: start,
                  itinerary: .init(title: itinerary.title, undated: start == nil, days: days, lodgingArea: "", hotels: []))
    }
}

private extension LioItinerary.Stop {
    /// Only a source-bound GCJ-02 point yields a destination. Old records have no itinerary kind.
    var serverStop: LioRichItinerary.Stop {
        let place: LioRichItinerary.Place
        if let taxiDestination, let point, LioTripDisplayText.permits(taxiDestination.nameEN),
           taxiDestination.addressZH.map(LioTripDisplayText.permits) ?? true {
            place = .init(nameZH: name, nameEN: taxiDestination.nameEN, address: taxiDestination.addressZH,
                          matched: true, point: point)
        } else {
            place = .init(nameZH: name, nameEN: name, address: nil, matched: false, point: nil)
        }
        return .init(id: id, kind: .unspecified, text: "", time: time, place: place, note: nil, tip: nil, fixed: fixed)
    }
}
