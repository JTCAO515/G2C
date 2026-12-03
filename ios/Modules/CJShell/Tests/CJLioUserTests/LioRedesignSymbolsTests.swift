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

    /// Build 60 feedback (JT 2026-12-03): the category badge draws a pictogram, never the Chinese key.
    @Test func everyCategoryKeyHasItsOwnPictogram() {
        let keys: [Character] = ["行", "住", "食", "游", "购", "娱", "话", "钱", "急"]
        let names = keys.map(LioGlyphBadge.symbolName(for:))
        #expect(Set(LioGlyphBadge.symbols.keys) == Set(keys))
        #expect(Set(names).count == keys.count)
        #expect(!names.contains(LioGlyphBadge.fallbackSymbol))
        for name in names + [LioGlyphBadge.fallbackSymbol] {
            let ascii = name.unicodeScalars.allSatisfy { $0.isASCII }
            #expect(ascii, "\(name)")
        }
    }

    @Test func toolGroupsAllHaveAPictogram() {
        for group in LioToolCatalog.Group.allCases {
            #expect(LioGlyphBadge.symbols[group.glyph] != nil, "\(group.rawValue)")
        }
    }

    @Test func anUnknownKeyFallsBackToAPictogram() {
        #expect(LioGlyphBadge.symbolName(for: "京") == LioGlyphBadge.fallbackSymbol)
    }
}
