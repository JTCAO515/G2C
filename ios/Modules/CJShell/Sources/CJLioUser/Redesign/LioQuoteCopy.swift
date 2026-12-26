import CJMessageHTTP

enum LioQuoteCopy {
    static func answer(_ display: LioExplorationPresentation, questionCount: Int) -> String? {
        if !display.segments.isEmpty {
            return display.segments.map(\.text).joined(separator: "\n\n")
        }
        return display.plainAnswer(questionCount: questionCount)
    }

    /// Cheap display-guard check used in SwiftUI `body` so attaching a quote context menu
    /// hides invalid actions for `LioPublicDisplay`-rejected replies without running full CommonMark
    /// parsing until the user actually invokes "Copy" or "Make a card".
    static func hasMenuCandidate(_ answer: String?) -> Bool {
        guard let answer else { return false }
        guard !answer.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty else { return false }
        return LioPublicDisplay.permitsText(answer)
    }

    /// Deferred rendering invoked only when the traveler taps "Copy" or "Make a card".
    static func renderableText(_ answer: String) -> String? {
        guard let displayed = LioReplyMarkdown.render(answer) else { return nil }
        let text = String(displayed.characters)
        return text.isEmpty ? nil : text
    }
}
