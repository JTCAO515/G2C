import Testing
@testable import CJLioUser

/// #1421 item 1: "插件" becomes "工具 / Tools", shown as a two-column card grid.
struct LioToolCatalogTests {
    @Test func tabAndPageAreCalledToolsInBothLanguages() {
        #expect(LioToolCatalog.title(.chinese) == "工具")
        #expect(LioToolCatalog.title(.english) == "Tools")
    }

    @Test func everyCardHasAnIconNameAndOneSentenceInBothLanguages() {
        for tool in LioTool.allCases {
            #expect(!tool.symbol.isEmpty)
            #expect(tool.identifier.hasPrefix("lio.tools."))
            for language in [LioLanguage.english, .chinese] {
                let name = tool.name(language)
                let summary = tool.summary(language)
                #expect(!name.isEmpty && !summary.isEmpty)
                #expect(summary.count <= (language == .chinese ? 11 : 44), "\(tool) summary should fit the card at the default size")
                #expect(!summary.contains("插件") && !summary.localizedStandardContains("plugin"))
            }
        }
        #expect(Set(LioTool.allCases.map(\.identifier)).count == LioTool.allCases.count)
    }

    @Test func hiddenToolsAreLeftOut() {
        let none = LioToolCatalog.cards(.init())
        #expect(none == [.showCards, .translation, .metro, .money])
        #expect(!none.contains(.taxi) && !none.contains(.hotels) && !none.contains(.eatPlay))

        // #1980 / DEC-01: Stay moved into Lio's Picks → Hotels, leaving eight default cards; `standaloneStayCard: true` preserves the legacy nine-card grid.
        let availability = LioToolCatalog.Availability(taxi: true, currency: true, hotels: true, nearby: true, transport: true,
                                                       convenience: true)
        let all = LioToolCatalog.cards(availability)
        #expect(all == [.showCards, .translation, .taxi, .metro, .transport, .eatPlay, .convenience, .money])
        #expect(all.count == 8)
        let legacyAll = LioToolCatalog.cards(availability, standaloneStayCard: true)
        #expect(legacyAll == [.showCards, .translation, .taxi, .metro, .transport, .hotels, .eatPlay, .convenience, .money])
        #expect(legacyAll.count == 9)

        #expect(!none.contains(.transport))
        let transport = LioToolCatalog.cards(.init(taxi: true, roadbook: true, transport: true))
        #expect(transport == [.showCards, .translation, .taxi, .metro, .transport, .money])
    }

    @Test func existingIdentifiersStayStableForAcceptanceScripts() {
        #expect(LioTool.localSupport.identifier == "lio.tools.local-support")
        #expect(LioTool.taxi.identifier == "lio.tools.taxi")
        #expect(LioTool.currency.identifier == "lio.tools.currency")
        #expect(LioTool.metro.identifier == "lio.tools.metro-guide")
        #expect(LioTool.payment.identifier == "lio.tools.payment-guide")
        #expect(LioTool.translation.identifier == "lio.tools.translation")
        #expect(LioTool.showCards.identifier == "lio.tools.show-cards")
        #expect(LioTool.hotels.identifier == "lio.tools.hotels")
        #expect(LioTool.transport.identifier == "lio.tools.transport")
    }

    @Test func accessibilityLabelReadsNameThenSummary() {
        #expect(LioTool.taxi.accessibilityLabel(.chinese) == "打车，" + LioTool.taxi.summary(.chinese))
        #expect(LioTool.taxi.accessibilityLabel(.english) == "Taxi, " + LioTool.taxi.summary(.english))
    }

    @Test func placeToolsExposeSeparateNearbyAndStaySemantics() {
        #expect(LioPlaceToolsFeature.nearbyCatalogEnabled(infoValue: "YES"))
        #expect(!LioPlaceToolsFeature.nearbyCatalogEnabled(infoValue: "NO"))
        #expect(!LioPlaceToolsFeature.nearbyCatalogEnabled(infoValue: nil))
        #if DEBUG
        #expect(LioPlaceToolsFeature.nearbyCatalogEnabled(infoValue: nil, arguments: ["--lio-place-tools-preview"]))
        #endif
        // Nearby Essentials (.convenience) stays independent from place catalog availability.
        let convenienceOnly = LioToolCatalog.cards(.init(nearby: false, convenience: true))
        #expect(convenienceOnly.contains(.convenience))
        #expect(!LioPlaceToolsFeature.standaloneStayCardShown)
        #expect(!LioPlaceToolsFeature.standaloneStayCardShown(picksInToolkit: true))
        #expect(LioPlaceToolsFeature.standaloneStayCardShown(picksInToolkit: false))
    }
}
