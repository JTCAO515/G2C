enum LioWakeCeremonyStage: Equatable {
    case dotting, waking, greeting

    func visible(reduceMotion: Bool) -> Self {
        reduceMotion ? .greeting : self
    }
}

/// Build 60 feedback (JT 2026-12-03): the eyes that are dotted are the lion's own. Four bundled frames of the
/// lion-dance head: asleep, one eye dotted, both dotted, awake and smiling.
enum LioWakeLionFrame: CaseIterable, Sendable {
    case closed, half, open, smile

    /// The frame's id in the redesign asset manifest.
    var assetID: String {
        switch self {
        case .closed: "lio.eyes.closed"
        case .half: "lio.eyes.half"
        case .open: "lio.eyes.open"
        case .smile: "lio.eyes.smile"
        }
    }

    /// One dotted eye half opens them, two open them; a blink goes back through half open; then the smile stays.
    static func showing(dotted: Int, blinking: Bool, smiling: Bool) -> Self {
        if smiling { return .smile }
        if dotted <= 0 { return .closed }
        if dotted == 1 || blinking { return .half }
        return .open
    }

    /// Where each eye sits in the square frame, as a share of its side (measured on the 1024 px artwork).
    static let leftEye = (x: 0.31, y: 0.62)
    static let rightEye = (x: 0.69, y: 0.62)
}

#if os(iOS)
import SwiftUI

extension LioTheme {
    fileprivate enum WakeCeremony {
        static let stampSize: CGFloat = 136
        static let stampRadius: CGFloat = 16
        static let stampLine: CGFloat = 4
        static let eyeSize: CGFloat = 46
        static let eyeSpacing: CGFloat = 14
        static let portraitSize: CGFloat = 104
        static let lionSize: CGFloat = 200
        static let lionEyeTarget: CGFloat = 64
        static let rippleDiameter: CGFloat = 24
        static let pupil = Color(red: 23 / 255, green: 18 / 255, blue: 14 / 255)
        static let iris = Color(red: 217 / 255, green: 164 / 255, blue: 65 / 255)
    }
}

extension LioTheme.Motion {
    fileprivate static let wakeCeremonyOfferSkip = Duration.seconds(3)
    fileprivate static let wakeCeremonyPreBlink = Duration.milliseconds(500)
    fileprivate static let wakeCeremonyBlink = Duration.milliseconds(120)
    fileprivate static let wakeCeremonyPostBlink = Duration.milliseconds(1300)
    fileprivate static let wakeCeremonyGreetingRise = Duration.milliseconds(200)
    fileprivate static let wakeCeremonyGreeting = Duration.milliseconds(1200)
    fileprivate static let wakeCeremonyOpen = Animation.spring(duration: 0.45, bounce: 0.2)
    fileprivate static let wakeCeremonyRipple = Animation.easeOut(duration: 0.65)
}

public extension View {
    /// Interposes the ceremony before the signed-in home first mounts.
    @ViewBuilder func lioWakeCeremony(
        enabled: Bool, language: LioLanguage, scope: LioWakeReceipt.Scope?, isCurrent: @escaping (LioWakeReceipt.Scope) -> Bool
    ) -> some View {
        if enabled, let scope {
            LioWakeGate(language: language, scope: scope, isCurrent: isCurrent, home: self)
                .id(scope)
        } else {
            self
        }
    }
}

private struct LioWakeGate<Home: View>: View {
    let language: LioLanguage
    let scope: LioWakeReceipt.Scope
    let isCurrent: (LioWakeReceipt.Scope) -> Bool
    let home: Home
    @State private var finishedHere = false

    private let receipt = LioWakeReceipt()

    var body: some View {
        if !finishedHere && receipt.shouldPresent(for: scope, enabled: true) {
            LioWakeCeremonyView(language: language) {
                guard isCurrent(scope) else { return }
                receipt.complete(for: scope)
                finishedHere = true
            }
        } else {
            home
        }
    }
}

struct LioWakeCeremonyView: View {
    private enum Eye: Hashable {
        case left, right

        var identifier: String {
            switch self {
            case .left: "lio.wake.leftEye"
            case .right: "lio.wake.rightEye"
            }
        }

        func label(_ language: LioLanguage) -> String {
            switch self {
            case .left: LioWakeCopy.leftEye(language)
            case .right: LioWakeCopy.rightEye(language)
            }
        }
    }

    let language: LioLanguage
    let complete: () -> Void
    @Environment(\.accessibilityReduceMotion) private var reduceMotion
    @Environment(\.accessibilityVoiceOverEnabled) private var voiceOver
    @Environment(\.lioHaptics) private var haptics
    @State private var stage: LioWakeCeremonyStage = .dotting
    @State private var dotted: Set<Eye> = []
    @State private var blinking = false
    @State private var smiling = false
    @State private var showSkip = false

    /// The four frames, or nil when the build does not carry all of them: the drawn stamp is shown instead.
    private static let lionFrames: [LioWakeLionFrame: Image]? = {
        var frames: [LioWakeLionFrame: Image] = [:]
        for frame in LioWakeLionFrame.allCases {
            guard let image = LioRedesignAssets.image(id: frame.assetID) else { return nil }
            frames[frame] = image
        }
        return frames
    }()

    private typealias Style = LioTheme.WakeCeremony
    private typealias Motion = LioTheme.Motion
    private var visibleStage: LioWakeCeremonyStage { stage.visible(reduceMotion: reduceMotion) }
    private var skipTimer: Int? { visibleStage == .dotting && !voiceOver ? dotted.count : nil }

    var body: some View {
        GeometryReader { geometry in
            ScrollView {
                ZStack {
                    if visibleStage == .greeting {
                        greeting
                            .transition(.asymmetric(insertion: .offset(y: LioTheme.Spacing.sm).combined(with: .opacity),
                                                    removal: .identity))
                    } else {
                        dotting(minimumHeight: geometry.size.height)
                            .transition(.asymmetric(insertion: .identity,
                                removal: .scale(scale: 0.8).combined(with: .offset(y: -LioTheme.Spacing.lg)).combined(with: .opacity)))
                    }
                }
                .frame(maxWidth: .infinity, minHeight: geometry.size.height)
            }
            .scrollBounceBehavior(.basedOnSize)
        }
        .background(LioTheme.paper.ignoresSafeArea())
        .task(id: visibleStage) { await playVisibleStage(visibleStage) }
        .task(id: skipTimer) {
            guard skipTimer != nil else { return }
            do { try await Task.sleep(for: Motion.wakeCeremonyOfferSkip) } catch { return }
            showSkip = true
        }
    }

    private var skipVisible: Bool { showSkip && visibleStage == .dotting }

    @ViewBuilder private func dotting(minimumHeight: CGFloat) -> some View {
        if voiceOver {
            Button { dot([.left, .right]) } label: {
                instructions { figure(interactive: false) }
                .frame(maxWidth: .infinity, minHeight: minimumHeight)
                .contentShape(Rectangle())
            }
            .buttonStyle(.plain)
            .accessibilityLabel(LioWakeCopy.activate(language))
            .accessibilityIdentifier("lio.wake.activate")
            .disabled(visibleStage != .dotting)
        } else {
            VStack(spacing: LioTheme.Spacing.md) {
                instructions { figure(interactive: true) }
                Button(action: complete) {
                    Text(LioWakeCopy.skip(language))
                        .lioTypeface(.secondary)
                        .foregroundStyle(LioTheme.inkSecondary)
                        .frame(minWidth: 44, minHeight: 44)
                        .contentShape(Rectangle())
                }
                .buttonStyle(.plain)
                .opacity(skipVisible ? 1 : 0)
                .allowsHitTesting(skipVisible)
                .accessibilityHidden(!skipVisible)
                .accessibilityIdentifier("lio.wake.skip")
            }
        }
    }

    private func instructions<Stamp: View>(@ViewBuilder stamp: () -> Stamp) -> some View {
        VStack(spacing: LioTheme.Spacing.sm) {
            stamp().padding(.bottom, LioTheme.Spacing.md)
            Text(LioWakeCopy.title.zh)
                .lioTypeface(.hanziTitle)
                .foregroundStyle(LioTheme.ink)
            Text(language == .chinese ? LioWakeCopy.title.en : LioWakeCopy.title(language))
                .lioTypeface(.secondary)
                .foregroundStyle(LioTheme.inkSecondary)
            Text(LioWakeCopy.guidance(language))
                .lioTypeface(.meta)
                .foregroundStyle(LioTheme.inkSecondary)
        }
        .multilineTextAlignment(.center)
        .fixedSize(horizontal: false, vertical: true)
        .padding(LioTheme.Spacing.lg)
    }

    /// The lion's head with a target over each eye; without the bundled frames, the drawn stamp and its two eyes.
    @ViewBuilder private func figure(interactive: Bool) -> some View {
        if let frames = Self.lionFrames {
            let shown = LioWakeLionFrame.showing(dotted: dotted.count, blinking: blinking, smiling: smiling)
            ZStack {
                ForEach(LioWakeLionFrame.allCases, id: \.self) { frame in
                    frames[frame]?
                        .resizable()
                        .scaledToFit()
                        .opacity(frame == shown ? 1 : 0)
                }
                ForEach([Eye.left, .right], id: \.self) { side in
                    let place = side == .left ? LioWakeLionFrame.leftEye : LioWakeLionFrame.rightEye
                    Group {
                        if interactive { eyeButton(side) } else { eye(side) }
                    }
                    .position(x: Style.lionSize * place.x, y: Style.lionSize * place.y)
                }
            }
            .frame(width: Style.lionSize, height: Style.lionSize)
            .animation(Motion.micro, value: shown)
        } else {
            stamp {
                if interactive {
                    eyeButton(.left)
                    eyeButton(.right)
                } else {
                    eye(.left)
                    eye(.right)
                }
            }
        }
    }

    private func stamp<Eyes: View>(@ViewBuilder eyes: () -> Eyes) -> some View {
        HStack(spacing: Style.eyeSpacing, content: eyes)
            .frame(width: Style.stampSize, height: Style.stampSize)
            .background {
                RoundedRectangle(cornerRadius: Style.stampRadius)
                    .strokeBorder(LioTheme.seal, lineWidth: Style.stampLine)
            }
    }

    private func eyeButton(_ side: Eye) -> some View {
        Button { dot([side]) } label: {
            eye(side)
                .contentShape(Rectangle())
        }
        .buttonStyle(.plain)
        .accessibilityLabel(side.label(language))
        .accessibilityIdentifier(side.identifier)
        .disabled(dotted.contains(side) || visibleStage != .dotting)
    }

    @ViewBuilder private func eye(_ side: Eye) -> some View {
        if Self.lionFrames != nil {
            LioWakeEyeTarget(isOpen: dotted.contains(side))
                .accessibilityHidden(true)
        } else {
            LioWakeEye(isOpen: dotted.contains(side), blinking: blinking)
                .accessibilityHidden(true)
        }
    }

    private var greeting: some View {
        VStack(spacing: LioTheme.Spacing.sm) {
            LioPortrait(size: Style.portraitSize).padding(.bottom, LioTheme.Spacing.sm)
            Text(language == .chinese ? LioWakeCopy.greeting.en : LioWakeCopy.greeting(language))
                .lioTypeface(.displayEN)
            Text(LioWakeCopy.greeting.zh)
                .lioTypeface(.hanziTitle)
        }
        .multilineTextAlignment(.center)
        .foregroundStyle(LioTheme.ink)
        .padding(LioTheme.Spacing.lg)
        .accessibilityElement(children: .ignore)
        .accessibilityLabel(LioWakeCopy.greeting(language))
        .accessibilityIdentifier("lio.wake.greeting")
    }

    private func dot(_ eyes: Set<Eye>) {
        guard visibleStage == .dotting, !eyes.isSubset(of: dotted) else { return }
        dotted.formUnion(eyes)
        showSkip = false
        haptics.play(.wake)
        if dotted.count == 2 { stage = .waking }
    }

    private func playVisibleStage(_ step: LioWakeCeremonyStage) async {
        do {
            switch step {
            case .dotting:
                return
            case .waking:
                try await Task.sleep(for: Motion.wakeCeremonyPreBlink)
                for _ in 0..<2 {
                    blinking = true
                    try await Task.sleep(for: Motion.wakeCeremonyBlink)
                    blinking = false
                    try await Task.sleep(for: Motion.wakeCeremonyBlink)
                }
                smiling = true
                try await Task.sleep(for: Motion.wakeCeremonyPostBlink)
                withAnimation(Motion.change) { stage = .greeting }
            case .greeting:
                if !reduceMotion { try await Task.sleep(for: Motion.wakeCeremonyGreetingRise) }
                try await Task.sleep(for: Motion.wakeCeremonyGreeting)
                complete()
            }
        } catch { return } // Task.sleep cancellation retires the stage.
    }
}

/// The place to touch over one of the lion's eyes: nothing is drawn until it is dotted, then the seal-red ripple.
private struct LioWakeEyeTarget: View {
    let isOpen: Bool
    @State private var rippleExpanded = false

    private typealias Style = LioTheme.WakeCeremony

    var body: some View {
        ZStack {
            Color.clear
            if isOpen {
                Circle()
                    .fill(LioTheme.seal)
                    .frame(width: Style.rippleDiameter, height: Style.rippleDiameter)
                    .scaleEffect(rippleExpanded ? 2.3 : 0.3)
                    .opacity(rippleExpanded ? 0 : 0.95)
                    .onAppear { withAnimation(LioTheme.Motion.wakeCeremonyRipple) { rippleExpanded = true } }
            }
        }
        .frame(width: Style.lionEyeTarget, height: Style.lionEyeTarget)
    }
}

private struct LioWakeEye: View {
    let isOpen: Bool
    let blinking: Bool
    @State private var rippleExpanded = false

    private typealias Style = LioTheme.WakeCeremony
    private typealias Motion = LioTheme.Motion

    var body: some View {
        ZStack {
            lid
                .opacity(isOpen ? 0 : 1)
                .animation(Motion.wakeCeremonyOpen, value: isOpen)
            iris
                .opacity(isOpen ? 1 : 0)
                .scaleEffect(x: 1, y: isOpen ? 1 : 0.1)
                .animation(Motion.wakeCeremonyOpen, value: isOpen)
                .scaleEffect(x: 1, y: blinking ? 0.08 : 1)
                .animation(Motion.micro, value: blinking)
            if isOpen {
                Circle()
                    .fill(LioTheme.seal)
                    .frame(width: Style.rippleDiameter, height: Style.rippleDiameter)
                    .scaleEffect(rippleExpanded ? 2.3 : 0.3)
                    .opacity(rippleExpanded ? 0 : 0.95)
                    .onAppear { withAnimation(Motion.wakeCeremonyRipple) { rippleExpanded = true } }
            }
        }
        .frame(width: Style.eyeSize, height: Style.eyeSize)
    }

    private var lid: some View {
        Path { path in
            path.move(to: CGPoint(x: 0, y: Style.eyeSize * 0.42))
            path.addQuadCurve(to: CGPoint(x: Style.eyeSize, y: Style.eyeSize * 0.42),
                              control: CGPoint(x: Style.eyeSize / 2, y: Style.eyeSize * 0.82))
        }
        .stroke(LioTheme.ink, style: StrokeStyle(lineWidth: LioTheme.Spacing.xxs, lineCap: .round))
    }

    private var iris: some View {
        ZStack {
            Circle().fill(Style.pupil)
            disc(LioTheme.onPhoto, proportion: 0.8)
            disc(Style.iris, proportion: 0.6)
            disc(Style.pupil, proportion: 0.44)
            disc(LioTheme.onPhoto, proportion: 0.12)
                .offset(x: -Style.eyeSize * 0.09, y: -Style.eyeSize * 0.09)
        }
        .frame(width: Style.eyeSize, height: Style.eyeSize)
    }

    private func disc(_ color: Color, proportion: CGFloat) -> some View {
        Circle().fill(color)
            .frame(width: Style.eyeSize * proportion, height: Style.eyeSize * proportion)
    }
}
#endif
