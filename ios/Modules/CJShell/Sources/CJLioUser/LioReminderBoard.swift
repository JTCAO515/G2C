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
            let departure = language.text("Your planned departure in local time is \(clock).",
                                          "按你当地的时间，计划于 \(clock) 出发。")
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
        let names: [String: (String, String)] = [
            "typhoon": ("typhoon", "台风"), "rainstorm": ("rainstorm", "暴雨"), "snowstorm": ("snowstorm", "暴雪"),
            "cold_wave": ("cold wave", "寒潮"), "gale": ("gale", "大风"), "sandstorm": ("sandstorm", "沙尘暴"),
            "high_temperature": ("high heat", "高温"), "lightning": ("lightning", "雷电"), "hail": ("hail", "冰雹"),
            "fog": ("fog", "大雾"), "sand_dust": ("blowing sand", "沙尘"),
        ]
        let name = names[event] ?? ("weather", "天气")
        return language.text(name.0, name.1)
    }

    /// The warning's level colour in words; empty for a colour this build does not know.
    private func colorName(_ language: LioLanguage) -> String {
        let names: [String: (String, String)] = [
            "yellow": ("Yellow", "黄色"), "amber": ("Amber", "琥珀色"), "orange": ("Orange", "橙色"),
            "red": ("Red", "红色"), "purple": ("Purple", "紫色"), "black": ("Black", "黑色"),
        ]
        let name = names[color] ?? ("", "")
        return language.text(name.0, name.1)
    }

    /// The level written on the card: "黄色预警" / "Yellow warning".
    func badge(_ language: LioLanguage) -> String {
        let color = colorName(language)
        if color.isEmpty { return language.text("Weather warning", "气象预警") }
        return language.text("\(color) warning", "\(color)预警")
    }

    /// "黄色暴雨预警 · 12月11日" / "Yellow rainstorm warning · 11 Dec".
    func title(date: String, language: LioLanguage) -> String {
        let color = colorName(language), event = eventName(language)
        let english = color.isEmpty ? event.prefix(1).uppercased() + event.dropFirst() : "\(color) \(event)"
        return language.text("\(english) warning · \(date)", "\(color)\(event)预警 · \(date)")
    }

    func detail(_ language: LioLanguage) -> String {
        let check = language.text("Check the latest warning before you go.", "出发前请再看一眼最新预警。")
        let source = issuer == "QWeather" ? language.text("Via QWeather.", "经和风天气发布。")
            : language.text("Issued by \(issuer), via QWeather.", "\(issuer)发布（经和风天气）。")
        return language.text("Official wording (Chinese): \(headline)\n\(source) \(check)", "\(headline)\n\(source)\(check)")
    }

    /// What "Ask Lio" puts in the message box.
    func draft(day: String, language: LioLanguage) -> String {
        let date = LioAttractionBookingRule.day(day).map { LioAttractionReminder.visitText($0, language) } ?? day
        return language.text("There is a weather warning for \(date): \(headline). How should I change my plan that day?",
                             "\(date)有气象预警：\(headline)。我这天的行程要怎么调整？")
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
        return language.text("How could I leave earlier or take a taxi on \(date) to avoid missing the last service?",
                             "\(date)我想避免错过末班车。能否提早出发或改打车？")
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
                Button(language.text("Turn off and cancel", "关掉并取消"), role: .destructive) {
                    Task { muting = await board.requestMute(asked.trigger, scope: asked.scope, confirming: asked) }
                }
                Button(language.text("Keep for now", "先保留"), role: .cancel) {}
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
            Button(language.text("Official page", "打开官方页面")) {
                if let url = board.officialPage(trigger, scope: scope) { openURL(url) }
            }
            .buttonStyle(.bordered).lioExternalLink()
            .accessibilityIdentifier("lio.reminder-card.official")
        }
        let presented = board.decision(for: trigger)
        let outcome = board.outcome(for: trigger, scope: scope)
        if trigger.offersReminder, outcome != .set {
            Button(language.text("Remind me", "提醒我")) {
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
            Button(language.text("Ask Lio how to adjust", "问 Lio 怎么调整")) {
                board.askAbout(trigger, scope: scope, language: language, draft: askDraft)
            }
            .buttonStyle(.borderedProminent).tint(LioTheme.vermilion)
            .accessibilityIdentifier("lio.reminder-card.ask")
        }
        if trigger.proposal.contains("dismiss") {
            Button(language.text("Got it", "知道了")) { board.dismiss(trigger, scope: scope) }
                .buttonStyle(.bordered)
                .accessibilityIdentifier("lio.reminder-card.dismiss")
        }
        if trigger.proposal.contains("mute_kind") {
            Button(language.text("Not this kind again", "这类不再提醒")) {
                Task { muting = await board.requestMute(trigger, scope: scope, presented: presented) }
            }
            .buttonStyle(.borderless).foregroundStyle(LioTheme.inkSecondary)
            .accessibilityIdentifier("lio.reminder-card.mute")
        }
    }

    private func outcomeLine(_ outcome: LioReminderBoard.ReminderOutcome?) -> String? {
        switch outcome {
        case .setting?: language.text("Setting reminder…", "正在设置提醒…")
        case .set?: language.text("Reminder set on this phone.", "已在这台手机上设好提醒。")
        case .notAllowed?: language.text("Notifications are off for Go2China. Turn them on in iOS Settings.",
                                         "Go2China 的通知没有打开，请在 iOS 设置里打开。")
        case .notSet?: language.text("No pending reminder found. Check the time and your existing reminders.",
                                     "没有找到待发提醒，请检查时间和已设置的提醒。")
        case .failed?: language.text("Could not confirm this reminder. Check your reminders before trying again.",
                                     "无法确认提醒是否已设好，请先查看已有提醒。")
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
                title = language.text("You may miss the last service · \(visit)", "\(visit)可能赶不上末班车")
                let when = Self.time(last, language: language, local: local)
                detail = language.text("The last service leaves \(when). Consider leaving earlier or taking a taxi.",
                                       "末班车于\(when)发车。可以提早出发或改打车。")
            } else {
                title = language.text("Last service unverified · \(visit)", "\(visit)末班时间未确认")
                detail = language.text("Check the last metro or bus before you leave, or take a taxi.",
                                       "出发前请自行确认末班地铁或公交时间，或改打车。")
            }
        case .weatherAlert?:
            title = trigger.weather?.title(date: visit, language: language) ?? ""
            detail = trigger.weather?.detail(language) ?? ""
        case .trainCheck?:
            // A-6 #2850: the number the traveller gave and a pointer to 12306; no status, since we have none.
            title = language.text("Train \(trigger.key) on \(visit)", "\(visit) 的车次 \(trigger.key)")
            detail = language.text("Check your train on 12306 before you travel: times and platforms come from there.",
                                   "出发前请到 12306 核对车次，时间和检票口以 12306 为准。")
        case .flightChange?:
            // A-6 #2850: what the supplier said, nothing more (no estimated time: #3010).
            title = language.text("Flight \(trigger.key) on \(visit)", "\(visit) 的航班 \(trigger.key)")
            switch trigger.variant {
            case "cancelled"?:
                detail = language.text("VariFlight shows this flight as cancelled. Check with your airline.",
                                       "飞常准显示这个航班已取消，请向航空公司确认。")
            case "delayed"?:
                detail = language.text("VariFlight shows this flight as delayed. Check with your airline.",
                                       "飞常准显示这个航班延误，请向航空公司确认。")
            default:
                detail = language.text("VariFlight shows a new departure time. Check with your airline.",
                                       "飞常准显示起飞时间有变，请向航空公司确认。")
            }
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

    static func muteTitle(_ language: LioLanguage) -> String {
        language.text("Turn off this kind of reminder?", "不再提醒这一类？")
    }

    static func muteMessage(_ count: Int, language: LioLanguage) -> String {
        let english = count == 1 ? "1 reminder" : "\(count) reminders"
        return language.text(
            "This also cancels \(english) you set. You can turn this kind back on in Reminders; cancelled reminders need to be set again.",
            "会一起取消你设的 \(count) 条提醒。之后可以在「提醒」设置里重新打开，已取消的需要重新设置。")
    }

    /// "12月12日 20:00（北京时间）" and, elsewhere, "· 你那里 13:00".
    static func time(_ date: Date, language: LioLanguage, local: TimeZone) -> String {
        let beijing = LioAttractionBookingRule.calendar
        let parts = beijing.dateComponents([.month, .day, .hour, .minute], from: date)
        let clock = String(format: "%02d:%02d", parts.hour ?? 0, parts.minute ?? 0)
        let day = LioAttractionReminder.visitText(date, language)
        var text = language.text("on \(day) at \(clock) Beijing time", "北京时间\(day) \(clock)")
        if let localClock = localClock(date, language: language, local: local) {
            text += language.text(" (\(localClock) where you are)", "（你那里 \(localClock)）")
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
        return language.text("\(month)/\(day) \(clock)", "\(month)月\(day)日 \(clock)")
    }
}
