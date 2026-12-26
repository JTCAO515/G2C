import Foundation

/// Safe resolver for bundled place thumbnails named in `LioPlaces.v1.json` (`place.thumb`).
///
/// Facts & red lines:
/// - `LioPlaces.v1.json` stores manifest thumbnail filename strings (`<id>_thumb.png`) for all 474 places,
///   while the bundled offline assets under `Resources/PlaceThumbs/` are matching `<id>_thumb.jpg` files.
/// - This resolver never substitutes unrelated photos (e.g., `SignInPhoto-*` or `MetroTile-*`) for a place.
/// - It strictly validates manifest filenames against path traversal and unexpected extensions, maps `<stem>.png`
///   to bundled `<stem>.jpg` (with no `.png` fallback), and returns `nil` whenever the real `.jpg` file is absent
///   or empty so cards render the refined editorial no-image state.
struct LioPlaceThumbnailResolver: Sendable {
    static let defaultSubdirectory = "PlaceThumbs"
    static let bundledExtension = "jpg"
    static let bundled = LioPlaceThumbnailResolver(bundles: defaultBundles, directory: nil)

    /// Searches `Bundle.module` and (when distinct) `Bundle.main`, deduplicated by resolved URL.
    static var defaultBundles: [Bundle] {
        if Bundle.main.bundleURL.standardizedFileURL == Bundle.module.bundleURL.standardizedFileURL {
            return [.module]
        }
        return [.module, .main]
    }

    private static let defaultBundleURLs: [URL] = defaultBundles.map(\.bundleURL.standardizedFileURL)

    /// Single-pass static map `<stem>.jpg -> file URL` scanned once for `defaultBundles` (1 directory scan
    /// replaces 474–1,896 per-card `Bundle.url` + `stat()` calls).
    static let bundledIndex: [String: URL] = scanBundles(defaultBundles)

    /// Forces the one-time `PlaceThumbs` directory scan on a background thread during startup prewarm.
    static func prewarm() {
        _ = bundledIndex
    }

    let bundles: [Bundle]
    let directory: URL?
    private let preindexed: [String: URL]?

    init(bundle: Bundle? = .module, directory: URL? = nil) {
        self.init(bundles: bundle.map { [$0] } ?? [], directory: directory)
    }

    init(bundles: [Bundle], directory: URL? = nil) {
        self.bundles = bundles
        self.directory = directory
        if directory != nil {
            self.preindexed = nil
        } else if bundles.map(\.bundleURL.standardizedFileURL) == Self.defaultBundleURLs {
            self.preindexed = Self.bundledIndex
        } else {
            self.preindexed = Self.scanBundles(bundles)
        }
    }

    /// Strict manifest filename check: lowercase ASCII `[a-z0-9][a-z0-9_-]*\.png`, no path separators or traversal.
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

    /// Maps a validated manifest filename (`<stem>.png`) to its bundled JPEG counterpart (`<stem>.jpg`).
    static func bundledFilename(for raw: String?) -> String? {
        guard isValidFilename(raw), let filename = raw else { return nil }
        return String(filename.dropLast(4)) + "." + bundledExtension
    }

    /// Resolves a real local JPEG file URL for `place.thumb`, or `nil` when absent, empty, or invalid.
    func url(for place: LioPlace) -> URL? {
        url(forFilename: place.thumb)
    }

    /// Resolves a real local JPEG file URL for a manifest thumbnail filename (`<stem>.png`), or `nil` when invalid/absent.
    func url(forFilename raw: String?) -> URL? {
        guard let jpgFilename = Self.bundledFilename(for: raw) else { return nil }
        if let directory {
            let root = directory.standardizedFileURL.resolvingSymlinksInPath()
            let candidate = root.appendingPathComponent(jpgFilename, isDirectory: false)
                .standardizedFileURL
                .resolvingSymlinksInPath()
            let rootPrefix = root.path.hasSuffix("/") ? root.path : root.path + "/"
            guard candidate.path.hasPrefix(rootPrefix), Self.isNonEmptyRegularFile(candidate) else {
                return nil
            }
            return candidate
        }
        return preindexed?[jpgFilename]
    }

    static func illustrationLabel(_ language: LioLanguage) -> String {
        LioPicksCopy.illustration(language)
    }

    /// Scans `PlaceThumbs/` (and flat bundle fallback) once per bundle with prefetched file metadata.
    private static func scanBundles(_ bundles: [Bundle]) -> [String: URL] {
        var index: [String: URL] = [:]
        let keys: [URLResourceKey] = [.isRegularFileKey, .fileSizeKey]
        let fileManager = FileManager.default

        for bundle in bundles {
            if let folder = bundle.url(forResource: defaultSubdirectory, withExtension: nil),
               let contents = try? fileManager.contentsOfDirectory(
                   at: folder,
                   includingPropertiesForKeys: keys,
                   options: [.skipsHiddenFiles]
               ) {
                for url in contents {
                    let filename = url.lastPathComponent
                    guard index[filename] == nil,
                          isValidBundledFilename(filename),
                          isNonEmptyRegularFile(url) else {
                        continue
                    }
                    index[filename] = url
                }
            } else if let urls = bundle.urls(forResourcesWithExtension: bundledExtension, subdirectory: defaultSubdirectory) {
                for url in urls {
                    let filename = url.lastPathComponent
                    guard index[filename] == nil,
                          isValidBundledFilename(filename),
                          isNonEmptyRegularFile(url) else {
                        continue
                    }
                    index[filename] = url
                }
            }

            if let flatURLs = bundle.urls(forResourcesWithExtension: bundledExtension, subdirectory: nil) {
                for url in flatURLs {
                    let filename = url.lastPathComponent
                    guard index[filename] == nil,
                          isValidBundledFilename(filename),
                          isNonEmptyRegularFile(url) else {
                        continue
                    }
                    index[filename] = url
                }
            }
        }
        return index
    }

    private static func isValidBundledFilename(_ filename: String) -> Bool {
        let suffix = "." + bundledExtension
        guard filename.hasSuffix(suffix), filename.count <= 128 else { return false }
        let stem = String(filename.dropLast(suffix.count))
        guard let first = stem.unicodeScalars.first, isLowerAlnum(first) else { return false }
        return stem.unicodeScalars.allSatisfy { isLowerAlnum($0) || $0 == "_" || $0 == "-" }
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

/// Responsive double-card sizing helpers for Toolkit's inline `Lio's Picks` carousel.
enum LioPicksCarouselLayout {
    static let interCardSpacing: Double = 10
    static let horizontalPadding: Double = 16
    static let mediaHeight: Double = 92
    static let accessibilityCardWidth: Double = 280
    static let minStandardCardWidth: Double = 148
    static let defaultScreenWidth: Double = 390

    /// Computes equal card width so standard iPhone widths show 2 complete cards side by side without clipping.
    static func cardWidth(containerWidth: Double, isAccessibilitySize: Bool = false) -> Double {
        if isAccessibilitySize {
            let fallback = containerWidth > 0 ? containerWidth : accessibilityCardWidth
            return max(minStandardCardWidth, min(accessibilityCardWidth, fallback))
        }
        let usable = containerWidth > 0 ? containerWidth : max(0, defaultScreenWidth - horizontalPadding * 2)
        let computed = ((usable - interCardSpacing) / 2.0).rounded(.down)
        return max(minStandardCardWidth, computed)
    }

    /// Screen-width formula: `(availableWidth - horizontalPadding * 2 - interCardSpacing) / 2`.
    static func cardWidth(
        screenWidth: Double,
        horizontalPadding: Double = horizontalPadding,
        isAccessibilitySize: Bool = false
    ) -> Double {
        let container = max(0, screenWidth - horizontalPadding * 2)
        return cardWidth(containerWidth: container, isAccessibilitySize: isAccessibilitySize)
    }
}

/// Zoom-transition gating for Toolkit's Lio's Picks cards (Wave U3).
enum LioPicksCarouselMotion {
    static func usesZoomTransition(reduceMotion: Bool) -> Bool {
        !reduceMotion
    }
}

/// Pure routing, city-defaulting, and scene-filter helpers shared by Toolkit inline showcase and `LioPicksView`.
enum LioPicksNavigation {
    /// Distinguishes stops scheduled strictly today from stops on other days of the active trip.
    enum TripPresence: Equatable, Sendable {
        case notInTrip
        case inToday
        case inTripOtherDay
    }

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
        LioPicksCopy.seeMore(for: category, language)
    }

    static func cityLabel(id: String?, _ language: LioLanguage) -> String {
        LioPicksCopy.cityLabel(id: id, language)
    }

    /// Seven-language display label for `place.kind` filter chips/menus.
    static func kindLabel(_ kind: String, _ language: LioLanguage) -> String {
        LioPicksCopy.kindLabel(kind, language)
    }

    /// Visit duration buckets backed strictly by `LioPlace.visitMinutes`.
    enum DurationFilter: String, CaseIterable, Identifiable, Sendable {
        case any
        case underHour
        case oneToTwoHours
        case overTwoHours

        var id: String { rawValue }

        func title(_ language: LioLanguage) -> String {
            LioPicksCopy.durationFilterTitle(self, language)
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

    /// Isolates `For you` (which renders no filter bar) from cross-tab `sort` and `recommendedOnly` state.
    static func effectiveSort(_ sort: LioPicksSort, for category: LioPicksCategory) -> LioPicksSort {
        category == .forYou ? .smart : sort
    }

    static func effectiveRecommendedOnly(_ recommendedOnly: Bool, for category: LioPicksCategory) -> Bool {
        category == .forYou ? false : recommendedOnly
    }

    /// Filters `For you` / `Food` / `Sights` items strictly from real catalog and overlay fields.
    /// `For you` renders no filter bar, so `recommendedOnly`, `kind`, and `duration` are ignored there.
    static func filterGeneralItems(
        _ items: [LioPickItem],
        category: LioPicksCategory,
        kind: String?,
        duration: DurationFilter,
        recommendedOnly: Bool
    ) -> [LioPickItem] {
        guard category != .forYou else { return items }
        let applyRecommendedOnly = effectiveRecommendedOnly(recommendedOnly, for: category)
        return items.filter { item in
            if applyRecommendedOnly && (item.entry.isDevelopment || !item.editorialRecommended) {
                return false
            }
            if let kind, item.place.kind?.lowercased() != kind.lowercased() {
                return false
            }
            if category == .sights && !duration.matches(visitMinutes: item.place.visitMinutes) {
                return false
            }
            return true
        }
    }

    /// Determines whether `place` is scheduled strictly today, on another day of the trip, or not in the trip.
    /// Blank/whitespace `nameEN` values are ignored so they can never cause false matches.
    static func tripPresence(
        for place: LioPlace,
        stops: [LioTravelProfile.Stop],
        today: LioTripDay
    ) -> TripPresence {
        let placeZH = place.nameZH.trimmingCharacters(in: .whitespacesAndNewlines)
        let placeEN = place.nameEN.trimmingCharacters(in: .whitespacesAndNewlines)
        let matching = stops.filter { stop in
            let stopZH = stop.nameZH.trimmingCharacters(in: .whitespacesAndNewlines)
            if !placeZH.isEmpty && stopZH == placeZH { return true }
            guard !placeEN.isEmpty,
                  let stopEN = stop.nameEN?.trimmingCharacters(in: .whitespacesAndNewlines),
                  !stopEN.isEmpty else {
                return false
            }
            return stopEN.caseInsensitiveCompare(placeEN) == .orderedSame
        }
        guard !matching.isEmpty else { return .notInTrip }
        return matching.contains(where: { $0.day == today }) ? .inToday : .inTripOtherDay
    }
}

/// Scenario-specific primary action for the Lio's Picks hero card.
enum LioPicksCTA: Equatable, Sendable {
    case viewHotel
    case helpMeOrder
    case viewInToday
    case viewInTrips
    case viewSight
    case previewPick

    func title(_ language: LioLanguage) -> String {
        LioPicksCopy.ctaTitle(self, language)
    }

    var systemImage: String {
        switch self {
        case .viewHotel: "bed.double"
        case .helpMeOrder: "list.bullet.rectangle"
        case .viewInToday: "calendar"
        case .viewInTrips: "calendar.badge.clock"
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
    let tradeOffFactKey: LioPickFactKey?
    let tradeOffLine: String?
    let metadataLine: String?
    let summaryText: String?
    let cta: LioPicksCTA

    var hasVerifiedBadge: Bool { verifiedBadgeDay != nil }
    var hasExpiredVerification: Bool { item.hasExpiredFacts(asOf: asOf) && !hasVerifiedBadge }

    /// Star rating is strictly forwarded from the catalog; `nil` is never fabricated.
    var starRating: Int? { item.star }

    /// Concise secondary tag shown inside the top editorial cover when no real photo is bundled.
    var previewCoverTag: String? {
        if let band = item.entry.extras.priceBand {
            return LioPicksCopy.guidePrice(band, language)
        }
        if let minutes = item.place.visitMinutes, minutes > 0 {
            return LioPicksCopy.durationText(minutes: minutes, language)
        }
        if language == .chinese, let district = item.place.districtZH {
            return district
        }
        if let city = item.place.city {
            return LioPicksCopy.cityLabel(id: city, language)
        }
        return nil
    }

    /// Key-info line for Toolkit preview cards: category/kind + district/city + guide price or duration.
    var previewKeyInfo: String? {
        let place = item.place
        var parts: [String] = []
        if let kind = place.kind {
            parts.append(LioPicksCopy.kindLabel(kind, language))
        } else {
            let presentation = LioPlacePresentation(place, language: language, developmentData: item.entry.isDevelopment)
            parts.append(presentation.kindLabel)
        }
        if language == .chinese, let district = place.districtZH {
            parts.append(district)
        } else if let city = place.city {
            parts.append(LioPicksCopy.cityLabel(id: city, language))
        }
        if let band = item.entry.extras.priceBand {
            parts.append(LioPicksCopy.priceBand(band, language))
        } else if let minutes = place.visitMinutes, minutes > 0 {
            parts.append(LioPicksCopy.durationText(minutes: minutes, language))
        }
        return parts.isEmpty ? nil : parts.joined(separator: " · ")
    }

    /// Concise 2-line intro copy for Toolkit preview cards (never invents claims).
    var previewIntro: String? {
        if let summaryText, !summaryText.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty {
            return summaryText
        }
        if let other = item.place.secondaryName(language),
           !other.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty {
            return other
        }
        return nil
    }

    /// ISO calendar day caption (`YYYY-MM-DD`) of the latest currently valid verification record.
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
        tripPresence: LioPicksNavigation.TripPresence = .notInTrip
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

        let (tradeOffKey, tradeOff) = resolveTradeOff(
            place: place,
            verifiedFacts: validFacts,
            language: language
        )
        let metadata = resolveMetadata(
            item: item,
            language: language,
            tripPresence: tripPresence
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
            let sightCTA: LioPicksCTA = switch tripPresence {
            case .inToday: .viewInToday
            case .inTripOtherDay: .viewInTrips
            case .notInTrip: .viewSight
            }
            switch category {
            case .hotels: return .viewHotel
            case .food: return .helpMeOrder
            case .sights: return sightCTA
            case .forYou:
                switch effectiveCategory {
                case .hotels: return .viewHotel
                case .food: return .helpMeOrder
                case .sights: return sightCTA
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
            tradeOffFactKey: tradeOffKey,
            tradeOffLine: tradeOff,
            metadataLine: metadata,
            summaryText: summary,
            cta: cta
        )
    }

    static func durationText(minutes: Int, _ language: LioLanguage) -> String {
        LioPicksCopy.durationText(minutes: minutes, language)
    }

    /// Generates an honest differentiation label for an alternative row by comparing real catalog fields only.
    static func alternativeTag(for candidate: LioPickItem, comparedTo hero: LioPickItem, language: LioLanguage) -> String? {
        if let heroBand = hero.entry.extras.priceBand,
           let candBand = candidate.entry.extras.priceBand,
           let heroRank = priceBandRank(heroBand),
           let candRank = priceBandRank(candBand),
           candRank != heroRank {
            return candRank < heroRank
                ? LioPicksCopy.alternativeLowerPrice(language)
                : LioPicksCopy.alternativeHigherTier(language)
        }
        if let heroMinutes = hero.place.visitMinutes,
           let candMinutes = candidate.place.visitMinutes,
           heroMinutes > 0, candMinutes > 0,
           abs(candMinutes - heroMinutes) >= 30 {
            return candMinutes < heroMinutes
                ? LioPicksCopy.alternativeQuickerStop(language)
                : LioPicksCopy.alternativeLongerVisit(language)
        }
        if candidate.place.kind != hero.place.kind, let kind = candidate.place.kind {
            return LioPicksCopy.kindLabel(kind, language)
        }
        return nil
    }

    /// Compact subtitle for an alternative row built purely from existing fields.
    static func alternativeSubtitle(for item: LioPickItem, language: LioLanguage) -> String {
        var parts: [String] = []
        if let band = item.entry.extras.priceBand {
            parts.append(LioPicksCopy.guidePrice(band, language))
        } else if let minutes = item.place.visitMinutes, minutes > 0 {
            parts.append(LioPicksCopy.durationText(minutes: minutes, language))
        } else if let city = item.place.city {
            parts.append(LioPicksCopy.cityLabel(id: city, language))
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
        tripPresence: LioPicksNavigation.TripPresence
    ) -> String? {
        let place = item.place
        var parts: [String] = []

        if let star = item.star {
            parts.append(LioPicksCopy.starRating(star, language))
        }
        if let kind = place.kind {
            parts.append(LioPicksCopy.kindLabel(kind, language))
        } else {
            let presentation = LioPlacePresentation(place, language: language, developmentData: item.entry.isDevelopment)
            parts.append(presentation.kindLabel)
        }
        if language == .chinese, let district = place.districtZH {
            parts.append(district)
        } else if let city = place.city {
            parts.append(LioPicksCopy.cityLabel(id: city, language))
        }
        if let band = item.entry.extras.priceBand {
            parts.append(LioPicksCopy.guidePrice(band, language))
        }
        if let minutes = place.visitMinutes, minutes > 0 {
            parts.append(LioPicksCopy.durationText(minutes: minutes, language))
        }
        switch tripPresence {
        case .inToday:
            parts.append(LioPicksCopy.inTodayPlan(language))
        case .inTripOtherDay:
            parts.append(LioPicksCopy.inYourPlan(language))
        case .notInTrip:
            break
        }
        return parts.isEmpty ? nil : parts.joined(separator: " · ")
    }

    /// Strictly derives trade-off wording from verified `.unsatisfied` facts or explicit booking rules.
    /// Never invents generic caveats when no factual basis exists.
    private static func resolveTradeOff(
        place: LioPlace,
        verifiedFacts: [LioVerifiedFact],
        language: LioLanguage
    ) -> (LioPickFactKey?, String?) {
        for fact in verifiedFacts {
            if case let .unsatisfied(reason) = fact.state {
                let text = reason.flatMap { $0.isEmpty ? nil : $0 } ?? fact.key.title(language)
                return (fact.key, LioPicksCopy.tradeOff(text, language))
            }
        }
        if place.category == .attraction, place.ticket?.booking == .required {
            return (nil, LioPicksCopy.tradeOff(LioPicksCopy.advanceBookingRequired(language), language))
        }
        return (nil, nil)
    }
}
