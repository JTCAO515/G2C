import Testing
@testable import CJLioUser

struct LioToolGroupsTests {
    @Test func everyRegisteredToolBelongsToExactlyOneGroup() {
        let registered = LioTool.allCases
        #expect(Set(LioToolCatalog.groupsByTool.keys) == Set(registered))
        let grouped = LioToolCatalog.grouped(registered).flatMap(\.tools)
        #expect(Set(grouped) == Set(registered))
        #expect(grouped.count == registered.count)
    }

    @Test func emptyGroupsAreOmittedAndCardOrderIsPreservedWithinAGroup() {
        let sections = LioToolCatalog.grouped([.translation, .taxi, .metro, .showCards])
        #expect(sections.map(\.group) == [.transit, .talkPay])
        #expect(sections.map(\.tools) == [[.taxi, .metro], [.translation, .showCards]])
        #expect(LioToolCatalog.grouped([]).isEmpty)
    }

    /// #2311 (build 60 feedback, JT 2026-12-03): four groups, and Local Support has a card in the grouped layout.
    /// #2348 (JT 2026-12-03): so does Back to Hotel.
    @Test func theNineCardsPlusBackToHotelAndLocalSupportFallIntoFourGroups() {
        let availability = LioToolCatalog.Availability(
            taxi: true, currency: true, hotels: true, nearby: true, roadbook: true, transport: true, arrival: true,
            attractionBooking: true, menuOrder: true, returnHotel: true, convenience: true)
        let cards = LioToolCatalog.cards(availability)
        let visible = LioToolCatalog.visible(availability)
        // Wave 1 (PR-W1-1 / DEC-01): default hides standalone Back to Hotel and Stay while keeping both routes available.
        let defaultShown = LioToolCatalog.groupedCards(cards, visible: visible)
        #expect(defaultShown.count == 9)
        #expect(!defaultShown.contains(.returnHotel))
        #expect(!defaultShown.contains(.hotels))
        #expect(LioToolCatalog.grouped(defaultShown).map(\.tools) == [[.taxi, .metro, .transport], [.eatPlay],
                                                                      [.showCards, .translation, .money], [.convenience, .localSupport]])

        let shown = LioToolCatalog.groupedCards(cards, visible: visible, standaloneReturnHotel: true)
        let sections = LioToolCatalog.grouped(shown)
        #expect(cards.count == 8, "the plain grid keeps its eight cards under DEC-01")
        #expect(shown.count == 10)
        #expect(LioToolCatalog.Group.allCases == [.transit, .eatStay, .talkPay, .help])
        #expect(sections.map(\.group) == [.transit, .eatStay, .talkPay, .help])
        #expect(sections.map(\.tools) == [[.taxi, .metro, .transport, .returnHotel], [.eatPlay],
                                          [.showCards, .translation, .money], [.convenience, .localSupport]])
        #expect(sections.map { $0.group.title(.chinese) } == ["出行", "吃住", "沟通与支付", "求助"])
        #expect(sections.map { $0.group.title(.english) } == ["Getting around", "Eat & stay", "Talk & pay", "Help"])

        // Regression check: opting back into both standalone cards restores the legacy 9/11 layout.
        let legacyCards = LioToolCatalog.cards(availability, standaloneStayCard: true)
        let legacyShown = LioToolCatalog.groupedCards(legacyCards, visible: visible,
                                                      standaloneReturnHotel: true, standaloneStayCard: true)
        #expect(legacyCards.count == 9)
        #expect(legacyShown.count == 11)
        #expect(LioToolCatalog.grouped(legacyShown).map(\.tools) == [[.taxi, .metro, .transport, .returnHotel], [.hotels, .eatPlay],
                                                                     [.showCards, .translation, .money], [.convenience, .localSupport]])
    }

    @Test func everyToolsOwnBadgeNamesWhatItIsFor() {
        #expect(Set(LioToolCatalog.badgeKeyByTool.keys) == Set(LioTool.allCases))
        for key in LioToolCatalog.badgeKeyByTool.values {
            #expect(LioGlyphBadge.symbols[key] != nil, "\(key)")
        }
        #expect(LioToolCatalog.badgeKeyByTool[.payment] == "钱", "not the bubbles of its group")
        #expect(LioToolCatalog.badgeKeyByTool[.hotels] == "住")
    }

    /// #2348 (JT 2026-12-03): Back to Hotel has a grouped card only when both standalone entry and build gate are on.
    @Test func backToHotelHasAGroupedCardOnlyWhenTheBuildHasIt() {
        for on in [true, false] {
            let availability = LioToolCatalog.Availability(taxi: true, returnHotel: on)
            let cards = LioToolCatalog.cards(availability)
            #expect(!cards.contains(.returnHotel), "the plain grid is unchanged")
            let visible = LioToolCatalog.visible(availability)
            #expect(!LioToolCatalog.groupedCards(cards, visible: visible).contains(.returnHotel))
            let shown = LioToolCatalog.groupedCards(cards, visible: visible, standaloneReturnHotel: true)
            #expect(shown.contains(.returnHotel) == on)
            #expect(shown.filter { $0 == .returnHotel }.count <= 1)
        }
        #expect(LioToolCatalog.groupsByTool[.returnHotel] == .transit)
    }

    @Test func thePlainGridKeepsItsNineCardsAndLocalSupportIsAddedOnce() {
        let availability = LioToolCatalog.Availability(taxi: true, currency: true, hotels: true, nearby: true,
                                                       transport: true, convenience: true)
        let cards = LioToolCatalog.cards(availability)
        #expect(!cards.contains(.localSupport), "the plain grid is unchanged")
        let visible = LioToolCatalog.visible(availability)
        #expect(LioToolCatalog.groupedCards(cards, visible: visible) == cards + [.localSupport])
        #expect(LioToolCatalog.groupedCards(cards + [.localSupport], visible: visible) == cards + [.localSupport])
        #expect(LioToolCatalog.groupedCards(cards, visible: cards) == cards, "not added when the build cannot open it")
    }
}
