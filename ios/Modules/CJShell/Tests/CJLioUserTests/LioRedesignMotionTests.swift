import Testing
@testable import CJLioUser

struct LioRedesignMotionTests {
    @Test func motifsUseTheSpecifiedTimings() {
        typealias Motion = LioTheme.Motion
        #expect(Motion.Press.duration == 0.46)
        #expect(Motion.Press.impactFraction == 0.55 && Motion.Press.reboundFraction == 0.78)
        #expect(Motion.Press.startScale == 1.8 && Motion.Press.impactScale == 0.93 && Motion.Press.reboundScale == 1.04)
        #expect(Motion.Press.startRotation == -16 && Motion.Press.endRotation == -5)
        #expect(Motion.Press.hostDuration == 0.3 && Motion.Press.hostDelay == 0.22 && Motion.Press.hostScale == 0.982)
        #expect(Motion.Press.successDelay == 0.08)

        #expect(Motion.Wake.duration == 1.1 && Motion.Wake.closedScale == 0.08)
        #expect(Motion.Wake.avatarScale == 0.8 && Motion.Wake.avatarDuration == 0.4 && Motion.Wake.avatarBounce == 0.2)

        #expect(Motion.Unroll.stopInterval == .milliseconds(300) && Motion.Unroll.dayGap == .milliseconds(120))
        #expect(Motion.Unroll.lineDuration(total: 0) == 0)
        #expect(abs(Motion.Unroll.lineDuration(total: 3) - 0.9) < 0.0001)
        #expect(Motion.Unroll.lineDuration(total: 10) == 1.5)
        #expect(Motion.Unroll.stopOffset == -9 && Motion.Unroll.stopResponse == 0.34 && Motion.Unroll.stopDamping == 0.7)

        #expect(Motion.Flip.response == 0.5 && Motion.Flip.damping == 0.72)
        #expect(Motion.Flip.perspective == 0.5 && Motion.Flip.midpoint == 90 && Motion.Flip.endAngle == 180)
        #expect(Motion.Flip.fadeDuration == 0.2)
    }

    @Test func reduceMotionSkipsEverySpatialAnimation() {
        for motif in LioMotif.allCases {
            #expect(motif.rendering(reduceMotion: false) == .spatial)
            #expect(motif.rendering(reduceMotion: true) == (motif == .flip ? .crossfade : .immediate))
        }
    }

    @MainActor @Test func reducedPressOnlyEmitsSuccess() async throws {
        var events: [LioHaptics.Event] = []
        let haptics = LioHaptics { events.append($0) }
        try await playLioPressHaptics(reduceMotion: true, haptics: haptics)
        #expect(events == [.pressDone])
    }
}
