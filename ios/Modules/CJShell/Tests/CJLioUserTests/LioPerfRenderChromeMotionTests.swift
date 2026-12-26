import CoreGraphics
import Foundation
import SwiftUI
import Testing
@testable import CJLioUser

/// Build 108 performance PR-B verification (Refs #3653):
/// 1. Single root `LioAskLioBackground` (CALayer @ 12–15 fps, zero `TimelineView`/`GeometryReader`,
///    auto-pausing on Reduce Motion, `.background`, typing, scrolling, and pushed/modal occlusion).
/// 2. Zero dual-offscreen FBO shadow in `LioFloatingSurface` + cached downsampling for 28pt/22pt `LioPortrait`.
/// 3. Instant tab switching (`Transaction(disablesAnimations: true)`), 0.22s local capsule spring,
///    direct `@Observable` router observation (no `hosting.rootView` overwrite in `updateUIView`),
///    and non-destructive keyboard hiding for `LioFloatingTabBar`.
/// 4. `LioMotionPortrait` pause-without-destroy on tab switch, still frame on idle/typing, zero `AVAudioSession` IPC.
struct LioPerfRenderChromeMotionTests {
    private static var sourcesURL: URL {
        URL(fileURLWithPath: #filePath)
            .deletingLastPathComponent() // CJLioUserTests
            .deletingLastPathComponent() // Tests
            .deletingLastPathComponent() // CJShell
            .appendingPathComponent("Sources/CJLioUser")
    }

    private func loadSource(_ relativePath: String) throws -> String {
        try String(contentsOf: Self.sourcesURL.appendingPathComponent(relativePath), encoding: .utf8)
    }

    private func slice(_ source: String, from marker: String, until endMarker: String) throws -> String {
        let start = try #require(source.range(of: marker), "Missing start marker: \(marker)")
        let rest = source[start.lowerBound...]
        let end = try #require(rest.range(of: endMarker), "Missing end marker: \(endMarker)")
        return String(rest[..<end.lowerBound])
    }

    private static func makeTestCGImage(width: Int, height: Int) throws -> CGImage {
        let context = try #require(CGContext(
            data: nil,
            width: width,
            height: height,
            bitsPerComponent: 8,
            bytesPerRow: 0,
            space: CGColorSpaceCreateDeviceRGB(),
            bitmapInfo: CGImageAlphaInfo.premultipliedLast.rawValue
        ))
        context.setFillColor(CGColor(red: 0.75, green: 0.25, blue: 0.20, alpha: 1.0))
        context.fill(CGRect(x: 0, y: 0, width: width, height: height))
        return try #require(context.makeImage())
    }

    // MARK: - 1. Single Root Background & Auto-Pause State Machine

    @MainActor
    @Test func backgroundPlaybackControllerPausesOnReduceMotionBackgroundTypingScrollingAndNestedOcclusion() {
        #expect(LioBackgroundPlaybackController.minPreferredFPS == 12)
        #expect(LioBackgroundPlaybackController.maxPreferredFPS == 15)
        #expect(LioBackgroundPlaybackController.preferredFPS == 15)
        #expect(LioBackgroundPlaybackController.frameInterval == 1.0 / 15.0)

        let controller = LioBackgroundPlaybackController()
        #expect(!controller.isTyping)
        #expect(!controller.isScrolling)
        #expect(!controller.isOccluded)
        #expect(!controller.isPaused(reduceMotion: false, scenePhase: .active))

        // Reduce Motion and `.background` settle at resting midpoint; brief `.inactive` does not jump.
        #expect(LioBackgroundPlaybackController.shouldRestAtMidpoint(reduceMotion: true, scenePhase: .active))
        #expect(LioBackgroundPlaybackController.shouldRestAtMidpoint(reduceMotion: false, scenePhase: .background))
        #expect(!LioBackgroundPlaybackController.shouldRestAtMidpoint(reduceMotion: false, scenePhase: .inactive))
        #expect(controller.isPaused(reduceMotion: true, scenePhase: .active))
        #expect(controller.isPaused(reduceMotion: false, scenePhase: .background))
        #expect(!controller.isPaused(reduceMotion: false, scenePhase: .inactive))

        // Typing pauses and resumes cleanly.
        controller.setTyping(true)
        #expect(controller.isTyping)
        #expect(controller.isPaused(reduceMotion: false, scenePhase: .active))
        controller.setTyping(false)
        #expect(!controller.isTyping)
        #expect(!controller.isPaused(reduceMotion: false, scenePhase: .active))

        // Explicit scrolling pauses and resumes cleanly.
        controller.setScrolling(true)
        #expect(controller.isScrolling)
        #expect(controller.isPaused(reduceMotion: false, scenePhase: .active))
        controller.setScrolling(false)
        #expect(!controller.isPaused(reduceMotion: false, scenePhase: .active))

        // Nested pushed pages / modal sheets reference-count occlusion tokens.
        let pushedPageToken = UUID()
        let modalSheetToken = UUID()
        controller.beginOcclusion(pushedPageToken)
        #expect(controller.isOccluded)
        #expect(controller.isPaused(reduceMotion: false, scenePhase: .active))
        controller.beginOcclusion(modalSheetToken)
        controller.endOcclusion(modalSheetToken)
        #expect(controller.isOccluded)
        #expect(controller.isPaused(reduceMotion: false, scenePhase: .active))
        controller.endOcclusion(pushedPageToken)
        #expect(!controller.isOccluded)
        #expect(!controller.isPaused(reduceMotion: false, scenePhase: .active))
    }

    @Test func singleRootBackgroundArchitectureEliminatesPerTabAndPageCanvasDuplication() throws {
        let tabContainer = try loadSource("LioTabContainer.swift")
        let chrome = try loadSource("LioGlassChrome.swift")

        // Exactly ONE root `LioAskLioBackground()` in `LioTabContainer.body`, zero inside `page(_:_:)`.
        let pageMethod = try slice(tabContainer, from: "private func page<Content: View>", until: "var body: some View {")
        #expect(!pageMethod.contains("LioAskLioBackground"))
        let tabBody = try slice(tabContainer, from: "var body: some View {", until: "/// Taps on the already selected tab.")
        #expect(tabBody.components(separatedBy: "LioAskLioBackground()").count - 1 == 1)
        #expect(tabBody.contains("backgroundPlayback.setTyping(true)"))
        #expect(tabBody.contains("backgroundPlayback.setTyping(false)"))
        #expect(tabBody.contains(".environment(\\.lioBackgroundPlayback, backgroundPlayback)"))

        // `LioPageCanvas` must NEVER instantiate `LioAskLioBackground()`.
        let pageCanvas = try slice(chrome, from: "struct LioPageCanvas: View {", until: "/// On `paper`, the navigation bar")
        #expect(!pageCanvas.contains("LioAskLioBackground("))
        #expect(pageCanvas.contains("LioPageCanvasBackdrop("))
        #expect(pageCanvas.contains("LioAskLioCanvasUIView(animated: false)"))
        #expect(pageCanvas.contains("playback?.beginOcclusion("))
        #expect(pageCanvas.contains("playback?.endOcclusion("))

        // `LioAskLioBackground` uses lightweight CALayer + 12–15 fps CADisplayLink on `.default` mode,
        // with ZERO `TimelineView` and ZERO `GeometryReader`.
        let backgroundSlice = try slice(chrome, from: "struct LioAskLioBackground: View {", until: "// MARK: - Page canvas")
        #expect(!backgroundSlice.contains("TimelineView"))
        #expect(!backgroundSlice.contains("GeometryReader"))
        #expect(backgroundSlice.contains("CAGradientLayer"))
        #expect(backgroundSlice.contains("CADisplayLink"))
        #expect(backgroundSlice.contains("forMode: .default"))
        #expect(backgroundSlice.contains("CAFrameRateRange("))
        #expect(backgroundSlice.contains("frameInterval: TimeInterval = 1.0 / 15.0"))
    }

    // MARK: - 2. Floating Surface Zero Offscreen FBO + Portrait Downsampling Cache

    @Test func floatingSurfaceRemovesDualOffscreenShadowFBO() throws {
        let surface = try loadSource("LioFloatingSurface.swift")
        #expect(!surface.contains(".compositingGroup()"))
        #expect(!surface.contains(".destinationOut"))
        #expect(!surface.contains(".mask {"))
        #expect(surface.contains(".glassEffect(.regular.tint(LioGlassPalette.tint).interactive(interactive), in: shape)"))
        #expect(surface.contains("shape.fill(LioGlassPalette.solid)"))
        #expect(surface.contains("shape.fill(.ultraThinMaterial)"))
        #expect(surface.contains(".shadow(color: LioGlassPalette.shadow, radius: LioGlassMetrics.surfaceShadowBlur, y: 4)"))
        #expect(surface.contains(".overlay { rim }"))
    }

    @MainActor
    @Test func portraitDownsamplerScales1024MasterTo28ptAnd22ptAndCachesPerPixelBucket() throws {
        #expect(LioPortraitDownsampler.targetPixelSide(pointSize: 28, displayScale: 1) == 28)
        #expect(LioPortraitDownsampler.targetPixelSide(pointSize: 28, displayScale: 2) == 56)
        #expect(LioPortraitDownsampler.targetPixelSide(pointSize: 28, displayScale: 3) == 84)
        #expect(LioPortraitDownsampler.targetPixelSide(pointSize: 22, displayScale: 3) == 66)

        let master1024 = try Self.makeTestCGImage(width: 1024, height: 1024)
        let cache = LioPortraitCGImageCache { master1024 }

        // 28pt @ 3x -> exact 84×84 thumbnail (148× fewer pixels than 1024×1024).
        let thumb28First = try #require(cache.image(pointSize: 28, displayScale: 3))
        #expect(thumb28First.width == 84)
        #expect(thumb28First.height == 84)
        #expect(cache.sourceLoadCount == 1)
        #expect(cache.downsampleCount == 1)

        // Repeated reads hit cache without reloading or re-downsampling.
        for _ in 0..<10 {
            let hit = try #require(cache.image(pointSize: 28, displayScale: 3))
            #expect(hit.width == 84 && hit.height == 84)
        }
        #expect(cache.sourceLoadCount == 1)
        #expect(cache.downsampleCount == 1)

        // 22pt @ 3x -> exact 66×66 thumbnail cached independently alongside 84×84.
        let thumb22 = try #require(cache.image(pointSize: 22, displayScale: 3))
        #expect(thumb22.width == 66 && thumb22.height == 66)
        #expect(cache.cachedPixelSides == Set([84, 66]))
        #expect(cache.sourceLoadCount == 2)
        #expect(cache.downsampleCount == 2)

        // Never upscales a smaller source.
        let small64 = try Self.makeTestCGImage(width: 64, height: 64)
        let noUpscale = try #require(LioPortraitDownsampler.downsample(small64, targetPixelSide: 240))
        #expect(noUpscale.width == 64 && noUpscale.height == 64)

        // Non-square source aspect-fills cleanly to exact square pixel bounds.
        let wide = try Self.makeTestCGImage(width: 400, height: 200)
        let square = try #require(LioPortraitDownsampler.downsample(wide, targetPixelSide: 84))
        #expect(square.width == 84 && square.height == 84)

        // `LioPortrait` routes through `LioPortraitCache`.
        let invitation = try loadSource("LioInvitationView.swift")
        let portrait = try slice(invitation, from: "public struct LioPortrait: View {", until: "public struct LioInvitationView<")
        #expect(portrait.contains("LioPortraitCache.image(pointSize: size, displayScale: displayScale)"))
        #expect(portrait.contains("@Environment(\\.displayScale)"))
    }

    // MARK: - 3. Floating Tab Bar Instant Switch, Observable Host & Non-Destructive Hide

    @Test func floatingTabBarSwitchesInstantlyObservesRouterDirectlyAndHidesWithoutTeardown() throws {
        #expect(LioFloatingTabBarMotion.springResponse == 0.22)
        #expect(LioFloatingTabBarMotion.instantTabTransaction().disablesAnimations)

        let tabContainer = try loadSource("LioTabContainer.swift")
        let tabBody = try slice(tabContainer, from: "var body: some View {", until: "/// Taps on the already selected tab.")
        // Never tears down `LioTabBarHost` when keyboard shows/hides.
        #expect(!tabBody.contains("if barShown"))
        #expect(tabBody.contains("LioTabBarHost(router: router,"))
        #expect(tabBody.contains(".opacity(barShown ? 1 : 0)"))
        #expect(tabBody.contains(".allowsHitTesting(barShown)"))
        #expect(tabBody.contains(".accessibilityHidden(!barShown)"))
        #expect(tabContainer.contains("LioFloatingTabBarMotion.instantTabTransaction()"))

        let chrome = try loadSource("LioGlassChrome.swift")
        let host = try slice(chrome, from: "struct LioTabBarHost: UIViewRepresentable {", until: "/// Trips, Toolkit and Me")
        #expect(!host.contains("hosting.rootView ="))
        #expect(host.contains("let router: LioRouter"))
        #expect(host.contains("accessibilityElementsHidden = !isVisible"))
        #expect(host.contains("isUserInteractionEnabled = isVisible"))

        let bar = try slice(chrome, from: "struct LioFloatingTabBar: View {", until: "#endif")
        #expect(bar.contains("let model: LioTabBarModel"))
        #expect(bar.contains("@State private var indicatorTab: LioTab"))
        #expect(bar.contains("withTransaction(LioFloatingTabBarMotion.instantTabTransaction()) {"))
        #expect(bar.contains("model.router.tab = tab"))
        #expect(bar.contains("indicatorTab = tab"))
        #expect(bar.contains("isAppActive: scenePhase == .active && model.isVisible"))
    }

    // MARK: - 4. Motion Portrait State Rules & Typing/Tab-Switch Pause

    @Test func motionPortraitStateRulesPauseOnIdleTypingAndTabSwitch() {
        #expect(!LioMotionPortraitState.idle.playsVideo)
        #expect(LioMotionPortraitState.thinking.playsVideo)
        #expect(LioMotionPortraitState.searching.playsVideo)
        #expect(LioMotionPortraitState.speaking.playsVideo)

        #expect(!LioMotionPortraitState.shouldPlayVideo(
            state: .idle, enabled: true, reduceMotion: false, isSceneActive: true, settingsOpen: false, sessionSuspended: false
        ))
        #expect(LioMotionPortraitState.shouldPlayVideo(
            state: .thinking, enabled: true, reduceMotion: false, isSceneActive: true, settingsOpen: false, sessionSuspended: false
        ))
        #expect(!LioMotionPortraitState.shouldPlayVideo(
            state: .speaking, enabled: true, reduceMotion: false, isSceneActive: true, settingsOpen: false, sessionSuspended: false, isTyping: true
        ))
        #expect(!LioMotionPortraitState.shouldPlayVideo(
            state: .speaking, enabled: true, reduceMotion: false, isSceneActive: true, settingsOpen: false, sessionSuspended: false, isChatTabVisible: false
        ))
        // Player may stay warm (retained) even while tab is hidden / typing / idle.
        #expect(LioMotionPortraitState.mayRetainPlayer(
            enabled: true, reduceMotion: false, isSceneActive: true, settingsOpen: false, sessionSuspended: false
        ))
        // Hard-release conditions never retain player.
        #expect(!LioMotionPortraitState.mayRetainPlayer(
            enabled: false, reduceMotion: false, isSceneActive: true, settingsOpen: false, sessionSuspended: false
        ))
        #expect(!LioMotionPortraitState.mayRetainPlayer(
            enabled: true, reduceMotion: true, isSceneActive: true, settingsOpen: false, sessionSuspended: false
        ))
        #expect(!LioMotionPortraitState.mayRetainPlayer(
            enabled: true, reduceMotion: false, isSceneActive: false, settingsOpen: false, sessionSuspended: false
        ))
        #expect(!LioMotionPortraitState.mayRetainPlayer(
            enabled: true, reduceMotion: false, isSceneActive: true, settingsOpen: true, sessionSuspended: false
        ))
        #expect(!LioMotionPortraitState.mayRetainPlayer(
            enabled: true, reduceMotion: false, isSceneActive: true, settingsOpen: false, sessionSuspended: true
        ))
    }
}
