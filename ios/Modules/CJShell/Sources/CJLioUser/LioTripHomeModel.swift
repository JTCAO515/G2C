import Foundation
import Observation

/// Trip home, phase 1 (办事清单): a calendar day the traveller picked, written `yyyy-MM-dd`.
/// Days, not instants, are compared, so "arrival day" means the same date wherever the phone is.
struct LioTripDay: Codable, Comparable, Hashable, Sendable, CustomStringConvertible {
    let year: Int, month: Int, day: Int

    init?(_ text: String) {
        guard let parts = text.wholeMatch(of: /([0-9]{4})-([0-9]{2})-([0-9]{2})/),
              let year = Int(parts.1), let month = Int(parts.2), let day = Int(parts.3) else { return nil }
        var components = DateComponents(year: year, month: month, day: day)
        components.calendar = Self.gregorian(TimeZone(identifier: "UTC")!)
        guard components.isValidDate else { return nil }
        self.year = year; self.month = month; self.day = day
    }

    /// The day of an instant in the given time zone. Always Gregorian, whatever calendar the phone uses.
    init(date: Date, timeZone: TimeZone = .current) {
        let parts = Self.gregorian(timeZone).dateComponents([.year, .month, .day], from: date)
        year = parts.year!; month = parts.month!; day = parts.day!
    }

    init(from decoder: any Decoder) throws {
        let text = try decoder.singleValueContainer().decode(String.self)
        guard let day = Self(text) else {
            throw DecodingError.dataCorrupted(.init(codingPath: decoder.codingPath, debugDescription: "bad day"))
        }
        self = day
    }

    func encode(to encoder: any Encoder) throws {
        var container = encoder.singleValueContainer()
        try container.encode(description)
    }

    /// Midnight of this day in the given time zone, for date pickers and local reminders.
    func start(in timeZone: TimeZone = .current) -> Date {
        Self.gregorian(timeZone).date(from: DateComponents(year: year, month: month, day: day))!
    }

    /// Days are clamped to about a century either way, so a damaged plan's day number cannot overflow the calendar.
    func adding(days: Int) -> Self {
        let utc = TimeZone(identifier: "UTC")!
        let span = min(max(days, -36_600), 36_600)
        guard let date = Self.gregorian(utc).date(byAdding: .day, value: span, to: start(in: utc)) else { return self }
        return Self(date: date, timeZone: utc)
    }

    /// Day `number` of a trip that starts on this day (day 1 is this day). Plan day numbers come from files,
    /// so they are clamped before any arithmetic.
    func tripDay(_ number: Int) -> Self { adding(days: min(max(number, -36_600), 36_600) - 1) }

    /// Whole days from this day to `other`; negative when `other` is earlier.
    func days(until other: Self) -> Int {
        let utc = TimeZone(identifier: "UTC")!
        return Self.gregorian(utc).dateComponents([.day], from: start(in: utc), to: other.start(in: utc)).day!
    }

    var description: String { String(format: "%04d-%02d-%02d", year, month, day) }

    static func < (lhs: Self, rhs: Self) -> Bool { (lhs.year, lhs.month, lhs.day) < (rhs.year, rhs.month, rhs.day) }

    static func gregorian(_ timeZone: TimeZone) -> Calendar {
        var calendar = Calendar(identifier: .gregorian)
        calendar.timeZone = timeZone
        return calendar
    }
}

/// What the traveller told the trip home about this trip. Kept only on this device, in the account's folder.
/// The passport nationality is not here: it is the setting Local Support and Arrival Mode already share.
struct LioTripProfile: Codable, Equatable, Sendable {
    static let maximumStayDays = 180

    /// The day the traveller lands in China; nil while the dates are not set.
    var arrival: LioTripDay?
    /// Calendar days in China, arrival and departure included; nil when not known.
    var stayDays: Int?
    /// The first city, as a metro catalogue id (`LioMetroCity.id`); nil when not chosen.
    var cityID: String?
    /// The saved plan (#1453) this trip follows, when the traveller picked one.
    var planID: String?
    /// Whether the traveller flies on to a third country; the transit visa-free rules depend on it.
    var onwardToThirdCountry: Bool?
    /// Leisure or business (#1765), chosen in the trip settings while `G2CTripBusinessEnabled` is on. Nil, as in every
    /// file written before it existed, is a leisure trip.
    var purpose: LioTripPurpose?
    /// The flight or train number the traveller gave in the "arrival" step (#1979), upper case; nil when not given.
    var arrivalNumber: String?
    /// The hotel level the traveller gave in the "stay" step (#1979): 3, 4 or 5 stars; nil for any.
    var stayStars: Int?
    let startedAt: Date

    static let maximumArrivalNumberLength = 12
    static let starLevels = 3...5

    /// Letters and digits only, so a pasted sentence or markup never becomes a "number".
    static func cleanArrivalNumber(_ text: String?) -> String? {
        guard let text else { return nil }
        let kept = text.uppercased().filter { $0.isASCII && ($0.isLetter || $0.isNumber) }.prefix(maximumArrivalNumberLength)
        return kept.isEmpty ? nil : String(kept)
    }

    init(arrival: LioTripDay?, stayDays: Int?, cityID: String?, planID: String? = nil,
         onwardToThirdCountry: Bool? = nil, purpose: LioTripPurpose? = nil,
         arrivalNumber: String? = nil, stayStars: Int? = nil, startedAt: Date) {
        self.arrival = arrival
        self.stayDays = stayDays.map { min(max($0, 1), Self.maximumStayDays) }
        self.cityID = cityID.flatMap { $0.isEmpty || $0.utf8.count > 64 ? nil : $0 }
        self.planID = planID.flatMap { $0.isEmpty || $0.utf8.count > 256 ? nil : $0 }
        self.onwardToThirdCountry = onwardToThirdCountry
        self.purpose = purpose
        self.arrivalNumber = Self.cleanArrivalNumber(arrivalNumber)
        self.stayStars = stayStars.flatMap { Self.starLevels.contains($0) ? $0 : nil }
        self.startedAt = startedAt
    }

    private enum CodingKeys: String, CodingKey {
        case arrival, stayDays, cityID, planID, onwardToThirdCountry, purpose, arrivalNumber, stayStars, startedAt
    }

    /// The file is read back through the same limits as a new profile.
    init(from decoder: any Decoder) throws {
        let container = try decoder.container(keyedBy: CodingKeys.self)
        self.init(arrival: try container.decodeIfPresent(LioTripDay.self, forKey: .arrival),
                  stayDays: try container.decodeIfPresent(Int.self, forKey: .stayDays),
                  cityID: try container.decodeIfPresent(String.self, forKey: .cityID),
                  planID: try container.decodeIfPresent(String.self, forKey: .planID),
                  onwardToThirdCountry: try container.decodeIfPresent(Bool.self, forKey: .onwardToThirdCountry),
                  // A purpose this version does not know (written by a newer app) reads as leisure, not as a damaged trip.
                  purpose: (try? container.decodeIfPresent(String.self, forKey: .purpose)).flatMap { $0 }
                      .flatMap(LioTripPurpose.init(rawValue:)),
                  // Files written before these two fields existed read as "not given".
                  arrivalNumber: (try? container.decodeIfPresent(String.self, forKey: .arrivalNumber)).flatMap { $0 },
                  stayStars: (try? container.decodeIfPresent(Int.self, forKey: .stayStars)).flatMap { $0 },
                  startedAt: try container.decode(Date.self, forKey: .startedAt))
    }

    var isBusiness: Bool { purpose == .business }

    /// The day the traveller leaves China, when both the arrival and the length are known.
    var lastDay: LioTripDay? {
        guard let arrival, let stayDays else { return nil }
        return arrival.adding(days: max(stayDays, 1) - 1)
    }
}

/// The ticks a traveller made by hand, by task key. A task's wording follows its rule; only the key is kept,
/// so regenerating the list never loses a tick, and a tick whose task no longer exists is simply unused.
struct LioTripTicks: Codable, Equatable, Sendable {
    static let maximumCount = 300
    static let maximumKeyLength = 160

    private(set) var done: [String: Date] = [:]

    init(done: [String: Date] = [:]) {
        let valid = done.filter { !$0.key.isEmpty && $0.key.utf8.count <= Self.maximumKeyLength }
        self.done = valid.count <= Self.maximumCount ? valid
            : Dictionary(uniqueKeysWithValues: valid.sorted { $0.value > $1.value }.prefix(Self.maximumCount).map { ($0.key, $0.value) })
    }

    private enum CodingKeys: String, CodingKey { case done }

    /// The file is read back through the same limits as new ticks.
    init(from decoder: any Decoder) throws {
        let container = try decoder.container(keyedBy: CodingKeys.self)
        self.init(done: try container.decode([String: Date].self, forKey: .done))
    }

    func isDone(_ key: String) -> Bool { done[key] != nil }

    /// Ticks or unticks a task; the oldest ticks are dropped beyond the cap.
    mutating func set(_ key: String, done value: Bool, at date: Date) {
        guard !key.isEmpty, key.utf8.count <= Self.maximumKeyLength else { return }
        if value { done[key] = date } else { done[key] = nil }
        if done.count > Self.maximumCount {
            let keep = done.sorted { $0.value > $1.value }.prefix(Self.maximumCount)
            done = Dictionary(uniqueKeysWithValues: keep.map { ($0.key, $0.value) })
        }
    }
}

/// The trip home's file in the signed-in account's message folder. Account cleanup removes it
/// (`LioTripHomeCleanup`); another account can neither read nor write it.
@MainActor public struct LioTripHomeStore {
    nonisolated public static let directoryName = "trip-home"
    nonisolated public static let fileName = "trip-home.json"

    public static func storageDirectory(inMessageDirectory directory: URL) -> URL {
        directory.appendingPathComponent(directoryName, isDirectory: true)
    }

    struct Snapshot: Codable, Equatable, Sendable {
        static let maximumEndedPlans = 50

        var profile: LioTripProfile?
        var ticks = LioTripTicks()
        /// Saved plans whose trips the traveller ended here; they are not taken as the current trip again.
        /// Optional so files written before it existed still read.
        var endedPlanIDs: [String]?
        /// Ended cloud journey snapshots kept across app restarts for read-only review (P06).
        /// Optional so older files decode cleanly; wiped with `trip-home.json` on account cleanup.
        var endedJourneys: [LioEndedJourneyRecord]?
        var arrivalGreetings: LioTripArrivalGreetings?
    }

    let directory: URL
    /// Distinguishes stores made for different host sessions, even for the same folder.
    let id = UUID()
    private let isCurrent: @MainActor () -> Bool
    private var file: URL { directory.appendingPathComponent(Self.fileName) }

    public init(directory: URL, isCurrent: @escaping @MainActor () -> Bool) {
        self.directory = directory
        self.isCurrent = isCurrent
    }

    var current: Bool { isCurrent() }

    /// A damaged or newer file reads as an empty trip home, so the traveller can start again.
    func load(requiresReadableArchive: Bool = false) throws -> Snapshot {
        guard isCurrent() else { throw CancellationError() }
        let snapshot = try Self.readFromDisk(in: directory, requiresReadableArchive: requiresReadableArchive)
        LioTravelProfileStore.shared.didReadTripHome(snapshot, directory: directory)
        return snapshot
    }

    nonisolated static func readFromDisk(in directory: URL, requiresReadableArchive: Bool = false) throws -> Snapshot {
        let file = directory.appendingPathComponent(Self.fileName)
        let data: Data
        do {
            data = try Data(contentsOf: file)
        } catch let error as CocoaError where error.code == .fileReadNoSuchFile {
            return Snapshot()
        }
        if let archive = try? JSONDecoder().decode(LioTripHomeDiskArchive.self, from: data), archive.version == 1 {
            return archive.snapshot ?? Snapshot()
        }
        if requiresReadableArchive { throw CocoaError(.fileReadCorruptFile) }
        return Snapshot()
    }

    func save(_ snapshot: Snapshot) throws {
        guard isCurrent() else { throw CancellationError() }
        try FileManager.default.createDirectory(at: directory, withIntermediateDirectories: true,
                                                attributes: [.posixPermissions: 0o700])
        var storedDirectory = directory
        var attributes = URLResourceValues()
        attributes.isExcludedFromBackup = true
        try storedDirectory.setResourceValues(attributes)
        let data = try JSONEncoder().encode(LioTripHomeDiskArchive(version: 1, snapshot: snapshot))
        #if os(iOS)
        try data.write(to: file, options: [.atomic, .completeFileProtection])
        #else
        try data.write(to: file, options: .atomic)
        #endif
        LioTravelProfileStore.shared.didWriteTripHome(snapshot, directory: directory)
    }

    func clear() throws {
        guard isCurrent() else { throw CancellationError() }
        do {
            try FileManager.default.removeItem(at: file)
        } catch let error as CocoaError where error.code == .fileNoSuchFile {
            LioTravelProfileStore.shared.didWriteTripHome(Snapshot(), directory: directory)
            return
        }
        LioTravelProfileStore.shared.didWriteTripHome(Snapshot(), directory: directory)
    }

    public static func invalidateMemoryCache() {
        LioTravelProfileStore.shared.invalidateTripHome()
    }
}

private struct LioTripHomeDiskArchive: Codable, Sendable {
    let version: Int
    let snapshot: LioTripHomeStore.Snapshot?
}

/// The trip home's profile and ticks for the current account. Nothing shows once the account is no longer
/// current; a failed write keeps what was shown before and says so, and nothing is reported as saved.
@MainActor @Observable
final class LioTripHomeModel {
    private let store: LioTripHomeStore?
    private var cached: LioTripHomeStore.Snapshot
    /// Set when the last save did not reach the device; cleared by the next successful one.
    private(set) var saveFailed = false
    /// The file exists but could not be read (for example the phone is locked): nothing is written until a read
    /// succeeds, so an empty screen never overwrites the saved trip (#1649 review P3-2).
    private var unread = false
    /// Monotonic local-write generation so an in-flight off-main-actor `reloadAsync()` never clobbers a newer write.
    @ObservationIgnored private var mutationGeneration: UInt64 = 0

    init(store: LioTripHomeStore?, initial: LioTripHomeStore.Snapshot = .init()) {
        self.store = store
        guard let store else {
            cached = initial
            return
        }
        do {
            cached = try store.load()
        } catch {
            cached = initial
            unread = true
        }
    }

    var storeID: UUID? { store?.id }
    /// Without a store (no account folder) the trip home still works for this session but keeps nothing.
    var persists: Bool { store?.current == true }
    private var visible: Bool { store == nil || store?.current == true }

    var profile: LioTripProfile? { visible ? cached.profile : nil }
    /// Read back through the same cap as when written.
    var endedPlanIDs: Set<String> {
        visible ? Set((cached.endedPlanIDs ?? []).suffix(LioTripHomeStore.Snapshot.maximumEndedPlans)) : []
    }
    /// Persisted ended cloud journeys (newest first) surviving app restarts for read-only review (P06).
    var endedJourneys: [LioEndedJourneyRecord] {
        visible ? Array((cached.endedJourneys ?? []).prefix(LioEndedJourneyRecord.maximumCount)) : []
    }
    var ticks: LioTripTicks { visible ? cached.ticks : LioTripTicks() }

    func reload() {
        mutationGeneration &+= 1
        guard let store, store.current, let snapshot = try? store.load() else { return }
        if cached != snapshot { cached = snapshot }
        unread = false
        saveFailed = false
    }

    /// Off-main-actor disk reload for SwiftUI `.task` / tab switches so reading `trip-home.json`
    /// never blocks `@MainActor`. Fenced by `mutationGeneration` and `store.current` against stale overwrites.
    func reloadAsync() async {
        guard let store, store.current else { return }
        let directory = store.directory
        let startGeneration = mutationGeneration
        let loaded: LioTripHomeStore.Snapshot? = await Task.detached(priority: .userInitiated) {
            try? LioTripHomeStore.readFromDisk(in: directory)
        }.value
        guard !Task.isCancelled, store.current, mutationGeneration == startGeneration, let loaded else { return }
        LioTravelProfileStore.shared.didReadTripHome(loaded, directory: directory)
        if cached != loaded { cached = loaded }
        unread = false
        saveFailed = false
    }

    func start(_ profile: LioTripProfile) {
        // A new trip starts with no ticks: a tick belongs to the trip it was made for.
        write(.init(profile: profile, ticks: LioTripTicks(), endedPlanIDs: cached.endedPlanIDs,
                    endedJourneys: cached.endedJourneys))
    }

    func update(_ change: (inout LioTripProfile) -> Void) {
        guard var profile = cached.profile else { return }
        change(&profile)
        var snapshot = cached
        snapshot.profile = profile
        write(snapshot, preservingArrivalGreetings: true)
    }

    /// Changes the trip's profile, making one first when there is none (#1979: the answers are asked one step at a
    /// time, so the first answer starts the trip). Ticks made before are kept.
    func updateOrStart(at date: Date = .now, _ change: (inout LioTripProfile) -> Void) {
        var snapshot = cached
        var profile = snapshot.profile ?? LioTripProfile(arrival: nil, stayDays: nil, cityID: nil, startedAt: date)
        change(&profile)
        if snapshot.profile == nil { snapshot.arrivalGreetings?.continueWithProfile(startedAt: profile.startedAt) }
        snapshot.profile = profile
        write(snapshot, preservingArrivalGreetings: true)
    }

    func setTick(_ key: String, done: Bool, at date: Date = .now) {
        var snapshot = cached
        snapshot.ticks.set(key, done: done, at: date)
        write(snapshot, preservingArrivalGreetings: true)
    }

    /// Claim before displaying. Re-read before this automatic write so it cannot replace an unreadable
    /// archive or replay a greeting claimed by another view of the same account.
    func claimArrivalGreeting(phase: LioTripPhase, planID: String?) -> Bool {
        guard phase == .arrivalDay, visible else { return false }
        var snapshot = cached
        if let store {
            do {
                snapshot = try store.load(requiresReadableArchive: true)
            } catch {
                return false
            }
            guard snapshot.profile == cached.profile else { return false }
            unread = false
        }
        var greetings = snapshot.arrivalGreetings ?? .init()
        guard greetings.claim(profileStartedAt: snapshot.profile?.startedAt, planID: planID) else {
            cached = snapshot
            return false
        }
        snapshot.arrivalGreetings = greetings
        return write(snapshot)
    }

    /// Persists an ended cloud journey ID so the traveler can rediscover its read-only snapshot after restart (P06).
    @discardableResult
    func recordEndedJourney(id journeyID: String, title: String?, endedAt: Date = .now) -> Bool {
        let cleanID = journeyID.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !cleanID.isEmpty, cleanID.utf8.count <= 256 else { return false }
        if unread { reload() }
        var snapshot = cached
        var list = (snapshot.endedJourneys ?? []).filter { $0.journeyID != cleanID }
        list.insert(LioEndedJourneyRecord(journeyID: cleanID, title: title, endedAt: endedAt), at: 0)
        snapshot.endedJourneys = Array(list.prefix(LioEndedJourneyRecord.maximumCount))
        return write(snapshot, preservingArrivalGreetings: true)
    }

    /// Ends this trip on the phone: the profile and ticks go; saved plans and tool data stay where they are.
    /// Ending a trip that follows a saved plan remembers the plan, so a finished plan is not shown again as the
    /// current trip and the traveller gets a fresh start (#1667 review P2).
    /// Ending a trip without a plan keeps the plans ended before, so they do not come back (#1668 review P2).
    func end(plan planID: String?) {
        if unread { reload() }
        var ended = cached.endedPlanIDs ?? []
        if let planID, !planID.isEmpty, planID.utf8.count <= 256 {
            ended = Array((ended.filter { $0 != planID } + [planID]).suffix(LioTripHomeStore.Snapshot.maximumEndedPlans))
        }
        let history = cached.endedJourneys
        guard !ended.isEmpty || !(history?.isEmpty ?? true) else { return clear() }
        write(.init(profile: nil, ticks: LioTripTicks(), endedPlanIDs: ended.isEmpty ? nil : ended,
                    endedJourneys: history))
    }

    func clear() {
        guard visible else { return }
        if unread { reload() }
        guard !unread else {
            saveFailed = true
            return
        }
        if let store {
            do {
                try store.clear()
            } catch {
                saveFailed = true
                return
            }
        }
        saveFailed = false
        mutationGeneration &+= 1
        cached = .init()
    }

    @discardableResult
    private func write(_ proposed: LioTripHomeStore.Snapshot, preservingArrivalGreetings: Bool = false) -> Bool {
        guard visible else { return false }
        guard !unread else {
            saveFailed = true
            return false
        }
        var snapshot = proposed
        if let store {
            do {
                if preservingArrivalGreetings {
                    let latest = try store.load()
                    if latest.arrivalGreetings != nil || snapshot.arrivalGreetings != nil {
                        guard latest.profile?.startedAt == cached.profile?.startedAt,
                              latest.endedPlanIDs == cached.endedPlanIDs else {
                            saveFailed = true
                            return false
                        }
                        snapshot.arrivalGreetings = latest.arrivalGreetings
                        if latest.profile == nil, let profile = snapshot.profile {
                            snapshot.arrivalGreetings?.continueWithProfile(startedAt: profile.startedAt)
                        }
                    }
                }
                try store.save(snapshot)
            } catch {
                saveFailed = true
                return false
            }
        }
        saveFailed = false
        mutationGeneration &+= 1
        cached = snapshot
        return true
    }
}

/// `G2CTripHomeEnabled` in the build's Info.plist; off unless it says YES. JT decides which build turns it on.
enum LioTripHomeFeature {
    static let infoKey = "G2CTripHomeEnabled"
    static func enabled(infoValue: Any?) -> Bool { infoValue as? String == "YES" }

    static var enabledInBuild: Bool { enabled(infoValue: Bundle.main.object(forInfoDictionaryKey: infoKey)) }
}
