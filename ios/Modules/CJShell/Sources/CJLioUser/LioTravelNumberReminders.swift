import Foundation

/// A-6 (#2850): the number the traveller gave in the "arrival" step (`LioTripProfile.arrivalNumber`), read as a train
/// or a flight. The step asks for "flight or train" in one box, so the shape decides:
///
/// * A train is an optional class letter (G, D, C, Z, T, K, Y, L, S, P, A) and one to four digits (`LioTrainLookup`).
/// * Anything else that FLIGHTS.1 accepts and has a letter is a flight (`LioFlightQuery.pattern`).
///
/// A train shape always wins: `G1234` is the G-train, not airline "G1". Flights of a two-character airline code and
/// three digits that look like a train (K6123) are read as trains; the train card only sends the traveller to 12306,
/// and no flight number is ever sent anywhere on a guess.
enum LioTravelNumber: Equatable, Sendable {
    case train(String)
    case flight(String)

    init?(_ raw: String?) {
        guard let raw else { return nil }
        let train = LioTrainLookup.normalize(raw)
        if !train.isEmpty, train.range(of: LioTrainLookup.pattern, options: .regularExpression) != nil {
            self = .train(train)
            return
        }
        let flight = LioFlightQuery.normalize(raw)
        guard flight.range(of: LioFlightQuery.pattern, options: .regularExpression) != nil,
              flight.contains(where: \.isLetter) else { return nil }
        self = .flight(flight)
    }
}

/// A-6 (#2850): the two reminder kinds about the traveller's own train or flight into China, as REMINDER-TRIGGER.1
/// records computed on the phone. The number stays on the phone; only a flight check sends it, through our server, to
/// VariFlight (FLIGHTS.1), and only once the traveller turned flight changes on.
///
/// * `train_check`: 18:00 Beijing the day before, "check your train on 12306". No status is shown: there is no train
///   data we may use (`LioTrainLookup`).
/// * `flight_change`: from a FLIGHTS.1 row, a cancelled flight, a planned departure 30 minutes or more later or
///   earlier than when we first saw it, or a status that says delayed (without minutes: FLIGHTS.1 forwards no
///   estimated time; adding it waits for real queries, reminders 974). Checks run only in the 24 hours before
///   take-off, at least 2 hours apart, at most 6 a flight (`LioFlightWatch`). A failed or refused check says nothing.
///   Build 100 sends no flight check at all (JT 3A): the kind stays off.
enum LioTravelNumberReminders {
    static let trainKind = "train_check"
    static let flightKind = "flight_change"
    /// The train reminder fires at this Beijing hour on the day before.
    static let trainEveningHour = 18
    static let changeThresholdMinutes = 30
    static let train12306 = LioReminderTrigger.Source(title: "中国铁路12306", url: "https://www.12306.cn/en/index.html",
                                                       checkedAt: "2026-12-10")

    // MARK: train_check

    /// The train record for a trip arriving on `day` by `number`, as of `now`; nil once that day is over.
    /// Before 18:00 the day before it carries a notification time; after that it is a card only.
    static func trainCheck(number: String, day: LioTripDay, tripID: String? = nil, now: Date) -> LioReminderTrigger? {
        guard let start = LioAttractionBookingRule.day(day.description),
              let end = calendar.date(bySettingHour: 23, minute: 59, second: 59, of: start), now <= end,
              let before = calendar.date(byAdding: .day, value: -1, to: start),
              let evening = calendar.date(bySettingHour: trainEveningHour, minute: 0, second: 0, of: before)
        else { return nil }
        let fire = evening > now ? evening : nil
        return LioReminderTrigger(kind: trainKind, tripID: tripID, itemID: nil, key: number, day: day.description,
                                  variant: nil, fireAt: fire, expiresAt: end, level: "notify",
                                  facts: ["train_number": .text(number), "departure_day": .text(day.description)],
                                  sources: [train12306], proposal: ["open_official", "dismiss", "mute_kind"])
    }

    /// The train record for the profile's arrival number, when it reads as a train and the trip has an arrival day;
    /// nil for a flight, no number or no day. The arrival day is the day the train runs.
    static func trainCheck(profile: LioTravelProfile, now: Date) -> LioReminderTrigger? {
        guard case .train(let number)? = LioTravelNumber(profile.arrivalNumber), let day = profile.arrival else { return nil }
        return trainCheck(number: number, day: day, now: now)
    }

    /// The train check's notification (A-1 §5): at the record's `fire_at`, the App's own words, Beijing time only.
    static func trainRequest(_ trigger: LioReminderTrigger, scope: LioAttractionReminderScope, now: Date,
                             language: LioLanguage) -> LioAttractionReminder.Request? {
        guard trigger.reminderKind == .trainCheck, let fire = trigger.fireAt, fire > now,
              let id = LioServerReminderPlanner.identifier(trigger, scope: scope) else { return nil }
        let day = LioAttractionBookingRule.day(trigger.day).map { LioAttractionReminder.visitText($0, language) } ?? trigger.day
        return .init(id: id, fire: fire,
                     title: language.text("Your train \(trigger.key) is tomorrow", "明天的车次 \(trigger.key)"),
                     body: language.text(
                        "As of your trip when you last opened the app: you travel on \(trigger.key) on \(day). Check it on 12306 before you go; times and platforms come from there.",
                        "按你上次打开 App 时的行程，你\(day)坐 \(trigger.key)。出发前请到 12306 核对车次，时间和检票口以 12306 为准。"))
    }

    // MARK: flight_change

    /// Whether a flight check may be sent now, so that the checks fall in the 24 hours before take-off:
    ///
    /// * take-off known (a reply's planned departure from an airport in China): from 24 hours before it until it;
    /// * else landing known (the planned arrival, at the Chinese airport the number is for): from 36 hours before it
    ///   until it, since the departure airport's clock is unknown and a long flight takes up to 12 hours;
    /// * else (no reply yet): one first check, from 12:00 Beijing the day before arrival to the arrival day's end, to
    ///   learn the times; a second only if the first failed, so the allowance is not spent before the times are known.
    static func flightCheckDue(_ watch: LioFlightWatch, arrival: LioTripDay, now: Date) -> Bool {
        guard watch.checks.count < LioFlightWatch.maximumChecks else { return false }
        if let last = watch.checks.max(), now.timeIntervalSince(last) < LioFlightWatch.minimumGap { return false }
        if let departs = watch.departsAt {
            return now < departs && departs.timeIntervalSince(now) <= 24 * 3600
        }
        if let lands = watch.arrivesAt {
            return now < lands && lands.timeIntervalSince(now) <= 36 * 3600
        }
        guard watch.checks.count < LioFlightWatch.checksBeforeTimesKnown,
              let start = LioAttractionBookingRule.day(arrival.description),
              let before = calendar.date(byAdding: .day, value: -1, to: start),
              let from = calendar.date(bySettingHour: 12, minute: 0, second: 0, of: before),
              let end = calendar.date(bySettingHour: 23, minute: 59, second: 59, of: start) else { return false }
        return now >= from && now <= end
    }

    /// The record for one FLIGHTS.1 row of the watched flight, or nil when nothing changed enough to say so. A card
    /// only (`fire_at` null): flight changes are not notified (A-1 §2, `LioReminderKind.canNotify`).
    ///
    /// In order: cancelled; a planned departure moved 30 minutes or more from `baseline` (the planned departure as
    /// first seen, the supplier's own text; `delay_minutes` is negative when it moved earlier); a status that says
    /// delayed. Times are compared as the supplier wrote them, in the departure airport's own clock (FLIGHTS.1 does not
    /// convert), so no time zone is assumed; a bare `HH:mm` never makes a "moved" card, though a cancelled or delayed
    /// status still does. `open_official` waits for an airline and airport page table (#3010).
    static func flightChange(_ row: LioFlightStatus, baseline: String?, arrival: LioTripDay, tripID: String? = nil,
                             now: Date) -> LioReminderTrigger? {
        guard let start = LioAttractionBookingRule.day(arrival.description),
              let end = calendar.date(bySettingHour: 23, minute: 59, second: 59, of: start), now <= end else { return nil }
        let scheduled = baseline ?? row.plannedDeparture
        let variant: String
        var facts: [String: LioReminderTrigger.Fact] = ["flight_number": .text(row.flightNumber)]
        if let status = row.status { facts["status"] = .text(status) }
        if let scheduled { facts["scheduled_departure"] = .text(scheduled) }
        if isCancelled(row.status) {
            variant = "cancelled"
        } else if let scheduled, let from = supplierTime(scheduled),
                  let newText = row.plannedDeparture, let to = supplierTime(newText),
                  abs(minutes(from, to)) >= changeThresholdMinutes {
            variant = "moved-" + compact(newText)
            facts["new_departure"] = .text(newText)
            facts["delay_minutes"] = .number(minutes(from, to))
        } else if isDelayed(row.status) {
            variant = "delayed"
        } else {
            return nil
        }
        return LioReminderTrigger(kind: flightKind, tripID: tripID, itemID: nil, key: row.flightNumber,
                                  day: arrival.description, variant: variant, fireAt: nil, expiresAt: end,
                                  level: "notify", facts: facts,
                                  sources: [.init(title: "飞常准", url: "https://www.variflight.com/",
                                                  checkedAt: LioTripDay(date: now, timeZone: calendar.timeZone).description)],
                                  proposal: ["dismiss", "mute_kind"])
    }

    /// One flight check, as the phone would run it: nothing while the kind is off or the check is not due; otherwise
    /// one FLIGHTS.1 lookup through `fetch`, noted in `watch` whether it answered or not. A failed lookup, an empty
    /// reply or a row for another flight says nothing and shows no error (A-1, #2850). Build 100 never calls it with
    /// `enabled` true (JT 3A).
    @MainActor static func checkFlight(number: String, arrival: LioTripDay, watch: inout LioFlightWatch, enabled: Bool,
                            departureInChina: Bool, tripID: String? = nil, now: Date,
                            fetch: (LioFlightQuery) async throws -> LioFlightLookupResult) async -> LioReminderTrigger? {
        guard enabled, watch.number == number, watch.day == arrival.description,
              flightCheckDue(watch, arrival: arrival, now: now) else { return nil }
        let query = LioFlightQuery(number: number, day: arrival.description)
        let row: LioFlightStatus?
        do {
            row = try await fetch(query).flights.first { $0.flightNumber == number }
        } catch {
            row = nil
        }
        let baseline = watch.baseline
        watch.record(row, at: now, departureInChina: departureInChina)  // after reading the baseline
        guard let row else { return nil }
        return flightChange(row, baseline: baseline ?? row.plannedDeparture, arrival: arrival, tripID: tripID, now: now)
    }

    /// The supplier's status words for a cancelled flight (VariFlight writes Chinese; English kept for safety).
    static func isCancelled(_ status: String?) -> Bool {
        guard let status else { return false }
        return status.contains("取消") || status.lowercased().contains("cancel")
    }

    /// The supplier's status words for a delayed flight.
    static func isDelayed(_ status: String?) -> Bool {
        guard let status else { return false }
        return status.contains("延误") || status.lowercased().contains("delay")
    }

    /// A full supplier time, `yyyy-MM-dd HH:mm[:ss]`, read on a fixed clock; nil for anything else (a bare `HH:mm`
    /// cannot be compared across midnight, so it never makes a change).
    static func supplierTime(_ text: String) -> Date? {
        let formatter = DateFormatter()
        formatter.locale = Locale(identifier: "en_US_POSIX")
        formatter.timeZone = TimeZone(identifier: "UTC")
        for format in ["yyyy-MM-dd HH:mm:ss", "yyyy-MM-dd HH:mm"] {
            formatter.dateFormat = format
            if let date = formatter.date(from: text) { return date }
        }
        return nil
    }

    private static func minutes(_ from: Date, _ to: Date) -> Int { Int((to.timeIntervalSince(from) / 60).rounded()) }

    /// `2026-12-12 09:40:00` → `202612120940`, for the variant.
    private static func compact(_ text: String) -> String { String(text.filter(\.isNumber).prefix(12)) }

    private static var calendar: Calendar { LioAttractionBookingRule.calendar }
}

/// What the phone keeps about one watched flight: when it was checked and the take-off time once a reply gave one.
/// Kept per account with the other reminder state; never uploaded.
struct LioFlightWatch: Codable, Equatable, Sendable {
    static let maximumChecks = 6
    static let minimumGap: TimeInterval = 2 * 3600
    /// Checks allowed before any reply told us the flight's times.
    static let checksBeforeTimesKnown = 2

    let number: String
    /// `yyyy-MM-dd`, the arrival day.
    let day: String
    var checks: [Date] = []
    /// The planned departure as first seen, the supplier's own text: changes are measured from it.
    var baseline: String?
    /// Take-off and landing as instants, from the newest reply that gave them (see `record`).
    var departsAt: Date?
    var arrivesAt: Date?

    /// Notes one check at `now`; `row` is nil when the check failed or found no flight. The first planned departure
    /// becomes the baseline. The supplier writes each time in its own airport's clock: landing is at the Chinese
    /// airport this number is for (Beijing time), take-off only when `departureInChina`; both follow the newest reply.
    mutating func record(_ row: LioFlightStatus?, at now: Date, departureInChina: Bool) {
        checks.append(now)
        guard let row else { return }
        if let planned = row.plannedDeparture {
            if baseline == nil { baseline = planned }
            if departureInChina, let local = LioTravelNumberReminders.supplierTime(planned) {
                departsAt = local.addingTimeInterval(-8 * 3600)
            }
        }
        if let landing = row.plannedArrival.flatMap(LioTravelNumberReminders.supplierTime) {
            arrivesAt = landing.addingTimeInterval(-8 * 3600)
        }
    }
}
