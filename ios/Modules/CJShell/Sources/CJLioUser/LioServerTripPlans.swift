import CJMessageHTTP
import CJTripClient
import CryptoKit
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

    private var listed: [LioPlanSummary] = []
    var plans: [LioPlanSummary] { canDisplay ? listed.filter { !excluded($0) } : [] }

    // The two readers use different endpoints, but a revision belongs to one Trip.
    // Across readers compare versions first, then dispatch order, never arrival order.
    private struct Revision {
        let version: Int64
        let request: Int
        var verifiedPlaces: VerifiedPlaces?
    }

    // The local archive does not carry the server's canonical document hash. After
    // the exact v4/v7 check, keep only a session-local comparison of the locations
    // that both representations carry. This can veto a stale copy, never authorize it.
    private struct VerifiedPlaces {
        private enum Destination: Encodable {
            case stop(day: Int, id: String, kind: String, place: LioRoadbookArchive.Place)
            case hotel(id: String, place: LioRoadbookArchive.Place)
        }

        let stops: SHA256.Digest
        let hotels: SHA256.Digest?

        init(_ plan: LioPlanSummary) throws {
            let encoder = JSONEncoder()
            encoder.outputFormatting = .sortedKeys
            let visits = plan.itinerary.days.flatMap { day in
                day.stops.map {
                    Destination.stop(day: day.number, id: $0.id, kind: $0.kind.rawValue,
                                     place: LioRoadbookArchive.place($0.place))
                }
            }
            stops = SHA256.hash(data: try encoder.encode(visits))
            let stays = plan.itinerary.hotels.map { Destination.hotel(id: $0.id, place: LioRoadbookArchive.place($0.place)) }
            hotels = stays.isEmpty ? nil : SHA256.hash(data: try encoder.encode(stays))
        }

        // A saved chat summary carries stops only. If a copy offers hotel destinations
        // too, those must independently match the verified recommendations.
        func matches(_ copy: VerifiedPlaces) -> Bool {
            stops == copy.stops && (copy.hotels == nil || hotels == copy.hotels)
        }
    }

    @ObservationIgnored private var sequence = 0
    private var revisions: [String: Revision] = [:]
    private var withdrawn: Set<String> = []

    private func accepts(_ id: String, version: Int64, request: Int) -> Bool {
        guard let seen = revisions[id] else { return true }
        return (version, request) >= (seen.version, seen.request)
    }

    private func withdraw(_ id: String, version: Int64, request: Int) {
        guard accepts(id, version: version, request: request) else { return }
        if revisions[id]?.verifiedPlaces != nil { unverified.insert(id) }
        revisions[id] = Revision(version: version, request: request)
        withdrawn.insert(id)
        bindings.removeValue(forKey: id)
        listed.removeAll { $0.tripID == id }
        lastRead = nil
        if let selection, tripByConversation[selection.conversationID] == id {
            self.selection?.read = .withdrawn
        }
    }

    func missingDetails(for session: UUID?) -> Set<String> {
        guard let session, session == owner, canDisplay else { return [] }
        return withdrawn
    }

    enum SelectedRead: Equatable {
        case none, reading, unavailable, failed, withdrawn
        case current(LioPlanSummary)
    }

    private struct Selection {
        let conversationID: String
        let generation: UUID?
        var read: SelectedRead
    }

    private var selection: Selection?
    @ObservationIgnored private var selectedRequest = 0
    // Keep only associations and exclusions across conversation changes, not a second archive.
    @ObservationIgnored private var tripByConversation: [String: String] = [:]
    private var unverified: Set<String> = []
    private var sessionCheck: (@MainActor () -> Bool)?
    private var canDisplay: Bool { sessionCheck?() ?? true }

    private func excluded(_ plan: LioPlanSummary) -> Bool {
        guard plan.source == .chat else { return false }
        if withdrawn.contains(plan.tripID) || unverified.contains(plan.tripID) { return true }
        guard let seen = revisions[plan.tripID] else { return false }
        guard plan.tripVersion == seen.version else { return plan.tripVersion < seen.version }
        guard let verified = seen.verifiedPlaces else { return false }
        if case .current(let current) = selection?.read, current == plan { return false }
        do {
            return try !verified.matches(VerifiedPlaces(plan))
        } catch {
            return true
        }
    }

    private func discardList() {
        attempt += 1
        listed = []
        bindings = [:]
        lastRead = nil
    }

    private func bind(_ session: UUID?) {
        guard owner != session else { return }
        discardList()
        selectedRequest = 0
        selection = nil
        sessionCheck = nil
        tripByConversation = [:]
        unverified = []
        revisions = [:]
        withdrawn = []
        owner = session
    }

    func isBound(to revision: UUID) -> Bool { owner == revision && canDisplay }

    func selectedRead(session: UUID?, conversationID: String?) -> SelectedRead {
        guard let session, session == owner, canDisplay, let selection,
              selection.conversationID == conversationID else { return .none }
        return selection.read
    }

    /// isCurrent checks the original account session independently of the selected CID.
    /// The host binds history and places to the same lease and refreshes on CID changes.
    func refreshSelected(session: LioSessionAvailability?, conversationID: String?,
                         places: LioChatTripPlaces, isCurrent: @escaping @MainActor () -> Bool,
                         generation: UUID? = nil,
                         whileSelected: @escaping @MainActor @Sendable () -> Bool = { true },
                         history: @MainActor (String) async throws -> LioTripHistoryWire.SnapshotPage) async {
        guard !Task.isCancelled, whileSelected() else { return }
        // A retired caller may close its own session, never replace a newer binding.
        guard isCurrent() else {
            if session?.revision == owner {
                sessionCheck = { false }
                selectedRequest = 0
                selection = nil
            }
            return
        }
        bind(session?.revision)
        if !canDisplay || session?.available != true { discardList() }
        else if let generation, selection?.generation == generation, selection?.conversationID == conversationID {
            return // The root, not each tab, owns this refresh.
        }
        sequence += 1
        let mine = sequence
        selectedRequest = mine
        let available = session?.available == true
        sessionCheck = { available && isCurrent() }
        guard canDisplay, placesEnabled, places.enabled,
              let conversationID, !conversationID.isEmpty else {
            selection = nil
            return
        }
        if let previous = tripByConversation[conversationID] { unverified.insert(previous) }
        selection = Selection(conversationID: conversationID, generation: generation, read: .reading)
        let active: @MainActor @Sendable () -> Bool = { [weak self] in
            guard let self else { return false }
            return !Task.isCancelled && self.selectedRequest == mine && self.canDisplay && whileSelected()
        }
        defer {
            if selectedRequest == mine, selection?.read == .reading { selection = nil }
        }
        do {
            let page = try await history(conversationID)
            guard active() else { return }
            guard page.conversationID == conversationID else { throw LioChatTripPlaces.Failure.invalid }
            guard let card = page.current else {
                selection?.read = .none
                return
            }
            // Card2 also proves identity and version, but cannot attest to rich places.
            let id: String, version: Int64
            switch card {
            case .calendar(let value): (id, version) = (value.id, value.tripVersion)
            case .rich(let value): (id, version) = (value.id, value.tripVersion)
            }
            tripByConversation[conversationID] = id
            unverified.insert(id)
            guard accepts(id, version: version, request: mine) else { throw LioChatTripPlaces.Failure.invalid }
            revisions[id] = Revision(version: version, request: mine)
            guard let ref = LioChatTripReference(card) else {
                selection?.read = .unavailable
                return
            }
            let plan = try await places.selectedPlan(ref, whileSelected: active)
            guard active() else { return }
            guard accepts(id, version: version, request: mine) else { throw LioChatTripPlaces.Failure.invalid }
            guard let plan else {
                withdraw(id, version: version, request: mine)
                return
            }
            revisions[id] = Revision(version: version, request: mine, verifiedPlaces: try VerifiedPlaces(plan))
            selection?.read = .current(plan)
            withdrawn.remove(id)
            unverified.remove(id)
        } catch {
            if active(), selection?.read == .reading { selection?.read = .failed }
        }
    }

    /// Project over the normal list without saving, moving a local row, or changing a
    /// picked trip. An excluded chat copy remains on disk for explicit offline use.
    func displayPlans(local: [LioPlanSummary], recent: [String], session: UUID?,
                      conversationID: String?, generation: UUID? = nil) -> [LioPlanSummary] {
        guard let session, session == owner, canDisplay else { return [] }
        var result = Self.merged(local: local, server: listed, recent: recent)
        if selection?.conversationID == conversationID, selection?.generation == generation,
           case .current(let current) = selection?.read {
            if let i = result.firstIndex(where: { $0.tripID == current.tripID }) {
                if result[i].source == .chat, result[i].tripVersion <= current.tripVersion { result[i] = current }
            } else {
                result.insert(current, at: 0)
            }
        }
        result.removeAll { excluded($0) }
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
        guard canDisplay else { return }
        attempt += 1
        let mine = attempt
        sequence += 1
        let request = sequence
        let key = ReadKey(localIDs: localIDs, recent: recent, revision: revision)
        if let lastRead, lastRead.key == key, now - lastRead.at < Self.minimumInterval { return }
        guard let library else {
            listed = []
            bindings = [:]
            return
        }
        let entries: [LioTripLibrary.Entry]
        do {
            entries = try await library.list()
        } catch {
            return
        }
        guard mine == attempt, !Task.isCancelled, canDisplay else { return }
        let wanted = entries.filter { !localIDs.contains($0.tripID) }
        let rank = Dictionary(recent.enumerated().map { ($0.element, $0.offset) }, uniquingKeysWith: { _, last in last })
        let chatFirst = wanted.filter { rank[$0.tripID] != nil }.sorted { rank[$0.tripID, default: 0] > rank[$1.tripID, default: 0] }
        var read: [String: LioPlanSummary] = [:]
        var nextBindings: [String: Binding] = [:]
        var verified: [String: Int64] = [:]
        var reads = 0
        for entry in (chatFirst + wanted.filter { rank[$0.tripID] == nil }).prefix(Self.maximumCount) {
            let known = listed.first { $0.tripID == entry.tripID }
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
                guard mine == attempt, !Task.isCancelled, canDisplay else { return }
                guard let record else {
                    // A confirmed absence must survive cancellation while reading the next trip.
                    // Withdraw just this ID now. New and recovered destinations wait for the whole list.
                    let id = entry.tripID
                    let version = entry.version.map(Int64.init) ?? known?.tripVersion ?? 0
                    withdraw(id, version: version, request: request)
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
                if matches, entry.version != nil {
                    verified[entry.tripID] = plan.tripVersion
                } else if withdrawn.contains(entry.tripID) {
                    continue
                }
                if entry.contentSHA256 == nil || matches {
                    nextBindings[entry.tripID] = binding
                }
                read[entry.tripID] = plan
            } catch {
                // A read cut short (the tab went away) must not publish half a list.
                guard mine == attempt, !Task.isCancelled, canDisplay else { return }
                read[entry.tripID] = earlier
            }
        }
        guard mine == attempt, !Task.isCancelled, canDisplay else { return }
        for (id, version) in verified {
            guard accepts(id, version: version, request: request) else {
                read.removeValue(forKey: id)
                nextBindings.removeValue(forKey: id)
                continue
            }
            // A verified legacy detail cannot attest to a previous rich document,
            // even after the traveller switched conversations.
            if revisions[id]?.verifiedPlaces != nil { unverified.insert(id) }
            revisions[id] = Revision(version: version, request: request)
            withdrawn.remove(id)
            if case .current(let plan) = selection?.read, plan.tripID == id {
                selection?.read = .unavailable
            }
        }
        listed = wanted.compactMap { withdrawn.contains($0.tripID) ? nil : read[$0.tripID] }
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
