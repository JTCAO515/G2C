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
        .navigationTitle(language.text("Lio’s Picks", "Lio 精选"))
        .navigationBarTitleDisplayMode(.inline)
        .toolbar {
            ToolbarItem(placement: .principal) {
                HStack(spacing: 6) {
                    LioHeadImage(size: 24)
                    Text(language.text("Lio’s Picks", "Lio 精选"))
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
                    Text(language.text("All cities", "全部城市"))
                    if selectedCity == nil { Image(systemName: "checkmark") }
                }
            }
            ForEach(cities) { city in
                Button {
                    selectedCity = city.id
                } label: {
                    HStack {
                        Text(language.text(city.en, city.zh))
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
                title: language.text(
                    "We’re still collecting hotels for foreign travellers. Nothing to show yet.",
                    "适合外国游客的酒店还在收录中，暂时没有可看的。"
                ),
                identifier: "lio.stay.library-empty"
            )
        } else {
            hotelDrawers(resolvedCatalog: resolvedCatalog)
            let shown = hotelItems(resolvedCatalog: resolvedCatalog, asOf: checkDate)
            if shown.isEmpty {
                emptyState(
                    title: language.text("No hotels match your filters.", "没找到符合条件的酒店。"),
                    identifier: "lio.picks.empty"
                )
            } else {
                picksList(items: shown, resolvedCatalog: resolvedCatalog, checkDate: checkDate, tripStops: tripStops)
            }
        }
    }

    private func hotelItems(resolvedCatalog: LioPicksCatalog, asOf checkDate: Date) -> [LioPickItem] {
        var baseSelection = hotelSelection
        baseSelection.recommendedOnly = false
        let matches = baseSelection.results(in: resolvedCatalog.base, language: language, content: appContent)
        let filtered: [LioPlaceCatalog.Entry]
        if hotelSelection.recommendedOnly {
            filtered = matches.filter { entry in
                !entry.isDevelopment && resolvedCatalog.overlay.entry(for: entry.id)?.editorialRecommended == true
            }
        } else {
            filtered = matches
        }
        let wrapped = filtered.map { entry in
            LioPickItem(
                entry: entry,
                overlayEntry: resolvedCatalog.overlay.entry(for: entry.id),
                personalMatch: personalMatches[entry.id]
            )
        }
        guard !hotelSelection.byName else { return wrapped }
        // Promote real editorial / currently verified hotels ahead of unverified entries while preserving smartOrder.
        return wrapped.enumerated().sorted { lhs, rhs in
            let left = (
                lhs.element.entry.isDevelopment ? 1 : 0,
                lhs.element.editorialRecommended ? 0 : 1,
                lhs.element.hasVerifiedBadge(asOf: checkDate) ? 0 : 1,
                lhs.offset
            )
            let right = (
                rhs.element.entry.isDevelopment ? 1 : 0,
                rhs.element.editorialRecommended ? 0 : 1,
                rhs.element.hasVerifiedBadge(asOf: checkDate) ? 0 : 1,
                rhs.offset
            )
            return left < right
        }.map(\.element)
    }

    private func hotelDrawers(resolvedCatalog: LioPicksCatalog) -> some View {
        let cities = resolvedCatalog.cities(for: .hotels)
        let city = cities.first { $0.id == hotelSelection.filter.city }
        let all = language.text("All", "不限")
        let budget = [hotelSelection.filter.band?.title(language), hotelSelection.filter.minimumStar.map(starTitle)]
            .compactMap { $0 }.joined(separator: " · ")
        let smart = language.text("Smart sort", "智能排序")
        let name = language.text("Name", "名称")
        let picksLabel = language.text("Lio Recommended", "Lio 推荐")
        let extra = [hotelSelection.recommendedOnly ? picksLabel : "", hotelSelection.searchTerm]
            .filter { !$0.isEmpty }.joined(separator: " · ")

        return LioPlaceDrawers(prefix: "lio.stay.filters", options: [
            (.city, "city", language.text("City", "城市"), city.map { language.text($0.en, $0.zh) } ?? all),
            (.budget, "budget", language.text("Price & stars", "价格与星级"), budget.isEmpty ? all : budget),
            (.sort, "sort", language.text("Sort", "排序"), hotelSelection.byName ? name : smart),
            (.filters, "more", language.text("Filters", "筛选"), extra.isEmpty ? all : extra),
        ], open: $hotelSelection.panel) { choice in
            switch choice {
            case .city:
                ScrollView(.horizontal, showsIndicators: false) {
                    HStack(spacing: LioTheme.Spacing.xs) {
                        LioFilterChip(
                            title: language.text("All cities", "全部城市"),
                            selected: hotelSelection.filter.city == nil,
                            identifier: "lio.stay.city.all"
                        ) {
                            hotelSelection.selectCity(nil)
                            selectedCity = nil
                        }
                        ForEach(cities) { item in
                            LioFilterChip(
                                title: language.text(item.en, item.zh),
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
                    Text(language.text("Guide ranges only", "仅供参考的价位区间"))
                        .font(.footnote)
                        .foregroundStyle(LioTheme.inkSecondary)
                    ScrollView(.horizontal, showsIndicators: false) {
                        HStack(spacing: LioTheme.Spacing.xs) {
                            LioFilterChip(
                                title: language.text("Any price", "不限价位"),
                                selected: hotelSelection.filter.band == nil,
                                identifier: "lio.stay.band.any"
                            ) { hotelSelection.filter.band = nil }
                            ForEach(LioPlaceCatalog.PriceBand.allCases, id: \.rawValue) { band in
                                LioFilterChip(
                                    title: band.title(language),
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
                                    title: language.text("Any rating", "不限星级"),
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
                        Text(language.text("No star information yet", "暂无星级信息"))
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
                    TextField(language.text("Hotel name", "酒店名称"), text: $hotelSelection.keyword)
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
                title: language.text("No picks match your filters yet.", "暂无符合条件的精选地点。"),
                identifier: "lio.picks.empty"
            )
        } else {
            picksList(items: shown, resolvedCatalog: resolvedCatalog, checkDate: checkDate, tripStops: tripStops)
        }
    }

    private var forYouHeading: String {
        if let city = selectedCity {
            let label = LioPicksNavigation.cityLabel(id: city, language)
            return language.text("Top picks in \(label)", "\(label) 精选推荐")
        }
        return language.text("Curated for you", "为你精选")
    }

    private func sceneFilterStrip(for resolvedCatalog: LioPicksCatalog) -> some View {
        let kinds = resolvedCatalog.kindOptions(for: category, city: selectedCity)
        let showDuration = category == .sights && resolvedCatalog.offersVisitDuration(for: .sights, city: selectedCity)

        return ScrollView(.horizontal, showsIndicators: false) {
            HStack(spacing: LioTheme.Spacing.xs) {
                if kinds.count > 1 {
                    Menu {
                        Button(language.text("All types", "全部类型")) { selectedKind = nil }
                        ForEach(kinds, id: \.self) { kind in
                            Button(LioPicksNavigation.kindLabel(kind, language)) { selectedKind = kind }
                        }
                    } label: {
                        filterPillLabel(
                            title: selectedKind.map { LioPicksNavigation.kindLabel($0, language) }
                                ?? (category == .food ? language.text("Cuisine", "菜系") : language.text("Type", "类型")),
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
                                ? language.text("Duration", "时长")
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
        if let hero = items.first {
            let heroIntro = hero.entry.isDevelopment ? nil : appContent?.intro(for: hero.place)?.text(language)
            let heroInTrip = LioPicksNavigation.isPlaceInCurrentTrip(hero.place, stops: tripStops)
            let heroModel = LioPicksCardModel.make(
                item: hero,
                category: category,
                language: language,
                asOf: checkDate,
                thumbnailResolver: thumbnailResolver,
                contentIntro: heroIntro,
                inCurrentTrip: heroInTrip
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
                        Text(language.text("More to explore", "更多推荐"))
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
                            inCurrentTrip: LioPicksNavigation.isPlaceInCurrentTrip(alt.place, stops: tripStops)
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
                router.open(route)
            } else {
                opened = model.item.entry
            }
        case .viewInToday:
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
        language == .english ? "\(star)★ and up" : "\(star) 星及以上"
    }

    private var resetButton: some View {
        Button(language.text("Change filters", "调整筛选")) {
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
                        text: language.text("Lio Recommended", "Lio 推荐"),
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
                        text: language.text(
                            "Verified by Lio · \(verifiedDay.description)",
                            "Lio 已核对 · \(verifiedDay.description)"
                        ),
                        systemImage: "checkmark.seal.fill",
                        tint: LioTheme.jade,
                        identifier: "lio.picks.badge.verified." + item.id
                    )
                }
                if let match {
                    badge(
                        text: language.text("Best match for you", "最适合你"),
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
                        Text(language.text(
                            "Verification expired — re-check pending",
                            "核对已过期，待复查"
                        ))
                        .font(.caption)
                        .foregroundStyle(LioTheme.inkSecondary)
                        .accessibilityIdentifier("lio.picks.expired." + item.id)
                    }
                } else {
                    Text(language.text(
                        "Details pending verification",
                        "信息待核对"
                    ))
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
            let pending = language.text("Not verified", "待核对")
            return Label("\(label) · \(pending)", systemImage: "questionmark.circle")
                .font(.caption)
                .foregroundStyle(LioTheme.inkSecondary)
        }
    }
}
#endif
