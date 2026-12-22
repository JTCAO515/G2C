import Testing
@testable import CJLioUser

struct LioToolsHomeTests {
    @Test func quickAccessMovesAvailableCardsAndKeepsEveryOtherCardOnce() {
        for hotel in [false, true] {
            let availability = LioToolCatalog.Availability(taxi: true, hotels: true, returnHotel: hotel)
            let cards = LioToolCatalog.cards(availability)
            let visible = LioToolCatalog.visible(availability)
            let defaultHome = LioToolCatalog.home(cards: cards, visible: visible)
            #expect(defaultHome.quick == [.translation, .showCards])
            #expect(!(defaultHome.quick + defaultHome.sections.flatMap(\.tools)).contains(.returnHotel))

            let home = LioToolCatalog.home(cards: cards, visible: visible, standaloneReturnHotel: true)
            #expect(home.quick == (hotel ? [.translation, .showCards, .returnHotel] : [.translation, .showCards]))
            let remaining = home.sections.flatMap(\.tools)
            #expect(remaining.contains(.localSupport))
            #expect(!remaining.contains(.hotels))
            let all = home.quick + remaining
            #expect(Set(all) == Set(LioToolCatalog.groupedCards(cards, visible: visible, standaloneReturnHotel: true)))
            #expect(all.count == Set(all).count)

            let legacyCards = LioToolCatalog.cards(availability, standaloneStayCard: true)
            let legacyHome = LioToolCatalog.home(cards: legacyCards, visible: visible,
                                                 standaloneReturnHotel: true, standaloneStayCard: true)
            #expect(legacyHome.sections.flatMap(\.tools).contains(.hotels))
        }
    }

    @Test func directLinksFollowHubAvailabilityAndKeepTheOriginalDestinations() {
        for mask in 0..<16 {
            let availability = LioToolCatalog.Availability(
                currency: mask & 1 != 0, nearby: mask & 2 != 0,
                attractionBooking: mask & 4 != 0, menuOrder: mask & 8 != 0)
            let visible = LioToolCatalog.visible(availability)
            let home = LioToolCatalog.home(cards: LioToolCatalog.cards(availability), visible: visible)
            let links = home.sections.flatMap { LioToolCatalog.shortcuts(in: $0, visible: visible) }
            let expected = [LioTool.nearby, .attractionBooking, .menuOrder, .payment, .currency].filter(visible.contains)
            #expect(links == expected)
            for tool in links + home.quick {
                #expect(LioRoute(tool: tool)?.tool == tool)
                #expect(!tool.accessibilityLabel(.english).isEmpty)
                #expect(!tool.accessibilityLabel(.chinese).isEmpty)
            }
            let allCards = LioToolCatalog.home(cards: visible, visible: visible)
            #expect(allCards.sections.allSatisfy { LioToolCatalog.shortcuts(in: $0, visible: visible).isEmpty })
        }
    }
}
