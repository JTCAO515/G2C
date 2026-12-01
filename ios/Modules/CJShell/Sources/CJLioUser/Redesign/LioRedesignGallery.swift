#if DEBUG
import SwiftUI

public struct LioRedesignGallery: View {
    private let language: LioLanguage

    public init(language: LioLanguage) {
        self.language = language
    }

    public var body: some View {
        ScrollView {
            VStack(alignment: .leading, spacing: LioTheme.Spacing.lg) {
                if ProcessInfo.processInfo.arguments.contains("--lio-rd-gallery-motion") {
                    LioRedesignMotionGallery(language: language)
                } else {
                    Text(verbatim: language.text("R1 component gallery", "R1 组件画廊"))
                        .lioTypeface(.pageTitle)
                        .accessibilityAddTraits(.isHeader)
                    seals
                    eyes
                    badges
                    LioRedesignMotionGallery(language: language)
                }
            }
            .padding(LioTheme.Spacing.gutter)
            .frame(maxWidth: .infinity, alignment: .leading)
        }
        .background(LioTheme.paper)
        .foregroundStyle(LioTheme.ink)
        .accessibilityIdentifier("lio.rd.gallery")
    }

    private var seals: some View {
        VStack(alignment: .leading, spacing: LioTheme.Spacing.xs) {
            heading("Seals", "印")
            ForEach(LioSeal.Style.allCases, id: \.self) { style in
                HStack(spacing: LioTheme.Spacing.sm) {
                    ForEach(LioSeal.Size.allCases, id: \.self) { size in
                        LioSeal(sealText(style), sub: sealSubtitle(style), style: style, size: size,
                                accessibilityLabel: sealLabel(style))
                    }
                    if style == .solid {
                        LioSeal(eyes: .idle, sub: "GO2CHINA",
                                accessibilityLabel: language.text("Go2China launch seal", "Go2China 启动印"))
                    }
                }
            }
        }
    }

    private var eyes: some View {
        VStack(alignment: .leading, spacing: LioTheme.Spacing.sm) {
            heading("Eyes", "双眼")
            ForEach(LioEyes.Size.allCases, id: \.self) { size in
                HStack(spacing: LioTheme.Spacing.xs) {
                    eyeExample(.idle, size, "Idle", "待机")
                    eyeExample(.closed, size, "Closed", "闭眼")
                    eyeExample(.wide, size, "Wide", "睁大")
                }
                HStack(spacing: LioTheme.Spacing.xs) {
                    eyeExample(.look(.left), size, "Left", "左看")
                    eyeExample(.look(.right), size, "Right", "右看")
                    eyeExample(.look(.up), size, "Up", "上看")
                    eyeExample(.look(.down), size, "Down", "下看")
                }
            }
        }
    }

    private func eyeExample(_ state: LioEyes.State, _ size: LioEyes.Size, _ en: String, _ zh: String) -> some View {
        VStack(spacing: LioTheme.Spacing.xs) {
            LioEyes(state: state, size: size)
                .padding(LioTheme.Spacing.xs)
            Text(verbatim: language.text(en, zh))
                .lioTypeface(.meta)
        }
        .frame(maxWidth: .infinity)
    }

    private var badges: some View {
        VStack(alignment: .leading, spacing: LioTheme.Spacing.xs) {
            heading("Glyph badges", "单字印")
            ForEach(LioGlyphBadge.Size.allCases, id: \.self) { size in
                HStack(spacing: LioTheme.Spacing.sm) {
                    LioGlyphBadge("食", size: size, tint: .vermilion)
                    LioGlyphBadge("食", size: size, tint: .vermilion, filled: true)
                    Text(verbatim: language.text("Eat", "餐饮"))
                    LioGlyphBadge("行", size: size, tint: .porcelain)
                    LioGlyphBadge("行", size: size, tint: .porcelain, filled: true)
                    Text(verbatim: language.text("Go", "交通"))
                }
                .lioTypeface(.meta)
            }
        }
    }

    private func heading(_ en: String, _ zh: String) -> some View {
        Text(verbatim: language.text(en, zh))
            .lioTypeface(.section)
            .accessibilityAddTraits(.isHeader)
    }

    private func sealText(_ style: LioSeal.Style) -> String {
        switch style {
        case .solid: "已存"
        case .outline: "到此"
        case .pending: "待定"
        }
    }

    private func sealSubtitle(_ style: LioSeal.Style) -> String {
        switch style {
        case .solid: "SAVED"
        case .outline: "BEEN HERE"
        case .pending: "PENDING"
        }
    }

    private func sealLabel(_ style: LioSeal.Style) -> String {
        switch style {
        case .solid: language.text("Saved to your trip", "已保存到你的行程")
        case .outline: language.text("You have been here", "你已到访此处")
        case .pending: language.text("Waiting for confirmation", "等待确认")
        }
    }
}
#endif
