import SwiftUI

/// Shared numeric transition timing and accessibility gating (Wave U1).
public enum LioNumericTypography {
    public static let transitionDuration: Double = 0.22

    public static func usesNumericTransition(reduceMotion: Bool) -> Bool {
        !reduceMotion
    }

    public static func transitionAnimation(reduceMotion: Bool) -> Animation? {
        LioTheme.Motion.animation(.easeOut(duration: transitionDuration), reduceMotion: reduceMotion)
    }
}

/// Tabular-digit numeric text with smooth mechanical rolling transitions when Reduce Motion is off.
/// Use for prices, countdowns, flight numbers, train codes, data allowances, and tax refund amounts.
public struct LioMonospacedNumericText: View {
    public let text: String
    public let countsDown: Bool

    @Environment(\.accessibilityReduceMotion) private var reduceMotion

    public init(_ text: String, countsDown: Bool = false) {
        self.text = text
        self.countsDown = countsDown
    }

    public var body: some View {
        Text(verbatim: text)
            .lioNumericStyle(value: text, countsDown: countsDown)
    }
}

private struct LioNumericStyleModifier: ViewModifier {
    let countsDown: Bool
    @Environment(\.accessibilityReduceMotion) private var reduceMotion

    func body(content: Content) -> some View {
        if LioNumericTypography.usesNumericTransition(reduceMotion: reduceMotion) {
            content
                .monospacedDigit()
                .contentTransition(.numericText(countsDown: countsDown))
        } else {
            content
                .monospacedDigit()
                .contentTransition(.identity)
        }
    }
}

private struct LioAnimatedNumericStyleModifier<Value: Equatable>: ViewModifier {
    let value: Value
    let countsDown: Bool
    @Environment(\.accessibilityReduceMotion) private var reduceMotion

    func body(content: Content) -> some View {
        if LioNumericTypography.usesNumericTransition(reduceMotion: reduceMotion) {
            content
                .monospacedDigit()
                .contentTransition(.numericText(countsDown: countsDown))
                .animation(LioNumericTypography.transitionAnimation(reduceMotion: false), value: value)
        } else {
            content
                .monospacedDigit()
                .contentTransition(.identity)
        }
    }
}

public extension View {
    /// Applies tabular monospaced digits and `.contentTransition(.numericText())` (disabled under Reduce Motion).
    func lioNumericStyle(countsDown: Bool = false) -> some View {
        modifier(LioNumericStyleModifier(countsDown: countsDown))
    }

    /// Applies tabular monospaced digits with an animated `.contentTransition(.numericText())` keyed to `value`.
    func lioNumericStyle<Value: Equatable>(value: Value, countsDown: Bool = false) -> some View {
        modifier(LioAnimatedNumericStyleModifier(value: value, countsDown: countsDown))
    }
}
