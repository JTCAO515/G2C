import SwiftUI

/// Pure timing and accessibility contract for the signature vermilion `LioSeal` press celebration (Wave U3).
public enum LioSealCelebrationMetrics {
    public static let startScale: CGFloat = 1.32
    public static let impactScale: CGFloat = 0.94
    public static let restingScale: CGFloat = 1.0
    public static let pressDuration: Double = 0.42
    public static let glowDuration: Double = 0.52
    public static let peakGlowOpacity: Double = 0.34
    public static let reducedGlowOpacity: Double = 0.14
    public static let glowStartRadius: CGFloat = 8
    public static let glowEndRadius: CGFloat = 46
    public static let hapticEvent: LioHaptics.Event = .pressDone

    public static func usesBounce(reduceMotion: Bool) -> Bool {
        !reduceMotion
    }

    /// Computes stamp scale for normalized progress `[0, 1]`.
    /// Under Reduce Motion, scale stays strictly locked at `1.0` (soft opacity-only appearance).
    public static func scale(progress: Double, reduceMotion: Bool) -> CGFloat {
        guard !reduceMotion else { return restingScale }
        let t = min(max(progress.isFinite ? progress : 1, 0), 1)
        if t < 0.55 {
            let phase = t / 0.55
            return startScale + (impactScale - startScale) * CGFloat(phase)
        } else {
            let phase = (t - 0.55) / 0.45
            return impactScale + (restingScale - impactScale) * CGFloat(phase)
        }
    }

    /// Computes soft ambient glow opacity for normalized progress `[0, 1]`.
    public static func glowOpacity(progress: Double, reduceMotion: Bool) -> Double {
        let t = min(max(progress.isFinite ? progress : 1, 0), 1)
        let peak = reduceMotion ? reducedGlowOpacity : peakGlowOpacity
        if t < 0.25 {
            return peak * (t / 0.25)
        }
        return peak * max(0, 1 - (t - 0.25) / 0.75)
    }

    public static func pressAnimation(reduceMotion: Bool) -> Animation? {
        LioTheme.Motion.animation(
            .spring(response: 0.30, dampingFraction: 0.68),
            reduceMotion: reduceMotion
        )
    }
}

/// Spring transition policy for Me Memory capsules insertion/removal (Wave U3).
public enum LioMemoryCapsuleMotion {
    public static let springResponse: Double = 0.32
    public static let springDamping: Double = 0.78
    public static let insertScale: CGFloat = 0.92

    public static func animation(reduceMotion: Bool) -> Animation? {
        LioTheme.Motion.animation(
            .spring(response: springResponse, dampingFraction: springDamping),
            reduceMotion: reduceMotion
        )
    }

    public static func usesScaleTransition(reduceMotion: Bool) -> Bool {
        !reduceMotion
    }

    public static func transition(reduceMotion: Bool) -> AnyTransition {
        reduceMotion
            ? .opacity
            : .scale(scale: insertScale).combined(with: .opacity)
    }
}

#if os(iOS)
import UIKit

private struct LioSealCelebrationModifier<Trigger: Equatable>: ViewModifier {
    let trigger: Trigger
    let text: String
    let sub: String?
    let accessibilityLabel: String

    @Environment(\.accessibilityReduceMotion) private var reduceMotion
    @Environment(\.lioHaptics) private var haptics
    @State private var visible = false
    @State private var landed = false
    @State private var glowOpacity: Double = 0
    @State private var hideTask: Task<Void, Never>?

    func body(content: Content) -> some View {
        content
            .overlay(alignment: .topTrailing) {
                if visible {
                    ZStack {
                        Circle()
                            .fill(
                                RadialGradient(
                                    colors: [
                                        LioTheme.seal.opacity(glowOpacity),
                                        LioTheme.seal.opacity(0)
                                    ],
                                    center: .center,
                                    startRadius: LioSealCelebrationMetrics.glowStartRadius,
                                    endRadius: LioSealCelebrationMetrics.glowEndRadius
                                )
                            )
                            .frame(width: 92, height: 92)
                            .accessibilityHidden(true)

                        LioSeal(text, sub: sub, style: .solid, size: .medium, accessibilityLabel: accessibilityLabel)
                            .scaleEffect(
                                LioSealCelebrationMetrics.usesBounce(reduceMotion: reduceMotion)
                                    ? (landed ? LioSealCelebrationMetrics.restingScale : LioSealCelebrationMetrics.startScale)
                                    : LioSealCelebrationMetrics.restingScale
                            )
                            .opacity(landed ? 0.96 : 0)
                            .accessibilityHidden(true)
                    }
                    .padding(.top, 8)
                    .padding(.trailing, 10)
                    .allowsHitTesting(false)
                    .accessibilityHidden(true)
                    .transition(.opacity)
                }
            }
            .onChange(of: trigger) { _, _ in
                playCelebration()
            }
            .onDisappear {
                hideTask?.cancel()
                hideTask = nil
            }
    }

    private func playCelebration() {
        hideTask?.cancel()
        haptics.prepare(LioSealCelebrationMetrics.hapticEvent)
        haptics.play(LioSealCelebrationMetrics.hapticEvent)
        if !accessibilityLabel.isEmpty {
            UIAccessibility.post(notification: .announcement, argument: accessibilityLabel)
        }

        visible = true
        landed = false
        glowOpacity = 0

        if reduceMotion {
            withAnimation(.easeOut(duration: 0.22)) {
                landed = true
                glowOpacity = LioSealCelebrationMetrics.reducedGlowOpacity
            }
        } else {
            withAnimation(LioSealCelebrationMetrics.pressAnimation(reduceMotion: false)) {
                landed = true
            }
            withAnimation(.easeOut(duration: 0.16)) {
                glowOpacity = LioSealCelebrationMetrics.peakGlowOpacity
            }
            withAnimation(.easeOut(duration: LioSealCelebrationMetrics.glowDuration).delay(0.16)) {
                glowOpacity = 0
            }
        }

        hideTask = Task { @MainActor in
            try? await Task.sleep(for: .milliseconds(950))
            guard !Task.isCancelled else { return }
            withAnimation(.easeOut(duration: 0.24)) {
                landed = false
                glowOpacity = 0
            }
            try? await Task.sleep(for: .milliseconds(260))
            guard !Task.isCancelled else { return }
            visible = false
        }
    }
}

public extension View {
    /// Displays a brief, restrained vermilion `LioSeal` press celebration with soft glow fade
    /// and `.pressDone` haptic whenever `trigger` changes. Degrades to gentle opacity-only under Reduce Motion.
    func lioSealCelebration<Trigger: Equatable>(
        trigger: Trigger,
        text: String = "已定",
        sub: String? = "DONE",
        accessibilityLabel: String = "Done"
    ) -> some View {
        modifier(
            LioSealCelebrationModifier(
                trigger: trigger,
                text: text,
                sub: sub,
                accessibilityLabel: accessibilityLabel
            )
        )
    }
}
#endif
