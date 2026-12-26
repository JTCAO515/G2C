import SwiftUI

/// Layer 1 elevated glass-card tokens (Wave U1).
/// - Light mode: slightly translucent warm white (`LioTheme.surface` at 0.88 opacity) with a 0.5pt top-bright /
///   bottom-dim highlight rim and a soft purple ambient drop shadow (`LioGlassPalette.shadow` equivalent).
/// - Dark mode: deep violet night translucent card (`0x241D2B` at 0.88 opacity) with a soft inner rim glow.
///   All semantic text tokens stay >= 4.5:1 even over peak aurora glow spots.
/// - Reduce Transparency: falls back cleanly to an opaque safe solid card with a subtle hairline border.
public enum LioElevatedCardPalette {
    public static let lightFillHex: UInt32 = 0xFFFFFF
    public static let lightFillOpacity: Double = 0.88
    public static let lightSolidHex: UInt32 = 0xFFFFFF

    public static let darkFillHex: UInt32 = 0x241D2B
    public static let darkFillOpacity: Double = 0.88
    public static let darkSolidHex: UInt32 = 0x241D2B

    public static let lightRimTopHex: UInt32 = 0xFFFFFF
    public static let lightRimTopOpacity: Double = 0.92
    public static let lightRimBottomHex: UInt32 = 0xD8CCE2
    public static let lightRimBottomOpacity: Double = 0.34

    public static let darkRimTopHex: UInt32 = 0xFFFFFF
    public static let darkRimTopOpacity: Double = 0.22
    public static let darkRimBottomHex: UInt32 = 0xFFFFFF
    public static let darkRimBottomOpacity: Double = 0.06

    public static let lightShadowHex: UInt32 = 0x5B3F66
    public static let lightShadowOpacity: Double = 0.09
    public static let darkShadowHex: UInt32 = 0x000000
    public static let darkShadowOpacity: Double = 0.35

    public static let lightSolidBorderHex: UInt32 = 0xE4DACB
    public static let darkSolidBorderHex: UInt32 = 0x3D3349

    public static let rimWidth: CGFloat = 0.5
    public static let shadowBlur: CGFloat = 10
    public static let shadowYOffset: CGFloat = 4
    public static let solidBorderWidth: CGFloat = 0.75

    /// Pure token descriptor used by both rendering and unit tests.
    public struct ResolvedFill: Equatable, Sendable {
        public let hex: UInt32
        public let opacity: Double
        public let isOpaqueFallback: Bool
    }

    public static func resolvedFill(for colorScheme: ColorScheme, reduceTransparency: Bool) -> ResolvedFill {
        if reduceTransparency {
            return colorScheme == .dark
                ? ResolvedFill(hex: darkSolidHex, opacity: 1, isOpaqueFallback: true)
                : ResolvedFill(hex: lightSolidHex, opacity: 1, isOpaqueFallback: true)
        }
        return colorScheme == .dark
            ? ResolvedFill(hex: darkFillHex, opacity: darkFillOpacity, isOpaqueFallback: false)
            : ResolvedFill(hex: lightFillHex, opacity: lightFillOpacity, isOpaqueFallback: false)
    }

    public static func color(hex: UInt32, opacity: Double = 1) -> Color {
        Color(
            .sRGB,
            red: Double((hex >> 16) & 0xFF) / 255,
            green: Double((hex >> 8) & 0xFF) / 255,
            blue: Double(hex & 0xFF) / 255,
            opacity: opacity
        )
    }

    static func fillColor(for colorScheme: ColorScheme, reduceTransparency: Bool) -> Color {
        let resolved = resolvedFill(for: colorScheme, reduceTransparency: reduceTransparency)
        if colorScheme == .light {
            return LioTheme.surface.opacity(resolved.opacity)
        }
        return color(hex: resolved.hex, opacity: resolved.opacity)
    }

    static func rimTopColor(for colorScheme: ColorScheme) -> Color {
        colorScheme == .dark
            ? color(hex: darkRimTopHex, opacity: darkRimTopOpacity)
            : color(hex: lightRimTopHex, opacity: lightRimTopOpacity)
    }

    static func rimBottomColor(for colorScheme: ColorScheme) -> Color {
        colorScheme == .dark
            ? color(hex: darkRimBottomHex, opacity: darkRimBottomOpacity)
            : color(hex: lightRimBottomHex, opacity: lightRimBottomOpacity)
    }

    static func shadowColor(for colorScheme: ColorScheme) -> Color {
        colorScheme == .dark
            ? color(hex: darkShadowHex, opacity: darkShadowOpacity)
            : color(hex: lightShadowHex, opacity: lightShadowOpacity)
    }

    static func solidBorderColor(for colorScheme: ColorScheme) -> Color {
        colorScheme == .dark
            ? color(hex: darkSolidBorderHex)
            : color(hex: lightSolidBorderHex)
    }
}

/// Shared motion and styling constants for `LioFloatingTabBar` (Wave U1), kept cross-platform for unit testing.
public enum LioFloatingTabBarMotion {
    public static let activePillID = "lio.tab.active"
    /// Snappy local capsule glide (`0.22s`) while `router.tab` switches instantaneously with animations disabled.
    public static let springResponse: Double = 0.22
    public static let springDamping: Double = 0.78
    public static let activeRimWidth: CGFloat = 0.5
    public static let activeShadowBlur: CGFloat = 5
    public static let haloBreathingCycle: Double = 2.4
    public static let haloRestingScale: CGFloat = 1
    public static let haloPeakScale: CGFloat = 1.045
    public static let haloRestingOpacity: Double = 0.28
    public static let haloPeakOpacity: Double = 0.58

    public static var tabSpring: Animation {
        .spring(response: springResponse, dampingFraction: springDamping)
    }

    public static var haloBreathing: Animation {
        .easeInOut(duration: haloBreathingCycle / 2).repeatForever(autoreverses: true)
    }

    /// Transaction used when changing `$router.tab` so `TabView` switches pages instantaneously
    /// instead of leaking spring animations across the 4-tab hierarchy.
    public static func instantTabTransaction() -> Transaction {
        var transaction = Transaction()
        transaction.disablesAnimations = true
        return transaction
    }

    public static func usesMatchedGeometry(reduceMotion: Bool) -> Bool {
        !reduceMotion
    }

    /// Returns `nil` under Reduce Motion so tab transitions snap directly to their final frame
    /// (aligned with `LioTheme.Motion.animation(_:reduceMotion:)` and `docs/ui.md`).
    public static func selectionAnimation(reduceMotion: Bool) -> Animation? {
        LioTheme.Motion.animation(tabSpring, reduceMotion: reduceMotion)
    }

    public static func shouldBreatheHalo(selected: Bool, reduceMotion: Bool, isAppActive: Bool) -> Bool {
        selected && !reduceMotion && isAppActive
    }
}

/// Shared interactive scroll-transition motion metrics for horizontally or vertically scrolling cards.
enum LioScrollCardMotion {
    static let inactiveScale: Double = 0.97
    static let activeScale: Double = 1.0
    static let inactiveOpacity: Double = 0.94
    static let activeOpacity: Double = 1.0

    static func scale(isIdentity: Bool, reduceMotion: Bool) -> Double {
        (isIdentity || reduceMotion) ? activeScale : inactiveScale
    }

    static func opacity(isIdentity: Bool, reduceMotion: Bool) -> Double {
        (isIdentity || reduceMotion) ? activeOpacity : inactiveOpacity
    }
}

private struct LioElevatedCardModifier<S: InsettableShape>: ViewModifier {
    let shape: S
    let padding: CGFloat?

    @Environment(\.colorScheme) private var colorScheme
    @Environment(\.accessibilityReduceTransparency) private var reduceTransparency

    func body(content: Content) -> some View {
        if let padding {
            styled(content.padding(padding))
        } else {
            styled(content)
        }
    }

    @ViewBuilder
    private func styled<V: View>(_ base: V) -> some View {
        if reduceTransparency {
            base
                .background(LioElevatedCardPalette.fillColor(for: colorScheme, reduceTransparency: true), in: shape)
                .overlay {
                    shape.strokeBorder(
                        LioElevatedCardPalette.solidBorderColor(for: colorScheme),
                        lineWidth: LioElevatedCardPalette.solidBorderWidth
                    )
                    .allowsHitTesting(false)
                    .accessibilityHidden(true)
                }
        } else {
            base
                .background {
                    shape
                        .fill(LioElevatedCardPalette.fillColor(for: colorScheme, reduceTransparency: false))
                        .shadow(
                            color: LioElevatedCardPalette.shadowColor(for: colorScheme),
                            radius: LioElevatedCardPalette.shadowBlur,
                            y: LioElevatedCardPalette.shadowYOffset
                        )
                }
                .overlay {
                    shape.strokeBorder(
                        LinearGradient(
                            colors: [
                                LioElevatedCardPalette.rimTopColor(for: colorScheme),
                                LioElevatedCardPalette.rimBottomColor(for: colorScheme)
                            ],
                            startPoint: .top,
                            endPoint: .bottom
                        ),
                        lineWidth: LioElevatedCardPalette.rimWidth
                    )
                    .allowsHitTesting(false)
                    .accessibilityHidden(true)
                }
        }
    }
}

public extension View {
    /// Applies the Wave U1 Layer-1 elevated translucent glass card surface (`surface` @ 0.88 in Light,
    /// deep violet night @ 0.88 in Dark) with automatic opaque fallback for Reduce Transparency.
    func lioElevatedCard(cornerRadius: CGFloat = LioTheme.Radius.card, padding: CGFloat? = nil) -> some View {
        modifier(
            LioElevatedCardModifier(
                shape: RoundedRectangle(cornerRadius: cornerRadius, style: .continuous),
                padding: padding
            )
        )
    }

    /// Shape-generic variant of `.lioElevatedCard(cornerRadius:padding:)`, e.g. for `Capsule()`.
    func lioElevatedCard<S: InsettableShape>(_ shape: S, padding: CGFloat? = nil) -> some View {
        modifier(LioElevatedCardModifier(shape: shape, padding: padding))
    }
}
