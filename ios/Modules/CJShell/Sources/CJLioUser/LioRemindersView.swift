#if os(iOS)
import SwiftUI

/// #1790 (59C-2): the Reminders tool. Two switches, "Time to leave" and "Visa-free stay countdown", and what each has
/// set. Everything is computed on the phone and scheduled as local notifications; the page only reads the trip.
/// Shown only when `G2CRemindersEnabled` is YES (see `LioReminderFeature`).
struct LioRemindersView: View {
    let language: LioLanguage
    /// The trip as the tools read it, read again each time the page sets reminders.
    let profile: @MainActor () -> LioTravelProfile
    var rules: LioArrivalRules? = try? LioArrivalRules.bundled()
    var center: any LioAttractionReminderCenter = LioSystemReminderCenter()
    var defaults: UserDefaults = .standard

    @State private var options = LioReminderOptions()
    @State private var loaded = false
    @State private var result: LioReminderSync.Outcome?
    @State private var failed = false
    /// The last `apply` started; the next one waits for it, so a slow permission prompt cannot finish after a newer choice.
    @State private var pending: Task<Void, Never>?
    @Environment(\.scenePhase) private var scenePhase
    /// The passport country the signed-in account chose in Arrival Mode or Local Support. The trip profile reads only
    /// the device-wide key from before #1741, which is empty once an account has its own, so this wins when set.
    @LioNationalityBinding private var nationality: String
    /// The signed-in account (#1922), the same scope the sight booking reminders use; signed out or in a preview,
    /// one shared scope that no account deletion targets.
    @Environment(\.lioReminderScope) private var accountScope

    private var scope: LioAttractionReminderScope { accountScope ?? LioAttractionReminderScope(account: nil) }

    private func currentProfile() -> LioTravelProfile { profile().withNationality(nationality) }

    private var store: LioReminderOptionsStore { .init(defaults: defaults, scope: scope) }
    private var sync: LioReminderSync { .init(center: center, scope: scope) }

    var body: some View {
        ScrollView {
            VStack(alignment: .leading, spacing: LioTheme.Spacing.md) {
                leaveCard
                stayCard
                notice
            }
            .padding(.horizontal, LioTheme.Spacing.md)
            .padding(.vertical, 18)
        }
        .lioPageCanvas()
        .lioNavigationBarBackground()
        .navigationTitle(LioTool.reminders.name(language))
        .navigationBarTitleDisplayMode(.inline)
        .task {
            options = store.load()
            loaded = true
            schedule()
            await pending?.value
        }
        .onChange(of: scenePhase) { _, phase in
            if phase == .active, loaded { schedule() }
        }
    }

    // MARK: - Time to leave

    private var leaveCard: some View {
        let stops = LioReminderPlanner.leaveRequests(stops: currentProfile().stops, now: .now, leadMinutes: options.leadMinutes,
                                                     language: language, scope: scope)
        return VStack(alignment: .leading, spacing: LioTheme.Spacing.sm) {
            Toggle(language.text("Time to leave", "该出发了"), isOn: binding(\.leave))
                .font(.headline)
                .accessibilityIdentifier("lio.reminders.leave")
            Text(language.text("A reminder before each place in your plan that has a start time.",
                               "计划里每个有开始时间的地方，提前提醒你出门。"))
                .font(.subheadline).foregroundStyle(LioTheme.inkSecondary)
            if options.leave {
                // R1 (#2781): the same selection chips as Nearby, not a system-grey segmented control.
                // In a row while the three fit; stacked at the largest text sizes so no label wraps.
                ViewThatFits(in: .horizontal) {
                    HStack(spacing: LioTheme.Spacing.xs) { leadChips }
                    VStack(alignment: .leading, spacing: LioTheme.Spacing.xs) { leadChips }
                }
                .accessibilityElement(children: .contain)
                .accessibilityLabel(language.text("Remind me", "提前"))
                .accessibilityIdentifier("lio.reminders.lead")
                Text(leaveStatus(stops.count))
                    .font(.subheadline.weight(.semibold)).foregroundStyle(LioTheme.ink)
                    .accessibilityIdentifier("lio.reminders.leave.status")
            }
        }
        .padding(LioTheme.Spacing.md)
        .lioCard(RoundedRectangle(cornerRadius: LioTheme.Radius.card))
    }

    private var leadChips: some View {
        ForEach(LioReminderPlanner.leadChoices, id: \.self) { minutes in
            LioFilterChip(title: language.text("\(minutes) min", "\(minutes) 分钟"),
                          selected: options.leadMinutes == minutes,
                          identifier: "lio.reminders.lead.\(minutes)") {
                binding(\.leadMinutes).wrappedValue = minutes
            }
            .fixedSize()
        }
    }

    private func leaveStatus(_ count: Int) -> String {
        if case .notAllowed = result { return notAllowedText }
        if failed { return failedText }
        if count == 0 {
            return language.text("Nothing to remind about in the next \(LioReminderPlanner.horizonDays) days. Places need a day and a start time in your plan.",
                                 "接下来 \(LioReminderPlanner.horizonDays) 天没有要提醒的地方。计划里的地方要有日期和开始时间。")
        }
        return language.text("\(count) \(count == 1 ? "reminder" : "reminders") set for the next \(LioReminderPlanner.horizonDays) days.",
                             "已设置 \(count) 条，覆盖接下来 \(LioReminderPlanner.horizonDays) 天。")
    }

    // MARK: - Visa-free stay countdown

    private var stayCard: some View {
        let current = currentProfile()
        let today = LioArrivalDay(date: .now)
        let stay = LioReminderPlanner.stay(profile: current, rules: rules, today: today)
        return VStack(alignment: .leading, spacing: LioTheme.Spacing.sm) {
            Toggle(language.text("Visa-free stay countdown", "免签停留倒计时"), isOn: binding(\.stay))
                .font(.headline)
                .accessibilityIdentifier("lio.reminders.stay")
            Text(language.text("Counts the days of your stay against the rule for your passport and warns you before the last allowed day.",
                               "按你护照适用的规则数停留天数，在最后允许的那天之前提醒你。"))
                .font(.subheadline).foregroundStyle(LioTheme.inkSecondary)
            stayStatusText(stayStatus(stay, today: LioTripDay(today.description) ?? LioTripDay(date: .now)))
                .font(.subheadline)
                .fixedSize(horizontal: false, vertical: true)
                .accessibilityIdentifier("lio.reminders.stay.status")
        }
        .padding(LioTheme.Spacing.md)
        .lioCard(RoundedRectangle(cornerRadius: LioTheme.Radius.card))
    }

    /// R1 (#2781): only the day count is bold ink; the rule, the check date and the source note are secondary.
    /// The words are unchanged: `lead` and `detail` join back into the same sentence as before.
    private func stayStatusText(_ status: (lead: String, detail: String)) -> Text {
        let lead = Text(status.lead).fontWeight(.semibold).foregroundStyle(LioTheme.ink)
        guard !status.detail.isEmpty else { return lead }
        let detail = Text(status.detail).foregroundStyle(LioTheme.inkSecondary)
        return status.lead.isEmpty ? detail : lead + detail
    }

    private func stayStatus(_ stay: LioReminderPlanner.Stay?, today: LioTripDay) -> (lead: String, detail: String) {
        if options.stay, case .notAllowed = result { return (notAllowedText, "") }
        guard let stay else {
            return ("", language.text("No visa-free answer for this trip yet. Add your passport, arrival day and days in China in Arrival Mode, or check the official sources.",
                                 "这趟行程暂时没有免签结论。请在落地模式里补上护照、入境日期和停留天数，或查看官方渠道。"))
        }
        let last = LioAttractionBookingRule.day(stay.lastAllowedDay.description)
            .map { LioAttractionReminder.visitText($0, language) } ?? stay.lastAllowedDay.description
        let rule = language.text("Up to \(stay.maxDays) days from arrival, so the last day is \(last). Rule checked on \(stay.checkedOn); confirm with the official source.",
                                 "自入境当天起最多 \(stay.maxDays) 天，最后一天是 \(last)。规则核对于 \(stay.checkedOn)，请以官方渠道为准。")
        guard let number = stay.dayNumber(today: today) else { return ("", rule) }
        let left = stay.daysLeft(today: today)
        if left < 0 {
            return (language.text("Day \(number). This is past the day the rule counts to. Check the official sources now.",
                                  "第 \(number) 天，已超过规则算到的那一天，请立即查看官方渠道。"), "")
        }
        return (language.text("Day \(number); \(left) \(left == 1 ? "day" : "days") to the last allowed day. ",
                              "今天是第 \(number) 天，离最后允许的那天还有 \(left) 天。"), rule)
    }

    // MARK: - Shared

    private var notice: some View {
        Text(language.text("Reminders are set on this phone only; nothing is sent anywhere. They follow your plan as it was when you last opened this page. If you do not get them, allow notifications for Go2China in iOS Settings.",
                           "提醒只设在这部手机上，不会发送到任何地方。它们按你上次打开本页时的计划设置。收不到时，请在 iOS 设置里允许 Go2China 的通知。"))
            .font(.footnote).foregroundStyle(LioTheme.inkSecondary)
            .fixedSize(horizontal: false, vertical: true)
            .accessibilityIdentifier("lio.reminders.notice")
    }

    private var notAllowedText: String {
        language.text("Notifications are off for Go2China. Turn them on in iOS Settings to get reminders.",
                      "Go2China 的通知没有打开。请在 iOS 设置里打开，才能收到提醒。")
    }

    private var failedText: String {
        language.text("Could not set the reminders. Try again.", "提醒没设成功，请再试一次。")
    }

    private func binding<Value>(_ path: WritableKeyPath<LioReminderOptions, Value>) -> Binding<Value> {
        Binding(get: { options[keyPath: path] }, set: { value in
            options[keyPath: path] = value
            schedule()
        })
    }

    private func schedule() {
        let previous = pending
        pending = Task {
            await previous?.value
            await apply()
        }
    }

    private func apply() async {
        guard loaded else { return }
        store.save(options)
        do {
            result = try await sync.apply(options: options, profile: currentProfile(), rules: rules, now: .now, language: language)
            failed = false
        } catch {
            failed = true
        }
    }
}

#if DEBUG
/// Screenshots and the simulator: a made-up trip and a notification centre that grants and keeps nothing, so the page
/// shows both switches on without asking the system for permission. Launch with `--lio-reminders-sample`.
extension LioRemindersView {
    static func sample(language: LioLanguage, now: Date = .now) -> LioRemindersView {
        let today = LioTripDay(date: now, timeZone: LioAttractionBookingRule.calendar.timeZone)
        var profile = LioTravelProfile()
        profile.nationality = "DE"
        profile.arrival = today.adding(days: -2)
        profile.stayDays = 20
        profile.stops = [
            .init(day: today.adding(days: 1), time: "09:30", nameZH: "故宫博物院", nameEN: "Palace Museum"),
            .init(day: today.adding(days: 1), time: "14:00", nameZH: "景山公园", nameEN: "Jingshan Park"),
            .init(day: today.adding(days: 2), time: "08:00", nameZH: "八达岭长城", nameEN: "Badaling Great Wall"),
        ]
        let defaults = UserDefaults(suiteName: "g2c.reminders.sample") ?? .standard
        LioReminderOptionsStore(defaults: defaults, scope: LioAttractionReminderScope(account: nil))
            .save(.init(leave: true, stay: true))
        return LioRemindersView(language: language, profile: { profile }, center: SampleCenter(), defaults: defaults)
    }

    private struct SampleCenter: LioAttractionReminderCenter {
        func requestAuthorization() async -> Bool { true }
        func add(_ request: LioAttractionReminder.Request) async throws {}
        func pendingIDs() async -> Set<String> { [] }
        func remove(_ id: String) async {}
    }
}
#endif
#endif
