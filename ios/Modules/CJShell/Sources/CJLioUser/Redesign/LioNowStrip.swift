import Foundation

struct LioNowStripCopy: Equatable {
    let leading: String
    let next: String?

    init?(checklist: LioTripChecklist, city: String, now: Date, timeZone: TimeZone, language: LioLanguage) {
        guard checklist.hasTrip else { return nil }
        switch checklist.phase {
        case .ended:
            return nil
        case .beforeTrip(let days?):
            let countdown = language.text("\(days) \(days == 1 ? "day" : "days") to go", "还有 \(days) 天")
            leading = "\(city) · \(countdown)"
        case .beforeTrip(nil):
            leading = city
        case .arrivalDay:
            leading = LioTripHomeCopy.phase(checklist.phase, language)
        case .inChina(let day), .departureDay(let day):
            var format = Date.FormatStyle(date: .omitted, time: .shortened,
                                          locale: Locale(identifier: language == .chinese ? "zh-CN" : "en"))
            format.timeZone = timeZone
            let time = format.format(now)
            leading = language.text("Day \(day) · \(time)", "第 \(day) 天 · \(time)")
        }

        switch checklist.now {
        case .prepare(_, _, let task), .landingTasks(_, _, let task):
            next = task.map { task in
                let title = LioTripHomeCopy.title(task, language)
                return language.text("Next: \(title)", "下一步：\(title)")
            }
        case .landing:
            next = language.text("Next: Arrival checklist", "下一步：落地清单")
        case .today(_, let stop, _):
            next = stop.map { language.text("Next stop: \($0.name(language))", "下一站：\($0.name(language))") }
        case .backToHotel:
            next = language.text("Back to your hotel", "回酒店")
        case .ready, .ended, nil:
            next = nil
        }
    }
}

#if os(iOS)
import SwiftUI

struct LioNowStrip: View {
    let copy: LioNowStripCopy
    let action: () -> Void
    @Environment(\.dynamicTypeSize) private var typeSize

    var body: some View {
        Button(action: action) {
            HStack(spacing: LioTheme.Spacing.xs) {
                if typeSize.isAccessibilitySize {
                    VStack(alignment: .leading, spacing: LioTheme.Spacing.xxs) {
                        leading
                        next
                    }
                    .fixedSize(horizontal: false, vertical: true)
                    Spacer(minLength: 0)
                } else {
                    leading.lineLimit(1).layoutPriority(1)
                    Spacer(minLength: 0)
                    next.lineLimit(1)
                }
                Image(systemName: "chevron.right")
                    .lioTypeface(.meta)
                    .foregroundStyle(LioTheme.inkSecondary)
                    .accessibilityHidden(true)
            }
            .padding(.horizontal, LioTheme.Spacing.sm)
            .padding(.vertical, LioTheme.Spacing.xxs)
            .frame(minHeight: 40)
            .background(LioTheme.surface, in: Capsule())
            .frame(minHeight: 44)
            .contentShape(Rectangle())
        }
        .buttonStyle(.plain)
        .accessibilityLabel([copy.leading, copy.next].compactMap { $0 }.joined(separator: ", "))
        .accessibilityIdentifier("lio.chat-home.now")
    }

    private var leading: some View {
        Text(copy.leading).lioTypeface(.cardTitle).foregroundStyle(LioTheme.ink)
    }

    @ViewBuilder private var next: some View {
        if let next = copy.next {
            Text(next).lioTypeface(.secondary).foregroundStyle(LioTheme.inkSecondary)
        }
    }
}
#endif
