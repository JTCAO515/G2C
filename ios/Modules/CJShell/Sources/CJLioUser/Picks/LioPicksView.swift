#if os(iOS)
import SwiftUI

/// Lio's Picks (`For you / Hotels / Food / Sights`):
/// - Upgraded light-glass capsule segmented control + serif city dropdown + scenario filters.
/// - Hotels retain all 4 filter drawers (`City`, `Price & stars`, `Sort`, `Filters`) defaulting to Smart sort.
/// - Renders a Hero recommendation card + differentiated alternative rows with dual-state image / editorial no-image cards.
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
    @Environment(LioPicksOverlayStore.self) private var environmentOverlayStore: LioPicksOverlayStore?
    @Environment(LioAppContent.self) private var appContent: LioAppContent?
    @Environment(LioRouter.self) private var router: LioRouter?
    @State private var category: LioPicksCategory
    @State private var selectedCity: String?
    @State private var sort: LioPicksSort = .smart
    @State private var selectedKind: String?
    @State private var durationFilter: LioPicksNavigation.DurationFilter = .any
    @State private var hotelSelection: LioStaySelection
    @State private var opened: LioPlaceCatalog.Entry?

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
        toolServices.get(LioTravelProfileSource.self)?.read(LioTripDay(date: effectiveDate)).stops ?? []
    }

    var body: some View {
        let checkDate = effectiveDate
        let resolvedCatalog = catalog.resolved(using: activeOverlayStore, asOf: checkDate)
        let stops = tripStops

        ScrollView {
            VStack(alignment: .leading, spacing: LioTheme.Spacing.md) {
                cityHeader(for: resolvedCatalog)
                categoryBar
                categoryContent(resolvedCatalog: resolvedCatalog, checkDate: checkDate, tripStops: stops)
            }
            .padding(.horizontal, LioTheme.Spacing.md)
            .padding(.top, LioTheme.Spacing.xs)
            .padding(.bottom, LioTheme.Spacing.xl)
            .frame(maxWidth: .infinity, alignment: .leading)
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
        }
    }

    private var placePageAction: (@MainActor (LioPlace) -> LioWishlistReceipt)? {
        guard let add = addToTrip else { return nil }
        return { place in LioWishlistReceipt(toolSucceeded: add(place)) }
    }

    private func cityHeader(for resolvedCatalog: LioPicksCatalog) -> some View {
        let cities = resolvedCatalog.cities(for: category)
        return Menu {
            Button {
                selectedCity = nil
            } label: {
                HStack {
                    Text(LioPicksCopy.allCities(language))
                    if selectedCity == nil { Image(systemName: "checkmark") }
                }
            }
            ForEach(cities) { city in
                Button {
                    selectedCity = city.id
                } label: {
                    HStack {
                        Text(LioPicksCopy.cityLabel(id: city.id, language))
                        if selectedCity == city.id { Image(systemName: "checkmark") }
                    }
                }
            }
        } label: {
            HStack(spacing: 6) {
                Text(LioPicksNavigation.cityLabel(id: selectedCity, language))
                    .font(LioTheme.display(.title2).bold())
                    .foregroundStyle(LioTheme.ink)
                Image(systemName: "chevron.down")
                    .font(.subheadline.weight(.semibold))
                    .foregroundStyle(LioGlassPalette.ink)
                    .accessibilityHidden(true)
            }
            .frame(minHeight: 44, alignment: .leading)
            .contentShape(Rectangle())
        }
        .accessibilityIdentifier("lio.picks.filters.city")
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

    // MARK: - Hotels (4 Drawers + Hero + Alternatives)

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
            hotelDrawers(resolvedCatalog: resolvedCatalog)
            let shown = resolvedCatalog.hotelItems(
                selection: hotelSelection,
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

    private func hotelDrawers(resolvedCatalog: LioPicksCatalog) -> some View {
        let cities = resolvedCatalog.cities(for: .hotels)
        let city = cities.first { $0.id == hotelSelection.filter.city }
        let all = LioPicksCopy.allFilter(language)
        let budget = [hotelSelection.filter.band.map { LioPicksCopy.priceBand($0, language) }, hotelSelection.filter.minimumStar.map(starTitle)]
            .compactMap { $0 }.joined(separator: " · ")
        let smart = LioPicksSort.smart.title(language)
        let name = LioPicksSort.name.title(language)
        let picksLabel = LioPicksCopy.lioRecommended(language)
        let extra = [hotelSelection.recommendedOnly ? picksLabel : "", hotelSelection.searchTerm]
            .filter { !$0.isEmpty }.joined(separator: " · ")

        return LioPlaceDrawers(prefix: "lio.stay.filters", options: [
            (.city, "city", LioPicksCopy.city(language), city.map { LioPicksCopy.cityLabel(id: $0.id, language) } ?? all),
            (.budget, "budget", LioPicksCopy.priceAndStars(language), budget.isEmpty ? all : budget),
            (.sort, "sort", LioPicksCopy.sortLabel(language), hotelSelection.byName ? name : smart),
            (.filters, "more", LioPicksCopy.filtersLabel(language), extra.isEmpty ? all : extra),
        ], open: $hotelSelection.panel) { choice in
            switch choice {
            case .city:
                ScrollView(.horizontal, showsIndicators: false) {
                    HStack(spacing: LioTheme.Spacing.xs) {
                        LioFilterChip(
                            title: LioPicksCopy.allCities(language),
                            selected: hotelSelection.filter.city == nil,
                            identifier: "lio.stay.city.all"
                        ) {
                            hotelSelection.selectCity(nil)
                            selectedCity = nil
                        }
                        ForEach(cities) { item in
                            LioFilterChip(
                                title: LioPicksCopy.cityLabel(id: item.id, language),
                                selected: hotelSelection.filter.city == item.id,
                                identifier: "lio.stay.city." + item.id
                            ) {
                                hotelSelection.selectCity(item.id)
                                selectedCity = item.id
                            }
                        }
                    }
                }
                .accessibilityIdentifier("lio.stay.city.options")
            case .budget:
                VStack(alignment: .leading, spacing: LioTheme.Spacing.xs) {
                    Text(LioPicksCopy.guideRangesOnly(language))
                        .font(.footnote)
                        .foregroundStyle(LioTheme.inkSecondary)
                    ScrollView(.horizontal, showsIndicators: false) {
                        HStack(spacing: LioTheme.Spacing.xs) {
                            LioFilterChip(
                                title: LioPicksCopy.anyPrice(language),
                                selected: hotelSelection.filter.band == nil,
                                identifier: "lio.stay.band.any"
                            ) { hotelSelection.filter.band = nil }
                            ForEach(LioPlaceCatalog.PriceBand.allCases, id: \.rawValue) { band in
                                LioFilterChip(
                                    title: LioPicksCopy.priceBand(band, language),
                                    selected: hotelSelection.filter.band == band,
                                    identifier: "lio.stay.band." + band.rawValue
                                ) { hotelSelection.filter.band = band }
                            }
                        }
                    }
                    if LioStayFilter.offersStars(in: resolvedCatalog.base) {
                        ScrollView(.horizontal, showsIndicators: false) {
                            HStack(spacing: LioTheme.Spacing.xs) {
                                LioFilterChip(
                                    title: LioPicksCopy.anyRating(language),
                                    selected: hotelSelection.filter.minimumStar == nil,
                                    identifier: "lio.stay.star.any"
                                ) { hotelSelection.filter.minimumStar = nil }
                                ForEach([3, 4, 5], id: \.self) { star in
                                    LioFilterChip(
                                        title: starTitle(star),
                                        selected: hotelSelection.filter.minimumStar == star,
                                        identifier: "lio.stay.star.\(star)"
                                    ) { hotelSelection.filter.minimumStar = star }
                                }
                            }
                        }
                    } else {
                        Text(LioPicksCopy.noStarInformation(language))
                            .font(.footnote)
                            .foregroundStyle(LioTheme.inkSecondary)
                    }
                }
            case .sort:
                HStack(spacing: LioTheme.Spacing.xs) {
                    LioFilterChip(title: smart, selected: !hotelSelection.byName, identifier: "lio.stay.sort.smart") {
                        hotelSelection.byName = false
                        hotelSelection.panel = nil
                    }
                    LioFilterChip(title: name, selected: hotelSelection.byName, identifier: "lio.stay.sort.name") {
                        hotelSelection.byName = true
                        hotelSelection.panel = nil
                    }
                }
            case .filters:
                VStack(alignment: .leading, spacing: LioTheme.Spacing.xs) {
                    TextField(LioPicksCopy.hotelNamePlaceholder(language), text: $hotelSelection.keyword)
                        .textFieldStyle(.roundedBorder)
                        .accessibilityIdentifier("lio.stay.name")
                    Toggle(picksLabel, isOn: $hotelSelection.recommendedOnly)
                        .accessibilityIdentifier("lio.stay.picks")
                    resetButton
                }
            }
        }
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
            sceneFilterStrip(for: resolvedCatalog)
        }

        let baseItems = resolvedCatalog.items(
            category: category,
            city: selectedCity,
            sort: sort,
            language: language,
            asOf: checkDate,
            personalMatches: personalMatches
        )
        let shown = baseItems.filter { item in
            if let selectedKind, item.place.kind?.lowercased() != selectedKind.lowercased() {
                return false
            }
            if category == .sights && !durationFilter.matches(visitMinutes: item.place.visitMinutes) {
                return false
            }
            return true
        }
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

    private func sceneFilterStrip(for resolvedCatalog: LioPicksCatalog) -> some View {
        let kinds = resolvedCatalog.kindOptions(for: category, city: selectedCity)
        let showDuration = category == .sights && resolvedCatalog.offersVisitDuration(for: .sights, city: selectedCity)

        return ScrollView(.horizontal, showsIndicators: false) {
            HStack(spacing: LioTheme.Spacing.xs) {
                if kinds.count > 1 {
                    Menu {
                        Button(LioPicksCopy.allTypes(language)) { selectedKind = nil }
                        ForEach(kinds, id: \.self) { kind in
                            Button(LioPicksCopy.kindLabel(kind, language)) { selectedKind = kind }
                        }
                    } label: {
                        filterPillLabel(
                            title: selectedKind.map { LioPicksCopy.kindLabel($0, language) }
                                ?? (category == .food ? LioPicksCopy.cuisineLabel(language) : LioPicksCopy.typeLabel(language)),
                            active: selectedKind != nil
                        )
                    }
                    .accessibilityIdentifier("lio.picks.filters.kind")
                }

                if showDuration {
                    Menu {
                        ForEach(LioPicksNavigation.DurationFilter.allCases) { option in
                            Button(option.title(language)) { durationFilter = option }
                        }
                    } label: {
                        filterPillLabel(
                            title: durationFilter == .any
                                ? LioPicksCopy.durationLabel(language)
                                : durationFilter.title(language),
                            active: durationFilter != .any
                        )
                    }
                    .accessibilityIdentifier("lio.picks.filters.duration")
                }

                Menu {
                    ForEach(LioPicksSort.allCases, id: \.rawValue) { option in
                        Button(option.title(language)) { sort = option }
                    }
                } label: {
                    filterPillLabel(title: sort.title(language), active: sort != .smart)
                }
                .accessibilityIdentifier("lio.picks.filters.sort")
            }
        }
    }

    private func filterPillLabel(title: String, active: Bool) -> some View {
        HStack(spacing: 4) {
            Text(title)
                .font(.subheadline.weight(.medium))
                .foregroundStyle(active ? LioGlassPalette.selected : LioTheme.ink)
            Image(systemName: "chevron.down")
                .font(.caption2.weight(.semibold))
                .foregroundStyle(LioTheme.inkSecondary)
                .accessibilityHidden(true)
        }
        .padding(.horizontal, 12)
        .frame(minHeight: 36)
        .background(
            active ? LioGlassPalette.tint : LioTheme.surface,
            in: Capsule()
        )
        .overlay {
            Capsule()
                .stroke(active ? LioGlassPalette.ink.opacity(0.45) : LioTheme.hairline, lineWidth: LioTheme.outlineWidth)
        }
        .frame(minHeight: 44)
        .contentShape(Capsule())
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

            let alternatives = Array(items.dropFirst())
            if !alternatives.isEmpty {
                VStack(alignment: .leading, spacing: LioTheme.Spacing.xs) {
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

    private func starTitle(_ star: Int) -> String {
        LioPicksCopy.starAndUp(star, language)
    }

    private var resetButton: some View {
        Button(LioPicksCopy.changeFilters(language)) {
            selectedCity = nil
            selectedKind = nil
            durationFilter = .any
            sort = .smart
            hotelSelection = LioStaySelection()
        }
        .buttonStyle(LioSecondaryButtonStyle())
        .accessibilityIdentifier("lio.picks.reset")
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
