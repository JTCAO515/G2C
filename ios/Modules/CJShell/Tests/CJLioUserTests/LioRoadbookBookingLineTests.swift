import Foundation
import PDFKit
import Testing
@testable import CJLioUser

/// #1592: the booking line on roadbook stops and in the exported PDF.
@MainActor struct LioRoadbookBookingLineTests {
    private static let checked = LioAttractionBookingRule.day("2026-11-27")!
    private static let muchLater = LioAttractionBookingRule.day("2027-03-01")!

    private static func book() -> LioRoadbook {
        let palace = LioRoadbookTests.stop("s1", "09:00", place: LioRoadbookTests.place("故宫博物院", "Palace Museum"))
        let cafe = LioRoadbookTests.stop("s2", "13:00", place: LioRoadbookTests.place("街角咖啡", "Corner Cafe"))
        let day = LioRichItinerary.Day(number: 1, date: nil, theme: "老城", area: "东城", stops: [palace, cafe], legs: [])
        return LioRoadbookTests.roadbook(.init(title: "北京一日", undated: true, days: [day], lodgingArea: "", hotels: []))
    }

    @Test func onlyASightWithARuleGetsALine() {
        let palace = LioRoadbookTests.place("故宫博物院", "Palace Museum")
        let zh = LioAttractionBookingRule.roadbookLine(for: palace, language: .chinese, on: Self.checked)
        #expect(zh?.hasPrefix("预约：需实名预约") == true, "\(zh ?? "nil")")
        let en = LioAttractionBookingRule.roadbookLine(for: palace, language: .english, on: Self.checked)
        #expect(en?.hasPrefix("Booking: Booking required") == true, "\(en ?? "nil")")
        let cafe = LioRoadbookTests.place("故宫旁的咖啡馆", "Cafe by the Palace Museum")
        #expect(LioAttractionBookingRule.roadbookLine(for: cafe, language: .chinese, on: Self.checked) == nil)
    }

    @Test func aRuleDueForReviewGivesNoNumbers() {
        let palace = LioRoadbookTests.place("故宫博物院", "Palace Museum")
        #expect(LioAttractionBookingRule.roadbookLine(for: palace, language: .chinese, on: Self.muchLater)
            == "预约：规则可能已变化，请查官方渠道")
    }

    @Test func thePDFCarriesTheLineOnlyWithBookingRulesOn() throws {
        // PDFKit puts a space after full-width punctuation when it reads text back, so spaces are dropped.
        func text(_ bookingRules: Bool) throws -> String {
            let data = LioRoadbookPDF.data(for: Self.book(), language: .chinese, bookingRules: bookingRules,
                                           today: Self.checked)
            return try #require(PDFDocument(data: data)?.string).replacingOccurrences(of: " ", with: "")
        }
        #expect(try text(true).components(separatedBy: "预约：需实名预约").count == 2, "once, for the palace only")
        #expect(try !text(false).contains("预约："))
    }
}
