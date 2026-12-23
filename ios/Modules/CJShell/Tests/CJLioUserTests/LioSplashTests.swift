import CoreGraphics
import Foundation
import Testing
@testable import CJLioUser

/// Splash E + T1 (coord/design-signin-A/SPEC.md §9): the switch, the timeline, the geometry and the scrim.
@Suite struct LioSplashTests {
    private static let shell = URL(fileURLWithPath: #filePath).deletingLastPathComponent().deletingLastPathComponent()
        .deletingLastPathComponent()
    private static let reference = CGSize(width: 390, height: 844)

    private func near(_ a: CGFloat, _ b: CGFloat, _ tolerance: CGFloat = 0.05) -> Bool { abs(a - b) <= tolerance }
    private func near(_ a: Double, _ b: Double, _ tolerance: Double = 1e-9) -> Bool { abs(a - b) <= tolerance }

    @Test func switchIsOffUnlessTheBuildSaysYes() throws {
        #expect(LioSplashFeature.infoKey == "G2CSplashEEnabled")
        #expect(LioSplashFeature.enabled(infoValue: "YES"))
        for value: Any? in [nil, "", "NO", "yes", "1", true, "$(G2C_SPLASH_E_ENABLED)"] {
            #expect(!LioSplashFeature.enabled(infoValue: value))
        }
        // Registered like every App flag (tooling/release/app_flags.json), and off in the release build.
        let ios = Self.shell.deletingLastPathComponent().deletingLastPathComponent()
        let plist = try String(contentsOf: ios.appendingPathComponent("App/Info.plist"), encoding: .utf8)
        #expect(plist.contains("<key>G2CSplashEEnabled</key><string>$(G2C_SPLASH_E_ENABLED)</string>"))
        let project = try String(contentsOf: ios.appendingPathComponent("CJProbeApp.xcodeproj/project.pbxproj"),
                                 encoding: .utf8)
        #expect(!project.contains("G2C_SPLASH_E_ENABLED"), "the setting stays unset in the project")
        let manifest = try #require(JSONSerialization.jsonObject(with: Data(contentsOf:
            ios.deletingLastPathComponent().appendingPathComponent("tooling/release/app_flags.json"))) as? [String: Any])
        let flags = try #require(manifest["flags"] as? [[String: String]])
        #expect(flags.contains(["setting": "G2C_SPLASH_E_ENABLED", "plist": "G2CSplashEEnabled"]))
    }

    @Test func playsOnlyOnceAndNeverUnderReduceMotion() {
        #expect(LioSplashMode.choose(enabled: true, alreadyPlayed: false, reduceMotion: false) == .full)
        #expect(LioSplashMode.choose(enabled: true, alreadyPlayed: false, reduceMotion: true) == .fade)
        #expect(LioSplashMode.choose(enabled: true, alreadyPlayed: true, reduceMotion: false) == .none)
        #expect(LioSplashMode.choose(enabled: true, alreadyPlayed: true, reduceMotion: true) == .none)
        #expect(LioSplashMode.choose(enabled: false, alreadyPlayed: false, reduceMotion: false) == .none)
    }

    /// #2566 review P1: a cold start that opens signed in (or restoring a session) spends the splash, so signing out
    /// later lands on the sign-in page without it.
    @Test func otherFirstScreenSpendsTheSplash() throws {
        var fresh = LioSplashOnce()
        #expect(fresh.mode(enabled: true, reduceMotion: false) == .full)
        #expect(fresh.mode(enabled: true, reduceMotion: true) == .fade)
        fresh.played()
        #expect(fresh.mode(enabled: true, reduceMotion: false) == .none)

        var signedIn = LioSplashOnce()
        signedIn.otherScreenShown()
        #expect(signedIn.mode(enabled: true, reduceMotion: false) == .none)
        #expect(signedIn.mode(enabled: true, reduceMotion: true) == .none)

        // The demo root reports every screen that is not the sign-in page, from its first frame on.
        let ios = Self.shell.deletingLastPathComponent().deletingLastPathComponent()
        let root = try String(contentsOf: ios.appendingPathComponent("App/DemoBetaApp.swift"), encoding: .utf8)
        #expect(root.contains(".onChange(of: showsSignIn, initial: true)"))
        #expect(root.contains("if !signIn { LioSplashLaunch.otherScreenShown() }"))
    }

    @Test func timeline() {
        #expect(LioSplashTimeline.intro == 2.97)
        #expect(LioSplashTimeline.hold == 0.2)
        #expect(LioSplashTimeline.transition == 0.9)
        #expect(LioSplashTimeline.reducedFade == 0.3)
        #expect(LioSplashTimeline.languageFade == 0.2)
        #expect(LioSplashTimeline.progress(elapsed: -1) == 0)
        #expect(LioSplashTimeline.progress(elapsed: 0) == 0)
        #expect(near(LioSplashTimeline.progress(elapsed: 0.45), 0.5))
        #expect(LioSplashTimeline.progress(elapsed: 0.9) == 1)
        #expect(LioSplashTimeline.progress(elapsed: 5) == 1)
        // smoothstep: slow at both ends, symmetric.
        #expect(LioSplashTimeline.progress(elapsed: 0.09) < 0.1)
        #expect(near(LioSplashTimeline.smoothstep(0.25) + LioSplashTimeline.smoothstep(0.75), 1))
        #expect(LioSplashTimeline.easeOutCubic(0) == 0 && LioSplashTimeline.easeOutCubic(1) == 1)
        #expect(near(LioSplashTimeline.easeOutCubic(0.5), 0.875))
    }

    @Test func paperBridgeIntoE() {
        #expect(LioSplashState.allCases.map(\.rawValue) == ["bridge", "playing", "transition", "done"])
        // t 0: exactly the system launch picture (seal shown, wall, scrim and glow not yet).
        #expect(LioSplashBridge.seal(0) == 1 && LioSplashBridge.sealScale(0) == 1)
        #expect(LioSplashBridge.wall(0) == 0 && LioSplashBridge.glow(0) == 0)
        // 0–0.30 s: the seal fades out and shrinks to 0.92.
        #expect(LioSplashBridge.seal(0.30) == 0 && near(LioSplashBridge.sealScale(0.30), 0.92))
        #expect(LioSplashBridge.seal(0.15) > 0 && LioSplashBridge.seal(0.15) < 1)
        // 0–0.45 s: the wall and scrim fade in, easeInOut; 0.15–0.45 s: the glow.
        #expect(near(LioSplashBridge.wall(0.225), 0.5) && LioSplashBridge.wall(0.45) == 1)
        #expect(LioSplashBridge.wall(0.05) < 0.05)
        #expect(LioSplashBridge.glow(0.15) == 0 && near(LioSplashBridge.glow(0.30), 0.5) && LioSplashBridge.glow(0.45) == 1)
        #expect(LioSplashBridge.videoStart == 0.35 && LioSplashBridge.length == 0.45)
        // 0.20–0.45 s: the brand, after the wall has darkened the paper.
        #expect(LioSplashBridge.brand(0.20) == 0 && LioSplashBridge.brand(0.45) == 1 && near(LioSplashBridge.brand(0.325), 0.5))
        #expect(LioSplashBridge.wall(0.20) > 0.3)
    }

    @Test func fadesFollowTheSpec() {
        // Video out over 0.55 → 0.67, avatar in over 0.50 → 0.62: they overlap, so Lio never disappears.
        #expect(LioSplashFades.video(0.55) == 1 && LioSplashFades.video(0.67) == 0 && near(LioSplashFades.video(0.61), 0.5))
        #expect(LioSplashFades.avatar(0.50) == 0 && LioSplashFades.avatar(0.62) == 1 && near(LioSplashFades.avatar(0.56), 0.5))
        for step in 0...100 {
            let p = Double(step) / 100
            #expect(max(LioSplashFades.video(p), LioSplashFades.avatar(p)) >= 0.5, "p \(p)")
        }
        #expect(LioSplashFades.glowOpacity(0) == 1 && LioSplashFades.glowOpacity(0.6) == 0)
        #expect(LioSplashFades.glowScale(0) == 1 && near(LioSplashFades.glowScale(0.6), 0.55) && near(LioSplashFades.glowScale(1), 0.55))
        #expect(LioSplashFades.brand(0) == 1 && LioSplashFades.brand(0.3) == 0)
        #expect(LioSplashFades.brandDrop(0) == 0 && LioSplashFades.brandDrop(0.3) == 18 && LioSplashFades.brandDrop(1) == 18)
        #expect(LioSplashFades.vanish(0) == 0 && LioSplashFades.vanish(0.55) == 1)
    }

    @Test func signInGroupsFloatUpInTurn() {
        let groups = LioSignInEntranceGroup.allCases
        #expect(groups.map(\.start) == [0.45, 0.53, 0.61, 0.69])
        for group in groups {
            #expect(group.progress(group.start) == 0)
            #expect(group.offset(group.start) == 24)
            #expect(group.progress(0) == 0)
            #expect(group.progress(1) == 1 && group.offset(1) == 0)
        }
        #expect(near(LioSignInEntranceGroup.brand.progress(0.8), 1))
        #expect(near(LioSignInEntranceGroup.fields.progress(0.53 + 0.175), 0.875))
        // Each later group is behind the one before it at every moment of the transition.
        for step in 0..<100 {
            let p = Double(step) / 100
            for (a, b) in zip(groups, groups.dropFirst()) { #expect(a.progress(p) >= b.progress(p)) }
        }
    }

    @Test func splashLayoutMatchesTheReferenceScreen() {
        let rest = LioSplashLayout.frame(screen: Self.reference)
        #expect(near(rest.video.minX, 45) && near(rest.video.minY, 133))
        #expect(near(rest.video.width, 300) && near(rest.video.height, 533.33, 0.01))
        // The head frame: (614, 575), 700 px → centre (215.6, 292.7), side 194.4 pt.
        #expect(near(rest.head.midX, 215.56) && near(rest.head.midY, 292.72) && near(rest.head.width, 194.44))
        #expect(near(rest.glow.minX, -35) && near(rest.glow.minY, 130))
        #expect(rest.glow.size == CGSize(width: 460, height: 480))
        #expect(rest.brandTop == 680)
        #expect(rest.vanishStart == 780)
    }

    @Test func smallScreensScaleLioDownAndKeepTheBrandOnScreen() {
        let se = CGSize(width: 375, height: 667)
        let rest = LioSplashLayout.frame(screen: se)
        #expect(rest.video.width < 300)
        #expect(near(rest.video.midX, se.width / 2))
        #expect(near(rest.brandTop, 503))
        // Bigger screens keep the reference sizes.
        let max = LioSplashLayout.frame(screen: CGSize(width: 440, height: 956))
        #expect(near(max.video.width, 300) && near(max.video.midX, 220))
    }

    @Test func headFrameLandsOnTheAvatar() {
        let rest = LioSplashLayout.frame(screen: Self.reference)
        let target = LioSplashLayout.fallbackTarget(screen: Self.reference)
        #expect(target == CGRect(x: 85, y: 120, width: 220, height: 220))
        #expect(LioSplashLayout.head(0, from: rest.head, to: target) == rest.head)
        let end = LioSplashLayout.head(1, from: rest.head, to: target)
        #expect(near(end.midX, 195) && near(end.midY, 230) && near(end.width, 220))
        // The whole video frame moves and scales with the head frame.
        let video = LioSplashLayout.video(for: end, rest: rest)
        let scale = 220 / rest.head.width
        #expect(near(video.width, rest.video.width * scale))
        let headInVideo = CGPoint(x: video.minX + 614 / 1080 * video.width, y: video.minY + 575 / 1920 * video.height)
        #expect(near(headInVideo.x, 195) && near(headInVideo.y, 230))
        #expect(LioSplashLayout.video(for: rest.head, rest: rest) == rest.video)
        // The avatar modifier's transform: identity once the head frame is the avatar.
        let fit = LioSplashLayout.fit(target, onto: end)
        #expect(near(fit.scale, 1) && near(fit.offset.width, 0) && near(fit.offset.height, 0))
        let start = LioSplashLayout.fit(target, onto: rest.head)
        #expect(near(start.scale, rest.head.width / 220) && near(start.offset.width, 20.56))
    }

    @Test func vanishingLineRisesToBelowTheHead() {
        let rest = LioSplashLayout.frame(screen: Self.reference)
        let target = LioSplashLayout.fallbackTarget(screen: Self.reference)
        #expect(LioSplashLayout.vanishLine(0, head: rest.head, rest: rest) == 780)
        let mid = LioSplashLayout.head(0.55, from: rest.head, to: target)
        #expect(near(LioSplashLayout.vanishLine(0.55, head: mid, rest: rest), mid.midY + 0.55 * mid.height))
        let end = LioSplashLayout.head(1, from: rest.head, to: target)
        #expect(near(LioSplashLayout.vanishLine(1, head: end, rest: rest), 230 + 0.55 * 220))
        var last = CGFloat.infinity
        for step in 0...55 {
            let p = Double(step) / 100
            let line = LioSplashLayout.vanishLine(p, head: LioSplashLayout.head(p, from: rest.head, to: target), rest: rest)
            #expect(line <= last)
            last = line
        }
    }

    @Test func glowShrinksAboutTheHeadCentre() {
        let rest = LioSplashLayout.frame(screen: Self.reference)
        #expect(LioSplashLayout.glow(0, head: rest.head, rest: rest) == rest.glow)
        let glow = LioSplashLayout.glow(0.6, head: rest.head, rest: rest)
        #expect(near(glow.width, 460 * 0.55) && near(glow.height, 480 * 0.55))
        // The head centre keeps its place inside the glow.
        let before = (rest.head.midX - rest.glow.minX) / rest.glow.width
        let after = (rest.head.midX - glow.minX) / glow.width
        #expect(near(before, after, 1e-6))
    }

    @Test func scrimTurnsIntoTheSignInScrim() {
        let start = LioSplashScrim.stops(0), end = LioSplashScrim.stops(1)
        #expect(start.map(\.location) == [0, 0.22, 0.52, 0.55, 1])
        // p 0: the splash scrim, .66 → .70 at 55 % → .88.
        #expect(near(start[0].alpha, 0.66) && near(start[3].alpha, 0.70) && near(start[4].alpha, 0.88))
        #expect(near(start[0].red, 12.0 / 255) && near(start[0].blue, 14.0 / 255))
        // p 1: exactly design A's scrim at every stop.
        for stop in end {
            #expect(near(stop.alpha, LioSignInAWall.maskAlpha(at: stop.location)), "\(stop.location)")
        }
        #expect(near(end[0].red, 0) && near(end[0].alpha, 0.15) && near(end[1].alpha, 0))
        let half = LioSplashScrim.stops(0.5)
        #expect(near(half[1].alpha, (LioSplashScrim.sample(LioSplashScrim.splash, at: 0.22).alpha + 0) / 2))
    }

    @Test func loadingDotsTakeTurns() {
        for index in 0..<3 {
            for step in 0..<24 {
                let value = LioSplashBrandMetrics.dotOpacity(index: index, time: Double(step) * 0.05)
                #expect(value >= 0.3 - 1e-9 && value <= 1 + 1e-9)
            }
        }
        #expect(near(LioSplashBrandMetrics.dotOpacity(index: 0, time: 0), 1))
        #expect(near(LioSplashBrandMetrics.dotOpacity(index: 1, time: 0.4), 1))
        #expect(near(LioSplashBrandMetrics.dotOpacity(index: 2, time: 0.8), 1))
        #expect(near(LioSplashBrandMetrics.dotOpacity(index: 0, time: 1.2), 1))
        #expect(near(LioSplashBrandMetrics.dotOpacity(index: 0, time: 0.6), 0.3))
    }

    /// The intro ships in the package as HEVC with alpha (`hvc1`), muted: the file has a single video track.
    @Test func introVideoIsBundledAsHEVCWithoutAudio() throws {
        let file = Self.shell.appendingPathComponent("Sources/CJLioUser/Resources/Splash/LioSplash.mov")
        let data = try Data(contentsOf: file)
        #expect(data.count > 3_000_000 && data.count < 6_000_000)
        #expect(data.range(of: Data("hvc1".utf8)) != nil)
        #expect(data.range(of: Data("soun".utf8)) == nil)
        let package = try String(contentsOf: Self.shell.appendingPathComponent("Package.swift"), encoding: .utf8)
        #expect(package.contains(#".copy("Resources/Splash/LioSplash.mov")"#))
    }

    @Test func splashResourcesRemoveObserversAndCancelTasksOnDeinit() async throws {
        final class Counter: @unchecked Sendable {
            private let lock = NSLock()
            private var value = 0
            func increment() { lock.withLock { value += 1 } }
            var count: Int { lock.withLock { value } }
        }

        let centre = NotificationCenter()
        let name = Notification.Name("cj.lio.splash.resources.test")
        let notifications = Counter()
        let taskRan = Counter()

        let task: Task<Void, Never>
        do {
            let resources = LioSplashResources(centre: centre)
            resources.addObserver(centre.addObserver(forName: name, object: nil, queue: nil) { _ in
                notifications.increment()
            })
            let id = UUID()
            let created = Task {
                do {
                    try await Task.sleep(for: .seconds(5))
                    taskRan.increment()
                } catch {
                    return
                }
            }
            resources.addTask(created, for: id)
            task = created
            centre.post(name: name, object: nil)
            #expect(notifications.count == 1)
            #expect(!task.isCancelled)
        }

        #expect(task.isCancelled)
        await task.value
        centre.post(name: name, object: nil)
        #expect(notifications.count == 1)
        #expect(taskRan.count == 0)
    }

    @Test func splashResourcesClearIsIdempotentAndCancelsTasks() async {
        final class Counter: @unchecked Sendable {
            private let lock = NSLock()
            private var value = 0
            func increment() { lock.withLock { value += 1 } }
            var count: Int { lock.withLock { value } }
        }

        let centre = NotificationCenter()
        let name = Notification.Name("cj.lio.splash.resources.clear.test")
        let hits = Counter()
        let resources = LioSplashResources(centre: centre)
        resources.addObserver(centre.addObserver(forName: name, object: nil, queue: nil) { _ in
            hits.increment()
        })
        let task = Task<Void, Never> {
            _ = try? await Task.sleep(for: .seconds(5))
        }
        resources.addTask(task, for: UUID())
        resources.clear()
        resources.clear()
        #expect(task.isCancelled)
        centre.post(name: name, object: nil)
        #expect(hits.count == 0)
        await task.value
    }
}
