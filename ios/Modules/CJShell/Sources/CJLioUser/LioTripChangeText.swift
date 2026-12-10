import Foundation

/// U-4 (#2839): how one change reads on the change card: what kind of change, what it was and what it becomes.
/// Only what `LioTripChange` carries (names already checked by `LioTripDisplayText`); a name it refused reads as
/// "a place".
enum LioTripChangeText {
    struct Line: Equatable {
        let title: String
        /// nil: nothing before (an addition), or nothing to show.
        let before: String?
        /// nil: nothing after (a removal), or nothing to show.
        let after: String?
    }

    static func line(_ entry: LioTripChange.Entry, _ language: LioLanguage) -> Line {
        let before = entry.before.map { stop($0, language) }
        let after = entry.after.map { stop($0, language) }
        switch entry.kind {
        case .addItem: return Line(title: language.text("Add a stop", "加一站"), before: nil, after: after)
        case .removeItem: return Line(title: language.text("Remove a stop", "删掉一站"), before: before, after: nil)
        case .moveItem: return Line(title: language.text("Move a stop", "挪一站"), before: before, after: after)
        case .replaceItem: return Line(title: language.text("Swap a stop", "换一站"), before: before, after: after)
        case .setTime:
            let cleared = entry.timeCleared ? language.text("no set time", "不定时间") : nil
            return Line(title: language.text("Change the time", "改时间"), before: before,
                        after: entry.after.map { stop($0, language) } ?? cleared)
        case .reorderDay: return Line(title: language.text("Reorder a day", "调整一天的顺序"), before: before, after: after)
        case .addDay: return Line(title: language.text("Add a day", "加一天"), before: nil, after: entry.day.map { dayText($0, language) })
        case .removeDay: return Line(title: language.text("Remove a day", "删掉一天"), before: entry.day.map { dayText($0, language) }, after: nil)
        case .setDates: return Line(title: language.text("Change the dates", "改日期"), before: entry.beforeText, after: entry.afterText)
        case .renameTrip: return Line(title: language.text("Rename the trip", "改行程名"), before: entry.beforeText, after: entry.afterText)
        case .wishAdd: return Line(title: language.text("Add to Want to go", "加进「想去」"), before: nil, after: after)
        case .wishRemove: return Line(title: language.text("Remove from Want to go", "从「想去」删掉"), before: before, after: nil)
        case .wishToDay: return Line(title: language.text("Put a Want to go place on a day", "把「想去」排进某天"), before: before, after: after)
        case .fact:
            let label = entry.fact?.label(language) ?? language.text("Trip details", "出行信息")
            return Line(title: language.text("Trip details: \(label)", "出行信息：\(label)"), before: nil, after: nil)
        case .other: return Line(title: language.text("Another change", "其他修改"), before: nil, after: nil)
        }
    }

    /// "Day 2 · 09:00-11:00 · 故宫博物院 Palace Museum"; the parts it has.
    static func stop(_ stop: LioTripChange.Stop, _ language: LioLanguage) -> String {
        var parts: [String] = []
        if let day = stop.day { parts.append(dayText(day, language)) }
        if let time = stop.time, !time.isEmpty { parts.append(time) }
        let name: String
        if let zh = stop.nameZH {
            name = language == .chinese ? zh : (stop.nameEN ?? zh)
        } else {
            name = language.text("a place", "一个地点")
        }
        parts.append(name)
        return parts.joined(separator: " · ")
    }

    static func dayText(_ day: Int, _ language: LioLanguage) -> String { language.text("Day \(day)", "第 \(day) 天") }

    /// The card's note under a change: it touches a stop the traveler placed, or brings back one they removed.
    static func notes(_ change: LioTripChange, _ language: LioLanguage) -> [String] {
        var notes: [String] = []
        if change.entries.contains(where: \.touchesTravelersStop) {
            notes.append(language.text("This changes a stop you placed yourself.", "这会改动你自己排的安排。"))
        }
        if change.entries.contains(where: \.restoresRemovedPlace) {
            notes.append(language.text("This brings back a place you removed.", "这会加回你删掉过的地方。"))
        }
        if !change.dependsOn.isEmpty {
            notes.append(language.text("Comes with another change on this card.", "要和这张卡上的另一项一起改。"))
        }
        return notes
    }
}
