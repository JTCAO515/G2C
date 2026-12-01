import Foundation

/// The first set of cards from the R1 asset list. Keeping the titles and hooks here lets the same
/// idea be tapped before its artwork is shipped. The bundled manifest supplies the hook once available.
struct LioChatIdea: Identifiable {
    let id: String
    let title: LioTripText
    let fallbackHook: LioTripText

    init(_ id: String, _ zh: String, _ en: String, _ hookZH: String, _ hookEN: String) {
        self.id = "idea." + id
        title = LioTripText(en: en, zh: zh)
        fallbackHook = LioTripText(en: hookEN, zh: hookZH)
    }

    func hook(_ asset: LioRedesignAssets.Asset?, language: LioLanguage) -> String {
        let bundled = language == .chinese ? asset?.hookZH : asset?.hookEN
        return bundled ?? fallbackHook.text(language)
    }

    func prompt(_ asset: LioRedesignAssets.Asset?, language: LioLanguage) -> String {
        let idea = hook(asset, language: language)
        return language.text("Can you help me with this idea? \(idea)", "能给我这个旅行灵感的建议吗？\(idea)")
    }

    static func cards(city: String?) -> [Self] {
        switch city {
        case "beijing":
            [
                .init("beijing.hutong", "胡同", "Hutongs", "走着逛胡同，半天", "Hutongs on foot, half a day"),
                .init("beijing.wall", "长城", "Great Wall", "人少的那一段长城", "The Wall without the crowds"),
                .init("beijing.duck", "烤鸭", "Roast duck", "本地人去哪吃烤鸭", "Where locals eat duck"),
                .init("beijing.palace", "故宫", "Forbidden City", "故宫怎么走不绕路", "The Forbidden City, no backtracking"),
                .init("beijing.heaven", "天坛", "Temple of Heaven", "早上的天坛", "Temple of Heaven at dawn"),
                .init("beijing.art", "798", "798 Art District", "旧工厂里的美术馆", "Galleries in an old factory")
            ]
        case "shanghai":
            [
                .init("shanghai.bund", "外滩", "The Bund", "外滩最好的一小时", "The Bund's best hour"),
                .init("shanghai.lane", "弄堂", "Lane houses", "钻进弄堂里", "Into the lane houses"),
                .init("shanghai.bao", "小笼包", "Soup dumplings", "小笼包怎么吃不烫嘴", "Soup dumplings, the right way"),
                .init("shanghai.garden", "豫园", "Yu Garden", "老城厢和园子", "The old town and its garden"),
                .init("shanghai.plane", "武康路", "Wukang Road", "梧桐树下慢慢走", "A slow walk under plane trees"),
                .init("shanghai.night", "陆家嘴", "Lujiazui", "夜里去看天际线", "The skyline after dark")
            ]
        case "guangzhou":
            [
                .init("guangzhou.tea", "早茶", "Morning tea", "一桌早茶怎么点", "How to order morning tea"),
                .init("guangzhou.arcade", "骑楼", "Arcades", "骑楼下逛老街", "Old streets under the arcades"),
                .init("guangzhou.river", "珠江", "Pearl River", "晚上坐船看珠江", "The Pearl River by boat"),
                .init("guangzhou.chen", "陈家祠", "Chen Clan Academy", "屋脊上的一出戏", "A whole opera on one roof"),
                .init("guangzhou.shamian", "沙面", "Shamian", "榕树下的老洋房", "Old villas under banyans"),
                .init("guangzhou.tower", "广州塔", "Canton Tower", "上塔还是在下面看", "Go up, or look from below")
            ]
        default:
            []
        }
    }
}

#if os(iOS)
import SwiftUI

struct LioIdeaCard: View {
    let idea: LioChatIdea
    let language: LioLanguage
    let useDraft: (String) -> Void
    @Environment(\.dynamicTypeSize) private var typeSize
    @ScaledMetric(relativeTo: .footnote) private var scaledWidth: CGFloat = 148
    private let artHeight: CGFloat = 112
    private var separatesTitle: Bool { typeSize > .large }
    private var width: CGFloat { min(scaledWidth, 300) }

    var body: some View {
        let shape = RoundedRectangle(cornerRadius: LioTheme.Radius.card)
        let asset = LioRedesignAssets.asset(id: idea.id)
        let hook = idea.hook(asset, language: language)
        Button { useDraft(idea.prompt(asset, language: language)) } label: {
            VStack(alignment: .leading, spacing: 0) {
                artwork(asset)
                VStack(alignment: .leading, spacing: LioTheme.Spacing.xxs) {
                    if separatesTitle {
                        Text(idea.title.zh).lioTypeface(.hanziTitle).foregroundStyle(LioTheme.ink)
                    }
                    if language == .english {
                        Text(idea.title.en).lioTypeface(.secondary).foregroundStyle(LioTheme.ink)
                            .lineLimit(separatesTitle ? nil : 1)
                    }
                    Text(hook).lioTypeface(.meta).foregroundStyle(LioTheme.inkSecondary)
                        .lineLimit(separatesTitle ? nil : 2)
                }
                .fixedSize(horizontal: false, vertical: true)
                .padding(.horizontal, LioTheme.Spacing.xs)
                .padding(.vertical, LioTheme.Spacing.xxs)
            }
            .frame(width: width)
            .frame(minHeight: 176, alignment: .topLeading)
            .lioCard(shape)
            .clipShape(shape)
        }
        .buttonStyle(.plain)
        .accessibilityLabel(idea.title.text(language) + ", " + hook)
        .accessibilityHint(language.text("Adds to your draft.", "填入草稿。"))
        .accessibilityIdentifier("lio.chat-home." + idea.id)
    }

    private func artwork(_ asset: LioRedesignAssets.Asset?) -> some View {
        let image = LioRedesignAssets.image(id: idea.id)
        return ZStack(alignment: .bottomLeading) {
            placeholder(asset?.dominant)
            if let image {
                image.resizable().scaledToFill().frame(width: width, height: artHeight).clipped()
            }
            if !separatesTitle {
                if image != nil {
                    LioTheme.photoScrim.frame(height: artHeight * LioTheme.photoScrimHeightRatio)
                }
                Text(idea.title.zh)
                    .lioTypeface(.hanziTitle)
                    .foregroundStyle(image == nil ? LioTheme.ink : LioTheme.onPhoto)
                    .padding(.horizontal, LioTheme.Spacing.xs)
                    .padding(.bottom, LioTheme.Spacing.xxs)
                    .background(alignment: .bottomLeading) {
                        if image == nil, asset != nil { LioTheme.surfaceSunken }
                    }
            }
        }
        .frame(width: width, height: artHeight)
        .accessibilityHidden(true)
    }

    private func placeholder(_ dominant: String?) -> Color {
        guard let dominant, dominant.hasPrefix("#"), dominant.count == 7,
              let hex = UInt32(dominant.dropFirst(), radix: 16) else { return LioTheme.surfaceSunken }
        return Color(red: Double(hex >> 16) / 255, green: Double((hex >> 8) & 0xff) / 255,
                     blue: Double(hex & 0xff) / 255)
    }
}
#endif
