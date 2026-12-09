import Testing
@testable import CJLioUser

struct LioTripHomeChromeTests {
    @Test func everyShortcutIsDrawnUnderACategoryKeyWithAPictogram() {
        #expect(LioTripHomeChrome.badgeKey(shortcut: "arrival") == "行")
        #expect(LioTripHomeChrome.badgeKey(shortcut: "hotel") == "住")
        #expect(LioTripHomeChrome.badgeKey(shortcut: "canvas") == "游")
        #expect(LioTripHomeChrome.badgeKey(shortcut: "roadbook") == "游")
        for id in ["arrival", "hotel", "canvas", "roadbook"] {
            #expect(LioGlyphBadge.symbols[LioTripHomeChrome.badgeKey(shortcut: id)] != nil)
        }
    }
}
