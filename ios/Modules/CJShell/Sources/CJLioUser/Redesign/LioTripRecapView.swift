#if os(iOS)
import SwiftUI

struct LioTripRecapView: View {
    let data: LioTripRecapData
    let language: LioLanguage

    @Environment(\.dismiss) private var dismiss
    @Environment(\.colorScheme) private var colorScheme
    @Environment(\.dynamicTypeSize) private var typeSize
    @State private var sharedImage: LioSharedImage?
    @State private var renderingFailed = false

    var body: some View {
        NavigationStack {
            if typeSize.isAccessibilitySize {
                ScrollView {
                    LazyVStack(spacing: 0) {
                        ForEach(data.pages) { page in
                            panel(page)
                                .padding(LioTheme.Spacing.lg)
                                .overlay(alignment: .bottom) { Divider() }
                        }
                    }
                }
                .background(LioTheme.paper)
                .modifier(navigation)
            } else {
                ScrollView {
                    LazyVStack(spacing: 0) {
                        ForEach(data.pages) { page in
                            panel(page)
                                .padding(LioTheme.Spacing.lg)
                                .containerRelativeFrame(.vertical)
                                .lioUnroll(index: 0, total: 1)
                        }
                    }
                    .scrollTargetLayout()
                }
                .scrollTargetBehavior(.paging)
                .background(LioTheme.paper)
                .modifier(navigation)
            }
        }
        .tint(LioTheme.vermilion)
        .sheet(item: $sharedImage) { LioShareSheet($0) }
        .alert(language.text("Couldn’t save the image.", "暂时无法生成长图。"), isPresented: $renderingFailed) {
            Button(language.text("OK", "好"), role: .cancel) {}
        }
    }

    private var navigation: LioRecapNavigation { .init(language: language, close: { dismiss() }) }

    private func panel(_ page: LioTripRecapData.Page) -> some View {
        LioTripRecapPanel(page: page, data: data, language: language, exported: false) {
            if page == .export {
                Button(action: save) { Text(language.text("Save long image", "保存长图")) }
                    .buttonStyle(LioPrimaryButtonStyle())
                    .accessibilityIdentifier("lio.trip-home.recap.save")
            }
        }
    }

    private func save() {
        let pages = data.pages.filter { $0 != .export }
        let height = LioTheme.Share.recapPanelHeight
        let imagePages = VStack(spacing: 0) {
            ForEach(pages) { page in
                LioTripRecapPanel(page: page, data: data, language: language, exported: true) { EmptyView() }
                    .padding(LioTheme.Share.inset)
                    .frame(width: LioTheme.Share.card.width, height: height)
                    .overlay(alignment: .bottom) { Divider() }
            }
        }
        .background(LioTheme.paper)
        let size = CGSize(width: LioTheme.Share.card.width, height: height * CGFloat(pages.count))
        guard let image = LioShareRenderer.render(imagePages, pixels: size, colorScheme: colorScheme) else {
            renderingFailed = true
            return
        }
        sharedImage = LioSharedImage(image)
    }
}

private struct LioRecapNavigation: ViewModifier {
    let language: LioLanguage
    let close: () -> Void

    func body(content: Content) -> some View {
        content
            .navigationTitle(language.text("Trip recap", "旅行回顾"))
            .navigationBarTitleDisplayMode(.inline)
            .toolbar {
                ToolbarItem(placement: .confirmationAction) {
                    Button(action: close) {
                        Text(language.text("Done", "完成")).frame(minHeight: 44)
                    }
                    .accessibilityIdentifier("lio.trip-home.recap.done")
                }
            }
    }
}

private struct LioTripRecapPanel<Footer: View>: View {
    let page: LioTripRecapData.Page
    let data: LioTripRecapData
    let language: LioLanguage
    let exported: Bool
    @ViewBuilder let footer: () -> Footer

    var body: some View {
        VStack(alignment: .leading, spacing: exported ? LioTheme.Share.gap : LioTheme.Spacing.md) {
            Text(page.title(language))
                .font(exported ? LioTheme.Share.Role.quote.font : nil)
                .modifier(LioRecapTypeface(role: language == .chinese ? .hanziTitle : .displayEN, enabled: !exported))
                .accessibilityAddTraits(.isHeader)
                .accessibilityIdentifier("lio.trip-home.recap.page.\(page.rawValue)")
            ForEach(Array(lines.enumerated()), id: \.offset) { _, line in
                Text(line)
                    .font(exported ? LioTheme.Share.Role.metadata.font : nil)
                    .modifier(LioRecapTypeface(role: .body, enabled: !exported))
            }
            if page == .cover && !exported { LioPortrait(size: LioTheme.Share.portrait) }
            if page == .stamps {
                let title = page.title(language)
                LioSeal("到此", style: .outline, size: .medium, accessibilityLabel: title)
                    .accessibilityHidden(true)
            }
            if page == .fromLio && LioShareLion.enabled, let lion = LioRedesignAssets.image(id: Self.cheerID) {
                // #2339: the last page waves goodbye with the cheering lion. One lion per page, so it drops the avatar.
                lion.resizable().scaledToFit()
                    .frame(width: exported ? LioTheme.Share.recapLion : LioTheme.StateLion.side,
                           height: exported ? LioTheme.Share.recapLion : LioTheme.StateLion.side)
                    .accessibilityHidden(true)
            }
            if page == .fromLio && exported {
                LioShareSignature(language: language, caption: .init(en: "Lio · Go2China", zh: "Lio · Go2China"),
                                  showsPortrait: !LioShareLion.enabled)
            }
            footer()
        }
        .foregroundStyle(LioTheme.ink)
        .frame(maxWidth: .infinity, alignment: .leading)
    }

    static var cheerID: String { "lio.sticker.cheer" }

    private var lines: [String] {
        switch page {
        case .cover:
            [data.dates.lowerBound.description + " – " + data.dates.upperBound.description]
        case .overview:
            [language.text("\(data.dayCount) \(data.dayCount == 1 ? "day" : "days") on your trip calendar",
                           "行程日历共 \(data.dayCount) 天")]
                + (data.recordedCityCount > 0
                   ? [language.text("Visit marks in \(data.recordedCityCount) \(data.recordedCityCount == 1 ? "city" : "cities")",
                                    "在 \(data.recordedCityCount) 座城市标记到达")] : [])
                + (data.stampsUnavailable && !exported
                   ? [language.text("Stamps are unavailable right now.", "暂时看不了集章。")] : [])
        case .visited:
            placeLines
        case .stamps:
            [language.text("\(data.stampCount) \(data.stampCount == 1 ? "stamp" : "stamps")", "\(data.stampCount) 枚章")]
        case .checkmarks:
            [language.text("\(data.checkedOff) \(data.checkedOff == 1 ? "thing" : "things") checked off",
                           "勾完了 \(data.checkedOff) 件事")]
        case .fromLio:
            [language.text("Thanks for sharing this trip with me.", "谢谢你带我一起走过这一程。")]
        case .export:
            []
        }
    }

    private var placeLines: [String] {
        let limit = exported ? 4 : 6
        let placeNames = data.places.prefix(limit).map { $0.displayName(language) }
        let remainder = data.places.count - placeNames.count
        return remainder > 0
            ? placeNames + [language.text("And \(remainder) more", "以及另外 \(remainder) 处")]
            : placeNames
    }
}

private struct LioRecapTypeface: ViewModifier {
    let role: LioTheme.Typeface
    let enabled: Bool

    func body(content: Content) -> some View {
        if enabled {
            content.lioTypeface(role)
        } else {
            content.lineLimit(2)
        }
    }
}

extension LioTheme.Share {
    /// Height of one panel in the shared recap. Even a full recap fits in one image.
    static let recapPanelHeight: CGFloat = 660
    /// The cheering lion on the exported last page, sized to leave room for the signature below it.
    static let recapLion: CGFloat = 180
}
#endif
