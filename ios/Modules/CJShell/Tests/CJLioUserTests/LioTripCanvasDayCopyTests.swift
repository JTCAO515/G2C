import Foundation
import Testing
@testable import CJLioUser

/// #2694: the canvas day heading reads its date as the trip home does and tags today and tomorrow.
struct LioTripCanvasDayCopyTests {
    private let shanghai = TimeZone(identifier: "Asia/Shanghai")!

    private func instant(_ text: String) -> Date {
        ISO8601DateFormatter().date(from: text)!
    }

    @Test func titleUsesTheTripHomeDate() {
        #expect(LioTripCanvasDayCopy.title(number: 2, date: "2026-12-09", .english) == "Day 2 · 9 Dec")
        #expect(LioTripCanvasDayCopy.title(number: 2, date: "2026-12-09", .chinese) == "第 2 天 · 12月9日")
    }

    @Test func titleWithoutADateOrWithAnOddOne() {
        #expect(LioTripCanvasDayCopy.title(number: 1, date: nil, .chinese) == "第 1 天")
        #expect(LioTripCanvasDayCopy.title(number: 1, date: "", .english) == "Day 1")
        #expect(LioTripCanvasDayCopy.title(number: 3, date: "Saturday", .english) == "Day 3 · Saturday")
    }

    @Test func todayAndTomorrowFollowTheLocalDay() {
        // 2026-12-09 00:30 in Shanghai is still 8 December in UTC.
        let now = instant("2026-12-08T16:30:00Z")
        #expect(LioTripCanvasDayCopy.relative(date: "2026-12-09", now: now, timeZone: shanghai) == .today)
        #expect(LioTripCanvasDayCopy.relative(date: "2026-12-10", now: now, timeZone: shanghai) == .tomorrow)
        #expect(LioTripCanvasDayCopy.relative(date: "2026-12-08", now: now, timeZone: shanghai) == nil)
        #expect(LioTripCanvasDayCopy.relative(date: "2026-12-11", now: now, timeZone: shanghai) == nil)
        #expect(LioTripCanvasDayCopy.relative(date: nil, now: now, timeZone: shanghai) == nil)
        #expect(LioTripCanvasDayCopy.relative(date: "soon", now: now, timeZone: shanghai) == nil)
    }

    @Test func tagsAndTheOpenTravelLineAreBilingual() {
        #expect(LioTripCanvasDayCopy.tag(.today, .chinese) == "今天")
        #expect(LioTripCanvasDayCopy.tag(.tomorrow, .english) == "Tomorrow")
        #expect(!LioTripCanvasDayCopy.allTravelOpen(.english).isEmpty)
        #expect(LioTripCanvasDayCopy.allTravelOpen(.chinese) != LioTripCanvasDayCopy.allTravelOpen(.english))
    }
}
