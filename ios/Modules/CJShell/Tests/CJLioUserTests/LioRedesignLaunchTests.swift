import Testing
@testable import CJLioUser

struct LioRedesignLaunchTests {
    @Test func timingMatchesLaunchSpecification() {
        #expect(LioTheme.Motion.launchHold == 0.300)
        #expect(LioTheme.Motion.launchLiftEnd == 0.560)
        #expect(LioTheme.Motion.launchEnd == 0.900)
        #expect(LioTheme.Motion.launchStagger == 0.060)
        #expect(LioTheme.Motion.returnAfter == .seconds(14_400))
        #expect(LioTheme.Motion.returnNod == 0.300)
    }

    @Test @MainActor func launchDoesNotReplayWhenTheAppOpensOnTrips() {
        let saved = LioLaunchMotion.played
        defer { LioLaunchMotion.played = saved }
        LioLaunchMotion.played = false
        LioLaunchMotion.skipOutsideChat(enabled: false, tab: .trips)
        #expect(!LioLaunchMotion.played)
        LioLaunchMotion.skipOutsideChat(enabled: true, tab: .chat)
        #expect(!LioLaunchMotion.played)
        LioLaunchMotion.skipOutsideChat(enabled: true, tab: .trips)
        #expect(!LioLaunchMotion.claim(reduceMotion: false))
    }

    @Test @MainActor func oneLaunchPerProcessEvenWithReduceMotion() {
        let saved = LioLaunchMotion.played
        defer { LioLaunchMotion.played = saved }
        LioLaunchMotion.played = false
        #expect(LioLaunchMotion.claim(reduceMotion: false))
        #expect(!LioLaunchMotion.claim(reduceMotion: false))
        LioLaunchMotion.played = false
        #expect(!LioLaunchMotion.claim(reduceMotion: true))
        #expect(!LioLaunchMotion.claim(reduceMotion: false))
    }
}
