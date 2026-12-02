import Testing
@testable import CJLioUser

struct LioQuestionPagerTests {
    @Test(arguments: [false, true])
    func pagerAndVerticalFormSendIdenticalUTF8(chinese: Bool) {
        let history = LioQuestionOption(id: "history", displayText: "History", sendText: chinese ? "兴趣：历史" : "Interests: History")
        let food = LioQuestionOption(id: "food", displayText: "Food", sendText: chinese ? "兴趣：美食" : "Interests: Food")
        let relaxed = LioQuestionOption(id: "relaxed", displayText: "Relaxed", sendText: chinese ? "节奏：轻松" : "Pace: Relaxed")
        let packed = LioQuestionOption(id: "packed", displayText: "Packed", sendText: chinese ? "节奏：紧凑" : "Pace: Packed")
        let interests = LioQuestionGroup(id: "interests", question: "Interests", multiple: true, options: [history, food])
        let pace = LioQuestionGroup(id: "pace", question: "Pace", multiple: false, options: [relaxed, packed])
        var vertical = LioQuestionDraft(messageID: "sample", questions: [interests, pace])
        var pager = vertical

        for (option, question, advances) in [(food, interests, false), (relaxed, pace, true), (history, interests, false),
                                             (packed, pace, true), (packed, pace, false), (relaxed, pace, true)] {
            vertical.toggle(option, in: question)
            #expect(LioQuestionPage.select(option, in: question, draft: &pager) == advances)
            #expect(pager.jointReply.utf8.elementsEqual(vertical.jointReply.utf8))
        }
        #expect(pager.jointReply == (chinese ? "兴趣：历史\n兴趣：美食\n节奏：轻松" : "Interests: History\nInterests: Food\nPace: Relaxed"))
    }
}
