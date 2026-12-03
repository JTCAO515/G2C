import Testing
@testable import CJLioUser

/// Build 60 feedback (#2323): the footer of the newest answer is followed to the bottom like the answer itself.
struct LioAnswerFooterFollowTests {
    @Test func theNewestAnswersFooterIsFollowedWhileTheTravellerHasNotScrolledAway() {
        #expect(LioAnswerFooterFollow.shouldFollow(follows: true, isLatest: true, exploration: false, onChat: true, active: true))
    }

    @Test func nothingMovesInAnyOtherCase() {
        #expect(!LioAnswerFooterFollow.shouldFollow(follows: false, isLatest: true, exploration: false, onChat: true, active: true),
                "the traveller scrolled away")
        #expect(!LioAnswerFooterFollow.shouldFollow(follows: true, isLatest: false, exploration: false, onChat: true, active: true),
                "an older answer's footer, e.g. while history loads")
        #expect(!LioAnswerFooterFollow.shouldFollow(follows: true, isLatest: true, exploration: true, onChat: true, active: true),
                "an exploration reply stays at its top")
        #expect(!LioAnswerFooterFollow.shouldFollow(follows: true, isLatest: true, exploration: false, onChat: false, active: true))
        #expect(!LioAnswerFooterFollow.shouldFollow(follows: true, isLatest: true, exploration: false, onChat: true, active: false))
    }
}
