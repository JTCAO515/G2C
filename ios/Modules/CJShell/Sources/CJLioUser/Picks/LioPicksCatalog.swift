import Foundation

/// Sort order for Lio's Picks lists. Defaults to `.smart`.
enum LioPicksSort: String, CaseIterable, Sendable {
    case smart
    case name

    func title(_ language: LioLanguage) -> String {
        switch self {
        case .smart: language.text("Smart sort", "智能排序")
        case .name: language.text("Name", "名称")
        }
    }
}

/// Joins the unchanged bundled `LioPlaceCatalog` (`g2c-places-app.1`) with an optional
/// `LioPicksOverlay` sidecar (`g2c-picks-overlay.1`) by stable `place.id`.
struct LioPicksCatalog: Sendable {
    static let overlayResourceName = "LioPicksOverlay.v1"

    let base: LioPlaceCatalog
    let overlay: LioPicksOverlay

    init(base: LioPlaceCatalog = .current, overlay: LioPicksOverlay? = nil) {
        self.base = base
        self.overlay = overlay ?? .empty
    }

    static func loadOverlay(from data: Data?) -> LioPicksOverlay {
        LioPicksOverlay.load(from: data)
    }

    static func bundledOverlay(bundle: Bundle = .module) -> LioPicksOverlay {
        let data = bundle.url(forResource: overlayResourceName, withExtension: "json")
            .flatMap { try? Data(contentsOf: $0) }
        return LioPicksOverlay.load(from: data)
    }

    static let current = LioPicksCatalog(base: .current, overlay: bundledOverlay())

    var isOverlayEmpty: Bool { overlay.entries.isEmpty }

    /// Returns a copy replacing the active overlay while preserving the base place catalog.
    func withOverlay(_ overlay: LioPicksOverlay) -> LioPicksCatalog {
        LioPicksCatalog(base: base, overlay: overlay)
    }

    /// Replaces one city's overlay slice atomically so signed updates and revocations take effect immediately.
    func merging(cityOverlay: LioPicksOverlay, for city: String) -> LioPicksCatalog {
        let normalizedCity = city.trimmingCharacters(in: .whitespacesAndNewlines).lowercased()
        let cityIDs = Set(base.entries.compactMap { entry -> String? in
            guard !entry.isDevelopment, entry.place.city?.lowercased() == normalizedCity else { return nil }
            return entry.id
        })
        guard !cityIDs.isEmpty else { return self }
        var mergedEntries = overlay.entries
        for id in cityIDs {
            mergedEntries.removeValue(forKey: id)
        }
        for (placeID, entry) in cityOverlay.entries where cityIDs.contains(placeID) {
            mergedEntries[placeID] = entry
        }
        let generatedOn: LioCalendarDay?
        switch (overlay.generatedOn, cityOverlay.generatedOn) {
        case let (lhs?, rhs?): generatedOn = max(lhs, rhs)
        case let (lhs?, nil): generatedOn = lhs
        case let (nil, rhs?): generatedOn = rhs
        case (nil, nil): generatedOn = nil
        }
        return LioPicksCatalog(base: base, overlay: LioPicksOverlay(generatedOn: generatedOn, entries: mergedEntries))
    }

    /// Resolves any verified, non-expired city overlays from `store` on top of the current overlay.
    @MainActor func resolved(using store: LioPicksOverlayStore?, city: String? = nil, asOf date: Date? = nil) -> LioPicksCatalog {
        guard let store else { return self }
        return LioPicksCatalog(base: base, overlay: store.mergedOverlay(with: overlay, city: city, asOf: date))
    }

    /// Never fabricates star ratings: returns `false` whenever all hotels have `star == nil`.
    var offersStars: Bool { LioStayFilter.offersStars(in: base) }

    /// Lookup one place wrapped with its overlay entry (never synthesizes editorial or verified badges).
    func item(id: String, personalMatch: LioPersonalMatch? = nil) -> LioPickItem? {
        guard let entry = base.entry(id: id) else { return nil }
        return LioPickItem(
            entry: entry,
            overlayEntry: overlay.entry(for: entry.id),
            personalMatch: personalMatch
        )
    }

    /// Evaluates a concrete fact for `placeID`; returns `.unknown` if absent, unverified, or expired.
    func factState(
        placeID: String,
        key: LioPickFactKey,
        asOf date: Date = .now,
        calendar: Calendar = LioHotelSearch.calendar
    ) -> LioFactState<LioFactDetail> {
        guard let item = item(id: placeID) else { return .unknown }
        return item.factState(key, asOf: date, calendar: calendar)
    }

    /// Known bilingual labels for the cities present in `LioPlaces.v1.json`,
    /// preserving the six core Stay cities first.
    private static let extraCities: [LioStayFilter.City] = [
        .init(id: "xian", zh: "西安", en: "Xi’an"),
        .init(id: "hangzhou", zh: "杭州", en: "Hangzhou"),
        .init(id: "suzhou", zh: "苏州", en: "Suzhou"),
        .init(id: "nanjing", zh: "南京", en: "Nanjing"),
        .init(id: "xiamen", zh: "厦门", en: "Xiamen"),
        .init(id: "guilin", zh: "桂林", en: "Guilin"),
        .init(id: "qingdao", zh: "青岛", en: "Qingdao"),
        .init(id: "kunming", zh: "昆明", en: "Kunming")
    ]

    private static let cityDirectory: [String: LioStayFilter.City] = {
        let all = LioStayFilter.cities + extraCities
        return Dictionary(uniqueKeysWithValues: all.map { ($0.id, $0) })
    }()

    /// Cities that actually have matching entries for `category`, core 6 first.
    func cities(for category: LioPicksCategory) -> [LioStayFilter.City] {
        let present = Set(base.entries.compactMap { entry -> String? in
            guard category.matches(entry.place.category) else { return nil }
            if entry.place.category == .hotel && entry.extras.acceptsForeigners == false {
                return nil
            }
            return entry.place.city
        })
        let core = LioStayFilter.cities.filter { present.contains($0.id) }
        let coreIDs = Set(core.map(\.id))
        let others = present.subtracting(coreIDs).sorted().map { id in
            Self.cityDirectory[id] ?? LioStayFilter.City(id: id, zh: id, en: id.capitalized)
        }
        return core + others
    }

    /// Filtered and sorted items for `category` and optional `city`.
    func items(
        category: LioPicksCategory,
        city: String? = nil,
        sort: LioPicksSort = .smart,
        language: LioLanguage = .english,
        asOf date: Date = .now,
        calendar: Calendar = LioHotelSearch.calendar,
        personalMatches: [String: LioPersonalMatch] = [:]
    ) -> [LioPickItem] {
        let normalizedCity = city?.trimmingCharacters(in: .whitespacesAndNewlines).lowercased()
        let filtered = base.entries.compactMap { entry -> LioPickItem? in
            guard category.matches(entry.place.category) else { return nil }
            if entry.place.category == .hotel && entry.extras.acceptsForeigners == false {
                return nil
            }
            if let normalizedCity, !normalizedCity.isEmpty,
               entry.place.city?.lowercased() != normalizedCity {
                return nil
            }
            return LioPickItem(
                entry: entry,
                overlayEntry: overlay.entry(for: entry.id),
                personalMatch: personalMatches[entry.id]
            )
        }
        return Self.sorted(filtered, sort: sort, language: language, asOf: date, calendar: calendar)
    }

    /// Hotel-aware variant that respects `#3455` `LioAppContent.smartOrder(...)` when browsing hotels in smart sort.
    @MainActor func items(
        category: LioPicksCategory,
        city: String? = nil,
        sort: LioPicksSort = .smart,
        language: LioLanguage = .english,
        asOf date: Date = .now,
        calendar: Calendar = LioHotelSearch.calendar,
        content: LioAppContent?,
        personalMatches: [String: LioPersonalMatch] = [:]
    ) -> [LioPickItem] {
        let baseItems = items(
            category: category,
            city: city,
            sort: sort,
            language: language,
            asOf: date,
            calendar: calendar,
            personalMatches: personalMatches
        )
        guard category == .hotels, sort == .smart, let content else { return baseItems }
        let orderedEntries = content.smartOrder(baseItems.map(\.entry))
        let byID = Dictionary(uniqueKeysWithValues: baseItems.map { ($0.id, $0) })
        return orderedEntries.compactMap { byID[$0.id] }
    }

    private static func sorted(
        _ items: [LioPickItem],
        sort: LioPicksSort,
        language: LioLanguage,
        asOf date: Date,
        calendar: Calendar
    ) -> [LioPickItem] {
        switch sort {
        case .name:
            return items.sorted { lhs, rhs in
                let cmp = lhs.place.name(language).localizedStandardCompare(rhs.place.name(language))
                if cmp != .orderedSame { return cmp == .orderedAscending }
                return lhs.id < rhs.id
            }
        case .smart:
            return items.sorted { lhs, rhs in
                let left = (
                    lhs.entry.isDevelopment ? 1 : 0,
                    lhs.editorialRecommended ? 0 : 1,
                    lhs.hasVerifiedBadge(asOf: date, calendar: calendar) ? 0 : 1,
                    lhs.entry.extras.isMainTier ? 0 : 1,
                    lhs.entry.extras.rank ?? .max,
                    lhs.id
                )
                let right = (
                    rhs.entry.isDevelopment ? 1 : 0,
                    rhs.editorialRecommended ? 0 : 1,
                    rhs.hasVerifiedBadge(asOf: date, calendar: calendar) ? 0 : 1,
                    rhs.entry.extras.isMainTier ? 0 : 1,
                    rhs.entry.extras.rank ?? .max,
                    rhs.id
                )
                return left < right
            }
        }
    }
}
