#if os(iOS)
import SwiftUI

struct LioTodaysPageView: View {
    let page: LioTodaysPageData
    let language: LioLanguage
    @Environment(\.dismiss) private var dismiss
    @Environment(\.colorScheme) private var colorScheme
    @State private var preview: CGImage?
    @State private var renderingFailed = false
    @State private var sharedImage: LioSharedImage?

    var body: some View {
        NavigationStack {
            ScrollView {
                VStack(spacing: LioTheme.Spacing.md) {
                    if let preview {
                        Image(decorative: preview, scale: 1)
                            .resizable()
                            .scaledToFit()
                            .clipShape(RoundedRectangle(cornerRadius: LioTheme.Radius.hero))
                            .accessibilityLabel(pageDescription)
                    } else if renderingFailed {
                        Text(language.text("Couldn’t make this page.", "暂时无法生成这一页。"))
                            .lioTypeface(.secondary)
                            .foregroundStyle(LioTheme.inkSecondary)
                    }
                    if page.stampsUnavailable {
                        Text(language.text("Stamps are unavailable right now.", "暂时无法读取集章。"))
                            .lioTypeface(.secondary)
                            .foregroundStyle(LioTheme.inkSecondary)
                    }
                    Button {
                        if let preview { sharedImage = LioSharedImage(preview) }
                    } label: {
                        Text(language.text("Share", "分享"))
                    }
                    .buttonStyle(LioPrimaryButtonStyle())
                    .disabled(preview == nil)
                    .accessibilityIdentifier("lio.trip-home.today-page.share")
                }
                .padding(LioTheme.Spacing.md)
            }
            .background(LioTheme.paper)
            .navigationTitle(language.text("Today's page", "今天的一页"))
            .navigationBarTitleDisplayMode(.inline)
            .toolbar {
                ToolbarItem(placement: .confirmationAction) {
                    Button { dismiss() } label: {
                        Text(language.text("Done", "完成")).frame(minHeight: 44)
                    }
                }
            }
        }
        .tint(LioTheme.vermilion)
        .task(id: colorScheme) {
            preview = LioShareRenderer.render(LioTodaysPageImage(page: page, language: language),
                                             pixels: LioTheme.Share.card, colorScheme: colorScheme)
            renderingFailed = preview == nil
        }
        .sheet(item: $sharedImage) { LioShareSheet($0) }
    }

    private var pageDescription: String {
        ([dayLabel, page.date.description] + page.places.map {
            "\($0.displayName(language)), \(visitStatus($0, language))"
        } + (page.stamps > 0 ? [stampLabel] : [])).joined(separator: " · ")
    }

    private var dayLabel: String { language.text("Day \(page.day)", "第 \(page.day) 天") }
    private var stampLabel: String { language.text("\(page.stamps) stamps", "\(page.stamps) 枚章") }
}

private struct LioTodaysPageImage: View {
    let page: LioTodaysPageData
    let language: LioLanguage

    var body: some View {
        VStack(alignment: .leading, spacing: LioTheme.Share.gap) {
            Text(page.date.description)
                .font(LioTheme.Share.Role.metadata.font)
                .foregroundStyle(LioTheme.inkSecondary)
            let day = language.text("Day \(page.day)", "第 \(page.day) 天")
            Text(day)
                .font(LioTheme.Share.cityFont(day, enlarged: false))
                .lineLimit(1)
                .minimumScaleFactor(0.5)
            ForEach(Array(page.places.enumerated()), id: \.offset) { _, place in
                VStack(alignment: .leading, spacing: LioTheme.Spacing.xs) {
                    Text(visitStatus(place, language))
                        .font(LioTheme.Share.Role.caption.font)
                        .foregroundStyle(LioTheme.inkSecondary)
                    let name = place.displayName(language)
                    Text(name)
                        .font(LioTheme.Share.todayStopFont(name, language: language))
                        .lineLimit(2)
                }
            }
            if page.stamps > 0 {
                HStack(spacing: LioTheme.Share.gap) {
                    LioSeal("到此", style: .outline, size: .small, accessibilityLabel: language.text("Visited", "已到"))
                        .accessibilityHidden(true)
                    Text(language.text("\(page.stamps) stamps collected today", "今天落了 \(page.stamps) 枚章"))
                        .font(LioTheme.Share.Role.metadata.font)
                }
            }
            Spacer(minLength: 0)
            LioShareSignature(language: language, caption: .init(en: "Lio · Go2China", zh: "Lio · Go2China"))
        }
        .padding(LioTheme.Share.inset)
        .foregroundStyle(LioTheme.ink)
        .frame(maxWidth: .infinity, maxHeight: .infinity, alignment: .topLeading)
        .background(LioTheme.paper)
    }
}

extension LioTheme.Share {
    static func todayStopFont(_ text: String, language: LioLanguage) -> Font {
        language == .chinese ? .custom(LioRedesignFont.fontName(for: text), fixedSize: 40) : Role.stop.font
    }
}

private func visitStatus(_ place: LioRecapPlace, _ language: LioLanguage) -> String {
    place.visited ? language.text("Marked as visited", "已标记到达") : language.text("Planned", "计划去")
}
#endif
