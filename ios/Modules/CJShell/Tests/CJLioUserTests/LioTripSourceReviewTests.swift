import Foundation
import Testing
@testable import CJLioUser

/// #2838: the past-review line under the trip home's source rows, behind `G2CTripSourceReviewEnabled`.
struct LioTripSourceReviewTests {
    /// Noon in Beijing on the given day.
    private static func noon(_ day: String) -> Date {
        ISO8601DateFormatter().date(from: "\(day)T12:00:00+08:00")!
    }

    @Test func theSwitchIsOffUnlessTheBuildSaysYes() throws {
        #expect(LioTripSourceReview.infoKey == "G2CTripSourceReviewEnabled")
        #expect(!LioTripSourceReview.enabled(infoValue: nil))
        #expect(!LioTripSourceReview.enabled(infoValue: "NO"))
        #expect(!LioTripSourceReview.enabled(infoValue: true))
        #expect(LioTripSourceReview.enabled(infoValue: "YES"))
        #expect(!LioTripSourceReview.enabledInBuild, "the test bundle sets no flag")
        var root = URL(fileURLWithPath: #filePath)
        for _ in 0..<6 { root.deleteLastPathComponent() }
        func read(_ path: String) throws -> String {
            try String(contentsOf: root.appendingPathComponent(path), encoding: .utf8)
        }
        #expect(try read("ios/App/Info.plist")
            .contains("<key>G2CTripSourceReviewEnabled</key><string>$(G2C_TRIP_SOURCE_REVIEW_ENABLED)</string>"))
        #expect(try !read("ios/CJProbeApp.xcodeproj/project.pbxproj").contains("G2C_TRIP_SOURCE_REVIEW_ENABLED"),
                "off unless the release script passes it")
        #expect(try read("tooling/release/app_flags.json").contains("\"G2C_TRIP_SOURCE_REVIEW_ENABLED\""))
    }

    @Test(arguments: [LioLanguage.english, .chinese]) func theLineStartsOnTheThirtiethDay(language: LioLanguage) {
        func line(_ today: String) -> String? {
            LioTripSourceReview.line(checkedOn: "2026-12-10", now: Self.noon(today), language, enabled: true)
        }
        #expect(line("2026-12-10") == nil)
        #expect(line("2027-01-08") == nil)
        #expect(line("2027-01-09") == LioCatalogCardCopy.pastReview(language))
        #expect(line("2027-06-01") == LioCatalogCardCopy.pastReview(language))
    }

    @Test func switchedOffThereIsNoLineHoweverOldTheCheck() {
        #expect(LioTripSourceReview.line(checkedOn: "2026-12-10", now: Self.noon("2028-01-01"), .english, enabled: false) == nil)
    }

    @Test func aDayThatCannotBeReadSaysNothing() {
        #expect(LioTripSourceReview.line(checkedOn: "soon", now: Self.noon("2028-01-01"), .english, enabled: true) == nil)
    }

    @Test func aBookingRowUsesItsRulesCheckDay() throws {
        let rule = try #require(LioAttractionBookingRule.all.first)
        let checked = try #require(LioTripDay(rule.checkedOn))
        let fresh = Self.noon(checked.description)
        let old = fresh.addingTimeInterval(31 * 86_400)
        #expect(LioTripSourceReview.line(bookingID: rule.id, now: fresh, .chinese, enabled: true) == nil)
        #expect(LioTripSourceReview.line(bookingID: rule.id, now: old, .chinese, enabled: true)
                == LioCatalogCardCopy.pastReview(.chinese))
        #expect(LioTripSourceReview.line(bookingID: "no-such-rule", now: old, .chinese, enabled: true) == nil)
    }
}
