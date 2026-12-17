import Foundation

/// #1790 (59C-2): the reminder engine's build switch. `G2CRemindersEnabled` is "NO" in every shipped plist until
/// the owner turns it on; with it off the Reminders tool has no card and nothing is scheduled.
public enum LioReminderFeature {
    static let infoKey = "G2CRemindersEnabled"
}

/// What the traveller turned on in Reminders. Kept on the phone, per account.
struct LioReminderOptions: Equatable, Sendable {
    var leave = false
    var stay = false
    var leadMinutes = LioReminderPlanner.defaultLeadMinutes

    var isOff: Bool { !leave && !stay }
}

/// Plans two kinds of local reminders from what the phone already knows about the trip. Nothing is uploaded and no
/// server is asked: the plan's own times, the arrival day, the passport country and Arrival Mode's sourced rules.
///
/// * "Time to leave": one reminder a few minutes before each place of the current plan that has a start time.
/// * Visa-free stay countdown: two reminders before the last day the official rule allows, only when Arrival Mode's
///   rules say the trip is visa-free (or transit) and the rules are not overdue for review.
///
/// Identifiers are `g2c.attraction.<account>.go-<HHmm>-<n>.<yyyy-MM-dd>` and
/// `g2c.attraction.<account>.stay-<days left>.<yyyy-MM-dd>`: the same account prefix the sight booking reminders use,
/// so account deletion removes them in the step that already exists (`LioAttractionReminderPurge`), and no other
/// account can see or remove them. They read back as a sight reminder whose rule is unknown, which the trip home's
/// list leaves out.
enum LioReminderPlanner {
    static let leadChoices = [30, 60, 90]
    static let defaultLeadMinutes = 60
    /// Only places in the next days are scheduled, and never more than `maximumLeaveReminders`: the system keeps at
    /// most 64 local notifications per app, and sight bookings need room too.
    static let horizonDays = 7
    static let maximumLeaveReminders = 20
    /// The countdown reminders fire at this Beijing hour.
    static let morningHour = 9
    /// Days before the last allowed day on which the countdown reminds.
    static let stayWarningDays = [3, 1]

    static let leaveKind = "go-"
    static let stayKind = "stay-"
    /// A-8 (#2852): the prefixes the other kinds will use under the same account prefix (A-1 §5). Each joins
    /// `engineKinds` only in the change that adds it to the sync's requests: a sync removes what this engine owns and
    /// does not want, so owning one earlier would remove the notifications a card's "remind me" sets for it. Closed
    /// days joined with the server's records (`LioServerReminderPlanner`), train checks with their own rule (A-6).
    static let closedKind = "closed-"
    static let lastKind = "last-"
    // Own only the trip records scheduled here, leaving unrelated last- identifiers alone.
    static let lastTripKind = lastKind + "trip-"
    static let trainKind = "train-"
    static let engineKinds: [String: LioReminderKind] = [
        leaveKind: .leave, stayKind: .visaStay, closedKind: .closedDay, lastTripKind: .lastService, trainKind: .trainCheck,
    ]

    /// `HH:mm` from a plan time (which may carry seconds), or nil when it is not a clock time.
    static func clock(_ text: String) -> String? {
        let head = String(text.prefix(5))
        let parts = head.split(separator: ":", omittingEmptySubsequences: false)
        guard parts.count == 2, parts[0].count == 2, parts[1].count == 2,
              let hour = Int(parts[0]), let minute = Int(parts[1]), hour < 24, minute < 60 else { return nil }
        return head
    }

    /// Whether `id` is one of this account's reminders from this engine.
    static func owns(_ id: String, scope: LioAttractionReminderScope) -> Bool {
        engineKind(of: id, scope: scope) != nil
    }

    static func engineKind(of id: String, scope: LioAttractionReminderScope) -> LioReminderKind? {
        guard scope.owns(id) else { return nil }
        return engineKind(suffix: id.dropFirst(scope.prefix.count))
    }

    static func engineKind(suffix: Substring) -> LioReminderKind? {
        engineKinds.first { suffix.hasPrefix($0.key) }?.value
    }

    // MARK: - Time to leave

    static func leaveRequests(stops: [LioTravelProfile.Stop], now: Date, leadMinutes: Int, language: LioLanguage,
                              scope: LioAttractionReminderScope) -> [LioAttractionReminder.Request] {
        let calendar = LioAttractionBookingRule.calendar
        let lead = leadChoices.contains(leadMinutes) ? leadMinutes : defaultLeadMinutes
        let horizon = now.addingTimeInterval(Double(horizonDays) * 86_400)
        var seen: [String: Int] = [:]
        var result: [LioAttractionReminder.Request] = []
        for stop in stops.sorted(by: { ($0.day, $0.time) < ($1.day, $1.time) }) {
            guard let time = clock(stop.time),
                  let hour = Int(time.prefix(2)), let minute = Int(time.suffix(2)),
                  let starts = calendar.date(bySettingHour: hour, minute: minute, second: 0,
                                             of: stop.day.start(in: calendar.timeZone)),
                  let fire = calendar.date(byAdding: .minute, value: -lead, to: starts),
                  fire > now, fire <= horizon else { continue }
            let day = LioAttractionReminder.dayKey(starts)
            let slot = day + time
            let n = seen[slot, default: 0]
            seen[slot] = n + 1
            let name = language == .chinese ? stop.nameZH : (stop.nameEN ?? stop.nameZH)
            result.append(.init(
                id: scope.prefix + "\(leaveKind)\(time.replacingOccurrences(of: ":", with: ""))-\(n).\(day)",
                fire: fire,
                title: language.text("Time to leave: \(name)", "该出发了：\(name)"),
                body: language.text("It starts at \(time). This is your \(lead)-minute reminder; allow for the trip there.",
                                    "\(time) 开始。这是你设的提前 \(lead) 分钟提醒，路上的时间请自己留够。")))
            if result.count == maximumLeaveReminders { break }
        }
        return result
    }

    // MARK: - Visa-free stay countdown

    /// A trip Arrival Mode's rules count as visa-free (or transit): the day after which the stay may no longer fit.
    struct Stay: Equatable, Sendable {
        let policyID: String
        let isTransit: Bool
        /// Days the rule allows, counted from the arrival day as day 1.
        let maxDays: Int
        let arrival: LioTripDay
        /// The last day the rule allows (arrival day + `maxDays` − 1).
        let lastAllowedDay: LioTripDay
        /// The last day of the trip as planned.
        let plannedLastDay: LioTripDay
        /// The day the rules were last checked against the official notice.
        let checkedOn: LioArrivalDay
        /// The rules are not trusted from this day on: no reminder is set on or after it.
        let reviewDue: LioArrivalDay

        /// Day 1 on the arrival day; nil before it.
        func dayNumber(today: LioTripDay) -> Int? {
            today < arrival ? nil : arrival.days(until: today) + 1
        }

        /// Days from `today` to the last allowed day; zero on it, negative after it.
        func daysLeft(today: LioTripDay) -> Int { today.days(until: lastAllowedDay) }
    }

    /// The stay the rules cover, or nil when the passport, the arrival day, the length of stay or the rules are
    /// missing, or the rules do not call the trip visa-free or transit (then there is nothing to count down).
    static func stay(profile: LioTravelProfile, rules: LioArrivalRules?, today: LioArrivalDay) -> Stay? {
        guard let rules, let code = profile.nationality, !code.isEmpty,
              let arrival = profile.arrival, let stayDays = profile.stayDays,
              let arrivalDay = LioArrivalDay(arrival.description) else { return nil }
        let trip = LioArrivalTrip(countryCode: code, arrival: arrivalDay, stayDays: stayDays,
                                  onwardToThirdCountry: profile.onwardToThirdCountry)
        // Rules overdue for review, a policy that ended or may end during the trip, or a stay at the limit answer
        // "check official sources" there, and then nothing is counted.
        let policy: LioArrivalPolicy, isTransit: Bool
        switch rules.evaluate(trip, today: today).outcome {
        case .visaFree(let found): (policy, isTransit) = (found, false)
        case .transit(let found): (policy, isTransit) = (found, true)
        default: return nil
        }
        return Stay(policyID: policy.id, isTransit: isTransit, maxDays: policy.maxStayDays, arrival: arrival,
                    lastAllowedDay: arrival.adding(days: policy.maxStayDays - 1),
                    plannedLastDay: arrival.adding(days: max(stayDays, 1) - 1),
                    checkedOn: policy.checkedAt, reviewDue: rules.reviewDue)
    }

    static func stayRequests(_ stay: Stay, now: Date, language: LioLanguage,
                             scope: LioAttractionReminderScope) -> [LioAttractionReminder.Request] {
        let calendar = LioAttractionBookingRule.calendar
        // A transit stay is shown as a card only: the rules carry no transit areas yet (A-5 #2849, plan #2859).
        guard !stay.isTransit,
              let lastDate = LioAttractionBookingRule.day(stay.lastAllowedDay.description) else { return [] }
        let last = LioAttractionReminder.visitText(lastDate, language)
        let source = language.text("Rule checked on \(stay.checkedOn); confirm with the official source before you act on it.",
                                   "规则核对于 \(stay.checkedOn)，请以官方渠道为准。")
        var result: [LioAttractionReminder.Request] = []
        for left in stayWarningDays {
            let day = stay.lastAllowedDay.adding(days: -left)
            guard day >= stay.arrival, day <= stay.plannedLastDay,
                  let reviewDay = LioTripDay(stay.reviewDue.description), day < reviewDay,
                  let midnight = LioAttractionBookingRule.day(day.description),
                  let fire = calendar.date(bySettingHour: morningHour, minute: 0, second: 0, of: midnight),
                  fire > now else { continue }
            let title = left == 1
                ? language.text("Tomorrow is your last visa-free day", "明天是免签停留的最后一天")
                : language.text("Visa-free stay: \(left) days left", "免签停留还剩 \(left) 天")
            let body = language.text(
                "The rule allows up to \(stay.maxDays) days from the day you arrive, so day \(stay.maxDays) is \(last). \(source)",
                "按规则自入境当天起最多停留 \(stay.maxDays) 天，第 \(stay.maxDays) 天是 \(last)。\(source)")
            result.append(.init(id: scope.prefix + "\(stayKind)\(left).\(LioAttractionReminder.dayKey(lastDate))",
                                fire: fire, title: title, body: body))
        }
        return result
    }

    // MARK: - Everything

    /// A-8 (#2852): the notifications the levels ask for, by kind, before the budget. Only the kinds the phone plans
    /// today (time to leave, visa-free stay, the train check of A-6) and only at the third level; the other kinds come
    /// with their own rules.
    static func requests(settings: LioReminderSettings, profile: LioTravelProfile, rules: LioArrivalRules?, now: Date,
                         language: LioLanguage, scope: LioAttractionReminderScope)
        -> [(LioReminderKind, LioAttractionReminder.Request)] {
        var all: [(LioReminderKind, LioAttractionReminder.Request)] = []
        if settings.notifies(.leave) {
            all += leaveRequests(stops: profile.stops, now: now, leadMinutes: settings.leadMinutes, language: language,
                                 scope: scope).map { (.leave, $0) }
        }
        if settings.notifies(.visaStay), let stay = stay(profile: profile, rules: rules, today: LioArrivalDay(date: now)),
           settings.notifiesStay(transit: stay.isTransit) {
            all += stayRequests(stay, now: now, language: language, scope: scope).map { (.visaStay, $0) }
        }
        if settings.notifies(.trainCheck), let train = LioTravelNumberReminders.trainCheck(profile: profile, now: now),
           let request = LioTravelNumberReminders.trainRequest(train, scope: scope, now: now, language: language) {
            all.append((.trainCheck, request))
        }
        return all
    }

    /// All the reminders the options ask for, as of `now`.
    static func requests(options: LioReminderOptions, profile: LioTravelProfile, rules: LioArrivalRules?, now: Date,
                         language: LioLanguage, scope: LioAttractionReminderScope) -> [LioAttractionReminder.Request] {
        let today = LioArrivalDay(date: now)
        var all: [LioAttractionReminder.Request] = []
        if options.leave {
            all += leaveRequests(stops: profile.stops, now: now, leadMinutes: options.leadMinutes,
                                 language: language, scope: scope)
        }
        if options.stay, let stay = stay(profile: profile, rules: rules, today: today) {
            all += stayRequests(stay, now: now, language: language, scope: scope)
        }
        return all
    }
}

extension LioTravelProfile {
    /// The same trip with the passport country the account chose, when it chose one; blank text changes nothing.
    func withNationality(_ code: String) -> Self {
        let trimmed = code.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !trimmed.isEmpty else { return self }
        var copy = self
        copy.nationality = trimmed
        return copy
    }
}

/// The card and the booking page can use different schedulers for the same account-scoped ID.
/// Share one marker for the lifetime of their in-flight operations, never a persistent opt-out.
/// A cancellation may run inside a notification-centre callback, so it cannot queue behind that add.
@MainActor final class LioBookingIntent {
    private static let active = NSHashTable<LioBookingIntent>.weakObjects()
    private let id: String
    private let domain: ObjectIdentifier
    private(set) var cancelled = false
    private(set) var superseded = false
    private(set) var removal: Task<Void, Never>?

    private init(id: String, domain: ObjectIdentifier) {
        self.id = id
        self.domain = domain
        Self.active.add(self)
    }

    // System centre wrappers are values pointing to the same device. Each in-memory
    // centre is a separate object, even when it uses the same fixture IDs.
    private static func domain(of center: any LioAttractionReminderCenter) -> ObjectIdentifier {
        type(of: center) is AnyClass ? ObjectIdentifier(center as AnyObject) : ObjectIdentifier(type(of: center))
    }

    /// A refresh may still be waiting for the server, before it knows which IDs it will plan.
    /// Only refreshes already in flight at cancellation time must ignore that ID.
    @MainActor final class Refresh {
        private static let active = NSHashTable<Refresh>.weakObjects()
        private static var sequence = 0
        private let order: Int
        private let domain: ObjectIdentifier
        private let scope: LioAttractionReminderScope
        private(set) var cancelled = Set<String>()
        private(set) var superseded = Set<String>()
        private var withdrawnTrips = Set<String>()

        init(center: any LioAttractionReminderCenter, scope: LioAttractionReminderScope) {
            Self.sequence += 1
            order = Self.sequence
            domain = LioBookingIntent.domain(of: center)
            self.scope = scope
            Self.active.add(self)
        }

        /// Reads start outside the shared line. Only an earlier reader of this account and
        /// centre loses the affected IDs. An explicit withdrawal also covers a first read
        /// whose booking IDs were not known yet. Nothing survives the in-flight reads.
        func supersedeEarlier(bookings: Set<String>, missing: Set<String> = []) {
            guard !bookings.isEmpty || !missing.isEmpty else { return }
            for prior in Self.active.allObjects where prior.order < order && prior.domain == domain && prior.scope == scope {
                prior.superseded.formUnion(bookings)
                prior.withdrawnTrips.formUnion(missing)
            }
        }

        func wasWithdrawn(_ trip: LioTravelProfile.Trip?) -> Bool {
            guard let trip else { return false }
            return withdrawnTrips.contains(trip.id)
        }

        /// Never restore an old entry, or take over a newer request that arrived while the
        /// server was answering. Cancelled IDs belong to the later operation's live ledger.
        func save(_ entries: [String: String], to ledger: LioServerReminderLedger, bookingTrips: [String: String] = [:]) {
            let protected = cancelled.union(superseded)
            guard !protected.isEmpty else { ledger.save(entries, bookingTrips: bookingTrips); return }
            var updated = entries
            let latest = ledger.load()
            for id in protected { updated[id] = latest[id] }
            ledger.save(updated, bookingTrips: bookingTrips.filter { !protected.contains($0.key) })
        }

        fileprivate static func cancel(_ id: String, domain: ObjectIdentifier) {
            for refresh in active.allObjects where refresh.domain == domain && refresh.scope.owns(id) {
                refresh.cancelled.insert(id)
            }
        }
    }

    /// A category mute revokes existing taps immediately, even before its sync can
    /// remove pending items. The preference may already be back on by then.
    static func invalidate(in center: any LioAttractionReminderCenter, scope: LioAttractionReminderScope) {
        let domain = domain(of: center)
        for intent in active.allObjects where !intent.cancelled && intent.domain == domain && scope.owns(intent.id) {
            intent.cancelled = true
            // Keep the existing single-ID removal ahead of a new tap even when the
            // category is turned back on before the removal has finished.
            if let removal = intent.removal {
                let next = Self.current(intent.id, in: center)
                next.removal = removal
                Task { await removal.value; next.removal = nil }
            }
        }
    }

    static func current(_ id: String, in center: any LioAttractionReminderCenter) -> LioBookingIntent {
        let domain = domain(of: center)
        return active.allObjects.first { !$0.cancelled && $0.id == id && $0.domain == domain }
            ?? LioBookingIntent(id: id, domain: domain)
    }

    /// An older cancelled tap must not report "no pending reminder" over a newer explicit booking.
    func didSchedule() {
        for prior in Self.active.allObjects where prior.cancelled && prior.id == id && prior.domain == domain {
            prior.superseded = true
        }
    }

    func cancel(in center: any LioAttractionReminderCenter, ledger: LioServerReminderLedger) async {
        cancelled = true
        Refresh.cancel(id, domain: domain)
        // Invalidate previous taps immediately. A subsequent explicit tap waits only for the
        // removal, then uses its own marker. Consecutive cancellations finish in order.
        let next = Self.current(id, in: center)
        let task = Task { [self] in
            await removal?.value
            await center.remove(id)
            ledger.forget(id)
        }
        next.removal = task
        await task.value
        next.removal = nil
    }
}

/// Makes the system's pending reminders match what the traveller asked for: adds the missing ones, replaces the
/// changed ones and removes this account's engine reminders that no longer apply (a place left the plan, the lead
/// time changed, a switch was turned off). Reminders of other kinds and other accounts are never touched.
struct LioReminderSync: Sendable {
    enum Outcome: Equatable, Sendable {
        case synced(leave: Int, stay: Int)
        /// The traveller did not allow notifications; nothing was set.
        case notAllowed
    }

    let center: any LioAttractionReminderCenter
    let scope: LioAttractionReminderScope
    /// Where the server-set notifications' ledger and the cards' choices are kept (A-1 §4).
    nonisolated(unsafe) var defaults: UserDefaults = .standard

    // A settings edit can wait behind another sync until the level is already back on.
    // Carry only the choices that this edit actually revoked, never a stale settings snapshot.
    private(set) var revokedClosedDays: Set<String> = []

    @MainActor func editingSettings(_ change: (inout LioReminderSettings) -> Void) -> Self {
        let choices = LioReminderCardChoices(defaults: defaults, scope: scope)
        let before = choices.remind
        LioReminderSettingsStore(defaults: defaults, scope: scope).edit(change)
        var work = self
        work.revokedClosedDays = before.subtracting(choices.remind)
        return work
    }

    /// Captured at the start of a board operation. A trip or card may change without ending this session.
    var sessionIsCurrent: @MainActor @Sendable () -> Bool = { true }

    /// Turning off one kind is independent of the trip and of permission to add other requests.
    @MainActor func cancel(_ kind: LioReminderKind) async {
        let ledger = LioServerReminderLedger(defaults: defaults, scope: scope)
        let pending = await center.pendingIDs()
        let recorded = ledger.load()
        for id in pending where scope.owns(id) {
            let matches: Bool
            if let engineKind = LioReminderPlanner.engineKind(of: id, scope: scope) {
                matches = engineKind == kind
            } else {
                matches = kind == .bookingRelease && (recorded[id] != nil || LioAttractionReminderItem(id: id)?.rule != nil)
            }
            guard matches else { continue }
            guard sessionIsCurrent() else { return }
            await center.remove(id)
        }
        guard sessionIsCurrent() else { return }
        ledger.save(ledger.load().filter { LioServerReminderPlanner.kind(of: $0.key, scope: scope) != kind })
    }

    func apply(options: LioReminderOptions, profile: LioTravelProfile, rules: LioArrivalRules?, now: Date,
               language: LioLanguage) async throws -> Outcome {
        try await apply(settings: LioReminderSettings(options), profile: profile, rules: rules, now: now, language: language)
    }

    /// A-8 (#2852): one sync for every kind. The sight booking reminders the traveler set by hand count against the
    /// booking cap and are kept, unless the traveler turned that kind off, which takes them away too.
    ///
    /// `server` (A-1 §4): the server's records of the last read. The notifications set from them are kept in a ledger
    /// with their `dedupe_key`; a new read removes only ledger entries its records no longer ask for. `.keep` (no read
    /// yet, offline, busy) keeps enabled records unless an explicit missing detail matches a booking owner. An
    /// identifier that is waiting but not in the ledger is the traveler's own (A-1 review 2): never recorded, never
    /// removed by a read.
    @MainActor
    func apply(settings: LioReminderSettings, profile: LioTravelProfile, rules: LioArrivalRules?, now: Date,
               language: LioLanguage, server: LioServerReminderInput = .keep,
               requestedLastService: String? = nil, bookingRefresh: LioBookingIntent.Refresh? = nil,
               missingDetails: Set<String> = [], isCurrent: @escaping @MainActor () -> Bool = { true }) async throws -> Outcome {
        let refresh = bookingRefresh ?? LioBookingIntent.Refresh(center: center, scope: scope)
        return try await LioReminderSyncLine.apply {
            try await applyInLine(settings: settings, profile: profile, rules: rules, now: now, language: language,
                                  server: server, requestedLastService: requestedLastService, refresh: refresh,
                                  missingDetails: missingDetails, isCurrent: isCurrent)
        }
    }

    @MainActor
    private func applyInLine(settings: LioReminderSettings, profile: LioTravelProfile, rules: LioArrivalRules?, now: Date,
                             language: LioLanguage, server: LioServerReminderInput, requestedLastService: String?,
                             refresh: LioBookingIntent.Refresh, missingDetails: Set<String>,
                             isCurrent: @MainActor () -> Bool) async throws -> Outcome {
        let pending = await center.pendingIDs()
        guard isCurrent(), !refresh.wasWithdrawn(profile.currentTrip) else { throw CancellationError() }
        let ledger = LioServerReminderLedger(defaults: defaults, scope: scope)
        let protected = refresh.cancelled.union(refresh.superseded)
        let recorded = ledger.load().filter { pending.contains($0.key) && !protected.contains($0.key) }
        // Other accounts and unrelated requests consume space but are never removed by this sync.
        let unmanaged = pending.filter { !LioReminderPlanner.owns($0, scope: scope) && recorded[$0] == nil }
        let mutedBookings = settings.level(.bookingRelease) == .off
            ? LioReminderBudget.bookingIDs(in: unmanaged).filter(scope.owns).subtracting(refresh.superseded) : []
        var (held, otherPending) = LioReminderBudget.occupied(by: unmanaged.subtracting(mutedBookings))

        var fromServer: [(LioReminderKind, LioAttractionReminder.Request)] = []
        var keys: [String: String] = [:]
        var bookingTrips: [String: String] = [:]
        var kept: Set<String> = []
        // Home may already have selected a fallback plan. Protect a recovered selection.
        var missing = missingDetails
        if let selected = profile.currentTrip { missing.remove(selected.id) }
        switch server {
        case .records(let triggers):
            let choices = LioReminderCardChoices(defaults: defaults, scope: scope)
            choices.dropPast(before: LioAttractionReminder.dayKey(now))
            // A tap authorizes this attempt. Only a pending, recorded last service carries that choice
            // forward, so denial, cancellation and turning the kind off cannot silently re-arm it.
            var remind = choices.remind.filter { $0.hasPrefix(LioReminderKind.closedDay.key + ":") }
            for (id, key) in recorded where LioServerReminderPlanner.kind(of: id, scope: scope) == .lastService {
                remind.insert(key)
            }
            // A second tap on another line must not evict a still-valid choice for that day.
            // The planner keeps the first eligible service per day, so offer the new choice last.
            var candidates = triggers
            if let requestedLastService, remind.insert(requestedLastService).inserted,
               let index = candidates.firstIndex(where: { $0.dedupeKey == requestedLastService }) {
                let requested = candidates.remove(at: index)
                candidates.append(requested)
            }
            for planned in LioServerReminderPlanner.requests(candidates, settings: settings, remind: remind, now: now,
                                                             language: language, scope: scope)
            where !protected.contains(planned.request.id)
                && !(pending.contains(planned.request.id) && recorded[planned.request.id] == nil) {
                // A pre-#1922 reminder belongs to no identifiable account. Leave it in place and
                // do not create a second notification for the same sight and day.
                if planned.kind == .bookingRelease, let item = LioAttractionReminderItem(id: planned.request.id),
                   pending.contains(item.legacyID) { continue }
                // A last service always fires at 16:00. Keep an existing choice without adding it again.
                if planned.kind == .lastService, recorded[planned.request.id] == planned.dedupeKey {
                    kept.insert(planned.request.id)
                    held[.lastService, default: 0] += 1
                    continue
                }
                fromServer.append((planned.kind, planned.request))
                keys[planned.request.id] = planned.dedupeKey
                if let trip = planned.bookingTripID, trip == profile.serverTrip?.id, !trip.isEmpty {
                    bookingTrips[planned.request.id] = trip
                }
            }
        case .keep:
            let withdrawn = ledger.withdrawnBookings(in: missing)
            // A newer explicit tap may have reclaimed the same ID before this work ran.
            var revoked = revokedClosedDays
            let choices = LioReminderCardChoices(defaults: defaults, scope: scope)
            if !revoked.isEmpty { revoked.subtract(choices.remind) }
            // The same withdrawal from disk, for a process that ended before its removal ran.
            revoked.formUnion(choices.revoked)
            for (id, key) in recorded where !withdrawn.contains(id) {
                let kind = LioServerReminderPlanner.kind(of: id, scope: scope)
                if kind == .closedDay && revoked.contains(key) { continue }
                let on = kind == .bookingRelease ? settings.notifies(kind) : settings.level(kind) != .off
                guard on else { continue }
                kept.insert(id)
                held[kind, default: 0] += 1
            }
        }

        let wanted = LioReminderBudget.allocate(
            LioReminderPlanner.requests(settings: settings, profile: profile, rules: rules, now: now, language: language,
                                        scope: scope) + fromServer,
            held: held, otherPending: otherPending)
        let ids = Set(wanted.map(\.id)).union(kept)
        // Remove obsolete requests before asking to add anything. A denial must not leave
        // a muted kind pending, or leave the ledger pointing at cancelled requests.
        let cancelled = pending.subtracting(ids).filter {
            LioReminderPlanner.owns($0, scope: scope) || recorded[$0] != nil || mutedBookings.contains($0)
        }
        refresh.supersedeEarlier(bookings: LioReminderBudget.bookingIDs(in: cancelled), missing: missing)
        for id in cancelled {
            await center.remove(id)
            guard isCurrent() else { throw CancellationError() }
        }
        if !cancelled.isEmpty {
            refresh.save(recorded.filter { !cancelled.contains($0.key) }, to: ledger)
        }
        let authorized = wanted.allSatisfy { refresh.cancelled.contains($0.id) } ? true : await center.requestAuthorization()
        guard isCurrent() else { throw CancellationError() }
        guard authorized else { return .notAllowed }
        // add also replaces existing requests. A failed tap cannot undo another card's previous choice.
        let notifications = center as? any LioReminderNotifications
        let delivered = wanted.isEmpty ? [] : await notifications?.deliveredIDs() ?? []
        guard isCurrent() else { throw CancellationError() }
        var submitted = [String]()
        var cancelledWriteFailure: (any Error)?
        do {
            for request in wanted where !refresh.cancelled.contains(request.id) {
                submitted.append(request.id)
                if keys[request.id]?.hasPrefix(LioReminderKind.bookingRelease.key + ":") == true {
                    // As with the ownership proof, an uncertain write must not let an old
                    // response claim this ID again.
                    refresh.supersedeEarlier(bookings: [request.id])
                    ledger.prepareReplacement(request.id, trip: bookingTrips[request.id])
                }
                do { try await center.add(request) }
                catch {
                    guard refresh.cancelled.contains(request.id) else { throw error }
                    // Clean up the uncertain write and finish unrelated IDs before reporting the error.
                    cancelledWriteFailure = error
                }
                if refresh.cancelled.contains(request.id) {
                    // The cancellation may have finished before this add took effect. A newer
                    // explicit booking cannot be written until this sync leaves the shared line.
                    await center.remove(request.id)
                    if !delivered.contains(request.id) { notifications?.removeDelivered([request.id]) }
                }
                guard isCurrent() else { throw CancellationError() }
            }
        } catch {
            // A sign-out purge may have completed during add, even for an ID that used to be pending.
            // Otherwise undo only new requests, including partial success before a later add failed.
            let rollback = sessionIsCurrent() ? submitted.filter { !pending.contains($0) } : submitted
            for id in rollback { await center.remove(id) }
            let shown = sessionIsCurrent() ? rollback.filter { !delivered.contains($0) } : rollback
            if !shown.isEmpty { notifications?.removeDelivered(shown) }
            let remaining = await center.pendingIDs()
            if sessionIsCurrent() { ledger.save(ledger.load().filter { remaining.contains($0.key) }) }
            throw error
        }
        var next = recorded.filter { kept.contains($0.key) }
        for request in wanted { if let key = keys[request.id] { next[request.id] = key } }
        // A cancellation can also happen during a later, unrelated add in this batch.
        refresh.save(next, to: ledger, bookingTrips: bookingTrips)
        if let cancelledWriteFailure { throw cancelledWriteFailure }
        let stay = wanted.filter { $0.id.dropFirst(scope.prefix.count).hasPrefix(LioReminderPlanner.stayKind) }.count
        let leave = wanted.filter { $0.id.dropFirst(scope.prefix.count).hasPrefix(LioReminderPlanner.leaveKind) }.count
        return .synced(leave: leave, stay: stay)
    }

    /// Removes every reminder of this engine that this account has waiting, the ones set from the server's records
    /// included, and forgets the ledger.
    func clear() async {
        let recorded = LioServerReminderLedger(defaults: defaults, scope: scope).load()
        for id in await center.pendingIDs() where LioReminderPlanner.owns(id, scope: scope) || recorded[id] != nil {
            await center.remove(id)
        }
        LioServerReminderLedger(defaults: defaults, scope: scope).clear()
    }
}

/// The traveller's choices, in `UserDefaults` under a key made from the same one-way account segment as the
/// reminders' identifiers. A key left behind by a deleted account belongs to no one: the next account has a
/// different segment, and the key holds three small settings, nothing that names a person.
struct LioReminderOptionsStore {
    let defaults: UserDefaults
    let scope: LioAttractionReminderScope

    private var key: String {
        let segment = scope.segment
        return "g2c.reminders.\(segment)"
    }

    func load() -> LioReminderOptions {
        guard let stored = defaults.dictionary(forKey: key) else { return LioReminderOptions() }
        let lead = stored["lead"] as? Int ?? LioReminderPlanner.defaultLeadMinutes
        return LioReminderOptions(leave: stored["leave"] as? Bool ?? false, stay: stored["stay"] as? Bool ?? false,
                                  leadMinutes: LioReminderPlanner.leadChoices.contains(lead) ? lead : LioReminderPlanner.defaultLeadMinutes)
    }

    func save(_ options: LioReminderOptions) {
        if options.isOff && options.leadMinutes == LioReminderPlanner.defaultLeadMinutes {
            defaults.removeObject(forKey: key)
        } else {
            defaults.set(["leave": options.leave, "stay": options.stay, "lead": options.leadMinutes], forKey: key)
        }
    }
}

#if canImport(UserNotifications)
extension LioSystemReminderCenter: LioReminderNotifications {
    func deliveredIDs() async -> Set<String> { await LioSystemReminderNotifications().deliveredIDs() }
    func removePending(_ ids: [String]) { LioSystemReminderNotifications().removePending(ids) }
    func removeDelivered(_ ids: [String]) { LioSystemReminderNotifications().removeDelivered(ids) }
}
#endif
