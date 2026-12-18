import Foundation

extension LioLaunchMotion {
    /// Only Chat has the portrait that receives the launch seal. Other initial tabs reveal directly.
    static func skipOutsideChat(enabled: Bool, tab: LioTab) {
        if enabled && tab != .chat { played = true }
    }

    /// Shares the existing process-wide latch with the original avatar entrance.
    static func claim(reduceMotion: Bool) -> Bool {
        guard !played else { return false }
        played = true
        return !reduceMotion
    }
}

extension LioTheme.Motion {
    static let launchHold = 0.300
    static let launchLiftEnd = 0.560
    static let launchEnd = 0.900
    static let launchStagger = 0.060
    static let returnAfter: Duration = .seconds(4 * 60 * 60)
    static let returnNod = 0.300
}

#if os(iOS)
import SwiftUI

private enum LioLaunchStage: Comparable {
    case still, lift, reveal, finished
}

private struct LioLaunchStageKey: EnvironmentKey {
    static let defaultValue: LioLaunchStage = .finished
}

private struct LioLaunchNodKey: EnvironmentKey {
    static let defaultValue = false
}

private struct LioLaunchPortraitAnchor: PreferenceKey {
    static var defaultValue: Anchor<CGRect>? { nil }

    static func reduce(value: inout Anchor<CGRect>?, nextValue: () -> Anchor<CGRect>?) {
        if let next = nextValue() { value = next }
    }
}

private struct LioRedesignLaunchModifier: ViewModifier {
    let language: LioLanguage
    let tripHome: LioTripHomeStore?

    @Environment(\.scenePhase) private var scenePhase
    @Environment(\.accessibilityReduceMotion) private var reduceMotion
    @State private var stage: LioLaunchStage
    @State private var backgroundAt: ContinuousClock.Instant?
    @State private var nod = false
    @State private var variant: String?

    init(language: LioLanguage, tripHome: LioTripHomeStore?) {
        self.language = language
        self.tripHome = tripHome
        _stage = State(initialValue: LioLaunchMotion.played ? .finished : .still)
    }

    func body(content: Content) -> some View {
        let visibleStage = reduceMotion ? .finished : stage
        content
            .environment(\.lioLaunchStage, visibleStage)
            .environment(\.lioLaunchNod, nod && !reduceMotion)
            .overlayPreferenceValue(LioLaunchPortraitAnchor.self) { anchor in
                if visibleStage != .finished {
                    GeometryReader { geometry in
                        artwork(stage: visibleStage, size: geometry.size, portrait: anchor.map { geometry[$0] })
                    }
                    .ignoresSafeArea(.container)
                    .allowsHitTesting(false)
                    .accessibilityHidden(true)
                }
            }
            .task(id: scenePhase) {
                let clock = ContinuousClock()
                switch scenePhase {
                case .background:
                    backgroundAt = clock.now
                case .active:
                    if let backgroundAt {
                        self.backgroundAt = nil
                        if !reduceMotion, clock.now - backgroundAt > LioTheme.Motion.returnAfter {
                            await playNod(clock)
                        }
                    }
                    if stage == .still { await playLaunch(clock) }
                default:
                    break
                }
            }
    }

    private func artwork(stage: LioLaunchStage, size: CGSize, portrait: CGRect?) -> some View {
        let origin = CGPoint(x: size.width / 2, y: size.height / 2)
        let lifting = stage >= .lift
        let reveal = stage >= .reveal
        return ZStack {
            LioTheme.paper
                .opacity(reveal ? 0 : 1)
                .animation(.easeOut(duration: LioTheme.Motion.launchEnd - LioTheme.Motion.launchLiftEnd), value: reveal)
            Image("LaunchSeal", bundle: .main)
                .scaleEffect(lifting ? 1.16 : 1)
                .position(x: origin.x, y: origin.y - (lifting ? 10 : 0))
                .opacity(lifting ? 0 : 1)
                .animation(.easeOut(duration: LioTheme.Motion.launchLiftEnd - LioTheme.Motion.launchHold), value: lifting)
            if let portrait {
                LioHeadImage(size: portrait.width)
                    .scaleEffect(lifting ? 1 : 2)
                    .position(lifting ? CGPoint(x: portrait.midX, y: portrait.midY) : origin)
                    .opacity(lifting ? 1 : 0)
                    .animation(.spring(response: 0.5, dampingFraction: 0.78), value: lifting)
            }
            if let variant {
                Text(verbatim: variant)
                    .font(LioTheme.display(.title2))
                    .foregroundStyle(LioTheme.ink)
                    .position(x: origin.x, y: origin.y + LioTheme.Spacing.xl * 2)
                    .opacity(stage == .lift ? 1 : 0)
                    .animation(LioTheme.Motion.change, value: stage)
            }
        }
    }

    private func playLaunch(_ clock: ContinuousClock) async {
        defer { stage = .finished }
        guard LioLaunchMotion.claim(reduceMotion: reduceMotion) else { return }
        let start = clock.now
        variant = tripVariant()
        do {
            try await clock.sleep(until: start + .seconds(LioTheme.Motion.launchHold))
            stage = .lift
            try await clock.sleep(until: start + .seconds(LioTheme.Motion.launchLiftEnd))
            stage = .reveal
            try await clock.sleep(until: start + .seconds(LioTheme.Motion.launchEnd))
        } catch is CancellationError {
            // A scene interruption ends the entrance. The process latch stays claimed.
        } catch {
            assertionFailure("Unexpected launch clock error: \(error)")
        }
    }

    private func playNod(_ clock: ContinuousClock) async {
        defer { nod = false }
        nod = true
        do {
            try await clock.sleep(for: .seconds(LioTheme.Motion.returnNod / 2))
        } catch is CancellationError {
            // A second interruption returns the portrait to its resting scale.
        } catch {
            assertionFailure("Unexpected return clock error: \(error)")
        }
    }

    private func tripVariant() -> String? {
        // Decoration only. An unavailable trip leaves the ordinary launch artwork in place.
        guard let tripHome, let profile = (try? tripHome.load())?.profile else { return nil }
        switch LioTripChecklist.phase(arrival: profile.arrival, lastDay: profile.lastDay, today: LioTripDay(date: .now)) {
        case .arrivalDay:
            guard let city = profile.cityID.flatMap(LioMetroCity.named) else { return nil }
            return LioLaunchCopy.welcome(city).text(language)
        case .departureDay:
            return LioLaunchCopy.departure.text(language)
        default:
            return nil
        }
    }
}

private extension EnvironmentValues {
    var lioLaunchStage: LioLaunchStage {
        get { self[LioLaunchStageKey.self] }
        set { self[LioLaunchStageKey.self] = newValue }
    }

    var lioLaunchNod: Bool {
        get { self[LioLaunchNodKey.self] }
        set { self[LioLaunchNodKey.self] = newValue }
    }
}

private struct LioLaunchBlock: ViewModifier {
    let index: Int
    @Environment(\.lioLaunchStage) private var stage

    func body(content: Content) -> some View {
        let visible = stage >= .reveal
        content
            .opacity(visible ? 1 : 0)
            .offset(y: visible ? 0 : LioTheme.Spacing.sm)
            .animation(
                .easeOut(duration: LioTheme.Motion.launchEnd - LioTheme.Motion.launchLiftEnd - 2 * LioTheme.Motion.launchStagger)
                    .delay(Double(index) * LioTheme.Motion.launchStagger),
                value: visible
            )
    }
}

private struct LioLaunchPortrait: View {
    @Environment(\.lioLaunchStage) private var stage
    @Environment(\.lioLaunchNod) private var nod

    var body: some View {
        LioHeadImage(size: LioGlassMetrics.portrait)
            .opacity(stage == .finished ? 1 : 0)
            .scaleEffect(nod ? 0.96 : 1)
            .animation(.easeInOut(duration: LioTheme.Motion.returnNod / 2), value: nod)
            .anchorPreference(key: LioLaunchPortraitAnchor.self, value: .bounds) { $0 }
    }
}

extension View {
    @ViewBuilder
    func lioRedesignLaunch(enabled: Bool, language: LioLanguage, tripHome: LioTripHomeStore?) -> some View {
        if enabled {
            modifier(LioRedesignLaunchModifier(language: language, tripHome: tripHome))
        } else {
            self
        }
    }

    @ViewBuilder func lioRedesignLaunchBlock(_ index: Int, enabled: Bool) -> some View {
        if enabled { modifier(LioLaunchBlock(index: index)) } else { self }
    }
}

@MainActor @ViewBuilder func lioLaunchPortrait(redesigned: Bool) -> some View {
    if redesigned {
        LioLaunchPortrait()
    } else {
        LioHeadImage(size: LioGlassMetrics.portrait)
            .lioEntrance(.launch, active: !LioLaunchMotion.played) { LioLaunchMotion.played = true }
    }
}

/// #3444 (`G2C_RD_MOTION_PORTRAIT_ENABLED` on): the same launch stage, entrance, return nod and landing anchor as
/// `lioLaunchPortrait(redesigned:)`, with the moving portrait in place of the still head.
private struct LioLaunchMotionPortrait: View {
    let playback: LioPortraitPlayback
    @Environment(\.lioLaunchStage) private var stage
    @Environment(\.lioLaunchNod) private var nod

    var body: some View {
        LioMotionPortrait(playback: playback)
            .opacity(stage == .finished ? 1 : 0)
            .scaleEffect(nod ? 0.96 : 1)
            .animation(.easeInOut(duration: LioTheme.Motion.returnNod / 2), value: nod)
            .anchorPreference(key: LioLaunchPortraitAnchor.self, value: .bounds) { $0 }
    }
}

@MainActor @ViewBuilder func lioLaunchPortrait(redesigned: Bool, motion playback: LioPortraitPlayback) -> some View {
    if redesigned {
        LioLaunchMotionPortrait(playback: playback)
    } else {
        LioMotionPortrait(playback: playback)
            .lioEntrance(.launch, active: !LioLaunchMotion.played) { LioLaunchMotion.played = true }
    }
}
#endif
