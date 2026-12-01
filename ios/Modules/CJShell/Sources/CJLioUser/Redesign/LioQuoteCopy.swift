import Foundation

enum LioQuoteCopy {
    static let limit = 280

    /// Count visible characters so an emoji or composed character cannot be cut in two.
    static func excerpt(_ original: String) -> String {
        guard let end = original.index(original.startIndex, offsetBy: limit, limitedBy: original.endIndex),
              end < original.endIndex else { return original }
        return original[..<end] + "…"
    }

    static func answer(_ display: LioExplorationPresentation, questionCount: Int) -> String? {
        if !display.segments.isEmpty {
            return display.segments.map(\.text).joined(separator: "\n\n")
        }
        return display.plainAnswer(questionCount: questionCount)
    }
}
