#if os(iOS)
import SwiftUI

/// Lio's Picks (`For you / Hotels / Food / Sights`):
/// - Single top light-glass city pill + light-glass capsule segmented control.
/// - Unified single-row light-glass filter capsules across Hotels (`Sort` / `Price` / `Lio Recommended` / `Search`),
///   Food (`Cuisine` / `Sort` / `Lio Recommended`), and Sights (`Type` / `Duration` / `Sort` / `Lio Recommended`).
/// - No duplicate City drawer and no empty star-rating placeholder.
/// - Renders a Hero recommendation card + differentiated alternative rows with dual-state image / editorial covers.
/// - Strictly isolates `Lio Recommended`, `Verified by Lio`, and `Best match for you`, never fabricating stars or verification.
struct LioPicksView: View {
    let language: LioLanguage
    let initialCategory: LioPicksCategory
    let initialCity: String?
    let catalog: LioPicksCatalog
    var asOf: Date? = nil
    var personalMatches: [String: LioPersonalMatch] = [:]
    var overlayStore: LioPicksOverlayStore? = nil
    var thumbnailResolver: LioPlaceThumbnailResolver = .bundled

    @Environment(\.lioAddPlaceToTrip) private var addToTrip
    @Environment(\.lioToolServices) private var toolServices
    @Environment(\.colorScheme) private var colorScheme
    @Environment(\.accessibilityReduceMotion) private var reduceMotion
    @Environment(LioPicksOverlayStore.self) private var environmentOverlayStore: LioPicksOverlayStore?
    @Environment(LioAppContent.self) private var appContent: LioAppContent?
    @Environment(LioRouter.self) private var router: LioRouter?
    @Namespace private var picksZoomNamespace
    @State private var category: LioPicksCategory
    @State private var selectedCity: String?
    @State private var sort: LioPicksSort = .smart
    @State private var selectedKind: String?
    @State private var durationFilter: LioPicksNavigation.DurationFilter = .any
    @State private var recommendedOnly = false
    @State private var searchExpanded = false
    @State private var hotelSelection: LioStaySelection
    @State private var opened: LioPlaceCatalog.Entry?
    @FocusState private var searchFocused: Bool

    init(
        language: LioLanguage,
        initialCategory: LioPicksCategory = .forYou,
        initialCity: String? = nil,
        catalog: LioPicksCatalog = .current,
        asOf: Date? = nil,
        personalMatches: [String: LioPersonalMatch] = [:],
        overlayStore: LioPicksOverlayStore? = nil,
        thumbnailResolver: LioPlaceThumbnailResolver = .bundled
    ) {
        self.language = language
        self.initialCategory = initialCategory
        self.initialCity = initialCity
        self.catalog = catalog
        self.asOf = asOf
        self.personalMatches = personalMatches
        self.overlayStore = overlayStore
        self.thumbnailResolver = thumbnailResolver
        _category = State(initialValue: initialCategory)
        let normalized = LioPicksNavigation.normalizedCity(initialCity)
        _selectedCity = State(initialValue: normalized)
        var initialHotels = LioStaySelection()
        initialHotels.filter.city = normalized
        _hotelSelection = State(initialValue: initialHotels)
    }

    private var activeOverlayStore: LioPicksOverlayStore? {
        overlayStore ?? environmentOverlayStore
    }

    private var effectiveDate: Date {
        asOf ?? activeOverlayStore?.currentDate ?? .now
    }

    private var effectiveCatalog: LioPicksCatalog {
        catalog.resolved(using: activeOverlayStore, asOf: effectiveDate)
    }

    private var tripStops: [LioTravelProfile.Stop] {
        toolServices.get(LioTravelProfileSource.self)?.cached(LioTripDay(date: effectiveDate)).stops ?? []
    }

    var body: some View {
        let checkDate = effectiveDate
        let resolvedCatalog = catalog.resolved(using: activeOverlayStore, asOf: checkDate)
        let stops = tripStops

        ScrollView {
            LazyVStack(alignment: .leading, spacing: LioTheme.Spacing.md) {
                cityHeader(for: resolvedCatalog)
                categoryBar
                categoryContent(resolvedCatalog: resolvedCatalog, checkDate: checkDate, tripStops: stops)
            }
            .padding(.horizontal, LioTheme.Spacing.md)
            .padding(.top, LioTheme.Spacing.xs)
            .padding(.bottom, LioTheme.Spacing.xl)
            .frame(maxWidth: .infinity, alignment: .leading)
        }
        .task {
            await toolServices.get(LioTravelProfileSource.self)?.warm()
        }
        .lioPageCanvas()
        .foregroundStyle(LioTheme.ink)
        .tint(LioTheme.vermilion)
        .navigationTitle(LioPicksCopy.picksTitle(language))
        .navigationBarTitleDisplayMode(.inline)
        .toolbar {
            ToolbarItem(placement: .principal) {
                HStack(spacing: 6) {
                    LioHeadImage(size: 24)
                    Text(LioPicksCopy.picksTitle(language))
                        .font(.headline.weight(.bold))
                        .foregroundStyle(LioTheme.ink)
                }
            }
        }
        .lioNavigationBarBackground()
        .toolbarColorScheme(colorScheme, for: .navigationBar)
        .onChange(of: selectedCity) { _, newValue in
            if hotelSelection.filter.city != newValue {
                hotelSelection.filter.city = newValue
            }
            selectedKind = nil
            durationFilter = .any
        }
        .onChange(of: category) { _, _ in
            selectedKind = nil
            durationFilter = .any
            searchExpanded = false
            searchFocused = false
        }
        .onChange(of: searchExpanded) { _, expanded in
            searchFocused = expanded
        }
        .sheet(item: $opened) { entry in
            NavigationStack {
                LioPlacePage(
                    placeID: entry.id,
                    language: language,
                    repository: effectiveCatalog.base.repository,
                    onAddToTrip: placePageAction,
                    showsStayDates: entry.place.category == .hotel && LioPlaceToolsFeature.drawersInBuild
                )
            }
            .lioPicksZoomDestination(entry.id, in: picksZoomNamespace, reduceMotion: reduceMotion)
        }
    }

    private var placePageAction: (@MainActor (LioPlace) -> LioWishlistReceipt)? {
        guard let add = addToTrip else { return nil }
        return { place in LioWishlistReceipt(toolSucceeded: add(place)) }
    }

    private func cityHeader(for resolvedCatalog: LioPicksCatalog) -> some View {
        LioPicksGlassCityPill(
            language: language,
            activeCity: selectedCity,
            availableCities: resolvedCatalog.cities(for: category),
            identifier: "lio.picks.filters.city",
            prominent: true,
            onSelect: { selectedCity = $0 }
        )
    }

    private var categoryBar: some View {
        LioPicksGlassSegment(
            items: LioPicksCategory.allCases,
            selection: $category,
            title: { $0.title(language) },
            identifier: { "lio.picks.category." + $0.rawValue }
        )
        .accessibilityIdentifier("lio.picks.categories")
    }

    @ViewBuilder private func categoryContent(
        resolvedCatalog: LioPicksCatalog,
        checkDate: Date,
        tripStops: [LioTravelProfile.Stop]
    ) -> some View {
        if resolvedCatalog.base.isDevelopment {
            LioDevelopmentDataBanner(language: language)
        }
        if category == .hotels {
            hotelsContent(resolvedCatalog: resolvedCatalog, checkDate: checkDate, tripStops: tripStops)
        } else {
            generalContent(resolvedCatalog: resolvedCatalog, checkDate: checkDate, tripStops: tripStops)
        }
    }

    // MARK: - Hotels (Unified 1-Row Light-Glass Capsules + Hero + Alternatives)

    @ViewBuilder private func hotelsContent(
        resolvedCatalog: LioPicksCatalog,
        checkDate: Date,
        tripStops: [LioTravelProfile.Stop]
    ) -> some View {
        if resolvedCatalog.base.hotels.isEmpty {
            emptyState(
                title: LioPicksCopy.emptyHotelsLibrary(language),
                identifier: "lio.stay.library-empty"
            )
        } else {
            LioPicksHotelFilterBar(
                language: language,
                sort: $sort,
                priceBand: $hotelSelection.filter.band,
                recommendedOnly: $recommendedOnly,
                searchTerm: hotelSelection.searchTerm,
                searchExpanded: $searchExpanded
            )
            if searchExpanded || !hotelSelection.searchTerm.isEmpty {
                LioPicksInlineSearchBar(
                    language: language,
                    keyword: $hotelSelection.keyword,
                    focused: $searchFocused,
                    onDone: {
                        searchFocused = false
                        if hotelSelection.searchTerm.isEmpty {
                            searchExpanded = false
                        }
                    }
                )
            }
            let effectiveSelection = syncedHotelSelection
            let shown = resolvedCatalog.hotelItems(
                selection: effectiveSelection,
                language: language,
                asOf: checkDate,
                content: appContent,
                personalMatches: personalMatches
            )
            if shown.isEmpty {
                emptyState(
                    title: LioPicksCopy.emptyHotelsFiltered(language),
                    identifier: "lio.picks.empty"
                )
            } else {
                picksList(items: shown, resolvedCatalog: resolvedCatalog, checkDate: checkDate, tripStops: tripStops)
            }
        }
    }

    private var syncedHotelSelection: LioStaySelection {
        var copy = hotelSelection
        copy.filter.city = selectedCity
        copy.byName = (sort == .name)
        copy.recommendedOnly = recommendedOnly
        return copy
    }

    // MARK: - For You / Food / Sights

    @ViewBuilder private func generalContent(
        resolvedCatalog: LioPicksCatalog,
        checkDate: Date,
        tripStops: [LioTravelProfile.Stop]
    ) -> some View {
        if category == .forYou {
            Text(forYouHeading)
                .font(LioTheme.display(.title3).bold())
                .foregroundStyle(LioTheme.ink)
                .accessibilityAddTraits(.isHeader)
        } else {
            LioPicksGeneralFilterBar(
                language: language,
                category: category,
                kinds: resolvedCatalog.kindOptions(for: category, city: selectedCity),
                showDuration: category == .sights && resolvedCatalog.offersVisitDuration(for: .sights, city: selectedCity),
                selectedKind: $selectedKind,
                durationFilter: $durationFilter,
                sort: $sort,
                recommendedOnly: $recommendedOnly
            )
        }

        let effectiveSort = LioPicksNavigation.effectiveSort(sort, for: category)
        let effectiveRecommendedOnly = LioPicksNavigation.effectiveRecommendedOnly(recommendedOnly, for: category)
        let baseItems = resolvedCatalog.items(
            category: category,
            city: selectedCity,
            sort: effectiveSort,
            language: language,
            asOf: checkDate,
            personalMatches: personalMatches
        )
        let shown = LioPicksNavigation.filterGeneralItems(
            baseItems,
            category: category,
            kind: selectedKind,
            duration: durationFilter,
            recommendedOnly: effectiveRecommendedOnly
        )
        if shown.isEmpty {
            emptyState(
                title: LioPicksCopy.emptyPicksFiltered(language),
                identifier: "lio.picks.empty"
            )
        } else {
            picksList(items: shown, resolvedCatalog: resolvedCatalog, checkDate: checkDate, tripStops: tripStops)
        }
    }

    private var forYouHeading: String {
        if let city = selectedCity {
            let label = LioPicksCopy.cityLabel(id: city, language)
            return LioPicksCopy.topPicksIn(city: label, language)
        }
        return LioPicksCopy.curatedForYou(language)
    }

    // MARK: - Hero + Alternatives

    @ViewBuilder private func picksList(
        items: [LioPickItem],
        resolvedCatalog: LioPicksCatalog,
        checkDate: Date,
        tripStops: [LioTravelProfile.Stop]
    ) -> some View {
        let today = LioTripDay(date: checkDate)
        if let hero = items.first {
            let heroIntro = hero.entry.isDevelopment ? nil : appContent?.intro(for: hero.place)?.text(language)
            let heroPresence = LioPicksNavigation.tripPresence(for: hero.place, stops: tripStops, today: today)
            let heroModel = LioPicksCardModel.make(
                item: hero,
                category: category,
                language: language,
                asOf: checkDate,
                thumbnailResolver: thumbnailResolver,
                contentIntro: heroIntro,
                tripPresence: heroPresence
            )
            LioPicksHeroCard(
                model: heroModel,
                onPrimaryAction: { performPrimaryAction(for: heroModel) },
                onOpenDetail: { opened = hero.entry },
                onAddToTrip: placePageAction.map { action in
                    { @MainActor in action(hero.place) }
                }
            )
            .lioPicksZoomSource(heroModel.item.id, in: picksZoomNamespace, reduceMotion: reduceMotion)

            let alternatives = Array(items.dropFirst())
            if !alternatives.isEmpty {
                LazyVStack(alignment: .leading, spacing: LioTheme.Spacing.xs) {
                    if category == .forYou {
                        Text(LioPicksCopy.moreToExplore(language))
                            .font(.subheadline.weight(.semibold))
                            .foregroundStyle(LioTheme.inkSecondary)
                            .accessibilityAddTraits(.isHeader)
                    }
                    ForEach(alternatives) { alt in
                        let altIntro = alt.entry.isDevelopment ? nil : appContent?.intro(for: alt.place)?.text(language)
                        let altModel = LioPicksCardModel.make(
                            item: alt,
                            category: category,
                            language: language,
                            asOf: checkDate,
                            thumbnailResolver: thumbnailResolver,
                            contentIntro: altIntro,
                            tripPresence: LioPicksNavigation.tripPresence(for: alt.place, stops: tripStops, today: today)
                        )
                        LioPicksAlternativeRow(
                            model: altModel,
                            tag: LioPicksCardModel.alternativeTag(for: alt, comparedTo: hero, language: language),
                            onOpen: { opened = alt.entry }
                        )
                        .lioPicksZoomSource(altModel.item.id, in: picksZoomNamespace, reduceMotion: reduceMotion)
                    }
                }
            }
        }
    }

    private func performPrimaryAction(for model: LioPicksCardModel) {
        switch model.cta {
        case .helpMeOrder:
            if let router, let route = LioRoute(tool: .scan, parameters: ["mode": "menu"]) {
                if router.tab == .tools && router.toolsShown {
                    router.toolsPath.append(route)
                } else {
                    router.open(route)
                }
            } else {
                opened = model.item.entry
            }
        case .viewInToday, .viewInTrips:
            if let router {
                router.tab = .trips
            } else {
                opened = model.item.entry
            }
        case .viewHotel, .viewSight, .previewPick:
            opened = model.item.entry
        }
    }

    @ViewBuilder private func emptyState(title: String, identifier: String) -> some View {
        if LioStateKind.redesignEnabled {
            LioStateView(kind: .empty, title: title, identifier: identifier) { resetButton }
        } else {
            VStack(spacing: LioTheme.Spacing.sm) {
                Text(title)
                    .foregroundStyle(LioTheme.inkSecondary)
                    .multilineTextAlignment(.center)
                    .frame(maxWidth: .infinity, minHeight: 80)
                    .accessibilityIdentifier(identifier)
                resetButton
            }
        }
    }

    private var resetButton: some View {
        Button(LioPicksCopy.changeFilters(language)) {
            selectedCity = nil
            selectedKind = nil
            durationFilter = .any
            sort = .smart
            recommendedOnly = false
            searchExpanded = false
            searchFocused = false
            hotelSelection = LioStaySelection()
        }
        .buttonStyle(LioSecondaryButtonStyle())
        .accessibilityIdentifier("lio.picks.reset")
    }
}

/// Single-row light-glass filter capsules for Hotels: Sort / Price / Lio Recommended / Search (no star placeholder).
private struct LioPicksHotelFilterBar: View {
    let language: LioLanguage
    @Binding var sort: LioPicksSort
    @Binding var priceBand: LioPlaceCatalog.PriceBand?
    @Binding var recommendedOnly: Bool
    let searchTerm: String
    @Binding var searchExpanded: Bool

    var body: some View {
        ScrollView(.horizontal, showsIndicators: false) {
            HStack(spacing: LioTheme.Spacing.xs) {
                Menu {
                    ForEach(LioPicksSort.allCases, id: \.rawValue) { option in
                        Button { sort = option } label: {
                            HStack {
                                Text(option.title(language))
                                if sort == option { Image(systemName: "checkmark") }
                            }
                        }
                    }
                } label: {
                    LioPicksGlassFilterPillLabel(
                        title: sort.title(language),
                        showsChevron: true,
                        active: sort != .smart
                    )
                }
                .accessibilityIdentifier("lio.stay.filters.sort")

                Menu {
                    Section {
                        Button { priceBand = nil } label: {
                            HStack {
                                Text(LioPicksCopy.anyPrice(language))
                                if priceBand == nil { Image(systemName: "checkmark") }
                            }
                        }
                        ForEach(LioPlaceCatalog.PriceBand.allCases, id: \.rawValue) { band in
                            Button { priceBand = band } label: {
                                HStack {
                                    Text(LioPicksCopy.priceBand(band, language))
                                    if priceBand == band { Image(systemName: "checkmark") }
                                }
                            }
                        }
                    } footer: {
                        Text(LioPicksCopy.guideRangesOnly(language))
                    }
                } label: {
                    LioPicksGlassFilterPillLabel(
                        title: priceBand.map { LioPicksCopy.priceBand($0, language) }
                            ?? LioPicksCopy.priceLabel(language),
                        showsChevron: true,
                        active: priceBand != nil
                    )
                }
                .accessibilityIdentifier("lio.stay.filters.budget")

                Button { recommendedOnly.toggle() } label: {
                    LioPicksGlassFilterPillLabel(
                        title: LioPicksCopy.recommendedOnlyFilter(language),
                        symbol: recommendedOnly ? "star.fill" : "star",
                        active: recommendedOnly
                    )
                }
                .buttonStyle(.plain)
                .accessibilityAddTraits(recommendedOnly ? .isSelected : [])
                .accessibilityIdentifier("lio.stay.picks")

                Button { searchExpanded.toggle() } label: {
                    LioPicksGlassFilterPillLabel(
                        title: searchTerm.isEmpty ? LioPicksCopy.searchLabel(language) : searchTerm,
                        symbol: "magnifyingglass",
                        active: searchExpanded || !searchTerm.isEmpty
                    )
                }
                .buttonStyle(.plain)
                .accessibilityAddTraits(searchExpanded ? .isSelected : [])
                .accessibilityIdentifier("lio.stay.filters.search")
            }
            .padding(.vertical, 1)
        }
        .accessibilityIdentifier("lio.picks.filters.bar")
    }
}

/// Compact inline light-glass search field shown beneath the 1-row Hotels capsule bar when `Search` is tapped.
private struct LioPicksInlineSearchBar: View {
    let language: LioLanguage
    @Binding var keyword: String
    var focused: FocusState<Bool>.Binding
    let onDone: () -> Void

    var body: some View {
        HStack(spacing: 8) {
            Image(systemName: "magnifyingglass")
                .font(.subheadline)
                .foregroundStyle(LioGlassPalette.muted)
                .accessibilityHidden(true)
            TextField(LioPicksCopy.hotelNamePlaceholder(language), text: $keyword)
                .focused(focused)
                .submitLabel(.search)
                .autocorrectionDisabled()
                .onSubmit(onDone)
                .accessibilityIdentifier("lio.stay.name")
            if !keyword.isEmpty {
                Button { keyword = "" } label: {
                    Image(systemName: "xmark.circle.fill")
                        .foregroundStyle(LioGlassPalette.muted)
                        .frame(minWidth: 32, minHeight: 32)
                }
                .buttonStyle(.plain)
                .accessibilityLabel(LioPicksCopy.clearSearchLabel(language))
                .accessibilityIdentifier("lio.stay.search.clear")
            }
            Button(LioPicksCopy.doneLabel(language), action: onDone)
                .font(.subheadline.weight(.semibold))
                .foregroundStyle(LioGlassPalette.ink)
                .frame(minHeight: 36)
        }
        .padding(.horizontal, 12)
        .frame(minHeight: 44)
        .lioPicksGlassCapsule(active: !keyword.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty)
    }
}

/// Single-row light-glass filter capsules for Food (`Cuisine / Sort / Lio Recommended`) and Sights (`Type / Duration / Sort / Lio Recommended`).
private struct LioPicksGeneralFilterBar: View {
    let language: LioLanguage
    let category: LioPicksCategory
    let kinds: [String]
    let showDuration: Bool
    @Binding var selectedKind: String?
    @Binding var durationFilter: LioPicksNavigation.DurationFilter
    @Binding var sort: LioPicksSort
    @Binding var recommendedOnly: Bool

    var body: some View {
        ScrollView(.horizontal, showsIndicators: false) {
            HStack(spacing: LioTheme.Spacing.xs) {
                if kinds.count > 1 {
                    Menu {
                        Button { selectedKind = nil } label: {
                            HStack {
                                Text(LioPicksCopy.allTypes(language))
                                if selectedKind == nil { Image(systemName: "checkmark") }
                            }
                        }
                        ForEach(kinds, id: \.self) { kind in
                            Button { selectedKind = kind } label: {
                                HStack {
                                    Text(LioPicksCopy.kindLabel(kind, language))
                                    if selectedKind == kind { Image(systemName: "checkmark") }
                                }
                            }
                        }
                    } label: {
                        LioPicksGlassFilterPillLabel(
                            title: selectedKind.map { LioPicksCopy.kindLabel($0, language) }
                                ?? (category == .food ? LioPicksCopy.cuisineLabel(language) : LioPicksCopy.typeLabel(language)),
                            showsChevron: true,
                            active: selectedKind != nil
                        )
                    }
                    .accessibilityIdentifier("lio.picks.filters.kind")
                }

                if showDuration {
                    Menu {
                        ForEach(LioPicksNavigation.DurationFilter.allCases) { option in
                            Button { durationFilter = option } label: {
                                HStack {
                                    Text(option.title(language))
                                    if durationFilter == option { Image(systemName: "checkmark") }
                                }
                            }
                        }
                    } label: {
                        LioPicksGlassFilterPillLabel(
                            title: durationFilter == .any
                                ? LioPicksCopy.durationLabel(language)
                                : durationFilter.title(language),
                            showsChevron: true,
                            active: durationFilter != .any
                        )
                    }
                    .accessibilityIdentifier("lio.picks.filters.duration")
                }

                Menu {
                    ForEach(LioPicksSort.allCases, id: \.rawValue) { option in
                        Button { sort = option } label: {
                            HStack {
                                Text(option.title(language))
                                if sort == option { Image(systemName: "checkmark") }
                            }
                        }
                    }
                } label: {
                    LioPicksGlassFilterPillLabel(
                        title: sort.title(language),
                        showsChevron: true,
                        active: sort != .smart
                    )
                }
                .accessibilityIdentifier("lio.picks.filters.sort")

                Button { recommendedOnly.toggle() } label: {
                    LioPicksGlassFilterPillLabel(
                        title: LioPicksCopy.recommendedOnlyFilter(language),
                        symbol: recommendedOnly ? "star.fill" : "star",
                        active: recommendedOnly
                    )
                }
                .buttonStyle(.plain)
                .accessibilityAddTraits(recommendedOnly ? .isSelected : [])
                .accessibilityIdentifier("lio.picks.filters.recommended")
            }
            .padding(.vertical, 1)
        }
        .accessibilityIdentifier("lio.picks.filters.bar")
    }
}

/// Strictly isolated badges for `Lio Recommended`, `Verified by Lio`, and `Best match for you`.
struct LioPicksBadgeRow: View {
    let item: LioPickItem
    let language: LioLanguage
    var asOf: Date = .now

    var body: some View {
        let verifiedDay = item.latestVerifiedDay(asOf: asOf)
        let hasEditorial = item.editorialRecommended
        let hasVerified = verifiedDay != nil
        let match = item.personalMatch

        if hasEditorial || hasVerified || match != nil {
            VStack(alignment: .leading, spacing: LioTheme.Spacing.xxs) {
                if hasEditorial {
                    badge(
                        text: LioPicksCopy.lioRecommended(language),
                        systemImage: "star.circle.fill",
                        tint: LioTheme.gold,
                        identifier: "lio.picks.badge.editorial." + item.id
                    )
                    if let reason = item.editorial.reason {
                        Text(verbatim: reason)
                            .font(.caption)
                            .foregroundStyle(LioTheme.inkSecondary)
                            .fixedSize(horizontal: false, vertical: true)
                    }
                }
                if let verifiedDay {
                    badge(
                        text: "\(LioPicksCopy.verifiedByLio(language)) · \(verifiedDay.description)",
                        systemImage: "checkmark.seal.fill",
                        tint: LioTheme.jade,
                        identifier: "lio.picks.badge.verified." + item.id
                    )
                }
                if let match {
                    badge(
                        text: LioPicksCopy.bestMatchForYou(language),
                        systemImage: "sparkles",
                        tint: LioTheme.porcelain,
                        identifier: "lio.picks.badge.match." + item.id
                    )
                    Text(verbatim: match.summary(language))
                        .font(.caption)
                        .foregroundStyle(LioTheme.inkSecondary)
                        .fixedSize(horizontal: false, vertical: true)
                }
            }
            .accessibilityIdentifier("lio.picks.badges." + item.id)
        }
    }

    private func badge(text: String, systemImage: String, tint: Color, identifier: String) -> some View {
        Label(text, systemImage: systemImage)
            .font(.caption.weight(.semibold))
            .foregroundStyle(tint)
            .padding(.horizontal, 8)
            .padding(.vertical, 4)
            .background(tint.opacity(0.10), in: Capsule())
            .overlay { Capsule().stroke(tint.opacity(0.30), lineWidth: LioTheme.outlineWidth) }
            .accessibilityIdentifier(identifier)
    }
}

/// Honest three-state fact summary (`.satisfied`, `.unsatisfied`, `.unknown`).
struct LioPicksFactsSummary: View {
    let item: LioPickItem
    let language: LioLanguage
    var asOf: Date = .now

    var body: some View {
        let keys = LioPickFactKey.keys(for: item.place.category)
        if !keys.isEmpty {
            VStack(alignment: .leading, spacing: 2) {
                if item.hasRecordedFacts {
                    ForEach(keys) { key in
                        factLine(key: key, state: item.factState(key, asOf: asOf))
                    }
                    if item.hasExpiredFacts(asOf: asOf) && !item.hasVerifiedBadge(asOf: asOf) {
                        Text(LioPicksCopy.verificationExpired(language))
                        .font(.caption)
                        .foregroundStyle(LioTheme.inkSecondary)
                        .accessibilityIdentifier("lio.picks.expired." + item.id)
                    }
                } else {
                    Text(LioPicksCopy.detailsPendingVerification(language))
                    .font(.caption)
                    .foregroundStyle(LioTheme.inkSecondary)
                    .accessibilityIdentifier("lio.picks.unverified." + item.id)
                }
            }
        }
    }

    private func factLine(key: LioPickFactKey, state: LioFactState<LioFactDetail>) -> some View {
        let label = key.title(language)
        switch state {
        case .satisfied(let detail):
            let extra = detail.detail.map { " · \($0)" } ?? ""
            return Label("\(label)\(extra)", systemImage: "checkmark.circle.fill")
                .font(.caption)
                .foregroundStyle(LioTheme.jade)
        case .unsatisfied(let reason):
            let extra = reason.map { " · \($0)" } ?? ""
            return Label("\(label)\(extra)", systemImage: "xmark.circle")
                .font(.caption)
                .foregroundStyle(LioTheme.inkSecondary)
        case .unknown:
            let pending = LioPicksCopy.notVerified(language)
            return Label("\(label) · \(pending)", systemImage: "questionmark.circle")
                .font(.caption)
                .foregroundStyle(LioTheme.inkSecondary)
        }
    }
}
#endif
