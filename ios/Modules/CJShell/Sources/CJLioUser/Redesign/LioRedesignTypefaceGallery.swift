#if DEBUG
import SwiftUI

public struct LioRedesignTypefaceGallery: View {
    private struct Specimen: Identifiable {
        let id: String
        let role: LioTheme.Typeface
        let chinese: String
        let english: String

        init(_ id: String, _ role: LioTheme.Typeface, _ chinese: String, _ english: String) {
            self.id = id
            self.role = role
            self.chinese = chinese
            self.english = english
        }
    }

    private static let specimens: [Specimen] = [
        .init("hanziHero", .hanziHero, "北京", "Beijing"),
        .init("hanziTitle", .hanziTitle, "上海外滩", "The Bund"),
        .init("hanziStop", .hanziStop, "陈家祠", "Chen Clan Academy"),
        .init("displayEN", .displayEN, "你好，我是 Lio", "Hi, I'm Lio."),
        .init("pageTitle", .pageTitle, "行程", "Trip"),
        .init("section", .section, "今日", "Today"),
        .init("cardTitle", .cardTitle, "下一站", "Next stop"),
        .init("body", .body, "从这里出发。", "Start here."),
        .init("secondary", .secondary, "在附近", "Nearby"),
        .init("meta", .meta, "步行 5 分钟", "5 min walk"),
        .init("kicker", .kicker, "下一站", "NEXT STOP"),
        .init("timeMono", .timeMono, "09:45", "09:45"),
        .init("sealText", .sealText(.medium), "已存", "SAVED"),
        .init("sealSub", .sealSub, "已存", "SAVED"),
        .init("glyph", .glyph(diameter: 24), "行", "G"),
        .init("showCardZH", .showCardZH, "请到这里", "To this address"),
        .init("showCardAddr", .showCardAddr, "武康路", "Wukang Road"),
        .init("showCardPolite", .showCardPolite, "谢谢", "Thank you")
    ]

    private let language: LioLanguage
    @Environment(\.dynamicTypeSize) private var dynamicTypeSize

    public init(language: LioLanguage) {
        self.language = language
    }

    public var body: some View {
        ScrollView {
            VStack(alignment: .leading, spacing: LioTheme.Spacing.md) {
                Text(language.text("Typeface samples", "字号样张"))
                    .lioTypeface(.pageTitle)
                    .accessibilityAddTraits(.isHeader)

                let column = GridItem(.flexible(), spacing: LioTheme.Spacing.sm, alignment: .topLeading)
                LazyVGrid(columns: Array(repeating: column, count: dynamicTypeSize.isAccessibilitySize ? 1 : 2),
                          alignment: .leading, spacing: LioTheme.Spacing.sm) {
                    ForEach(Self.specimens) { specimen in
                        VStack(alignment: .leading, spacing: LioTheme.Spacing.xxs) {
                            Text(specimen.id)
                                .lioTypeface(.meta)
                                .foregroundStyle(LioTheme.inkSecondary)
                            Text(specimen.chinese)
                                .lioTypeface(specimen.role, text: specimen.chinese)
                            Text(specimen.english)
                                .lioTypeface(specimen.role, text: specimen.english)
                        }
                        .frame(maxWidth: .infinity, alignment: .leading)
                        .accessibilityElement(children: .combine)
                    }
                }
            }
            .padding(LioTheme.Spacing.gutter)
        }
        .foregroundStyle(LioTheme.ink)
        .background(LioTheme.paper)
        .accessibilityIdentifier("lio.redesign.typeface-gallery")
    }
}
#endif
