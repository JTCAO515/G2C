import SwiftUI

/// Lio user design tokens (docs/ui.md, D5: warm paper with vermilion).
/// Views reference only these semantic names; colour values live in `LioAssets.xcassets`
/// and are mirrored in `swatches` so a unit test can keep both in step and check contrast.
public enum LioTheme {
    struct Swatch: Sendable {
        let name: String
        let asset: String?
        let light: UInt32
        let dark: UInt32
        var lightOpacity: Double = 1
        var darkOpacity: Double = 1
    }

    static let swatches: [Swatch] = [
        Swatch(name: "paper", asset: "LioPaper", light: 0xFAF6EF, dark: 0x16130F),
        Swatch(name: "surface", asset: "LioSurface", light: 0xFFFFFF, dark: 0x211D18),
        Swatch(name: "surfaceSunken", asset: "LioSurfaceSunken", light: 0xF1EADF, dark: 0x2B2620),
        Swatch(name: "ink", asset: "LioInk", light: 0x1F1A15, dark: 0xF3EDE4),
        Swatch(name: "inkSecondary", asset: "LioInkSecondary", light: 0x564E47, dark: 0xA89E92),
        Swatch(name: "hairline", asset: "LioHairline", light: 0xE4DACB, dark: 0x3A332B),
        Swatch(name: "vermilion", asset: "LioVermilion", light: 0xC0352B, dark: 0xE86655),
        Swatch(name: "onVermilion", asset: "LioOnVermilion", light: 0xFFFFFF, dark: 0x16130F),
        Swatch(name: "jade", asset: "LioJade", light: 0x145C42, dark: 0x4FB893),
        Swatch(name: "gold", asset: "LioGold", light: 0x866116, dark: 0xD4AE5C),
        Swatch(name: "porcelain", asset: "LioPorcelain", light: 0x1F3A68, dark: 0x8FB0E8),
        Swatch(name: "seal", asset: "LioSeal", light: 0xC8281C, dark: 0xF06A55),
        Swatch(name: "wash", asset: nil, light: 0xC0352B, dark: 0xE86655,
               lightOpacity: washLightOpacity, darkOpacity: washDarkOpacity),
        Swatch(name: "onPhoto", asset: nil, light: 0xFFFFFF, dark: 0xFFFFFF)
    ]

    /// Page background for chat, trips and memory.
    public static let paper = Color("LioPaper", bundle: .module)
    /// Cards and the message field.
    public static let surface = Color("LioSurface", bundle: .module)
    /// The traveller's messages and secondary fills.
    public static let surfaceSunken = Color("LioSurfaceSunken", bundle: .module)
    /// Body text.
    public static let ink = Color("LioInk", bundle: .module)
    /// Secondary text and times.
    public static let inkSecondary = Color("LioInkSecondary", bundle: .module)
    /// Decorative separators and card outlines only; never used for text.
    public static let hairline = Color("LioHairline", bundle: .module)
    /// The single primary action colour: send, primary buttons, links.
    public static let vermilion = Color("LioVermilion", bundle: .module)
    /// Text and symbols placed on a vermilion fill.
    public static let onVermilion = Color("LioOnVermilion", bundle: .module)
    /// Saved and remembered states.
    public static let jade = Color("LioJade", bundle: .module)
    /// Memory icons and emphasis.
    public static let gold = Color("LioGold", bundle: .module)
    public static let porcelain = Color("LioPorcelain", bundle: .module)
    public static let seal = Color("LioSeal", bundle: .module)
    private static let washLightOpacity = 0.09
    private static let washDarkOpacity = 0.14

    public static func wash(_ colorScheme: ColorScheme) -> Color {
        vermilion.opacity(colorScheme == .dark ? washDarkOpacity : washLightOpacity)
    }

    public static let onPhoto = Color.white
    public static let photoScrimHeightRatio: CGFloat = 0.55
    public static let photoScrim = LinearGradient(
        colors: [.clear, .black.opacity(0.58)],
        startPoint: .top, endPoint: .bottom
    )

    /// Messages that couldn't be sent.
    public static let danger = Color.red

    /// Headline-level display text. New York for Latin text; Chinese falls back to the system font.
    /// Follows Dynamic Type through the text style.
    public static func display(_ style: Font.TextStyle) -> Font {
        .system(style, design: .serif)
    }

    public enum Spacing {
        public static let xxs: CGFloat = 4
        public static let xs: CGFloat = 8
        public static let sm: CGFloat = 12
        public static let md: CGFloat = 16
        public static let lg: CGFloat = 24
        public static let xl: CGFloat = 32
        public static let gutter = md
    }

    public enum SealSize: CaseIterable, Sendable {
        case small, medium, large
    }

    /// Corner radii. Pills and the message field use `Capsule()`.
    public enum Radius {
        /// Small cards and chips.
        public static let small: CGFloat = 12
        /// Cards and message bubbles.
        public static let card: CGFloat = 20
        public static let hero: CGFloat = 28

        public static func seal(_ size: SealSize) -> CGFloat {
            switch size {
            case .small: 5
            case .medium: 6
            case .large: 12
            }
        }
        /// The corner of a message bubble nearest its sender.
        public static let tail: CGFloat = 6
    }

    /// `hairline` outline width for cards and the message field.
    public static let outlineWidth: CGFloat = 1

    public enum Motion {
        public static let streamingStep = Duration.milliseconds(20)
        public static let reducedStreamingStep = Duration.milliseconds(100)
        public static let markdownStep = Duration.milliseconds(40)
        public static let glyphFade = Duration.milliseconds(150)
        public static let resultDelay = Duration.milliseconds(200)
        /// Something appearing.
        public static let appear = Animation.spring(duration: 0.3)
        /// A change of state.
        public static let change = Animation.easeOut(duration: 0.2)
        /// Small feedback such as a pressed control.
        public static let micro = Animation.easeOut(duration: 0.12)
        /// A message or card entering the conversation.
        public static let enter = Animation.spring(response: 0.35, dampingFraction: 0.85)
        /// A moment worth noticing, such as a saved trip.
        public static let emphasis = Animation.spring(response: 0.45, dampingFraction: 0.75)
        /// Seconds for one full breath (in and out) of a waiting avatar.
        public static let breathingCycle: Double = 1.6
        /// Half a breath, repeated with autoreverse for a `breathingCycle` loop.
        public static let breathing = Animation.easeInOut(duration: breathingCycle / 2).repeatForever(autoreverses: true)
        /// The first frame's avatar, played once per launch.
        public static let launch = Animation.spring(duration: 0.4, bounce: 0.2)
        /// Seconds the old conversation takes to fade out when a new chat starts.
        public static let chatFadeOut: Double = 0.15

        public enum Press {
            public static let duration = 0.46
            public static let impactFraction = 0.55
            public static let reboundFraction = 0.78
            public static let startScale: CGFloat = 1.8
            public static let impactScale: CGFloat = 0.93
            public static let reboundScale: CGFloat = 1.04
            public static let startRotation = -16.0
            public static let endRotation = -5.0
            public static let hostDuration = 0.3
            public static let hostDelay = 0.22
            public static let hostScale: CGFloat = 0.982
            public static let successDelay = 0.08
            static let impactTime = duration * impactFraction
            static let reboundTime = duration * reboundFraction
        }

        public enum Wake {
            public static let duration = 1.1
            public static let closedScale: CGFloat = 0.08
            public static let avatarScale: CGFloat = 0.8
            public static let avatarDuration = 0.4
            public static let avatarBounce = 0.2
            static let blinkPhase = 0.12
            static let rest = (duration - 4 * blinkPhase) / 2
        }

        public enum Unroll {
            public static let stopInterval = Duration.milliseconds(300)
            public static let dayGap = Duration.milliseconds(120)
            public static let maximumLineDuration = 1.5
            public static let stopOffset: CGFloat = -9
            public static let stopResponse = 0.34
            public static let stopDamping = 0.7
            static let stopSpring = Animation.spring(response: stopResponse, dampingFraction: stopDamping)

            public static func lineDuration(total: Int) -> Double {
                min(Double(total) * 0.3, maximumLineDuration)
            }
        }

        public enum Flip {
            public static let response = 0.5
            public static let damping = 0.72
            public static let perspective: CGFloat = 0.5
            public static let midpoint = 90.0
            public static let endAngle = 180.0
            public static let fadeDuration = 0.2
            static let spring = Animation.spring(response: response, dampingFraction: damping)
            static let fade = Animation.easeInOut(duration: fadeDuration)
        }

        /// No animation when Reduce Motion is on.
        public static func animation(_ animation: Animation, reduceMotion: Bool) -> Animation? {
            reduceMotion ? nil : animation
        }
    }
}

extension View {
    /// #2810 (spec §2): a link that leaves the app (an official page, a source) is `porcelain`, text and symbol alike.
    /// Put it on the `Link`, with no colour of its own on the label; a secondary line inside (a host, a date) may keep
    /// `inkSecondary`. Public for CJShell's map pages (#2810). A `RunReadableText` label (a UILabel) ignores it: pass
    /// `color: LioTheme.porcelain` to that label as well.
    public func lioExternalLink() -> some View {
        foregroundStyle(LioTheme.porcelain).tint(LioTheme.porcelain)
    }

    /// A `surface` card with a `hairline` outline and no shadow. The outline doesn't change layout.
    func lioCard<S: Shape>(_ shape: S) -> some View {
        background(LioTheme.surface, in: shape)
            .overlay {
                shape.stroke(LioTheme.hairline, lineWidth: LioTheme.outlineWidth)
                    .allowsHitTesting(false)
                    .accessibilityHidden(true)
            }
    }

    /// Lists and forms on the page background (`paper`, or the Ask Lio background inside the tab app); pair with `lioRow()`
    /// on their rows.
    public func lioPage() -> some View {
        #if os(iOS)
        scrollContentBackground(.hidden).lioPageCanvas()
        #else
        // The tab app and its background (`LioGlassChrome.swift`) are iOS only; the macOS host build keeps `paper`.
        scrollContentBackground(.hidden).background(LioTheme.paper)
        #endif
    }

    /// A list or form row on `surface`.
    public func lioRow() -> some View {
        listRowBackground(LioTheme.surface)
    }
}
