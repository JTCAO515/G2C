#if os(iOS)
import Foundation
import SwiftUI
import Testing
import UIKit
@testable import CJLioUser

/// The page background's glows (JT 2026-12-08) and PR-B 15 fps CALayer playback pause guards:
/// one movement for light and dark mode, eased at both ends, resting halfway when still, and
/// pausing cleanly on Reduce Motion, `.background`, typing, or occlusion.
struct LioAskLioBackgroundTests {
    private typealias Motion = LioAskLioBackground.Motion

    @Test func progressGoesThereAndBackEasingAtBothEnds() {
        let half = Motion.redHalfCycle
        #expect(abs(Motion.progress(0, halfCycle: half)) < 1e-9)
        #expect(abs(Motion.progress(half / 2, halfCycle: half) - 0.5) < 1e-9)
        #expect(abs(Motion.progress(half, halfCycle: half) - 1) < 1e-9)
        #expect(abs(Motion.progress(half * 2, halfCycle: half)) < 1e-9)
        // Eased: barely moving just after either end.
        #expect(Motion.progress(half * 0.05, halfCycle: half) < 0.01)
        #expect(Motion.progress(half * 0.95, halfCycle: half) > 0.99)
    }

    @Test func stillGlowsRestHalfway() {
        #expect(Motion.red(at: nil) == .between(Motion.redFrom, Motion.redTo, 0.5))
        #expect(Motion.violet(at: nil) == .between(Motion.violetFrom, Motion.violetTo, 0.5))
    }

    @Test func glowsMoveInTurnAndNeverFallIntoStep() {
        // Red rises and fades while violet sinks and brightens.
        #expect(Motion.redTo.y < Motion.redFrom.y && Motion.redTo.opacity < Motion.redFrom.opacity)
        #expect(Motion.violetTo.y > Motion.violetFrom.y && Motion.violetTo.opacity > Motion.violetFrom.opacity)
        // Round trips of 9 s and 11 s.
        #expect(Motion.redHalfCycle * 2 == 9 && Motion.violetHalfCycle * 2 == 11)
    }

    @Test func frameIntervalTargets15FpsAndPausesOnInteractionAndOcclusion() {
        #expect(LioAskLioBackground.frameInterval == 1.0 / 15.0)
        #expect(!LioAskLioBackground.shouldPause(reduceMotion: false, scenePhase: .active))
        #expect(LioAskLioBackground.shouldPause(reduceMotion: true, scenePhase: .active))
        #expect(LioAskLioBackground.shouldPause(reduceMotion: false, scenePhase: .background))
        #expect(!LioAskLioBackground.shouldPause(reduceMotion: false, scenePhase: .inactive))

        #expect(!LioAskLioBackground.shouldPause(reduceMotion: false, scenePhase: .active, isTyping: false, isOccluded: false))
        #expect(LioAskLioBackground.shouldPause(reduceMotion: false, scenePhase: .active, isTyping: true, isOccluded: false))
        #expect(LioAskLioBackground.shouldPause(reduceMotion: false, scenePhase: .active, isTyping: false, isOccluded: true))
    }

    @MainActor @Test func staticCanvasNeverStartsDisplayLinkAndAnimatedCanvasStopsWhenPaused() {
        let staticView = LioAskLioCanvasUIView(animated: false, staticClockTime: 1.5)
        staticView.frame = CGRect(x: 0, y: 0, width: 390, height: 844)
        staticView.layoutIfNeeded()
        #expect(!staticView.isDisplayLinkRunning)

        let animatedView = LioAskLioCanvasUIView(animated: true)
        animatedView.frame = CGRect(x: 0, y: 0, width: 390, height: 844)
        animatedView.layoutIfNeeded()
        // Detached from window -> display link stays stopped.
        #expect(!animatedView.isDisplayLinkRunning)
        animatedView.updatePlayback(paused: true, restAtMidpoint: false)
        #expect(!animatedView.isDisplayLinkRunning)
        animatedView.updatePlayback(paused: true, restAtMidpoint: true)
        #expect(!animatedView.isDisplayLinkRunning)
    }

    @MainActor @Test func tabBarContainerApplyVisibilityTogglesHiddenInteractionAndAccessibilityWithoutTeardown() {
        let router = LioRouter(tab: .chat, toolsShown: true)
        let model = LioTabBarModel(
            router: router,
            language: .english,
            toolsShown: true,
            isVisible: true,
            handoff: nil,
            haptics: LioHaptics(emit: { _ in }),
            reselect: { _ in }
        )
        let container = LioTabBarHost.Container(model: model)
        let initialHosting = container.hosting

        container.applyVisibility(false)
        #expect(container.isHidden)
        #expect(!container.isUserInteractionEnabled)
        #expect(!container.hosting.view.isUserInteractionEnabled)
        #expect(container.accessibilityElementsHidden)
        #expect(container.accessibilityElements?.isEmpty == true)
        #expect(container.hosting === initialHosting)

        container.applyVisibility(true)
        #expect(!container.isHidden)
        #expect(container.isUserInteractionEnabled)
        #expect(container.hosting.view.isUserInteractionEnabled)
        #expect(!container.accessibilityElementsHidden)
        #expect(container.accessibilityElements?.count == 1)
        #expect(container.hosting === initialHosting)
    }

    @MainActor @Test func pageCanvasBackdropDefersOcclusionCachesHierarchyWalkAndReleasesOnDetach() async {
        let playback = LioBackgroundPlaybackController()
        playback.latestClockSnapshot = 2.25
        let window = UIWindow(frame: CGRect(x: 0, y: 0, width: 390, height: 844))
        let host = UIView(frame: window.bounds)
        window.addSubview(host)

        let backdrop = LioPageCanvasBackdropView(frame: host.bounds)
        backdrop.playback = playback
        host.addSubview(backdrop)

        // Repeated layout passes on the same (window, superview) must not re-walk responder hierarchy
        // and must not synchronously mutate @Observable playback state.
        #expect(!playback.isOccluded)
        let initialWalks = backdrop.hierarchyResolutionCount
        #expect(initialWalks == 1)
        backdrop.setNeedsLayout()
        backdrop.layoutIfNeeded()
        backdrop.frame = CGRect(x: 0, y: 0, width: 390, height: 500)
        backdrop.layoutIfNeeded()
        #expect(backdrop.hierarchyResolutionCount == initialWalks)
        #expect(!playback.isOccluded)

        // Coalesced async task applies occlusion on next MainActor turn.
        await Task.yield()
        await Task.yield()
        #expect(playback.isOccluded)

        // Removing from window releases occlusion asynchronously.
        backdrop.removeFromSuperview()
        await Task.yield()
        await Task.yield()
        #expect(!playback.isOccluded)
    }
}
#endif
