import Foundation
import Testing
@testable import CJLioUser

/// The visa-free stay vectors shared with the server (A-5 #2849): `contracts/reminders/visa-stay-vectors.v1.json`.
/// `cj_feasibility.visa_stay` runs the same cases; both must give the same outcome and exactly the same records.
struct LioVisaStayVectorTests {
    private static var vectorsURL: URL {
        URL(fileURLWithPath: #filePath)
            .deletingLastPathComponent().deletingLastPathComponent().deletingLastPathComponent()
            .deletingLastPathComponent().deletingLastPathComponent().deletingLastPathComponent()
            .appendingPathComponent("contracts/reminders/visa-stay-vectors.v1.json")
    }

    private static func vectors() throws -> [String: Any] {
        try #require(JSONSerialization.jsonObject(with: Data(contentsOf: vectorsURL)) as? [String: Any])
    }

    private static func instant(_ text: String) -> Date? {
        let formatter = ISO8601DateFormatter()
        formatter.formatOptions = [.withInternetDateTime]
        return formatter.date(from: text)
    }

    /// Canonical JSON bytes, so records compare whatever the key order.
    private static func canonical(_ value: Any) throws -> Data {
        try JSONSerialization.data(withJSONObject: value, options: [.sortedKeys, .fragmentsAllowed])
    }

    private static func outcome(_ decision: LioArrivalDecision) -> (String, String?) {
        switch decision.outcome {
        case .visaFree(let policy): ("visa_free", policy.id)
        case .transit(let policy): ("transit", policy.id)
        case .visaRequired: ("visa_required", nil)
        case .checkOfficial(let reason):
            switch reason {
            case .notCovered: ("check_official:not_covered", nil)
            case .notVerified: ("check_official:not_verified", nil)
            case .policyEnded: ("check_official:policy_ended", nil)
            case .policyMayEndDuringTrip: ("check_official:policy_may_end_during_trip", nil)
            case .overdueForReview: ("check_official:overdue_for_review", nil)
            case .stayAtLimit: ("check_official:stay_at_limit", decision.limitPolicy?.id)
            }
        }
    }

    @Test func theVectorRulesAreAValidRulesFile() throws {
        let rules = try LioArrivalRules.decode(Self.canonical(try #require(Self.vectors()["rules"])))
        #expect(rules.reviewDue.description == "2027-03-08")
        #expect(rules.policies.count == 4 && rules.countries.count == 5)
    }

    @Test func everySharedCaseGivesTheExpectedOutcomeAndRecords() throws {
        let vectors = try Self.vectors()
        #expect(vectors["version"] as? String == "visa-stay-vectors.1")
        let rules = try LioArrivalRules.decode(Self.canonical(try #require(vectors["rules"])))
        let cases = try #require(vectors["cases"] as? [[String: Any]])
        #expect(cases.count >= 30)
        for item in cases {
            let name = item["name"] as? String ?? "?"
            let trip = try #require(item["trip"] as? [String: Any], "\(name)")
            let expect = try #require(item["expect"] as? [String: Any], "\(name)")
            let arrival = try #require(LioArrivalDay(trip["arrival"] as? String ?? ""), "\(name)")
            let now = try #require(Self.instant(item["now"] as? String ?? ""), "\(name)")
            let travel = LioArrivalTrip(countryCode: trip["country"] as? String ?? "", arrival: arrival,
                                        stayDays: trip["stay_days"] as? Int ?? -1,
                                        onwardToThirdCountry: trip["onward"] as? Bool ?? false)
            let tripLast = (trip["trip_last_day"] as? String).flatMap(LioArrivalDay.init)

            let (outcome, policy) = Self.outcome(rules.evaluate(travel, today: LioArrivalDay(date: now)))
            #expect(outcome == expect["outcome"] as? String, "\(name)")
            #expect(policy == expect["policy"] as? String, "\(name)")

            let records = LioReminderPlanner.stayTriggers(trip: travel, tripLastDay: tripLast, rules: rules, now: now)
                .map { $0.jsonObject() }
            let expected = try #require(expect["triggers"] as? [Any], "\(name)")
            #expect(try Self.canonical(records) == Self.canonical(expected), "\(name)")
        }
    }

    /// The notifications the phone really schedules (`stay` then `stayRequests`) fire exactly at the records'
    /// `fire_at`, case by case: the shared vectors pin the production path too, not only `stayTriggers` (review P2).
    @Test func theScheduledNotificationsFireAtTheRecordsFireAt() throws {
        let vectors = try Self.vectors()
        let rules = try LioArrivalRules.decode(Self.canonical(try #require(vectors["rules"])))
        let scope = LioAttractionReminderScope(account: "6F1B0C52-4F2E-4C58-9E57-0C1B8E6A7D01")
        var scheduled = 0
        for item in try #require(vectors["cases"] as? [[String: Any]]) {
            let name = item["name"] as? String ?? "?"
            let trip = try #require(item["trip"] as? [String: Any], "\(name)")
            let now = try #require(Self.instant(item["now"] as? String ?? ""), "\(name)")
            let arrival = try #require(LioArrivalDay(trip["arrival"] as? String ?? ""), "\(name)")
            let stayDays = trip["stay_days"] as? Int ?? -1
            let onward = trip["onward"] as? Bool ?? false
            var profile = LioTravelProfile()
            profile.nationality = trip["country"] as? String
            profile.arrival = LioTripDay(arrival.description)
            profile.stayDays = stayDays
            profile.onwardToThirdCountry = onward
            let fired = LioReminderPlanner.stay(profile: profile, rules: rules, today: LioArrivalDay(date: now))
                .map { LioReminderPlanner.stayRequests($0, now: now, language: .english, scope: scope).map(\.fire) } ?? []
            let travel = LioArrivalTrip(countryCode: trip["country"] as? String ?? "", arrival: arrival,
                                        stayDays: stayDays, onwardToThirdCountry: onward)
            let expected = LioReminderPlanner.stayTriggers(trip: travel, tripLastDay: nil, rules: rules, now: now)
                .compactMap(\.fireAt)
            #expect(fired == expected, "\(name)")
            scheduled += fired.count
        }
        #expect(scheduled >= 10)
    }

    @Test func recordsCarryTheirOwnDedupeKey() throws {
        let rules = try LioArrivalRules.decode(Self.canonical(try #require(Self.vectors()["rules"])))
        let trip = LioArrivalTrip(countryCode: "AA", arrival: try #require(LioArrivalDay("2026-12-10")), stayDays: 30,
                                  onwardToThirdCountry: false)
        let found = LioReminderPlanner.stayTriggers(trip: trip, tripLastDay: nil, rules: rules,
                                                    now: try #require(Self.instant("2026-12-10T08:00:00+08:00")))
        #expect(found.map(\.dedupeKey) == ["visa_stay:p-free-30:2027-01-08:3", "visa_stay:p-free-30:2027-01-08:1"])
    }
}
