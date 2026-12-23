#if os(iOS)
import CJRunClient
import SwiftUI

/// Metro maps (#1421, #1450): choose a city and its interactive line map opens straight away. No ticket or
/// security steps (JT 2026-11-25): tickets cannot be bought from here, and riders tap a bank card or use
/// the transit code in Alipay or the operator's app at the gate.
struct LioMetroGuideView: View {
    let language: LioLanguage
    var defaultCity: String? = nil
    @State private var finding = false
    @State private var found: LioMetroCity?
    @Environment(\.colorScheme) private var colorScheme
    @Environment(\.dynamicTypeSize) private var typeSize

    /// Two columns like the Tools page (JT 2026-11-25); one at accessibility text sizes.
    private var columns: Int { typeSize.isAccessibilitySize ? 1 : 2 }

    private var preferredCity: LioMetroCity? {
        LioBigTransportCityResolver.matchMetroCity(defaultCity)
    }

    /// The cities in rows, lifting the Toolkit-selected city first when present.
    private var rows: [[LioMetroCity]] {
        let cities: [LioMetroCity]
        if let preferredCity {
            cities = [preferredCity] + LioMetroCity.allCases.filter { $0.id != preferredCity.id }
        } else {
            cities = LioMetroCity.allCases
        }
        return stride(from: 0, to: cities.count, by: columns).map { Array(cities[$0..<min($0 + columns, cities.count)]) }
    }

    var body: some View {
        ScrollView {
            VStack(alignment: .leading, spacing: LioTheme.Spacing.sm) {
                // R1 (#2680): a section heading under the page title, not a second title (§3).
                Text(language.text("Choose a city", "选择城市"))
                    .lioTypeface(.section)
                    .foregroundStyle(LioTheme.ink)
                    .accessibilityAddTraits(.isHeader)
                // Cities only, no regions (JT 2026-11-25): the best-known first, then the rest by pinyin.
                Grid(horizontalSpacing: LioTheme.Spacing.sm, verticalSpacing: LioTheme.Spacing.sm) {
                    ForEach(rows, id: \.self) { row in
                        GridRow(alignment: .top) {
                            ForEach(row) { city in
                                NavigationLink {
                                    LioMetroMapScreen(language: language, city: city)
                                } label: {
                                    LioMetroCityCard(city: city, isSelected: city.id == preferredCity?.id)
                                }
                                .buttonStyle(.plain)
                                .accessibilityElement(children: .ignore)
                                .accessibilityLabel(city.cardLabel(language))
                                .accessibilityAddTraits(.isButton)
                                .accessibilityIdentifier(city.identifier)
                            }
                            if row.count < columns {
                                Color.clear.gridCellUnsizedAxes([.horizontal, .vertical])
                            }
                        }
                    }
                }
            }
            .padding(.horizontal, LioTheme.Spacing.md)
            .padding(.vertical, 18)
        }
        .lioPageCanvas()
        .modifier(LioMetroNavigationTitle(title: language.text("Metro Guide", "地铁指南"), colorScheme: colorScheme))
        .toolbar {
            ToolbarItem(placement: .topBarTrailing) {
                Button { finding = true } label: {
                    // Ink, not the inherited vermilion: search is not this page's main action (§2).
                    Label(language.text("Find a city", "查找城市"), systemImage: "magnifyingglass")
                        .foregroundStyle(LioTheme.ink)
                }
                .accessibilityIdentifier("lio.metro.city.find")
            }
        }
        .sheet(isPresented: $finding) {
            LioMetroCityFinder(language: language) { city in
                finding = false
                found = city
            }
        }
        .navigationDestination(item: $found) { city in
            LioMetroMapScreen(language: language, city: city)
        }
    }
}

/// Keep the two names together and give long names the full card width.
private struct LioMetroCityCard: View {
    @Environment(LioAppContent.self) private var content: LioAppContent?
    let city: LioMetroCity
    var isSelected = false

    var body: some View {
        VStack(alignment: .leading, spacing: LioTheme.Spacing.xxs) {
            HStack(alignment: .firstTextBaseline, spacing: 4) {
                Text(city.nameEN)
                    .lioTypeface(.cardTitle)
                    .foregroundStyle(LioTheme.ink)
                    .fixedSize(horizontal: false, vertical: true)
                if isSelected {
                    Image(systemName: "mappin.circle.fill")
                        .font(.caption)
                        .foregroundStyle(LioTheme.vermilion)
                        .accessibilityHidden(true)
                }
            }
            Text(city.nameZH)
                .lioTypeface(.hanziStop, text: city.nameZH)
                .foregroundStyle(LioTheme.inkSecondary)
                .fixedSize(horizontal: false, vertical: true)
            Spacer(minLength: 0)
            if LioRedesignFlags.current[.metroTiles], let tile = content?.snapshot(for: city.id)?.image ?? LioMetroTile.image(for: city.id) {
                // Never stretched: the whole picture stays inside the 62 pt slot.
                Image(decorative: tile, scale: 1)
                    .resizable()
                    .scaledToFit()
                    .frame(height: 62)
                    .frame(maxWidth: .infinity)
                    .accessibilityHidden(true)
            } else if let drawing = LioMetroLandmark.drawing(for: city.id) {
                LioMetroLandmark(drawing: drawing)
                    .frame(height: 62)
                    .accessibilityHidden(true)
            }
        }
        .multilineTextAlignment(.leading)
        .frame(maxWidth: .infinity, alignment: .topLeading)
        .padding(.horizontal, LioTheme.Spacing.sm)
        .padding(.vertical, LioTheme.Spacing.sm)
        .frame(maxHeight: .infinity, alignment: .top)
        .lioCard(RoundedRectangle(cornerRadius: LioTheme.Radius.card))
        .contentShape(RoundedRectangle(cornerRadius: LioTheme.Radius.card))
    }
}

/// Every metro city in list order, searchable by English or Chinese name or province.
private struct LioMetroCityFinder: View {
    let language: LioLanguage
    let onSelect: (LioMetroCity) -> Void
    @State private var text = ""
    @Environment(\.dismiss) private var dismiss

    var body: some View {
        NavigationStack {
            List(LioMetroCity.cities(matching: text)) { city in
                Button { onSelect(city) } label: {
                    HStack {
                        Text(city.name(in: language)).foregroundStyle(LioTheme.ink)
                        Spacer(minLength: 8)
                        Text(language == .english ? city.nameZH : city.provinceZH)
                            .foregroundStyle(LioTheme.inkSecondary)
                    }
                    .frame(minHeight: 44)
                    .contentShape(Rectangle())
                }
                .buttonStyle(.plain)
                .accessibilityIdentifier("lio.metro.find." + city.id)
            }
            .searchable(text: $text, placement: .navigationBarDrawer(displayMode: .always),
                        prompt: language.text("City or province", "城市或省份"))
            .navigationTitle(language.text("Find a city", "查找城市"))
            .navigationBarTitleDisplayMode(.inline)
            .toolbar {
                ToolbarItem(placement: .cancellationAction) { Button(language.text("Close", "关闭")) { dismiss() } }
            }
        }
    }
}

private struct LioMetroNavigationTitle: ViewModifier {
    let title: String
    let colorScheme: ColorScheme

    func body(content: Content) -> some View {
        content
            .navigationTitle(title)
            .navigationBarTitleDisplayMode(.inline)
            .lioNavigationBarBackground()
            .toolbarColorScheme(colorScheme, for: .navigationBar)
            .toolbar {
                ToolbarItem(placement: .principal) {
                    RunReadableText(text: title, style: .headline, color: LioTheme.ink)
                        .fixedSize()
                        .accessibilityAddTraits(.isHeader)
                }
            }
    }
}
#endif
