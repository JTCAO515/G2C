import Foundation

/// The six opening contexts defined in `01-Go2China-产品结论与技术构想.md` §二.
/// Purely local evaluation — never calls the network or models, and never writes to permanent chat history.
enum LioOpeningSituation: String, CaseIterable, Equatable, Sendable {
    case firstUse
    case beforeTrip
    case arrivalDay
    case daytime
    case evening
    case departure
}

/// Stable local deduplication key for dismissing a dynamic context banner (`tripID + phase + day`).
struct LioStageBannerDismissalKey: Equatable, Hashable, Sendable {
    let tripID: String
    let situation: LioOpeningSituation
    let dayKey: String

    var rawValue: String {
        "\(tripID)|\(situation.rawValue)|\(dayKey)"
    }
}

/// Pure content model for the six-context dynamic banner.
struct LioStageBannerCopy: Equatable, Sendable {
    let situation: LioOpeningSituation
    let title: String
    let detail: String?
    let note: String?
    let dismissalKey: LioStageBannerDismissalKey
    let actionOpensTrips: Bool

    static func resolve(
        hasRestoredHistory: Bool,
        checklist: LioTripChecklist,
        city: String,
        now: Date,
        timeZone: TimeZone,
        language: LioLanguage,
        hotelSaved: Bool = false,
        confirmedDeparture: String? = nil,
        departureHub: String? = nil,
        urgentActive: Bool = false
    ) -> LioStageBannerCopy? {
        // Dynamic context banners must never interrupt urgent troubleshooting in any phase.
        guard !urgentActive else { return nil }
        let dayKey = LioTripDay(date: now, timeZone: timeZone).description
        let tripID = checklist.plan?.tripID ?? (checklist.hasTrip ? "local-trip" : "no-trip")

        if !checklist.hasTrip {
            guard !hasRestoredHistory else { return nil }
            let key = LioStageBannerDismissalKey(tripID: tripID, situation: .firstUse, dayKey: dayKey)
            return LioStageBannerCopy(
                situation: .firstUse,
                title: language.text("New to Go2China?", "第一次使用 Go2China？"),
                detail: language.text("Plan a trip, pick up in China, or ask for help right away.",
                                      "可以规划旅行、在华随手求助，或直接跳过开始聊天。"),
                note: nil,
                dismissalKey: key,
                actionOpensTrips: false
            )
        }

        let calendar = LioTripDay.gregorian(timeZone)
        let hour = calendar.component(.hour, from: now)

        switch checklist.phase {
        case .ended:
            return nil

        case .beforeTrip(let days):
            let leading: String
            if let days {
                leading = language.text(
                    "\(city) · \(days) \(days == 1 ? "day" : "days") to go",
                    "\(city) · 还有 \(days) 天"
                )
            } else {
                leading = language.text("\(city) · Before your trip", "\(city) · 行前准备")
            }
            let detail: String?
            if case .prepare(_, _, let task?) = checklist.now {
                let taskTitle = LioTripHomeCopy.title(task, language)
                detail = language.text("Top priority: \(taskTitle)", "优先准备：\(taskTitle)")
            } else {
                detail = language.text("Check payment, connectivity & entry rules.", "核对支付、上网与入境准备。")
            }
            return LioStageBannerCopy(
                situation: .beforeTrip,
                title: leading,
                detail: detail,
                note: language.text("Personal ticks do not verify payment or entry eligibility.",
                                    "已勾选仅作记录，不代表已完成支付或入境核验。"),
                dismissalKey: .init(tripID: tripID, situation: .beforeTrip, dayKey: dayKey),
                actionOpensTrips: true
            )

        case .arrivalDay:
            // Never claim the traveller has landed solely from a scheduled date.
            let title = language.text("Scheduled arrival · \(city)", "计划抵达日 · \(city)")
            let detail = language.text(
                "Get internet, pickup point, hotel branch & Chinese address ready.",
                "提前备好网络、上车点、酒店分店与中文地址。"
            )
            return LioStageBannerCopy(
                situation: .arrivalDay,
                title: title,
                detail: detail,
                note: language.text("Based on your plan date — confirm once you actually arrive.",
                                    "仅按计划日期提示，请以实际抵达为准。"),
                dismissalKey: .init(tripID: tripID, situation: .arrivalDay, dayKey: dayKey),
                actionOpensTrips: true
            )

        case .inChina(let day):
            let isEvening = hour >= LioTripChecklist.eveningHour || hour < LioTripChecklist.nightEndHour
            if isEvening {
                var format = Date.FormatStyle(date: .omitted, time: .shortened,
                                              locale: Locale(identifier: language == .chinese ? "zh-CN" : "en"))
                format.timeZone = timeZone
                let time = format.format(now)
                let title = language.text("Day \(day) evening · \(time)", "第 \(day) 天晚间 · \(time)")
                let detail: String
                if case .today(_, let stop?, _) = checklist.now {
                    let stopText = language.text("Next on plan: \(stop.name(language))", "晚间安排：\(stop.name(language))")
                    detail = hotelSaved
                        ? language.text("\(stopText) · Hotel card ready when you head back",
                                        "\(stopText) · 需要回程时可出示酒店卡")
                        : stopText
                } else if hotelSaved {
                    detail = language.text("Optional: open your hotel card or ride back whenever you’re ready.",
                                           "需要时可随时出示住宿地址或打车回程。")
                } else {
                    detail = language.text("Optional: save a hotel address anytime for an easier ride back.",
                                           "需要时可随时补充当前住宿地址，方便回程出示。")
                }
                return LioStageBannerCopy(
                    situation: .evening,
                    title: title,
                    detail: detail,
                    note: nil,
                    dismissalKey: .init(tripID: tripID, situation: .evening, dayKey: dayKey),
                    actionOpensTrips: true
                )
            }

            var format = Date.FormatStyle(date: .omitted, time: .shortened,
                                          locale: Locale(identifier: language == .chinese ? "zh-CN" : "en"))
            format.timeZone = timeZone
            let time = format.format(now)
            let title = language.text("Day \(day) · \(time)", "第 \(day) 天 · \(time)")
            let detail: String
            if case .today(_, let stop?, _) = checklist.now {
                if let stopTime = Self.formattedStopTime(stop.time) {
                    detail = language.text("Next stop: \(stop.name(language)) · \(stopTime)",
                                           "下一站：\(stop.name(language)) · \(stopTime)")
                } else {
                    detail = language.text("Next stop: \(stop.name(language))", "下一站：\(stop.name(language))")
                }
            } else {
                detail = language.text("Open Trips for today’s plan & routes.", "查看今天安排与前往方式。")
            }
            return LioStageBannerCopy(
                situation: .daytime,
                title: title,
                detail: detail,
                note: nil,
                dismissalKey: .init(tripID: tripID, situation: .daytime, dayKey: dayKey),
                actionOpensTrips: true
            )

        case .departureDay(let day):
            let title = language.text("Day \(day) · Planned departure", "第 \(day) 天 · 计划返程")
            let parts = [confirmedDeparture, departureHub].compactMap { raw -> String? in
                let trimmed = raw?.trimmingCharacters(in: .whitespacesAndNewlines) ?? ""
                return trimmed.isEmpty ? nil : trimmed
            }
            let detail: String
            if !parts.isEmpty {
                detail = parts.joined(separator: " · ")
            } else {
                detail = language.text("Review your departure point, luggage & check-out timing.",
                                       "核对出发地点、行李与退房安排。")
            }
            return LioStageBannerCopy(
                situation: .departure,
                title: title,
                detail: detail,
                note: language.text("Planned schedule only — check live status before you leave.",
                                    "仅为计划时间，出发前请核对实时动态。"),
                dismissalKey: .init(tripID: tripID, situation: .departure, dayKey: dayKey),
                actionOpensTrips: true
            )
        }
    }

    /// Formats a stop time as `HH:mm`, stripping seconds when present.
    private static func formattedStopTime(_ raw: String?) -> String? {
        guard let trimmed = raw?.trimmingCharacters(in: .whitespacesAndNewlines), !trimmed.isEmpty else { return nil }
        if let hhmm = LioReminderPlanner.clock(trimmed) { return hhmm }
        let parts = trimmed.split(separator: ":", omittingEmptySubsequences: false)
        if parts.count >= 2, parts.count <= 3,
           let hour = Int(parts[0]), let minute = Int(parts[1]),
           (0..<24).contains(hour), (0..<60).contains(minute) {
            return String(format: "%02d:%02d", hour, minute)
        }
        return trimmed
    }
}

/// Bounded, account-scoped local dismissal store for the dynamic context banner and first-use welcome card.
struct LioStageBannerDismissals: Sendable {
    static let maximumEntries = 60
    private static let keyPrefix = "lio.stageBanner.dismissed.v1."
    private static let welcomePrefix = "lio.welcome.dismissed.v1."

    static func scope(for directory: URL?) -> String {
        guard let path = directory?.path, !path.isEmpty else { return "local" }
        var hash: UInt64 = 14695981039346656037
        for byte in path.utf8 {
            hash ^= UInt64(byte)
            hash &*= 1099511628211
        }
        return String(hash, radix: 16)
    }

    static func isDismissed(_ key: LioStageBannerDismissalKey,
                            scope: String,
                            defaults: UserDefaults = .standard) -> Bool {
        storedKeys(scope: scope, defaults: defaults).contains(key.rawValue)
    }

    static func dismiss(_ key: LioStageBannerDismissalKey,
                        scope: String,
                        defaults: UserDefaults = .standard) {
        var list = storedKeys(scope: scope, defaults: defaults)
        if !list.contains(key.rawValue) {
            list.append(key.rawValue)
            if list.count > maximumEntries {
                list.removeFirst(list.count - maximumEntries)
            }
            defaults.set(list, forKey: keyPrefix + scope)
        }
    }

    static func isWelcomeDismissed(scope: String, defaults: UserDefaults = .standard) -> Bool {
        defaults.bool(forKey: welcomePrefix + scope)
    }

    static func dismissWelcome(scope: String, defaults: UserDefaults = .standard) {
        defaults.set(true, forKey: welcomePrefix + scope)
    }

    private static func storedKeys(scope: String, defaults: UserDefaults) -> [String] {
        defaults.stringArray(forKey: keyPrefix + scope) ?? []
    }
}

/// Dismissal rules for Toolkit's standalone Arrival day banner (`01` §三).
/// Dismissing hides the strip for the current trip only without deleting `LioArrivalProgress`.
enum LioArrivalBannerDismissal {
    static let storageKey = "lio.toolkit.arrival.dismissed.v1"
    static let storageKeyPrefix = "lio.toolkit.arrival.dismissed.v1."
    private static let maximumTrips = 30

    static func tripKey(tripID: String?, arrival: LioTripDay?) -> String {
        let id = (tripID?.isEmpty == false ? tripID! : "local-trip")
        let day = arrival?.description ?? "undated"
        return "\(id)|\(day)"
    }

    static func shouldShow(stage: LioTripStage,
                           arrivalToolAvailable: Bool,
                           tripKey: String,
                           dismissedKeys: Set<String>,
                           manuallyExpanded: Bool) -> Bool {
        guard arrivalToolAvailable else { return false }
        if manuallyExpanded { return true }
        return stage == .arrivalDay && !dismissedKeys.contains(tripKey)
    }

    static func canRestore(stage: LioTripStage,
                           arrivalToolAvailable: Bool,
                           tripKey: String,
                           dismissedKeys: Set<String>,
                           manuallyExpanded: Bool) -> Bool {
        arrivalToolAvailable && stage == .arrivalDay && dismissedKeys.contains(tripKey) && !manuallyExpanded
    }

    static func dismissedKeys(scope: String, defaults: UserDefaults = .standard) -> Set<String> {
        Set(defaults.stringArray(forKey: storageKeyPrefix + scope) ?? [])
    }

    static func dismiss(_ tripKey: String, scope: String, defaults: UserDefaults = .standard) {
        let key = storageKeyPrefix + scope
        var list = defaults.stringArray(forKey: key) ?? []
        if !list.contains(tripKey) {
            list.append(tripKey)
            if list.count > maximumTrips {
                list.removeFirst(list.count - maximumTrips)
            }
            defaults.set(list, forKey: key)
        }
    }
}

#if os(iOS)
import SwiftUI

/// Collapsible six-context dynamic card shown in Lio's home view.
struct LioStageBannerView: View {
    let copy: LioStageBannerCopy
    let language: LioLanguage
    let open: () -> Void
    let dismiss: () -> Void

    var body: some View {
        HStack(alignment: .center, spacing: LioTheme.Spacing.xs) {
            Button(action: open) {
                VStack(alignment: .leading, spacing: 3) {
                    Text(copy.title)
                        .lioTypeface(.cardTitle)
                        .foregroundStyle(LioTheme.ink)
                        .fixedSize(horizontal: false, vertical: true)
                    if let detail = copy.detail {
                        Text(detail)
                            .lioTypeface(.secondary)
                            .foregroundStyle(LioTheme.inkSecondary)
                            .fixedSize(horizontal: false, vertical: true)
                    }
                    if let note = copy.note {
                        Text(note)
                            .font(.caption2)
                            .foregroundStyle(LioTheme.inkSecondary)
                            .fixedSize(horizontal: false, vertical: true)
                    }
                }
                .multilineTextAlignment(.leading)
                .frame(maxWidth: .infinity, minHeight: 44, alignment: .leading)
                .contentShape(Rectangle())
            }
            .buttonStyle(.plain)
            .accessibilityLabel([copy.title, copy.detail, copy.note].compactMap { $0 }.joined(separator: ", "))
            .accessibilityIdentifier("lio.chat-home.now")

            Button(action: dismiss) {
                Image(systemName: "xmark")
                    .font(.caption.weight(.semibold))
                    .foregroundStyle(LioTheme.inkSecondary)
                    .frame(width: 44, height: 44)
                    .contentShape(Rectangle())
            }
            .buttonStyle(.plain)
            .accessibilityLabel(language.text("Hide for today", "今天先收起"))
            .accessibilityIdentifier("lio.stage-banner.dismiss")
        }
        .padding(.leading, LioTheme.Spacing.md)
        .padding(.trailing, 4)
        .padding(.vertical, LioTheme.Spacing.xs)
        .lioCard(RoundedRectangle(cornerRadius: LioTheme.Radius.card, style: .continuous))
        .accessibilityElement(children: .contain)
        .accessibilityIdentifier("lio.stage-banner.\(copy.situation.rawValue)")
    }
}

/// Lightweight 3-entry first-use card inside an empty Lio session. All choices are skippable and never write history.
struct LioWelcomeEntryCard: View {
    let language: LioLanguage
    let select: (LioWelcomeEntry) -> Void
    let skip: () -> Void

    var body: some View {
        VStack(alignment: .leading, spacing: LioTheme.Spacing.xs) {
            HStack(spacing: LioTheme.Spacing.xs) {
                Text(LioWelcomeEntry.heading(language))
                    .lioTypeface(.cardTitle)
                    .foregroundStyle(LioTheme.ink)
                    .accessibilityAddTraits(.isHeader)
                Spacer(minLength: 0)
                Button(action: skip) {
                    Text(LioWelcomeEntry.skipTitle(language))
                        .font(.subheadline.weight(.medium))
                        .foregroundStyle(LioTheme.inkSecondary)
                        .frame(minWidth: 44, minHeight: 44, alignment: .trailing)
                        .contentShape(Rectangle())
                }
                .buttonStyle(.plain)
                .accessibilityIdentifier("lio.welcome.skip")
            }

            VStack(spacing: LioTheme.Spacing.xs) {
                ForEach(LioWelcomeEntry.allCases) { entry in
                    Button { select(entry) } label: {
                        HStack(spacing: LioTheme.Spacing.sm) {
                            Image(systemName: entry.symbol)
                                .font(.body.weight(.semibold))
                                .foregroundStyle(LioGlassPalette.ink)
                                .frame(width: 28, height: 28)
                                .accessibilityHidden(true)
                            VStack(alignment: .leading, spacing: 2) {
                                Text(entry.title(language))
                                    .font(.subheadline.weight(.semibold))
                                    .foregroundStyle(LioTheme.ink)
                                Text(entry.subtitle(language))
                                    .font(.footnote)
                                    .foregroundStyle(LioTheme.inkSecondary)
                            }
                            .frame(maxWidth: .infinity, alignment: .leading)
                            Image(systemName: "chevron.right")
                                .font(.caption.weight(.semibold))
                                .foregroundStyle(LioTheme.inkSecondary)
                                .accessibilityHidden(true)
                        }
                        .padding(.horizontal, LioTheme.Spacing.sm)
                        .padding(.vertical, 8)
                        .frame(minHeight: 48)
                        .background(LioTheme.surfaceSunken,
                                    in: RoundedRectangle(cornerRadius: LioTheme.Radius.small, style: .continuous))
                        .contentShape(Rectangle())
                    }
                    .buttonStyle(.plain)
                    .accessibilityIdentifier(entry.identifier)
                }
            }
        }
        .padding(.horizontal, LioTheme.Spacing.md)
        .padding(.vertical, LioTheme.Spacing.xs)
        .lioCard(RoundedRectangle(cornerRadius: LioTheme.Radius.card, style: .continuous))
        .accessibilityElement(children: .contain)
        .accessibilityIdentifier("lio.welcome.card")
    }
}

/// Dismissible Arrival day strip shown above Toolkit's 6 quick-access tiles.
struct LioArrivalBannerView: View {
    let language: LioLanguage
    let doneCount: Int
    let totalCount: Int
    let open: () -> Void
    let dismiss: () -> Void

    var body: some View {
        HStack(spacing: LioTheme.Spacing.xs) {
            Button(action: open) {
                HStack(spacing: LioTheme.Spacing.sm) {
                    Image(systemName: "airplane.arrival")
                        .font(.body.weight(.semibold))
                        .foregroundStyle(LioGlassPalette.ink)
                        .frame(width: 28, height: 28)
                        .accessibilityHidden(true)
                    VStack(alignment: .leading, spacing: 2) {
                        Text(language.text("Arrival day", "落地当天要办的事"))
                            .font(.subheadline.weight(.semibold))
                            .foregroundStyle(LioTheme.ink)
                        Text(language.text("\(doneCount) of \(totalCount) done · Tap to continue",
                                           "已完成 \(doneCount)/\(totalCount) · 点开继续"))
                            .font(.footnote)
                            .foregroundStyle(LioTheme.inkSecondary)
                    }
                    .frame(maxWidth: .infinity, alignment: .leading)
                }
                .padding(.vertical, 6)
                .frame(minHeight: 44, alignment: .leading)
                .contentShape(Rectangle())
            }
            .buttonStyle(.plain)
            .accessibilityIdentifier("lio.tools.arrival-banner")

            Button(action: dismiss) {
                Image(systemName: "xmark")
                    .font(.caption.weight(.semibold))
                    .foregroundStyle(LioTheme.inkSecondary)
                    .frame(width: 44, height: 44)
                    .contentShape(Rectangle())
            }
            .buttonStyle(.plain)
            .accessibilityLabel(language.text("Dismiss arrival banner", "收起落地横条"))
            .accessibilityIdentifier("lio.tools.arrival.dismiss")
        }
        .padding(.leading, LioTheme.Spacing.md)
        .padding(.trailing, 4)
        .padding(.vertical, 4)
        .lioCard(RoundedRectangle(cornerRadius: LioTheme.Radius.card, style: .continuous))
    }
}
#endif
