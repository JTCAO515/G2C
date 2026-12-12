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

    @Environment(\.lioAddPlaceToTrip) private var addToTrip
    @Environment(\.colorScheme) private var colorScheme
    @State private var filter = LioStayFilter()
    @State private var opened: LioPlaceCatalog.Entry?

    private var results: [LioPlaceCatalog.Entry] { filter.apply(to: catalog) }

    var body: some View {
        ScrollView {
            VStack(alignment: .leading, spacing: LioTheme.Spacing.md) { content }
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
        .sheet(item: $opened) { entry in
            NavigationStack {
                LioPlacePage(placeID: entry.id, language: language, repository: catalog.repository,
                             onAddToTrip: placePageAction)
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

    private var filters: some View {
        VStack(alignment: .leading, spacing: 4) {
            cityChips
            priceChips
            if LioStayFilter.offersStars(in: catalog) { starChips }
        }
    }

    private var cityChips: some View {
        let cities: [LioStayFilter.City] = LioStayFilter.cities
        return ScrollView(.horizontal, showsIndicators: false) {
            HStack(spacing: LioTheme.Spacing.xs) {
                LioFilterChip(title: language.text("All cities", "全部城市"), selected: filter.city == nil,
                              identifier: "lio.stay.city.all") { filter.city = nil }
                ForEach(cities) { city in
                    LioFilterChip(title: language.text(city.en, city.zh), selected: filter.city == city.id,
                                  identifier: "lio.stay.city." + city.id) { filter.city = city.id }
                }
            }
        }
        .accessibilityIdentifier("lio.stay.filters.city")
    }

    private var priceChips: some View {
        let bands: [LioPlaceCatalog.PriceBand] = LioPlaceCatalog.PriceBand.allCases
        return ScrollView(.horizontal, showsIndicators: false) {
            HStack(spacing: LioTheme.Spacing.xs) {
                LioFilterChip(title: language.text("Any price", "不限价位"), selected: filter.band == nil,
                              identifier: "lio.stay.band.any") { filter.band = nil }
                ForEach(bands, id: \.rawValue) { band in
                    LioFilterChip(title: band.title(language), selected: filter.band == band,
                                  identifier: "lio.stay.band." + band.rawValue) { filter.band = band }
                }
            }
        }
        .accessibilityIdentifier("lio.stay.filters.price")
    }

    private var starChips: some View {
        let stars: [Int] = [3, 4, 5]
        return ScrollView(.horizontal, showsIndicators: false) {
            HStack(spacing: LioTheme.Spacing.xs) {
                LioFilterChip(title: language.text("Any rating", "不限星级"), selected: filter.minimumStar == nil,
                              identifier: "lio.stay.star.any") { filter.minimumStar = nil }
                ForEach(stars, id: \.self) { star in
                    LioFilterChip(title: starTitle(star), selected: filter.minimumStar == star,
                                  identifier: "lio.stay.star.\(star)") { filter.minimumStar = star }
                }
            }
        }
        .accessibilityIdentifier("lio.stay.filters.star")
    }

    private func starTitle(_ star: Int) -> String {
        language == .english ? "\(star)★ and up" : "\(star) 星及以上"
    }

    private func changeFilters() -> some View {
        Button(language.text("Change filters", "调整筛选")) { filter = LioStayFilter() }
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
        return VStack(alignment: .leading, spacing: LioTheme.Spacing.xs) {
            Button { opened = entry } label: {
                VStack(alignment: .leading, spacing: 4) {
                    Text(place.name(language)).font(.headline).multilineTextAlignment(.leading)
                    if let other = place.secondaryName(language) {
                        Text(other).font(.subheadline).foregroundStyle(LioTheme.inkSecondary).multilineTextAlignment(.leading)
                    }
                    if let line = facts(entry) {
                        Text(line).font(.subheadline.weight(.semibold)).foregroundStyle(LioTheme.jade)
                    }
                    if let intro = place.introShort(language) {
                        Text(intro).font(.subheadline).foregroundStyle(LioTheme.inkSecondary)
                            .multilineTextAlignment(.leading).fixedSize(horizontal: false, vertical: true)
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

    /// "★★★★ · ¥1,000–2,000 a night", with whatever of the two the library has.
    private func facts(_ entry: LioPlaceCatalog.Entry) -> String? {
        var parts: [String] = []
        if let star = entry.extras.star { parts.append(String(repeating: "★", count: star)) }
        if let band = entry.extras.priceBand { parts.append(band.title(language) + language.text(" a night", " / 晚")) }
        return parts.isEmpty ? nil : parts.joined(separator: " · ")
    }
}
#endif
