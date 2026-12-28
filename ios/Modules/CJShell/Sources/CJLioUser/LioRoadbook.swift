import Foundation

/// #1509 travel roadbook: a printable, offline handbook for one trip.
/// It wraps the same `LioRichItinerary` the day-by-day plan shows (#1453) instead of keeping its own trip model;
/// everything here is derived on the device from that value.
struct LioRoadbook: Identifiable, Sendable {
    enum Source: String, CaseIterable, Sendable {
        case saved, planned, template

        func title(_ language: LioLanguage) -> String {
            switch self {
            case .saved: language.text("My trips", "我的行程")
            case .planned: language.text("Planned with Lio", "Lio 规划")
            case .template: language.text("Popular routes", "热门路线")
            }
        }
    }

    struct City: Equatable, Sendable {
        let nameZH: String
        let nameEN: String

        func name(_ language: LioLanguage) -> String { language.text(nameEN, nameZH) }
    }

    let id: String
    let source: Source
    let city: City?
    let createdAt: Date
    let itinerary: LioRichItinerary
    /// Places filled in through ROADBOOK.1, by stop id; kept with the offline copy and printed in the PDF.
    var details: [String: LioRoadbookDetail] = [:]

    func coverTitle(_ language: LioLanguage) -> String { city?.name(language) ?? itinerary.title }

    /// "3 天 · 12月1日–12月3日" / "3 days · Dec 1 – Dec 3"; undated trips say so instead of inventing dates.
    func coverLine(_ language: LioLanguage) -> String {
        let count = itinerary.days.count
        let days = language.text(count == 1 ? "1 day" : "\(count) days", "\(count) 天")
        return days + " · " + (dateRange(language) ?? language.text("Dates not set", "日期待定"))
    }

    func dateRange(_ language: LioLanguage) -> String? {
        let dates = itinerary.days.compactMap(\.date)
        guard !itinerary.undated, let first = dates.first, let last = dates.last else { return nil }
        let start = Self.shortDate(first, language), end = Self.shortDate(last, language)
        if first == last { return start }
        return language.text("\(start) – \(end)", "\(start)–\(end)")
    }

    func dayTitle(_ day: LioRichItinerary.Day, _ language: LioLanguage) -> String {
        let number = language.text("Day \(day.number)", "第 \(day.number) 天")
        guard !itinerary.undated, let date = day.date else { return number }
        return number + " · " + Self.shortDate(date, language)
    }

    static func shortDate(_ value: String, _ language: LioLanguage) -> String {
        guard let date = LioCachedFormatters.isoDayUTC.withFormatter({ $0.date(from: value) }) else { return value }
        let output = language == .chinese ? LioCachedFormatters.shortDateChineseUTC : LioCachedFormatters.shortDateEnglishUTC
        return output.withFormatter { $0.string(from: date) }
    }

    /// Shown with every reminder: opening hours, bookings and prices are never live data here.
    static func officialNotice(_ language: LioLanguage) -> String {
        language.text("Check opening hours, bookings and prices with official sources.",
                      "开放时间、预约和票价以官方为准。")
    }

    /// "Take a taxi here" reuses the taxi page; only a checked place with a checked coordinate can be a destination.
    static func taxiDestination(_ place: LioRichItinerary.Place) -> LioTaxiPlace? {
        LioTaxiPlace(itineraryPlace: place)
    }

    /// Trimmed note text, or nil when there is nothing to show.
    static func visibleNote(_ note: String?) -> String? {
        guard let text = note?.trimmingCharacters(in: .whitespacesAndNewlines), !text.isEmpty else { return nil }
        return text
    }

    /// The driver card shows only a checked address.
    static func driverAddress(_ place: LioRichItinerary.Place) -> String? { place.driverAddress }
}

/// Morning / afternoon / evening, from the stop's start time.
enum LioRoadbookPeriod: Int, CaseIterable, Comparable, Sendable {
    case morning, afternoon, evening

    /// Reads a leading "H:mm" or "HH:mm" (the plan's start time); anything else has no period of its own.
    init?(time: String?) {
        guard let time else { return nil }
        let parts = time.prefix { $0.isNumber || $0 == ":" }.split(separator: ":", omittingEmptySubsequences: false)
        guard parts.count >= 2, (1...2).contains(parts[0].count), parts[1].count == 2,
              let hour = Int(parts[0]), let minute = Int(parts[1]), (0..<24).contains(hour), (0..<60).contains(minute) else {
            return nil
        }
        switch hour {
        case ..<12: self = .morning
        case ..<18: self = .afternoon
        default: self = .evening
        }
    }

    static func < (lhs: Self, rhs: Self) -> Bool { lhs.rawValue < rhs.rawValue }

    func title(_ language: LioLanguage) -> String {
        switch self {
        case .morning: language.text("Morning", "上午")
        case .afternoon: language.text("Afternoon", "下午")
        case .evening: language.text("Evening", "晚上")
        }
    }

    var symbol: String {
        switch self {
        case .morning: "sunrise"
        case .afternoon: "sun.max"
        case .evening: "moon.stars"
        }
    }
}

struct LioRoadbookEntry: Identifiable, Sendable {
    /// The stop's number in the whole day, matching the plan and its map.
    let number: Int
    let stop: LioRichItinerary.Stop
    let legAfter: LioRichItinerary.Leg?
    var id: String { stop.id }
}

struct LioRoadbookSegment: Identifiable, Sendable {
    let period: LioRoadbookPeriod
    let entries: [LioRoadbookEntry]
    var id: LioRoadbookPeriod { period }
}

extension LioRoadbook {
    /// Keeps the plan's order. A stop without its own start time, or one earlier than the stop before it,
    /// stays in the current period so a day never jumps back from evening to morning.
    static func segments(_ day: LioRichItinerary.Day) -> [LioRoadbookSegment] {
        var segments: [LioRoadbookSegment] = []
        var current = LioRoadbookPeriod.morning
        var entries: [LioRoadbookEntry] = []
        for (index, stop) in day.stops.enumerated() {
            let period = max(current, LioRoadbookPeriod(time: stop.time) ?? current)
            if period != current, !entries.isEmpty {
                segments.append(.init(period: current, entries: entries))
                entries = []
            }
            current = period
            entries.append(.init(number: index + 1, stop: stop, legAfter: day.leg(after: index)))
        }
        if !entries.isEmpty { segments.append(.init(period: current, entries: entries)) }
        return segments
    }
}

/// #1515: the Roadbook tool is shown only when the build's Info.plist sets `G2CRoadbookEnabled` to the string YES.
enum LioRoadbookFeature {
    static func enabled(infoValue: Any?) -> Bool { infoValue as? String == "YES" }

    /// #1997: with the trip canvas on, the Roadbook stops being a tool of its own in the Tools tab: popular routes are
    /// used as a trip from the canvas's own entry, and offline copies and export stay on the trip home.
    static func shownInTools(roadbookInfo: Any?, canvasInfo: Any?) -> Bool {
        enabled(infoValue: roadbookInfo) && !LioTripCanvasFeature.enabled(infoValue: canvasInfo)
    }

    /// Decoupled quick-access gate (`PR-W1-1`): Toolkit's Roadbook entry depends only on `G2CRoadbookEnabled`
    /// and is no longer hidden when `G2C_TRIP_CANVAS_ENABLED` is YES.
    static func shownInQuickAccess(roadbookInfo: Any?) -> Bool {
        enabled(infoValue: roadbookInfo)
    }
}

extension LioRoadbook {
    /// A saved trip (#1547 / #1723), from its stored itinerary: a chat plan has names and times only (no taxi,
    /// driver card or map); a saved popular route keeps its checked places.
    /// One roadbook per saved version, so a kept copy of an older version stays beside a changed plan.
    init(savedPlan plan: LioPlanSummary, createdAt: Date = .now) {
        self.init(id: "saved.\(plan.tripID).v\(plan.tripVersion)", source: .saved, city: nil,
                  createdAt: createdAt, itinerary: plan.itinerary)
    }

    /// P05: builds a saved trip roadbook directly from the confirmed `LioTripCanvas` when one exists
    /// for `plan.tripID`, so deleted/added/moved/edited stops on a local or template canvas stay in sync
    /// with the Roadbook preview, offline copy, and exported PDF.
    init(savedPlan plan: LioPlanSummary, canvas: LioTripCanvas?, createdAt: Date = .now) {
        if let canvas, canvas.tripID == plan.tripID, canvas.isValid {
            let confirmed = LioTripCanvas.resolved(stored: canvas, plan: plan)
            let itinerary = confirmed.projectedItinerary(from: plan.itinerary)
            self.init(id: "saved.\(plan.tripID).v\(plan.tripVersion)", source: .saved, city: nil,
                      createdAt: createdAt, itinerary: itinerary)
        } else {
            self.init(savedPlan: plan, createdAt: createdAt)
        }
    }

    /// Extracts the underlying `tripID` from a saved roadbook ID (`saved.<tripID>.v<version>`).
    var savedTripID: String? {
        guard source == .saved, id.hasPrefix("saved."),
              let separator = id.lastIndex(of: "."), id[separator...].hasPrefix(".v") else { return nil }
        let tripID = String(id[..<separator].dropFirst("saved.".count))
        return tripID.isEmpty ? nil : tripID
    }

    /// Explicit pre-export consistency check (P05): confirms this roadbook's days and ordered stops
    /// match `canvas` exactly before generating a PDF so deleted stops can never leak into export.
    func matchesCanvas(_ canvas: LioTripCanvas) -> Bool {
        let canvasDays = canvas.days
        guard itinerary.days.count == canvasDays.count else { return false }
        for (bookDay, canvasDay) in zip(itinerary.days, canvasDays) {
            guard bookDay.stops.count == canvasDay.points.count else { return false }
            for (stop, point) in zip(bookDay.stops, canvasDay.points) {
                if stop.id != point.id { return false }
                if stop.place.nameZH != point.nameZH { return false }
                if stop.place.nameEN != point.nameEN { return false }
                if stop.time != point.time { return false }
            }
        }
        return true
    }

    /// Re-reads the latest confirmed canvas for this saved roadbook and rebuilds it if needed,
    /// retaining `details` only for stops still present on the confirmed canvas (P05).
    @MainActor func reconciled(
        with canvasStore: LioTripCanvasStore?,
        plan: LioPlanSummary?
    ) -> (book: LioRoadbook, confirmedCanvas: LioTripCanvas?) {
        guard source == .saved, let plan, let tripID = savedTripID, plan.tripID == tripID else {
            return (self, nil)
        }
        guard let storedCanvas = try? canvasStore?.canvas(for: tripID), storedCanvas.isValid else {
            return (self, nil)
        }
        let confirmed = LioTripCanvas.resolved(stored: storedCanvas, plan: plan)
        var rebuilt = LioRoadbook(savedPlan: plan, canvas: confirmed, createdAt: createdAt)
        let activeStopIDs = Set(rebuilt.itinerary.days.flatMap { $0.stops.map(\.id) })
        rebuilt.details = details.filter { activeStopIDs.contains($0.key) }
        return (rebuilt, confirmed)
    }
}

extension LioRoadbook {
    /// The same roadbook stamped with the moment it is kept on this phone.
    func kept(at date: Date = .now) -> LioRoadbook {
        LioRoadbook(id: id, source: source, city: city, createdAt: date, itinerary: itinerary, details: details)
    }
}

extension LioRoadbook {
    /// Saved IDs include the trip version, but the same version can gain or lose checked locations.
    /// Details added to an otherwise identical route belong to the kept copy.
    struct Route: Hashable {
        let book: LioRoadbook

        static func == (lhs: Self, rhs: Self) -> Bool {
            lhs.book.id == rhs.book.id && lhs.book.source == rhs.book.source
                && lhs.book.city == rhs.book.city && lhs.book.itinerary == rhs.book.itinerary
        }

        func hash(into hasher: inout Hasher) { hasher.combine(book.id) }
    }

    var route: Route { Route(book: self) }

    func earlierCopy(in kept: [LioRoadbook]) -> LioRoadbook? {
        guard source == .saved else { return nil }
        return kept.first { $0.id == id && $0.route != route }
    }

    enum KeepResult {
        case saved
        case confirm(LioRoadbook)
        case changed
    }

    /// Re-read on confirmation. Do not replace a different copy or recreate one removed in the meantime.
    @MainActor func keepOffline(in store: LioRoadbookStore, replacing previous: LioRoadbook? = nil) throws -> KeepResult {
        guard store.isCurrent() else { throw LioRoadbookStore.Failure.notCurrent }
        let copies = LioRoadbookCopies(store: store)
        if let previous {
            guard let copy = earlierCopy(in: copies.books),
                  LioRoadbookArchive(copy) == LioRoadbookArchive(previous) else { return .changed }
        } else if let conflict = earlierCopy(in: copies.books) {
            return .confirm(conflict)
        } else if copies.books.contains(where: { $0.id == id }) {
            // Another page may have added details while this one was open.
            guard let update = LioRoadbookOffline.copyForUpdate(self, store: store) else { return .changed }
            try store.save(update)
            return .saved
        } else if copies.failure == .directory || store.contains(id) {
            return .changed
        }
        try store.save(kept())
        return .saved
    }

    /// Match only the complete saved trip ID, never a display name or a prefix shared by another trip.
    /// A Journey denial covers copies that were locked or absent at the time of the response.
    func isWithdrawn(_ missing: Set<String>, journeyAccessRefused: Bool = false) -> Bool {
        guard source == .saved, id.hasPrefix("saved."),
              let separator = id.lastIndex(of: "."), id[separator...].hasPrefix(".v") else { return false }
        let tripID = String(id[..<separator].dropFirst("saved.".count))
        return missing.contains(tripID) || LioJourneyPlans.restricted(tripID, accessRefused: journeyAccessRefused)
    }

    /// One card per ID. A current saved trip takes precedence over a conflicting offline snapshot.
    /// Keep unrelated versions, enriched matching copies and standalone offline books as before.
    static func library(kept: [LioRoadbook], candidates: [LioRoadbook], language: LioLanguage,
                        missingDetails: Set<String> = [], journeyAccessRefused: Bool = false) -> [LioRoadbook] {
        func available(_ book: LioRoadbook) -> Bool {
            !book.isWithdrawn(missingDetails, journeyAccessRefused: journeyAccessRefused)
        }
        let active = candidates.filter(available)
        let current = Dictionary(active.filter { $0.source == .saved }.map { ($0.id, $0) },
                                 uniquingKeysWith: { first, _ in first })
        let resolved = kept.filter(available).map { copy in
            guard let candidate = current[copy.id], candidate.route != copy.route else { return copy }
            return candidate
        }
        var seen = Set<String>()
        let all = (resolved + active + LioRoadbookTemplates.all(language)).filter { seen.insert($0.id).inserted }
        return Source.allCases.flatMap { source in all.filter { $0.source == source } }
    }
}
