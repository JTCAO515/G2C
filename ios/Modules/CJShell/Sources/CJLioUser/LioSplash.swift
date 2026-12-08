import Foundation
import CoreGraphics

/// Splash E "glow focus" and the T1 hand-over to sign-in design A, "Lio shrinks into the sign-in avatar"
/// (JT 2026-12-08; coord/design-signin-A/SPEC.md §9). Plays once per process, on a cold start while signed out, in
/// front of design A's welcome page. The system launch screen stays RS-1's paper and seal; the splash starts on that
/// exact picture and bridges into E. Needs its own switch `G2CSplashEEnabled = YES` on top of design A
/// (`G2CSignInAEnabled`); off by default and not in the release list.
enum LioSplashFeature {
    static let infoKey = "G2CSplashEEnabled"
    static func enabled(infoValue: Any?) -> Bool { infoValue as? String == "YES" }

    static var enabledInBuild: Bool {
        if enabled(infoValue: Bundle.main.object(forInfoDictionaryKey: infoKey)) { return true }
        #if DEBUG
        return ProcessInfo.processInfo.arguments.contains("--lio-splash-preview")
        #else
        return false
        #endif
    }
}

/// SPEC §9: the splash plays only when the process opens on the sign-in page, and at most once. `spent` turns true when
/// it starts, or when the app's first screen is something else (signed in, restoring a session): a sign-out later
/// lands on the sign-in page without it.
struct LioSplashOnce: Equatable, Sendable {
    private(set) var spent = false
    mutating func otherScreenShown() { spent = true }
    mutating func played() { spent = true }
    func mode(enabled: Bool, reduceMotion: Bool) -> LioSplashMode {
        .choose(enabled: enabled, alreadyPlayed: spent, reduceMotion: reduceMotion)
    }
}

/// The process-wide `LioSplashOnce`. The app's root calls `otherScreenShown()` whenever it shows anything but the
/// sign-in page.
@MainActor
public enum LioSplashLaunch {
    static var once = LioSplashOnce()
    public static func otherScreenShown() { once.otherScreenShown() }
}

/// What UI tests read from `lio.splash.state` (DEBUG, `--lio-splash-probe`): bridge → playing → transition → done.
enum LioSplashState: String, Sendable, Equatable, CaseIterable {
    case bridge, playing, transition, done
}

/// How the welcome page arrives.
enum LioSplashMode: Sendable, Equatable {
    /// No splash: the switch is off, it already played in this process, or the page was not the first screen.
    case none
    /// Reduce Motion: no intro; the sign-in page fades in over the launch picture in 0.3 s.
    case fade
    /// The paper bridge, the intro video, a 0.2 s hold on its last frame, then the 0.9 s T1 transition.
    case full

    static func choose(enabled: Bool, alreadyPlayed: Bool, reduceMotion: Bool) -> LioSplashMode {
        guard enabled, !alreadyPlayed else { return .none }
        return reduceMotion ? .fade : .full
    }
}

// MARK: - Timeline (SPEC §9)

enum LioSplashTimeline {
    /// The intro video: 1080×1920, 60 fps, 2.97 s.
    static let intro = 2.97
    static let hold = 0.2
    static let transition = 0.9
    static let reducedFade = 0.3
    /// How long after the fade the email field may still take the VoiceOver focus.
    static let focusWindow = 1.5
    static let languageFade = 0.2
    /// If the video never reports its end (decoder trouble, a stall), the transition starts anyway after this long.
    static let watchdog = intro + hold + 1.5
    /// How often the bridge checks whether the video can start, when it was not ready at 0.35 s.
    static let readyPoll = 1.0 / 30
    /// DEBUG `-lio.splash.freeze intro` holds the video this far in, for a screenshot of E itself.
    static let introShot = 1.15

    static func clamp(_ x: Double) -> Double { min(max(x, 0), 1) }
    static func smoothstep(_ x: Double) -> Double { let t = clamp(x); return t * t * (3 - 2 * t) }
    static func easeOutCubic(_ x: Double) -> Double { let t = 1 - clamp(x); return 1 - t * t * t }

    /// 0 at `from`, 1 at `to`, linear and clamped.
    static func ramp(_ p: Double, from: Double, to: Double) -> Double { clamp((p - from) / (to - from)) }

    /// The transition progress p after `elapsed` seconds of the 0.9 s transition (smoothstep).
    static func progress(elapsed: Double) -> Double { smoothstep(elapsed / transition) }
}

/// The "paper bridge" from the system launch screen into E (SPEC §9, 12-08), by seconds t since the splash appeared.
enum LioSplashBridge {
    /// 0–0.30 s: the launch seal fades out and shrinks to 0.92.
    static let sealOut = 0.30
    static let sealEndScale = 0.92
    /// 0–0.45 s: photo wall and E's scrim fade in over the paper, easeInOut.
    static let wallIn = 0.45
    /// 0.20–0.45 s: the splash brand and loading dots, a little after the wall so the white text never sits
    /// half-transparent on the light paper.
    static let brandFrom = 0.20
    /// 0.15–0.45 s: the glow fades in.
    static let glowFrom = 0.15
    static let glowTo = 0.45
    /// 0.35 s: the Lio video starts (or as soon after as its first frame is ready; the bridge holds its last frame).
    static let videoStart = 0.35
    /// After this every bridge value has settled.
    static let length = 0.45

    static func seal(_ t: Double) -> Double { 1 - LioSplashTimeline.smoothstep(t / sealOut) }
    static func sealScale(_ t: Double) -> Double { 1 - (1 - sealEndScale) * LioSplashTimeline.smoothstep(t / sealOut) }
    static func wall(_ t: Double) -> Double { LioSplashTimeline.smoothstep(t / wallIn) }
    static func glow(_ t: Double) -> Double { LioSplashTimeline.smoothstep((t - glowFrom) / (glowTo - glowFrom)) }
    static func brand(_ t: Double) -> Double { LioSplashTimeline.smoothstep((t - brandFrom) / (wallIn - brandFrom)) }
}

/// The pieces of the splash that fade, shrink or move with p (SPEC §9).
enum LioSplashFades {
    /// The full-body video fades out over p 0.55 → 0.67.
    static func video(_ p: Double) -> Double { 1 - LioSplashTimeline.ramp(p, from: 0.55, to: 0.67) }
    /// The sign-in avatar fades in over p 0.50 → 0.62, on top of the head frame.
    static func avatar(_ p: Double) -> Double { LioSplashTimeline.ramp(p, from: 0.50, to: 0.62) }
    /// The glow: opacity 1 → 0 and scale 1 → 0.55 about the head centre over p 0 → 0.6.
    static func glowOpacity(_ p: Double) -> Double { 1 - LioSplashTimeline.ramp(p, from: 0, to: 0.6) }
    static func glowScale(_ p: Double) -> Double { 1 - 0.45 * LioSplashTimeline.ramp(p, from: 0, to: 0.6) }
    /// The splash brand and loading dots: fade out and sink 18 pt over p 0 → 0.3.
    static func brand(_ p: Double) -> Double { 1 - LioSplashTimeline.ramp(p, from: 0, to: 0.3) }
    static func brandDrop(_ p: Double) -> Double { 18 * LioSplashTimeline.ramp(p, from: 0, to: 0.3) }
    /// The vanishing line rises over p 0 → 0.55, then stays with the head.
    static func vanish(_ p: Double) -> Double { LioSplashTimeline.ramp(p, from: 0, to: 0.55) }
}

/// The sign-in page's groups float up one after another: each over 0.35 of p, easeOutCubic, from 24 pt below.
enum LioSignInEntranceGroup: Sendable, CaseIterable {
    /// Name, BETA and tagline (not the avatar, which follows the head frame instead).
    case brand
    /// Email and password fields, helper row, Sign in.
    case fields
    /// The divider and the Apple / Google buttons.
    case social
    /// The invite-code entry and the legal line.
    case legal

    var start: Double {
        switch self {
        case .brand: 0.45
        case .fields: 0.53
        case .social: 0.61
        case .legal: 0.69
        }
    }

    static let length = 0.35
    static let rise = 24.0

    /// 0…1 for this group at transition progress p. Exactly 1 once p reaches 1 (the legal group would otherwise
    /// end at 0.998, since 0.69 + 0.35 > 1).
    func progress(_ p: Double) -> Double {
        guard p < 1 else { return 1 }
        return LioSplashTimeline.easeOutCubic(LioSplashTimeline.ramp(p, from: start, to: start + Self.length))
    }

    func offset(_ p: Double) -> Double { Self.rise * (1 - progress(p)) }
}

// MARK: - Geometry (SPEC §9, pt on a 390 × 844 reference screen)

enum LioSplashLayout {
    static let reference = CGSize(width: 390, height: 844)
    /// The video frame in pixels and its "head frame": a 700 px square centred on (614, 575).
    static let videoPixels = CGSize(width: 1080, height: 1920)
    static let headPixelCentre = CGPoint(x: 614, y: 575)
    static let headPixels: CGFloat = 700
    static let videoWidth: CGFloat = 300
    static let videoTop: CGFloat = 133
    /// The glow is 460 × 480, 3 pt above the video's top, centred.
    static let glowSize = CGSize(width: 460, height: 480)
    static let glowAboveVideo: CGFloat = 3
    /// The vanishing line starts at y 780, i.e. 647 pt below the video's top.
    static let vanishStartBelowVideo: CGFloat = 647
    static let vanishFeather: CGFloat = 36
    /// It ends 0.55 head sides below the head centre.
    static let vanishBelowHead: CGFloat = 0.55
    /// Brand top at 680 on 844, i.e. 164 pt above the bottom.
    static let brandAboveBottom: CGFloat = 164
    /// Where the head frame lands when the sign-in avatar has not been measured: SPEC §2, top 120, 220 × 220.
    static let fallbackAvatarTop: CGFloat = 120
    static let fallbackAvatar: CGFloat = 220

    struct Frame: Equatable, Sendable {
        var video: CGRect
        var head: CGRect
        var glow: CGRect
        var brandTop: CGFloat
        var vanishStart: CGFloat
    }

    /// The splash at rest on a screen of `size`. Screens shorter than the reference scale the Lio video and the glow
    /// down so Lio keeps clear of the brand; wider or taller screens keep the reference sizes, centred.
    static func frame(screen size: CGSize) -> Frame {
        let k = min(1, size.height / reference.height)
        let width = videoWidth * k
        let height = width * videoPixels.height / videoPixels.width
        let top = videoTop * k
        let video = CGRect(x: (size.width - width) / 2, y: top, width: width, height: height)
        let px = width / videoPixels.width
        let side = headPixels * px
        let head = CGRect(x: video.minX + headPixelCentre.x * px - side / 2, y: video.minY + headPixelCentre.y * px - side / 2,
                          width: side, height: side)
        let glow = CGRect(x: size.width / 2 - glowSize.width * k / 2, y: top - glowAboveVideo * k,
                          width: glowSize.width * k, height: glowSize.height * k)
        return Frame(video: video, head: head, glow: glow, brandTop: size.height - brandAboveBottom,
                     vanishStart: top + vanishStartBelowVideo * k)
    }

    static func fallbackTarget(screen size: CGSize) -> CGRect {
        CGRect(x: (size.width - fallbackAvatar) / 2, y: fallbackAvatarTop, width: fallbackAvatar, height: fallbackAvatar)
    }

    static func lerp(_ a: CGFloat, _ b: CGFloat, _ t: Double) -> CGFloat { a + (b - a) * CGFloat(t) }

    /// The head frame at progress p: centre and side move linearly (p itself is already smoothstepped) from the
    /// splash head to `target`, the sign-in avatar.
    static func head(_ p: Double, from start: CGRect, to target: CGRect) -> CGRect {
        let side = lerp(start.width, target.width, p)
        let x = lerp(start.midX, target.midX, p), y = lerp(start.midY, target.midY, p)
        return CGRect(x: x - side / 2, y: y - side / 2, width: side, height: side)
    }

    /// The whole video frame follows the head frame, scaled and moved with it.
    static func video(for head: CGRect, rest: Frame) -> CGRect {
        let scale = head.width / rest.head.width
        return CGRect(x: head.midX - (rest.head.midX - rest.video.minX) * scale,
                      y: head.midY - (rest.head.midY - rest.video.minY) * scale,
                      width: rest.video.width * scale, height: rest.video.height * scale)
    }

    /// The vanishing line (screen y): below it Lio is transparent, with a 36 pt feather above it.
    static func vanishLine(_ p: Double, head: CGRect, rest: Frame) -> CGFloat {
        lerp(rest.vanishStart, head.midY + vanishBelowHead * head.height, LioSplashFades.vanish(p))
    }

    /// The glow scaled about the head centre.
    static func glow(_ p: Double, head: CGRect, rest: Frame) -> CGRect {
        let s = CGFloat(LioSplashFades.glowScale(p))
        let c = CGPoint(x: head.midX, y: head.midY)
        return CGRect(x: c.x + (rest.glow.minX - c.x) * s, y: c.y + (rest.glow.minY - c.y) * s,
                      width: rest.glow.width * s, height: rest.glow.height * s)
    }

    /// The transform that puts a view whose frame is `frame` onto `head`: scale about its centre, then move.
    static func fit(_ frame: CGRect, onto head: CGRect) -> (scale: CGFloat, offset: CGSize) {
        guard frame.width > 0 else { return (1, .zero) }
        return (head.width / frame.width, CGSize(width: head.midX - frame.midX, height: head.midY - frame.midY))
    }
}

// MARK: - Scrim (SPEC §9 → §1)

struct LioSplashStop: Equatable, Sendable {
    var location: Double
    var red: Double, green: Double, blue: Double, alpha: Double
}

enum LioSplashScrim {
    /// The splash scrim: rgba(12,8,14,.66) 0% → .70 55% → .88 100%.
    static let splash: [(location: Double, rgb: UInt32, alpha: Double)] = [
        (0, 0x0C080E, 0.66), (0.55, 0x0C080E, 0.70), (1, 0x0C080E, 0.88),
    ]

    /// The splash scrim turning into the sign-in scrim (`LioSignInAWall.mask`) over p 0 → 1: both are sampled at
    /// every stop either of them has, and each sample is interpolated in colour and alpha.
    static func stops(_ p: Double, from: [(location: Double, rgb: UInt32, alpha: Double)] = splash,
                      to: [(location: Double, rgb: UInt32, alpha: Double)] = LioSignInAWall.mask) -> [LioSplashStop] {
        let locations = Set(from.map(\.location) + to.map(\.location)).sorted()
        let t = LioSplashTimeline.clamp(p)
        return locations.map { location in
            let a = sample(from, at: location), b = sample(to, at: location)
            return LioSplashStop(location: location, red: a.red + (b.red - a.red) * t, green: a.green + (b.green - a.green) * t,
                                 blue: a.blue + (b.blue - a.blue) * t, alpha: a.alpha + (b.alpha - a.alpha) * t)
        }
    }

    static func sample(_ stops: [(location: Double, rgb: UInt32, alpha: Double)], at location: Double) -> LioSplashStop {
        func colour(_ stop: (location: Double, rgb: UInt32, alpha: Double)) -> LioSplashStop {
            LioSplashStop(location: location, red: Double((stop.rgb >> 16) & 0xFF) / 255, green: Double((stop.rgb >> 8) & 0xFF) / 255,
                          blue: Double(stop.rgb & 0xFF) / 255, alpha: stop.alpha)
        }
        guard let first = stops.first, let last = stops.last else { return LioSplashStop(location: location, red: 0, green: 0, blue: 0, alpha: 0) }
        if location <= first.location { return colour(first) }
        for (a, b) in zip(stops, stops.dropFirst()) where location <= b.location {
            let t = (location - a.location) / (b.location - a.location)
            let x = colour(a), y = colour(b)
            return LioSplashStop(location: location, red: x.red + (y.red - x.red) * t, green: x.green + (y.green - x.green) * t,
                                 blue: x.blue + (y.blue - x.blue) * t, alpha: x.alpha + (y.alpha - x.alpha) * t)
        }
        return colour(last)
    }
}

/// The glow behind Lio: two blurred radial gradients (SPEC §9).
enum LioSplashGlow {
    struct Blob: Sendable { var rgb: UInt32; var alpha: Double; var centre: CGPoint; var reach: Double }
    static let red = Blob(rgb: 0xF05A68, alpha: 0.9, centre: CGPoint(x: 0.36, y: 0.64), reach: 0.46)
    static let violet = Blob(rgb: 0xA06EE6, alpha: 0.95, centre: CGPoint(x: 0.64, y: 0.36), reach: 0.46)
    static let blur: CGFloat = 14
}

/// Splash brand (SPEC §9): name 30 bold, tagline 15 at 85 %, three 7 pt loading dots 22 below.
enum LioSplashBrandMetrics {
    static let name: CGFloat = 30
    static let tagline: CGFloat = 15
    static let taglineAlpha = 0.85
    static let taglineGap: CGFloat = 6
    static let dotsGap: CGFloat = 22
    static let dot: CGFloat = 7
    static let dotSpacing: CGFloat = 8
    static let dotDim = 0.3
    static let dotCycle = 1.2
    /// Text shadow 0 / 2 / 14 at black 55 % (a CSS blur of 14 is a SwiftUI shadow radius of 7).
    static let shadowY: CGFloat = 2
    static let shadowBlur: CGFloat = 7
    static let shadowAlpha = 0.55

    /// Dot `index` (0…2) at `time` seconds: the three take turns at full brightness, one cycle every 1.2 s.
    static func dotOpacity(index: Int, time: Double) -> Double {
        let phase = (time / dotCycle - Double(index) / 3).truncatingRemainder(dividingBy: 1)
        let wave = (1 + cos(2 * .pi * (phase < 0 ? phase + 1 : phase))) / 2
        return dotDim + (1 - dotDim) * wave
    }
}
