import Foundation

/// Sort order for Lio's Picks lists. Defaults to `.smart`.
enum LioPicksSort: String, CaseIterable, Sendable {
    case smart
    case name

    func title(_ language: LioLanguage) -> String {
        switch self {
        case .smart:
            LioTripLocaleCopy.pick(
                language,
                en: "Smart sort",
                zh: "智能排序",
                fr: "Tri intelligent",
                ja: "おすすめ順",
                ru: "Умная сортировка",
                es: "Orden inteligente",
                ko: "추천순",
                de: "Empfohlen"
            )
        case .name:
            LioTripLocaleCopy.pick(
                language,
                en: "Name",
                zh: "名称",
                fr: "Nom",
                ja: "名前順",
                ru: "По названию",
                es: "Nombre",
                ko: "이름순",
                de: "Name"
            )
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
        .init(id: "kunming", zh: "昆明", en: "Kunming"),
        .init(id: "zhangjiajie", zh: "张家界", en: "Zhangjiajie"),
        .init(id: "lijiang", zh: "丽江", en: "Lijiang"),
        .init(id: "dali", zh: "大理", en: "Dali"),
        .init(id: "jiuzhaigou", zh: "九寨沟", en: "Jiuzhaigou"),
        .init(id: "wuhan", zh: "武汉", en: "Wuhan"),
        .init(id: "harbin", zh: "哈尔滨", en: "Harbin"),
        .init(id: "sanya", zh: "三亚", en: "Sanya"),
        .init(id: "dunhuang", zh: "敦煌", en: "Dunhuang"),
        .init(id: "huangshan", zh: "黄山", en: "Huangshan"),
        .init(id: "tianjin", zh: "天津", en: "Tianjin"),
        .init(id: "foshan", zh: "佛山", en: "Foshan")
    ]

    private static let cityDirectory: [String: LioStayFilter.City] = {
        let all = LioStayFilter.cities + extraCities
        return Dictionary(uniqueKeysWithValues: all.map { ($0.id, $0) })
    }()

    /// Looks up a known bilingual city label by normalized id (`beijing`, `shanghai`, etc.).
    static func city(id: String?) -> LioStayFilter.City? {
        guard let normalized = id?.trimmingCharacters(in: .whitespacesAndNewlines).lowercased(),
              !normalized.isEmpty else { return nil }
        return cityDirectory[normalized]
    }

    static func hasKnownCity(_ id: String?) -> Bool {
        city(id: id) != nil
    }

    /// Distinct `place.kind` values actually present in `category` (and optional `city`), sorted deterministically.
    func kindOptions(for category: LioPicksCategory, city: String? = nil) -> [String] {
        let normalizedCity = city?.trimmingCharacters(in: .whitespacesAndNewlines).lowercased()
        let kinds = base.entries.compactMap { entry -> String? in
            guard category.matches(entry.place.category) else { return nil }
            if entry.place.category == .hotel && entry.extras.acceptsForeigners == false { return nil }
            if let normalizedCity, !normalizedCity.isEmpty,
               entry.place.city?.lowercased() != normalizedCity { return nil }
            return entry.place.kind
        }
        return Set(kinds).sorted()
    }

    /// True only when at least one matching entry actually carries a positive `visitMinutes` value.
    func offersVisitDuration(for category: LioPicksCategory, city: String? = nil) -> Bool {
        let normalizedCity = city?.trimmingCharacters(in: .whitespacesAndNewlines).lowercased()
        return base.entries.contains { entry in
            guard category.matches(entry.place.category) else { return false }
            if entry.place.category == .hotel && entry.extras.acceptsForeigners == false { return false }
            if let normalizedCity, !normalizedCity.isEmpty,
               entry.place.city?.lowercased() != normalizedCity { return false }
            return (entry.place.visitMinutes ?? 0) > 0
        }
    }

    /// Cached per-category city list for the immutable bundled catalog so `LioToolsView.body`
    /// and tab switches execute in O(1) instead of scanning all 474 places on every render.
    private static let bundledCitiesByCategory: [LioPicksCategory: [LioStayFilter.City]] = {
        let baseEntries = LioPlaceCatalog.current.entries
        return Dictionary(uniqueKeysWithValues: LioPicksCategory.allCases.map { category in
            (category, computeCities(in: baseEntries, for: category))
        })
    }()

    /// Cities that actually have matching entries for `category`, core 6 first.
    func cities(for category: LioPicksCategory) -> [LioStayFilter.City] {
        if base.entries.count == LioPlaceCatalog.current.entries.count,
           base.entries.first?.id == LioPlaceCatalog.current.entries.first?.id,
           base.entries.last?.id == LioPlaceCatalog.current.entries.last?.id,
           let cached = Self.bundledCitiesByCategory[category] {
            return cached
        }
        return Self.computeCities(in: base.entries, for: category)
    }

    private static func computeCities(in entries: [LioPlaceCatalog.Entry], for category: LioPicksCategory) -> [LioStayFilter.City] {
        let present = Set(entries.compactMap { entry -> String? in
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

    /// Single canonical hotel smart-sort contract shared by Toolkit inline showcase and `LioPicksView`:
    /// runs `#3455` `LioAppContent.smartOrder(...)` first, then stably lifts non-development editorial picks
    /// and currently verified entries to the top.
    static func promotingEditorialAndVerified(
        _ items: [LioPickItem],
        asOf date: Date,
        calendar: Calendar = LioHotelSearch.calendar
    ) -> [LioPickItem] {
        items.enumerated().sorted { lhs, rhs in
            let left = (
                lhs.element.entry.isDevelopment ? 1 : 0,
                lhs.element.editorialRecommended ? 0 : 1,
                lhs.element.hasVerifiedBadge(asOf: date, calendar: calendar) ? 0 : 1,
                lhs.offset
            )
            let right = (
                rhs.element.entry.isDevelopment ? 1 : 0,
                rhs.element.editorialRecommended ? 0 : 1,
                rhs.element.hasVerifiedBadge(asOf: date, calendar: calendar) ? 0 : 1,
                rhs.offset
            )
            return left < right
        }.map(\.element)
    }

    /// Hotel-aware variant that respects `#3455` `LioAppContent.smartOrder(...)` and shares the exact
    /// editorial/verified promotion rule with `hotelItems(selection:...)`.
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
        guard category == .hotels, sort == .smart else { return baseItems }
        guard let content else { return baseItems }
        let orderedEntries = content.smartOrder(baseItems.map(\.entry))
        let byID = Dictionary(uniqueKeysWithValues: baseItems.map { ($0.id, $0) })
        let ordered = orderedEntries.compactMap { byID[$0.id] }
        return Self.promotingEditorialAndVerified(ordered, asOf: date, calendar: calendar)
    }

    /// Canonical hotel query shared by `LioPicksView`'s Hotels tab and tests.
    /// Applies `selection` + optional `content.smartOrder`, filters `recommendedOnly` against real overlay
    /// curation (never dev data or synthetic flags), and stably promotes editorial/verified hotels in smart sort.
    @MainActor func hotelItems(
        selection: LioStaySelection,
        language: LioLanguage = .english,
        asOf date: Date = .now,
        calendar: Calendar = LioHotelSearch.calendar,
        content: LioAppContent?,
        personalMatches: [String: LioPersonalMatch] = [:]
    ) -> [LioPickItem] {
        var baseSelection = selection
        baseSelection.recommendedOnly = false
        let matches = baseSelection.results(in: base, language: language, content: content)
        let filtered: [LioPlaceCatalog.Entry]
        if selection.recommendedOnly {
            filtered = matches.filter { entry in
                !entry.isDevelopment && overlay.entry(for: entry.id)?.editorialRecommended == true
            }
        } else {
            filtered = matches
        }
        let wrapped = filtered.map { entry in
            LioPickItem(
                entry: entry,
                overlayEntry: overlay.entry(for: entry.id),
                personalMatch: personalMatches[entry.id]
            )
        }
        guard !selection.byName else { return wrapped }
        return Self.promotingEditorialAndVerified(wrapped, asOf: date, calendar: calendar)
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
            let locale = Locale(identifier: language.bcp47)
            return items.sorted { lhs, rhs in
                let cmp = lhs.place.name(language).compare(
                    rhs.place.name(language),
                    options: [.numeric, .caseInsensitive],
                    range: nil,
                    locale: locale
                )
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
