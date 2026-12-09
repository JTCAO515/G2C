import SwiftUI

/// #2694: the day heading of the trip canvas with the redesigned rows on. The date reads as it does on the trip home
/// ("Day 2 · 9 Dec", "第 2 天 · 12月9日") instead of the stored "2026-12-09", and today and tomorrow carry a tag.
enum LioTripCanvasDayCopy {
    enum Relative: Equatable { case today, tomorrow }

    /// "Day 2 · 9 Dec"; a date that is not a calendar day is shown as stored, and no date shows the day number alone.
    static func title(number: Int, date: String?, _ language: LioLanguage) -> String {
        let day = language.text("Day \(number)", "第 \(number) 天")
        guard let date, !date.isEmpty else { return day }
        let shown = LioTripDay(date).map { LioTripHomeCopy.dayText($0, language) } ?? date
        return "\(day) · \(shown)"
    }

    static func relative(date: String?, now: Date, timeZone: TimeZone) -> Relative? {
        guard let date, let day = LioTripDay(date) else { return nil }
        let today = LioTripDay(date: now, timeZone: timeZone)
        switch today.days(until: day) {
        case 0: return .today
        case 1: return .tomorrow
        default: return nil
        }
    }

    static func tag(_ relative: Relative, _ language: LioLanguage) -> String {
        switch relative {
        case .today: language.text("Today", "今天")
        case .tomorrow: language.text("Tomorrow", "明天")
        }
    }

    /// One line for a day whose every way between stops is still open, in place of one row between each pair.
    static func allTravelOpen(_ language: LioLanguage) -> String {
        language.text("Travel between these places is still to be set", "这一天各站之间的交通还没定")
    }
}

#if os(iOS)
struct LioTripCanvasDayHeading: View {
    let number: Int
    let date: String?
    let subtitle: String
    let language: LioLanguage
    var now: Date = .now
    var timeZone: TimeZone = .current
    @Environment(\.colorScheme) private var colorScheme

    var body: some View {
        VStack(alignment: .leading, spacing: 2) {
            HStack(alignment: .firstTextBaseline, spacing: LioTheme.Spacing.xs) {
                Text(LioTripCanvasDayCopy.title(number: number, date: date, language))
                    .lioTypeface(.cardTitle).foregroundStyle(LioTheme.ink)
                    .accessibilityAddTraits(.isHeader)
                if let relative = LioTripCanvasDayCopy.relative(date: date, now: now, timeZone: timeZone) {
                    Text(LioTripCanvasDayCopy.tag(relative, language))
                        .lioTypeface(.kicker)
                        // Ink text: vermilion on its own wash is under 4.5:1 at this size in dark mode (#2704 review),
                        // so "today" is marked by the wash and a vermilion outline instead.
                        .foregroundStyle(relative == .today ? LioTheme.ink : LioTheme.inkSecondary)
                        .padding(.horizontal, LioTheme.Spacing.xs)
                        .padding(.vertical, 2)
                        .background(relative == .today ? LioTheme.wash(colorScheme) : LioTheme.surfaceSunken, in: Capsule())
                        .overlay {
                            if relative == .today { Capsule().stroke(LioTheme.vermilion, lineWidth: LioTheme.outlineWidth) }
                        }
                        .accessibilityIdentifier("lio.trip-canvas.day-tag")
                }
            }
            if !subtitle.isEmpty {
                Text(subtitle).lioTypeface(.meta).foregroundStyle(LioTheme.inkSecondary)
            }
        }
        .accessibilityElement(children: .combine)
    }
}
#endif
