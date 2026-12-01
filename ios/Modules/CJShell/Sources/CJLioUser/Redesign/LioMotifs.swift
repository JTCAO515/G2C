import SwiftUI

public enum LioPressElement: Sendable {
    case seal, hostCard
}

public enum LioWakeElement: Sendable {
    case eyes, avatar
}

public enum LioUnrollElement: Sendable {
    case stop, line
}

extension View {
    /// Change the trigger for a new confirmation. Restored views start at rest.
    public func lioPress<Trigger: Equatable & Sendable>(trigger: Trigger, element: LioPressElement = .seal) -> some View {
        modifier(LioPress(trigger: trigger, element: element))
    }

    /// Change the trigger for a wake event. The eyes send the haptic if both elements are used.
    public func lioWake<Trigger: Equatable & Sendable>(trigger: Trigger, element: LioWakeElement = .eyes) -> some View {
        modifier(LioWake(trigger: trigger, element: element))
    }

    /// Use index zero for the line and the zero-based stop index for a stop.
    /// Supply the preceding days' cumulative duration for a later day.
    public func lioUnroll(index: Int, total: Int, element: LioUnrollElement = .stop,
                          active: Bool = true, precedingDays: Duration = .zero) -> some View {
        modifier(LioUnroll(index: index, total: total, element: element,
                           active: active, precedingDays: precedingDays))
    }

    /// Turn one view over and keep its text facing the reader.
    public func lioFlip(isFlipped: Bool) -> some View {
        modifier(LioFlip<Never>(isFlipped: isFlipped, back: nil))
    }

    /// Swap card faces at the edge of the turn, or fade between them with Reduce Motion.
    public func lioFlip<Back: View>(isFlipped: Bool, @ViewBuilder back: () -> Back) -> some View {
        modifier(LioFlip(isFlipped: isFlipped, back: back()))
    }
}

enum LioMotif: CaseIterable {
    case press, wake, unroll, flip

    enum Rendering: Equatable {
        case spatial, immediate, crossfade
    }

    func rendering(reduceMotion: Bool) -> Rendering {
        guard reduceMotion else { return .spatial }
        return self == .flip ? .crossfade : .immediate
    }
}

private struct LioPress<Trigger: Equatable & Sendable>: ViewModifier {
    typealias Timing = LioTheme.Motion.Press

    let trigger: Trigger
    let element: LioPressElement
    @Environment(\.accessibilityReduceMotion) private var reduceMotion
    @Environment(\.lioHaptics) private var haptics
    @State private var event = 0
    @State private var hapticEvent = 0

    func body(content: Content) -> some View {
        Group {
            if LioMotif.press.rendering(reduceMotion: reduceMotion) == .immediate {
                content
            } else if element == .seal {
                content.keyframeAnimator(initialValue: Frame(), trigger: trigger) { view, frame in
                    view.scaleEffect(frame.scale)
                        .rotationEffect(.degrees(frame.rotation))
                        .opacity(frame.opacity)
                } keyframes: { _ in
                    KeyframeTrack(\.scale) {
                        MoveKeyframe(Timing.startScale)
                        CubicKeyframe(Timing.impactScale, duration: Timing.impactTime)
                        CubicKeyframe(Timing.reboundScale, duration: Timing.reboundTime - Timing.impactTime)
                        CubicKeyframe(1, duration: Timing.duration - Timing.reboundTime)
                    }
                    KeyframeTrack(\.rotation) {
                        // LioSeal already provides the resting -5°.
                        MoveKeyframe(Timing.startRotation - Timing.endRotation)
                        LinearKeyframe(0, duration: Timing.duration)
                    }
                    KeyframeTrack(\.opacity) {
                        MoveKeyframe(0)
                        LinearKeyframe(1, duration: Timing.impactTime)
                    }
                }
            } else {
                content.keyframeAnimator(initialValue: CGFloat(1), trigger: trigger) { view, scale in
                    view.scaleEffect(scale)
                } keyframes: { _ in
                    LinearKeyframe(1, duration: Timing.hostDelay)
                    CubicKeyframe(Timing.hostScale, duration: Timing.hostDuration / 2)
                    CubicKeyframe(1, duration: Timing.hostDuration / 2)
                }
            }
        }
        .onChange(of: trigger) { _, _ in
            if element == .seal { event += 1 }
        }
        .task(id: event) {
            guard hapticEvent != event else { return }
            hapticEvent = event
            do {
                try await playLioPressHaptics(reduceMotion: reduceMotion, haptics: haptics)
            } catch is CancellationError {
                // A fresh confirmation or disappearance cancels this cue.
            } catch {
                assertionFailure("Unexpected press timer error: \(error)")
            }
        }
    }

    private struct Frame {
        var scale: CGFloat = 1
        var rotation = 0.0
        var opacity = 1.0
    }
}

// The presentation and injected-haptics test use the same cue.
@MainActor
func playLioPressHaptics(reduceMotion: Bool, haptics: LioHaptics) async throws {
    typealias Timing = LioTheme.Motion.Press
    if LioMotif.press.rendering(reduceMotion: reduceMotion) == .spatial {
        try await Task.sleep(for: .seconds(Timing.impactTime))
        haptics.play(.pressDown)
        try await Task.sleep(for: .seconds(Timing.duration + Timing.successDelay - Timing.impactTime))
    }
    haptics.play(.pressDone)
}

private struct LioWake<Trigger: Equatable & Sendable>: ViewModifier {
    typealias Timing = LioTheme.Motion.Wake

    let trigger: Trigger
    let element: LioWakeElement
    @Environment(\.accessibilityReduceMotion) private var reduceMotion
    @Environment(\.lioHaptics) private var haptics

    func body(content: Content) -> some View {
        Group {
            if LioMotif.wake.rendering(reduceMotion: reduceMotion) == .immediate {
                content
            } else if element == .eyes {
                content.keyframeAnimator(initialValue: CGFloat(1), trigger: trigger) { view, scale in
                    view.scaleEffect(x: 1, y: scale)
                } keyframes: { _ in
                    CubicKeyframe(Timing.closedScale, duration: Timing.blinkPhase)
                    CubicKeyframe(1, duration: Timing.blinkPhase)
                    LinearKeyframe(1, duration: Timing.rest)
                    CubicKeyframe(Timing.closedScale, duration: Timing.blinkPhase)
                    CubicKeyframe(1, duration: Timing.blinkPhase)
                    LinearKeyframe(1, duration: Timing.rest)
                }
            } else {
                content.keyframeAnimator(initialValue: CGFloat(1), trigger: trigger) { view, scale in
                    view.scaleEffect(scale)
                } keyframes: { _ in
                    MoveKeyframe(Timing.avatarScale)
                    SpringKeyframe(1, duration: Timing.avatarDuration,
                                   spring: Spring(duration: Timing.avatarDuration, bounce: Timing.avatarBounce))
                }
            }
        }
        .onChange(of: trigger) { _, _ in
            if element == .eyes { haptics.play(.wake) }
        }
    }
}

private struct LioUnroll: ViewModifier {
    typealias Timing = LioTheme.Motion.Unroll

    let index: Int
    let total: Int
    let element: LioUnrollElement
    let active: Bool
    let precedingDays: Duration
    @Environment(\.accessibilityReduceMotion) private var reduceMotion
    @State private var shown = false

    func body(content: Content) -> some View {
        let immediate = !active || LioMotif.unroll.rendering(reduceMotion: reduceMotion) == .immediate
        let presented = shown || immediate
        Group {
            if element == .line {
                content.scaleEffect(x: 1, y: presented ? 1 : 0, anchor: .top)
            } else {
                content.opacity(presented ? 1 : 0)
                    .offset(y: presented ? 0 : Timing.stopOffset)
            }
        }
        .task(id: immediate) {
            guard !shown else { return }
            if immediate {
                withAnimation(nil) { shown = true }
                return
            }
            let delay = (precedingDays > .zero ? precedingDays + Timing.dayGap : .zero)
                + (element == .stop ? Timing.stopInterval * index : .zero)
            do {
                if delay > .zero { try await Task.sleep(for: delay) }
                try Task.checkCancellation()
                let animation = element == .line ? .linear(duration: Timing.lineDuration(total: total)) : Timing.stopSpring
                withAnimation(animation) { shown = true }
            } catch is CancellationError {
                // Off-screen and restored stops are already at their terminal state.
                withAnimation(nil) { shown = true }
            } catch {
                assertionFailure("Unexpected unroll timer error: \(error)")
            }
        }
    }
}

private struct LioFlip<Back: View>: ViewModifier {
    typealias Timing = LioTheme.Motion.Flip

    let isFlipped: Bool
    let back: Back?
    @Environment(\.accessibilityReduceMotion) private var reduceMotion
    @Environment(\.lioHaptics) private var haptics

    func body(content: Content) -> some View {
        Group {
            if LioMotif.flip.rendering(reduceMotion: reduceMotion) == .crossfade {
                if let back {
                    ZStack {
                        content.opacity(isFlipped ? 0 : 1)
                            .accessibilityHidden(isFlipped).allowsHitTesting(!isFlipped)
                        back.opacity(isFlipped ? 1 : 0)
                            .accessibilityHidden(!isFlipped).allowsHitTesting(isFlipped)
                    }
                    .animation(Timing.fade, value: isFlipped)
                } else {
                    content
                }
            } else {
                LioFlipFaces(front: content, back: back, angle: isFlipped ? Timing.endAngle : 0)
                    .animation(Timing.spring, value: isFlipped)
            }
        }
        .onChange(of: isFlipped) { _, _ in haptics.play(.flip) }
    }
}

private struct LioFlipFaces<Front: View, Back: View>: View, Animatable {
    let front: Front
    let back: Back?
    nonisolated var angle: Double

    nonisolated var animatableData: Double {
        get { angle }
        set { angle = newValue }
    }

    var body: some View {
        let showsBack = angle >= LioTheme.Motion.Flip.midpoint
        Group {
            if showsBack, let back { back } else { front }
        }
        .rotation3DEffect(.degrees(showsBack ? angle - LioTheme.Motion.Flip.endAngle : angle),
                          axis: (x: 0, y: 1, z: 0), perspective: LioTheme.Motion.Flip.perspective)
    }
}
