enum LioQuoteCopy {
    static func answer(_ display: LioExplorationPresentation, questionCount: Int) -> String? {
        if !display.segments.isEmpty {
            return display.segments.map(\.text).joined(separator: "\n\n")
        }
        return display.plainAnswer(questionCount: questionCount)
    }

    /// Cheap structural guard used in SwiftUI `body` so attaching a quote context menu
    /// never triggers CommonMark parsing or display-guard regexes until the user actually invokes an action.
    static func hasMenuCandidate(_ answer: String?) -> Bool {
        guard let answer else { return false }
        return !answer.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty
    }

    /// Deferred rendering invoked only when the traveler taps "Copy" or "Make a card".
    static func renderableText(_ answer: String) -> String? {
        guard let displayed = LioReplyMarkdown.render(answer) else { return nil }
        let text = String(displayed.characters)
        return text.isEmpty ? nil : text
    }
}
