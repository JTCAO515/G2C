import SwiftUI

/// #2696: what a roadbook library card shows with `RDTripHome` on.
enum LioRoadbookLibraryCardCopy {
    /// The roadbook's own city, else a city of the metro guide named in its title ("北京五日", "Five days in
    /// Beijing"), so my trips get a city cover too. Nil when the title names none.
    static func city(of book: LioRoadbook) -> LioRoadbook.City? {
        if let city = book.city { return city }
        let title = book.itinerary.title
        let match = LioMetroCity.allCases.first { city in
            title.contains(city.nameZH) || title.range(of: city.nameEN, options: .caseInsensitive) != nil
        }
        return match.map { .init(nameZH: $0.nameZH, nameEN: $0.nameEN) }
    }

    /// The plan's title under the cover, unless the cover already says the same thing.
    static func title(of book: LioRoadbook, city: LioRoadbook.City?, language: LioLanguage) -> String? {
        let title = book.itinerary.title.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !title.isEmpty else { return nil }
        if let city, title == city.nameZH || title == city.nameEN || title == city.name(language) { return nil }
        return title
    }

    /// "5 天" / "5 days".
    static func days(of book: LioRoadbook, language: LioLanguage) -> String {
        let count = book.itinerary.days.count
        return language.text(count == 1 ? "1 day" : "\(count) days", "\(count) 天")
    }

    /// The dates on a line of their own, so the narrow card never wraps them mid-range.
    static func dates(of book: LioRoadbook, language: LioLanguage) -> String {
        book.dateRange(language) ?? language.text("Dates not set", "日期待定")
    }
}

#if os(iOS)
/// #2696: one library card, every card with a cover (the city's picture, or the roadbook badge when no city is
/// known) so the two columns line up; it fills the row's height.
struct LioRoadbookLibraryCard: View {
    let roadbook: LioRoadbook
    let language: LioLanguage
    let kept: Bool
    @Environment(\.dynamicTypeSize) private var typeSize

    private static let placeholderHeight: CGFloat = 120

    var body: some View {
        let shape = RoundedRectangle(cornerRadius: LioTheme.Radius.card)
        let city = LioRoadbookLibraryCardCopy.city(of: roadbook)
        VStack(alignment: .leading, spacing: 0) {
            if let city {
                LioRoadbookCover(city: city, language: language)
            } else if !typeSize.isAccessibilitySize {
                LioTheme.surfaceSunken
                    .frame(height: Self.placeholderHeight)
                    .overlay { LioGlyphBadge("游", symbol: "book.closed", size: .header) }
                    .accessibilityHidden(true)
            }
            details(city: city)
        }
        .frame(maxWidth: .infinity, maxHeight: .infinity, alignment: .topLeading)
        .clipShape(shape)
        .lioCard(shape)
        .contentShape(shape)
        .accessibilityElement(children: .combine)
    }

    private func details(city: LioRoadbook.City?) -> some View {
        VStack(alignment: .leading, spacing: LioTheme.Spacing.xxs) {
            Text(roadbook.source.title(language))
                .lioTypeface(.kicker)
                .foregroundStyle(LioTheme.inkSecondary)
            if let title = LioRoadbookLibraryCardCopy.title(of: roadbook, city: city, language: language) {
                Text(title)
                    .lioTypeface(.cardTitle, text: title)
                    .foregroundStyle(LioTheme.ink)
            }
            Text(LioRoadbookLibraryCardCopy.days(of: roadbook, language: language))
                .lioTypeface(.meta)
                .foregroundStyle(LioTheme.inkSecondary)
            Text(LioRoadbookLibraryCardCopy.dates(of: roadbook, language: language))
                .lioTypeface(.meta)
                .foregroundStyle(LioTheme.inkSecondary)
                .lineLimit(typeSize.isAccessibilitySize ? nil : 1)
                .minimumScaleFactor(0.85)
            if kept {
                Label(language.text("On this phone", "已离线保存"), systemImage: "checkmark.circle.fill")
                    .lioTypeface(.meta)
                    .fontWeight(.semibold)
                    .foregroundStyle(LioTheme.jade)
            }
        }
        .fixedSize(horizontal: false, vertical: true)
        .multilineTextAlignment(.leading)
        .frame(maxWidth: .infinity, alignment: .topLeading)
        .padding(LioTheme.Spacing.md)
    }
}

/// #2696: the library's cards two to a row, each row as tall as its tallest card; one a row at accessibility sizes.
struct LioRoadbookLibraryGrid<Card: View>: View {
    let books: [LioRoadbook]
    let columns: Int
    @ViewBuilder let card: (LioRoadbook) -> Card

    var body: some View {
        let rows = stride(from: 0, to: books.count, by: columns).map { Array(books[$0..<min($0 + columns, books.count)]) }
        VStack(spacing: LioTheme.Spacing.sm) {
            ForEach(rows, id: \.first?.id) { row in
                HStack(alignment: .top, spacing: LioTheme.Spacing.sm) {
                    ForEach(row) { book in card(book).frame(maxWidth: .infinity, maxHeight: .infinity) }
                    if row.count < columns {
                        ForEach(row.count..<columns, id: \.self) { _ in Color.clear.frame(maxWidth: .infinity, maxHeight: 0) }
                    }
                }
                .fixedSize(horizontal: false, vertical: true)
            }
        }
    }
}
#endif
