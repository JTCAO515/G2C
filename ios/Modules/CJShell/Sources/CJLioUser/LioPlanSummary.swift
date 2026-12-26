import CJMessageHTTP
import Foundation
import Observation

/// #1453 / #1723: the one trip object a saved plan is. The day-by-day page, the roadbook and the trip home all
/// read its stored `itinerary`; `days` is only a view of that itinerary for the trip home's rules.
/// A chat card (LIO-trip-card.2/.3) carries names and times only, so its places are unconfirmed (`matched=false`:
/// no map marker, taxi or driver card). A popular-route template (#1725) carries checked addresses and GCJ-02 points.
struct LioPlanSummary: Equatable, Identifiable, Sendable {
    /// Where the trip came from: the chat (the server's trip, by id and version) or a popular-route template.
    enum Source: String, Codable, Sendable { case chat, template }

    struct Item: Codable, Equatable, Sendable {
        let id: String
        let label: String
        let startTime: String?
        let endTime: String?
        let fixed: Bool?
        /// The English name, for a template's checked places only; nil for a chat plan, whose one name is
        /// shown in both languages.
        var labelEN: String? = nil

        func label(_ language: LioLanguage) -> String { language == .chinese ? label : (labelEN ?? label) }
    }
    struct Day: Codable, Equatable, Sendable {
        let number: Int
        let date: String?
        let items: [Item]
    }

    let tripID: String
    let tripVersion: Int64
    let source: Source
    /// Nil for an undated plan.
    let startDate: String?
    let itinerary: LioRichItinerary
    /// #2010 (M-5): the saved memories the answer this plan came from was based on, as that answer showed them; nil
    /// when it had none (or the label switch was off when the plan was saved). Display only, so it is not part of
    /// what makes two plans the same (`==`): a trip is saved or not by its content, as before.
    var memoryUsed: LioTimelineWire.MemoryUsed? = nil

    var id: String { tripID }

    static func == (left: Self, right: Self) -> Bool {
        left.tripID == right.tripID && left.tripVersion == right.tripVersion && left.source == right.source
            && left.startDate == right.startDate && left.itinerary == right.itinerary
    }
    var title: String { itinerary.title }
    var undated: Bool { itinerary.undated }
    /// The itinerary's days as names and times (Chinese names, as the booking rules match them; a template's, or a
    /// checked chat place's, English names ride along for the English trip home).
    var days: [Day] {
        itinerary.days.map { day in
            Day(number: day.number, date: day.date, items: day.stops.map {
                Item(id: $0.id, label: $0.place.nameZH, startTime: $0.time, endTime: nil, fixed: $0.fixed,
                     labelEN: source == .template || $0.place.nameEN != $0.place.nameZH ? $0.place.nameEN : nil)
            })
        }
    }
    var stopCount: Int { itinerary.days.reduce(0) { $0 + $1.stops.count } }

    init(tripID: String, tripVersion: Int64, source: Source, startDate: String?, itinerary: LioRichItinerary) {
        self.tripID = tripID; self.tripVersion = tripVersion; self.source = source
        self.startDate = startDate; self.itinerary = itinerary
    }

    /// A chat plan: names and times only, every place unconfirmed.
    init(tripID: String, tripVersion: Int64, title: String, startDate: String?, undated: Bool, days: [Day]) {
        self.init(tripID: tripID, tripVersion: tripVersion, source: .chat, startDate: startDate,
                  itinerary: LioRichItinerary(title: title, undated: undated, days: days.map { day in
            LioRichItinerary.Day(number: day.number, date: day.date, theme: "", area: "", stops: day.items.map { item in
                LioRichItinerary.Stop(id: item.id, kind: .unspecified, text: "", time: item.startTime,
                                      place: .init(nameZH: item.label, nameEN: item.label, address: nil, matched: false, point: nil),
                                      note: nil, tip: nil, fixed: item.fixed)
            }, legs: [])
        }, lodgingArea: "", hotels: []))
    }

    init(_ trip: LioExplorationWire.Trip) {
        switch trip {
        case .calendar(let card):
            self.init(id: card.id, version: card.tripVersion, title: card.title, calendar: card.calendar, days: card.days)
        case .rich(let card):
            self.init(id: card.id, version: card.tripVersion, title: card.title, calendar: card.calendar, days: card.days)
        }
    }

    /// #1723 / #1725: a popular route saved as the traveller's trip, with its checked places (taxi and the
    /// driver card work). Id `template:<route>`, version 0; it stays on this phone only.
    init(template roadbook: LioRoadbook) {
        let route = roadbook.id.hasPrefix("template.") ? String(roadbook.id.dropFirst("template.".count)) : roadbook.id
        self.init(tripID: Self.templatePrefix + route, tripVersion: 0, source: .template, startDate: nil,
                  itinerary: roadbook.itinerary)
    }

    static let templatePrefix = "template:"

    private init(id: String, version: Int64, title: String, calendar: LioCalendarTripCard.CalendarState?,
                 days: [LioCalendarTripCard.Day]) {
        let start: String?
        switch calendar { case .dated(let date): start = date; case .undated, nil: start = nil }
        self.init(tripID: id, tripVersion: version, title: title, startDate: start, undated: start == nil,
                  days: days.enumerated().map { position, day in
            Day(number: day.index.map(Int.init) ?? position + 1, date: day.date, items: day.items.map {
                Item(id: $0.id, label: $0.label, startTime: $0.startTime, endTime: $0.endTime, fixed: $0.fixed)
            })
        })
    }
}

extension LioRichItinerary {
    /// Plain text for the system share sheet: title, then each day's times and places.
    func shareText(_ language: LioLanguage) -> String {
        var lines = [title]
        for day in days {
            lines.append("")
            var heading = language.text("Day \(day.number)", "第 \(day.number) 天")
            if let date = day.date { heading += " · " + date }
            if !day.area.isEmpty { heading += " · " + day.area }
            lines.append(heading)
            for stop in day.stops {
                let name = stop.place.displayName(language)
                lines.append(stop.time.map { "\($0) \(name)" } ?? name)
            }
        }
        return lines.joined(separator: "\n")
    }
}

/// Plans the user saved on this device (#1453), newest first, in the signed-in account's message folder.
/// One file per account; account cleanup removes it. A newer version of a trip replaces the older copy.
@MainActor public struct LioSavedPlans {
    nonisolated public static let directoryName = "saved-plans"
    nonisolated public static let fileName = "saved-plans.json"
    nonisolated static let maximumCount = 50

    public static func storageDirectory(inMessageDirectory directory: URL) -> URL {
        directory.appendingPathComponent(directoryName, isDirectory: true)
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

    nonisolated static let currentVersion = 2

    /// The file was written by a newer app (a version this build does not know). It is never rewritten:
    /// reading throws this, so saving and removing stop before they write, and the newer trips stay on disk.
    struct UnsupportedVersion: Error, Equatable, Sendable { let version: Int }

    func load() throws -> [LioPlanSummary] {
        let plans = try records().map(\.plan)
        LioTravelProfileStore.shared.didReadSavedPlans(plans, directory: directory)
        return plans
    }

    nonisolated static func readFromDisk(in directory: URL) throws -> [LioPlanSummary] {
        try LioSavedPlansDiskReader.records(in: directory, requireIntact: false).map(\.plan)
    }

    public static func invalidateMemoryCache() {
        LioTravelProfileStore.shared.invalidateSavedPlans()
    }

    /// Keeps one copy per trip, the highest version; an older version never replaces a newer one.
    func save(_ plan: LioPlanSummary, at date: Date = Date()) throws {
        let all = try records()
        if let kept = all.first(where: { $0.plan.tripID == plan.tripID }), kept.plan.tripVersion > plan.tripVersion { return }
        try insert(plan, at: date, into: all)
    }

    private func insert(_ plan: LioPlanSummary, at date: Date,
                        into all: [(savedAt: Date, plan: LioPlanSummary)]) throws {
        let others = all.filter { $0.plan.tripID != plan.tripID }
        try write(Array(([(savedAt: date, plan: plan)] + others).prefix(Self.maximumCount)))
    }

    fileprivate enum TemplateUse {
        case read, createIfMissing
        /// The original storage API can save another language of an unedited popular route.
        case saveLanguage(Date)
    }

    /// Decide on the current account's file without suspending. A late "Use as my trip"
    /// must neither reset a v0 edit nor recreate a cached trip after its removal.
    fileprivate func usingTemplate(_ plan: LioPlanSummary, mode: TemplateUse) throws -> [LioPlanSummary] {
        let all = try records(requireIntact: true)
        let date: Date
        switch mode {
        case .read:
            return all.map(\.plan)
        case .createIfMissing:
            if all.contains(where: { $0.plan.tripID == plan.tripID }) { return all.map(\.plan) }
            date = Date()
        case .saveLanguage(let savedAt):
            if let existing = all.first(where: { $0.plan.tripID == plan.tripID }) {
                let originals = [LioLanguage.chinese, .english].flatMap(LioRoadbookTemplates.all)
                guard originals.contains(where: { LioPlanSummary(template: $0) == existing.plan }) else {
                    return all.map(\.plan)
                }
            }
            date = savedAt
        }
        try insert(plan, at: date, into: all)
        return try load()
    }

    /// #1725: saves a popular route as the traveller's trip (`template:<route>`, version 0, checked places).
    @discardableResult
    func saveTemplate(_ roadbook: LioRoadbook, at date: Date = Date()) throws -> LioPlanSummary {
        let plan = LioPlanSummary(template: roadbook)
        let current = try usingTemplate(plan, mode: .saveLanguage(date))
        guard let saved = current.first(where: { $0.tripID == plan.tripID && $0.source == .template }) else {
            throw LioSavedPlansModel.PlaceChangeError.changed
        }
        return saved
    }

    func remove(_ tripID: String) throws {
        let all = try records()
        guard all.contains(where: { $0.plan.tripID == tripID }) else { return }
        try write(all.filter { $0.plan.tripID != tripID })
    }

    /// Compare the exact saved trip before changing it. Keep its position in the list:
    /// a place edit must not silently select a different trip for the traveller.
    fileprivate func replaceTemplate(_ expected: LioPlanSummary, with updated: LioPlanSummary,
                                     willWrite: () -> Void) throws {
        var all = try records(requireIntact: true)
        guard let index = all.firstIndex(where: { $0.plan == expected }) else {
            throw LioSavedPlansModel.PlaceChangeError.changed
        }
        all[index].plan = updated
        try write(all, willWrite: willWrite)
    }

    private func records(requireIntact: Bool = false) throws -> [(savedAt: Date, plan: LioPlanSummary)] {
        guard isCurrent() else { throw CancellationError() }
        return try LioSavedPlansDiskReader.records(in: directory, requireIntact: requireIntact)
    }

    private func write(_ records: [(savedAt: Date, plan: LioPlanSummary)], willWrite: () -> Void = {}) throws {
        guard isCurrent() else { throw CancellationError() }
        try FileManager.default.createDirectory(at: directory, withIntermediateDirectories: true,
                                                attributes: [.posixPermissions: 0o700])
        var storedDirectory = directory
        var attributes = URLResourceValues()
        attributes.isExcludedFromBackup = true
        try storedDirectory.setResourceValues(attributes)
        let data = try JSONEncoder().encode(LioSavedPlansDiskReader.Archive(
            version: Self.currentVersion,
            records: records.map { LioSavedPlansDiskReader.Record(savedAt: $0.savedAt, plan: $0.plan) }
        ))
        willWrite()
        #if os(iOS)
        try data.write(to: file, options: [.atomic, .completeFileProtection])
        #else
        try data.write(to: file, options: .atomic)
        #endif
        LioTravelProfileStore.shared.didWriteSavedPlans(records.map(\.plan), directory: directory)
    }
}

private enum LioSavedPlansDiskReader {
    struct RecordV1: Codable {
        struct Plan: Codable {
            let tripID: String
            let tripVersion: Int64
            let title: String
            let startDate: String?
            let undated: Bool
            let days: [LioPlanSummary.Day]
        }
        let savedAt: Date
        let plan: Plan
    }

    struct Record: Codable {
        struct Trip: Codable {
            let title: String
            let undated: Bool
            let days: [LioRoadbookArchive.Day]
            let lodgingArea: String
            let hotels: [LioRoadbookArchive.Hotel]
        }
        let savedAt: Date
        let tripID: String
        let tripVersion: Int64
        let source: LioPlanSummary.Source
        let startDate: String?
        let trip: Trip
        let memoryUsed: LenientMemoryUsed?

        init(savedAt: Date, plan: LioPlanSummary) {
            self.savedAt = savedAt
            memoryUsed = plan.memoryUsed.map { LenientMemoryUsed(value: MemoryUsedRecord($0)) }
            tripID = plan.tripID; tripVersion = plan.tripVersion; source = plan.source; startDate = plan.startDate
            let itinerary = plan.itinerary
            trip = Trip(title: itinerary.title, undated: itinerary.undated, days: LioRoadbookArchive.days(itinerary),
                        lodgingArea: itinerary.lodgingArea, hotels: LioRoadbookArchive.hotels(itinerary))
        }

        func plan() throws -> LioPlanSummary {
            guard !tripID.isEmpty else { throw LioRoadbookArchive.Failure.invalidValue }
            var plan = LioPlanSummary(tripID: tripID, tripVersion: tripVersion, source: source, startDate: startDate,
                                      itinerary: try LioRoadbookArchive.itinerary(title: trip.title, undated: trip.undated,
                                                                                  days: trip.days, lodgingArea: trip.lodgingArea,
                                                                                  hotels: trip.hotels))
            plan.memoryUsed = memoryUsed?.value?.memoryUsed
            return plan
        }
    }

    struct MemoryUsedRecord: Codable {
        struct Item: Codable { let itemID: String; let title: String }
        let items: [Item]
        let total: Int

        init(_ used: LioTimelineWire.MemoryUsed) {
            items = used.items.map { Item(itemID: $0.itemID, title: $0.title) }
            total = used.total
        }

        var memoryUsed: LioTimelineWire.MemoryUsed? {
            LioTimelineWire.MemoryUsed.validated(items.map { .init(itemID: $0.itemID, title: $0.title) }, total: total)
        }
    }

    struct LenientMemoryUsed: Codable {
        let value: MemoryUsedRecord?
        init(value: MemoryUsedRecord?) { self.value = value }
        init(from decoder: Decoder) throws { value = try? MemoryUsedRecord(from: decoder) }
        func encode(to encoder: Encoder) throws { try value?.encode(to: encoder) }
    }

    struct Header: Codable { let version: Int }
    struct ArchiveV1: Codable { let version: Int; let records: [RecordV1] }
    struct Lenient<Value: Decodable>: Decodable {
        let value: Value?
        init(from decoder: Decoder) throws { value = try? Value(from: decoder) }
    }
    struct ArchiveV2Read: Decodable { let version: Int; let records: [Lenient<Record>] }
    struct Archive: Encodable { let version: Int; let records: [Record] }

    static func records(in directory: URL, requireIntact: Bool) throws -> [(savedAt: Date, plan: LioPlanSummary)] {
        let file = directory.appendingPathComponent(LioSavedPlans.fileName)
        let data: Data
        do {
            data = try Data(contentsOf: file)
        } catch let error as CocoaError where error.code == .fileReadNoSuchFile {
            return []
        }
        let decoder = JSONDecoder()
        let found: [(savedAt: Date, plan: LioPlanSummary)]
        switch try decoder.decode(Header.self, from: data).version {
        case 1:
            found = try decoder.decode(ArchiveV1.self, from: data).records.map { record in
                let plan = record.plan
                return (record.savedAt, LioPlanSummary(tripID: plan.tripID, tripVersion: plan.tripVersion, title: plan.title,
                                                       startDate: plan.startDate, undated: plan.undated, days: plan.days))
            }
        case LioSavedPlans.currentVersion:
            let entries = try decoder.decode(ArchiveV2Read.self, from: data).records
            found = entries.compactMap { entry in
                guard let record = entry.value, let plan = try? record.plan() else { return nil }
                return (record.savedAt, plan)
            }
            // A place edit must not drop an unrelated record that the list skipped.
            if requireIntact && found.count != entries.count { throw LioRoadbookArchive.Failure.invalidValue }
        case let unknown:
            throw LioSavedPlans.UnsupportedVersion(version: unknown)
        }
        // One copy per trip, the highest version (newest saved on a tie).
        var best: [String: (savedAt: Date, plan: LioPlanSummary)] = [:]
        for entry in found {
            if let kept = best[entry.plan.tripID],
               (kept.plan.tripVersion, kept.savedAt) >= (entry.plan.tripVersion, entry.savedAt) { continue }
            best[entry.plan.tripID] = entry
        }
        if requireIntact && best.count != found.count { throw LioRoadbookArchive.Failure.invalidValue }
        return best.values.sorted { $0.savedAt != $1.savedAt ? $0.savedAt > $1.savedAt : $0.plan.tripID < $1.plan.tripID }
    }
}

/// Saved plans for the current account (#1453). Nothing shows once the account is no longer current, and a
/// failed write keeps the previous list; nothing is reported as saved.
@MainActor @Observable
final class LioSavedPlansModel {
    private let store: LioSavedPlans?
    private var cached: [LioPlanSummary]
    /// The saved-plans file is from a newer app: its trips are kept on disk but cannot be shown or changed
    /// here, so the list is not "no trips" and nothing is offered as saveable.
    private(set) var newerVersion = false

    init(store: LioSavedPlans?) {
        self.store = store
        cached = []
        reload()
    }

    var storeID: UUID? { store?.id }
    var available: Bool { store?.current == true }
    /// Saving needs a store this build can write: never over a newer app's file.
    var writable: Bool { available && !newerVersion }
    var unreadable: Bool { available && newerVersion }
    var plans: [LioPlanSummary] { available ? cached : [] }

    private func reload() {
        guard let store else { return }
        do {
            publish(try store.load())
        } catch is LioSavedPlans.UnsupportedVersion {
            newerVersion = true
        } catch {}
    }

    private func publish(_ current: [LioPlanSummary]) {
        if let pendingChange, !current.contains(pendingChange.original) { self.pendingChange = nil }
        if let undoableChange, !current.contains(undoableChange.revised) { self.undoableChange = nil }
        cached = current
        newerVersion = false
    }

    /// The same version of the same trip; a newer version of a saved trip can be saved again.
    func isSaved(_ plan: LioPlanSummary) -> Bool { plans.contains(plan) }

    // #2136 B. Only trips made from a popular route belong to this writer. A saved chat
    // summary, including a Journey projection, is never an editable server document.
    enum Destination {
        case name(String)
        case templateStop(String)
    }

    struct PlaceChange {
        fileprivate let id = UUID()
        fileprivate let original: LioPlanSummary
        fileprivate let revised: LioPlanSummary
        let before: LioRichItinerary.Stop
        let after: LioRichItinerary.Stop
    }

    enum PlaceChangeError: Error { case changed, readBackRequired }
    @ObservationIgnored private var pendingChange: PlaceChange?
    @ObservationIgnored private var undoableChange: PlaceChange?

    private static let editableTemplates = LioRoadbookTemplates.all(.chinese).map(LioPlanSummary.init(template:))

    /// A preview grants no write. Only an explicit choice of a checked template stop
    /// supplies a location. Text, even an exact match in the library, stays unlocated.
    func preparePlaceChange(in plan: LioPlanSummary, stopID: String, to destination: Destination) -> PlaceChange? {
        pendingChange = nil
        let routes = Self.editableTemplates
        guard writable, plan.source == .template, plan.tripVersion == 0, isSaved(plan),
              LioRoadbookTemplates.checked[stopID] != nil,
              let route = routes.first(where: { $0.tripID == plan.tripID }),
              route.itinerary.days.contains(where: { $0.stops.contains { $0.id == stopID } }) else { return nil }
        let trip = plan.itinerary
        let matches = trip.days.flatMap(\.stops).filter { $0.id == stopID }
        guard matches.count == 1, let old = matches.first, old.fixed != true else { return nil }
        let place: LioRichItinerary.Place
        let kind: LioRichItinerary.Kind
        switch destination {
        case .name(let raw):
            let name = raw.trimmingCharacters(in: .whitespacesAndNewlines)
            guard !name.isEmpty, name.count <= LioTripCanvas.maximumNameLength,
                  !name.contains(where: \.isNewline), LioPublicDisplay.permitsText(name) else { return nil }
            place = .init(nameZH: name, nameEN: name, address: nil, matched: false, point: nil)
            kind = .unspecified
        case .templateStop(let id):
            let choices = routes.flatMap { $0.itinerary.days }.flatMap(\.stops)
                .filter { $0.id == id }
            guard choices.count == 1, let chosen = choices.first, chosen.place.mapPoint != nil else { return nil }
            place = chosen.place
            kind = chosen.kind
        }
        guard place != old.place else { return nil }
        let next = LioRichItinerary.Stop(id: stopID, kind: kind, text: "", time: old.time, place: place,
                                         note: nil, tip: nil, fixed: old.fixed)
        let days = trip.days.map { day in
            LioRichItinerary.Day(number: day.number, date: day.date, theme: day.theme, area: day.area,
                                 stops: day.stops.map { $0.id == stopID ? next : $0 },
                                 legs: day.legs.filter { $0.fromID != stopID && $0.toID != stopID })
        }
        let itinerary = LioRichItinerary(title: trip.title, undated: trip.undated, days: days,
                                         lodgingArea: trip.lodgingArea, hotels: trip.hotels)
        var revised = LioPlanSummary(tripID: plan.tripID, tripVersion: plan.tripVersion, source: plan.source,
                                     startDate: plan.startDate, itinerary: itinerary)
        revised.memoryUsed = plan.memoryUsed
        let change = PlaceChange(original: plan, revised: revised, before: old, after: next)
        pendingChange = change
        return change
    }

    func cancelPlaceChange(_ change: PlaceChange) {
        if pendingChange?.id == change.id { pendingChange = nil }
    }

    func confirmPlaceChange(_ change: PlaceChange, in current: LioPlanSummary) throws -> LioPlanSummary {
        guard pendingChange?.id == change.id else { throw PlaceChangeError.changed }
        pendingChange = nil
        let result = try replace(change.original, with: change.revised, in: current)
        undoableChange = change
        return result
    }

    func undoPlaceChange(_ change: PlaceChange, in current: LioPlanSummary) throws -> LioPlanSummary {
        guard undoableChange?.id == change.id else { throw PlaceChangeError.changed }
        pendingChange = nil
        do {
            return try replace(change.revised, with: change.original, in: current)
        } catch {
            // A temporary failure before writing leaves the original undo available.
            // Never restore a consumed token, even if the same trip later returns.
            if error is PlaceChangeError || error is CancellationError || error is LioSavedPlans.UnsupportedVersion
                || !writable {
                undoableChange = nil
            }
            throw error
        }
    }

    private func replace(_ expected: LioPlanSummary, with updated: LioPlanSummary,
                         in current: LioPlanSummary) throws -> LioPlanSummary {
        guard let store, writable, current == expected, isSaved(expected) else { throw PlaceChangeError.changed }
        var attempted = false
        do {
            try store.replaceTemplate(expected, with: updated) {
                // The atomic write may commit even if we cannot observe its outcome.
                attempted = true
                undoableChange = nil
            }
        } catch PlaceChangeError.changed {
            reload()
            throw PlaceChangeError.changed
        } catch where attempted {
            cached.removeAll { $0.tripID == expected.tripID }
            reload()
            throw PlaceChangeError.readBackRequired
        }
        do {
            cached = try store.load()
        } catch {
            cached.removeAll { $0.tripID == expected.tripID }
            throw PlaceChangeError.readBackRequired
        }
        guard let saved = plans.first(where: { $0 == updated }) else { throw PlaceChangeError.readBackRequired }
        failedTripIDs.remove(saved.tripID)
        return saved
    }

    /// #1725: the popular route is saved as a trip (in either language; the id is the route's).
    func isSavedTemplate(_ roadbook: LioRoadbook) -> Bool {
        let id = LioPlanSummary(template: roadbook).tripID
        return plans.contains { $0.tripID == id && $0.source == .template }
    }

    /// #1976: trips whose last save did not reach the phone (a full disk, a locked phone). Cleared by a save that does.
    private(set) var failedTripIDs: Set<String> = []
    func saveFailed(_ plan: LioPlanSummary) -> Bool { failedTripIDs.contains(plan.tripID) }

    func save(_ plan: LioPlanSummary) {
        guard let store else { return }
        do {
            // An open sheet may predate a replacement, its undo or removal. Only
            // “Use as my trip” can create a built-in template. A chat ID can coincide
            // with a template ID, so check both sources against the current file.
            if Self.editableTemplates.contains(where: { $0.tripID == plan.tripID }) {
                let current = try store.usingTemplate(plan, mode: .read)
                let saved = current.first { $0.tripID == plan.tripID }
                if plan.source == .template || saved?.source == .template {
                    publish(current)
                    if saved == plan { failedTripIDs.remove(plan.tripID) }
                    else { failedTripIDs.insert(plan.tripID) }
                    return
                }
            }
            try store.save(plan)
            failedTripIDs.remove(plan.tripID)
        } catch is CancellationError {
            // The account is no longer current: nothing to show.
        } catch {
            failedTripIDs.insert(plan.tripID)
        }
        reload()
    }

    /// #1723 PR-2: chat trips whose places are being read before they are saved.
    private(set) var savingTripIDs: Set<String> = []
    func isSaving(_ plan: LioPlanSummary) -> Bool { savingTripIDs.contains(plan.tripID) }

    /// #1723 PR-2 (places read on): a saved copy of this trip at this version or newer counts as saved, since it
    /// may carry the read's confirmed places or the newer version the read found.
    func hasSavedCopy(of plan: LioPlanSummary) -> Bool {
        plans.contains { $0.tripID == plan.tripID && $0.tripVersion >= plan.tripVersion }
    }

    /// #1723 PR-2: reads the card's trip for its places, then saves what that decided (the summary on any doubt or
    /// failure, within the reader's deadline). Nil when nothing was started (no store, or already saving it).
    @discardableResult
    func save(_ plan: LioPlanSummary, reference: LioChatTripReference,
              places: LioChatTripPlaces) async -> LioChatTripPlaces.Outcome? {
        guard store != nil, savingTripIDs.insert(plan.tripID).inserted else { return nil }
        defer { savingTripIDs.remove(plan.tripID) }
        let result = await places.plan(for: reference, summary: plan)
        // #2010: the read replaces the places (or the whole trip), not what the answer was based on.
        var saved = result.plan
        saved.memoryUsed = plan.memoryUsed
        save(saved)
        return result.outcome
    }

    /// #1725: saves a popular route as a trip with checked places; nil when nothing was saved.
    @discardableResult
    func saveTemplate(_ roadbook: LioRoadbook) -> LioPlanSummary? {
        guard let store, writable, roadbook.source == .template else { return nil }
        let plan = LioPlanSummary(template: roadbook)
        do {
            let known = cached.contains { $0.tripID == plan.tripID }
            publish(try store.usingTemplate(plan, mode: known ? .read : .createIfMissing))
            guard let saved = plans.first(where: { $0.tripID == plan.tripID && $0.source == .template }) else { return nil }
            failedTripIDs.remove(plan.tripID)
            return saved
        } catch is LioSavedPlans.UnsupportedVersion {
            newerVersion = true
            return nil
        } catch {
            return nil
        }
    }

    func remove(_ plan: LioPlanSummary) {
        guard let store else { return }
        do {
            try store.remove(plan.tripID)
        } catch {}
        reload()
    }
}
