import Foundation

struct LioNowStripCopy: Equatable {
    let leading: String
    let next: String?
    let note: String?

    init?(checklist: LioTripChecklist, city: String, now: Date, timeZone: TimeZone, language: LioLanguage) {
        guard checklist.hasTrip else { return nil }
        switch checklist.phase {
        case .ended:
            return nil
        case .beforeTrip(let days?):
            let countdown = language.text("\(days) \(days == 1 ? "day" : "days") to go", "还有 \(days) 天")
            leading = "\(city) · \(countdown)"
            note = nil
        case .beforeTrip(nil):
            leading = city
            note = nil
        case .arrivalDay:
            // Do not claim the traveller has landed based only on a planned date.
            leading = language.text("Scheduled arrival · \(city)", "计划抵达日 · \(city)")
            note = language.text("Confirm once you arrive", "请以实际抵达为准")
        case .inChina(let day):
            var format = Date.FormatStyle(date: .omitted, time: .shortened,
                                          locale: Locale(identifier: language == .chinese ? "zh-CN" : "en"))
            format.timeZone = timeZone
            let time = format.format(now)
            leading = language.text("Day \(day) · \(time)", "第 \(day) 天 · \(time)")
            note = nil
        case .departureDay(let day):
            var format = Date.FormatStyle(date: .omitted, time: .shortened,
                                          locale: Locale(identifier: language == .chinese ? "zh-CN" : "en"))
            format.timeZone = timeZone
            let time = format.format(now)
            leading = language.text("Day \(day) · \(time)", "第 \(day) 天 · \(time)")
            note = language.text("Planned schedule — check live status", "计划时间，请核对实时动态")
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
            next = language.text("Optional: hotel card", "需要时出示酒店卡")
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
    var onDismiss: (() -> Void)? = nil
    var dismissLabel: String = ""
    @Environment(\.dynamicTypeSize) private var typeSize

    var body: some View {
        HStack(spacing: 2) {
            Button(action: action) {
                VStack(alignment: .leading, spacing: 2) {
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
                    if let note = copy.note {
                        Text(note)
                            .font(.caption2)
                            .foregroundStyle(LioTheme.inkSecondary)
                            .lineLimit(typeSize.isAccessibilitySize ? nil : 1)
                    }
                }
                .padding(.leading, LioTheme.Spacing.sm)
                .padding(.trailing, onDismiss == nil ? LioTheme.Spacing.sm : 2)
                .padding(.vertical, LioTheme.Spacing.xxs)
                .frame(minHeight: 44)
                .contentShape(Rectangle())
            }
            .buttonStyle(.plain)
            .accessibilityLabel([copy.leading, copy.next, copy.note].compactMap { $0 }.joined(separator: ", "))
            .accessibilityIdentifier("lio.chat-home.now")

            if let onDismiss {
                Button(action: onDismiss) {
                    Image(systemName: "xmark")
                        .font(.caption.weight(.semibold))
                        .foregroundStyle(LioTheme.inkSecondary)
                        .frame(width: 44, height: 44)
                        .contentShape(Rectangle())
                }
                .buttonStyle(.plain)
                .accessibilityLabel(dismissLabel)
                .accessibilityIdentifier("lio.chat-home.now.dismiss")
            }
        }
        .background(LioTheme.surface, in: Capsule())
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
