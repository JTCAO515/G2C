import Testing
@testable import CJLioUser

struct LioQuoteCopyTests {
    #if os(iOS)
    @MainActor @Test func truncatesAfterThe280thVisibleCharacter() {
        let source = String(repeating: "👨‍👩‍👦去e\u{301}。", count: 70)
        #expect(source.count == 280)
        #expect(LioQuoteCardView.excerpt("") == "")
        #expect(LioQuoteCardView.excerpt("你好，Lio！") == "你好，Lio！")
        #expect(LioQuoteCardView.excerpt(source) == source)
        #expect(LioQuoteCardView.excerpt(source + "🇨🇳") == source + "…")
    }

    #endif

    @Test func explorationQuotesOnlyTheVisibleBodyInOrder() {
        let display = LioExplorationPresentation(
            segments: [.init(purpose: .response, text: "Start by the river."),
                       .init(purpose: .direction, text: "Turn at the old bridge.")],
            profile: [.init(id: "pace", displayText: "Relaxed pace", state: .known)],
            notices: [.init(id: "rain", text: "Take an umbrella.", severity: .warning,
                            source: .init(id: "weather", title: "Rain", url: nil))],
            exits: [.init(id: "plan", displayText: "Continue", sendText: "Make a plan.")],
            answer: "The legacy projection is not shown again.")
        #expect(LioQuoteCopy.answer(display, questionCount: 1) == "Start by the river.\n\nTurn at the old bridge.")

        let plain = LioExplorationPresentation(segments: [], profile: [], notices: [], exits: [], answer: "Just the reply.")
        #expect(LioQuoteCopy.answer(plain, questionCount: 0) == "Just the reply.")
        #expect(LioQuoteCopy.answer(plain, questionCount: 1) == nil)
    }
}
