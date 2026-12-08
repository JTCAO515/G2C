import CoreGraphics
import Foundation
import Testing
@testable import CJLioUser

/// "Lio comes home" (coord/design-signin-A/SPEC.md §10, #2552): the switch, the mode, the timeline and the flight.
@Suite struct LioSignInHandoffTests {
    private func near(_ a: Double, _ b: Double, _ tolerance: Double = 1e-9) -> Bool { abs(a - b) <= tolerance }
    private func near(_ a: CGFloat, _ b: CGFloat, _ tolerance: CGFloat = 1e-6) -> Bool { abs(a - b) <= tolerance }

    @Test func switchIsOffUnlessTheBuildSaysYes() throws {
        #expect(LioSignInHandoffFeature.infoKey == "G2CSignInHandoffEnabled")
        #expect(LioSignInHandoffFeature.enabled(infoValue: "YES"))
        for value: Any? in [nil, "", "NO", "yes", "1", true, "$(G2C_SIGN_IN_HANDOFF_ENABLED)"] {
            #expect(!LioSignInHandoffFeature.enabled(infoValue: value))
        }
        // The test host's Info.plist has neither switch.
        #expect(!LioSignInHandoffFeature.enabledInBuild)
        // Registered like every App flag (tooling/release/app_flags.json), and off in the release build.
        let ios = URL(fileURLWithPath: #filePath).deletingLastPathComponent().deletingLastPathComponent()
            .deletingLastPathComponent().deletingLastPathComponent().deletingLastPathComponent()
        let plist = try String(contentsOf: ios.appendingPathComponent("App/Info.plist"), encoding: .utf8)
        #expect(plist.contains("<key>G2CSignInHandoffEnabled</key><string>$(G2C_SIGN_IN_HANDOFF_ENABLED)</string>"))
        let project = try String(contentsOf: ios.appendingPathComponent("CJProbeApp.xcodeproj/project.pbxproj"),
                                 encoding: .utf8)
        #expect(!project.contains("G2C_SIGN_IN_HANDOFF_ENABLED"), "the setting stays unset in the project")
        let manifest = try #require(JSONSerialization.jsonObject(with: Data(contentsOf:
            ios.deletingLastPathComponent().appendingPathComponent("tooling/release/app_flags.json"))) as? [String: Any])
        let flags = try #require(manifest["flags"] as? [[String: String]])
        #expect(flags.contains(["setting": "G2C_SIGN_IN_HANDOFF_ENABLED", "plist": "G2CSignInHandoffEnabled"]))
        let on = try #require((manifest["release"] as? [String: Any])?["on"] as? [String])
        // Off by default: turning the hand-off on for a TestFlight build is JT's decision.
        #expect(!on.contains("G2C_SIGN_IN_HANDOFF_ENABLED"))
    }

    @Test func playsOnlyAfterASignInOnThePage() {
        #expect(LioSignInHandoffMode.choose(enabled: true, armed: true, reduceMotion: false, voiceOver: false) == .full)
        #expect(LioSignInHandoffMode.choose(enabled: true, armed: true, reduceMotion: true, voiceOver: false) == .fade)
        #expect(LioSignInHandoffMode.choose(enabled: true, armed: true, reduceMotion: false, voiceOver: true) == .fade)
        // A signed-in cold start never armed it.
        #expect(LioSignInHandoffMode.choose(enabled: true, armed: false, reduceMotion: false, voiceOver: false) == .none)
        #expect(LioSignInHandoffMode.choose(enabled: false, armed: true, reduceMotion: false, voiceOver: false) == .none)
    }

    /// Arming is what a sign-in on the page does (password, Apple, Google, code, invitation, register, reset all go
    /// through the page's one consent step); a signed-in cold start never arms.
    @MainActor @Test func directorPlaysOnlyWhenArmed() {
        let source = CGRect(x: 85, y: 120, width: 220, height: 220)
        // Password on the welcome page: the full transition.
        let page = LioSignInHandoff(enabled: true)
        #expect(!page.holdsSignIn)
        page.arm()
        #expect(page.holdsSignIn)
        page.welcome(shown: true)
        page.source = source
        page.begin(reduceMotion: false, voiceOver: false, ceremony: false)
        #expect(page.mode == .full && page.state == .success && page.playing && page.holdsSignIn)
        #expect(page.trail == [.success])
        #expect(page.frame(at: 0).source == source)
        // A pushed page (code, register, reset, invitation): back to the welcome page first, held at T0 meanwhile;
        // the full transition once the page is back.
        let pushed = LioSignInHandoff(enabled: true)
        pushed.arm(); pushed.source = source
        pushed.begin(reduceMotion: false, voiceOver: false, ceremony: false)
        #expect(pushed.mode == .full && pushed.returning && pushed.state == .success)
        let later = Date.now.addingTimeInterval(1)
        #expect(pushed.time(at: later) == LioSignInHandoffTimeline.t0)
        #expect(pushed.time(at: Date.now.addingTimeInterval(0.2))! < LioSignInHandoffTimeline.t0)
        pushed.welcome(shown: true)
        #expect(!pushed.returning && pushed.mode == .full)
        #expect(pushed.frame(at: 0).source == source)
        // The wake ceremony shows instead of Chat: the cross-fade.
        let ceremony = LioSignInHandoff(enabled: true)
        ceremony.arm(); ceremony.welcome(shown: true); ceremony.source = source
        ceremony.begin(reduceMotion: false, voiceOver: false, ceremony: true)
        #expect(ceremony.mode == .fade)
        // Reduce Motion: the cross-fade.
        let reduced = LioSignInHandoff(enabled: true)
        reduced.arm(); reduced.welcome(shown: true); reduced.source = source
        reduced.begin(reduceMotion: true, voiceOver: false, ceremony: false)
        #expect(reduced.mode == .fade)
        // Never armed (a signed-in cold start): nothing.
        let cold = LioSignInHandoff(enabled: true)
        cold.begin(reduceMotion: false, voiceOver: false, ceremony: false)
        #expect(cold.state == nil && cold.trail.isEmpty && !cold.holdsSignIn)
        // Switch off: arming does nothing, so the root behaves as before.
        let off = LioSignInHandoff(enabled: false)
        off.arm()
        #expect(!off.holdsSignIn)
        off.begin(reduceMotion: false, voiceOver: false, ceremony: false)
        #expect(off.state == nil)
    }

    /// #2567 review: a request that ends without signing in (failure, cancel, back to the welcome page) disarms, so a
    /// later sign-in elsewhere neither plays the hand-off nor keeps the page over the root; once begun it stays.
    @MainActor @Test func aRequestThatEndsWithoutSigningInDisarms() {
        let launch = LioLaunchMotion.played
        defer { LioLaunchMotion.played = launch }
        LioLaunchMotion.played = false
        let failed = LioSignInHandoff(enabled: true)
        failed.arm()
        #expect(failed.holdsSignIn && LioLaunchMotion.played)
        failed.disarm()
        #expect(!failed.holdsSignIn && !LioLaunchMotion.played, "Chat's own launch entrance comes back")
        failed.welcome(shown: true); failed.source = CGRect(x: 85, y: 120, width: 220, height: 220)
        failed.begin(reduceMotion: false, voiceOver: false, ceremony: false)
        #expect(failed.state == nil && failed.trail.isEmpty)
        // Arming again (a new request) works as before.
        failed.arm()
        failed.begin(reduceMotion: false, voiceOver: false, ceremony: false)
        #expect(failed.state == .success)
        // Once the hand-off has begun, going back to the welcome page (the pop it asked for) changes nothing.
        failed.disarm()
        #expect(failed.state == .success && failed.holdsSignIn)
        // Disarming when never armed does nothing.
        let idle = LioSignInHandoff(enabled: true)
        idle.disarm()
        #expect(!idle.holdsSignIn && idle.state == nil)
    }

    /// #2567: with no splash but a hand-off to come, the splash host still draws the photo wall the hand-off cuts its
    /// circle out of; it passes the page through untouched only with neither.
    @Test func theSplashHostKeepsTheWallForTheHandOff() throws {
        #expect(!LioSplashHosting.passesThrough(splash: .none, handingOff: true))
        #expect(LioSplashHosting.hostsBackdrop(splash: .none, handingOff: true))
        #expect(LioSplashHosting.passesThrough(splash: .none, handingOff: false))
        #expect(!LioSplashHosting.hostsBackdrop(splash: .none, handingOff: false))
        for splash in [LioSplashMode.fade, .full] {
            for handingOff in [false, true] {
                #expect(!LioSplashHosting.passesThrough(splash: splash, handingOff: handingOff))
                #expect(LioSplashHosting.hostsBackdrop(splash: splash, handingOff: handingOff))
            }
        }
        // The host (iOS only, not built here) decides with these, and cuts the circle out of the wall it draws.
        let views = try String(contentsOf: URL(fileURLWithPath: #filePath).deletingLastPathComponent()
            .deletingLastPathComponent().deletingLastPathComponent()
            .appendingPathComponent("Sources/CJLioUser/LioSplashViews.swift"), encoding: .utf8)
        #expect(views.contains("if LioSplashHosting.passesThrough(splash: director.mode, handingOff: handoff != nil) {"))
        #expect(views.contains("if LioSplashHosting.hostsBackdrop(splash: director.mode, handingOff: handoff != nil) {"))
        #expect(views.contains(".lioHandoffHole()"))
        #expect(!views.contains("director.mode == .none {"), "an unconditional no-splash shortcut skips the hand-off")
    }

    /// Chat takes no taps while the hand-off plays but keeps its colours: `.disabled` greyed its controls until the end,
    /// and they lit up at once when it finished.
    @Test func chatIsNotGreyedOutWhileItPlays() throws {
        let views = try String(contentsOf: URL(fileURLWithPath: #filePath).deletingLastPathComponent()
            .deletingLastPathComponent().deletingLastPathComponent()
            .appendingPathComponent("Sources/CJLioUser/LioSignInHandoffViews.swift"), encoding: .utf8)
        #expect(!views.contains(".disabled(playing)"))
        #expect(views.contains(".allowsHitTesting(!playing)"))
    }

    @Test func timeline() {
        typealias T = LioSignInHandoffTimeline
        #expect(T.t0 == 0.35)
        #expect(near(T.eyesBack, 0.50))
        #expect(near(T.flightFrom, 0.45)); #expect(near(T.flightTo, 1.20))
        #expect(near(T.revealFrom, 0.50)); #expect(near(T.revealTo, 1.30))
        #expect(near(T.tc, 1.10))
        #expect(near(T.handFrom, 1.20)); #expect(near(T.handTo, 1.35))
        // Ends about S + 1.9.
        #expect(near(T.end, 1.89))
        #expect(T.revealRadius == 1000 && T.feather == 60)
        #expect(T.state(at: 0) == .success)
        #expect(T.state(at: 0.349) == .success)
        #expect(T.state(at: 0.35) == .leaving)
        #expect(T.state(at: 0.5) == .revealing)
        #expect(T.state(at: 1.88) == .revealing)
        #expect(T.state(at: 1.9) == .done)
        // The states come in order.
        let seen = stride(from: 0.0, through: 2.0, by: 1.0 / 60).map(T.state(at:))
        var order: [LioSignInHandoffState] = []
        for state in seen where order.last != state { order.append(state) }
        #expect(order == [.success, .leaving, .revealing, .done])
    }

    @Test func happyPulse() {
        typealias T = LioSignInHandoffTimeline
        #expect(T.pulse(0) == 1)
        #expect(near(T.pulse(0.175), 1.07))
        #expect(near(T.pulse(0.35), 1, 1e-12))
        #expect(T.pulse(1) == 1)
        #expect(T.float(0.35) == 1)
        #expect(T.float(0.75) == 0)
    }

    @Test func pageLeavesInReverseOrder() {
        #expect(LioHandoffExitGroup.allCases == [.legal, .social, .fields, .brand])
        #expect(LioHandoffExitGroup.allCases.map(\.start).enumerated().allSatisfy { near($1, 0.35 + Double($0) * 0.05) })
        for group in LioHandoffExitGroup.allCases {
            #expect(group.progress(group.start) == 0)
            // easeInCubic: an eighth of the way at half time.
            #expect(near(group.progress(group.start + 0.125), 0.125))
            #expect(near(group.progress(group.start + 0.25), 1))
        }
        #expect(LioHandoffExitGroup.drop == 20)
        // The page's entrance groups map one to one.
        #expect(Set(LioSignInEntranceGroup.allCases.map(\.exit)) == Set(LioHandoffExitGroup.allCases))
        #expect(LioSignInEntranceGroup.brand.exit == .brand && LioSignInEntranceGroup.legal.exit == .legal)
    }

    @Test func chatComesInByTheTable() {
        typealias E = LioHandoffChatElement
        #expect(E.allCases.map(\.offset) == [0, 0.05, 0.12, 0.17, 0.25, 0.33, 0.40, 0.44])
        #expect(E.allCases.map(\.rise) == [12, 10, 16, 16, 16, 16, 16, 16])
        for element in E.allCases {
            let from = LioSignInHandoffTimeline.tc + element.offset
            #expect(element.progress(from) == 0)
            #expect(near(element.progress(from + 0.175), 0.875))
            #expect(near(element.progress(from + 0.35), 1))
        }
    }

    @Test func revealAndHandover() {
        typealias T = LioSignInHandoffTimeline
        #expect(near(T.reveal(0.5), 0))
        #expect(near(T.reveal(0.9), 500))
        #expect(near(T.reveal(1.3), 1000))
        #expect(near(T.flight(0.45), 0))
        #expect(near(T.flight(0.825), 0.5))
        #expect(near(T.flight(1.2), 1))
        #expect(near(T.handover(1.2), 0))
        #expect(near(T.handover(1.275), 0.5))
        #expect(near(T.handover(1.35), 1))
    }

    @Test func flightLinesTheVisibleHeadUpWithChatsAvatar() {
        // From the sign-in avatar (centre (195, 230), box 220) to the glass header's 64 pt Lio head (#2579).
        let start = CGRect(x: 195 - 110, y: 230 - 110, width: 220, height: 220)
        let target = CGRect(x: 195 - 32, y: 89.5 - 32, width: 64, height: 64)
        let begin = LioHandoffFlight.box(from: start, to: target, progress: 0)
        #expect(begin == start)
        let end = LioHandoffFlight.box(from: start, to: target, progress: 1)
        #expect(near(end.midX, 195) && near(end.midY, 89.5))
        // Both heads are the same artwork cut the same way, so the flown head's visible part is exactly as wide as
        // Chat's: the box lands on Chat's box.
        #expect(near(end.width * LioHandoffFlight.visibleWidth, 64 * LioHandoffFlight.chatVisibleWidth))
        #expect(near(end.width, 64))
        let half = LioHandoffFlight.box(from: start, to: target, progress: 0.5)
        #expect(near(half.width, (220 + 64) / 2))
        #expect(near(half.midY, (230 + 89.5) / 2))
    }
}
