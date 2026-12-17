import CryptoKit
import Foundation

/// A-8 (#2852, A-1 §4): the notifications set from the server's trigger records, per account: identifier → the
/// record's `dedupe_key`. A refresh removes only these, and only when the new records no longer carry their key; a
/// sight booking reminder the traveler set by hand on the booking page (#1588) is never in it, so a refresh never
/// touches one. Kept in `UserDefaults` under the account's one-way segment; booking ownership is a digest only.
struct LioServerReminderLedger {
    let defaults: UserDefaults
    let scope: LioAttractionReminderScope

    private var key: String {
        let segment = scope.segment
        return "g2c.reminders.server.\(segment)"
    }

    private var stored: [String: String] {
        defaults.dictionary(forKey: key) as? [String: String] ?? [:]
    }

    func load() -> [String: String] {
        stored.filter { scope.owns($0.key) }
    }

    // Same defaults dictionary, unchanged notification IDs and dedupe values. Older readers
    // filter out these unscoped keys and drop them on rewrite, leaving ownership unknown.
    // Bind the digest to this account's exact notification and key, never store a trip ID.
    private func slot(_ id: String, _ dedupe: String) -> String {
        let digest = SHA256.hash(data: Data((id + "\0" + dedupe).utf8))
        return "booking-owner.v1." + Data(digest).base64EncodedString()
    }

    private func marker(_ slot: String, trip: String) -> String {
        Data(SHA256.hash(data: Data((slot + "\0" + trip).utf8))).base64EncodedString()
    }

    func save(_ entries: [String: String], bookingTrips: [String: String] = [:]) {
        let previous = stored
        var updated = entries
        for (id, dedupe) in entries where scope.owns(id) && dedupe.hasPrefix(LioReminderKind.bookingRelease.key + ":") {
            let field = slot(id, dedupe)
            if let trip = bookingTrips[id] {
                updated[field] = marker(field, trip: trip)
            } else if previous[id] == dedupe {
                updated[field] = previous[field]
            }
        }
        updated.isEmpty ? defaults.removeObject(forKey: key) : defaults.set(updated, forKey: key)
    }

    /// A replacement can take effect even if add throws or the session changes. Invalidate the
    /// previous proof before crossing that boundary. A successful commit installs the next one.
    func prepareReplacement(_ id: String, trip: String?) {
        var previous = stored
        guard let dedupe = previous[id] else { return }
        let field = slot(id, dedupe)
        guard let old = previous[field], trip.map({ marker(field, trip: $0) }) != old else { return }
        previous.removeValue(forKey: field)
        defaults.set(previous, forKey: key)
    }

    func withdrawnBookings(in missing: Set<String>) -> Set<String> {
        guard !missing.isEmpty else { return [] }
        let saved = stored
        return Set(saved.compactMap { id, dedupe in
            guard scope.owns(id), let item = LioAttractionReminderItem(id: id), item.rule != nil,
                  dedupe == "booking_release:\(item.ruleID):\(LioAttractionReminder.dayKey(item.visit))" else { return nil }
            let field = slot(id, dedupe)
            guard let proof = saved[field], missing.contains(where: { !$0.isEmpty && marker(field, trip: $0) == proof })
            else { return nil }
            return id
        })
    }

    /// The traveler set this one by hand (A-1 review 1): from now on it is theirs, and a refresh leaves it.
    func forget(_ id: String) {
        var entries = load()
        guard entries.removeValue(forKey: id) != nil else { return }
        save(entries)
    }

    func clear() { defaults.removeObject(forKey: key) }
}

/// What the traveler did on the reminder cards, per account: the closed-day records they asked to be reminded of
/// (`set_reminder`) and the ones they put away (`dismiss`), by `dedupe_key`. A key of a day that has passed is
/// dropped at the next sync. A missing record or a temporary server setting does not revoke
/// a choice. Turning closed-day reminders off explicitly does.
struct LioReminderCardChoices {
    let defaults: UserDefaults
    let scope: LioAttractionReminderScope

    private var key: String {
        let segment = scope.segment
        return "g2c.reminders.cards.\(segment)"
    }

    private func read(_ field: String) -> Set<String> {
        Set((defaults.dictionary(forKey: key)?[field] as? [String]) ?? [])
    }

    private func write(remind: Set<String>, dismissed: Set<String>, revoked: Set<String>? = nil) {
        let revoked = revoked ?? self.revoked
        if remind.isEmpty, dismissed.isEmpty, revoked.isEmpty { defaults.removeObject(forKey: key); return }
        var stored = ["remind": remind.sorted(), "dismissed": dismissed.sorted()]
        if !revoked.isEmpty { stored["revoked"] = revoked.sorted() }
        defaults.set(stored, forKey: key)
    }

    var remind: Set<String> { read("remind") }
    var dismissed: Set<String> { read("dismissed") }
    /// Taps withdrawn by turning closed days off, until the traveler taps again. The removal of their notifications
    /// runs later, and the process may end first.
    var revoked: Set<String> { read("revoked") }

    func chooseReminder(_ dedupeKey: String) {
        write(remind: remind.union([dedupeKey]), dismissed: dismissed, revoked: revoked.subtracting([dedupeKey]))
    }
    func dismiss(_ dedupeKey: String) { write(remind: remind, dismissed: dismissed.union([dedupeKey])) }

    /// A later server response can offer the card again, but cannot authorize a new notification.
    func revokeClosedDayReminders() {
        let chosen = remind
        let kept = chosen.filter { !$0.hasPrefix(LioReminderKind.closedDay.key + ":") }
        guard kept.count != chosen.count else { return }
        write(remind: kept, dismissed: dismissed, revoked: revoked.union(chosen.subtracting(kept)))
    }

    /// Drops the keys of days before `today` (`yyyy-MM-dd`, the third part of a `dedupe_key`).
    func dropPast(before today: String) {
        func current(_ key: String) -> Bool {
            let parts = key.split(separator: ":", omittingEmptySubsequences: false)
            return parts.count >= 3 && String(parts[2]) >= today
        }
        write(remind: remind.filter(current), dismissed: dismissed.filter(current), revoked: revoked.filter(current))
    }

    func clear() { defaults.removeObject(forKey: key) }
}

/// The server's records the phone schedules from, as of the last read.
enum LioServerReminderInput: Equatable, Sendable {
    /// The last read answered: these records (possibly none; the server's switch off counts as none).
    case records([LioReminderTrigger])
    /// Nothing new (no read yet, offline, the server busy): what was set from the last read stays, nothing is added.
    case keep
}

/// The notifications the records ask for, by kind, before the budget (A-1 §4–5).
///
/// * Booking release: at the third level, at the record's `fire_at`, with the identifier a sight booking reminder
///   already has (`g2c.attraction.<account>.<rule id>.<day>`), so the trip home lists it and a hand-set one for the
///   same sight and day is the same notification.
/// * Closed day: only when the traveler tapped "remind me" on its card, at any level but off (the record's
///   `fire_at` is the evening before), as `g2c.attraction.<account>.closed-<rule id>.<day>`.
/// * Last service: only a verified conflict the traveler chose, at 16:00 Beijing time, once per trip day.
///
/// The words say the reminder follows the trip as it was when the app was last opened, and give Beijing time only: a
/// local time written into a notification would be wrong once the phone changes time zone.
enum LioServerReminderPlanner {
    struct Planned: Equatable, Sendable {
        let kind: LioReminderKind
        let request: LioAttractionReminder.Request
        let dedupeKey: String
        var bookingTripID: String? = nil
    }

    static func identifier(_ trigger: LioReminderTrigger, scope: LioAttractionReminderScope) -> String? {
        switch trigger.reminderKind {
        case .bookingRelease?: scope.prefix + "\(trigger.key).\(trigger.day)"
        case .closedDay?: scope.prefix + LioReminderPlanner.closedKind + "\(trigger.key).\(trigger.day)"
        case .lastService? where trigger.variant == nil:
            scope.prefix + LioReminderPlanner.lastTripKind + "\(trigger.key).\(trigger.day)"
        // A-6: the phone's own record; its notification comes from the planner, never from the server's records.
        case .trainCheck?: scope.prefix + LioReminderPlanner.trainKind + "\(trigger.key).\(trigger.day)"
        default: nil
        }
    }

    static func requests(_ triggers: [LioReminderTrigger], settings: LioReminderSettings, remind: Set<String>,
                         now: Date, language: LioLanguage, scope: LioAttractionReminderScope) -> [Planned] {
        var serviceDays = Set<String>()
        let today = LioTripDay(date: now, timeZone: LioAttractionBookingRule.calendar.timeZone)
        let end = today.adding(days: LioReminderPlanner.horizonDays).description
        return triggers.compactMap { trigger in
            guard let fire = trigger.fireAt, fire > now, trigger.expiresAt > now,
                  let id = identifier(trigger, scope: scope) else { return nil }
            if trigger.reminderKind == .lastService {
                guard settings.level(.lastService) != .off, trigger.offersReminder, remind.contains(trigger.dedupeKey),
                      trigger.day < end, serviceDays.insert(trigger.day).inserted else { return nil }
                let request = LioAttractionReminder.Request(
                    id: id, fire: fire,
                    title: language.text("Check the last service tonight", "请核对今晚的末班车"),
                    body: language.text("\(lastOpened.en), you may miss the last service. Consider leaving earlier or taking a taxi.",
                                        "\(lastOpened.zh)，你可能赶不上末班车。可以提早出发或改打车。"))
                return Planned(kind: .lastService, request: request, dedupeKey: trigger.dedupeKey)
            }
            guard let rule = trigger.rule else { return nil }
            switch trigger.reminderKind {
            case .bookingRelease? where settings.notifies(.bookingRelease):
                return Planned(kind: .bookingRelease, request: bookingRequest(trigger, rule: rule, id: id, fire: fire,
                                                                              language: language),
                               dedupeKey: trigger.dedupeKey, bookingTripID: trigger.tripID)
            case .closedDay? where settings.level(.closedDay) != .off && remind.contains(trigger.dedupeKey)
                && trigger.offersReminder:
                return Planned(kind: .closedDay, request: closedRequest(trigger, rule: rule, id: id, fire: fire,
                                                                        language: language),
                               dedupeKey: trigger.dedupeKey)
            default:
                return nil
            }
        }
    }

    private static func visit(_ trigger: LioReminderTrigger, _ language: LioLanguage) -> String {
        LioAttractionBookingRule.day(trigger.day).map { LioAttractionReminder.visitText($0, language) } ?? trigger.day
    }

    private static let lastOpened = (en: "As of your trip when you last opened the app", zh: "按你上次打开 App 时的行程")

    static func bookingRequest(_ trigger: LioReminderTrigger, rule: LioAttractionBookingRule, id: String, fire: Date,
                               language: LioLanguage) -> LioAttractionReminder.Request {
        let day = visit(trigger, language)
        let check = language.text("Book on the official channel; check the official rules.", "请到官方渠道预约，以官方为准。")
        if let opens = trigger.opensAt {
            let calendar = LioAttractionBookingRule.calendar
            let time = LioAttractionBookingRule.Clock(hour: calendar.component(.hour, from: opens),
                                                      minute: calendar.component(.minute, from: opens)).text
            return .init(id: id, fire: fire,
                         title: language.text("\(rule.nameEN): tickets open at \(time)", "\(rule.nameZH) \(time) 放票"),
                         body: language.text("\(lastOpened.en): tickets for your visit on \(day) open at \(time) Beijing time. \(check)",
                                             "\(lastOpened.zh)，\(day)的门票北京时间 \(time) 开放预约。\(check)"))
        }
        return .init(id: id, fire: fire,
                     title: language.text("\(rule.nameEN): booking opens today", "\(rule.nameZH) 今天可以预约"),
                     body: language.text("\(lastOpened.en): from today you can book your visit on \(day). The release time is not published. \(check)",
                                         "\(lastOpened.zh)，今天起可以预约\(day)的参观，官方未公布具体放票时间。\(check)"))
    }

    static func closedRequest(_ trigger: LioReminderTrigger, rule: LioAttractionBookingRule, id: String, fire: Date,
                              language: LioLanguage) -> LioAttractionReminder.Request {
        let day = visit(trigger, language)
        return .init(id: id, fire: fire,
                     title: language.text("\(rule.nameEN) is closed tomorrow", "\(rule.nameZH) 明天闭馆"),
                     body: language.text("\(lastOpened.en): you plan to visit \(rule.nameEN) on \(day), a day it is closed. Check the official rules and pick another day if you can.",
                                         "\(lastOpened.zh)，你\(day)要去\(rule.nameZH)，那天闭馆。请以官方为准，能换一天就换一天。"))
    }

    /// Which kind a notification in the ledger is, from its identifier.
    static func kind(of id: String, scope: LioAttractionReminderScope) -> LioReminderKind {
        let suffix = id.dropFirst(scope.prefix.count)
        if suffix.hasPrefix(LioReminderPlanner.lastTripKind) { return .lastService }
        return suffix.hasPrefix(LioReminderPlanner.closedKind) ? .closedDay : .bookingRelease
    }
}

/// When to read the server's records again (A-1 §4): at launch, back in the foreground and on the trip home, at most
/// once every 30 minutes; at once after the trip changed. In memory only: a new launch reads again.
struct LioReminderRefreshGate: Equatable, Sendable {
    static let interval: TimeInterval = 30 * 60
    private var last: (at: Date, trip: String, version: Int64?)?

    static func == (a: Self, b: Self) -> Bool {
        a.last?.at == b.last?.at && a.last?.trip == b.last?.trip && a.last?.version == b.last?.version
    }

    init() {}

    /// Whether to read now, for this trip at this version.
    func due(now: Date, trip: String, version: Int64?) -> Bool {
        guard let last, last.trip == trip, last.version == version else { return true }
        return now.timeIntervalSince(last.at) >= Self.interval || now < last.at
    }

    /// A read answered (or was found not needed); failures are not recorded, so the next chance reads again.
    mutating func read(at now: Date, trip: String, version: Int64?) { last = (now, trip, version) }

    mutating func reset() { last = nil }
}
