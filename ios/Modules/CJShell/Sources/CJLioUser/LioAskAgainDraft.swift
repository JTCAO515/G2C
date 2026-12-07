import Foundation

/// #2317 (F10, build 61): a question whose answer did not come (the server's `failed` / `unavailable`, which also covers a
/// run that ended `unknown` with nothing shown) offers "Ask again". It only puts the question back in the box: nothing
/// is sent, no request id or retry mark goes with it, and sending it is a new question like any other (it counts as
/// one). The words promise nothing about the quota and name no cause, because the App does not know either.
enum LioAskAgainDraft {
    static func message(_ l: LioLanguage) -> String {
        l.text("I couldn’t produce an answer this time. You can ask again.", "这次没能生成回答，可以再问一次。")
    }

    static func button(_ l: LioLanguage) -> String { l.text("Ask again", "再问一次") }

    /// What the box should hold after the tap: the question, unless the traveller has already started typing something
    /// else, which is kept as it is (nil: leave the box alone).
    static func draft(question: String, current: String) -> String? {
        let trimmed = current.trimmingCharacters(in: .whitespacesAndNewlines)
        guard trimmed.isEmpty || current == question else { return nil }
        return question
    }
}
