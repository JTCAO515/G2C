import Testing
@testable import CJLioUser

struct LioJourneyReadTabTests {
    /// #1723: Tools opened before Trips still binds the journey, so its candidates are not empty.
    @Test func tripsAndToolsReadTheJourneyChatAndMeDoNot() {
        #expect(LioTab.trips.readsJourney)
        #expect(LioTab.tools.readsJourney)
        #expect(!LioTab.chat.readsJourney)
        #expect(!LioTab.me.readsJourney)
    }
}
