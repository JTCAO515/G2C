import Foundation
import Observation
#if os(iOS)
import SwiftUI
#endif

extension LioReminderFeature {
    /// `G2CRemindersEnabled` says YES. Off, the host builds no reminder client, the refresh is not mounted and nothing
    /// asks `/v1/trip-reminders` (reminders 787).
    static func enabled(infoValue: Any?) -> Bool { infoValue as? String == "YES" }
    public static var enabledInBuild: Bool { enabled(infoValue: Bundle.main.object(forInfoDictionaryKey: infoKey)) }
}

/// A-8 (#2852): a reminder notification the traveler opened, waiting for the trip home to show its card. Set by the
/// notification centre's delegate, which may run before any screen exists (a cold start from the notification), so it
/// waits here until the home takes it. Only Go2China's own identifiers are kept.
@MainActor @Observable
public final class LioReminderRoute {
    public static let shared = LioReminderRoute()
    public private(set) var pending: String?

    init() {}

    public func open(_ identifier: String) {
        guard identifier.hasPrefix(LioAttractionReminderItem.prefix) else { return }
        pending = identifier
    }

    /// The home took it (or it belongs to no account signed in here).
    func take() -> String? {
        defer { pending = nil }
        return pending
    }
}

/// A-8 (#2852): the server's reminder records for the current trip, read at launch, back in the foreground, on the
/// trip home and when the trip changes (at most every 30 minutes, at once after a change), and scheduled through the
/// one sync. Lives as long as the home; another account's records are dropped when the scope changes.
@MainActor @Observable
final class LioReminderBoard {
    private(set) var records: [LioReminderTrigger] = []
    /// The first read for this account has answered or failed: a notification opened before it can now be matched.
    private(set) var settled = false
    /// Asked for by the trip home when it shows.
    private(set) var wakeups = 0
    /// Moves when a card action changes what the cards show.
    private(set) var revision = 0
    @ObservationIgnored private var gate = LioReminderRefreshGate()
    @ObservationIgnored private var reading = false
    @ObservationIgnored private var segment: String?
    @ObservationIgnored let defaults: UserDefaults
    @ObservationIgnored let center: any LioAttractionReminderCenter

    init(defaults: UserDefaults = .standard, center: any LioAttractionReminderCenter = LioSystemReminderCenter()) {
        self.defaults = defaults
        self.center = center
    }

    /// The board the pages get: none without a client (the build's reminders off).
    static func shown(_ board: LioReminderBoard, client: LioTripReminderClient?) -> LioReminderBoard? {
        client == nil ? nil : board
    }

    func wake() { wakeups += 1 }

    private func use(_ scope: LioAttractionReminderScope) {
        guard segment != scope.segment else { return }
        segment = scope.segment
        records = []
        settled = false
        gate.reset()
    }

    /// Reads the records for the profile's trip when due and syncs. The trip is the current plan when it is one the
    /// server keeps (`source == .chat`, the journey's included); none, nothing is read.
    func refresh(client: LioTripReminderClient, scope: LioAttractionReminderScope, profile: LioTravelProfile,
                 language: LioLanguage, now: Date = .now, rules: LioArrivalRules? = try? LioArrivalRules.bundled()) async {
        use(scope)
        guard !reading else { return }
        guard let trip = profile.serverTrip else { records = []; settled = true; return }
        guard gate.due(now: now, trip: trip.id, version: trip.version) else { return }
        reading = true
        defer { reading = false }
        let settings = LioReminderSettingsStore(defaults: defaults, scope: scope).load()
        let input: LioServerReminderInput
        let outcome = await client.read(tripID: trip.id, kinds: settings.enabledKinds)
        guard segment == scope.segment else { return }
        switch outcome {
        case .read(let reply):
            records = reply.triggers
            input = .records(reply.triggers)
            gate.read(at: now, trip: trip.id, version: trip.version)
        case .off, .nothingEnabled:
            records = []
            input = .records([])
            gate.read(at: now, trip: trip.id, version: trip.version)
        case .invalid:
            // A request this build formed badly: not asked again until the trip changes.
            input = .keep
            gate.read(at: now, trip: trip.id, version: trip.version)
        case .keep, .signInRequired:
            input = .keep
        }
        settled = true
        _ = try? await LioReminderSync(center: center, scope: scope, defaults: defaults)
            .apply(settings: settings, profile: profile, rules: rules, now: now, language: language, server: input)
    }

    // MARK: - Cards

    /// The kinds this build words on a card: the ones the server computes today.
    static let cardKinds: Set<LioReminderKind> = [.bookingRelease, .closedDay]

    /// The cards to show: kinds not turned off, records not put away and not expired, sights the phone knows.
    func cards(scope: LioAttractionReminderScope, now: Date = .now) -> [LioReminderTrigger] {
        _ = revision
        let settings = LioReminderSettingsStore(defaults: defaults, scope: scope).load()
        let dismissed = LioReminderCardChoices(defaults: defaults, scope: scope).dismissed
        return records.filter { trigger in
            guard let kind = trigger.reminderKind, Self.cardKinds.contains(kind), settings.level(kind) != .off,
                  trigger.rule != nil else { return false }
            return trigger.expiresAt > now && !dismissed.contains(trigger.dedupeKey)
        }
    }

    enum ReminderOutcome: Equatable { case set, notAllowed, failed }

    /// "Remind me": a closed day is remembered and set through the sync; a ticket release is set as the traveler's
    /// own booking reminder, the same one the booking page sets.
    func remind(_ trigger: LioReminderTrigger, scope: LioAttractionReminderScope, language: LioLanguage,
                now: Date = .now, profile: LioTravelProfile = .init()) async -> ReminderOutcome {
        defer { revision += 1 }
        switch trigger.reminderKind {
        case .closedDay?:
            LioReminderCardChoices(defaults: defaults, scope: scope).chooseReminder(trigger.dedupeKey)
            let settings = LioReminderSettingsStore(defaults: defaults, scope: scope).load()
            do {
                let result = try await LioReminderSync(center: center, scope: scope, defaults: defaults)
                    .apply(settings: settings, profile: profile, rules: try? LioArrivalRules.bundled(), now: now,
                           language: language, server: .records(records))
                return result == .notAllowed ? .notAllowed : .set
            } catch { return .failed }
        case .bookingRelease?:
            guard let rule = trigger.rule, let visit = LioAttractionBookingRule.day(trigger.day) else { return .failed }
            let scheduler = LioAttractionReminderScheduler(center: center, scope: scope, defaults: defaults)
            guard let request = scheduler.request(for: rule, visit: visit, now: now, language: language) else { return .failed }
            do { return try await scheduler.schedule(request) == .scheduled ? .set : .notAllowed } catch { return .failed }
        default:
            return .failed
        }
    }

    /// Whether the card's notification is waiting.
    func isSet(_ trigger: LioReminderTrigger, scope: LioAttractionReminderScope) async -> Bool {
        guard let id = LioServerReminderPlanner.identifier(trigger, scope: scope) else { return false }
        return await center.pendingIDs().contains(id)
    }

    /// "Got it": the card goes; nothing else changes.
    func dismiss(_ trigger: LioReminderTrigger, scope: LioAttractionReminderScope) {
        LioReminderCardChoices(defaults: defaults, scope: scope).dismiss(trigger.dedupeKey)
        revision += 1
    }

    /// "Not this kind again": the kind's level goes to off; its cards and notifications go with the next sync.
    func mute(_ trigger: LioReminderTrigger, scope: LioAttractionReminderScope, language: LioLanguage,
              now: Date = .now, profile: LioTravelProfile = .init()) async {
        guard let kind = trigger.reminderKind else { return }
        let store = LioReminderSettingsStore(defaults: defaults, scope: scope)
        var settings = store.load()
        settings.set(kind, .off)
        store.save(settings)
        revision += 1
        _ = try? await LioReminderSync(center: center, scope: scope, defaults: defaults)
            .apply(settings: settings, profile: profile, rules: try? LioArrivalRules.bundled(), now: now,
                   language: language, server: .records(records))
    }

    /// The card a notification belongs to, by its identifier.
    func card(for identifier: String, scope: LioAttractionReminderScope, now: Date = .now) -> LioReminderTrigger? {
        cards(scope: scope, now: now).first { LioServerReminderPlanner.identifier($0, scope: scope) == identifier }
    }
}

extension LioTravelProfile {
    /// The current plan's trip on the server, when it has one (`source == .chat`; a template's id is the phone's own).
    var serverTrip: (id: String, version: Int64)? {
        guard let trip = currentTrip, trip.fromServer else { return nil }
        return (trip.id, trip.version)
    }
}

#if os(iOS)
extension EnvironmentValues {
    @Entry var lioReminderBoard: LioReminderBoard?
}

/// A-8 (#2852): reads the server's records at launch, back in the foreground, when the trip home asks and when the
/// current trip changes. Draws nothing. Mounted by the home only with a client (`G2CRemindersEnabled` on).
struct LioReminderRefresher: View {
    let board: LioReminderBoard
    let client: LioTripReminderClient
    let language: LioLanguage
    @Environment(\.scenePhase) private var scenePhase
    @Environment(\.lioReminderScope) private var scope
    @Environment(\.lioToolServices) private var services

    private struct Key: Equatable {
        let active: Bool
        let tripID: String?
        let version: Int64?
        let wakeups: Int
        let segment: String?
    }

    private func profile() -> LioTravelProfile {
        services.get(LioTravelProfileSource.self)?.read(LioTripDay(date: .now)) ?? LioTravelProfile()
    }

    var body: some View {
        let trip = profile().serverTrip
        Color.clear
            .frame(width: 0, height: 0)
            .accessibilityHidden(true)
            .task(id: Key(active: scenePhase == .active, tripID: trip?.id, version: trip?.version,
                          wakeups: board.wakeups, segment: scope?.segment)) {
                guard scenePhase == .active, let scope else { return }
                await board.refresh(client: client, scope: scope, profile: profile(), language: language)
            }
    }
}

/// A-8 (#2852): the reminder proposal cards on the trip home (A-1 §1): only the actions the record offers, never
/// more — open the official page, remind me, got it, not this kind again. Times are Beijing time, with the phone's
/// own beside them when it is elsewhere.
struct LioReminderCards: View {
    let language: LioLanguage
    /// The card a notification opened, drawn out.
    var highlighted: String?
    @Environment(\.lioReminderBoard) private var board
    @Environment(\.lioReminderScope) private var scope
    @Environment(\.lioToolServices) private var services
    @Environment(\.openURL) private var openURL
    @State private var outcome: [String: LioReminderBoard.ReminderOutcome] = [:]

    var body: some View {
        if let board, let scope {
            let cards = board.cards(scope: scope)
            if !cards.isEmpty {
                VStack(alignment: .leading, spacing: LioTheme.Spacing.sm) {
                    ForEach(cards, id: \.dedupeKey) { trigger in card(trigger, board: board, scope: scope) }
                }
                .accessibilityIdentifier("lio.reminder-cards")
            }
        }
    }

    private func profile() -> LioTravelProfile {
        services.get(LioTravelProfileSource.self)?.read(LioTripDay(date: .now)) ?? LioTravelProfile()
    }

    @ViewBuilder
    private func card(_ trigger: LioReminderTrigger, board: LioReminderBoard, scope: LioAttractionReminderScope) -> some View {
        let words = LioReminderCardWords(trigger: trigger, language: language)
        VStack(alignment: .leading, spacing: LioTheme.Spacing.xs) {
            Text(words.title).font(.headline).foregroundStyle(LioTheme.ink)
            Text(words.detail).font(.subheadline).foregroundStyle(LioTheme.inkSecondary)
                .fixedSize(horizontal: false, vertical: true)
            if let line = outcomeLine(outcome[trigger.dedupeKey]) {
                Text(line).font(.footnote).foregroundStyle(LioTheme.inkSecondary)
            }
            ViewThatFits(in: .horizontal) {
                HStack(spacing: LioTheme.Spacing.sm) { buttons(trigger, board: board, scope: scope) }
                VStack(alignment: .leading, spacing: LioTheme.Spacing.xs) { buttons(trigger, board: board, scope: scope) }
            }
        }
        .padding(LioTheme.Spacing.md)
        .frame(maxWidth: .infinity, alignment: .leading)
        .lioCard(RoundedRectangle(cornerRadius: LioTheme.Radius.card, style: .continuous))
        .overlay {
            if highlighted == trigger.dedupeKey {
                RoundedRectangle(cornerRadius: LioTheme.Radius.card, style: .continuous)
                    .stroke(LioTheme.vermilion, lineWidth: 2).allowsHitTesting(false).accessibilityHidden(true)
            }
        }
        .id(trigger.dedupeKey)
        .accessibilityElement(children: .contain)
        .accessibilityIdentifier("lio.reminder-card.\(trigger.dedupeKey)")
    }

    @ViewBuilder
    private func buttons(_ trigger: LioReminderTrigger, board: LioReminderBoard, scope: LioAttractionReminderScope) -> some View {
        if trigger.proposal.contains("open_official"), let url = trigger.rule?.officialChannel.url {
            Button(language.text("Official page", "打开官方页面")) { openURL(url) }
                .buttonStyle(.bordered).lioExternalLink()
                .accessibilityIdentifier("lio.reminder-card.official")
        }
        if trigger.offersReminder, outcome[trigger.dedupeKey] != .set {
            Button(language.text("Remind me", "提醒我")) {
                Task {
                    outcome[trigger.dedupeKey] = await board.remind(trigger, scope: scope, language: language,
                                                                    profile: profile())
                }
            }
            .buttonStyle(.borderedProminent).tint(LioTheme.vermilion)
            .accessibilityIdentifier("lio.reminder-card.remind")
        }
        if trigger.proposal.contains("dismiss") {
            Button(language.text("Got it", "知道了")) { board.dismiss(trigger, scope: scope) }
                .buttonStyle(.bordered)
                .accessibilityIdentifier("lio.reminder-card.dismiss")
        }
        if trigger.proposal.contains("mute_kind") {
            Button(language.text("Not this kind again", "这类不再提醒")) {
                Task { await board.mute(trigger, scope: scope, language: language, profile: profile()) }
            }
            .buttonStyle(.borderless).foregroundStyle(LioTheme.inkSecondary)
            .accessibilityIdentifier("lio.reminder-card.mute")
        }
    }

    private func outcomeLine(_ outcome: LioReminderBoard.ReminderOutcome?) -> String? {
        switch outcome {
        case .set?: language.text("Reminder set on this phone.", "已在这台手机上设好提醒。")
        case .notAllowed?: language.text("Notifications are off for Go2China. Turn them on in iOS Settings.",
                                         "Go2China 的通知没有打开，请在 iOS 设置里打开。")
        case .failed?: language.text("Could not set the reminder. Try again.", "提醒没设成功，请再试一次。")
        case nil: nil
        }
    }
}
#endif

/// The words of a reminder card. Beijing time always; the phone's own time beside it when the phone is in another
/// zone (A-1 §5: cards carry both, notifications Beijing only).
struct LioReminderCardWords: Equatable {
    let title: String
    let detail: String

    init(trigger: LioReminderTrigger, language: LioLanguage, now: Date = .now, local: TimeZone = .current) {
        let rule = trigger.rule
        let name = rule.map { $0.name(language) } ?? trigger.key
        let visit = LioAttractionBookingRule.day(trigger.day).map { LioAttractionReminder.visitText($0, language) } ?? trigger.day
        switch trigger.reminderKind {
        case .closedDay?:
            title = language.text("\(name) is closed on \(visit)", "\(name) \(visit)闭馆")
            detail = language.text("Your trip has it on that day. Check the official rules and pick another day if you can.",
                                   "你的行程这天安排了这里。请以官方为准，能换一天就换一天。")
        default:
            title = language.text("\(name): tickets for \(visit)", "\(name) · \(visit)的门票")
            if let opens = trigger.opensAt, opens > now {
                let when = Self.time(opens, language: language, local: local)
                detail = language.text("Booking opens \(when). Book on the official channel.",
                                       "\(when)开放预约，请到官方渠道预约。")
            } else if trigger.opensAt != nil || trigger.fireAt == nil {
                detail = language.text("Booking is open now. Book on the official channel.", "现在已开放预约，请到官方渠道预约。")
            } else {
                detail = language.text("Booking opens on the first bookable day; the release time is not published.",
                                       "开放预约当天提醒你；官方未公布具体放票时间。")
            }
        }
    }

    /// "12月12日 20:00（北京时间）" and, elsewhere, "· 你那里 13:00".
    static func time(_ date: Date, language: LioLanguage, local: TimeZone) -> String {
        let beijing = LioAttractionBookingRule.calendar
        let parts = beijing.dateComponents([.month, .day, .hour, .minute], from: date)
        let clock = String(format: "%02d:%02d", parts.hour ?? 0, parts.minute ?? 0)
        let day = LioAttractionReminder.visitText(date, language)
        var text = language.text("on \(day) at \(clock) Beijing time", "北京时间\(day) \(clock) ")
        if local.secondsFromGMT(for: date) != beijing.timeZone.secondsFromGMT(for: date) {
            var phone = Calendar(identifier: .gregorian)
            phone.timeZone = local
            let mine = phone.dateComponents([.hour, .minute], from: date)
            let localClock = String(format: "%02d:%02d", mine.hour ?? 0, mine.minute ?? 0)
            text += language.text(" (\(localClock) where you are)", "（你那里 \(localClock)）")
        }
        return text
    }
}
