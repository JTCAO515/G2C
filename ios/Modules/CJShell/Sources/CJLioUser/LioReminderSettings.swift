import Foundation
import Observation

/// A-8 (#2852): one place for every kind of reminder (docs/plan/build100/proactive-reminders.md, A-1 #2845).
///
/// Each kind has three levels: off, in the app only, and in the app plus a local notification. Off means no card, no
/// notification and Lio does not bring it up; "in the app" shows a proposal card only, and a notification is set
/// only when the traveler taps "remind me" on that card; the third level sets notifications by itself. The levels
/// live on the phone, per account; the server never stores them.
public enum LioReminderKind: CaseIterable, Sendable, Hashable {
    case bookingRelease, closedDay, lastService, weatherAlert, visaStay, flightChange, trainCheck, leave

    /// The `kind` of the trigger record (REMINDER-TRIGGER.1), the same word on the server and on the phone.
    public var key: String {
        switch self {
        case .bookingRelease: "booking_release"
        case .closedDay: "closed_day"
        case .lastService: "last_service"
        case .weatherAlert: "weather_alert"
        case .visaStay: "visa_stay"
        case .flightChange: "flight_change"
        case .trainCheck: "train_check"
        case .leave: "leave"
        }
    }

    /// The level of an account that never chose one (the A-1 table).
    public var defaultLevel: LioReminderLevel {
        switch self {
        case .bookingRelease, .closedDay, .lastService, .weatherAlert, .visaStay: .inApp
        case .flightChange, .trainCheck, .leave: .off
        }
    }

    /// Weather warnings and flight changes happen after the fact: the first version shows them as cards only, so
    /// they have no notification level (A-11 #2855 decides remote push).
    public var canNotify: Bool { self != .weatherAlert && self != .flightChange }

    public var levels: [LioReminderLevel] { canNotify ? LioReminderLevel.allCases : [.off, .inApp] }

    /// Pending local notifications this kind may hold (A-1 §5); 59 in all, five left spare under the system's 64.
    var notificationCap: Int {
        switch self {
        case .visaStay: 2
        case .closedDay: 6
        case .lastService: 7
        case .bookingRelease: 20
        case .trainCheck: 4
        case .leave: 20
        case .weatherAlert, .flightChange: 0
        }
    }

    /// When the total is over, kinds are kept in this order (A-1 §5).
    static let keepOrder: [LioReminderKind] = [.visaStay, .closedDay, .lastService, .bookingRelease, .trainCheck, .leave]
}

public enum LioReminderLevel: Int, CaseIterable, Sendable, Comparable {
    case off = 0, inApp = 1, inAppAndNotify = 2

    public static func < (a: Self, b: Self) -> Bool { a.rawValue < b.rawValue }
}

/// What the traveler chose, kind by kind.
struct LioReminderSettings: Equatable, Sendable {
    private var chosen: [LioReminderKind: LioReminderLevel] = [:]
    var leadMinutes = LioReminderPlanner.defaultLeadMinutes

    init(levels: [LioReminderKind: LioReminderLevel] = [:], leadMinutes: Int = LioReminderPlanner.defaultLeadMinutes) {
        for (kind, level) in levels { chosen[kind] = level }
        self.leadMinutes = LioReminderPlanner.leadChoices.contains(leadMinutes) ? leadMinutes : LioReminderPlanner.defaultLeadMinutes
    }

    /// The old two switches (#1790) as levels: a switch that was on sets its kind's notifications; a switch that was
    /// off leaves the kind at its default. A transit stay never notifies (`notifiesStay(transit:)`).
    init(_ options: LioReminderOptions) {
        var levels: [LioReminderKind: LioReminderLevel] = [:]
        if options.leave { levels[.leave] = .inAppAndNotify }
        if options.stay { levels[.visaStay] = .inAppAndNotify }
        self.init(levels: levels, leadMinutes: options.leadMinutes)
    }

    func level(_ kind: LioReminderKind) -> LioReminderLevel {
        let level = chosen[kind] ?? kind.defaultLevel
        return kind.canNotify ? level : min(level, .inApp)
    }

    mutating func set(_ kind: LioReminderKind, _ level: LioReminderLevel) {
        chosen[kind] = kind.canNotify ? level : min(level, .inApp)
    }

    /// Whether this kind sets notifications by itself.
    func notifies(_ kind: LioReminderKind) -> Bool { level(kind) == .inAppAndNotify }

    /// The visa-free stay countdown. A transit stay is shown in the app only, at any level: the rules do not yet
    /// carry the transit stay areas, too little to remind on (A-1 §2; stop point 6, approved in reminders 539).
    func notifiesStay(transit: Bool) -> Bool { notifies(.visaStay) && !transit }

    /// The kinds that are on at all, as the trigger route takes them (`kinds=`).
    var enabledKinds: [LioReminderKind] { LioReminderKind.allCases.filter { level($0) != .off } }

    /// The kinds turned off, as a chat request carries them so Lio does not bring them up.
    var mutedKinds: [LioReminderKind] { LioReminderKind.allCases.filter { level($0) == .off } }

    /// Equal when every kind has the same level, whether it was chosen or is the default.
    static func == (a: Self, b: Self) -> Bool {
        a.leadMinutes == b.leadMinutes && LioReminderKind.allCases.allSatisfy { a.level($0) == b.level($0) }
    }

    /// Nothing chosen differs from the defaults.
    var isDefault: Bool {
        LioReminderKind.allCases.allSatisfy { level($0) == $0.defaultLevel } && leadMinutes == LioReminderPlanner.defaultLeadMinutes
    }
}

/// The levels, in `UserDefaults` under the same one-way account segment as the reminders' identifiers. An account
/// that has no levels yet starts from its old two switches (#1790), which stay where they were, so an older build
/// reads them as before.
struct LioReminderSettingsStore: Observable {
    let defaults: UserDefaults
    let scope: LioAttractionReminderScope

    private var key: String {
        let segment = scope.segment
        return "g2c.reminder-levels.\(segment)"
    }
    private static let leadKey = "lead"

    // The tool and the cards construct separate stores. Track the same defaults instance
    // and account key without caching the preferences or observing unrelated defaults.
    private static let changes = ObservationRegistrar()
    private subscript(_ storage: UserDefaults, _ accountKey: String) -> [String: Any]? {
        get {
            Self.changes.access(self, keyPath: \.[storage, accountKey])
            return storage.dictionary(forKey: accountKey)
        }
        nonmutating set {
            Self.changes.withMutation(of: self, keyPath: \.[storage, accountKey]) {
                storage.set(newValue, forKey: accountKey)
            }
        }
    }

    func load() -> LioReminderSettings {
        guard let stored = self[defaults, key] else {
            return LioReminderSettings(LioReminderOptionsStore(defaults: defaults, scope: scope).load())
        }
        var levels: [LioReminderKind: LioReminderLevel] = [:]
        for kind in LioReminderKind.allCases {
            if let raw = stored[kind.key] as? Int, let level = LioReminderLevel(rawValue: raw) { levels[kind] = level }
        }
        return LioReminderSettings(levels: levels,
                                   leadMinutes: stored[Self.leadKey] as? Int ?? LioReminderPlanner.defaultLeadMinutes)
    }

    /// Apply only the traveler's edit to the latest levels, including mutes from another page.
    @MainActor func edit(_ change: (inout LioReminderSettings) -> Void) {
        let previous = load()
        var settings = previous
        change(&settings)
        // Revoke at the user's decision, before queued syncs run. Older builds could
        // leave choices behind while Off, so reopening must also start without them.
        if (previous.level(.closedDay) == .off) != (settings.level(.closedDay) == .off) {
            LioReminderCardChoices(defaults: defaults, scope: scope).revokeClosedDayReminders()
        }
        save(settings)
        for kind in LioReminderBoard.cardKinds where previous.level(kind) != settings.level(kind) {
            LioReminderBoard.levelChanged(kind, muted: settings.level(kind) == .off, in: self)
        }
    }

    func save(_ settings: LioReminderSettings) {
        var stored: [String: Int] = [Self.leadKey: settings.leadMinutes]
        for kind in LioReminderKind.allCases { stored[kind.key] = settings.level(kind).rawValue }
        self[defaults, key] = stored
        // The old switches follow, so a build from before A-8 still does what the traveler chose here.
        LioReminderOptionsStore(defaults: defaults, scope: scope)
            .save(LioReminderOptions(leave: settings.notifies(.leave), stay: settings.notifies(.visaStay),
                                     leadMinutes: settings.leadMinutes))
    }
}

/// The 64-notification budget (A-1 §5): every kind within its cap, earliest first, then the total within
/// `totalCap` in the keep order; one notification per identifier.
enum LioReminderBudget {
    static let totalCap = 59

    /// Both the booking page and the automatic planner share the device's slots. Include older IDs
    /// with no account segment. Ownership still determines which reminders a sync can cancel.
    static func bookingIDs(in pending: Set<String>) -> Set<String> {
        pending.filter { LioAttractionReminderItem(id: $0)?.rule != nil }
    }

    /// Reserve each pending ID once across the device, irrespective of account. Classification
    /// does not confer ownership: unrecognised IDs consume only a slot in the overall budget.
    static func occupied(by pending: Set<String>) -> (byKind: [LioReminderKind: Int], other: Int) {
        var counts: [LioReminderKind: Int] = [:]
        for id in pending {
            guard let item = LioAttractionReminderItem(id: id) else { continue }
            if item.rule != nil {
                counts[.bookingRelease, default: 0] += 1
            } else if item.account != nil, let kind = LioReminderPlanner.engineKind(suffix: item.ruleID[...]) {
                counts[kind, default: 0] += 1
            }
        }
        return (counts, pending.count - counts.values.reduce(0, +))
    }

    static func fits(_ item: LioAttractionReminderItem, in pending: Set<String>) -> Bool {
        if pending.contains(item.id) { return true }
        // Rebuilding the same legacy reminder takes no additional permanent slot.
        let others = pending.subtracting([item.legacyID])
        return others.count < totalCap && bookingIDs(in: others).count < LioReminderKind.bookingRelease.notificationCap
    }

    /// `wanted` are the notifications the engine would set, by kind; `held` are pending ones it does not own but that
    /// count against a kind's cap (the sight booking reminders the traveler set on the booking page, old ones without
    /// an account segment included). Returns the ones to set.
    static func allocate(_ wanted: [(LioReminderKind, LioAttractionReminder.Request)],
                         held: [LioReminderKind: Int] = [:], otherPending: Int = 0) -> [LioAttractionReminder.Request] {
        var seen = Set<String>()
        var byKind: [LioReminderKind: [LioAttractionReminder.Request]] = [:]
        for (kind, request) in wanted.sorted(by: { ($0.1.fire, $0.1.id) < ($1.1.fire, $1.1.id) })
        where seen.insert(request.id).inserted {
            byKind[kind, default: []].append(request)
        }
        var left = totalCap - otherPending - held.values.reduce(0, +)
        var result: [LioAttractionReminder.Request] = []
        for kind in LioReminderKind.keepOrder {
            let room = max(0, min(kind.notificationCap - held[kind, default: 0], left))
            let taken = Array((byKind[kind] ?? []).prefix(room))
            result += taken
            left -= taken.count
        }
        return result
    }
}

// MARK: - Words

extension LioReminderKind {
    /// The settings page lists the kinds in this order: the ones that guard the trip first.
    static let pageOrder: [LioReminderKind] = [.visaStay, .bookingRelease, .closedDay, .lastService, .trainCheck, .leave,
                                               .weatherAlert, .flightChange]

    func name(_ language: LioLanguage) -> String {
        switch self {
        case .bookingRelease: language.text("Ticket release", "放票提醒")
        case .closedDay: language.text("Closed days", "闭馆提醒")
        case .lastService: language.text("Last metro and bus", "末班车提醒")
        case .weatherAlert: language.text("Weather warnings", "天气预警")
        case .visaStay: language.text("Visa-free stay countdown", "免签停留倒计时")
        case .flightChange: language.text("Flight changes", "航班变动")
        case .trainCheck: language.text("Train check", "车次核对")
        case .leave: language.text("Time to leave", "该出发了")
        }
    }

    func summary(_ language: LioLanguage) -> String {
        switch self {
        case .bookingRelease:
            language.text("When tickets open for a place in your plan that takes bookings ahead.",
                          "计划里需要预约的地方开放预约时提醒你。")
        case .closedDay:
            language.text("When a place in your plan is closed on the day you go.", "计划里的地方在你去的那天闭馆时提醒你。")
        case .lastService:
            language.text("Unverified times appear only in the app. For a verified last service, tap “Remind me” on the card to get a notification.",
                          "末班时间未确认时，只在 App 里提示。时间确认后，在卡片上点「提醒我」才会收到通知。")
        case .weatherAlert:
            language.text("Official weather warnings where you are going. Shown in the app only.",
                          "目的地的官方天气预警，只在 App 里显示。")
        case .visaStay:
            language.text("Counts the days of your stay against the rule for your passport and warns you before the last allowed day.",
                          "按你护照适用的规则数停留天数，在最后允许的那天之前提醒你。")
        case .flightChange:
            language.text("Changes to a flight in your plan. Shown in the app only.", "计划里航班的变动，只在 App 里显示。")
        case .trainCheck:
            language.text("Before a train in your plan, a reminder to check the ticket and the station.",
                          "计划里的火车出发前，提醒你核对车票和车站。")
        case .leave:
            language.text("A reminder before each place in your plan that has a start time.", "计划里每个有开始时间的地方，提前提醒你出门。")
        }
    }
}

extension LioReminderLevel {
    func name(_ language: LioLanguage) -> String {
        switch self {
        case .off: language.text("Off", "关")
        case .inApp: language.text("In the app", "只在 App 里")
        case .inAppAndNotify: language.text("App and notification", "App 里加通知")
        }
    }

    var identifier: String {
        switch self {
        case .off: "off"
        case .inApp: "app"
        case .inAppAndNotify: "notify"
        }
    }
}
