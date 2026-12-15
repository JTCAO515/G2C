import Foundation
import Testing
@testable import CJLioUser

/// #2991: the `local_help` card (cards.1, no version change): the app reads it from the server's fields and draws the
/// reviewed sentences as plain text. An older app skips the kind (LioCatalogCardsTests.anUnknownKindIsSkippedAndTheOthersStay).
struct LioLocalHelpCardTests {
    private let fire = "着火、燃气泄漏、地震、被困等需要救援的情况，请立即拨打 119（消防救援）；有人受伤，同时拨打 120 叫救护车。"
    private let police = "需要警察请立即拨打 110；被抢、被偷或被骗，也可以到附近派出所报案。"

    @Test func theCardIsReadFromItsFieldsLineForLine() {
        let card = LioCatalogCard(["kind": "local_help", "channels": [fire, police], "numbers": ["119", "120", "110"]])
        #expect(card == .localHelp(channels: [fire, police], numbers: ["119", "120", "110"]))
        #expect(card?.kind == .localHelp)
        #expect(card?.faceContent == nil, "nothing here is shown to another person")
    }

    @Test func oneToNineSentencesAndOneToEightNumbers() {
        func card(_ channels: Int, _ numbers: Int) -> LioCatalogCard? {
            LioCatalogCard(["kind": "local_help", "channels": Array(repeating: fire, count: channels),
                            "numbers": Array(repeating: "119", count: numbers)])
        }
        #expect(card(1, 1) != nil && card(9, 8) != nil)
        #expect(card(0, 1) == nil && card(10, 1) == nil && card(1, 0) == nil && card(1, 9) == nil)
    }

    @Test func aBlankLineAWrongTypeOrAnExtraFieldDropsTheCard() {
        #expect(LioCatalogCard(["kind": "local_help", "channels": [fire, "  "], "numbers": ["119"]]) == nil)
        #expect(LioCatalogCard(["kind": "local_help", "channels": [fire, 5], "numbers": ["119"]]) == nil)
        #expect(LioCatalogCard(["kind": "local_help", "channels": fire, "numbers": ["119"]]) == nil)
        #expect(LioCatalogCard(["kind": "local_help", "channels": [fire]]) == nil)
        #expect(LioCatalogCard(["kind": "local_help", "channels": [fire], "numbers": ["119"], "dial": "119"]) == nil)
    }

    @Test func aRowKeepsItBesideTheOtherCardsOnceAKind() {
        let list: [Any] = [
            ["kind": "local_help", "channels": [fire], "numbers": ["119", "120"]],
            ["kind": "ask", "zh": "您好！", "gloss": "Show this card."],
            ["kind": "local_help", "channels": [police], "numbers": ["110"]],
        ]
        #expect(LioCatalogCard.cards(list).map(\.kind) == [.localHelp, .ask], "one card a kind, in order")
    }

    @Test func theCopyIsThere() {
        #expect(LioCatalogCardCopy.localHelpTitle(.english) == "Local help")
        #expect(LioCatalogCardCopy.localHelpTitle(.chinese) == "当地求助")
    }
}
