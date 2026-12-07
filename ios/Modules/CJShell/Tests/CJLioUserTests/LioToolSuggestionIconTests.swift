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

    /// #2377: every row `pick` can return, at every stage and hour, draws each pictogram once.
    @Test func noSuggestionRowDrawsTheSamePictogramTwice() throws {
        for stage in LioTripStage.allCases {
            for hour in 0..<24 {
                let tools = LioToolSuggestions.pick(stage: stage, hour: hour, available: Set(LioTool.allCases))
                let symbols = try tools.map { try #require(LioToolSuggestions.symbol(for: $0), "\($0.rawValue)") }
                #expect(Set(symbols).count == symbols.count, "\(stage) \(hour):00 \(tools.map(\.rawValue)) \(symbols)")
            }
        }
    }

    /// The tools without a pictogram of their own keep their category's, as on the tools grid.
    @Test func everyOtherToolKeepsItsCategoryPictogram() {
        #expect(Set(LioToolSuggestions.ownSymbols.keys) == [.currency, .taxi, .returnHotel, .menuOrder, .showCards])
        for tool in LioTool.allCases where LioToolSuggestions.ownSymbols[tool] == nil {
            #expect(LioToolSuggestions.symbol(for: tool) == LioToolCatalog.badgeKeyByTool[tool].map(LioGlyphBadge.symbolName(for:)),
                    "\(tool.rawValue)")
        }
    }

    @Test func theToolsOwnSymbolsAreRealSFSymbols() {
        for (tool, symbol) in LioToolSuggestions.ownSymbols {
            let ascii = symbol.unicodeScalars.allSatisfy { $0.isASCII }
            #expect(ascii, "\(tool.rawValue)")
            #expect(symbol != LioGlyphBadge.fallbackSymbol, "\(tool.rawValue)")
            #expect(!LioGlyphBadge.symbols.values.contains(symbol), "\(tool.rawValue) reuses a category pictogram")
            #if canImport(AppKit)
            #expect(NSImage(systemSymbolName: symbol, accessibilityDescription: nil) != nil, "\(symbol)")
            #endif
        }
        #if canImport(AppKit)
        #expect(NSImage(systemSymbolName: LioGlyphBadge.symbolName(for: "钱"), accessibilityDescription: nil) != nil)
        #endif
    }
}
