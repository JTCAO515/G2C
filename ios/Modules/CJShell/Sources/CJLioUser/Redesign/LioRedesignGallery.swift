#if DEBUG
import SwiftUI

public struct LioRedesignGallery: View {
    private let language: LioLanguage
    @Environment(\.dynamicTypeSize) private var dynamicTypeSize

    public init(language: LioLanguage) {
        self.language = language
    }

    /// `--lio-rd-gallery-suggestions [china]`: one row per stage and time of day that `LioToolSuggestions.pick` tells
    /// apart; `china` keeps the four in China, which fit on one screen.
    private static func suggestionSamples(inChinaOnly: Bool) -> [(label: String, stage: LioTripStage, hour: Int)] {
        let samples: [(label: String, stage: LioTripStage, hour: Int)] = [
            ("before trip", .beforeTrip, 10), ("arrival day", .arrivalDay, 10),
            ("in China 08:00", .inChina, 8), ("in China 12:00", .inChina, 12),
            ("in China 15:00", .inChina, 15), ("in China 21:00", .inChina, 21)
        ]
        return inChinaOnly ? samples.filter { $0.stage == .inChina } : samples
    }

    private static func argument(after index: Int) -> String? {
        let arguments = ProcessInfo.processInfo.arguments
        return index + 1 < arguments.count ? arguments[index + 1] : nil
    }

    /// `--lio-rd-gallery-wake-frames`: the lion's four frames with the two eye targets outlined, to check that the
    /// targets sit on the eyes in every frame.
    private var wakeFrames: some View {
        let side: CGFloat = 170
        return ScrollView {
            VStack(spacing: LioTheme.Spacing.xs) {
                ForEach(LioWakeLionFrame.allCases, id: \.self) { frame in
                    if let image = LioRedesignAssets.image(id: frame.assetID) {
                        image.resizable().scaledToFit()
                            .frame(width: side, height: side)
                            .overlay {
                                ForEach([LioWakeLionFrame.leftEye.x, LioWakeLionFrame.rightEye.x], id: \.self) { x in
                                    Circle().strokeBorder(LioTheme.porcelain, lineWidth: 1)
                                        .frame(width: side * 0.32, height: side * 0.32)
                                        .position(x: side * x, y: side * LioWakeLionFrame.leftEye.y)
                                }
                            }
                    }
                }
            }
            .frame(maxWidth: .infinity)
            .padding(.top, LioTheme.Spacing.xl)
        }
        .background(LioTheme.paper.ignoresSafeArea())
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
        .overlay {
            // `--lio-rd-gallery-wake`: the eye-dotting ceremony on its own, which otherwise needs a first sign-in.
            #if os(iOS)
            if ProcessInfo.processInfo.arguments.contains("--lio-rd-gallery-wake-frames") {
                wakeFrames
            } else if ProcessInfo.processInfo.arguments.contains("--lio-rd-gallery-arrival-card"),
                      let sample = LioArrivalStampCardData.gallerySample {
                // #2339: the arrival card's sheet with a sample stamp, which otherwise needs a signed-in passport.
                LioArrivalStampCardSheet(data: sample, language: language)
            } else if let index = ProcessInfo.processInfo.arguments.firstIndex(of: "--lio-rd-gallery-poster"),
                      let qr = LioShareRenderer.siteQRCode() {
                // #2341: one poster template at export size, scaled to the screen, on a sample Beijing trip.
                let arguments = ProcessInfo.processInfo.arguments
                let name = index + 1 < arguments.count ? arguments[index + 1] : ""
                GeometryReader { proxy in
                    let size = LioTheme.Share.poster
                    let scale = min(proxy.size.width / size.width, proxy.size.height / size.height)
                    LioTripPoster(data: LioTripPosterData(gallery: language),
                                  template: LioTripPoster.Template(rawValue: name) ?? .illustrated,
                                  language: language, qr: qr)
                        .scaleEffect(scale, anchor: .topLeading)
                        .frame(width: size.width * scale, height: size.height * scale, alignment: .topLeading)
                        .frame(maxWidth: .infinity, maxHeight: .infinity)
                }
                .background(LioTheme.paper)
            } else if let index = ProcessInfo.processInfo.arguments.firstIndex(of: "--lio-rd-gallery-suggestions") {
                // #2347, #2377: the "Useful right now" row before the trip and at each time of day in China, with every
                // tool on (in the app Exchange rates needs a signed-in exchange-rate service to show).
                ScrollView {
                    VStack(alignment: .leading, spacing: LioTheme.Spacing.sm) {
                        ForEach(Self.suggestionSamples(inChinaOnly: Self.argument(after: index) == "china"),
                                id: \.label) { sample in
                            Text(verbatim: sample.label).font(.caption.monospaced()).foregroundStyle(LioTheme.inkSecondary)
                            LioToolSuggestionRow(stage: sample.stage, hour: sample.hour,
                                                 available: Set(LioTool.allCases), language: language) { _ in }
                        }
                    }
                }
                .padding(LioTheme.Spacing.md)
                .background(LioTheme.paper)
            } else if let index = ProcessInfo.processInfo.arguments.firstIndex(of: "--lio-rd-gallery-quote-card") {
                // #2340: the "Lio says" card's preview on a sample answer that reads as the named pose.
                let arguments = ProcessInfo.processInfo.arguments
                let name = index + 1 < arguments.count ? arguments[index + 1] : "wave"
                LioQuoteCardSheet(text: LioQuoteLion.gallerySample(name, language: language), language: language)
            } else if ProcessInfo.processInfo.arguments.contains("--lio-rd-gallery-wake") {
                LioWakeCeremonyView(language: language) {}
            }
            #endif
        }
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
                eyeRow {
                    eyeExample(.idle, size, "Idle", "待机")
                    eyeExample(.closed, size, "Closed", "闭眼")
                    eyeExample(.wide, size, "Wide", "睁大")
                }
                eyeRow {
                    eyeExample(.look(.left), size, "Left", "左看")
                    eyeExample(.look(.right), size, "Right", "右看")
                    eyeExample(.look(.up), size, "Up", "上看")
                    eyeExample(.look(.down), size, "Down", "下看")
                }
            }
        }
    }

    private func eyeRow<Content: View>(@ViewBuilder content: () -> Content) -> some View {
        let spacing = LioTheme.Spacing.xs
        let layout = dynamicTypeSize.isAccessibilitySize
            ? AnyLayout(VStackLayout(alignment: .leading, spacing: spacing))
            : AnyLayout(HStackLayout(spacing: spacing))
        return layout { content() }
    }

    private func eyeExample(_ state: LioEyes.State, _ size: LioEyes.Size, _ en: String, _ zh: String) -> some View {
        let spacing = LioTheme.Spacing.xs
        let accessibility = dynamicTypeSize.isAccessibilitySize
        let layout = accessibility ? AnyLayout(HStackLayout(spacing: spacing)) : AnyLayout(VStackLayout(spacing: spacing))
        return layout {
            LioEyes(state: state, size: size)
                .padding(spacing)
            Text(verbatim: language.text(en, zh))
                .lioTypeface(.meta)
        }
        .frame(maxWidth: .infinity, alignment: accessibility ? .leading : .center)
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
