#if os(iOS)
import Foundation
import Testing
@testable import CJLioUser

/// The page background's glows (JT 2026-12-08): one movement for light and dark mode, eased at both ends, resting
/// halfway when still.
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
}
#endif
