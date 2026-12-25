import Foundation

/// Policy presets for the on-device visa-free / 240h transit stay countdown card (L0 trust tool).
/// Counts conservatively with arrival day as Day 1, matching `LioVisaStayTrigger`.
enum LioVisaStayPolicy: String, CaseIterable, Identifiable, Sendable {
    case visaFree30
    case transit240h
    case visaFree15

    var id: String { rawValue }

    /// Maximum allowed stay days under a conservative Day-1-inclusive count.
    var maxStayDays: Int {
        switch self {
        case .visaFree30: 30
        case .transit240h: 10
        case .visaFree15: 15
        }
    }

    func title(_ language: LioLanguage) -> String {
        switch self {
        case .visaFree30:
            language.text("30-day visa-free", "30 天免签")
        case .transit240h:
            language.text("240h transit (10 days)", "240 小时过境免签")
        case .visaFree15:
            language.text("15-day visa-free", "15 天免签")
        }
    }

    func detail(_ language: LioLanguage) -> String {
        switch self {
        case .visaFree30:
            language.text(
                "Conservative count: arrival day is Day 1, up to 30 calendar days.",
                "按保守口径计：入境当日算第 1 天，最长停留 30 天。"
            )
        case .transit240h:
            language.text(
                "Conservative 10-day count. Always verify the exact date stamped in your passport by immigration.",
                "按保守 10 天口径计算；务必以边检护照印章上的准予停留截止日期为准。"
            )
        case .visaFree15:
            language.text(
                "Conservative count: arrival day is Day 1, up to 15 calendar days.",
                "按保守口径计：入境当日算第 1 天，最长停留 15 天。"
            )
        }
    }
}

/// Pure, deterministic calculation for stay countdown boundaries and urgency alerts.
struct LioVisaStayCountdownState: Equatable, Sendable {
    enum Urgency: Equatable, Sendable {
        case upcoming
        case comfortable
        case warning      // 2..3 days remaining
        case critical     // 0..1 days remaining
        case overdue      // past lastAllowedDay
    }

    let arrivalDay: LioArrivalDay
    let policy: LioVisaStayPolicy
    let today: LioArrivalDay
    let lastAllowedDay: LioArrivalDay
    /// Number of calendar days from `today` until `lastAllowedDay` (`0` = today is last allowed day, negative = overdue).
    let remainingDays: Int
    let urgency: Urgency

    var isWarningOrOverdue: Bool {
        urgency == .warning || urgency == .critical || urgency == .overdue
    }

    static func compute(
        arrivalDay: LioArrivalDay,
        policy: LioVisaStayPolicy,
        today: LioArrivalDay = LioArrivalDay(date: .now)
    ) -> LioVisaStayCountdownState {
        let lastAllowed = arrivalDay.adding(days: policy.maxStayDays - 1)
        let remaining = daysBetween(from: today, to: lastAllowed)
        let urgency: Urgency
        if today < arrivalDay {
            urgency = .upcoming
        } else if remaining < 0 {
            urgency = .overdue
        } else if remaining <= 1 {
            urgency = .critical
        } else if remaining <= 3 {
            urgency = .warning
        } else {
            urgency = .comfortable
        }
        return LioVisaStayCountdownState(
            arrivalDay: arrivalDay,
            policy: policy,
            today: today,
            lastAllowedDay: lastAllowed,
            remainingDays: remaining,
            urgency: urgency
        )
    }

    func headline(_ language: LioLanguage) -> String {
        switch urgency {
        case .upcoming:
            let daysUntilEntry = Self.daysBetween(from: today, to: arrivalDay)
            return language.text(
                "Entry in \(daysUntilEntry)d · \(policy.maxStayDays)d limit",
                "距入境 \(daysUntilEntry) 天 · 可停留 \(policy.maxStayDays) 天"
            )
        case .comfortable:
            return language.text(
                "\(remainingDays) days left to exit",
                "距最晚离境还剩 \(remainingDays) 天"
            )
        case .warning:
            return language.text(
                "\(remainingDays) days left — plan exit",
                "仅剩 \(remainingDays) 天 · 请确认离境"
            )
        case .critical:
            if remainingDays == 0 {
                return language.text(
                    "Last allowed day is today",
                    "今天是最晚离境日"
                )
            }
            return language.text(
                "1 day left — exit by tomorrow",
                "仅剩 1 天 · 须于明日离境"
            )
        case .overdue:
            let overdueDays = abs(remainingDays)
            return language.text(
                "Overdue by \(overdueDays)d — check immigration",
                "已超期 \(overdueDays) 天 · 请立即确认出入境状态"
            )
        }
    }

    private static func daysBetween(from start: LioArrivalDay, to end: LioArrivalDay) -> Int {
        var calendar = Calendar(identifier: .gregorian)
        calendar.timeZone = TimeZone(identifier: "Asia/Shanghai")!
        let startDate = calendar.date(from: DateComponents(year: start.year, month: start.month, day: start.day))!
        let endDate = calendar.date(from: DateComponents(year: end.year, month: end.month, day: end.day))!
        return calendar.dateComponents([.day], from: startDate, to: endDate).day ?? 0
    }
}

/// On-device-only persistence for the stay countdown card (zero uploads, zero PII).
public enum LioVisaStayCountdownStore {
    public static let arrivalKey = "lio.visaStay.arrivalDay"
    public static let policyKey = "lio.visaStay.policy"

    static func load(defaults: UserDefaults = .standard) -> (arrival: LioArrivalDay?, policy: LioVisaStayPolicy) {
        let rawArrival = defaults.string(forKey: arrivalKey)
        let arrival = rawArrival.flatMap(LioArrivalDay.init)
        let rawPolicy = defaults.string(forKey: policyKey)
        let policy = rawPolicy.flatMap(LioVisaStayPolicy.init(rawValue:)) ?? .visaFree30
        return (arrival, policy)
    }

    static func save(
        arrival: LioArrivalDay?,
        policy: LioVisaStayPolicy,
        defaults: UserDefaults = .standard
    ) {
        if let arrival {
            defaults.set(arrival.description, forKey: arrivalKey)
        } else {
            defaults.removeObject(forKey: arrivalKey)
        }
        defaults.set(policy.rawValue, forKey: policyKey)
    }

    public static func clear(defaults: UserDefaults = .standard) {
        defaults.removeObject(forKey: arrivalKey)
        defaults.removeObject(forKey: policyKey)
    }
}

#if os(iOS)
import SwiftUI

/// Collapsible visa-free / 240h transit stay countdown card mounted at the top of Trips.
struct LioVisaStayCountdownCard: View {
    let language: LioLanguage
    var fixedNow: Date? = nil
    var defaultArrival: LioArrivalDay? = nil
    var defaults: UserDefaults = .standard
    var expandTrigger: Int = 0

    @State private var arrivalDay: LioArrivalDay?
    @State private var policy: LioVisaStayPolicy = .visaFree30
    @State private var expanded = false
    @State private var loaded = false

    private var today: LioArrivalDay {
        LioArrivalDay(date: fixedNow ?? .now)
    }

    private var countdown: LioVisaStayCountdownState? {
        guard let arrivalDay else { return nil }
        return LioVisaStayCountdownState.compute(arrivalDay: arrivalDay, policy: policy, today: today)
    }

    private var urgencyTint: Color {
        guard let countdown else { return LioTheme.inkSecondary }
        switch countdown.urgency {
        case .overdue, .critical:
            return LioTheme.danger
        case .warning:
            return LioTheme.vermilion
        case .comfortable, .upcoming:
            return LioTheme.jade
        }
    }

    var body: some View {
        DisclosureGroup(isExpanded: $expanded) {
            expandedBody
                .padding(.top, LioTheme.Spacing.sm)
        } label: {
            headerLabel
        }
        .padding(LioTheme.Spacing.md)
        .frame(maxWidth: .infinity, alignment: .leading)
        .lioCard(RoundedRectangle(cornerRadius: LioTheme.Radius.card, style: .continuous))
        .overlay {
            if countdown?.isWarningOrOverdue == true {
                RoundedRectangle(cornerRadius: LioTheme.Radius.card, style: .continuous)
                    .stroke(urgencyTint, lineWidth: 1.5)
                    .allowsHitTesting(false)
            }
        }
        .accessibilityIdentifier("lio.visa-stay.card")
        .onAppear(perform: loadInitial)
        .onChange(of: expandTrigger) { _, trigger in
            if trigger > 0 { expanded = true }
        }
    }

    private var headerLabel: some View {
        HStack(alignment: .center, spacing: LioTheme.Spacing.xs) {
            Image(systemName: countdown?.isWarningOrOverdue == true ? "exclamationmark.triangle.fill" : "calendar.badge.clock")
                .font(.body.weight(.semibold))
                .foregroundStyle(countdown == nil ? LioTheme.inkSecondary : urgencyTint)
                .accessibilityHidden(true)
            VStack(alignment: .leading, spacing: 2) {
                Text(language.text("Visa-free / 240h stay timer", "免签 / 240h 停留倒计时"))
                    .font(.subheadline.weight(.semibold))
                    .foregroundStyle(LioTheme.ink)
                    .fixedSize(horizontal: false, vertical: true)
                if let countdown {
                    Text(countdown.headline(language))
                        .font(.caption.weight(countdown.isWarningOrOverdue ? .bold : .medium))
                        .foregroundStyle(countdown.isWarningOrOverdue ? urgencyTint : LioTheme.inkSecondary)
                        .fixedSize(horizontal: false, vertical: true)
                        .accessibilityIdentifier("lio.visa-stay.status")
                } else {
                    Text(language.text("Tap to set entry date & policy", "点开设置入境日期与政策"))
                        .font(.caption)
                        .foregroundStyle(LioTheme.inkSecondary)
                }
            }
            Spacer(minLength: 4)
        }
    }

    private var expandedBody: some View {
        VStack(alignment: .leading, spacing: LioTheme.Spacing.sm) {
            Picker(language.text("Stay policy", "停留政策"), selection: $policy) {
                ForEach(LioVisaStayPolicy.allCases) { option in
                    Text(option.title(language)).tag(option)
                }
            }
            .pickerStyle(.menu)
            .onChange(of: policy) { _, next in
                LioVisaStayCountdownStore.save(arrival: arrivalDay, policy: next, defaults: defaults)
            }
            .accessibilityIdentifier("lio.visa-stay.policy")

            DatePicker(
                language.text("Entry date", "入境日期"),
                selection: Binding(
                    get: { (arrivalDay ?? today).pickerDate() },
                    set: { picked in
                        let day = LioArrivalDay(picked: picked)
                        arrivalDay = day
                        LioVisaStayCountdownStore.save(arrival: day, policy: policy, defaults: defaults)
                    }
                ),
                displayedComponents: .date
            )
            .frame(minHeight: 44)
            .accessibilityIdentifier("lio.visa-stay.entry-date")

            if let countdown {
                VStack(alignment: .leading, spacing: 4) {
                    HStack {
                        Text(language.text("Latest allowed exit", "最晚离境日"))
                            .font(.caption)
                            .foregroundStyle(LioTheme.inkSecondary)
                        Spacer()
                        Text(countdown.lastAllowedDay.description)
                            .font(.subheadline.weight(.bold).monospacedDigit())
                            .foregroundStyle(countdown.isWarningOrOverdue ? urgencyTint : LioTheme.ink)
                            .accessibilityIdentifier("lio.visa-stay.last-day")
                    }
                    Text(policy.detail(language))
                        .font(.caption)
                        .foregroundStyle(LioTheme.inkSecondary)
                        .fixedSize(horizontal: false, vertical: true)
                }
                .padding(LioTheme.Spacing.sm)
                .background(LioTheme.surfaceSunken, in: RoundedRectangle(cornerRadius: LioTheme.Radius.small))

                Button(role: .destructive) {
                    arrivalDay = nil
                    LioVisaStayCountdownStore.save(arrival: nil, policy: policy, defaults: defaults)
                } label: {
                    Text(language.text("Clear saved entry date", "清除入境日期"))
                        .font(.caption.weight(.semibold))
                }
                .frame(minHeight: 44, alignment: .leading)
                .accessibilityIdentifier("lio.visa-stay.clear")
            }

            Text(language.text(
                "Stored on this iPhone only. Always follow the official date stamped on your passport by immigration.",
                "仅保存在本机，不上传。具体离境期限请以边检护照印章及官方公告为准。"
            ))
            .font(.caption2)
            .foregroundStyle(LioTheme.inkSecondary)
            .fixedSize(horizontal: false, vertical: true)
        }
    }

    private func loadInitial() {
        guard !loaded else { return }
        loaded = true
        let saved = LioVisaStayCountdownStore.load(defaults: defaults)
        policy = saved.policy
        arrivalDay = saved.arrival ?? defaultArrival
        if let countdown, countdown.isWarningOrOverdue {
            expanded = true
        }
    }
}
#endif
