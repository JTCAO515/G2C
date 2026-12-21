#if os(iOS)
import SwiftUI

/// #1790 (59C-2): the Reminders tool. A-8 (#2852): every kind of reminder with three levels (off, in the app, in the
/// app plus a notification), and what the time-to-leave and visa-free stay reminders have set. Everything is computed
/// on the phone and scheduled as local notifications; the page only reads the trip.
/// Shown only when `G2CRemindersEnabled` is YES (see `LioReminderFeature`).
struct LioRemindersView: View {
    let language: LioLanguage
    /// The trip as the tools read it, read again each time the page sets reminders.
    let profile: @MainActor () -> LioTravelProfile
    var rules: LioArrivalRules? = try? LioArrivalRules.bundled()
    var center: any LioAttractionReminderCenter = LioSystemReminderCenter()
    var defaults: UserDefaults = .standard

    private var settings: LioReminderSettings { store.load() }
    @State private var loaded = false
    @State private var result: LioReminderSync.Outcome?
    @State private var failed = false
    @State private var sharingFailed = false
    /// The last `apply` started; the next one waits for it, so a slow permission prompt cannot finish after a newer choice.
    @State private var pending: Task<Void, Never>?
    @Environment(\.scenePhase) private var scenePhase
    /// The passport country the signed-in account chose in Arrival Mode or Local Support. The trip profile reads only
    /// the device-wide key from before #1741, which is empty once an account has its own, so this wins when set.
    @LioNationalityBinding private var nationality: String
    /// The signed-in account (#1922), the same scope the sight booking reminders use; signed out or in a preview,
    /// one shared scope that no account deletion targets.
    @Environment(\.lioReminderScope) private var accountScope
    @Environment(\.lioConsent) private var consent
    @Environment(\.lioConsentSessionIsCurrent) private var sessionIsCurrent

    private var scope: LioAttractionReminderScope { accountScope ?? LioAttractionReminderScope(account: nil) }

    private func currentProfile() -> LioTravelProfile { profile().withNationality(nationality) }

    private var store: LioReminderSettingsStore { .init(defaults: defaults, scope: scope) }
    private var sync: LioReminderSync {
        .init(center: center, scope: scope, defaults: defaults, sessionIsCurrent: sessionIsCurrent)
    }

    var body: some View {
        ScrollView {
            VStack(alignment: .leading, spacing: LioTheme.Spacing.md) {
                if LioReminderMutedKinds.enabledInBuild, let consent, let accountScope,
                   accountScope != LioAttractionReminderScope(account: nil) {
                    sharingCard(consent)
                }
                ForEach(LioReminderKind.pageOrder, id: \.key) { kind in kindCard(kind) }
                notice
            }
            .padding(.horizontal, LioTheme.Spacing.md)
            .padding(.vertical, 18)
        }
        .lioPageCanvas()
        .lioNavigationBarBackground()
        .navigationTitle(LioTool.reminders.name(language))
        .navigationBarTitleDisplayMode(.inline)
        .task(id: scope.segment) {
            sharingFailed = false
            loaded = true
            schedule()
            await pending?.value
        }
        .onChange(of: scenePhase) { _, phase in
            if phase == .active, loaded { schedule() }
        }
    }

    private func sharingCard(_ consent: LioConsent) -> some View {
        let detail = language.text(
            "When you turn this on, new messages from this account on this device include muted categories, even those off by default. Our Hong Kong service receives the categories without reminder content. The model answering you may receive them to reduce unwanted reminders. We keep these categories in a record of each message until you delete your account. Clearing chat won’t remove them. Turning off sharing or AI processing stops sharing with new messages. Turning AI back on won’t restart sharing.",
            "开启后，本机当前账号每次发新消息都会把关闭的提醒类别（含默认关闭项）发给香港服务，不含具体提醒内容。回答模型可能收到这些类别，以减少主动提醒。系统会为每条消息单独记录这些类别，保留至你注销账号，清空聊天不会删除。关闭分享或 AI 处理后，新消息不再分享。重新开启 AI 不会自动恢复分享。")
        return VStack(alignment: .leading, spacing: LioTheme.Spacing.sm) {
            Toggle(language.text("Share muted categories with Lio", "与 Lio 分享静音类别"), isOn: Binding(
                get: { consent.sharesMutedReminders },
                set: { sharingFailed = !consent.setMutedReminderSharing($0, isCurrent: sessionIsCurrent) }
            ))
            .font(.headline).foregroundStyle(LioTheme.ink)
            .disabled(!loaded || !sessionIsCurrent() || !consent.aiProcessing)
            .accessibilityIdentifier("lio.reminders.shareMuted")
            .accessibilityHint(detail)
            if !consent.aiProcessing {
                Text(language.text("Sharing requires AI processing in Privacy.", "分享需要先在「隐私」中开启 AI 处理。"))
                    .font(.subheadline).foregroundStyle(LioTheme.ink)
            }
            Text(detail).font(.footnote).foregroundStyle(LioTheme.inkSecondary)
                .fixedSize(horizontal: false, vertical: true)
            if sharingFailed {
                Text(language.text("Couldn’t save. Your previous choice still applies.", "保存失败，之前的选择仍然有效。"))
                    .font(.subheadline.weight(.semibold)).foregroundStyle(LioTheme.ink)
                    .accessibilityIdentifier("lio.reminders.shareMuted.failed")
            }
        }
        .padding(LioTheme.Spacing.md)
        .lioCard(RoundedRectangle(cornerRadius: LioTheme.Radius.card))
    }

    // MARK: - One kind

    private func kindCard(_ kind: LioReminderKind) -> some View {
        VStack(alignment: .leading, spacing: LioTheme.Spacing.sm) {
            Text(kind.name(language)).font(.headline).foregroundStyle(LioTheme.ink)
            Text(kind.summary(language))
                .font(.subheadline).foregroundStyle(LioTheme.inkSecondary)
                .fixedSize(horizontal: false, vertical: true)
            ViewThatFits(in: .horizontal) {
                HStack(spacing: LioTheme.Spacing.xs) { levelChips(kind) }
                VStack(alignment: .leading, spacing: LioTheme.Spacing.xs) { levelChips(kind) }
            }
            .accessibilityElement(children: .contain)
            .accessibilityLabel(kind.name(language))
            .accessibilityIdentifier("lio.reminders.\(kind.key)")
            if kind == .leave { leaveDetail }
            if kind == .visaStay { stayDetail }
        }
        .frame(maxWidth: .infinity, alignment: .leading)
        .padding(LioTheme.Spacing.md)
        .lioCard(RoundedRectangle(cornerRadius: LioTheme.Radius.card))
    }

    private func levelChips(_ kind: LioReminderKind) -> some View {
        ForEach(kind.levels, id: \.self) { level in
            LioFilterChip(title: level.name(language), selected: settings.level(kind) == level,
                          identifier: "lio.reminders.\(kind.key).\(level.identifier)") {
                edit { $0.set(kind, level) }
            }
            .fixedSize()
        }
    }

    // MARK: - Time to leave

    @ViewBuilder private var leaveDetail: some View {
        if settings.notifies(.leave) {
            let stops = LioReminderPlanner.leaveRequests(stops: currentProfile().stops, now: .now,
                                                         leadMinutes: settings.leadMinutes, language: language, scope: scope)
            // R1 (#2781): the same selection chips as Nearby, not a system-grey segmented control.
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

    private var leadChips: some View {
        ForEach(LioReminderPlanner.leadChoices, id: \.self) { minutes in
            LioFilterChip(title: language.text("\(minutes) min", "\(minutes) 分钟"),
                          selected: settings.leadMinutes == minutes,
                          identifier: "lio.reminders.lead.\(minutes)") {
                edit { $0.leadMinutes = minutes }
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

    @ViewBuilder private var stayDetail: some View {
        if settings.level(.visaStay) != .off {
            let current = currentProfile()
            let today = LioArrivalDay(date: .now)
            let stay = LioReminderPlanner.stay(profile: current, rules: rules, today: today)
            stayStatusText(stayStatus(stay, today: LioTripDay(today.description) ?? LioTripDay(date: .now)))
                .font(.subheadline)
                .fixedSize(horizontal: false, vertical: true)
                .accessibilityIdentifier("lio.reminders.stay.status")
            if let stay, stay.isTransit, settings.notifies(.visaStay) {
                // A-1 §2: a transit stay is shown in the app only, whatever the level.
                Text(language.text("A transit stay is shown in the app only; no notification is set for it.",
                                   "过境停留只在 App 里显示，不设通知。"))
                    .font(.footnote).foregroundStyle(LioTheme.inkSecondary)
                    .fixedSize(horizontal: false, vertical: true)
                    .accessibilityIdentifier("lio.reminders.stay.transit")
            }
        }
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
        if settings.notifies(.visaStay), case .notAllowed = result { return (notAllowedText, "") }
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
        let local = language.text("“In the app” shows a card in Go2China only. “App and notification” also sets a notification on this phone based on your plan when you last opened this page. If you don’t get notifications, allow them for Go2China in iOS Settings.",
                                  "「只在 App 里」只在 Go2China 里出卡片。「App 里加通知」还会按你上次打开本页时的计划，在本机设置通知。收不到时，请在 iOS 设置里允许 Go2China 的通知。")
        return Text(LioReminderMutedKinds.enabledInBuild ? local : language.text("“In the app” shows a card in Go2China only; “App and notification” also sets a notification on this phone. Reminders are set on this phone only; nothing is sent anywhere. They follow your plan as it was when you last opened this page. If you do not get them, allow notifications for Go2China in iOS Settings.",
                           "「只在 App 里」只在 Go2China 里出卡片；「App 里加通知」还会在这部手机上设通知。提醒只设在这部手机上，不会发送到任何地方。它们按你上次打开本页时的计划设置。收不到时，请在 iOS 设置里允许 Go2China 的通知。"))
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

    private func edit(_ change: (inout LioReminderSettings) -> Void) {
        guard loaded, sessionIsCurrent() else { return }
        schedule(sync.editingSettings(change))
    }

    private func schedule(_ edit: LioReminderSync? = nil) {
        let work = edit ?? sync
        let previous = pending
        pending = Task {
            await previous?.value
            await apply(work)
        }
    }

    private func apply(_ sync: LioReminderSync) async {
        guard loaded, sessionIsCurrent(), scope == sync.scope else { return }
        // Load the latest preferences inside the common scheduling line. Neither reopening
        // this page nor resuming a queued task should write an old snapshot back.
        do {
            let outcome = try await LioReminderSyncLine.apply {
                guard sync.sessionIsCurrent(), sync.scope == scope else { throw CancellationError() }
                return try await sync.apply(settings: settings, profile: currentProfile(), rules: rules, now: .now,
                                            language: language, isCurrent: sync.sessionIsCurrent)
            }
            guard sync.sessionIsCurrent() else { return }
            result = outcome
            failed = false
        } catch {
            if sync.sessionIsCurrent() { failed = true }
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
        var settings = LioReminderSettings()
        settings.set(.leave, .inAppAndNotify)
        settings.set(.visaStay, .inAppAndNotify)
        LioReminderSettingsStore(defaults: defaults, scope: LioAttractionReminderScope(account: nil)).save(settings)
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
