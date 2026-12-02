enum LioWakeCeremonyStage: Equatable {
    case dotting, waking, greeting

    func visible(reduceMotion: Bool) -> Self {
        reduceMotion ? .greeting : self
    }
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
    @State private var showSkip = false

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
                instructions {
                    stamp {
                        eye(.left)
                        eye(.right)
                    }
                }
                .frame(maxWidth: .infinity, minHeight: minimumHeight)
                .contentShape(Rectangle())
            }
            .buttonStyle(.plain)
            .accessibilityLabel(LioWakeCopy.activate(language))
            .accessibilityIdentifier("lio.wake.activate")
            .disabled(visibleStage != .dotting)
        } else {
            VStack(spacing: LioTheme.Spacing.md) {
                instructions {
                    stamp {
                        eyeButton(.left)
                        eyeButton(.right)
                    }
                }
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
            Text(LioWakeCopy.title.en)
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

    private func eye(_ side: Eye) -> some View {
        LioWakeEye(isOpen: dotted.contains(side), blinking: blinking)
            .accessibilityHidden(true)
    }

    private var greeting: some View {
        VStack(spacing: LioTheme.Spacing.sm) {
            LioPortrait(size: Style.portraitSize).padding(.bottom, LioTheme.Spacing.sm)
            Text(LioWakeCopy.greeting.en)
                .lioTypeface(.displayEN)
            Text(LioWakeCopy.greeting.zh)
                .lioTypeface(.hanziTitle)
        }
        .multilineTextAlignment(.center)
        .foregroundStyle(LioTheme.ink)
        .padding(LioTheme.Spacing.lg)
        .accessibilityElement(children: .ignore)
        .accessibilityLabel(language.text(LioWakeCopy.greeting.en, LioWakeCopy.greeting.zh))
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
