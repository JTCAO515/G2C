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

/// A-8 (#2852): the same proposal cards at the end of the chat, behind `G2CReminderChatCardsEnabled` (off unless the
/// build says YES). They read the board the trip home reads, so a kind turned off in either place or in Reminders is
/// gone from both. Lio's own replies do not know about them.
enum LioReminderChatCards {
    static let infoKey = "G2CReminderChatCardsEnabled"
    static func enabled(infoValue: Any?) -> Bool { infoValue as? String == "YES" }
    static var enabledInBuild: Bool { enabled(infoValue: Bundle.main.object(forInfoDictionaryKey: infoKey)) }
    /// The chat shows the first few; the trip home has them all.
    static let limit = 2

    /// Under a conversation that has been read and is not waiting for a reply.
    static func shows(enabled: Bool, hasClient: Bool, timelineLoaded: Bool, waitingForReply: Bool) -> Bool {
        enabled && hasClient && timelineLoaded && !waitingForReply
    }

    static func shown(_ cards: [LioReminderTrigger], limit: Int?) -> [LioReminderTrigger] {
        limit.map { Array(cards.prefix(max(0, $0))) } ?? cards
    }
}

/// #2852: what a Lio message says about the reminder kinds the traveler turned off, so Lio does not bring them up.
/// Behind `G2CReminderMutedHeaderEnabled` (off unless the build says YES): off, nothing about them leaves the phone.
public enum LioReminderMutedKinds {
    static let infoKey = "G2CReminderMutedHeaderEnabled"
    static func enabled(infoValue: Any?) -> Bool { infoValue as? String == "YES" }

    static var enabledInBuild: Bool {
        LioReminderFeature.enabledInBuild && enabled(infoValue: Bundle.main.object(forInfoDictionaryKey: infoKey))
    }

    @MainActor public static func provider(account: UUID, messageDirectory: URL,
                                           isCurrent: @escaping @MainActor () -> Bool) -> (@MainActor () -> [String])? {
        provider(account: account, messageDirectory: messageDirectory, isCurrent: isCurrent,
                 enabled: enabledInBuild, defaults: .standard)
    }

    /// Read the account's choices after the bearer wait, including on retries. A missing or unreadable
    /// choice omits the optional header without preventing the message itself.
    @MainActor static func provider(account: UUID, messageDirectory: URL, isCurrent: @escaping @MainActor () -> Bool,
                                    enabled: Bool, defaults: UserDefaults) -> (@MainActor () -> [String])? {
        guard enabled, UUID(uuidString: messageDirectory.lastPathComponent) == account else { return nil }
        let consent = LioConsentStore(directory: LioConsentStore.storageDirectory(inMessageDirectory: messageDirectory))
        let settings = LioReminderSettingsStore(defaults: defaults, scope: .init(account: account.uuidString))
        return {
            guard isCurrent() else { return [] }
            do {
                guard try consent.load()?.sharesMutedReminders == true else { return [] }
            } catch { return [] }
            return settings.load().mutedKinds.map(\.key)
        }
    }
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
    /// A-7 (#2851): the server's words for `records`, when the last read asked for them.
    private var serverTexts: [String: LioReminderServerText] = [:]

    /// Choose card text at display time. The server knows Beijing time only.
    func serverText(for trigger: LioReminderTrigger, language: LioLanguage, now: Date = .now,
                    local: TimeZone = .current) -> (title: String, body: String)? {
        guard records.contains(trigger), let text = serverTexts[trigger.dedupeKey],
              text.language == LioReminderServerText.code(language) else { return nil }
        if let opens = trigger.opensAt, opens <= now { return nil }
        // For an unverified service only the planned departure is known (validated against expires_at).
        // The .1 fallback has no clock. Keep the .2 warning and label the traveler's own departure separately.
        if trigger.reminderKind == .lastService, trigger.variant == "unverified",
           let clock = LioReminderCardWords.localClock(trigger.expiresAt, language: language, local: local) {
            let departure = LioTripLocaleCopy.pick(
                language,
                en: "Your planned departure in local time is \(clock).",
                zh: "按你当地的时间，计划于 \(clock) 出发。",
                fr: "Votre départ prévu en heure locale est à \(clock).",
                ja: "現地時間での出発予定は \(clock) です。",
                ru: "Ваше плановое отправление по местному времени: \(clock).",
                es: "Tu salida prevista en hora local es a las \(clock).",
                ko: "현지 시간 기준 출발 예정 시각은 \(clock)입니다.",
                de: "Deine geplante Abfahrt in Ortszeit ist um \(clock) Uhr."
            )
            return (text.title, text.body + "\n" + departure)
        }
        if let time = trigger.opensAt ?? trigger.lastServiceTime,
           local.secondsFromGMT(for: time) != LioAttractionBookingRule.calendar.timeZone.secondsFromGMT(for: time) {
            return nil
        }
        return (text.title, text.body)
    }
    /// A-6 (#2850): the records the phone computes itself (the train check), kept apart from the server's.
    private(set) var localRecords: [LioReminderTrigger] = []
    /// The first read for this account has answered or failed: a notification opened before it can now be matched.
    private(set) var settled = false
    /// Asked for by the trip home when it shows.
    private(set) var wakeups = 0
    /// Moves when a card action changes what the cards show.
    private(set) var revision = 0
    @ObservationIgnored private var gate = LioReminderRefreshGate()
    /// The read running now, owned by the board so a view task ending does not cancel it (#2949 review B2).
    @ObservationIgnored private var running: Task<Void, Never>?
    /// The newest request that came while a read was running; read once that one ends.
    @ObservationIgnored private var waiting: (Request, LioBookingIntent.Refresh)?
    private var segment: String?
    private var currentTrip: LioTravelProfile.Trip?
    private var recordsTrip: LioTravelProfile.Trip?
    @ObservationIgnored private var missingDetails = Set<String>()
    /// An outage keeps the last good response, but only its own trip and version can use it.
    private var currentRecords: [LioReminderTrigger] {
        recordsTrip != nil && recordsTrip == currentTrip ? records : []
    }
    @ObservationIgnored private var currentClient: LioTripReminderClient?
    @ObservationIgnored private var readTrip: (@MainActor () -> LioTravelProfile.Trip?)?
    @ObservationIgnored let defaults: UserDefaults
    @ObservationIgnored let center: any LioAttractionReminderCenter

    // The settings page can be presented outside the trip tab. Each visible kind has
    // an in-memory identity so a round trip through Off cannot revive an older tap.
    private var decisions: [LioReminderKind: UUID] = [:]

    func decision(for trigger: LioReminderTrigger) -> UUID? {
        trigger.reminderKind.flatMap { decisions[$0] }
    }

    private static let openBoards = NSHashTable<LioReminderBoard>.weakObjects()

    init(defaults: UserDefaults = .standard, center: any LioAttractionReminderCenter = LioSystemReminderCenter()) {
        self.defaults = defaults
        self.center = center
        Self.openBoards.add(self)
    }

    static func levelChanged(_ kind: LioReminderKind, muted: Bool, in store: LioReminderSettingsStore) {
        for board in openBoards.allObjects where board.defaults === store.defaults && board.segment == store.scope.segment {
            board.decisions[kind] = UUID()
            guard muted else { continue }
            if kind == .bookingRelease { LioBookingIntent.invalidate(in: board.center, scope: store.scope) }
            for (id, outcome) in board.outcomes where outcome == .set
                && LioServerReminderPlanner.kind(of: id, scope: store.scope) == kind {
                board.outcomes.removeValue(forKey: id)
            }
        }
    }

    /// The board the pages get: none without a client (the build's reminders off).
    static func shown(_ board: LioReminderBoard, client: LioTripReminderClient?) -> LioReminderBoard? {
        client == nil ? nil : board
    }

    func wake() { wakeups += 1 }

    struct Request {
        let client: LioTripReminderClient
        let scope: LioAttractionReminderScope
        let profile: LioTravelProfile
        let language: LioLanguage
        var readTrip: (@MainActor () -> LioTravelProfile.Trip?)?
        var missingDetails: Set<String> = []
    }

    /// Asks for a read. One read runs at a time, in a task the board owns; a request that comes while one runs is
    /// kept (the newest wins) and read when it ends, so none is dropped.
    func request(_ request: Request) {
        // Invalidate an in-flight tap as soon as the selection changes, even if a read is still queued.
        select(request.scope, trip: request.profile.currentTrip, client: request.client, readTrip: request.readTrip,
               missingDetails: request.missingDetails)
        waiting = (request, LioBookingIntent.Refresh(center: center, scope: request.scope))
        guard running == nil else { return }
        running = Task { [weak self] in
            while let self, let (next, refresh) = self.waiting {
                self.waiting = nil
                await self.refresh(client: next.client, scope: next.scope, profile: next.profile,
                                   language: next.language, readTrip: next.readTrip, bookingRefresh: refresh,
                                   missingDetails: next.missingDetails)
            }
            self?.running = nil
        }
    }

    private func select(_ scope: LioAttractionReminderScope, trip: LioTravelProfile.Trip?, client: LioTripReminderClient,
                        readTrip: (@MainActor () -> LioTravelProfile.Trip?)?, missingDetails: Set<String>) {
        self.missingDetails = missingDetails
        currentClient = client
        self.readTrip = readTrip
        if currentTrip != trip || segment != scope.segment { outcomes.removeAll() }
        if currentTrip != trip {
            currentTrip = trip
            localRecords = []
            gate.reset()
        }
        guard segment != scope.segment else { return }
        segment = scope.segment
        decisions = Dictionary(uniqueKeysWithValues: Self.cardKinds.map { ($0, UUID()) })
        recordsTrip = nil
        records = []
        serverTexts = [:]
        localRecords = []
        settled = false
        gate.reset()
    }

    private func matches(_ scope: LioAttractionReminderScope, trip: LioTravelProfile.Trip?) -> Bool {
        segment == scope.segment && currentClient?.isCurrentSession == true && currentTrip == trip
            && (readTrip == nil || readTrip?() == trip)
    }

    private func sync(for scope: LioAttractionReminderScope, client: LioTripReminderClient) -> LioReminderSync {
        LioReminderSync(center: center, scope: scope, defaults: defaults, sessionIsCurrent: { client.isCurrentSession })
    }

    /// Works out the phone's own records, reads the server's records for the profile's trip when due, and syncs. The
    /// trip is the current plan when it is one the server keeps (`source == .chat`, the journey's included); none,
    /// nothing is read. The sync runs on every refresh, a read or not, so the phone's own notifications (the train
    /// check) follow the trip without a server trip; with no new read it keeps what the last read set (`.keep`).
    func refresh(client: LioTripReminderClient, scope: LioAttractionReminderScope, profile: LioTravelProfile,
                 language: LioLanguage, now: Date = .now, rules: LioArrivalRules? = try? LioArrivalRules.bundled(),
                 readTrip: (@MainActor () -> LioTravelProfile.Trip?)? = nil,
                 bookingRefresh: LioBookingIntent.Refresh? = nil, missingDetails: Set<String> = []) async {
        let refresh = bookingRefresh ?? LioBookingIntent.Refresh(center: center, scope: scope)
        select(scope, trip: profile.currentTrip, client: client, readTrip: readTrip, missingDetails: missingDetails)
        let isCurrent: @MainActor () -> Bool = { [self] in
            client.isCurrentSession && matches(scope, trip: profile.currentTrip)
                && self.missingDetails == missingDetails && !refresh.wasWithdrawn(profile.currentTrip)
        }
        guard isCurrent() else { return }
        localRecords = Self.local(profile: profile, now: now)
        let store = LioReminderSettingsStore(defaults: defaults, scope: scope)
        var input = LioServerReminderInput.keep
        if let trip = profile.serverTrip {
            if gate.due(now: now, trip: trip.id, version: trip.version) {
                var outcome = await client.read(tripID: trip.id, kinds: store.load().enabledKinds, language: language)
                guard isCurrent() else { return }
                // TRIP-REMINDERS.1: retry a version mismatch once. A null version means no accessible trip.
                if case .read(let reply) = outcome, let version = reply.tripVersion, version != trip.version {
                    recordsTrip = nil
                    outcome = await client.read(tripID: trip.id, kinds: store.load().enabledKinds, language: language)
                    guard isCurrent() else { return }
                }
                guard outcome != .signInRequired else { return }
                switch outcome {
                case .read(let reply):
                    if let version = reply.tripVersion, version != trip.version { break }
                    recordsTrip = profile.currentTrip
                    records = reply.triggers
                    serverTexts = reply.texts
                    input = .records(reply.triggers)
                    gate.read(at: now, trip: trip.id, version: trip.version)
                case .off, .nothingEnabled:
                    records = []
                    input = .records([])
                    gate.read(at: now, trip: trip.id, version: trip.version)
                case .invalid:
                    // A request this build formed badly: not asked again until the trip changes.
                    gate.read(at: now, trip: trip.id, version: trip.version)
                case .keep, .signInRequired:
                    break
                }
            }
        } else {
            records = []
        }
        settled = true
        let sync = sync(for: scope, client: client)
        _ = await LioReminderSyncLine.run {
            // The traveler can mute a kind while the read or an earlier sync is in flight.
            guard isCurrent() else { return }
            _ = try? await sync.apply(settings: store.load(), profile: profile, rules: rules, now: now,
                                      language: language, server: input, bookingRefresh: refresh,
                                      missingDetails: missingDetails, isCurrent: isCurrent)
            // The booking page can cancel or reset an ID between server reads. Only clear
            // outdated presence claims, never a permission error, an unknown result or a newer action.
            guard isCurrent() else { return }
            let feedback = self.outcomes.filter { $0.value == .set || $0.value == .notSet }
            guard !feedback.isEmpty else { return }
            let pending = await self.center.pendingIDs()
            guard isCurrent() else { return }
            for (id, previous) in feedback where self.outcomes[id] == previous {
                let waiting = pending.contains(id) && !refresh.cancelled.contains(id)
                if (previous == .set) != waiting { self.outcomes.removeValue(forKey: id) }
            }
        }
    }

    // MARK: - Cards

    /// The kinds this build words on a card: the ones the server computes today, and the phone's train check.
    static let cardKinds: Set<LioReminderKind> = [.bookingRelease, .closedDay, .lastService, .weatherAlert, .trainCheck]

    /// The phone's own records for this profile (A-6): the train check, when the arrival number is a train.
    static func local(profile: LioTravelProfile, now: Date) -> [LioReminderTrigger] {
        LioTravelNumberReminders.trainCheck(profile: profile, now: now).map { [$0] } ?? []
    }

    /// The cards to show: kinds not turned off, records not put away and not expired, sights the phone knows.
    func cards(scope: LioAttractionReminderScope, now: Date = .now) -> [LioReminderTrigger] {
        guard matches(scope, trip: currentTrip) else { return [] }
        _ = revision
        let settings = LioReminderSettingsStore(defaults: defaults, scope: scope).load()
        let dismissed = LioReminderCardChoices(defaults: defaults, scope: scope).dismissed
        return (currentRecords + localRecords).filter { trigger in
            guard let kind = trigger.reminderKind, Self.cardKinds.contains(kind), settings.level(kind) != .off else {
                return false
            }
            // A booking or closed-day card is about a sight this phone knows; a weather warning is about a place's
            // weather and carries its own words; a train check is the traveller's own number and 12306.
            switch kind {
            case .weatherAlert: guard trigger.weather != nil else { return false }
            case .lastService, .trainCheck: break
            default: guard trigger.rule != nil else { return false }
            }
            return trigger.expiresAt > now && !dismissed.contains(trigger.dismissKey)
        }
    }

    /// The official page a card's "Official page" opens: the sight's channel, or 12306 for a train check.
    static func officialURL(_ trigger: LioReminderTrigger) -> URL? {
        if let url = trigger.rule?.officialChannel.url { return url }
        guard trigger.reminderKind == .trainCheck else { return nil }
        return trigger.sources.first.flatMap { URL(string: $0.url) }
    }

    /// `notSet`: the sync ran but the notification is not waiting (its time has passed, or the phone's slots are full).
    enum ReminderOutcome: Equatable { case setting, set, notAllowed, notSet, failed }

    private var outcomes: [String: ReminderOutcome] = [:]
    private var setting: [String: UUID] = [:]

    func outcome(for trigger: LioReminderTrigger, scope: LioAttractionReminderScope) -> ReminderOutcome? {
        guard segment == scope.segment, currentClient?.isCurrentSession == true,
              let id = LioServerReminderPlanner.identifier(trigger, scope: scope) else { return nil }
        if let pending = setting[id], pending == decision(for: trigger) { return .setting }
        return outcomes[id]
    }

    /// "Remind me": a closed day is remembered and set through the sync; a ticket release is set as the traveler's
    /// own booking reminder, the same one the booking page sets.
    func remind(_ trigger: LioReminderTrigger, scope: LioAttractionReminderScope, language: LioLanguage,
                now: Date = .now, profile: LioTravelProfile? = nil, presented: UUID? = nil) async -> ReminderOutcome {
        let trip = currentTrip
        guard let client = currentClient, profile == nil || profile?.currentTrip == trip,
              let action = presented ?? decision(for: trigger) else { return .failed }
        let isCurrent: @MainActor () -> Bool = { [self] in
            client.isCurrentSession && currentTrip == trip && action == decision(for: trigger)
                && cards(scope: scope, now: now).contains(trigger)
        }
        guard isCurrent(), trigger.offersReminder,
              let id = LioServerReminderPlanner.identifier(trigger, scope: scope) else { return .failed }
        guard setting[id] != action else { return .setting }
        setting[id] = action
        defer {
            // An explicit tap after re-enabling can start before the old callback returns.
            if setting[id] == action { setting.removeValue(forKey: id); revision += 1 }
        }
        outcomes.removeValue(forKey: id)
        // Keep the same cancellation marker through the final pending read, even after the
        // scheduler has handed the request over to the traveler.
        let booking = trigger.reminderKind == .bookingRelease ? LioBookingIntent.current(id, in: center) : nil
        var result = await schedule(trigger, scope: scope, client: client, language: language, now: now,
                                    profile: profile, isCurrent: isCurrent)
        guard isCurrent() else { return .failed }
        // A handover may have used a snapshot taken before the booking page cancelled the same ID.
        // Only confirm what is still waiting, and never retry an absent or ambiguous write.
        if result == .set {
            let pending = await isSet(trigger, scope: scope)
            guard isCurrent() else { return .failed }
            if !pending { result = .notSet }
        }
        if booking?.superseded == true { return .notSet }
        if booking?.cancelled == true { result = .notSet }
        outcomes[id] = result
        return result
    }

    private func schedule(_ trigger: LioReminderTrigger, scope: LioAttractionReminderScope, client: LioTripReminderClient,
                          language: LioLanguage, now: Date, profile: LioTravelProfile?,
                          isCurrent: @escaping @MainActor () -> Bool) async -> ReminderOutcome {
        switch trigger.reminderKind {
        case .closedDay?, .lastService?:
            let sync = sync(for: scope, client: client)
            let refresh = LioBookingIntent.Refresh(center: center, scope: scope)
            let result = await LioReminderSyncLine.run { [self] () async -> LioReminderSync.Outcome? in
                guard isCurrent() else { return nil }
                let settings = LioReminderSettingsStore(defaults: defaults, scope: scope).load()
                if trigger.reminderKind == .closedDay {
                    LioReminderCardChoices(defaults: defaults, scope: scope).chooseReminder(trigger.dedupeKey)
                }
                return try? await sync.apply(settings: settings, profile: profile ?? .init(), rules: try? LioArrivalRules.bundled(),
                                             now: now, language: language, server: .records(currentRecords),
                                             requestedLastService: trigger.reminderKind == .lastService ? trigger.dedupeKey : nil,
                                             bookingRefresh: refresh, isCurrent: isCurrent)
            }
            guard let result else { return .failed }
            return result == .notAllowed ? .notAllowed : .set
        case .bookingRelease?:
            guard let rule = trigger.rule, let visit = LioAttractionBookingRule.day(trigger.day) else { return .failed }
            let scheduler = LioAttractionReminderScheduler(center: center, scope: scope, defaults: defaults)
            guard let request = scheduler.request(for: rule, visit: visit, now: now, language: language) else { return .failed }
            do {
                switch try await scheduler.schedule(request, isCurrent: { client.isCurrentSession }, cardIsCurrent: isCurrent) {
                case .scheduled: return .set
                case .notAllowed: return .notAllowed
                case .full: return .notSet
                case .off: return .failed
                }
            } catch { return .failed }
        default:
            return .failed
        }
    }

    /// Whether the card's notification is waiting.
    func isSet(_ trigger: LioReminderTrigger, scope: LioAttractionReminderScope) async -> Bool {
        guard let id = LioServerReminderPlanner.identifier(trigger, scope: scope) else { return false }
        return await center.pendingIDs().contains(id)
    }

    /// A button may still be on screen when the traveler changes settings elsewhere.
    func officialPage(_ trigger: LioReminderTrigger, scope: LioAttractionReminderScope, now: Date = .now) -> URL? {
        guard trigger.proposal.contains("open_official"), cards(scope: scope, now: now).contains(trigger) else { return nil }
        return Self.officialURL(trigger)
    }

    /// "Got it": the card goes; nothing else changes.
    func dismiss(_ trigger: LioReminderTrigger, scope: LioAttractionReminderScope) {
        guard trigger.proposal.contains("dismiss"), matches(scope, trip: currentTrip),
              (currentRecords + localRecords).contains(trigger), let kind = trigger.reminderKind,
              LioReminderSettingsStore(defaults: defaults, scope: scope).load().level(kind) != .off else { return }
        LioReminderCardChoices(defaults: defaults, scope: scope).dismiss(trigger.dismissKey)
        revision += 1
    }

    /// The reminders the traveler set themselves that "Not this kind again" would cancel (#2954): a closed day's
    /// chosen with "Remind me", and a ticket release's set on the card or the booking page.
    func handSet(_ trigger: LioReminderTrigger, scope: LioAttractionReminderScope) async -> Int {
        await LioReminderSyncLine.run { [self] in await handSetIDs(trigger.reminderKind, scope: scope).count }
    }

    /// Count only after the preceding sync has finished saving its ledger. Keep the exact
    /// IDs for confirmation: the same count can refer to different manual bookings.
    private func handSetIDs(_ kind: LioReminderKind?, scope: LioAttractionReminderScope) async -> Set<String> {
        let pending = await center.pendingIDs()
        let ledger = LioServerReminderLedger(defaults: defaults, scope: scope).load()
        switch kind {
        case .closedDay?, .lastService?:
            return pending.filter { ledger[$0] != nil && LioServerReminderPlanner.kind(of: $0, scope: scope) == kind }
        case .bookingRelease?:
            return pending.filter { id in
                guard let item = LioAttractionReminderItem(id: id) else { return false }
                return !LioReminderPlanner.owns(id, scope: scope) && item.account == scope.segment
                    && item.rule != nil && ledger[id] == nil
            }
        default:
            return []
        }
    }

    struct MutePrompt: Equatable {
        let scope: LioAttractionReminderScope
        let trigger: LioReminderTrigger
        fileprivate let decision: UUID
        fileprivate let ids: Set<String>
        // Holding the scheduler's existing intents lets a cancel + reset of the same ID
        // invalidate the confirmation without persisting a new version or observing other IDs.
        fileprivate let bookings: [String: LioBookingIntent]
        var count: Int { ids.count }

        static func == (lhs: Self, rhs: Self) -> Bool {
            lhs.scope == rhs.scope && lhs.trigger == rhs.trigger && lhs.decision == rhs.decision && lhs.ids == rhs.ids
                && lhs.bookings.count == rhs.bookings.count
                && lhs.bookings.allSatisfy { rhs.bookings[$0.key] === $0.value }
        }
    }

    /// Evaluate the clock again after each wait. The card must still be live when
    /// presenting a prompt or committing a preference, including at the exact expiry.
    func requestMute(_ trigger: LioReminderTrigger, scope: LioAttractionReminderScope,
                     confirming: MutePrompt? = nil, presented: UUID? = nil,
                     now: @autoclosure @escaping @MainActor () -> Date = .now) async -> MutePrompt? {
        guard let client = currentClient, trigger.proposal.contains("mute_kind"),
              let action = confirming?.decision ?? presented ?? decision(for: trigger) else { return nil }
        let isCurrent: @MainActor () -> Bool = { [self] in
            client.isCurrentSession && action == decision(for: trigger) && cards(scope: scope, now: now()).contains(trigger)
        }
        guard isCurrent() else { return nil }
        return await LioReminderSyncLine.run { [self] in
            guard isCurrent() else { return nil }
            let ids = await handSetIDs(trigger.reminderKind, scope: scope)
            guard isCurrent() else { return nil }
            if !ids.isEmpty {
                let bookings = trigger.reminderKind == .bookingRelease
                    ? Dictionary(uniqueKeysWithValues: ids.map { ($0, LioBookingIntent.current($0, in: center)) }) : [:]
                let current = MutePrompt(scope: scope, trigger: trigger, decision: action, ids: ids, bookings: bookings)
                guard current == confirming else { return current }
            } else if confirming != nil {
                // The pending items named by the old dialog are gone. Do not apply its answer.
                return nil
            }
            await applyMute(trigger, scope: scope, client: client)
            return nil
        }
    }

    /// Already confirmed by the traveler. A change of trip during cancellation does not undo the preference.
    func mute(_ trigger: LioReminderTrigger, scope: LioAttractionReminderScope, language: LioLanguage,
              now: @autoclosure @escaping @MainActor () -> Date = .now, profile: LioTravelProfile = .init()) async {
        guard let client = currentClient, trigger.proposal.contains("mute_kind"), let action = decision(for: trigger),
              cards(scope: scope, now: now()).contains(trigger) else { return }
        await LioReminderSyncLine.run { [self] in
            guard client.isCurrentSession, action == decision(for: trigger),
                  cards(scope: scope, now: now()).contains(trigger) else { return }
            await applyMute(trigger, scope: scope, client: client)
        }
    }

    private func applyMute(_ trigger: LioReminderTrigger, scope: LioAttractionReminderScope,
                           client: LioTripReminderClient) async {
        guard let kind = trigger.reminderKind else { return }
        LioReminderSettingsStore(defaults: defaults, scope: scope).edit { $0.set(kind, .off) }
        for card in records where card.reminderKind == kind {
            if let id = LioServerReminderPlanner.identifier(card, scope: scope) { outcomes.removeValue(forKey: id) }
        }
        revision += 1
        await sync(for: scope, client: client).cancel(kind)
    }

    /// "Ask Lio" only prefills the composer. The card may have been muted or replaced since it was drawn.
    func askAbout(_ trigger: LioReminderTrigger, scope: LioAttractionReminderScope, language: LioLanguage,
                  now: Date = .now, draft: (String) -> Void) {
        guard trigger.proposal.contains("review_change"), cards(scope: scope, now: now).contains(trigger),
              let text = trigger.adjustmentDraft(language) else { return }
        draft(text)
    }

    /// The card a notification belongs to, by its identifier.
    func card(for identifier: String, scope: LioAttractionReminderScope, now: Date = .now) -> LioReminderTrigger? {
        cards(scope: scope, now: now).first { LioServerReminderPlanner.identifier($0, scope: scope) == identifier }
    }
}

/// Every reminder sync on this phone, one after another (#2949 review 5): the settings page and the board both
/// read the pending notifications, change them and write the ledger; run together, the later ledger write would lose
/// the earlier one's notifications.
@MainActor enum LioReminderSyncLine {
    private static var last: Task<Void, Never>?
    @TaskLocal private static var inLine = false

    /// A standalone apply needs the same exclusion as a card tap. Board actions already hold
    /// the line across their preference reads and writes and cannot enqueue behind themselves.
    static func apply<T: Sendable>(_ work: @escaping @MainActor () async throws -> T) async throws -> T {
        if inLine { return try await work() }
        return try await run { () async -> Result<T, any Error> in
            do { return .success(try await work()) }
            catch { return .failure(error) }
        }.get()
    }

    static func run<T: Sendable>(_ work: @escaping @MainActor () async -> T) async -> T {
        let previous = last
        let task = Task { @MainActor in
            await previous?.value
            return await $inLine.withValue(true) { await work() }
        }
        last = Task { _ = await task.value }
        return await task.value
    }
}

/// The travel profile a reminder sync uses: the trip home's, with the account's passport country, the same as the
/// Reminders page (`LioRemindersView.currentProfile`).
enum LioReminderProfile {
    @MainActor static func read(_ services: LioToolServices, nationality: String) -> LioTravelProfile {
        (services.get(LioTravelProfileSource.self)?.read(LioTripDay(date: .now)) ?? LioTravelProfile())
            .withNationality(nationality)
    }
}

/// An official weather warning on a card (A-4 #2848, #2852): the kind and colour the server read, the warning's
/// own Chinese headline and who issued it. Words as JT settled them (reminders 874).
struct LioWeatherWarning: Equatable, Sendable {
    let event: String
    let color: String
    let headline: String
    let issuer: String

    func eventName(_ language: LioLanguage) -> String {
        switch event {
        case "typhoon":
            LioTripLocaleCopy.pick(language, en: "typhoon", zh: "台风", fr: "typhon", ja: "台風", ru: "тайфуне", es: "tifón", ko: "태풍", de: "Taifun")
        case "rainstorm":
            LioTripLocaleCopy.pick(language, en: "rainstorm", zh: "暴雨", fr: "fortes pluies", ja: "豪雨", ru: "ливне", es: "tormenta", ko: "호우", de: "Starkregen")
        case "snowstorm":
            LioTripLocaleCopy.pick(language, en: "snowstorm", zh: "暴雪", fr: "tempête de neige", ja: "大雪", ru: "снегопаде", es: "nevada intensa", ko: "폭설", de: "Schneesturm")
        case "cold_wave":
            LioTripLocaleCopy.pick(language, en: "cold wave", zh: "寒潮", fr: "vague de froid", ja: "寒波", ru: "похолодании", es: "ola de frío", ko: "한파", de: "Kältewelle")
        case "gale":
            LioTripLocaleCopy.pick(language, en: "gale", zh: "大风", fr: "coup de vent", ja: "強風", ru: "сильном ветре", es: "vendaval", ko: "강풍", de: "Sturm")
        case "sandstorm":
            LioTripLocaleCopy.pick(language, en: "sandstorm", zh: "沙尘暴", fr: "tempête de sable", ja: "砂嵐", ru: "песчаной буре", es: "tormenta de arena", ko: "황사 폭풍", de: "Sandsturm")
        case "high_temperature":
            LioTripLocaleCopy.pick(language, en: "high heat", zh: "高温", fr: "forte chaleur", ja: "高温", ru: "жаре", es: "calor intenso", ko: "폭염", de: "Hitze")
        case "lightning":
            LioTripLocaleCopy.pick(language, en: "lightning", zh: "雷电", fr: "orages", ja: "雷", ru: "грозе", es: "tormenta eléctrica", ko: "낙뢰", de: "Gewitter")
        case "hail":
            LioTripLocaleCopy.pick(language, en: "hail", zh: "冰雹", fr: "grêle", ja: "ひょう", ru: "граде", es: "granizo", ko: "우박", de: "Hagel")
        case "fog":
            LioTripLocaleCopy.pick(language, en: "fog", zh: "大雾", fr: "brouillard", ja: "濃霧", ru: "тумане", es: "niebla", ko: "짙은 안개", de: "Nebel")
        case "sand_dust":
            LioTripLocaleCopy.pick(language, en: "blowing sand", zh: "沙尘", fr: "poussière de sable", ja: "砂塵", ru: "пыльной буре", es: "polvo y arena", ko: "황사", de: "Sand und Staub")
        default:
            LioTripLocaleCopy.pick(language, en: "weather", zh: "天气", fr: "météo", ja: "天候", ru: "погоде", es: "tiempo", ko: "기상", de: "Wetter")
        }
    }

    /// The warning's level colour in words; empty for a colour this build does not know.
    private func colorName(_ language: LioLanguage) -> String {
        switch color {
        case "yellow":
            LioTripLocaleCopy.pick(language, en: "Yellow", zh: "黄色", fr: "jaune", ja: "黄", ru: "жёлтый", es: "amarilla", ko: "황색", de: "Gelb")
        case "amber":
            LioTripLocaleCopy.pick(language, en: "Amber", zh: "琥珀色", fr: "ambre", ja: "琥珀", ru: "янтарный", es: "ámbar", ko: "호박색", de: "Bernstein")
        case "orange":
            LioTripLocaleCopy.pick(language, en: "Orange", zh: "橙色", fr: "orange", ja: "橙", ru: "оранжевый", es: "naranja", ko: "주황색", de: "Orange")
        case "red":
            LioTripLocaleCopy.pick(language, en: "Red", zh: "红色", fr: "rouge", ja: "赤", ru: "красный", es: "roja", ko: "적색", de: "Rot")
        case "purple":
            LioTripLocaleCopy.pick(language, en: "Purple", zh: "紫色", fr: "violet", ja: "紫", ru: "фиолетовый", es: "morada", ko: "보라색", de: "Violett")
        case "black":
            LioTripLocaleCopy.pick(language, en: "Black", zh: "黑色", fr: "noir", ja: "黒", ru: "чёрный", es: "negra", ko: "흑색", de: "Schwarz")
        default:
            ""
        }
    }

    /// The level written on the card: "黄色预警" / "Yellow warning".
    func badge(_ language: LioLanguage) -> String {
        let level = colorName(language)
        if level.isEmpty {
            return LioTripLocaleCopy.pick(
                language,
                en: "Weather warning",
                zh: "气象预警",
                fr: "Alerte météo",
                ja: "気象警報",
                ru: "Погодное предупреждение",
                es: "Aviso meteorológico",
                ko: "기상 특보",
                de: "Wetterwarnung"
            )
        }
        return LioTripLocaleCopy.pick(
            language,
            en: "\(level) warning",
            zh: "\(level)预警",
            fr: "Alerte \(level)",
            ja: "\(level)警報",
            ru: "Предупреждение (\(level))",
            es: "Alerta \(level)",
            ko: "\(level) 특보",
            de: "Warnstufe \(level)"
        )
    }

    /// "黄色暴雨预警 · 12月11日" / "Yellow rainstorm warning · 11 Dec".
    func title(date: String, language: LioLanguage) -> String {
        let level = colorName(language), hazard = eventName(language)
        let english = level.isEmpty ? hazard.prefix(1).uppercased() + hazard.dropFirst() : "\(level) \(hazard)"
        return LioTripLocaleCopy.pick(
            language,
            en: "\(english) warning · \(date)",
            zh: "\(level)\(hazard)预警 · \(date)",
            fr: level.isEmpty ? "Alerte \(hazard) · \(date)" : "Alerte \(level) (\(hazard)) · \(date)",
            ja: level.isEmpty ? "\(hazard)警報 · \(date)" : "\(hazard)\(level)警報 · \(date)",
            ru: level.isEmpty ? "Предупреждение о \(hazard) · \(date)" : "Предупреждение о \(hazard) (\(level)) · \(date)",
            es: level.isEmpty ? "Aviso de \(hazard) · \(date)" : "Alerta \(level) por \(hazard) · \(date)",
            ko: level.isEmpty ? "\(hazard) 특보 · \(date)" : "\(hazard) \(level) 특보 · \(date)",
            de: level.isEmpty ? "\(hazard)-Warnung · \(date)" : "\(hazard)-Warnung (\(level)) · \(date)"
        )
    }

    func detail(_ language: LioLanguage) -> String {
        let check = LioTripLocaleCopy.pick(
            language,
            en: "Check the latest warning before you go.",
            zh: "出发前请再看一眼最新预警。",
            fr: "Vérifiez la dernière alerte avant de partir.",
            ja: "出発前に最新の警報をご確認ください。",
            ru: "Проверьте последнее предупреждение перед выходом.",
            es: "Revisa el aviso más reciente antes de salir.",
            ko: "출발 전 최신 특보를 다시 확인하세요.",
            de: "Prüfe vor dem Aufbruch die aktuellste Warnung."
        )
        let source = issuer == "QWeather"
            ? LioTripLocaleCopy.pick(
                language,
                en: "Via QWeather.",
                zh: "经和风天气发布。",
                fr: "Via QWeather.",
                ja: "QWeather 経由で配信。",
                ru: "Через QWeather.",
                es: "A través de QWeather.",
                ko: "QWeather 제공.",
                de: "Über QWeather."
            )
            : LioTripLocaleCopy.pick(
                language,
                en: "Issued by \(issuer), via QWeather.",
                zh: "\(issuer)发布（经和风天气）。",
                fr: "Publié par \(issuer), via QWeather.",
                ja: "\(issuer)発表（QWeather 経由）。",
                ru: "Выпущено: \(issuer) (через QWeather).",
                es: "Emitido por \(issuer), vía QWeather.",
                ko: "\(issuer) 발표(QWeather 제공).",
                de: "Herausgegeben von \(issuer), über QWeather."
            )
        return LioTripLocaleCopy.pick(
            language,
            en: "Official wording (Chinese): \(headline)\n\(source) \(check)",
            zh: "\(headline)\n\(source)\(check)",
            fr: "Texte officiel (chinois) : \(headline)\n\(source) \(check)",
            ja: "公式発表（中国語）：\(headline)\n\(source)\(check)",
            ru: "Официальный текст (китайский): \(headline)\n\(source) \(check)",
            es: "Texto oficial (chino): \(headline)\n\(source) \(check)",
            ko: "공식 문구(중국어): \(headline)\n\(source) \(check)",
            de: "Offizieller Wortlaut (Chinesisch): \(headline)\n\(source) \(check)"
        )
    }

    /// What "Ask Lio" puts in the message box.
    func draft(day: String, language: LioLanguage) -> String {
        let date = LioAttractionBookingRule.day(day).map { LioAttractionReminder.visitText($0, language) } ?? day
        return LioTripLocaleCopy.pick(
            language,
            en: "There is a weather warning for \(date): \(headline). How should I change my plan that day?",
            zh: "\(date)有气象预警：\(headline)。我这天的行程要怎么调整？",
            fr: "Il y a une alerte météo pour le \(date) : \(headline). Comment adapter mon programme ce jour-là ?",
            ja: "\(date)に気象警報が出ています：\(headline)。この日の予定をどう調整すればよいですか？",
            ru: "На \(date) действует погодное предупреждение: \(headline). Как скорректировать план на этот день?",
            es: "Hay un aviso meteorológico para el \(date): \(headline). ¿Cómo debería ajustar mi plan ese día?",
            ko: "\(date)에 기상 특보가 있습니다: \(headline). 이날 일정을 어떻게 조정하면 좋을까요?",
            de: "Für den \(date) gibt es eine Wetterwarnung: \(headline). Wie sollte ich meinen Plan für diesen Tag anpassen?"
        )
    }

    #if os(iOS)
    var tint: Color {
        switch color {
        case "red", "purple", "black": LioTheme.vermilion
        default: LioTheme.gold
        }
    }
    #endif
}

extension LioReminderTrigger {
    func adjustmentDraft(_ language: LioLanguage) -> String? {
        if let weather { return weather.draft(day: day, language: language) }
        guard reminderKind == .lastService else { return nil }
        let date = LioAttractionReminder.visitText(expiresAt, language)
        return LioTripLocaleCopy.pick(
            language,
            en: "How could I leave earlier or take a taxi on \(date) to avoid missing the last service?",
            zh: "\(date)我想避免错过末班车。能否提早出发或改打车？",
            fr: "Comment partir plus tôt ou prendre un taxi le \(date) pour ne pas manquer le dernier départ ?",
            ja: "\(date)の終電を逃さないよう、早めに出発するかタクシーを使うにはどうすればよいですか？",
            ru: "Как выехать раньше или взять такси \(date), чтобы не опоздать на последний рейс?",
            es: "¿Cómo puedo salir antes o tomar un taxi el \(date) para no perder el último servicio?",
            ko: "\(date)에 막차를 놓치지 않으려면 일찍 출발하거나 택시를 어떻게 이용하면 좋을까요?",
            de: "Wie kann ich am \(date) früher aufbrechen oder ein Taxi nehmen, um die letzte Verbindung nicht zu verpassen?"
        )
    }

    /// What "Got it" remembers. A weather warning's `dedupe_key` has no level, so the level is added: a warning put
    /// away as yellow shows again when it turns red. (The day stays the third part, which the clean-up reads.)
    var dismissKey: String { weather.map { dedupeKey + "|" + $0.color } ?? dedupeKey }

    /// The warning a `weather_alert` record carries; nil for another kind or one without its kind and headline.
    var weather: LioWeatherWarning? {
        guard reminderKind == .weatherAlert, case .text(let event)? = facts["event"],
              case .text(let headline)? = facts["headline"], !headline.isEmpty else { return nil }
        var color = ""
        if case .text(let value)? = facts["color"] { color = value }
        return LioWeatherWarning(event: event, color: color, headline: headline, issuer: sources.first?.title ?? "QWeather")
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

/// A-8 (#2852): reads the server's records at launch, back in the foreground and when the trip home asks (it shows,
/// or its current trip changed). Draws nothing. Mounted by the home only with a client (`G2CRemindersEnabled` on).
/// The profile is read only when a read is asked for, not on every redraw (it loads the account's files).
struct LioReminderRefresher: View {
    let board: LioReminderBoard
    let client: LioTripReminderClient
    let language: LioLanguage
    @Environment(\.lioMissingTripDetails) private var missingDetails
    @Environment(\.scenePhase) private var scenePhase
    @Environment(\.lioReminderScope) private var scope
    @Environment(\.lioToolServices) private var services
    /// The account's passport country, as the Reminders page uses it: without it a sync would take the visa-free
    /// countdown away (#2949 review B1).
    @LioNationalityBinding private var nationality: String

    private struct Key: Equatable {
        let active: Bool
        let wakeups: Int
        let segment: String?
        let missingDetails: Set<String>
    }

    var body: some View {
        Color.clear
            .frame(width: 0, height: 0)
            .accessibilityHidden(true)
            .task(id: Key(active: scenePhase == .active, wakeups: board.wakeups, segment: scope?.segment,
                          missingDetails: missingDetails)) {
                guard scenePhase == .active, let scope else { return }
                let read = { @MainActor [services, nationality] in LioReminderProfile.read(services, nationality: nationality) }
                board.request(.init(client: client, scope: scope, profile: read(), language: language,
                                    readTrip: { read().currentTrip }, missingDetails: missingDetails))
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
    /// How many cards at most; nil draws them all.
    var limit: Int?
    @Environment(\.lioReminderBoard) private var board
    @Environment(\.lioReminderScope) private var scope
    @Environment(\.lioToolServices) private var services
    @Environment(\.openURL) private var openURL
    @Environment(\.lioAskLioDraft) private var askDraft
    @LioNationalityBinding private var nationality: String
    /// The card whose "Not this kind again" waits for a yes, with how many reminders of the traveler's go with it.
    @State private var muting: LioReminderBoard.MutePrompt?

    var body: some View {
        if let board, let scope {
            let cards = board.cards(scope: scope)
            let prompt = muting.flatMap {
                $0.scope == scope && $0.decision == board.decision(for: $0.trigger) && cards.contains($0.trigger) ? $0 : nil
            }
            Group {
                if !cards.isEmpty {
                    VStack(alignment: .leading, spacing: LioTheme.Spacing.sm) {
                        ForEach(LioReminderChatCards.shown(cards, limit: limit), id: \.dedupeKey) { trigger in card(trigger, board: board, scope: scope) }
                    }
                    .accessibilityIdentifier("lio.reminder-cards")
                }
            }
            .onChange(of: prompt) { _, current in
                if current == nil { muting = nil }
            }
            .alert(LioReminderCardWords.muteTitle(language),
                   isPresented: Binding(get: { prompt != nil }, set: { if !$0 { muting = nil } }), presenting: prompt) { asked in
                Button(LioTripLocaleCopy.pick(
                    language,
                    en: "Turn off and cancel",
                    zh: "关掉并取消",
                    fr: "Désactiver et annuler",
                    ja: "オフにして取り消す",
                    ru: "Выключить и отменить",
                    es: "Desactivar y cancelar",
                    ko: "끄고 취소",
                    de: "Ausschalten & löschen"
                ), role: .destructive) {
                    Task { muting = await board.requestMute(asked.trigger, scope: asked.scope, confirming: asked) }
                }
                Button(LioTripLocaleCopy.pick(
                    language,
                    en: "Keep for now",
                    zh: "先保留",
                    fr: "Garder pour l’instant",
                    ja: "今は残す",
                    ru: "Пока оставить",
                    es: "Mantener por ahora",
                    ko: "일단 유지",
                    de: "Vorerst behalten"
                ), role: .cancel) {}
            } message: { asked in
                Text(LioReminderCardWords.muteMessage(asked.count, language: language))
            }
        }
    }

    private func profile() -> LioTravelProfile { LioReminderProfile.read(services, nationality: nationality) }

    @ViewBuilder
    private func card(_ trigger: LioReminderTrigger, board: LioReminderBoard, scope: LioAttractionReminderScope) -> some View {
        let words = LioReminderCardWords(trigger: trigger, language: language)
        let served = board.serverText(for: trigger, language: language)
        VStack(alignment: .leading, spacing: LioTheme.Spacing.xs) {
            if let warning = trigger.weather {
                // The level is written, the colour only repeats it.
                Label {
                    Text(warning.badge(language)).foregroundStyle(LioTheme.ink)
                } icon: {
                    Image(systemName: "exclamationmark.triangle.fill").foregroundStyle(warning.tint)
                }
                .font(.caption.weight(.semibold))
                    .accessibilityIdentifier("lio.reminder-card.level")
            }
            Text(served?.title ?? words.title).font(.headline).foregroundStyle(LioTheme.ink)
            Text(served?.body ?? words.detail).font(.subheadline).foregroundStyle(LioTheme.inkSecondary)
                .fixedSize(horizontal: false, vertical: true)
            if let line = outcomeLine(board.outcome(for: trigger, scope: scope)) {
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
        if trigger.proposal.contains("open_official"), LioReminderBoard.officialURL(trigger) != nil {
            Button(LioTripLocaleCopy.pick(
                language,
                en: "Official page",
                zh: "打开官方页面",
                fr: "Page officielle",
                ja: "公式ページ",
                ru: "Официальный сайт",
                es: "Página oficial",
                ko: "공식 페이지",
                de: "Offizielle Seite"
            )) {
                if let url = board.officialPage(trigger, scope: scope) { openURL(url) }
            }
            .buttonStyle(.bordered).lioExternalLink()
            .accessibilityIdentifier("lio.reminder-card.official")
        }
        let presented = board.decision(for: trigger)
        let outcome = board.outcome(for: trigger, scope: scope)
        if trigger.offersReminder, outcome != .set {
            Button(LioTripLocaleCopy.pick(
                language,
                en: "Remind me",
                zh: "提醒我",
                fr: "Me rappeler",
                ja: "リマインド",
                ru: "Напомнить",
                es: "Recordarme",
                ko: "알림 받기",
                de: "Erinnern"
            )) {
                Task {
                    _ = await board.remind(trigger, scope: scope, language: language, profile: profile(), presented: presented)
                }
            }
            .buttonStyle(.borderedProminent).tint(LioTheme.vermilion)
            .disabled(outcome == .setting)
            .accessibilityIdentifier("lio.reminder-card.remind")
        }
        if trigger.proposal.contains("review_change"), trigger.adjustmentDraft(language) != nil, let askDraft {
            // Only fills the message box; the traveler reads it and sends it, or not.
            Button(LioTripLocaleCopy.pick(
                language,
                en: "Ask Lio how to adjust",
                zh: "问 Lio 怎么调整",
                fr: "Demander à Lio comment ajuster",
                ja: "Lio に調整方法を聞く",
                ru: "Спросить Lio, как изменить",
                es: "Preguntar a Lio cómo ajustar",
                ko: "Lio에게 조정 방법 묻기",
                de: "Lio nach Anpassung fragen"
            )) {
                board.askAbout(trigger, scope: scope, language: language, draft: askDraft)
            }
            .buttonStyle(.borderedProminent).tint(LioTheme.vermilion)
            .accessibilityIdentifier("lio.reminder-card.ask")
        }
        if trigger.proposal.contains("dismiss") {
            Button(LioTripLocaleCopy.pick(
                language,
                en: "Got it",
                zh: "知道了",
                fr: "Compris",
                ja: "了解",
                ru: "Понятно",
                es: "Entendido",
                ko: "확인",
                de: "Verstanden"
            )) { board.dismiss(trigger, scope: scope) }
                .buttonStyle(.bordered)
                .accessibilityIdentifier("lio.reminder-card.dismiss")
        }
        if trigger.proposal.contains("mute_kind") {
            Button(LioTripLocaleCopy.pick(
                language,
                en: "Not this kind again",
                zh: "这类不再提醒",
                fr: "Ne plus rappeler ce type",
                ja: "この種類は通知しない",
                ru: "Больше не напоминать",
                es: "No recordar este tipo",
                ko: "이 유형 다시 알리지 않기",
                de: "Diese Art nicht mehr"
            )) {
                Task { muting = await board.requestMute(trigger, scope: scope, presented: presented) }
            }
            .buttonStyle(.borderless).foregroundStyle(LioTheme.inkSecondary)
            .accessibilityIdentifier("lio.reminder-card.mute")
        }
    }

    private func outcomeLine(_ outcome: LioReminderBoard.ReminderOutcome?) -> String? {
        switch outcome {
        case .setting?:
            LioTripLocaleCopy.pick(
                language,
                en: "Setting reminder…",
                zh: "正在设置提醒…",
                fr: "Activation du rappel…",
                ja: "リマインダーを設定中…",
                ru: "Настройка напоминания…",
                es: "Configurando recordatorio…",
                ko: "알림 설정 중…",
                de: "Erinnerung wird gesetzt…"
            )
        case .set?:
            LioTripLocaleCopy.pick(
                language,
                en: "Reminder set on this phone.",
                zh: "已在这台手机上设好提醒。",
                fr: "Rappel enregistré sur ce téléphone.",
                ja: "この端末にリマインダーを設定しました。",
                ru: "Напоминание настроено на этом телефоне.",
                es: "Recordatorio guardado en este teléfono.",
                ko: "이 기기에 알림을 설정했습니다.",
                de: "Erinnerung auf diesem iPhone gesetzt."
            )
        case .notAllowed?:
            LioTripLocaleCopy.pick(
                language,
                en: "Notifications are off for Go2China. Turn them on in iOS Settings.",
                zh: "Go2China 的通知没有打开，请在 iOS 设置里打开。",
                fr: "Les notifications sont désactivées pour Go2China. Activez-les dans les Réglages iOS.",
                ja: "Go2China の通知がオフです。iOS の設定からオンにしてください。",
                ru: "Уведомления для Go2China выключены. Включите их в настройках iOS.",
                es: "Las notificaciones de Go2China están desactivadas. Actívalas en los Ajustes de iOS.",
                ko: "Go2China 알림이 꺼져 있습니다. iOS 설정에서 켜 주세요.",
                de: "Mitteilungen für Go2China sind aus. Aktiviere sie in den iOS-Einstellungen."
            )
        case .notSet?:
            LioTripLocaleCopy.pick(
                language,
                en: "No pending reminder found. Check the time and your existing reminders.",
                zh: "没有找到待发提醒，请检查时间和已设置的提醒。",
                fr: "Aucun rappel en attente trouvé. Vérifiez l’heure et vos rappels existants.",
                ja: "予定中のリマインダーが見つかりません。時刻と設定済みの通知を確認してください。",
                ru: "Ожидающее напоминание не найдено. Проверьте время и текущие напоминания.",
                es: "No se encontró ningún recordatorio pendiente. Revisa la hora y tus avisos actuales.",
                ko: "예정된 알림을 찾지 못했습니다. 시각과 기존 알림을 확인하세요.",
                de: "Keine geplante Erinnerung gefunden. Prüfe Uhrzeit und vorhandene Erinnerungen."
            )
        case .failed?:
            LioTripLocaleCopy.pick(
                language,
                en: "Could not confirm this reminder. Check your reminders before trying again.",
                zh: "无法确认提醒是否已设好，请先查看已有提醒。",
                fr: "Impossible de confirmer ce rappel. Vérifiez vos rappels avant de réessayer.",
                ja: "設定を確認できませんでした。再試行する前に設定済みの通知をご確認ください。",
                ru: "Не удалось подтвердить напоминание. Проверьте список напоминаний перед повтором.",
                es: "No se pudo confirmar este recordatorio. Revisa tus recordatorios antes de reintentar.",
                ko: "알림 설정을 확인하지 못했습니다. 다시 시도하기 전에 기존 알림을 확인하세요.",
                de: "Diese Erinnerung konnte nicht bestätigt werden. Prüfe erst deine Erinnerungen, bevor du es erneut versuchst."
            )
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
        case .lastService?:
            if let last = trigger.lastServiceTime {
                title = LioTripLocaleCopy.pick(
                    language,
                    en: "You may miss the last service · \(visit)",
                    zh: "\(visit)可能赶不上末班车",
                    fr: "Risque de manquer le dernier départ · \(visit)",
                    ja: "終電に間に合わないおそれ · \(visit)",
                    ru: "Риск опоздать на последний рейс · \(visit)",
                    es: "Podrías perder el último servicio · \(visit)",
                    ko: "막차를 놓칠 수 있습니다 · \(visit)",
                    de: "Letzte Verbindung könnte knapp werden · \(visit)"
                )
                let when = Self.time(last, language: language, local: local)
                detail = LioTripLocaleCopy.pick(
                    language,
                    en: "The last service leaves \(when). Consider leaving earlier or taking a taxi.",
                    zh: "末班车于\(when)发车。可以提早出发或改打车。",
                    fr: "Le dernier départ est \(when). Pensez à partir plus tôt ou à prendre un taxi.",
                    ja: "終電は\(when)発です。早めに出発するかタクシー利用をご検討ください。",
                    ru: "Последний рейс отправляется \(when). Можно выехать раньше или взять такси.",
                    es: "El último servicio sale \(when). Considera salir antes o tomar un taxi.",
                    ko: "막차는 \(when)에 출발합니다. 일찍 출발하거나 택시를 이용하세요.",
                    de: "Die letzte Verbindung fährt \(when) ab. Brich früher auf oder nimm ein Taxi."
                )
            } else {
                title = LioTripLocaleCopy.pick(
                    language,
                    en: "Last service unverified · \(visit)",
                    zh: "\(visit)末班时间未确认",
                    fr: "Dernier départ non vérifié · \(visit)",
                    ja: "終電時刻は未確認 · \(visit)",
                    ru: "Время последнего рейса не подтверждено · \(visit)",
                    es: "Último servicio sin confirmar · \(visit)",
                    ko: "막차 시각 미확인 · \(visit)",
                    de: "Letzte Verbindung ungeprüft · \(visit)"
                )
                detail = LioTripLocaleCopy.pick(
                    language,
                    en: "Check the last metro or bus before you leave, or take a taxi.",
                    zh: "出发前请自行确认末班地铁或公交时间，或改打车。",
                    fr: "Vérifiez l’heure du dernier métro ou bus avant de partir, ou prenez un taxi.",
                    ja: "出発前に終電・終バスをご確認いただくか、タクシーをご利用ください。",
                    ru: "Перед выходом проверьте время последнего метро или автобуса либо возьмите такси.",
                    es: "Revisa la hora del último metro o autobús antes de salir, o toma un taxi.",
                    ko: "출발 전 마지막 지하철·버스 시각을 직접 확인하거나 택시를 이용하세요.",
                    de: "Prüfe vor dem Aufbruch die letzte U-Bahn oder den letzten Bus oder nimm ein Taxi."
                )
            }
        case .weatherAlert?:
            title = trigger.weather?.title(date: visit, language: language) ?? ""
            detail = trigger.weather?.detail(language) ?? ""
        case .trainCheck?:
            // A-6 #2850: the number the traveller gave and a pointer to 12306; no status, since we have none.
            title = LioTripLocaleCopy.pick(
                language,
                en: "Train \(trigger.key) on \(visit)",
                zh: "\(visit) 的车次 \(trigger.key)",
                fr: "Train \(trigger.key) le \(visit)",
                ja: "\(visit) の列車 \(trigger.key)",
                ru: "Поезд \(trigger.key) · \(visit)",
                es: "Tren \(trigger.key) el \(visit)",
                ko: "\(visit) 열차 \(trigger.key)",
                de: "Zug \(trigger.key) am \(visit)"
            )
            detail = LioTripLocaleCopy.pick(
                language,
                en: "Check your train on 12306 before you travel: times and platforms come from there.",
                zh: "出发前请到 12306 核对车次，时间和检票口以 12306 为准。",
                fr: "Vérifiez votre train sur 12306 avant de partir : les horaires et voies y figurent.",
                ja: "出発前に 12306 で列車をご確認ください。時刻と改札口は 12306 が基準です。",
                ru: "Перед поездкой проверьте поезд на 12306: расписание и выход указаны там.",
                es: "Revisa tu tren en 12306 antes de viajar: allí aparecen horarios y andenes.",
                ko: "출발 전 12306에서 열차를 확인하세요. 시각과 승차구는 12306 기준입니다.",
                de: "Prüfe deinen Zug vor der Fahrt auf 12306: Zeiten und Gleise gelten von dort."
            )
        case .flightChange?:
            // A-6 #2850: what the supplier said, nothing more (no estimated time: #3010).
            title = LioTripLocaleCopy.pick(
                language,
                en: "Flight \(trigger.key) on \(visit)",
                zh: "\(visit) 的航班 \(trigger.key)",
                fr: "Vol \(trigger.key) le \(visit)",
                ja: "\(visit) の便 \(trigger.key)",
                ru: "Рейс \(trigger.key) · \(visit)",
                es: "Vuelo \(trigger.key) el \(visit)",
                ko: "\(visit) 항공편 \(trigger.key)",
                de: "Flug \(trigger.key) am \(visit)"
            )
            switch trigger.variant {
            case "cancelled"?:
                detail = LioTripLocaleCopy.pick(
                    language,
                    en: "VariFlight shows this flight as cancelled. Check with your airline.",
                    zh: "飞常准显示这个航班已取消，请向航空公司确认。",
                    fr: "VariFlight indique ce vol comme annulé. Vérifiez auprès de votre compagnie.",
                    ja: "VariFlight ではこの便は欠航と表示されています。航空会社にご確認ください。",
                    ru: "VariFlight показывает, что рейс отменён. Уточните у авиакомпании.",
                    es: "VariFlight indica que este vuelo está cancelado. Confírmalo con tu aerolínea.",
                    ko: "VariFlight에 결항으로 표시됩니다. 항공사에 확인하세요.",
                    de: "VariFlight meldet diesen Flug als gestrichen. Prüfe bei deiner Airline."
                )
            case "delayed"?:
                detail = LioTripLocaleCopy.pick(
                    language,
                    en: "VariFlight shows this flight as delayed. Check with your airline.",
                    zh: "飞常准显示这个航班延误，请向航空公司确认。",
                    fr: "VariFlight indique ce vol comme retardé. Vérifiez auprès de votre compagnie.",
                    ja: "VariFlight ではこの便は遅延と表示されています。航空会社にご確認ください。",
                    ru: "VariFlight показывает задержку рейса. Уточните у авиакомпании.",
                    es: "VariFlight indica que este vuelo va con retraso. Confírmalo con tu aerolínea.",
                    ko: "VariFlight에 지연으로 표시됩니다. 항공사에 확인하세요.",
                    de: "VariFlight meldet für diesen Flug Verspätung. Prüfe bei deiner Airline."
                )
            default:
                detail = LioTripLocaleCopy.pick(
                    language,
                    en: "VariFlight shows a new departure time. Check with your airline.",
                    zh: "飞常准显示起飞时间有变，请向航空公司确认。",
                    fr: "VariFlight indique un nouvel horaire de départ. Vérifiez auprès de votre compagnie.",
                    ja: "VariFlight では出発時刻の変更が表示されています。航空会社にご確認ください。",
                    ru: "VariFlight показывает новое время вылета. Уточните у авиакомпании.",
                    es: "VariFlight indica una nueva hora de salida. Confírmalo con tu aerolínea.",
                    ko: "VariFlight에 출발 시각 변경으로 표시됩니다. 항공사에 확인하세요.",
                    de: "VariFlight meldet eine neue Abflugzeit. Prüfe bei deiner Airline."
                )
            }
        case .closedDay?:
            title = LioTripLocaleCopy.pick(
                language,
                en: "\(name) is closed on \(visit)",
                zh: "\(name) \(visit)闭馆",
                fr: "\(name) est fermé le \(visit)",
                ja: "\(name)は\(visit)休館です",
                ru: "\(name) закрыто \(visit)",
                es: "\(name) cierra el \(visit)",
                ko: "\(name) \(visit) 휴관",
                de: "\(name) ist am \(visit) geschlossen"
            )
            detail = LioTripLocaleCopy.pick(
                language,
                en: "Your trip has it on that day. Check the official rules and pick another day if you can.",
                zh: "你的行程这天安排了这里。请以官方为准，能换一天就换一天。",
                fr: "Votre voyage prévoit cette visite ce jour-là. Vérifiez les règles officielles et choisissez un autre jour si possible.",
                ja: "旅程でこの日に予定されています。公式情報をご確認のうえ、可能であれば別日にご変更ください。",
                ru: "Этот пункт стоит в вашем плане на этот день. Проверьте официальные правила и перенесите визит, если возможно.",
                es: "Tu viaje lo incluye ese día. Revisa las reglas oficiales y cámbialo de día si puedes.",
                ko: "이날 일정에 포함되어 있습니다. 공식 규정을 확인하시고 가능하면 다른 날로 조정하세요.",
                de: "In deiner Reise ist dieser Tag eingeplant. Prüfe die offiziellen Regeln und wähle nach Möglichkeit einen anderen Tag."
            )
        default:
            title = LioTripLocaleCopy.pick(
                language,
                en: "\(name): tickets for \(visit)",
                zh: "\(name) · \(visit)的门票",
                fr: "\(name) : billets pour le \(visit)",
                ja: "\(name) · \(visit)のチケット",
                ru: "\(name): билеты на \(visit)",
                es: "\(name): entradas para el \(visit)",
                ko: "\(name) · \(visit) 티켓",
                de: "\(name): Tickets für den \(visit)"
            )
            if let opens = trigger.opensAt, opens > now {
                let when = Self.time(opens, language: language, local: local)
                detail = LioTripLocaleCopy.pick(
                    language,
                    en: "Booking opens \(when). Book on the official channel.",
                    zh: "\(when)开放预约，请到官方渠道预约。",
                    fr: "Ouverture des réservations \(when). Réservez via le canal officiel.",
                    ja: "\(when)に予約開始です。公式窓口からご予約ください。",
                    ru: "Бронирование откроется \(when). Оформляйте через официальный канал.",
                    es: "Las reservas abren \(when). Reserva en el canal oficial.",
                    ko: "\(when)에 예약이 열립니다. 공식 채널에서 예약하세요.",
                    de: "Buchung startet \(when). Buche über den offiziellen Kanal."
                )
            } else if trigger.opensAt != nil || trigger.fireAt == nil {
                detail = LioTripLocaleCopy.pick(
                    language,
                    en: "Booking is open now. Book on the official channel.",
                    zh: "现在已开放预约，请到官方渠道预约。",
                    fr: "Les réservations sont ouvertes. Réservez via le canal officiel.",
                    ja: "現在予約できます。公式窓口からご予約ください。",
                    ru: "Бронирование уже открыто. Оформляйте через официальный канал.",
                    es: "Las reservas ya están abiertas. Reserva en el canal oficial.",
                    ko: "지금 예약할 수 있습니다. 공식 채널에서 예약하세요.",
                    de: "Die Buchung ist jetzt geöffnet. Buche über den offiziellen Kanal."
                )
            } else {
                detail = LioTripLocaleCopy.pick(
                    language,
                    en: "Booking opens on the first bookable day; the release time is not published.",
                    zh: "开放预约当天提醒你；官方未公布具体放票时间。",
                    fr: "Rappel le premier jour de réservation ; l’heure d’ouverture n’est pas publiée.",
                    ja: "予約開始日にお知らせします。具体的な発売時刻は公表されていません。",
                    ru: "Напоминание в первый день бронирования; точное время старта не опубликовано.",
                    es: "Te avisamos el primer día reservable; la hora de apertura no se ha publicado.",
                    ko: "예약 가능 첫날 알려 드립니다. 구체적인 오픈 시각은 미공개입니다.",
                    de: "Buchung startet am ersten buchbaren Tag; die genaue Uhrzeit ist nicht veröffentlicht."
                )
            }
        }
    }

    static func muteTitle(_ language: LioLanguage) -> String {
        LioTripLocaleCopy.pick(
            language,
            en: "Turn off this kind of reminder?",
            zh: "不再提醒这一类？",
            fr: "Désactiver ce type de rappel ?",
            ja: "この種類のリマインダーをオフにしますか？",
            ru: "Отключить этот тип напоминаний?",
            es: "¿Desactivar este tipo de recordatorio?",
            ko: "이 유형의 알림을 끄시겠습니까?",
            de: "Diese Art Erinnerung ausschalten?"
        )
    }

    static func muteMessage(_ count: Int, language: LioLanguage) -> String {
        LioTripLocaleCopy.plural(
            count,
            language: language,
            en: LioPluralForms(
                one: "This also cancels {count} reminder you set. You can turn this kind back on in Reminders; cancelled reminders need to be set again.",
                other: "This also cancels {count} reminders you set. You can turn this kind back on in Reminders; cancelled reminders need to be set again."
            ),
            zh: LioPluralForms(
                other: "会一起取消你设的 {count} 条提醒。之后可以在「提醒」设置里重新打开，已取消的需要重新设置。"
            ),
            fr: LioPluralForms(
                one: "Cela annulera également {count} rappel que vous avez configuré. Vous pourrez réactiver ce type dans Rappels ; les rappels annulés devront être reconfigurés.",
                many: "Cela annulera également {count} rappels que vous avez configurés. Vous pourrez réactiver ce type dans Rappels ; les rappels annulés devront être reconfigurés.",
                other: "Cela annulera également {count} rappels que vous avez configurés. Vous pourrez réactiver ce type dans Rappels ; les rappels annulés devront être reconfigurés."
            ),
            ja: LioPluralForms(
                other: "設定済みのリマインダー {count}件も一緒に取り消されます。後で「リマインダー」設定から再度オンにできますが、取り消したものは再設定が必要です。"
            ),
            ru: LioPluralForms(
                one: "Это также отменит {count} напоминание, которое вы настроили. Этот тип можно снова включить в «Напоминаниях»; отменённые придётся настроить заново.",
                few: "Это также отменит {count} напоминания, которые вы настроили. Этот тип можно снова включить в «Напоминаниях»; отменённые придётся настроить заново.",
                many: "Это также отменит {count} напоминаний, которые вы настроили. Этот тип можно снова включить в «Напоминаниях»; отменённые придётся настроить заново.",
                other: "Это также отменит {count} напоминания, которые вы настроили. Этот тип можно снова включить в «Напоминаниях»; отменённые придётся настроить заново."
            ),
            es: LioPluralForms(
                one: "Esto también cancelará {count} recordatorio que configuraste. Puedes volver a activar este tipo en Recordatorios; los cancelados deberán configurarse de nuevo.",
                many: "Esto también cancelará {count} recordatorios que configuraste. Puedes volver a activar este tipo en Recordatorios; los cancelados deberán configurarse de nuevo.",
                other: "Esto también cancelará {count} recordatorios que configuraste. Puedes volver a activar este tipo en Recordatorios; los cancelados deberán configurarse de nuevo."
            ),
            ko: LioPluralForms(
                other: "직접 설정한 알림 {count}개도 함께 취소됩니다. 나중에 ‘알림’ 설정에서 다시 켤 수 있지만 취소된 알림은 다시 설정해야 합니다."
            ),
            de: LioPluralForms(
                one: "Dadurch wird auch {count} selbst gesetzte Erinnerung gelöscht. Du kannst diese Art unter Erinnerungen wieder einschalten; gelöschte Erinnerungen musst du neu anlegen.",
                other: "Dadurch werden auch {count} selbst gesetzte Erinnerungen gelöscht. Du kannst diese Art unter Erinnerungen wieder einschalten; gelöschte Erinnerungen musst du neu anlegen."
            )
        )
    }

    /// "12月12日 20:00（北京时间）" and, elsewhere, "· 你那里 13:00".
    static func time(_ date: Date, language: LioLanguage, local: TimeZone) -> String {
        let beijing = LioAttractionBookingRule.calendar
        let parts = beijing.dateComponents([.month, .day, .hour, .minute], from: date)
        let clock = String(format: "%02d:%02d", parts.hour ?? 0, parts.minute ?? 0)
        let day = LioAttractionReminder.visitText(date, language)
        var text = LioTripLocaleCopy.pick(
            language,
            en: "on \(day) at \(clock) Beijing time",
            zh: "北京时间\(day) \(clock)",
            fr: "le \(day) à \(clock) (heure de Pékin)",
            ja: "\(day) \(clock)（北京時間）",
            ru: "\(day) в \(clock) (пекинское время)",
            es: "el \(day) a las \(clock) (hora de Pekín)",
            ko: "\(day) \(clock)(베이징 시간)",
            de: "am \(day) um \(clock) Uhr (Pekinger Zeit)"
        )
        if let localClock = localClock(date, language: language, local: local) {
            text += LioTripLocaleCopy.pick(
                language,
                en: " (\(localClock) where you are)",
                zh: "（你那里 \(localClock)）",
                fr: " (\(localClock) chez vous)",
                ja: "（現地時間 \(localClock)）",
                ru: " (\(localClock) у вас)",
                es: " (\(localClock) en tu zona)",
                ko: " (현지 \(localClock))",
                de: " (\(localClock) bei dir)"
            )
        }
        return text
    }

    static func localClock(_ date: Date, language: LioLanguage, local: TimeZone) -> String? {
        let beijing = LioAttractionBookingRule.calendar
        guard local.secondsFromGMT(for: date) != beijing.timeZone.secondsFromGMT(for: date) else { return nil }
        var phone = beijing
        phone.timeZone = local
        let clock = String(format: "%02d:%02d", phone.component(.hour, from: date), phone.component(.minute, from: date))
        // Another date where the phone is: write it out so 01:00 is not read as the Beijing day's.
        let month = phone.component(.month, from: date), day = phone.component(.day, from: date)
        if month == beijing.component(.month, from: date), day == beijing.component(.day, from: date) { return clock }
        if language == .english { return "\(month)/\(day) \(clock)" }
        if language == .chinese { return "\(month)月\(day)日 \(clock)" }
        let formattedDay = LioLocalizedFormat.monthDay(date, language: language, timeZone: local)
        return "\(formattedDay) \(clock)"
    }
}
