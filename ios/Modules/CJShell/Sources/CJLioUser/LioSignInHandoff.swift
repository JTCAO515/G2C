import Foundation
import CoreGraphics
import Observation

/// "Lio comes home" (SPEC §10, #2552): after an interactive sign-in on design A, the sign-in page leaves, the avatar
/// flies to Chat's top avatar and Chat opens from a circle around it. Off unless the build sets
/// G2CSignInHandoffEnabled = YES, and only with design A (G2CSignInAEnabled) on; independent of the splash switch.
enum LioSignInHandoffFeature {
    static let infoKey = "G2CSignInHandoffEnabled"
    static func enabled(infoValue: Any?) -> Bool { infoValue as? String == "YES" }

    static var enabledInBuild: Bool {
        guard LioSignInAFeature.enabledInBuild else { return false }
        if enabled(infoValue: Bundle.main.object(forInfoDictionaryKey: infoKey)) { return true }
        #if DEBUG
        return ProcessInfo.processInfo.arguments.contains("--lio-handoff-preview")
        #else
        return false
        #endif
    }
}

/// What UI tests read from `lio.signin.handoff` (DEBUG): success → leaving → revealing → done.
enum LioSignInHandoffState: String, Sendable, Equatable, CaseIterable {
    case success, leaving, revealing, done
}

/// How Chat arrives after the sign-in.
enum LioSignInHandoffMode: Sendable, Equatable {
    /// Not this time: the switch is off, nobody signed in on the page in this process (a signed-in cold start), or
    /// the page was not showing.
    case none
    /// Reduce Motion or VoiceOver: the sign-in page cross-fades to Chat in 0.3 s; no flight, no circle.
    case fade
    /// The full transition.
    case full

    static func choose(enabled: Bool, armed: Bool, reduceMotion: Bool, voiceOver: Bool) -> Self {
        guard enabled, armed else { return .none }
        return reduceMotion || voiceOver ? .fade : .full
    }
}

/// The timeline in seconds from the sign-in success S (SPEC §10).
enum LioSignInHandoffTimeline {
    /// Happy feedback: S → S + 0.35; the transition starts at T0.
    static let happy = 0.35
    static let t0 = happy
    /// Lio's eyes go back to normal; the float settles over T0 → T0 + 0.4.
    static let eyesBack = t0 + 0.15
    static let floatSettle = 0.4
    /// The avatar flies over T0 + 0.10 → T0 + 0.85 (smoothstep).
    static let flightFrom = t0 + 0.10
    static let flightTo = t0 + 0.85
    /// Chat opens from a circle over T0 + 0.15 → T0 + 0.95 (smoothstep), radius 0 → 1000 pt, 60 pt feather.
    static let revealFrom = t0 + 0.15
    static let revealTo = t0 + 0.95
    static let revealRadius: CGFloat = 1000
    static let feather: CGFloat = 60
    /// Chat's elements start at Tc.
    static let tc = t0 + 0.75
    /// The flown avatar hands over to Chat's own over Tc + 0.10 → Tc + 0.25.
    static let handFrom = tc + 0.10
    static let handTo = tc + 0.25
    /// The last element (offset 0.44, 0.35 s long) ends here: S + 1.89.
    static let end = tc + LioHandoffChatElement.allCases.map(\.offset).max()! + LioHandoffChatElement.length
    /// Reduce Motion / VoiceOver.
    static let fade = 0.3

    static func clamp(_ x: Double) -> Double { min(max(x, 0), 1) }
    static func ramp(_ t: Double, from: Double, to: Double) -> Double { clamp((t - from) / (to - from)) }
    static func smoothstep(_ x: Double) -> Double { let t = clamp(x); return t * t * (3 - 2 * t) }
    static func easeOutCubic(_ x: Double) -> Double { let t = 1 - clamp(x); return 1 - t * t * t }
    static func easeInCubic(_ x: Double) -> Double { let t = clamp(x); return t * t * t }

    static func state(at t: Double) -> LioSignInHandoffState {
        if t < t0 { return .success }
        if t < revealFrom { return .leaving }
        if t < end { return .revealing }
        return .done
    }

    /// The avatar's one-off pulse: 1 + 0.07·sin(πu), u 0 → 1 over S → S + 0.35.
    static func pulse(_ t: Double) -> Double { 1 + 0.07 * sin(Double.pi * ramp(t, from: 0, to: happy)) }
    /// Share of the float left: 1 at T0, 0 at T0 + 0.4.
    static func float(_ t: Double) -> Double { 1 - smoothstep(ramp(t, from: t0, to: t0 + floatSettle)) }
    static func flight(_ t: Double) -> Double { smoothstep(ramp(t, from: flightFrom, to: flightTo)) }
    static func reveal(_ t: Double) -> CGFloat { revealRadius * CGFloat(smoothstep(ramp(t, from: revealFrom, to: revealTo))) }
    /// Chat's own top avatar fades in while the flown one fades out, in place.
    static func handover(_ t: Double) -> Double { ramp(t, from: handFrom, to: handTo) }
}

/// The sign-in page leaves in reverse order: legal line, social sign-in, fields, brand (SPEC §10).
enum LioHandoffExitGroup: Int, Sendable, CaseIterable {
    case legal = 0, social, fields, brand

    static let stagger = 0.05
    static let length = 0.25
    static let drop: CGFloat = 20

    var start: Double { LioSignInHandoffTimeline.t0 + Double(rawValue) * Self.stagger }

    /// 0 → 1 as the group leaves (easeInCubic): opacity 1 − e, 20·e pt down.
    func progress(_ t: Double) -> Double {
        LioSignInHandoffTimeline.easeInCubic(LioSignInHandoffTimeline.ramp(t, from: start, to: start + Self.length))
    }
}

extension LioSignInEntranceGroup {
    /// The same page groups, as they leave.
    var exit: LioHandoffExitGroup {
        switch self {
        case .brand: .brand
        case .fields: .fields
        case .social: .social
        case .legal: .legal
        }
    }
}

/// Chat's elements as they come in, from Tc (SPEC §10 table).
enum LioHandoffChatElement: Sendable, CaseIterable {
    /// Top menu button and the SOS control.
    case controls
    /// The "Lio" title under the top avatar.
    case title
    /// The greeting row (small avatar + Lio).
    case greetingRow
    case greetingBubble
    /// The quick entries.
    case shortcuts
    case composer
    case tabBar
    /// The round "Ask Lio" button (not on every Chat).
    case askLio

    var offset: Double {
        switch self {
        case .controls: 0
        case .title: 0.05
        case .greetingRow: 0.12
        case .greetingBubble: 0.17
        case .shortcuts: 0.25
        case .composer: 0.33
        case .tabBar: 0.40
        case .askLio: 0.44
        }
    }

    var rise: CGFloat {
        switch self {
        case .controls: 12
        case .title: 10
        default: 16
        }
    }

    static let length = 0.35

    /// 0 → 1 as the element arrives (easeOutCubic): opacity e, from `rise` pt below.
    func progress(_ t: Double) -> Double {
        let from = LioSignInHandoffTimeline.tc + offset
        return LioSignInHandoffTimeline.easeOutCubic(LioSignInHandoffTimeline.ramp(t, from: from, to: from + Self.length))
    }
}

/// Where the flying avatar is: its box (the sign-in avatar's frame) moves so that the visible head lines up with
/// Chat's top avatar at the end.
enum LioHandoffFlight {
    /// The visible head inside the sign-in avatar's square box (SPEC §10).
    static let visibleWidth: CGFloat = 0.80
    static let visibleHeight: CGFloat = 0.885

    /// The visible head inside Chat's top avatar box: the glass header's transparent LioHead (#2579, 64 pt) is the
    /// same artwork, cut the same way (0.802 of its width, centred), so the flown head lands on it box on box.
    static let chatVisibleWidth: CGFloat = 0.80

    /// The box that puts the visible head on `target` (Chat's top avatar): same centre, the head as wide as Chat's.
    static func endBox(target: CGRect) -> CGRect {
        let side = target.width * chatVisibleWidth / visibleWidth
        return CGRect(x: target.midX - side / 2, y: target.midY - side / 2, width: side, height: side)
    }

    /// The box at flight progress f (0 → 1).
    static func box(from start: CGRect, to target: CGRect, progress f: Double) -> CGRect {
        let end = endBox(target: target)
        let k = CGFloat(f)
        func mix(_ a: CGFloat, _ b: CGFloat) -> CGFloat { a + (b - a) * k }
        let side = mix(start.width, end.width)
        return CGRect(x: mix(start.midX, end.midX) - side / 2, y: mix(start.midY, end.midY) - side / 2,
                      width: side, height: side)
    }
}

/// How the splash host (SPEC §9) treats the sign-in page when a hand-off (SPEC §10) may follow. The hand-off cuts its
/// circle out of the photo wall the host draws, so the host keeps drawing it whenever a hand-off may play, even with no
/// splash; only with neither does it pass the page through untouched (#2567: the wall stayed over Chat otherwise).
enum LioSplashHosting {
    static func passesThrough(splash: LioSplashMode, handingOff: Bool) -> Bool { splash == .none && !handingOff }
    static func hostsBackdrop(splash: LioSplashMode, handingOff: Bool) -> Bool { splash != .none || handingOff }
}

// MARK: - The director

/// Runs the hand-off. One per signed-out root, made by the App; nothing happens unless the build switch is on and
/// someone signed in on the page in this process.
@MainActor @Observable
public final class LioSignInHandoff {
    let enabled: Bool
    /// Set when the page asks to sign in (any method); a signed-in cold start never arms it.
    private(set) var armed = false
    private(set) var mode: LioSignInHandoffMode = .none
    private(set) var start: Date?
    private(set) var state: LioSignInHandoffState? {
        didSet { if let state, trail.last != state { trail.append(state) } }
    }
    /// Every state so far, for the DEBUG probe.
    private(set) var trail: [LioSignInHandoffState] = []
    /// The sign-in avatar's box (global), frozen when the hand-off starts.
    @ObservationIgnored var source: CGRect?
    private(set) var frozenSource: CGRect?
    /// Chat's top avatar (global), as laid out.
    var target: CGRect?
    /// The welcome page (with its avatar) is the page on screen, not a pushed code or password page.
    @ObservationIgnored private(set) var welcomeShown = false
    /// Signed in on a pushed page: the page goes back to the welcome page first (SPEC §10), Lio happy meanwhile.
    private(set) var returning = false
    /// Timeline seconds spent holding at T0 while the page went back.
    @ObservationIgnored private var shift = 0.0
    @ObservationIgnored private var clock: Task<Void, Never>?
    /// How long the pop still takes once the welcome page reports itself again (it does so as the pop ends: about
    /// 0.3 s after the request on the simulator).
    static let popSettle = 0.0
    /// Real seconds (the pop is not slowed down by the DEBUG switch): if the welcome page has not reported itself by
    /// then, take it as back anyway. Its appearance callback is not guaranteed on every pop.
    static let returnLimit = 0.6

    public convenience init() { self.init(enabled: LioSignInHandoffFeature.enabledInBuild) }

    init(enabled: Bool) { self.enabled = enabled }

    /// Whether Chat's own launch entrance had played before `arm()` skipped it, so `disarm()` can give it back.
    @ObservationIgnored private var launchPlayedBeforeArm: Bool?

    /// The page asked to sign in.
    func arm() {
        guard enabled, !playing else { return }
        if state == .done { state = nil; trail = []; mode = .none }
        if !armed { launchPlayedBeforeArm = LioLaunchMotion.played }
        armed = true
        // Chat's own launch entrance would play over the hand-off; this sign-in replaces it.
        LioLaunchMotion.played = true
    }

    /// The request ended without signing in (it failed, was cancelled, or the person went back to the welcome page):
    /// nothing hands over, and the page no longer holds the root. Ignored once the hand-off has begun.
    func disarm() {
        guard armed, state == nil else { return }
        armed = false
        if let launchPlayedBeforeArm { LioLaunchMotion.played = launchPlayedBeforeArm }
        launchPlayedBeforeArm = nil
    }

    /// Keep the sign-in page on screen: from the sign-in request until the hand-off ends.
    public var holdsSignIn: Bool { armed && state != .done }

    /// Playing the full transition or the fade.
    var playing: Bool { state != nil && state != .done }

    /// Called once the root has Chat to show. `ceremony`: the first-sign-in wake ceremony shows instead of Chat.
    func begin(reduceMotion: Bool, voiceOver: Bool, ceremony: Bool) {
        guard armed, state == nil else { return }
        var chosen = LioSignInHandoffMode.choose(enabled: enabled, armed: armed, reduceMotion: reduceMotion,
                                                 voiceOver: voiceOver)
        // No Chat to fly to (the ceremony): cross-fade instead.
        if chosen == .full && (source == nil || ceremony) { chosen = .fade }
        mode = chosen
        shift = 0
        start = .now
        switch chosen {
        case .none:
            finish()
        case .fade:
            state = .success
            run([(LioSignInHandoffTimeline.fade, .done)])
        case .full:
            state = .success
            if welcomeShown {
                playFull()
            } else {
                // A pushed page (code, invitation, register, reset): back to the welcome page first.
                returning = true
                clock = Task { [weak self] in
                    try? await Task.sleep(for: .seconds(Self.returnLimit))
                    guard let self, self.returning, !Task.isCancelled else { return }
                    self.returned()
                }
            }
        }
    }

    /// The welcome page (its avatar) is on screen again, or went away.
    func welcome(shown: Bool) {
        welcomeShown = shown
        if shown, returning { returned() }
    }

    /// The page is back on the welcome page: T0 is now, or the end of the happy feedback if that is later.
    private func returned() {
        guard returning, let start else { return }
        returning = false
        let elapsed = Date.now.timeIntervalSince(start) / LioSignInHandoffDebug.slow
        shift = max(0, elapsed + Self.popSettle - LioSignInHandoffTimeline.t0)
        playFull()
    }

    private func playFull() {
        frozenSource = source
        typealias T = LioSignInHandoffTimeline
        run([(T.t0 + shift, .leaving), (T.revealFrom + shift, .revealing), (T.end + shift, .done)])
    }

    private func run(_ steps: [(Double, LioSignInHandoffState)]) {
        clock?.cancel()
        let begun = start ?? .now
        let slow = LioSignInHandoffDebug.slow
        let held = steps.filter { at, _ in LioSignInHandoffDebug.freeze.map { at - shift <= $0 } ?? true }
        clock = Task { [weak self] in
            for (at, next) in held {
                let wait = at * slow - Date.now.timeIntervalSince(begun)
                if wait > 0 { try? await Task.sleep(for: .seconds(wait)) }
                guard let self else { return }
                if next == .done { self.finish() } else { self.state = next }
            }
        }
    }

    private func finish() {
        state = .done
        armed = false
        launchPlayedBeforeArm = nil
    }

    /// Seconds since S, or nil when not playing.
    func time(at date: Date) -> Double? {
        guard playing, let start else { return nil }
        let raw = max(0, date.timeIntervalSince(start)) / LioSignInHandoffDebug.slow
        let t0 = LioSignInHandoffTimeline.t0
        // Held at T0 while the page goes back, and for `shift` after.
        let t = mode != .full || raw <= t0 ? raw : returning ? t0 : max(t0, raw - shift)
        return LioSignInHandoffDebug.freeze.map { min(t, $0) } ?? t
    }

    /// What the page and Chat draw at `t`.
    func frame(at t: Double) -> LioHandoffFrame {
        guard mode == .full, let source = frozenSource ?? source else { return LioHandoffFrame(t: t, mode: mode) }
        let box = LioHandoffFlight.box(from: source, to: target ?? LioHandoffFlight.startTarget(source),
                                       progress: target == nil ? 0 : LioSignInHandoffTimeline.flight(t))
        return LioHandoffFrame(t: t, mode: mode, source: source, box: box,
                               hole: CGPoint(x: box.midX, y: box.midY), radius: LioSignInHandoffTimeline.reveal(t))
    }
}

extension LioHandoffFlight {
    /// With no Chat avatar measured yet, the box stays where it is.
    static func startTarget(_ source: CGRect) -> CGRect {
        let side = source.width * visibleWidth
        return CGRect(x: source.midX - side / 2, y: source.midY - side / 2, width: side, height: side)
    }
}

/// One frame of the hand-off.
struct LioHandoffFrame: Equatable {
    var t: Double
    var mode: LioSignInHandoffMode
    var source: CGRect?
    var box: CGRect?
    /// The circle cut out of the sign-in page (global); radius 0 cuts nothing.
    var hole: CGPoint?
    var radius: CGFloat = 0

    var full: Bool { mode == .full }
}

/// DEBUG UI tests only: `-lio.signin.handoff.slow <n>` plays the hand-off n times slower (so a test can tap during it);
/// `-lio.signin.handoff.freeze <t>` holds it at S + t for screenshots. Never on in release builds.
enum LioSignInHandoffDebug {
    static var slow: Double {
        #if DEBUG
        max(1, UserDefaults.standard.double(forKey: "lio.signin.handoff.slow"))
        #else
        1
        #endif
    }

    static var freeze: Double? {
        #if DEBUG
        UserDefaults.standard.object(forKey: "lio.signin.handoff.freeze") == nil
            ? nil : UserDefaults.standard.double(forKey: "lio.signin.handoff.freeze")
        #else
        nil
        #endif
    }
}
