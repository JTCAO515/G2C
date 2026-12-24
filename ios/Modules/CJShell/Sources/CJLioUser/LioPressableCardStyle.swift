import SwiftUI

/// Physical press metrics for `LioPressableCardStyle` (Wave U1), exposed for deterministic unit tests.
public enum LioPressableCardMetrics {
    public static let pressedScale: CGFloat = 0.975
    public static let springResponse: Double = 0.24
    public static let springDamping: Double = 0.72
    public static let pressedOpacity: Double = 0.92
    public static let reducedPressedOpacity: Double = 0.84

    public static func scale(isPressed: Bool, reduceMotion: Bool) -> CGFloat {
        (isPressed && !reduceMotion) ? pressedScale : 1
    }

    public static func opacity(isPressed: Bool, reduceMotion: Bool) -> Double {
        guard isPressed else { return 1 }
        return reduceMotion ? reducedPressedOpacity : pressedOpacity
    }

    public static func animation(reduceMotion: Bool) -> Animation? {
        LioTheme.Motion.animation(
            .spring(response: springResponse, dampingFraction: springDamping),
            reduceMotion: reduceMotion
        )
    }
}

/// Unified physical press feedback for interactive cards across Toolkit, Trips, Picks, Me, and Commerce.
/// - Normal motion: subtle `0.975` scale compression with elastic spring rebound (`0.24 / 0.72`).
/// - Reduce Motion: zero scaling; gentle dim-only press state.
/// - Optional semantic haptic cue emitted on press-down (e.g. `.lightTap`).
public struct LioPressableCardStyle: ButtonStyle {
    public let haptic: LioHaptics.Event?

    @Environment(\.accessibilityReduceMotion) private var reduceMotion
    @Environment(\.lioHaptics) private var haptics

    public init(haptic: LioHaptics.Event? = nil) {
        self.haptic = haptic
    }

    public static let card = LioPressableCardStyle()
    public static let hapticCard = LioPressableCardStyle(haptic: .lightTap)

    public func makeBody(configuration: Configuration) -> some View {
        configuration.label
            .scaleEffect(LioPressableCardMetrics.scale(isPressed: configuration.isPressed, reduceMotion: reduceMotion))
            .opacity(LioPressableCardMetrics.opacity(isPressed: configuration.isPressed, reduceMotion: reduceMotion))
            .animation(LioPressableCardMetrics.animation(reduceMotion: reduceMotion), value: configuration.isPressed)
            .onChange(of: configuration.isPressed) { wasPressed, isPressed in
                guard !wasPressed, isPressed, let haptic else { return }
                haptics.prepare(haptic)
                haptics.play(haptic)
            }
    }
}

public extension ButtonStyle where Self == LioPressableCardStyle {
    static var lioPressableCard: LioPressableCardStyle { .card }
    static var lioHapticPressableCard: LioPressableCardStyle { .hapticCard }
}
