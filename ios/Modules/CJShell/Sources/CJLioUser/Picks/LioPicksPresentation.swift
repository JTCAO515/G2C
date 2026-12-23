import Foundation

/// Safe resolver for optional bundled place thumbnails named in `LioPlaces.v1.json` (`place.thumb`).
///
/// Facts & red lines:
/// - `LioPlaces.v1.json` currently stores 199 attraction thumbnail filename strings (`pl_*_thumb.png`),
///   while the binary PNG assets live outside git until approved asset delivery (`knowledge/places/placeimages.py`).
/// - This resolver never substitutes unrelated photos (e.g., `SignInPhoto-*` or `MetroTile-*`) for a place.
/// - It strictly validates filenames against path traversal and unexpected extensions, returning `nil`
///   whenever the real image file is not present or empty so cards render the refined editorial no-image state.
struct LioPlaceThumbnailResolver: Sendable {
    static let illustrationLabelEN = "Illustration"
    static let illustrationLabelZH = "示意图"
    static let defaultSubdirectory = "PlaceThumbs"
    static let bundled = LioPlaceThumbnailResolver(bundles: defaultBundles, directory: nil)

    /// Searches `Bundle.module` and (when distinct) `Bundle.main`, deduplicated by resolved URL.
    static var defaultBundles: [Bundle] {
        if Bundle.main.bundleURL.standardizedFileURL == Bundle.module.bundleURL.standardizedFileURL {
            return [.module]
        }
        return [.module, .main]
    }

    let bundles: [Bundle]
    let directory: URL?

    init(bundle: Bundle? = .module, directory: URL? = nil) {
        self.bundles = bundle.map { [$0] } ?? []
        self.directory = directory
    }

    init(bundles: [Bundle], directory: URL? = nil) {
        self.bundles = bundles
        self.directory = directory
    }

    /// Strict filename check: lowercase ASCII `[a-z0-9][a-z0-9_-]*\.png`, no path separators or traversal.
    static func isValidFilename(_ thumb: String?) -> Bool {
        guard let thumb else { return false }
        let trimmed = thumb.trimmingCharacters(in: .whitespacesAndNewlines)
        guard trimmed == thumb,
              !trimmed.isEmpty,
              trimmed.count <= 128,
              !trimmed.contains("/"),
              !trimmed.contains("\\"),
              !trimmed.contains(".."),
              trimmed.hasSuffix(".png") else {
            return false
        }
        let stem = String(trimmed.dropLast(4))
        guard let first = stem.unicodeScalars.first,
              isLowerAlnum(first) else {
            return false
        }
        return stem.unicodeScalars.allSatisfy { isLowerAlnum($0) || $0 == "_" || $0 == "-" }
    }

    /// Resolves a real local PNG file URL for `place.thumb`, or `nil` when absent, empty, or invalid.
    func url(for place: LioPlace) -> URL? {
        url(forFilename: place.thumb)
    }

    /// Resolves a real local PNG file URL for a raw thumbnail filename string, or `nil` when invalid/absent.
    func url(forFilename raw: String?) -> URL? {
        guard Self.isValidFilename(raw), let filename = raw else { return nil }
        if let directory {
            let root = directory.standardizedFileURL.resolvingSymlinksInPath()
            let candidate = root.appendingPathComponent(filename, isDirectory: false)
                .standardizedFileURL
                .resolvingSymlinksInPath()
            let rootPrefix = root.path.hasSuffix("/") ? root.path : root.path + "/"
            guard candidate.path.hasPrefix(rootPrefix), Self.isNonEmptyRegularFile(candidate) else {
                return nil
            }
            return candidate
        }
        let stem = String(filename.dropLast(4))
        for bundle in bundles {
            for subdirectory in [Self.defaultSubdirectory, nil] as [String?] {
                if let found = bundle.url(forResource: stem, withExtension: "png", subdirectory: subdirectory),
                   Self.isNonEmptyRegularFile(found) {
                    return found
                }
            }
        }
        return nil
    }

    static func illustrationLabel(_ language: LioLanguage) -> String {
        language.text(illustrationLabelEN, illustrationLabelZH)
    }

    private static func isLowerAlnum(_ scalar: Unicode.Scalar) -> Bool {
        (scalar.value >= 97 && scalar.value <= 122) || (scalar.value >= 48 && scalar.value <= 57)
    }

    private static func isNonEmptyRegularFile(_ url: URL) -> Bool {
        guard url.isFileURL,
              let values = try? url.resourceValues(forKeys: [.isRegularFileKey, .fileSizeKey]),
              values.isRegularFile == true,
              let size = values.fileSize,
              size > 0 else {
            return false
        }
        return true
    }
}

/// Pure routing, city-defaulting, and scene-filter helpers shared by Toolkit inline showcase and `LioPicksView`.
enum LioPicksNavigation {
    /// The three inline tabs inside Toolkit's Lio's Picks showcase.
    static let showcaseCategories: [LioPicksCategory] = [.hotels, .food, .sights]
    static let defaultPreviewLimit = 5
    static let maxPreviewLimit = 5

    static func normalizedCity(_ raw: String?) -> String? {
        guard let trimmed = raw?.trimmingCharacters(in: .whitespacesAndNewlines).lowercased(),
              !trimmed.isEmpty else { return nil }
        return trimmed
    }

    /// Resolves the showcase's active city:
    /// - Honors an explicit user choice (including choosing "All cities" -> `nil`).
    /// - Otherwise follows the current trip's city when it is a known city in the catalog directory.
    /// - Falls back to `nil` ("All cities") when there is no trip or unknown city.
    static func defaultShowcaseCity(
        manualCity: String?,
        hasManualSelection: Bool,
        tripCityID: String?
    ) -> String? {
        if hasManualSelection {
            return normalizedCity(manualCity)
        }
        guard let normalizedTrip = normalizedCity(tripCityID),
              LioPicksCatalog.hasKnownCity(normalizedTrip) else {
            return nil
        }
        return normalizedTrip
    }

    /// Builds `go2china://tool/picks?category=...` with optional normalized `city`.
    static func route(category: LioPicksCategory, city: String?) -> LioRoute? {
        var params: [String: String] = ["category": category.rawValue]
        if let city = normalizedCity(city) {
            params["city"] = city
        }
        return LioRoute(tool: .picks, parameters: params)
    }

    /// Header `See all >` always lands on `For you`, preserving the active city when set.
    static func seeAllRoute(city: String?) -> LioRoute? {
        route(category: .forYou, city: city)
    }

    /// Trailing `See more {Category} >` lands on the active inline category AND active city.
    static func seeMoreRoute(category: LioPicksCategory, city: String?) -> LioRoute? {
        let target = showcaseCategories.contains(category) ? category : .forYou
        return route(category: target, city: city)
    }

    /// Returns 3–5 (capped at `maxPreviewLimit`) preview items for the inline Toolkit carousel.
    static func previewItems(from items: [LioPickItem], limit: Int = defaultPreviewLimit) -> [LioPickItem] {
        let clamped = max(0, min(limit, maxPreviewLimit))
        return Array(items.prefix(clamped))
    }

    static func seeMoreTitle(for category: LioPicksCategory, _ language: LioLanguage) -> String {
        switch category {
        case .forYou: language.text("See all picks", "查看全部精选")
        case .hotels: language.text("See more Hotels", "查看更多酒店")
        case .food: language.text("See more Food", "查看更多美食")
        case .sights: language.text("See more Sights", "查看更多景点")
        }
    }

    static func cityLabel(id: String?, _ language: LioLanguage) -> String {
        guard let city = LioPicksCatalog.city(id: id) else {
            if let normalized = normalizedCity(id) {
                return normalized.capitalized
            }
            return language.text("All cities", "全部城市")
        }
        return language.text(city.en, city.zh)
    }

    /// Display label for `place.kind` filter chips/menus.
    static func kindLabel(_ kind: String, _ language: LioLanguage) -> String {
        let table: [String: (String, String)] = [
            "history": ("Historic site", "历史古迹"),
            "museum": ("Museum", "博物馆"),
            "park": ("Park", "公园"),
            "street": ("Street", "街区"),
            "landmark": ("Landmark", "地标"),
            "experience": ("Experience", "体验"),
            "garden": ("Garden", "园林"),
            "restaurant": ("Restaurant", "餐厅"),
            "cafe": ("Cafe", "咖啡"),
            "bakery": ("Bakery", "烘焙"),
            "snack": ("Local eats", "小吃"),
            "tea": ("Tea house", "茶馆"),
            "hotel": ("Hotel", "酒店"),
        ]
        if let mapped = table[kind.lowercased()] {
            return language.text(mapped.0, mapped.1)
        }
        return kind.capitalized
    }

    /// Visit duration buckets backed strictly by `LioPlace.visitMinutes`.
    enum DurationFilter: String, CaseIterable, Identifiable, Sendable {
        case any
        case underHour
        case oneToTwoHours
        case overTwoHours

        var id: String { rawValue }

        func title(_ language: LioLanguage) -> String {
            switch self {
            case .any: language.text("Any duration", "不限时长")
            case .underHour: language.text("Under 1 hr", "1 小时内")
            case .oneToTwoHours: language.text("1–2 hrs", "1–2 小时")
            case .overTwoHours: language.text("Over 2 hrs", "2 小时以上")
            }
        }

        func matches(visitMinutes: Int?) -> Bool {
            switch self {
            case .any: return true
            case .underHour:
                guard let minutes = visitMinutes, minutes > 0 else { return false }
                return minutes <= 60
            case .oneToTwoHours:
                guard let minutes = visitMinutes, minutes > 0 else { return false }
                return (61...120).contains(minutes)
            case .overTwoHours:
                guard let minutes = visitMinutes, minutes > 0 else { return false }
                return minutes > 120
            }
        }
    }

    /// Checks whether a catalog place appears in the current trip stops (by exact Chinese name match).
    static func isPlaceInCurrentTrip(_ place: LioPlace, stops: [LioTravelProfile.Stop]) -> Bool {
        stops.contains { stop in
            stop.nameZH == place.nameZH || (stop.nameEN != nil && stop.nameEN == place.nameEN)
        }
    }
}

/// Scenario-specific primary action for the Lio's Picks hero card.
enum LioPicksCTA: Equatable, Sendable {
    case viewHotel
    case helpMeOrder
    case viewInToday
    case viewSight
    case previewPick

    func title(_ language: LioLanguage) -> String {
        switch self {
        case .viewHotel: language.text("View hotel", "查看酒店")
        case .helpMeOrder: language.text("Help me order", "帮我点餐")
        case .viewInToday: language.text("View in Today", "在今日行程查看")
        case .viewSight: language.text("View sight", "查看景点")
        case .previewPick: language.text("Preview pick", "查看详情")
        }
    }

    var systemImage: String {
        switch self {
        case .viewHotel: "bed.double"
        case .helpMeOrder: "list.bullet.rectangle"
        case .viewInToday: "calendar"
        case .viewSight: "camera"
        case .previewPick: "sparkles"
        }
    }
}

/// Strictly fact-honest presentation model shared by Toolkit preview cards and `LioPicksView` hero/alternative cards.
struct LioPicksCardModel: Equatable, Sendable {
    let item: LioPickItem
    let category: LioPicksCategory
    let language: LioLanguage
    let asOf: Date
    let thumbnailURL: URL?
    let hasEditorialBadge: Bool
    let verifiedBadgeDay: LioCalendarDay?
    let personalMatch: LioPersonalMatch?
    let verifiedFacts: [LioVerifiedFact]
    let satisfiedFacts: [LioVerifiedFact]
    let tradeOffLine: String?
    let metadataLine: String?
    let summaryText: String?
    let cta: LioPicksCTA

    var hasVerifiedBadge: Bool { verifiedBadgeDay != nil }
    var hasExpiredVerification: Bool { item.hasExpiredFacts(asOf: asOf) && !hasVerifiedBadge }

    /// Star rating is strictly forwarded from the catalog; `nil` is never fabricated.
    var starRating: Int? { item.star }

    /// Formats a verified calendar day succinctly (`Dec 2026` in English, `2026年12月` in Chinese, etc.).
    var verifiedCaption: String? {
        guard let day = verifiedBadgeDay else { return nil }
        return day.description
    }

    static func make(
        item: LioPickItem,
        category: LioPicksCategory,
        language: LioLanguage,
        asOf: Date,
        thumbnailResolver: LioPlaceThumbnailResolver = .bundled,
        contentIntro: String? = nil,
        inCurrentTrip: Bool = false
    ) -> LioPicksCardModel {
        let place = item.place
        let effectiveCategory: LioPicksCategory = {
            if category != .forYou { return category }
            switch place.category {
            case .hotel: return .hotels
            case .food: return .food
            case .attraction: return .sights
            default: return .forYou
            }
        }()

        let validFacts = item.verifiedFacts(asOf: asOf)
        let satisfied = validFacts.filter { $0.state.isSatisfied }
        let verifiedDay = item.latestVerifiedDay(asOf: asOf)
        let editorial = item.editorialRecommended
        let thumbURL = thumbnailResolver.url(for: place)

        let tradeOff = resolveTradeOff(
            place: place,
            verifiedFacts: validFacts,
            language: language
        )
        let metadata = resolveMetadata(
            item: item,
            language: language,
            inCurrentTrip: inCurrentTrip
        )
        let summary: String? = {
            if editorial, let reason = item.editorial.reason {
                return reason
            }
            if let contentIntro, !contentIntro.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty {
                return contentIntro
            }
            return place.introShort(language)
        }()

        let cta: LioPicksCTA = {
            switch category {
            case .hotels: return .viewHotel
            case .food: return .helpMeOrder
            case .sights: return inCurrentTrip ? .viewInToday : .viewSight
            case .forYou:
                switch effectiveCategory {
                case .hotels: return .viewHotel
                case .food: return .helpMeOrder
                case .sights: return inCurrentTrip ? .viewInToday : .viewSight
                case .forYou: return .previewPick
                }
            }
        }()

        return LioPicksCardModel(
            item: item,
            category: category,
            language: language,
            asOf: asOf,
            thumbnailURL: thumbURL,
            hasEditorialBadge: editorial,
            verifiedBadgeDay: verifiedDay,
            personalMatch: item.personalMatch,
            verifiedFacts: validFacts,
            satisfiedFacts: satisfied,
            tradeOffLine: tradeOff,
            metadataLine: metadata,
            summaryText: summary,
            cta: cta
        )
    }

    static func durationText(minutes: Int, _ language: LioLanguage) -> String {
        if minutes < 60 {
            return language.text("\(minutes) min", "\(minutes) 分钟")
        }
        let hours = Double(minutes) / 60.0
        if minutes % 60 == 0 {
            let whole = minutes / 60
            if language == .english {
                return whole == 1 ? "1 hr" : "\(whole) hrs"
            }
            return "\(whole) 小时"
        }
        let rounded = String(format: "%.1f", hours)
        return language.text("\(rounded) hrs", "\(rounded) 小时")
    }

    /// Generates an honest differentiation label for an alternative row by comparing real catalog fields only.
    static func alternativeTag(for candidate: LioPickItem, comparedTo hero: LioPickItem, language: LioLanguage) -> String? {
        if let heroBand = hero.entry.extras.priceBand,
           let candBand = candidate.entry.extras.priceBand,
           let heroRank = priceBandRank(heroBand),
           let candRank = priceBandRank(candBand),
           candRank != heroRank {
            return candRank < heroRank
                ? language.text("Lower guide price", "参考价位更低")
                : language.text("Higher guide tier", "参考价位更高")
        }
        if let heroMinutes = hero.place.visitMinutes,
           let candMinutes = candidate.place.visitMinutes,
           heroMinutes > 0, candMinutes > 0,
           abs(candMinutes - heroMinutes) >= 30 {
            return candMinutes < heroMinutes
                ? language.text("A quicker stop", "游览更省时")
                : language.text("A longer visit", "可慢慢逛")
        }
        if candidate.place.kind != hero.place.kind, let kind = candidate.place.kind {
            return LioPicksNavigation.kindLabel(kind, language)
        }
        return nil
    }

    /// Compact subtitle for an alternative row built purely from existing fields.
    static func alternativeSubtitle(for item: LioPickItem, language: LioLanguage) -> String {
        var parts: [String] = []
        if let band = item.entry.extras.priceBand {
            parts.append(language.text("Guide ", "参考 ") + band.title(language))
        } else if let minutes = item.place.visitMinutes, minutes > 0 {
            parts.append(durationText(minutes: minutes, language))
        } else if let city = item.place.city {
            parts.append(LioPicksNavigation.cityLabel(id: city, language))
        }
        return parts.joined(separator: " · ")
    }

    private static func priceBandRank(_ band: LioPlaceCatalog.PriceBand) -> Int? {
        switch band {
        case .under500: 0
        case .from500: 1
        case .from1000: 2
        case .over2000: 3
        }
    }

    private static func resolveMetadata(
        item: LioPickItem,
        language: LioLanguage,
        inCurrentTrip: Bool
    ) -> String? {
        let place = item.place
        let presentation = LioPlacePresentation(place, language: language, developmentData: item.entry.isDevelopment)
        var parts: [String] = []

        if let star = item.star {
            parts.append(language == .english ? "\(star)-star" : "\(star) 星")
        }
        parts.append(presentation.kindLabel)
        if language == .chinese, let district = place.districtZH {
            parts.append(district)
        } else if let city = place.city {
            parts.append(LioPicksNavigation.cityLabel(id: city, language))
        }
        if let band = item.entry.extras.priceBand {
            parts.append(language.text("Guide \(band.title(language))", "参考 \(band.title(language))"))
        }
        if let minutes = place.visitMinutes, minutes > 0 {
            parts.append(durationText(minutes: minutes, language))
        }
        if inCurrentTrip {
            parts.append(language.text("In your plan", "已在行程中"))
        }
        return parts.isEmpty ? nil : parts.joined(separator: " · ")
    }

    /// Strictly derives trade-off wording from verified `.unsatisfied` facts or explicit booking/closing rules.
    /// Never invents generic caveats when no factual basis exists.
    private static func resolveTradeOff(
        place: LioPlace,
        verifiedFacts: [LioVerifiedFact],
        language: LioLanguage
    ) -> String? {
        for fact in verifiedFacts {
            if case let .unsatisfied(reason) = fact.state {
                let text = reason.flatMap { $0.isEmpty ? nil : $0 } ?? fact.key.title(language)
                return language.text("Trade-off: \(text)", "留意：\(text)")
            }
        }
        if place.category == .attraction, place.ticket?.booking == .required {
            return language.text("Trade-off: Advance booking required", "留意：需提前预约")
        }
        return nil
    }
}
