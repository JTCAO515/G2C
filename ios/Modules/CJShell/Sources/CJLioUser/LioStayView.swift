#if os(iOS)
import SwiftUI

private struct LioAddPlaceToTripKey: EnvironmentKey {
    static let defaultValue: (@MainActor (LioPlace) -> Bool)? = nil
}

extension EnvironmentValues {
    /// The host saves to the local canvas (#2004, #2005). Without a callback the button is hidden.
    var lioAddPlaceToTrip: (@MainActor (LioPlace) -> Bool)? {
        get { self[LioAddPlaceToTripKey.self] }
        set { self[LioAddPlaceToTripKey.self] = newValue }
    }
}

/// Keep feedback beside its action, including when the place page is presented in a sheet.
struct LioWishlistButton: View {
    let language: LioLanguage
    let identifier: String
    var primary = false
    let save: @MainActor () -> LioWishlistReceipt
    @State private var receipt: LioWishlistReceipt?
    @Environment(LioRouter.self) private var router: LioRouter?
    @Environment(\.dismiss) private var dismiss

    var body: some View {
        VStack(alignment: primary ? .center : .leading, spacing: 4) {
            if primary {
                button.buttonStyle(LioPrimaryButtonStyle())
            } else {
                button.buttonStyle(LioSecondaryButtonStyle(fullWidth: false))
            }
            if let receipt {
                let failed = receipt == .failed
                Label(receipt.text(language), systemImage: failed ? "exclamationmark.circle" : "checkmark.circle.fill")
                    .font(.footnote)
                    .foregroundStyle(failed ? LioTheme.danger : LioTheme.ink)
                    .accessibilityIdentifier(failed ? "lio.place.add.failed" : "lio.place.added")
                if !failed, let router {
                    Button {
                        router.openTripsWishlist()
                        dismiss()
                    } label: {
                        Label(LioWishlistCopy.viewInWantToGo(language), systemImage: "heart")
                            .font(.footnote.weight(.semibold))
                            .foregroundStyle(LioTheme.vermilion)
                            .frame(minHeight: 36)
                    }
                    .buttonStyle(.plain)
                    .accessibilityIdentifier("lio.place.view-wishlist")
                }
            }
        }
    }

    private var button: some View {
        Button {
            let result = save()
            receipt = result
            AccessibilityNotification.Announcement(result.text(language)).post()
        } label: {
            Label(LioPlaceCopy.addToTrip.text(language), systemImage: primary ? "plus.circle.fill" : "plus.circle")
        }
        .accessibilityIdentifier(identifier)
    }
}

/// A banner for places that come from the development pack: unreviewed candidates, only ever in Debug builds.
struct LioDevelopmentDataBanner: View {
    let language: LioLanguage

    var body: some View {
        Label(language.text("Development data, not reviewed", "开发数据，未经人审"), systemImage: "wrench.and.screwdriver")
            .font(.footnote.weight(.semibold))
            .foregroundStyle(LioTheme.inkSecondary)
            .padding(LioTheme.Spacing.sm)
            .frame(maxWidth: .infinity, alignment: .leading)
            .background(LioTheme.surfaceSunken, in: RoundedRectangle(cornerRadius: LioTheme.Radius.small))
            .accessibilityIdentifier("lio.places.development-banner")
    }
}

/// A filter chip. R1 §2 (#2777): a selected chip is the `wash` capsule with a vermilion outline, not a solid vermilion
/// fill — vermilion fill is kept for the seal and the one primary action, and a row of all-selected chips stayed a row
/// of red blocks. The rest sit on the surface with a hairline.
struct LioFilterChip: View {
    let title: String
    let selected: Bool
    let identifier: String
    let action: () -> Void

    @Environment(\.colorScheme) private var colorScheme

    var body: some View {
        Button(action: action) {
            Text(title)
                .font(.subheadline.weight(.semibold))
                .foregroundStyle(LioTheme.ink)
                .padding(.horizontal, 14)
                .frame(minHeight: 36)
                .background(selected ? LioTheme.wash(colorScheme) : LioTheme.surface, in: Capsule())
                .overlay {
                    Capsule().stroke(selected ? LioTheme.vermilion : LioTheme.hairline, lineWidth: LioTheme.outlineWidth)
                }
        }
        .buttonStyle(.plain)
        .frame(minHeight: 44)
        .accessibilityAddTraits(selected ? .isSelected : [])
        .accessibilityIdentifier(identifier)
    }
}

/// Stay (#2004): only the hotels we have collected for foreign travellers, by price and star rating. No web-wide
/// search: what is not in the library is not here. A hotel opens its place page, and "Save to wishlist" goes through the
/// host's `lioAddPlaceToTrip`.
struct LioStayView: View {
    let language: LioLanguage
    var catalog: LioPlaceCatalog = .current

    @Environment(\.colorScheme) private var colorScheme

    var body: some View {
        ScrollView {
            LioStayBrowseContent(language: language, catalog: catalog)
                .padding(LioTheme.Spacing.md)
                .frame(maxWidth: .infinity, alignment: .leading)
        }
        .lioPageCanvas()
        .foregroundStyle(LioTheme.ink)
        .tint(LioTheme.vermilion)
        .navigationTitle(language.text("Stay", "住"))
        .navigationBarTitleDisplayMode(.inline)
        .lioNavigationBarBackground()
        .toolbarColorScheme(colorScheme, for: .navigationBar)
    }
}

/// Reusable hotel browsing content with 4 filter drawers, #3455 hot-update intros/ordering,
/// and optional Lio's Picks overlay badges.
struct LioStayBrowseContent: View {
    let language: LioLanguage
    var catalog: LioPlaceCatalog = .current
    var overlay: LioPicksOverlay? = nil
    var asOf: Date = .now
    var forcesDrawers = false
    var personalMatches: [String: LioPersonalMatch] = [:]
    var selectedCity: Binding<String?>? = nil

    @Environment(\.lioAddPlaceToTrip) private var addToTrip
    @Environment(LioAppContent.self) private var appContent: LioAppContent?
    @State private var selection: LioStaySelection
    @State private var opened: LioPlaceCatalog.Entry?

    init(
        language: LioLanguage,
        catalog: LioPlaceCatalog = .current,
        overlay: LioPicksOverlay? = nil,
        asOf: Date = .now,
        forcesDrawers: Bool = false,
        personalMatches: [String: LioPersonalMatch] = [:],
        selectedCity: Binding<String?>? = nil
    ) {
        self.language = language
        self.catalog = catalog
        self.overlay = overlay
        self.asOf = asOf
        self.forcesDrawers = forcesDrawers
        self.personalMatches = personalMatches
        self.selectedCity = selectedCity
        var initial = LioStaySelection()
        initial.filter.city = selectedCity?.wrappedValue
        _selection = State(initialValue: initial)
    }

    /// Drawers, seal and dates are one default-off switch in Stay; Picks `.hotels` forces the 4 drawers on.
    private var drawers: Bool { forcesDrawers || LioPlaceToolsFeature.drawersInBuild }

    private var results: [LioPlaceCatalog.Entry] {
        guard let overlay else {
            return selection.results(in: catalog, language: language, content: appContent)
        }
        var baseSelection = selection
        baseSelection.recommendedOnly = false
        let matches = baseSelection.results(in: catalog, language: language, content: appContent)
        guard selection.recommendedOnly else { return matches }
        return matches.filter { entry in
            !entry.isDevelopment && overlay.entry(for: entry.id)?.editorialRecommended == true
        }
    }

    private func pickItem(for entry: LioPlaceCatalog.Entry) -> LioPickItem? {
        guard let overlay else { return nil }
        return LioPickItem(
            entry: entry,
            overlayEntry: overlay.entry(for: entry.id),
            personalMatch: personalMatches[entry.id]
        )
    }

    var body: some View {
        VStack(alignment: .leading, spacing: LioTheme.Spacing.md) { content }
            .onChange(of: selectedCity?.wrappedValue) { _, newValue in
                if selection.filter.city != newValue {
                    selection.filter.city = newValue
                }
            }
            .sheet(item: $opened) { entry in
                NavigationStack {
                    LioPlacePage(placeID: entry.id, language: language, repository: catalog.repository,
                                 onAddToTrip: placePageAction, showsStayDates: LioPlaceToolsFeature.drawersInBuild)
                }
            }
    }

    @ViewBuilder private var content: some View {
        if catalog.isDevelopment { LioDevelopmentDataBanner(language: language) }
        if catalog.hotels.isEmpty {
            empty(libraryEmptyText, id: "lio.stay.library-empty")
        } else {
            filters
            resultList
        }
    }

    private var libraryEmptyText: String {
        language.text("We’re still collecting hotels for foreign travellers. Nothing to show yet.",
                      "适合外国游客的酒店还在收录中，暂时没有可看的。")
    }

    @ViewBuilder private var resultList: some View {
        let shown = results
        if shown.isEmpty {
            let title = language.text("No hotels match your filters.", "没找到符合条件的酒店。")
            if LioStateKind.redesignEnabled {
                LioStateView(kind: .empty, title: title, identifier: "lio.stay.empty", action: changeFilters)
            } else {
                VStack(spacing: LioTheme.Spacing.sm) {
                    empty(title, id: "lio.stay.empty")
                    changeFilters()
                }
            }
        } else {
            ForEach(shown) { entry in card(entry) }
        }
    }

    private var placePageAction: (@MainActor (LioPlace) -> LioWishlistReceipt)? {
        guard let add = addToTrip else { return nil }
        return { place in LioWishlistReceipt(toolSucceeded: add(place)) }
    }

    // MARK: Filters

    @ViewBuilder private var filters: some View {
        if drawers {
            drawerFilters
        } else {
            VStack(alignment: .leading, spacing: 4) {
                cityChips
                priceChips
                if LioStayFilter.offersStars(in: catalog) { starChips }
            }
        }
    }

    private var availableCities: [LioStayFilter.City] {
        guard let overlay else { return LioStayFilter.cities }
        return LioPicksCatalog(base: catalog, overlay: overlay).cities(for: .hotels)
    }

    private var drawerFilters: some View {
        let city = availableCities.first { $0.id == selection.filter.city }
        let all = language.text("All", "不限")
        let budget = [selection.filter.band?.title(language), selection.filter.minimumStar.map(starTitle)]
            .compactMap { $0 }.joined(separator: " · ")
        let smart = language.text("Smart sort", "智能排序")
        let name = language.text("Name", "名称")
        let picks = overlay == nil ? language.text("Lio picks", "Lio 推荐") : language.text("Lio Recommended", "Lio 推荐")
        let extra = [selection.recommendedOnly ? picks : "", selection.searchTerm].filter { !$0.isEmpty }.joined(separator: " · ")
        return LioPlaceDrawers(prefix: "lio.stay.filters", options: [
            (.city, "city", language.text("City", "城市"), city.map { language.text($0.en, $0.zh) } ?? all),
            (.budget, "budget", language.text("Price & stars", "价格与星级"), budget.isEmpty ? all : budget),
            (.sort, "sort", language.text("Sort", "排序"), selection.byName ? name : smart),
            (.filters, "more", language.text("Filters", "筛选"), extra.isEmpty ? all : extra)
        ], open: $selection.panel) { choice in
            switch choice {
            case .city: cityChips
            case .budget:
                Text(language.text("Guide ranges only", "仅供参考的价位区间")).font(.footnote)
                priceChips
                if LioStayFilter.offersStars(in: catalog) { starChips }
                else { Text(language.text("No star information yet", "暂无星级信息")).font(.footnote) }
            case .sort:
                LioFilterChip(title: smart, selected: !selection.byName, identifier: "lio.stay.sort.smart") {
                    selection.byName = false
                    selection.panel = nil
                }
                LioFilterChip(title: name, selected: selection.byName, identifier: "lio.stay.sort.name") {
                    selection.byName = true
                    selection.panel = nil
                }
            case .filters:
                TextField(language.text("Hotel name", "酒店名称"), text: $selection.keyword)
                    .textFieldStyle(.roundedBorder)
                    .accessibilityIdentifier("lio.stay.name")
                Toggle(picks, isOn: $selection.recommendedOnly)
                    .accessibilityIdentifier("lio.stay.picks")
                if !results.isEmpty { changeFilters() }
            }
        }
    }

    private var cityChips: some View {
        let cities: [LioStayFilter.City] = availableCities
        return ScrollView(.horizontal, showsIndicators: false) {
            HStack(spacing: LioTheme.Spacing.xs) {
                LioFilterChip(title: language.text("All cities", "全部城市"), selected: selection.filter.city == nil,
                              identifier: "lio.stay.city.all") {
                    selection.selectCity(nil)
                    selectedCity?.wrappedValue = nil
                }
                ForEach(cities) { city in
                    LioFilterChip(title: language.text(city.en, city.zh), selected: selection.filter.city == city.id,
                                  identifier: "lio.stay.city." + city.id) {
                        selection.selectCity(city.id)
                        selectedCity?.wrappedValue = city.id
                    }
                }
            }
        }
        .accessibilityIdentifier(drawers ? "lio.stay.city.options" : "lio.stay.filters.city")
    }

    private var priceChips: some View {
        let bands: [LioPlaceCatalog.PriceBand] = LioPlaceCatalog.PriceBand.allCases
        return ScrollView(.horizontal, showsIndicators: false) {
            HStack(spacing: LioTheme.Spacing.xs) {
                LioFilterChip(title: language.text("Any price", "不限价位"), selected: selection.filter.band == nil,
                              identifier: "lio.stay.band.any") { selection.filter.band = nil }
                ForEach(bands, id: \.rawValue) { band in
                    LioFilterChip(title: band.title(language), selected: selection.filter.band == band,
                                  identifier: "lio.stay.band." + band.rawValue) { selection.filter.band = band }
                }
            }
        }
        .accessibilityIdentifier("lio.stay.filters.price")
    }

    private var starChips: some View {
        let stars: [Int] = [3, 4, 5]
        return ScrollView(.horizontal, showsIndicators: false) {
            HStack(spacing: LioTheme.Spacing.xs) {
                LioFilterChip(title: language.text("Any rating", "不限星级"), selected: selection.filter.minimumStar == nil,
                              identifier: "lio.stay.star.any") { selection.filter.minimumStar = nil }
                ForEach(stars, id: \.self) { star in
                    LioFilterChip(title: starTitle(star), selected: selection.filter.minimumStar == star,
                                  identifier: "lio.stay.star.\(star)") { selection.filter.minimumStar = star }
                }
            }
        }
        .accessibilityIdentifier("lio.stay.filters.star")
    }

    private func starTitle(_ star: Int) -> String {
        language == .english ? "\(star)★ and up" : "\(star) 星及以上"
    }

    private func changeFilters() -> some View {
        Button(language.text("Change filters", "调整筛选")) {
            selection = LioStaySelection()
            selectedCity?.wrappedValue = nil
        }
            .buttonStyle(LioSecondaryButtonStyle())
            .accessibilityIdentifier("lio.stay.reset")
    }

    private func empty(_ text: String, id: String) -> some View {
        Text(text)
            .foregroundStyle(LioTheme.inkSecondary)
            .multilineTextAlignment(.center)
            .frame(maxWidth: .infinity, minHeight: 80)
            .accessibilityIdentifier(id)
            .lioStateNotice(.empty, title: text, identifier: id)
    }

    // MARK: Cards

    private func card(_ entry: LioPlaceCatalog.Entry) -> some View {
        let place = entry.place
        let pick = pickItem(for: entry)
        return VStack(alignment: .leading, spacing: LioTheme.Spacing.xs) {
            Button { opened = entry } label: {
                VStack(alignment: .leading, spacing: 4) {
                    if drawers && entry.isDevelopment {
                        Text(LioPlaceCopy.devData.text(language))
                            .font(.caption.weight(.semibold)).foregroundStyle(LioTheme.inkSecondary)
                    } else if let pick {
                        LioPicksBadgeRow(item: pick, language: language, asOf: asOf)
                    } else if drawers && selection.recommended(entry) {
                        Image("LioRecommendedSeal", bundle: .module)
                            .resizable().scaledToFit().frame(width: 64, height: 64)
                            .accessibilityLabel(language.text("Lio Recommended", "Lio 推荐"))
                            .accessibilityIdentifier("lio.stay.recommended")
                    }
                    Text(place.name(language)).font(.headline).multilineTextAlignment(.leading)
                    if let other = place.secondaryName(language) {
                        Text(other).font(.subheadline).foregroundStyle(LioTheme.inkSecondary).multilineTextAlignment(.leading)
                    }
                    if let line = facts(entry) {
                        Text(line).font(.subheadline.weight(.semibold)).foregroundStyle(LioTheme.jade)
                    }
                    let update = entry.isDevelopment ? nil : appContent?.intro(for: place)
                    if let intro = update?.text(language) ?? place.introShort(language) {
                        Text(verbatim: intro).font(.subheadline).foregroundStyle(LioTheme.inkSecondary)
                            .multilineTextAlignment(.leading).fixedSize(horizontal: false, vertical: true)
                    }
                    if let update {
                        Text(verbatim: language.text("Source · ", "来源 · ") + update.source)
                            .font(.caption).foregroundStyle(LioTheme.inkSecondary)
                    }
                    if let pick {
                        LioPicksFactsSummary(item: pick, language: language, asOf: asOf)
                    }
                }
                .frame(maxWidth: .infinity, alignment: .leading)
                .contentShape(Rectangle())
            }
            .buttonStyle(.plain)
            .accessibilityIdentifier("lio.stay.open." + entry.id)
            if let placePageAction {
                LioWishlistButton(language: language, identifier: "lio.stay.add." + entry.id) {
                    placePageAction(place)
                }
            }
        }
        .padding(LioTheme.Spacing.md)
        .frame(maxWidth: .infinity, alignment: .leading)
        .lioCard(RoundedRectangle(cornerRadius: LioTheme.Radius.card))
    }

    /// Catalog ranges are independent of the dates in the sheet.
    private func facts(_ entry: LioPlaceCatalog.Entry) -> String? {
        var parts: [String] = []
        if let star = entry.extras.star {
            parts.append(drawers ? language.text("Star rating: \(star)", "酒店星级 \(star) 星")
                                 : String(repeating: "★", count: star))
        }
        if let band = entry.extras.priceBand {
            parts.append(drawers ? language.text("Guide: ", "参考价位 ") + band.title(language)
                                 : band.title(language) + language.text(" a night", " / 晚"))
        }
        return parts.isEmpty ? nil : parts.joined(separator: " · ")
    }
}
#endif
