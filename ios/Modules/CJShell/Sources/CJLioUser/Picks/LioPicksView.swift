#if os(iOS)
import SwiftUI

/// Lio's Picks (`For you / Hotels / Food / Sights`):
/// - Reuses `LioStayBrowseContent` for `.hotels` (4 filter drawers + #3455 hot-update intros & smart sort).
/// - Displays the three trust badges strictly separately (`Lio Recommended`, `Verified by Lio`, `Best match for you`).
/// - Automatically hides `Verified by Lio` when missing or expired, and never fabricates star ratings.
struct LioPicksView: View {
    let language: LioLanguage
    let initialCategory: LioPicksCategory
    let initialCity: String?
    let catalog: LioPicksCatalog
    var asOf: Date? = nil
    var personalMatches: [String: LioPersonalMatch] = [:]
    var overlayStore: LioPicksOverlayStore? = nil

    @Environment(\.lioAddPlaceToTrip) private var addToTrip
    @Environment(\.colorScheme) private var colorScheme
    @Environment(LioPicksOverlayStore.self) private var environmentOverlayStore: LioPicksOverlayStore?
    @State private var category: LioPicksCategory
    @State private var selectedCity: String?
    @State private var sort: LioPicksSort = .smart
    @State private var opened: LioPlaceCatalog.Entry?

    init(
        language: LioLanguage,
        initialCategory: LioPicksCategory = .forYou,
        initialCity: String? = nil,
        catalog: LioPicksCatalog = .current,
        asOf: Date? = nil,
        personalMatches: [String: LioPersonalMatch] = [:],
        overlayStore: LioPicksOverlayStore? = nil
    ) {
        self.language = language
        self.initialCategory = initialCategory
        self.initialCity = initialCity
        self.catalog = catalog
        self.asOf = asOf
        self.personalMatches = personalMatches
        self.overlayStore = overlayStore
        _category = State(initialValue: initialCategory)
        let normalized = initialCity?.trimmingCharacters(in: .whitespacesAndNewlines).lowercased()
        _selectedCity = State(initialValue: (normalized?.isEmpty == false) ? normalized : nil)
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

    var body: some View {
        ScrollView {
            VStack(alignment: .leading, spacing: LioTheme.Spacing.md) {
                categoryBar
                categoryContent
            }
            .padding(LioTheme.Spacing.md)
            .frame(maxWidth: .infinity, alignment: .leading)
        }
        .lioPageCanvas()
        .foregroundStyle(LioTheme.ink)
        .tint(LioTheme.vermilion)
        .navigationTitle(language.text("Lio’s Picks", "Lio 精选"))
        .navigationBarTitleDisplayMode(.inline)
        .lioNavigationBarBackground()
        .toolbarColorScheme(colorScheme, for: .navigationBar)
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

    private var categoryBar: some View {
        ScrollView(.horizontal, showsIndicators: false) {
            HStack(spacing: LioTheme.Spacing.xs) {
                ForEach(LioPicksCategory.allCases) { item in
                    LioFilterChip(
                        title: item.title(language),
                        selected: category == item,
                        identifier: "lio.picks.category." + item.rawValue
                    ) {
                        category = item
                    }
                }
            }
        }
        .accessibilityIdentifier("lio.picks.categories")
    }

    @ViewBuilder private var categoryContent: some View {
        let checkDate = effectiveDate
        let resolvedCatalog = catalog.resolved(using: activeOverlayStore, asOf: checkDate)
        if category == .hotels {
            LioStayBrowseContent(
                language: language,
                catalog: resolvedCatalog.base,
                overlay: resolvedCatalog.overlay,
                asOf: checkDate,
                forcesDrawers: true,
                personalMatches: personalMatches,
                selectedCity: $selectedCity
            )
        } else {
            generalContent(resolvedCatalog: resolvedCatalog, checkDate: checkDate)
        }
    }

    @ViewBuilder private func generalContent(resolvedCatalog: LioPicksCatalog, checkDate: Date) -> some View {
        if resolvedCatalog.base.isDevelopment {
            LioDevelopmentDataBanner(language: language)
        }
        cityChips(for: resolvedCatalog)
        sortChips
        let shown = resolvedCatalog.items(
            category: category,
            city: selectedCity,
            sort: sort,
            language: language,
            asOf: checkDate,
            personalMatches: personalMatches
        )
        if shown.isEmpty {
            let title = language.text("No picks match your filters yet.", "暂无符合条件的精选地点。")
            if LioStateKind.redesignEnabled {
                LioStateView(kind: .empty, title: title, identifier: "lio.picks.empty") {
                    resetButton
                }
            } else {
                VStack(spacing: LioTheme.Spacing.sm) {
                    Text(title)
                        .foregroundStyle(LioTheme.inkSecondary)
                        .multilineTextAlignment(.center)
                        .frame(maxWidth: .infinity, minHeight: 80)
                        .accessibilityIdentifier("lio.picks.empty")
                    resetButton
                }
            }
        } else {
            ForEach(shown) { item in
                LioPickCard(
                    item: item,
                    language: language,
                    asOf: checkDate,
                    onOpen: { opened = item.entry },
                    onAddToTrip: placePageAction.map { action in
                        { @MainActor in action(item.place) }
                    }
                )
            }
        }
    }

    private func cityChips(for resolvedCatalog: LioPicksCatalog) -> some View {
        let cities = resolvedCatalog.cities(for: category)
        return ScrollView(.horizontal, showsIndicators: false) {
            HStack(spacing: LioTheme.Spacing.xs) {
                LioFilterChip(
                    title: language.text("All cities", "全部城市"),
                    selected: selectedCity == nil,
                    identifier: "lio.picks.city.all"
                ) {
                    selectedCity = nil
                }
                ForEach(cities) { city in
                    LioFilterChip(
                        title: language.text(city.en, city.zh),
                        selected: selectedCity == city.id,
                        identifier: "lio.picks.city." + city.id
                    ) {
                        selectedCity = city.id
                    }
                }
            }
        }
        .accessibilityIdentifier("lio.picks.filters.city")
    }

    private var sortChips: some View {
        HStack(spacing: LioTheme.Spacing.xs) {
            ForEach(LioPicksSort.allCases, id: \.rawValue) { option in
                LioFilterChip(
                    title: option.title(language),
                    selected: sort == option,
                    identifier: "lio.picks.sort." + option.rawValue
                ) {
                    sort = option
                }
            }
        }
        .accessibilityIdentifier("lio.picks.filters.sort")
    }

    private var resetButton: some View {
        Button(language.text("Change filters", "调整筛选")) {
            selectedCity = nil
            sort = .smart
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

private struct LioPickCard: View {
    let item: LioPickItem
    let language: LioLanguage
    let asOf: Date
    let onOpen: () -> Void
    let onAddToTrip: (@MainActor () -> LioWishlistReceipt)?

    var body: some View {
        let place = item.place
        return VStack(alignment: .leading, spacing: LioTheme.Spacing.xs) {
            Button(action: onOpen) {
                VStack(alignment: .leading, spacing: 4) {
                    if item.entry.isDevelopment {
                        Text(LioPlaceCopy.devData.text(language))
                            .font(.caption.weight(.semibold))
                            .foregroundStyle(LioTheme.inkSecondary)
                    }
                    LioPicksBadgeRow(item: item, language: language, asOf: asOf)
                    Text(place.name(language))
                        .font(.headline)
                        .multilineTextAlignment(.leading)
                    if let other = place.secondaryName(language) {
                        Text(other)
                            .font(.subheadline)
                            .foregroundStyle(LioTheme.inkSecondary)
                            .multilineTextAlignment(.leading)
                    }
                    Text(LioPlacePresentation(place, language: language, developmentData: item.entry.isDevelopment).kindLabel)
                        .font(.subheadline.weight(.semibold))
                        .foregroundStyle(LioTheme.jade)
                    if let intro = place.introShort(language) {
                        Text(verbatim: intro)
                            .font(.subheadline)
                            .foregroundStyle(LioTheme.inkSecondary)
                            .multilineTextAlignment(.leading)
                            .fixedSize(horizontal: false, vertical: true)
                    }
                    LioPicksFactsSummary(item: item, language: language, asOf: asOf)
                }
                .frame(maxWidth: .infinity, alignment: .leading)
                .contentShape(Rectangle())
            }
            .buttonStyle(.plain)
            .accessibilityIdentifier("lio.picks.open." + item.id)

            if let onAddToTrip {
                LioWishlistButton(language: language, identifier: "lio.picks.add." + item.id, save: onAddToTrip)
            }
        }
        .padding(LioTheme.Spacing.md)
        .frame(maxWidth: .infinity, alignment: .leading)
        .lioCard(RoundedRectangle(cornerRadius: LioTheme.Radius.card))
    }
}
#endif
