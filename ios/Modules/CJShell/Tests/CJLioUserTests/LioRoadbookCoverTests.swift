import SwiftUI
import Testing
@testable import CJLioUser

@MainActor struct LioRoadbookCoverTests {
    @Test func scrollParallaxStopsWithReduceMotion() {
        #expect(LioRoadbookCover.parallaxOffset(phase: .topLeading, reduceMotion: false) == -8)
        #expect(LioRoadbookCover.parallaxOffset(phase: .identity, reduceMotion: false) == 0)
        #expect(LioRoadbookCover.parallaxOffset(phase: .bottomTrailing, reduceMotion: false) == 8)
        #expect(LioRoadbookCover.parallaxOffset(phase: .topLeading, reduceMotion: true) == 0)
        #expect(LioRoadbookCover.parallaxOffset(phase: .bottomTrailing, reduceMotion: true) == 0)
    }
}
