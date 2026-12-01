import Foundation

enum LioQuoteCopy {
    static func answer(_ display: LioExplorationPresentation, questionCount: Int) -> String? {
        if !display.segments.isEmpty {
            return display.segments.map(\.text).joined(separator: "\n\n")
        }
        return display.plainAnswer(questionCount: questionCount)
    }
}
