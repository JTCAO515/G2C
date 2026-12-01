import Testing
@testable import CJLioUser

struct LioRedesignSymbolsTests {
    @Test func sealDimensionsMatchTheSpecification() {
        let sizes = LioSeal.Size.allCases
        #expect(sizes.map(\.sealWidth) == [28, 52, 76])
        #expect(sizes.map(\.sealHeight) == [28, 44, 76])
        #expect(sizes.map(LioTheme.Radius.seal) == [5, 6, 12])
        #expect(sizes.map(LioTheme.Typeface.sealTextSize) == [11, 18, 26])
    }

    @MainActor @Test func sealGrainIsRenderedAndCachedOnce() throws {
        let grain = try #require(LioSealGrain.image)
        #expect(grain.width == 64 && grain.height == 64)
        #expect(LioSealGrain.image === grain)
    }

    @Test func idleEyesOnlyBlinkWhileOnScreenAndActive() {
        #expect(LioEyes.shouldBlink(state: .idle, reduceMotion: false, visible: true, active: true, lowPower: false))
        #expect(!LioEyes.shouldBlink(state: .idle, reduceMotion: true, visible: true, active: true, lowPower: false))
        #expect(!LioEyes.shouldBlink(state: .idle, reduceMotion: false, visible: false, active: true, lowPower: false))
        #expect(!LioEyes.shouldBlink(state: .idle, reduceMotion: false, visible: true, active: false, lowPower: false))
        #expect(!LioEyes.shouldBlink(state: .idle, reduceMotion: false, visible: true, active: true, lowPower: true))
        for state: LioEyes.State in [.closed, .look(.left), .wide] {
            #expect(!LioEyes.shouldBlink(state: state, reduceMotion: false, visible: true, active: true, lowPower: false))
        }
    }
}
