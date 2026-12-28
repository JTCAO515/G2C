import CJTripClient
import Foundation
import Observation

/// Only a one-use random handle crosses the drag boundary. Its meaning stays on the originating page.
struct LioCanvasDragItem: Codable, Equatable, Sendable {
    private let token: UUID

    init() { token = UUID() }
}

/// #1995: `G2CTripCanvasEnabled` in the build's Info.plist; off unless it says YES. Off, the Trips tab is exactly what
/// it was. JT decides which build turns it on.
enum LioTripCanvasFeature {
    static let infoKey = "G2CTripCanvasEnabled"
    static func enabled(infoValue: Any?) -> Bool { infoValue as? String == "YES" }

    static var enabledInBuild: Bool { enabled(infoValue: Bundle.main.object(forInfoDictionaryKey: infoKey)) }
}

/// The signed-in host supplies the two exact stores issued by one session, never a trip identifier.
@MainActor struct LioCanvasSession {
    let homeID: UUID
    let plansID: UUID
    let isCurrent: @MainActor () -> Bool

    init?(root: URL, home: LioTripHomeStore, plans: LioSavedPlans, isCurrent: @escaping @MainActor () -> Bool) {
        guard home.directory.standardizedFileURL == LioTripHomeStore.storageDirectory(inMessageDirectory: root).standardizedFileURL,
              plans.directory.standardizedFileURL == LioSavedPlans.storageDirectory(inMessageDirectory: root).standardizedFileURL
        else { return nil }
        homeID = home.id
        plansID = plans.id
        self.isCurrent = { isCurrent() && home.current && plans.current }
    }
}

/// The trip canvases of the signed-in account, on this phone: one file next to the trip home's own, in the same
/// folder, so account cleanup removes it with the trip home (`LioTripHomeCleanup`). Another account can neither read
/// nor write it. One canvas per trip; the newest edited comes first.
@MainActor public struct LioTripCanvasStore {
    public static let fileName = "trip-canvas.json"
    static let maximumCount = 50
    static let currentVersion = 1

    let directory: URL
    /// Distinguishes stores made for different host sessions, even for the same folder.
    let id = UUID()
    private let isCurrent: @MainActor () -> Bool
    private var homeID: UUID?
    private var session: LioCanvasSession?
    // Plain text is the entire identity of an unlocated destination. The v1 archive cannot distinguish
    // a label from a different typed destination. Keep the label on this store only, never as a location.
    fileprivate final class DisplayNames {
        struct Alias { let destination: String; let label: String }
        var byTrip: [String: [String: Alias]] = [:]
    }
    fileprivate let displayNames = DisplayNames()
    fileprivate private(set) var source: LioSavedPlansModel?
    private var file: URL { directory.appendingPathComponent(Self.fileName) }

    public init(directory: URL, isCurrent: @escaping @MainActor () -> Bool) {
        self.directory = directory
        self.isCurrent = isCurrent
    }

    /// Beside the trip home's file; nil when the build has no account folder (previews keep nothing).
    init?(tripHome: LioTripHomeStore?) {
        guard let tripHome else { return nil }
        self.init(directory: tripHome.directory, isCurrent: { tripHome.current })
        homeID = tripHome.id
    }

    func binding(_ session: LioCanvasSession?, source: LioSavedPlansModel?) -> Self {
        var copy = self
        copy.session = session
        copy.source = source
        return copy
    }

    fileprivate func authorizes(_ source: LioSavedPlansModel) -> Bool {
        guard let session, self.source === source, homeID == session.homeID,
              source.storeID == session.plansID else { return false }
        return session.isCurrent() && source.writable
    }

    // A session-bound source can already have published a new stop before the view receives it.
    // Offline canvases without that binding still use the archive checks in save.
    fileprivate func matchesPublishedTemplate(_ plan: LioPlanSummary?) -> Bool {
        guard session != nil else { return true }
        guard let source, authorizes(source), let plan else { return false }
        return source.isSaved(plan)
    }

    var current: Bool { isCurrent() }

    /// The file was written by a newer app: it is never rewritten, so its canvases stay on the phone.
    struct UnsupportedVersion: Error, Equatable { let version: Int }

    private struct Header: Codable { let version: Int }
    /// #2427: the canvas a trip had before "Use the new version", kept beside it so the switch can still be undone
    /// after the screen was left. At most one per trip; files without any read as none, and older builds skip the key.
    struct Undo: Codable, Equatable { let tripID: String; let canvas: LioTripCanvas }
    private struct Archive: Codable { let version: Int; let canvases: [LioTripCanvas]; var undo: [Undo]? }
    private struct Lenient<Value: Decodable>: Decodable {
        let value: Value?
        init(from decoder: Decoder) throws { value = try? Value(from: decoder) }
    }
    private struct ArchiveRead: Decodable {
        // The undo list is read leniently as a whole too: a kept undo of the wrong shape costs only the undo.
        let version: Int; let canvases: [Lenient<LioTripCanvas>]; let undo: Lenient<[Lenient<Undo>]>?
    }

    /// A missing or damaged file reads as no canvases (the traveller starts again from the saved plan); a file this
    /// build cannot read (a newer app's, or one the phone cannot open now) throws, so nothing is written over it.
    func load() throws -> [LioTripCanvas] { try read().canvases }

    /// What the file holds, and whether it held anything this build could not use (an unreadable file, a canvas that
    /// does not decode or is not valid). Saving over such a file first keeps a copy of it (`keepDamagedCopy`). A kept
    /// undo that cannot be used is dropped without counting as damage: losing it costs only the undo.
    private func read() throws -> (canvases: [LioTripCanvas], undo: [Undo], damaged: Bool) {
        guard isCurrent() else { throw CancellationError() }
        let data: Data
        do {
            data = try Data(contentsOf: file)
        } catch let error as CocoaError where error.code == .fileReadNoSuchFile {
            return ([], [], false)
        }
        let decoder = JSONDecoder()
        guard let header = try? decoder.decode(Header.self, from: data) else { return ([], [], true) }
        guard header.version == Self.currentVersion else { throw UnsupportedVersion(version: header.version) }
        guard let archive = try? decoder.decode(ArchiveRead.self, from: data) else { return ([], [], true) }
        let decoded = archive.canvases.compactMap(\.value)
        let usable = decoded.filter(\.isValid)
        let trips = Set(usable.map(\.tripID))
        let undo = (archive.undo?.value ?? []).compactMap(\.value).filter {
            trips.contains($0.tripID) && $0.canvas.tripID == $0.tripID && $0.canvas.isValid
        }
        return (usable, undo, usable.count != archive.canvases.count)
    }

    /// The damaged-file copies kept beside the file, newest first. The names are fixed (a ring of three) so that account
    /// cleanup can remove exactly these (`LioTripHomeCleanup`) and a long run of bad writes cannot fill the phone.
    public static let damagedCopyNames = (1...3).map { "trip-canvas.damaged-\($0).json" }

    /// Before a damaged file is replaced by a save, its bytes are kept as `trip-canvas.damaged-1.json` (the older copies
    /// move one place down and the oldest goes), in the same protected folder, with the same file protection, and
    /// removed with the account's trip home. So one bad canvas or one bad write never costs the traveller the rest of
    /// the file for good. Nothing is kept for a file that was fine. If the copy cannot be written the save fails and the
    /// damaged file stays as it is.
    private func keepDamagedCopy() throws {
        let manager = FileManager.default
        let names = Self.damagedCopyNames
        let bytes = try Data(contentsOf: file)
        func url(_ name: String) -> URL { directory.appendingPathComponent(name) }
        try? manager.removeItem(at: url(names[2]))
        for index in stride(from: 1, through: 0, by: -1) where manager.fileExists(atPath: url(names[index]).path) {
            try manager.moveItem(at: url(names[index]), to: url(names[index + 1]))
        }
        #if os(iOS)
        try bytes.write(to: url(names[0]), options: [.atomic, .completeFileProtection])
        #else
        try bytes.write(to: url(names[0]), options: .atomic)
        #endif
    }

    func canvas(for tripID: String) throws -> LioTripCanvas? { try load().first { $0.tripID == tripID } }

    /// #2427: the trip's canvas and the one kept to undo "Use the new version", if any.
    typealias Entry = (canvas: LioTripCanvas?, undo: LioTripCanvas?)

    func entry(for tripID: String) throws -> Entry {
        let (all, undo, _) = try read()
        return entry(for: tripID, in: all, undo: undo)
    }

    private func entry(for tripID: String, in all: [LioTripCanvas], undo: [Undo]) -> Entry {
        (all.first { $0.tripID == tripID }, undo.first { $0.tripID == tripID }?.canvas)
    }

    enum SaveError: Error, Equatable { case invalidEntry, changed, stalePlaces(LioPlanSummary) }

    /// Saves the canvas. Every save replaces the trip's kept undo: `undo` is kept only when given, so the next save
    /// without one (any other change, an undo) drops it.
    func save(_ canvas: LioTripCanvas, undo: LioTripCanvas? = nil, replacing expected: Entry? = nil,
              basedOn original: LioPlanSummary? = nil) throws {
        let (all, kept, damaged) = try read()
        // Reject anything that the archive reader would discard, before touching the previous entry.
        guard canvas.isValid else { throw SaveError.invalidEntry }
        if let undo, undo.tripID != canvas.tripID || !undo.isValid { throw SaveError.invalidEntry }
        if let expected, entry(for: canvas.tripID, in: all, undo: kept) != expected { throw SaveError.changed }
        if canvas.source == .template, canvas.sourceVersion == 0, directory.lastPathComponent == LioTripHomeStore.directoryName {
            // Both the canvas and delayed "Want to go" callbacks write here. An unchanged canvas file
            // alone is not evidence that the separately saved v0 template still has the same places.
            let folder = LioSavedPlans.storageDirectory(inMessageDirectory: directory.deletingLastPathComponent())
            let plans = try LioSavedPlans(directory: folder, isCurrent: isCurrent).load()
            if let plan = plans.first(where: { $0.tripID == canvas.tripID }) {
                guard plan.source == .template, plan.tripVersion == 0 else { throw SaveError.changed }
                // A delete leaves no point to compare in the result. Verify its input as well.
                if let original, original != plan { throw SaveError.stalePlaces(plan) }
                guard LioTripCanvas.resolved(stored: canvas, plan: plan) == canvas else { throw SaveError.stalePlaces(plan) }
            } else if canvas.changedOnPhone == true || expected != nil || all.contains(where: { $0.tripID == canvas.tripID }) {
                // A standalone template can still be opened for the first time, never edited over a missing source.
                throw SaveError.changed
            }
        }
        if damaged { try keepDamagedCopy() }
        let canvases = Array(([canvas] + all.filter { $0.tripID != canvas.tripID }).prefix(Self.maximumCount))
        let trips = Set(canvases.map(\.tripID))
        let others = kept.filter { $0.tripID != canvas.tripID && trips.contains($0.tripID) }
        try write(canvases, undo: (undo.map { [Undo(tripID: canvas.tripID, canvas: $0)] } ?? []) + others)
    }

    func remove(_ tripID: String) throws {
        let (all, kept, damaged) = try read()
        guard all.contains(where: { $0.tripID == tripID }) else { return }
        if damaged { try keepDamagedCopy() }
        try write(all.filter { $0.tripID != tripID }, undo: kept.filter { $0.tripID != tripID })
    }

    private func write(_ canvases: [LioTripCanvas], undo: [Undo]) throws {
        guard isCurrent() else { throw CancellationError() }
        try FileManager.default.createDirectory(at: directory, withIntermediateDirectories: true,
                                                attributes: [.posixPermissions: 0o700])
        var stored = directory
        var attributes = URLResourceValues()
        attributes.isExcludedFromBackup = true
        try stored.setResourceValues(attributes)
        let data = try JSONEncoder().encode(Archive(version: Self.currentVersion, canvases: canvases,
                                                    undo: undo.isEmpty ? nil : undo))
        #if os(iOS)
        try data.write(to: file, options: [.atomic, .completeFileProtection])
        #else
        try data.write(to: file, options: .atomic)
        #endif
    }
}

/// One trip's canvas as the screen edits it. Every change is one step: it is written to the phone, and the step before
/// it is kept so the last change can be undone. A canvas that could not be read from the phone is shown from the saved
/// plan but not written, so an unreadable file is never overwritten.
@MainActor @Observable
final class LioTripCanvasModel {
    /// What the last change did, for the "· Undo" bar.
    struct Notice: Equatable {
        enum Kind: Equatable { case added, moved, edited, removed, dayAdded, newerTaken, newerDeclined }
        let kind: Kind
        let nameZH: String
        let nameEN: String

        func text(_ language: LioLanguage) -> String {
            let name = language == .chinese ? nameZH : nameEN
            switch kind {
            case .added: return language.text("Added “\(name)”", "已加入「\(name)」")
            case .moved: return language.text("Moved “\(name)”", "已移动「\(name)」")
            case .edited: return language.text("Changed “\(name)”", "已修改「\(name)」")
            case .removed: return language.text("Removed “\(name)”", "已删除「\(name)」")
            case .dayAdded: return language.text("Added a day", "已加一天")
            case .newerTaken: return language.text("Switched to Lio’s new version", "已换成 Lio 的新版本")
            case .newerDeclined: return language.text("Kept your version", "已保留你的版本")
            }
        }
    }

    private let store: LioTripCanvasStore?
    /// P01: local wishlist store consulted even in Journey mode so places saved from Chat / Explore / Stay / Picks
    /// appear in Full Plan → "Want to go" (merged + deduplicated) instead of vanishing into a separate silo.
    private let localWishStore: LioTripCanvasStore?
    /// P01: IDs of wishes currently displayed from `localWishStore` that do not yet exist in the cloud Journey.
    private(set) var localOnlyWishIDs: Set<String> = []
    /// #2644 P4-g4 / #2428: set while the journey is this canvas's source (`G2CJourneyEnabled`). Then nothing is kept
    /// on the phone: every change is one write to the journey (`LioJourneyCanvasOps`), shown at once and replaced by
    /// the server's Trip when the answer comes. The server's version wins: a change made on an older version is not
    /// saved (`updated`), the canvas shows the new version, and the traveler makes the change again on it.
    private let journey: LioJourneyStore?
    /// The journey write in progress or last finished, for the screen to show (U-4 / #2840 own the words and look).
    enum JourneyWrite: Equatable {
        case saving
        case saved
        /// Not known yet: the change stays shown and is settled by the store's `reconcile()` by its id.
        case unknown(actionID: String)
        /// The trip changed meanwhile (`version` / `journey`): the canvas shows the new version; make the change again.
        case updated
        /// Not saved for another reason (nil: this build could not express the change as an operation).
        case refused(JourneyV1.Reason?)
        /// Nothing was sent or the answer was a failure (signed out, offline before sending, …).
        case failed
    }
    private(set) var journeyWrite: JourneyWrite?
    /// The Trip version the last saved write of this screen made, when undoing goes back exactly that write: the
    /// server undoes its latest version, so a write of wishes only (no new version), one the server cannot undo (a
    /// wish placed on a day or a stop moved to "want to go"), or any version made since (a Lio change accepted) has none.
    private var undoTarget: LioJourneyStore.DisplayIdentity?
    private var displayed: LioJourneyStore.DisplayIdentity?
    /// The write on its way; one at a time (a change made meanwhile is not taken).
    @ObservationIgnored private(set) var writing: Task<Void, Never>?
    private let makeID: @MainActor () -> String
    // Undo can restore identical values. A form opened before the change must not become current again.
    @ObservationIgnored private var activeTimeEdit: UUID?
    private(set) var canvas: LioTripCanvas {
        didSet {
            templateGeneration = UUID()
            activeTimeEdit = nil
            activePlaceForm = nil
            placeUndo = nil
        }
    }
    // Keep the local source, not a projection of a particular saved plan. A second window can
    // open after a replacement, while the archive still owns the complete pre-change points.
    @ObservationIgnored private var templateBasis: LioTripCanvas?
    private var beforePlan: LioPlanSummary?
    private var before: LioTripCanvas? {
        didSet { beforePlan = before == nil ? nil : latestPlan }
    }
    /// Another screen may save a wish, dismiss undo, or switch to the same plan from a different edit.
    @ObservationIgnored private var lastStored: LioTripCanvasStore.Entry = (nil, nil)
    /// The file exists but could not be read: nothing is written until it can be.
    private var unread = false
    /// Set when the last write did not reach the phone; cleared by the next one that does.
    private(set) var saveFailed = false
    private(set) var notice: Notice?
    /// #2332: the newest copy of the plan this screen has seen.
    private var latestPlan: LioPlanSummary?
    private(set) var sourceUnavailable = false
    private(set) var templateGeneration = UUID() {
        didSet { activeDrag = nil }
    }

    init(plan: LioPlanSummary?, store: LioTripCanvasStore?, lookup: any LioPlaceLookup = LioPlaceLookups.standard,
         makeID: @escaping @MainActor () -> String = { "p-" + UUID().uuidString }) {
        self.store = store
        self.localWishStore = store
        journey = nil
        self.makeID = makeID
        latestPlan = plan
        let tripID = plan?.tripID ?? LioTripCanvas.standaloneID
        var stored: LioTripCanvas?
        var storedUndo: LioTripCanvas?
        var unreadable = false
        if let store {
            do {
                (stored, storedUndo) = try store.entry(for: tripID)
            } catch {
                unreadable = true
            }
        }
        unread = unreadable
        lastStored = (stored, storedUndo)
        if let plan {
            canvas = Self.project(stored, onto: plan, store: store)
            // #1997: a popular route's canvas not made yet (the route was saved before the canvas switch was on) gets
            // its places looked up here, so it matches the one "Use as my trip" makes.
            if stored == nil, plan.source == .template {
                canvas = canvas.resolvingPlaces(with: lookup, city: plan.templateCityID)
            }
        } else {
            canvas = stored ?? LioTripCanvas(emptyTripID: tripID)
        }
        // #2427: restore undo only for the exact saved canvas, before a same-version display refresh.
        if let storedUndo, let stored, canvas == stored {
            before = storedUndo
            notice = Notice(kind: .newerTaken, nameZH: "", nameEN: "")
        }
        if let stored, let plan, plan.source == .chat, stored.sourceVersion == plan.tripVersion {
            canvas = Self.currentCanvas(canvas, for: plan)
        }
        if plan?.source == .template { templateBasis = stored ?? canvas }
        if plan != nil {
            let unified = Self.mergingLocalWishes(into: canvas, localWishStore: store, tripID: nil, includeTripCanvas: false)
            if unified.localIDs != localOnlyWishIDs || unified.canvas != canvas {
                canvas = unified.canvas
                localOnlyWishIDs = unified.localIDs
            }
        }
        if let store, let source = store.source, store.authorizes(source), canvas.source == .template {
            observeTemplate(source)
        }
    }

    private static func project(_ stored: LioTripCanvas?, onto plan: LioPlanSummary,
                                store: LioTripCanvasStore?) -> LioTripCanvas {
        var canvas = LioTripCanvas.resolved(stored: stored, plan: plan)
        if plan.source == .template, let names = store?.displayNames.byTrip[plan.tripID] {
            for (id, alias) in names {
                guard let point = canvas.point(id), point.kind == .unspecified,
                      point.coordinate == nil, point.address == nil, point.placeID == nil,
                      point.nameZH == alias.destination && point.nameEN == alias.destination else { continue }
                canvas.edit(id, name: alias.label)
            }
        }
        return canvas
    }

    // Observation fires before publication. Re-arm synchronously so A → B → A retires drafts
    // even if SwiftUI never draws B. An unrelated trip publishing does not invalidate this one.
    private func observeTemplate(_ source: LioSavedPlansModel) {
        let tripID = canvas.tripID
        let current = withObservationTracking {
            source.plans.first { $0.tripID == tripID }
        } onChange: { [weak self, weak source] in
            MainActor.assumeIsolated {
                if let self, let source { self.observeTemplate(source) }
            }
        }
        if current != latestPlan {
            activeTimeEdit = nil
            activePlaceForm = nil
            templateGeneration = UUID()
            placeUndo = nil
        }
    }

    /// #2644 P4-g4 + P01: the canvas of the journey (its Trip and its wishes), written through `journey`,
    /// merged & deduplicated with any locally saved wishlist places in `store` so "Save to wishlist" from
    /// Chat / Explore / Stay / Picks always surfaces in Full Plan → "Want to go".
    init(journey: LioJourneyStore, store: LioTripCanvasStore? = nil,
         makeID: @escaping @MainActor () -> String = { "p-" + UUID().uuidString }) {
        self.store = nil
        self.localWishStore = store
        self.journey = journey
        self.makeID = makeID
        displayed = journey.displayIdentity
        let base = journey.visibleSnapshot.map(LioTripCanvas.init(journey:)) ?? LioTripCanvas(emptyTripID: LioTripCanvas.journeyID)
        let unified = Self.mergingLocalWishes(into: base, localWishStore: store,
                                              tripID: journey.visibleSnapshot?.trip?.tripID, includeTripCanvas: true)
        canvas = unified.canvas
        localOnlyWishIDs = unified.localIDs
    }

    var isJourney: Bool { journey != nil }

    func follows(_ current: LioJourneyStore?) -> Bool {
        guard let journey else { return true }
        return journey === current && journey.visibleSnapshot != nil
    }

    /// Re-reads locally saved wishlist items (e.g. after returning from Chat, Explore, Stay, or Picks)
    /// and merges them into the displayed wishlist with deduplication (P01).
    func refreshLocalWishes() {
        guard let localWishStore else { return }
        if let journey {
            guard writing == nil, let snapshot = journey.visibleSnapshot else { return }
            let base = LioTripCanvas(journey: snapshot)
            let unified = Self.mergingLocalWishes(into: base, localWishStore: localWishStore,
                                                  tripID: snapshot.trip?.tripID, includeTripCanvas: true)
            if unified.canvas != canvas || unified.localIDs != localOnlyWishIDs {
                localOnlyWishIDs = unified.localIDs
                canvas = unified.canvas
            }
            return
        }
        guard canvas.tripID != LioTripCanvas.standaloneID else { return }
        var base = canvas
        base.wishlist.removeAll { localOnlyWishIDs.contains($0.id) }
        let unified = Self.mergingLocalWishes(into: base, localWishStore: localWishStore,
                                              tripID: nil, includeTripCanvas: false)
        if unified.canvas != canvas || unified.localIDs != localOnlyWishIDs {
            localOnlyWishIDs = unified.localIDs
            canvas = unified.canvas
        }
    }

    private static func mergingLocalWishes(
        into base: LioTripCanvas,
        localWishStore: LioTripCanvasStore?,
        tripID: String?,
        includeTripCanvas: Bool
    ) -> (canvas: LioTripCanvas, localIDs: Set<String>) {
        guard let localWishStore else { return (base, []) }
        let local = LioUnifiedWishlist.localWishes(in: localWishStore, tripID: includeTripCanvas ? tripID : nil)
        guard !local.isEmpty else { return (base, []) }
        let primaryIDs = Set(base.wishlist.map(\.id))
        let merged = LioUnifiedWishlist.merged(
            primary: base.wishlist,
            local: local,
            excludingScheduled: base.days.flatMap(\.points)
        )
        let addedIDs = Set(merged.map(\.id)).subtracting(primaryIDs)
        guard !addedIDs.isEmpty else { return (base, []) }
        var copy = base
        copy.wishlist = merged
        return (copy, addedIDs)
    }

    /// The journey was read again (a Lio change accepted, another device): the canvas follows it unless a write of
    /// this screen is still on its way.
    func receiveJourney() {
        guard let journey else { return }
        if journey.displayIdentity != undoTarget { undoTarget = nil }
        guard writing == nil || displayed != journey.displayIdentity else { return }
        displayed = journey.displayIdentity
        guard let snapshot = journey.visibleSnapshot else { return }
        // A write whose outcome was not known is settled now (by its id): the canvas is the server's, whatever it was.
        if case .unknown(let id) = journeyWrite, !journey.unresolved.contains(id) { journeyWrite = nil }
        let base = LioTripCanvas(journey: snapshot)
        let unified = Self.mergingLocalWishes(into: base, localWishStore: localWishStore,
                                              tripID: snapshot.trip?.tripID, includeTripCanvas: true)
        localOnlyWishIDs = unified.localIDs
        if unified.canvas != canvas { canvas = unified.canvas }
    }

    var storeID: UUID? { store?.id }
    var sessionIsCurrent: Bool { store?.current != false }
    /// The phone is keeping what the traveller changes.
    var persists: Bool { store?.current == true && !unread }
    /// In the journey: the last write of this screen was saved and nothing is on its way (the server undoes its latest
    /// version, exactly, or answers `undo_unavailable`).
    var canUndo: Bool {
        guard let journey else { return before != nil }
        return journeyWrite == .saved && writing == nil && undoTarget != nil && undoTarget == journey.displayIdentity
    }

    // MARK: - A newer version of the plan (#2332)

    /// A newer version of this trip than the canvas was made from, held back because the traveller changed the canvas
    /// here; nil when there is none, or once the traveller took it or kept their own.
    var newerPlan: LioPlanSummary? { canvas.isOutdated(by: latestPlan) ? latestPlan : nil }

    /// The same version may have gained, changed or lost a trusted address. Never write this
    /// refresh to the archive. Template slots follow the saved places, not a new copy of the route.
    private static func currentCanvas(_ existing: LioTripCanvas, for plan: LioPlanSummary) -> LioTripCanvas {
        if plan.source == .template, existing.source == .template, existing.tripID == plan.tripID,
           existing.sourceVersion == plan.tripVersion {
            return LioTripCanvas.resolved(stored: existing, plan: plan)
        }
        guard plan.source == .chat, existing.tripID == plan.tripID, existing.sourceVersion == plan.tripVersion,
              !existing.hasLocalChanges else { return existing }
        return LioTripCanvas(plan: plan)
    }

    func receive(_ plan: LioPlanSummary?, missingDetails: Set<String> = []) {
        if !missingDetails.contains(canvas.tripID), let plan,
           plan.tripID != canvas.tripID || plan.tripVersion < (latestPlan?.tripVersion ?? canvas.sourceVersion) { return }
        if plan != latestPlan || missingDetails.contains(canvas.tripID) {
            activeTimeEdit = nil
            activePlaceForm = nil
            placeUndo = nil
            templateGeneration = UUID()
        }
        guard journey == nil, sessionIsCurrent else { return }
        // Keep the last plan for undo and version comparisons. The selection can move to
        // another trip while this canvas stays open, so check this canvas's own ID.
        if missingDetails.contains(canvas.tripID) {
            sourceUnavailable = true
            return
        }
        guard let plan, plan.tripID == canvas.tripID else {
            if plan == nil, latestPlan?.source == .chat { sourceUnavailable = true }
            return
        }
        if let latestPlan, plan.tripVersion < latestPlan.tripVersion { return }
        sourceUnavailable = false
        if plan == latestPlan { return }
        latestPlan = plan
        if plan.tripVersion == canvas.sourceVersion {
            if plan.source == .template, let templateBasis, templateBasis.tripID == plan.tripID,
               templateBasis.source == .template, templateBasis.sourceVersion == plan.tripVersion {
                canvas = Self.project(templateBasis, onto: plan, store: store)
            } else {
                canvas = Self.currentCanvas(canvas, for: plan)
            }
            return
        }
        guard plan.tripVersion > canvas.sourceVersion, !canvas.hasLocalChanges else { return }
        canvas = LioTripCanvas(plan: plan)
        before = nil
        notice = nil
    }

    /// An edited canvas is still the traveller's. Hide superseded destinations only on the map,
    /// without changing any stored point, order, wish or undo. Never bind by display name.
    var mapCanvas: LioTripCanvas {
        if sourceUnavailable && canvas.source == .template {
            return LioTripCanvas(emptyTripID: canvas.tripID)
        }
        if let journey, journey.visibleSnapshot == nil || displayed != journey.displayIdentity {
            return journey.visibleSnapshot.map(LioTripCanvas.init(journey:)) ?? LioTripCanvas(emptyTripID: LioTripCanvas.journeyID)
        }
        guard let latestPlan, latestPlan.source == .chat,
              sourceUnavailable || (canvas.hasLocalChanges && latestPlan.tripVersion >= canvas.sourceVersion) else { return canvas }
        let current = sourceUnavailable ? [:] : Dictionary(uniqueKeysWithValues: LioTripCanvas(plan: latestPlan).days
            .flatMap(\.points).map { ($0.id, $0) })
        var display = canvas
        for segment in display.segments.indices {
            for day in display.segments[segment].days.indices {
                let points = display.segments[segment].days[day].points
                display.segments[segment].days[day].points = points.map { point in
                    guard point.address != nil || point.coordinate != nil else { return point }
                    let stop = current[point.id]
                    // A trip stop moved by the traveller is also marked user. Only a separate
                    // catalog place has its own identity when the current day no longer lists it.
                    if stop == nil && point.origin == .user && point.placeID != nil { return point }
                    if stop?.nameZH == point.nameZH, stop?.nameEN == point.nameEN,
                       stop?.coordinate == point.coordinate, stop?.address == point.address { return point }
                    var hidden = point
                    hidden.address = nil
                    hidden.coordinate = nil
                    return hidden
                }
            }
        }
        return display
    }

    /// #2428: the entire local merge is one undoable step.
    func takeNewer() {
        guard !sourceUnavailable, let plan = newerPlan else { return }
        guard let merged = canvas.takingNewer(plan) else {
            saveFailed = true
            return
        }
        replace(with: merged, kind: .newerTaken)
    }

    /// Keeps the traveller's canvas and stops offering this version; a later one is offered again.
    func keepMine() {
        guard !sourceUnavailable, let plan = newerPlan else { return }
        var kept = canvas
        kept.sourceVersion = plan.tripVersion
        replace(with: kept, kind: .newerDeclined)
    }

    private func replace(with next: LioTripCanvas, kind: Notice.Kind) {
        guard write(next, undo: kind == .newerTaken ? canvas : nil) else { return }
        before = canvas
        canvas = next
        notice = Notice(kind: kind, nameZH: "", nameEN: "")
    }

    // MARK: - Changes

    /// The day label and the save use the same snapshot, even if the plan refreshes under the sheet.
    struct StopDraft: Identifiable {
        let id: String
        let dayID: String
        let number: Int
        let date: String?
        fileprivate let original: LioTripCanvas
        fileprivate let generation: UUID
        fileprivate let storeID: UUID
    }

    enum AddStopResult { case added, unavailable, changed, invalid, notSaved }

    var canEditStops: Bool { persists && !sourceUnavailable && newerPlan == nil }
    var canAddStop: Bool { canEditStops }

    func stopDraft(for day: LioTripCanvas.Day) -> StopDraft? {
        guard canAddStop, let store, let number = canvas.dayNumber(day.id) else { return nil }
        return StopDraft(id: makeID(), dayID: day.id, number: number, date: day.date, original: canvas,
                         generation: templateGeneration, storeID: store.id)
    }

    /// Only the phone canvas has a store. Never turn a manual add into a journey or proposal write.
    func addStop(_ draft: StopDraft, name: String, time: String) -> AddStopResult {
        guard persists, storeID == draft.storeID, !sourceUnavailable else { return .unavailable }
        guard draft.generation == templateGeneration, draft.original == canvas, newerPlan == nil else { return .changed }
        var next = canvas
        guard let point = next.addStop(id: draft.id, toDay: draft.dayID, name: name, time: time) else { return .invalid }
        return commitLocal(next, point: point, kind: .added) ? .added : .notSaved
    }

    // A template has no increasing version. The same slot may describe a different place after an undo.
    struct PlaceForm: Identifiable {
        let id = UUID()
        let point: LioTripCanvas.Point
        fileprivate let plan: LioPlanSummary
        fileprivate let source: LioSavedPlansModel
    }

    struct PlaceReview {
        let change: LioSavedPlansModel.PlaceChange
        fileprivate let form: PlaceForm

        @MainActor func cancel() { form.source.cancelPlaceChange(change) }
    }

    private(set) var placeUndo: PlaceReview?
    func dismissReplacement() { placeUndo = nil }
    @ObservationIgnored private var activePlaceForm: UUID?

    func canReplace(_ point: LioTripCanvas.Point, using source: LioSavedPlansModel) -> Bool {
        guard canEditStops, !saveFailed, canvas.source == .template, canvas.sourceVersion == 0,
              let plan = latestPlan, plan.source == .template, plan.tripID == canvas.tripID, plan.tripVersion == 0,
              store?.authorizes(source) == true, source.isSaved(plan), LioRoadbookTemplates.checked[point.id] != nil,
              case .day = canvas.locate(point.id), canvas.point(point.id) == point else { return false }
        let matches = plan.itinerary.days.flatMap(\.stops).filter { $0.id == point.id }
        return matches.count == 1 && matches.first?.fixed != true
    }

    func placeForm(for point: LioTripCanvas.Point, using source: LioSavedPlansModel) -> PlaceForm? {
        guard canReplace(point, using: source), let plan = latestPlan else { return nil }
        let form = PlaceForm(point: point, plan: plan, source: source)
        activePlaceForm = form.id
        return form
    }

    func closePlaceForm(_ form: PlaceForm) {
        if activePlaceForm == form.id { activePlaceForm = nil }
    }

    func preview(_ form: PlaceForm, destination: LioSavedPlansModel.Destination,
                 using source: LioSavedPlansModel) -> PlaceReview? {
        guard activePlaceForm == form.id, source === form.source, latestPlan == form.plan,
              canReplace(form.point, using: source),
              let change = source.preparePlaceChange(in: form.plan, stopID: form.point.id, to: destination) else { return nil }
        return PlaceReview(change: change, form: form)
    }

    /// The saved plan is the only writer. No canvas write, taxi request or proposal acknowledgement.
    func confirm(_ review: PlaceReview, using source: LioSavedPlansModel) throws {
        let form = review.form
        defer { review.cancel() }
        guard activePlaceForm == form.id, source === form.source, latestPlan == form.plan,
              canReplace(form.point, using: source) else { throw LioSavedPlansModel.PlaceChangeError.changed }
        activePlaceForm = nil
        try checkLocalEntry()
        do {
            let updated = try source.confirmPlaceChange(review.change, in: form.plan)
            receive(updated)
            placeUndo = review
        } catch {
            reconcilePlaceRead(source)
            throw error
        }
    }

    func undoReplacement(using source: LioSavedPlansModel) throws {
        guard let review = placeUndo, review.form.source === source, let current = latestPlan,
              canEditStops, store?.authorizes(source) == true, source.isSaved(current) else { throw LioSavedPlansModel.PlaceChangeError.changed }
        try checkLocalEntry()
        do {
            let restored = try source.undoPlaceChange(review.change, in: current)
            receive(restored)
        } catch {
            if error is LioSavedPlansModel.PlaceChangeError || error is CancellationError ||
               error is LioSavedPlans.UnsupportedVersion { placeUndo = nil }
            reconcilePlaceRead(source)
            throw error
        }
    }

    private func checkLocalEntry() throws {
        guard let store, try store.entry(for: canvas.tripID) == lastStored else {
            throw LioSavedPlansModel.PlaceChangeError.changed
        }
    }

    /// #3250 has already read back once after any attempted write. Never use saveTemplate to probe missing data.
    private func reconcilePlaceRead(_ source: LioSavedPlansModel) {
        if let current = source.plans.first(where: { $0.tripID == canvas.tripID && $0.source == .template }) {
            receive(current)
        } else {
            receive(nil, missingDetails: [canvas.tripID])
        }
    }


    struct TimeDraft: Identifiable {
        let point: LioTripCanvas.Point
        let id = UUID()
        fileprivate let storeID: UUID
    }

    enum TimeResult { case saved, unchanged, tooLong, unavailable, changed, notSaved }

    func timeDraft(for id: String) -> TimeDraft? {
        guard canEditStops, let store, case .day = canvas.locate(id), let point = canvas.point(id) else { return nil }
        let draft = TimeDraft(point: point, storeID: store.id)
        activeTimeEdit = draft.id
        return draft
    }

    func endTimeEdit(_ draft: TimeDraft) {
        if activeTimeEdit == draft.id { activeTimeEdit = nil }
    }

    /// A slot may be a phrase. Keep the same name, verified place and row ID, including when clearing its time.
    func saveTime(_ time: String, for draft: TimeDraft) -> TimeResult {
        guard persists, storeID == draft.storeID, !sourceUnavailable else { return .unavailable }
        guard activeTimeEdit == draft.id, newerPlan == nil else { return .changed }
        let slot = time.trimmingCharacters(in: .whitespacesAndNewlines)
        guard slot.count <= LioTripCanvas.maximumTimeLength else { return .tooLong }
        var next = canvas
        guard next.edit(draft.point.id, time: .some(slot.isEmpty ? nil : slot)) else {
            endTimeEdit(draft)
            return .unchanged
        }
        return commitLocal(next, point: draft.point, kind: .edited) ? .saved : .notSaved
    }

    private func commitLocal(_ next: LioTripCanvas, point: LioTripCanvas.Point, kind: Notice.Kind) -> Bool {
        guard write(next) else { return false }
        before = canvas
        canvas = next
        notice = Notice(kind: kind, nameZH: point.nameZH, nameEN: point.nameEN)
        return true
    }

    func move(_ id: String, toDay dayID: String, at index: Int) {
        apply(.moved, point: id) { $0.move(id, toDay: dayID, at: index) }
    }

    func moveToEnd(_ id: String, ofDay dayID: String) {
        apply(.moved, point: id) { $0.moveToEnd(id, ofDay: dayID) }
    }

    func moveToWishlist(_ id: String) {
        apply(.moved, point: id) { $0.moveToWishlist(id) }
    }

    /// A point dropped on another takes its position.
    func drop(_ id: String, onto target: String) {
        apply(.moved, point: id) { $0.move(id, onto: target) }
    }

    func shift(_ id: String, by step: Int) {
        apply(.moved, point: id) { $0.shift(id, by: step) }
    }

    // Validate delayed callbacks against the presentation that created them. Neither a slot ID
    // nor even an equal point distinguishes the original place from a replacement followed by undo.
    func isCurrentPresentation(_ generation: UUID) -> Bool {
        guard sessionIsCurrent, !sourceUnavailable, templateGeneration == generation else { return false }
        if let journey { return journey.visibleSnapshot != nil && displayed == journey.displayIdentity }
        return canvas.source != .template || store?.matchesPublishedTemplate(latestPlan) != false
    }

    func performPresented(_ point: LioTripCanvas.Point, generation: UUID, _ action: (String) -> Void) -> Bool {
        guard isCurrentPresentation(generation), canvas.point(point.id) == point else { return false }
        action(point.id)
        return true
    }

    enum DropTarget {
        case wishlist
        case day(LioTripCanvas.Day)
        case point(LioTripCanvas.Point)
    }

    @ObservationIgnored private var dragPage: UUID?
    @ObservationIgnored private var activeDrag: (item: LioCanvasDragItem, point: LioTripCanvas.Point, generation: UUID)?

    func openDragPage() -> UUID {
        let page = UUID()
        activeDrag = nil
        dragPage = page
        return page
    }

    func closeDragPage(_ page: UUID) {
        guard dragPage == page else { return }
        activeDrag = nil
        dragPage = nil
    }

    // SwiftUI asks for the payload lazily. Never rebind an old row to the current slot.
    func beginDrag(_ point: LioTripCanvas.Point, generation: UUID, page: UUID?) -> LioCanvasDragItem {
        let item = LioCanvasDragItem()
        guard let page, page == dragPage, isCurrentPresentation(generation),
              canvas.point(point.id) == point else { return item }
        activeDrag = (item, point, generation)
        return item
    }

    func acceptDrop(_ items: [LioCanvasDragItem], on target: DropTarget, generation: UUID, page: UUID?) -> Bool {
        guard let page, page == dragPage, let drag = activeDrag, items == [drag.item] else { return false }
        activeDrag = nil
        guard generation == drag.generation else { return false }
        let previous = canvas
        let accepted = performPresented(drag.point, generation: generation) { id in
            switch target {
            case .wishlist: moveToWishlist(id)
            case .day(let day):
                guard canvas.days.contains(day) else { return }
                moveToEnd(id, ofDay: day.id)
            case .point(let point):
                guard canvas.point(point.id) == point else { return }
                drop(id, onto: point.id)
            }
        }
        return accepted && canvas != previous
    }

    @discardableResult
    func removePresented(_ point: LioTripCanvas.Point, generation: UUID) -> Bool {
        performPresented(point, generation: generation) { remove($0) }
    }

    func remove(_ id: String) {
        apply(.removed, point: id) { $0.remove(id) != nil }
    }

    func addWish(_ name: String) {
        let id = makeID()
        apply(.added, point: id) { $0.addWish(id: id, name: name) }
    }

    func edit(_ id: String, name: String? = nil, in language: LioLanguage = .chinese, time: String?? = nil) {
        apply(.edited, point: id) { $0.edit(id, name: name, in: language, time: time) }
    }

    func addDay() {
        apply(.dayAdded, point: nil) { $0.addDay() != nil }
    }

    /// Goes back one change. Undoing is itself not undoable.
    func undo() {
        if let journey {
            guard canUndo, let target = undoTarget else { return }
            journeyWrite = .saving
            writing = Task { [weak self] in
                guard target == journey.displayIdentity else { self?.superseded(); return }
                let outcome = await journey.undo()
                self?.settle(outcome, target: target, undoing: true, undoable: false)
            }
            return
        }
        guard let before else { return }
        // A stale screen must not report a successful undo if another writer changed the stored canvas.
        // Unsaved session-only edits can still be undone in memory.
        let needsWrite = notice?.kind == .newerTaken || lastStored.canvas == canvas || (canvas.source == .template && persists)
        let restored = before.source == .template && beforePlan == latestPlan
            ? before : latestPlan.map { Self.currentCanvas(before, for: $0) } ?? before
        let saved = write(restored)
        guard saved || !needsWrite else { return }
        canvas = restored
        self.before = nil
        notice = nil
    }

    /// Closing the bar gives up the undo. A kept undo of "Use the new version" leaves the phone with it, so it does not
    /// come back on reopening.
    func dismissNotice() {
        if notice?.kind == .newerTaken, before != nil {
            guard write(canvas) else { return }
            before = nil
        }
        notice = nil
    }

    /// Runs one change on a copy; only a change that did something is kept, noticed and written.
    private func apply(_ kind: Notice.Kind, point id: String?, _ mutate: (inout LioTripCanvas) -> Bool) {
        var next = canvas
        let named = id.flatMap { canvas.point($0) }
        guard mutate(&next) else { return }
        let point = id.flatMap { next.point($0) } ?? named
        if let journey {
            write(next, kind: kind, point: point, id: id, to: journey)
            return
        }
        // P1-4: in local plan mode, mutations on a merged standalone `"local"` wish must sync back to `"local"`
        // so deleting or promoting it to a day never resurrects it on reload or leaves duplicates behind.
        if let id, localOnlyWishIDs.contains(id) {
            handleLocalPlanMergedWishMutation(id: id, next: next, kind: kind, point: point, original: named)
            return
        }
        // A delayed local action must not repaint a replaced template or consume the previous undo on failure.
        if canvas.source == .template {
            guard write(next) else { return }
        }
        before = canvas
        canvas = next
        notice = Notice(kind: kind, nameZH: point?.nameZH ?? "", nameEN: point?.name(.english) ?? "")
        if canvas.source != .template { write(next) }
    }

    private func handleLocalPlanMergedWishMutation(
        id: String,
        next: LioTripCanvas,
        kind: Notice.Kind,
        point: LioTripCanvas.Point?,
        original: LioTripCanvas.Point?
    ) {
        // 1. Deleted from wishlist: delete directly from standalone `"local"` without polluting the plan archive.
        if next.point(id) == nil {
            if let removed = original ?? point {
                LioUnifiedWishlist.removeLocalWish(removed, from: localWishStore, tripID: nil)
            }
            localOnlyWishIDs.remove(id)
            before = nil
            canvas = next
            notice = Notice(kind: .removed, nameZH: point?.nameZH ?? "", nameEN: point?.name(.english) ?? "")
            return
        }
        // 2. Edited while still in wishlist: update in standalone `"local"` directly (preserving both ZH/EN edits & time).
        if case .wishlist? = next.locate(id), let updated = next.point(id) {
            if let localWishStore, var standalone = try? localWishStore.canvas(for: LioTripCanvas.standaloneID),
               case .wishlist(let index)? = standalone.locate(id) {
                standalone.wishlist[index] = updated
                standalone.changedOnPhone = true
                _ = try? localWishStore.save(standalone)
            }
            before = nil
            canvas = next
            notice = Notice(kind: kind, nameZH: updated.nameZH, nameEN: updated.name(.english))
            return
        }
        // 3. Promoted onto a trip day: write into the plan canvas (stripping other untouched `localOnlyWishIDs`),
        //    and once written, remove the promoted wish from standalone `"local"` so it cannot resurrect later.
        let promotedID = id
        localOnlyWishIDs.remove(promotedID)
        let saved = write(next)
        if !saved {
            localOnlyWishIDs.insert(promotedID)
            if canvas.source == .template { return }
        } else if let moved = original ?? point {
            LioUnifiedWishlist.removeLocalWish(moved, from: localWishStore, tripID: nil)
        }
        before = canvas
        canvas = next
        notice = Notice(kind: kind, nameZH: point?.nameZH ?? "", nameEN: point?.name(.english) ?? "")
    }

    private func write(_ next: LioTripCanvas, kind: Notice.Kind, point: LioTripCanvas.Point?, id: String?,
                       to journey: LioJourneyStore) {
        // P01: handle interactions on a locally saved wish merged into the Journey canvas.
        if let id, localOnlyWishIDs.contains(id) {
            handleLocalWishMutation(id: id, next: next, kind: kind, point: point, on: journey)
            return
        }
        guard writing == nil, let target = displayed, target == journey.displayIdentity else { return }
        guard let ops = LioJourneyCanvasOps.ops(point: id, before: canvas, after: next,
                                                context: .of(journey.snapshot)) else {
            journeyWrite = .refused(nil)
            return
        }
        canvas = next
        notice = Notice(kind: kind, nameZH: point?.nameZH ?? "", nameEN: point?.name(.english) ?? "")
        journeyWrite = .saving
        undoTarget = nil
        let undoable = !ops.contains { $0.name.hasPrefix("wish_") }
        let actionID = JourneyV1.newActionID()
        writing = Task { [weak self] in
            guard target == journey.displayIdentity else { self?.superseded(); return }
            let outcome = await journey.apply(ops, actionID: actionID)
            self?.settle(outcome, target: target, undoing: false, undoable: undoable)
        }
    }

    private func handleLocalWishMutation(
        id: String,
        next: LioTripCanvas,
        kind: Notice.Kind,
        point: LioTripCanvas.Point?,
        on journey: LioJourneyStore
    ) {
        let tripID = journey.visibleSnapshot?.trip?.tripID
        // 1. Removing a local-only wish deletes it directly from local storage without hitting the server.
        if next.point(id) == nil {
            if let removedPoint = point ?? canvas.point(id) {
                LioUnifiedWishlist.removeLocalWish(removedPoint, from: localWishStore, tripID: tripID)
            }
            localOnlyWishIDs.remove(id)
            canvas = next
            notice = Notice(kind: .removed, nameZH: point?.nameZH ?? "", nameEN: point?.name(.english) ?? "")
            return
        }
        // 2. Moving a local-only wish to a day (or editing it) promotes it into the Journey cleanly.
        guard writing == nil, let target = displayed, target == journey.displayIdentity, let moved = next.point(id) else { return }
        let text = moved.nameZH.isEmpty ? moved.nameEN : moved.nameZH
        guard !text.isEmpty else { return }
        let targetLocation = next.locate(id)
        canvas = next
        notice = Notice(kind: kind, nameZH: moved.nameZH, nameEN: moved.name(.english))
        journeyWrite = .saving
        undoTarget = nil
        writing = Task { [weak self] in
            guard let self else { return }
            guard target == journey.displayIdentity else { self.superseded(); return }
            let addOutcome = await journey.apply([.wishAdd(text)], actionID: JourneyV1.newActionID())
            guard case .saved = addOutcome else {
                self.settle(addOutcome, target: target, undoing: false, undoable: false)
                return
            }
            LioUnifiedWishlist.removeLocalWish(moved, from: self.localWishStore, tripID: tripID)
            self.localOnlyWishIDs.remove(id)
            if case .day(let segIndex, let dayIndex, let index)? = targetLocation,
               segIndex < next.segments.count,
               dayIndex < next.segments[segIndex].days.count {
                let day = next.segments[segIndex].days[dayIndex]
                if let dayNumber = next.dayNumber(day.id),
                   let newWish = journey.visibleSnapshot?.wishes.last(where: { $0.text == text }) {
                    let afterID: String? = index > 0 && index - 1 < day.points.count ? day.points[index - 1].id : nil
                    if let moveTarget = journey.displayIdentity {
                        let moveOutcome = await journey.apply(
                            [.wishToDay(newWish.wishID, day: dayNumber, after: afterID)],
                            actionID: JourneyV1.newActionID()
                        )
                        self.settle(moveOutcome, target: moveTarget, undoing: false, undoable: false)
                        return
                    }
                }
            }
            self.settle(addOutcome, target: target, undoing: false, undoable: false)
        }
    }

    private func superseded() {
        writing = nil
        undoTarget = nil
        journeyWrite = nil
        notice = nil
        follow()
    }

    private func settle(_ outcome: LioJourneyStore.Outcome, target: LioJourneyStore.DisplayIdentity,
                        undoing: Bool, undoable: Bool) {
        let current = journey?.displayIdentity
        if let id = target.trip?.tripID, id != current?.trip?.tripID || target.journeyID != current?.journeyID {
            superseded()
            return
        }
        writing = nil
        undoTarget = nil
        switch outcome {
        case .saved(let result):
            journeyWrite = undoing ? nil : .saved
            if undoable, let saved = result.trip, saved == current?.trip { undoTarget = current }
            if undoing { notice = nil }
            follow()
        case .notSaved(let result):
            journeyWrite = result.reason == .version || result.reason == .journey ? .updated : .refused(result.reason)
            follow()
        case .unknown(let id):
            journeyWrite = .unknown(actionID: id)
        case .failed:
            journeyWrite = .failed
            follow()
        }
    }

    /// The canvas the journey has now.
    private func follow() {
        displayed = journey?.displayIdentity
        guard let snapshot = journey?.visibleSnapshot else { return }
        let base = LioTripCanvas(journey: snapshot)
        let unified = Self.mergingLocalWishes(into: base, localWishStore: localWishStore,
                                              tripID: snapshot.trip?.tripID, includeTripCanvas: true)
        localOnlyWishIDs = unified.localIDs
        canvas = unified.canvas
    }

    @discardableResult
    private func write(_ next: LioTripCanvas, undo: LioTripCanvas? = nil) -> Bool {
        guard let store else {
            saveFailed = false
            return true
        }
        guard !unread else {
            saveFailed = true
            return false
        }
        do {
            // #2427: only the switch to a newer version keeps its undo on the phone.
            var disk = next
            // P1-4: never persist untouched standalone `"local"` wishes into a plan's own archive during unrelated edits.
            if !localOnlyWishIDs.isEmpty && disk.tripID != LioTripCanvas.standaloneID {
                disk.wishlist.removeAll { localOnlyWishIDs.contains($0.id) }
            }
            var aliases: [String: LioTripCanvasStore.DisplayNames.Alias] = [:]
            if let plan = latestPlan, plan.source == .template, plan.tripID == next.tripID {
                for stop in plan.itinerary.days.flatMap(\.stops)
                    where stop.kind == .unspecified && stop.place.mapPoint == nil {
                    guard let point = next.point(stop.id), point.kind == .unspecified,
                          point.placeID == nil, point.coordinate == nil, point.address == nil,
                          point.nameZH == point.nameEN, point.nameZH != stop.place.nameZH else { continue }
                    aliases[point.id] = .init(destination: stop.place.nameZH, label: point.nameZH)
                    disk.edit(point.id, name: stop.place.nameZH)
                }
            }
            try store.save(disk, undo: undo, replacing: lastStored, basedOn: latestPlan)
            store.displayNames.byTrip[next.tripID] = aliases.isEmpty ? nil : aliases
            if latestPlan?.source == .template { templateBasis = disk }
            lastStored = (disk, undo)
            saveFailed = false
            return true
        } catch LioTripCanvasStore.SaveError.stalePlaces(let current) {
            receive(current)
            saveFailed = true
            return false
        } catch {
            saveFailed = true
            return false
        }
    }
}
