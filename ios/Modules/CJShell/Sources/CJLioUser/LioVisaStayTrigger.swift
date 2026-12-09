import Foundation

/// One `REMINDER-TRIGGER.1` record (`contracts/reminders/README.md`, plan #2859): structured facts only, no wording.
/// The unified schedule and cards (A-8) read these; A-7 words them. Times are Beijing time.
struct LioReminderTrigger: Equatable, Sendable {
    static let version = "REMINDER-TRIGGER.1"

    struct Source: Equatable, Sendable {
        let title: String
        let url: String
        /// `yyyy-MM-dd`.
        let checkedAt: String
    }

    enum Fact: Equatable, Sendable {
        case text(String)
        case number(Int)
    }

    let kind: String
    let tripID: String?
    let itemID: String?
    /// The data file's own id (here a policy id).
    let key: String
    /// `yyyy-MM-dd`.
    let day: String
    let variant: String?
    /// When a local notification may fire; nil for a card only.
    let fireAt: Date?
    let expiresAt: Date
    let level: String
    let facts: [String: Fact]
    let sources: [Source]
    let proposal: [String]

    var dedupeKey: String { [kind, key, day, variant].compactMap { $0 }.joined(separator: ":") }

    /// The record as JSON values, for the shared vectors and the unified schedule.
    func jsonObject() -> [String: Any] {
        [
            "version": Self.version, "kind": kind,
            "subject": ["trip_id": tripID ?? NSNull(), "item_id": itemID ?? NSNull(), "key": key] as [String: Any],
            "day": day, "fire_at": fireAt.map(Self.instantText) ?? NSNull(), "expires_at": Self.instantText(expiresAt),
            "level": level,
            "facts": facts.mapValues { fact -> Any in
                switch fact {
                case .text(let text): text
                case .number(let number): number
                }
            },
            "sources": sources.map { ["title": $0.title, "url": $0.url, "checked_at": $0.checkedAt] },
            "dedupe_key": dedupeKey, "proposal": proposal,
        ]
    }

    /// `yyyy-MM-ddTHH:mm:ss+08:00`.
    static func instantText(_ date: Date) -> String { formatter.string(from: date) }

    private static let formatter: DateFormatter = {
        let formatter = DateFormatter()
        formatter.calendar = LioAttractionBookingRule.calendar
        formatter.locale = Locale(identifier: "en_US_POSIX")
        formatter.timeZone = LioAttractionBookingRule.calendar.timeZone
        formatter.dateFormat = "yyyy-MM-dd'T'HH:mm:ssxxx"
        return formatter
    }()
}

extension LioReminderPlanner {
    /// The visa-free stay records (kind `visa_stay`, A-5 #2849) as of `now`, computed on the phone: the passport
    /// country, the arrival day and the length of stay never leave it. The server's `cj_feasibility.visa_stay` is the
    /// same rule; both run `contracts/reminders/visa-stay-vectors.v1.json`.
    ///
    /// * Variants `3` and `1`: 09:00 Beijing on the third and on the last day before the last allowed day (arrival day
    ///   is day 1), when that day is on or after arrival, on or before the planned last day and before the rules'
    ///   review day. A transit stay is a card only: the rules carry no transit areas yet. A day whose 09:00 has passed
    ///   is a card only. Each lasts to the end of its own day.
    /// * Variant `limit`: one day over the limit as we count it; a question card, no days left, no notification.
    /// * Variant `mismatch`: the plan's last item (`tripLastDay`) is after the planned last day; dismiss only.
    static func stayTriggers(trip: LioArrivalTrip, tripLastDay: LioArrivalDay?, rules: LioArrivalRules,
                             now: Date) -> [LioReminderTrigger] {
        let today = LioArrivalDay(date: now)
        let decision = rules.evaluate(trip, today: today)
        let planned = trip.lastDay
        var result: [LioReminderTrigger] = []
        let counted: LioArrivalPolicy?
        switch decision.outcome {
        case .visaFree(let policy), .transit(let policy):
            counted = policy
            let isTransit = policy.kind == .transit
            let lastAllowed = trip.arrival.adding(days: policy.maxStayDays - 1)
            for left in stayWarningDays {
                let day = lastAllowed.adding(days: -left)
                guard day >= trip.arrival, day <= planned, day < rules.reviewDue, today <= day,
                      let morning = instant(day, hour: morningHour, minute: 0, second: 0),
                      let end = instant(day, hour: 23, minute: 59, second: 59) else { continue }
                let fire = !isTransit && morning > now ? morning : nil
                result.append(trigger(policy, day: lastAllowed, variant: "\(left)", fire: fire, expires: end,
                                      level: "notify",
                                      facts: ["policy_id": .text(policy.id), "kind": .text(policy.kind.rawValue),
                                              "max_days": .number(policy.maxStayDays),
                                              "arrival_day": .text(trip.arrival.description),
                                              "last_allowed_day": .text(lastAllowed.description),
                                              "planned_last_day": .text(planned.description),
                                              "days_left": .number(left)],
                                      proposal: ["open_official"] + (fire == nil ? [] : ["set_reminder"])
                                          + ["dismiss", "mute_kind"]))
            }
        case .checkOfficial(.stayAtLimit):
            counted = decision.limitPolicy
            if let policy = decision.limitPolicy, today <= planned,
               let end = instant(planned, hour: 23, minute: 59, second: 59) {
                result.append(trigger(policy, day: planned, variant: "limit", fire: nil, expires: end, level: "ask",
                                      facts: ["policy_id": .text(policy.id), "kind": .text(policy.kind.rawValue),
                                              "max_days": .number(policy.maxStayDays),
                                              "arrival_day": .text(trip.arrival.description),
                                              "planned_last_day": .text(planned.description)],
                                      proposal: ["open_official", "dismiss", "mute_kind"]))
            }
        default:
            counted = nil
        }
        if let policy = counted, let tripLastDay, tripLastDay > planned, today <= tripLastDay,
           let end = instant(tripLastDay, hour: 23, minute: 59, second: 59) {
            result.append(trigger(policy, day: planned, variant: "mismatch", fire: nil, expires: end, level: "ask",
                                  facts: ["arrival_day": .text(trip.arrival.description),
                                          "planned_last_day": .text(planned.description),
                                          "trip_last_day": .text(tripLastDay.description)],
                                  proposal: ["dismiss"]))
        }
        return result
    }

    private static func trigger(_ policy: LioArrivalPolicy, day: LioArrivalDay, variant: String, fire: Date?,
                                expires: Date, level: String, facts: [String: LioReminderTrigger.Fact],
                                proposal: [String]) -> LioReminderTrigger {
        LioReminderTrigger(kind: "visa_stay", tripID: nil, itemID: nil, key: policy.id, day: day.description,
                           variant: variant, fireAt: fire, expiresAt: expires, level: level, facts: facts,
                           sources: policy.sources.map {
                               .init(title: $0.publisher.zh, url: $0.url.absoluteString,
                                     checkedAt: policy.checkedAt.description)
                           },
                           proposal: proposal)
    }

    /// A Beijing time on a Beijing calendar day.
    private static func instant(_ day: LioArrivalDay, hour: Int, minute: Int, second: Int) -> Date? {
        guard let midnight = LioAttractionBookingRule.day(day.description) else { return nil }
        return LioAttractionBookingRule.calendar.date(bySettingHour: hour, minute: minute, second: second,
                                                      of: midnight)
    }
}
