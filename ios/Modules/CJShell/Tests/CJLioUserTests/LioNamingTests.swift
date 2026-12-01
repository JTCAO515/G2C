import Testing
@testable import CJLioUser

struct LioNamingTests {
    private let enabled = LioRedesignFlags(info: [LioRedesignFlags.Flag.naming.rawValue: "YES"])
    private let disabled = LioRedesignFlags(info: [:])

    @Test func titlesUseTheOldOrNewNamesInBothLanguages() {
        let cases: [(LioNaming, (String, String), (String, String))] = [
            (.editTrip, ("Trip canvas", "行程画布"), ("Edit trip", "编辑行程")),
            (.openCanvas, ("Open trip canvas", "打开行程画布"), ("Edit trip", "编辑行程")),
            (.popularRoutes, ("Roadbook", "路书"), ("Popular routes", "热门路线")),
            (.savedRoutes, ("Roadbook", "路书"), ("Saved routes", "已保存的路线")),
            (.dayByDay, ("Day by day", "日程"), ("Day by day", "每天安排")),
            (.seePlan, ("See the plan", "查看日程"), ("See the plan", "查看每天安排")),
            (.arrivalDay, ("Arrival Mode", "落地模式"), ("Arrival day", "落地当天要办的事")),
            (.openArrival, ("Open Arrival Mode", "打开落地模式"), ("Arrival day", "落地当天要办的事")),
        ]
        #expect(cases.count == LioNaming.allCases.count)
        for (name, old, new) in cases {
            #expect(name.text(.english, flags: disabled) == old.0)
            #expect(name.text(.chinese, flags: disabled) == old.1)
            #expect(name.text(.english, flags: enabled) == new.0)
            #expect(name.text(.chinese, flags: enabled) == new.1)
        }
    }

    @Test func scheduleLabelsUseTodayTomorrowAndDayNumber() throws {
        let today = try #require(LioTripDay("2026-12-09"))
        let current = LioTripScheduleDay(number: 2, date: today, isToday: true, stops: [])
        let next = LioTripScheduleDay(number: 3, date: today.adding(days: 1), isToday: false, stops: [])
        let later = LioTripScheduleDay(number: 4, date: nil, isToday: false, stops: [])
        #expect(LioNaming.scheduleDay(current, today: today, .english, flags: enabled) == "Today")
        #expect(LioNaming.scheduleDay(next, today: today, .chinese, flags: enabled) == "明天")
        #expect(LioNaming.scheduleDay(later, today: today, .chinese, flags: enabled) == "第 4 天")
        #expect(LioNaming.scheduleDay(current, today: today, .chinese, flags: disabled) == "第 2 天")
        #expect(LioNaming.scheduleDay(next, today: today, .english, flags: disabled) == "Day 3")
        #expect(LioNaming.todoCount(3, .chinese, flags: enabled) == "要办的事 · 3 项")
        #expect(LioNaming.todoCount(3, .chinese, flags: disabled) == "3 项待办")
        #expect(LioNaming.showAllDays(5, .chinese, flags: enabled) == "查看每天安排（共 5 天）")
        #expect(LioNaming.showAllDays(5, .chinese, flags: disabled) == "查看完整日程（共 5 天）")
    }
}
