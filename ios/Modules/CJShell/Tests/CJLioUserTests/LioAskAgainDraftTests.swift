import Testing
@testable import CJLioUser

/// #2317: "Ask again" under an answer that did not come.
struct LioAskAgainDraftTests {
    @Test func theQuestionGoesBackOnlyIntoAnEmptyBox() {
        #expect(LioAskAgainDraft.draft(question: "上海三天怎么排？", current: "") == "上海三天怎么排？")
        #expect(LioAskAgainDraft.draft(question: "上海三天怎么排？", current: "  \n") == "上海三天怎么排？")
        #expect(LioAskAgainDraft.draft(question: "上海三天怎么排？", current: "上海三天怎么排？") == "上海三天怎么排？")
        #expect(LioAskAgainDraft.draft(question: "上海三天怎么排？", current: "还有虹桥") == nil, "what the traveller typed stays")
    }

    @Test func theWordsNameNoCauseAndPromiseNothingAboutTheQuota() {
        for language in [LioLanguage.chinese, .english] {
            let words = (LioAskAgainDraft.message(language) + LioAskAgainDraft.button(language)).lowercased()
            for banned in ["额度", "扣", "服务器", "故障", "quota", "charge", "server", "error"] {
                #expect(!words.contains(banned), "\(banned)")
            }
        }
        #expect(LioAskAgainDraft.message(.chinese) == "这次没能生成回答，可以再问一次。")
        #expect(LioAskAgainDraft.button(.english) == "Ask again")
    }
}
