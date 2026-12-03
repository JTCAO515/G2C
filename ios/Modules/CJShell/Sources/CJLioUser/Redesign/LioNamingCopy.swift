/// Names for the same destinations and sections in both languages. Turning off RDNaming restores each surface's
/// existing wording, including the action labels.
enum LioNaming: CaseIterable {
    case editTrip, openCanvas, popularRoutes, savedRoutes, dayByDay, seePlan, arrivalDay, openArrival

    func text(_ language: LioLanguage, flags: LioRedesignFlags = .current) -> String {
        let names: (previous: (String, String), updated: (String, String)) = switch self {
        case .editTrip: (("Trip canvas", "行程画布"), ("Edit trip", "编辑行程"))
        case .openCanvas: (("Open trip canvas", "打开行程画布"), ("Edit trip", "编辑行程"))
        case .popularRoutes: (("Roadbook", "路书"), ("Popular routes", "热门路线"))
        case .savedRoutes: (("Roadbook", "路书"), ("Saved routes", "已保存的路线"))
        case .dayByDay: (("Day by day", "日程"), ("Day by day", "每天安排"))
        case .seePlan: (("See the plan", "查看日程"), ("See the plan", "查看每天安排"))
        case .arrivalDay: (("Arrival Mode", "落地模式"), ("Arrival day", "落地当天要办的事"))
        case .openArrival: (("Open Arrival Mode", "打开落地模式"), ("Arrival day", "落地当天要办的事"))
        }
        let name = flags[.naming] ? names.updated : names.previous
        return language.text(name.0, name.1)
    }

    static func todoCount(_ count: Int, _ language: LioLanguage, flags: LioRedesignFlags = .current) -> String {
        flags[.naming]
            ? language.text("To-do · \(count)", "要办的事 · \(count) 项")
            : language.text("\(count) to do", "\(count) 项待办")
    }

    static func scheduleDay(_ day: LioTripScheduleDay, today: LioTripDay, _ language: LioLanguage,
                            flags: LioRedesignFlags = .current) -> String {
        if flags[.naming] {
            if day.isToday { return language.text("Today", "今天") }
            if day.date == today.adding(days: 1) { return language.text("Tomorrow", "明天") }
        }
        return language.text("Day \(day.number)", "第 \(day.number) 天")
    }

    static func showAllDays(_ count: Int, _ language: LioLanguage, flags: LioRedesignFlags = .current) -> String {
        flags[.naming]
            ? language.text("See all \(count) days", "查看每天安排（共 \(count) 天）")
            : language.text("See all \(count) days", "查看完整日程（共 \(count) 天）")
    }
}
