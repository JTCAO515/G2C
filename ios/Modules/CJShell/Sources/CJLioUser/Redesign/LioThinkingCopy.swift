import Foundation

/// Presentation categories for typed progress. Free-form server copy is never classified.
enum LioThinkingCategory: Equatable {
    case none, place, weather, travelTime, memory, saving, planningDay(Int)

    init(status: LioTurn.Status) {
        switch status {
        case .working(.places): self = .place
        case .working(.weather): self = .weather
        case .working(.directions): self = .travelTime
        default: self = .none
        }
    }
}

enum LioThinkingGaze: Equatable {
    case idle, left, up, right, down, closed
}

struct LioThinkingCopy {
    let english: String
    let chinese: String
    let gaze: LioThinkingGaze
    var symbol: String? = nil

    init(_ category: LioThinkingCategory) {
        switch category {
        case .none:
            self.init("Thinking…", "在想…", gaze: .idle)
        case .place:
            self.init("Looking at the map…", "在看地图…", gaze: .left, symbol: "map")
        case .weather:
            self.init("Checking the weather for those days…", "看看那几天的天气…", gaze: .up, symbol: "cloud")
        case .travelTime:
            self.init("Working out travel times…", "在算路上要多久…", gaze: .right,
                      symbol: "point.topleft.down.to.point.bottomright.curvepath")
        case .memory:
            self.init("Flipping through your passport…", "翻翻你的护照…", gaze: .down, symbol: "bookmark")
        case .saving:
            self.init("Stamping it…", "盖章中…", gaze: .closed)
        case .planningDay(let day):
            self.init("Putting Day \(day) together…", "在排第 \(day) 天…", gaze: .idle)
        }
    }

    private init(_ english: String, _ chinese: String, gaze: LioThinkingGaze, symbol: String? = nil) {
        self.english = english
        self.chinese = chinese
        self.gaze = gaze
        self.symbol = symbol
    }

    func status(elapsed: TimeInterval, serverText: String?, language: LioLanguage) -> LioThinkingPhase {
        if elapsed >= LioThinkingPhase.longAfter {
            return LioThinkingPhase.at(elapsed, progress: serverText, language: language)
        }
        let source = serverText?.trimmingCharacters(in: .whitespacesAndNewlines)
        let text = source.flatMap { $0.isEmpty ? nil : $0 } ?? language.text(english, chinese)
        return LioThinkingPhase.at(elapsed, progress: text, language: language)
    }
}
