#if canImport(AppKit)
import AppKit
#endif
import Testing
@testable import CJLioUser

struct LioToolSuggestionIconTests {
    /// #2347: before the trip the row offers the Payment guide and Exchange rates side by side; they share the money
    /// key and used to draw the same card.
    @Test func paymentAndExchangeRatesDrawDifferentPictograms() throws {
        let payment = try #require(LioToolSuggestions.symbol(for: .payment))
        let currency = try #require(LioToolSuggestions.symbol(for: .currency))
        #expect(payment != currency)
        #expect(payment == LioGlyphBadge.symbolName(for: "钱"))
        #expect(currency == LioToolSuggestions.currencySymbol)
        #expect(LioToolSuggestions.pick(stage: .beforeTrip, hour: 10, available: [.payment, .currency]) == [.payment, .currency])
    }

    @Test func everyOtherToolKeepsItsCategoryPictogram() {
        for tool in LioTool.allCases where tool != .currency {
            #expect(LioToolSuggestions.symbol(for: tool) == LioToolCatalog.badgeKeyByTool[tool].map(LioGlyphBadge.symbolName(for:)),
                    "\(tool.rawValue)")
        }
    }

    @Test func theExchangeSymbolIsARealSFSymbol() {
        let ascii = LioToolSuggestions.currencySymbol.unicodeScalars.allSatisfy { $0.isASCII }
        #expect(ascii)
        #expect(LioToolSuggestions.currencySymbol != LioGlyphBadge.fallbackSymbol)
        #if canImport(AppKit)
        #expect(NSImage(systemSymbolName: LioToolSuggestions.currencySymbol, accessibilityDescription: nil) != nil)
        #expect(NSImage(systemSymbolName: LioGlyphBadge.symbolName(for: "钱"), accessibilityDescription: nil) != nil)
        #endif
    }
}
