import Foundation
import Testing
@testable import CJLioUser

/// The release reminder vectors shared with the server (A-2 #2846): `contracts/reminders/booking-release-vectors.v1.json`.
/// The server's `cj_feasibility.reminders.booking_plan` runs the same cases, so a sight in a trip and the same sight
/// set from the booking page give the same moment and the same notification.
struct LioAttractionReminderVectorTests {
    struct Vectors: Decodable {
        let version: String
        let reviewDays: Int
        let cases: [Case]
        enum CodingKeys: String, CodingKey { case version, reviewDays = "review_days", cases }
    }

    struct Case: Decodable {
        let name: String
        let rule: Rule
        let visit: String
        let now: String
        let expect: Expect
    }

    struct Rule: Decodable {
        let requirement: String
        let windowDays: Int?
        let releaseTime: String?
        let checkedOn: String
        enum CodingKeys: String, CodingKey {
            case requirement, windowDays = "window_days", releaseTime = "release_time", checkedOn = "checked_on"
        }
    }

    struct Expect: Decodable {
        let plan: String
        let firstDay: String?
        let opens: String?
        let fire: String?
        enum CodingKeys: String, CodingKey { case plan, firstDay = "first_day", opens, fire }
    }

    private static var vectorsURL: URL {
        URL(fileURLWithPath: #filePath)
            .deletingLastPathComponent().deletingLastPathComponent().deletingLastPathComponent()
            .deletingLastPathComponent().deletingLastPathComponent().deletingLastPathComponent()
            .appendingPathComponent("contracts/reminders/booking-release-vectors.v1.json")
    }

    private static func vectors() throws -> Vectors {
        try JSONDecoder().decode(Vectors.self, from: Data(contentsOf: vectorsURL))
    }

    private static func instant(_ text: String) -> Date? {
        let formatter = ISO8601DateFormatter()
        formatter.formatOptions = [.withInternetDateTime]
        return formatter.date(from: text)
    }

    private static func rule(_ rule: Rule) -> LioAttractionBookingRule {
        let requirement: LioAttractionBookingRule.Requirement = switch rule.requirement {
        case "required": .required
        case "booking_or_on_site": .bookingOrOnSite
        case "not_required": .notRequired
        default: .unknown
        }
        let clock = rule.releaseTime.map { text -> LioAttractionBookingRule.Clock in
            let parts = text.split(separator: ":").compactMap { Int($0) }
            return LioAttractionBookingRule.Clock(hour: parts[0], minute: parts[1])
        }
        return LioAttractionBookingRule(
            id: "vector.rule", nameEN: "Vector", nameZH: "向量", cityEN: "Beijing", cityZH: "北京", aliases: [],
            requirement: requirement, windowDays: rule.windowDays, releaseTime: clock, passport: .notStated,
            closedWeekdays: nil, openOnPublicHolidays: false, limitsEN: [], limitsZH: [], notesEN: [], notesZH: [],
            officialChannel: .init(nameEN: "Official", nameZH: "官方", url: URL(string: "https://example.org/")!),
            partnerLinks: false, sources: [URL(string: "https://example.org/")!], checkedOn: rule.checkedOn)
    }

    /// The plan as the vectors name it: (name, first day, opens, fire).
    private static func described(_ plan: LioAttractionReminder.Plan, visit: Date, window: Int?)
        -> (String, String?, Date?, Date?) {
        let calendar = LioAttractionBookingRule.calendar
        func day(_ date: Date) -> String { LioAttractionReminder.dayKey(date) }
        let first = window.flatMap { calendar.date(byAdding: .day, value: -$0, to: visit) }.map(day)
        switch plan {
        case .exact(let opens, let fire): return ("exact", first, opens, fire)
        case .firstDay(let firstDay, let fire): return ("first_day", day(firstDay), nil, fire)
        case .opensSoon(let opens): return ("opens_soon", first, opens, nil)
        case .alreadyOpen: return ("already_open", first, nil, nil)
        case .unknownWindow: return ("unknown_window", nil, nil, nil)
        case .notNeeded: return ("not_needed", nil, nil, nil)
        case .pastVisit: return ("past_visit", nil, nil, nil)
        case .stale: return ("stale", nil, nil, nil)
        }
    }

    @Test func theReviewPeriodIsTheApps() throws {
        #expect(try Self.vectors().reviewDays == LioAttractionBookingRule.reviewDays)
        #expect(try Self.vectors().version == "booking-release-vectors.1")
    }

    @Test func everySharedCaseGivesTheExpectedPlan() throws {
        let vectors = try Self.vectors()
        #expect(vectors.cases.count >= 20)
        for item in vectors.cases {
            let visit = try #require(LioAttractionBookingRule.day(item.visit), "\(item.name)")
            let now = try #require(Self.instant(item.now), "\(item.name)")
            let plan = LioAttractionReminder.plan(for: Self.rule(item.rule), visit: visit, now: now)
            let (name, first, opens, fire) = Self.described(plan, visit: visit, window: item.rule.windowDays)
            #expect(name == item.expect.plan, "\(item.name)")
            let expectedFire = try item.expect.fire.map { try #require(Self.instant($0), "\(item.name)") }
            #expect(fire == expectedFire, "\(item.name)")
            // The App's plan carries the release instant only while it is ahead (exact, opens_soon); for already_open
            // only the server records it (`opens_at`), so it is not compared here.
            if name == "exact" || name == "opens_soon" {
                let expectedOpens = try item.expect.opens.map { try #require(Self.instant($0), "\(item.name)") }
                #expect(opens == expectedOpens, "\(item.name)")
            }
            if item.expect.firstDay != nil {
                #expect(first == item.expect.firstDay, "\(item.name)")
            }
        }
    }
}
