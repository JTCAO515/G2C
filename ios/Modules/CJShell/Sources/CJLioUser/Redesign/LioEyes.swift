import SwiftUI

public struct LioEyes: View {
    public enum Direction: CaseIterable, Sendable {
        case left, right, up, down

        fileprivate var unitOffset: CGSize {
            switch self {
            case .left: CGSize(width: -1, height: 0)
            case .right: CGSize(width: 1, height: 0)
            case .up: CGSize(width: 0, height: -1)
            case .down: CGSize(width: 0, height: 1)
            }
        }
    }

    public enum State: Equatable, Sendable {
        case idle, look(Direction), closed, wide
    }

    public enum Size: CaseIterable, Sendable {
        case inline, large

        fileprivate var diameter: CGFloat {
            self == .inline ? LioTheme.Eyes.inlineDiameter : LioTheme.Eyes.largeDiameter
        }
    }

    public enum Palette: CaseIterable, Sendable {
        case ink, onVermilion
    }

    private let state: State
    private let size: Size
    private let palette: Palette

    @Environment(\.accessibilityReduceMotion) private var reduceMotion
    @Environment(\.scenePhase) private var scenePhase
    @SwiftUI.State private var visible = true
    @SwiftUI.State private var lowPower = ProcessInfo.processInfo.isLowPowerModeEnabled
    @SwiftUI.State private var blinkScale: CGFloat = 1

    public init(state: State, size: Size, palette: Palette = .ink) {
        self.state = state
        self.size = size
        self.palette = palette
    }

    public var body: some View {
        #if os(iOS)
        eyes.lioOnScreenChange { visible = $0 }
        #else
        eyes
        #endif
    }

    private var eyes: some View {
        HStack(spacing: size.diameter * LioTheme.Eyes.gapRatio) {
            eye
            eye
        }
        .offset(lookOffset)
        .animation(reduceMotion ? nil : LioTheme.Eyes.look, value: lookOffset)
        .accessibilityHidden(true)
        .onReceive(NotificationCenter.default.publisher(for: .NSProcessInfoPowerStateDidChange)) { _ in
            lowPower = ProcessInfo.processInfo.isLowPowerModeEnabled
        }
        .task(id: blinks) {
            withAnimation(nil) { blinkScale = 1 }
            guard blinks else { return }
            do {
                try await blink()
            } catch is CancellationError {
                // The task is cancelled when the eyes leave the screen or the policy changes.
            } catch {
                assertionFailure("Unexpected blink timer error: \(error)")
            }
        }
    }

    private var lookOffset: CGSize {
        guard case let .look(direction) = state else { return .zero }
        let shift = size.diameter * LioTheme.Eyes.lookOffsetRatio
        return CGSize(width: direction.unitOffset.width * shift, height: direction.unitOffset.height * shift)
    }

    private var eye: some View {
        let diameter = size.diameter
        let foreground = palette == .ink ? LioTheme.ink : LioTheme.onVermilion
        let highlight = palette == .ink ? LioTheme.paper : LioTheme.vermilion
        let glintOffset = diameter * LioTheme.Eyes.glintOffsetRatio
        return Group {
            if state == .closed {
                LioClosedEye()
                    .stroke(foreground, style: StrokeStyle(lineWidth: diameter * LioTheme.Eyes.closedStrokeRatio,
                                                            lineCap: .round))
            } else {
                Circle().fill(foreground)
                    .overlay {
                        Circle().fill(highlight)
                            .frame(width: diameter * LioTheme.Eyes.glintRatio, height: diameter * LioTheme.Eyes.glintRatio)
                            .offset(x: -glintOffset, y: -glintOffset)
                    }
                    .scaleEffect(x: 1, y: blinks ? blinkScale : 1)
                    .scaleEffect(state == .wide ? LioTheme.Eyes.wideScale : 1)
            }
        }
        .frame(width: diameter, height: diameter)
    }

    private var blinks: Bool {
        Self.shouldBlink(state: state, reduceMotion: reduceMotion,
                         visible: visible, active: scenePhase == .active, lowPower: lowPower)
    }

    static func shouldBlink(state: State, reduceMotion: Bool, visible: Bool, active: Bool, lowPower: Bool) -> Bool {
        state == .idle && !reduceMotion && visible && active && !lowPower
    }

    private func blink() async throws {
        try await Task.sleep(for: LioTheme.Eyes.blinkInterval)
        while !Task.isCancelled {
            withAnimation(LioTheme.Eyes.blink) { blinkScale = LioTheme.Eyes.closedScale }
            try await Task.sleep(for: LioTheme.Eyes.blinkPhase)
            withAnimation(LioTheme.Eyes.blink) { blinkScale = 1 }
            try await Task.sleep(for: LioTheme.Eyes.blinkInterval - LioTheme.Eyes.blinkPhase)
        }
    }
}

private struct LioClosedEye: Shape {
    func path(in rect: CGRect) -> Path {
        Path {
            let inset = rect.width * LioTheme.Eyes.closedStrokeRatio / 2
            $0.move(to: CGPoint(x: rect.minX + inset, y: rect.midY))
            $0.addQuadCurve(to: CGPoint(x: rect.maxX - inset, y: rect.midY),
                            control: CGPoint(x: rect.midX, y: rect.maxY - inset))
        }
    }
}

extension LioTheme {
    enum Eyes {
        static let inlineDiameter: CGFloat = 11
        static let largeDiameter: CGFloat = 22
        static let gapRatio: CGFloat = 0.45
        static let glintRatio: CGFloat = 0.27
        static let glintOffsetRatio: CGFloat = 0.18
        static let lookOffsetRatio: CGFloat = 0.27
        static let closedStrokeRatio: CGFloat = 0.16
        static let wideScale: CGFloat = 1.15
        static let closedScale: CGFloat = 0.1
        static let blinkInterval = Duration.milliseconds(3400)
        static let blinkPhase = Duration.milliseconds(120)
        static let blink = Animation.easeInOut(duration: 0.12)
        static let look = Animation.easeOut(duration: 0.25)
    }
}
