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

/// Shared copy and order for the floating 4-tab bar (Trips · Toolkit · Me · Lio).
enum LioTabCopy {
    static let displayOrder: [LioTab] = [.trips, .tools, .me, .chat]

    static func identifier(_ tab: LioTab) -> String {
        switch tab {
        case .trips: "lio.tab.trips"
        case .tools: "lio.tab.tools"
        case .me: "lio.tab.me"
        case .chat: "lio.tab.chat"
        }
    }

    static func title(_ tab: LioTab, language: LioLanguage) -> String {
        switch tab {
        case .trips: language.text("Trips", "行程")
        case .tools: language.text("Toolkit", "工具箱")
        case .me: language.text("Me", "我的")
        case .chat: "Lio"
        }
    }

    static func symbol(_ tab: LioTab) -> String {
        switch tab {
        case .trips: "calendar"
        case .tools: "circle.grid.2x2"
        case .me: "person.crop.circle"
        case .chat: "sparkles"
        }
    }
}

/// Pure layout specification for the Wave 1 Toolkit screen (`01-Go2China-产品结论与技术构想.md` §三).
enum LioToolkitLayout {
    static func title(_ language: LioLanguage) -> String {
        LioTabCopy.title(.tools, language: language)
    }

    enum QuickSlot: String, CaseIterable, Identifiable, Sendable {
        case translate, shop, ride, transport, roadbook, nearby

        var id: String { rawValue }

        var symbol: String {
            switch self {
            case .translate: "character.bubble"
            case .shop: "bag.fill"
            case .ride: "car.fill"
            case .transport: "tram.fill"
            case .roadbook: "book.closed"
            case .nearby: "mappin.and.ellipse"
            }
        }

        func title(_ language: LioLanguage) -> String {
            switch self {
            case .translate: language.text("Translate", "翻译")
            case .shop: language.text("Shop", "购物")
            case .ride: language.text("Ride", "打车")
            case .transport: language.text("Transport", "交通")
            case .roadbook: language.text("Roadbook", "路书")
            case .nearby: language.text("Nearby", "附近")
            }
        }

        func subtitle(_ language: LioLanguage) -> String {
            switch self {
            case .translate: language.text("Text, voice & photo scan", "文字、语音与拍照扫描")
            case .shop: language.text("Barcode, compare & gifts", "条码、比价与挑礼物")
            case .ride: language.text("Instant ride & address", "即时打车")
            case .transport: language.text("Metro, rail, flights & hubs", "地铁、列车、航班与枢纽")
            case .roadbook: language.text("Your travel handbook", "旅行手册")
            case .nearby: language.text("Food, sights & shops", "餐饮、咖啡、景点与购物")
            }
        }

        func identifier(visible: Set<LioTool>) -> String {
            switch self {
            case .shop: "lio.tools.shop"
            default: tool(visible: visible).identifier
            }
        }

        /// Resolves the target tool for this slot. Transport falls back to Metro when full Transport isn't enabled.
        func tool(visible: Set<LioTool>) -> LioTool {
            switch self {
            case .translate: .translation
            case .shop: .scan
            case .ride: .taxi
            case .transport: visible.contains(.transport) ? .transport : .metro
            case .roadbook: .roadbook
            case .nearby: .nearby
            }
        }

        func route(visible: Set<LioTool>) -> LioRoute? {
            switch self {
            case .shop:
                LioRoute(tool: .scan, parameters: ["mode": "shop"])
            default:
                LioRoute(tool: tool(visible: visible))
            }
        }
    }

    enum PicksSlot: String, CaseIterable, Identifiable, Sendable {
        case hotels, food, sights, all

        var id: String { rawValue }

        static let primaryCards: [PicksSlot] = [.hotels, .food, .sights]

        var category: String {
            switch self {
            case .hotels: "hotels"
            case .food: "food"
            case .sights: "sights"
            case .all: "for-you"
            }
        }

        var symbol: String {
            switch self {
            case .hotels: "bed.double"
            case .food: "fork.knife"
            case .sights: "sparkles"
            case .all: "chevron.right"
            }
        }

        var identifier: String { "lio.tools.picks.\(rawValue)" }

        func title(_ language: LioLanguage) -> String {
            switch self {
            case .hotels: language.text("Hotels", "酒店")
            case .food: language.text("Food", "美食")
            case .sights: language.text("Sights", "景点")
            case .all: language.text("See all", "查看全部")
            }
        }

        var route: LioRoute? {
            LioRoute(tool: .picks, parameters: ["category": category])
        }
    }

    enum SectionID: String, CaseIterable, Identifiable, Sendable {
        case money, transit, dining, talk, help

        var id: String { rawValue }

        func title(_ language: LioLanguage) -> String {
            switch self {
            case .money: language.text("Money & Payments", "支付与换汇")
            case .transit: language.text("Getting around", "出行")
            case .dining: language.text("Dining & experiences", "餐饮与体验")
            case .talk: language.text("Communication", "沟通与出示")
            case .help: language.text("Help & essentials", "帮助与便利")
            }
        }
    }

    struct Section: Identifiable, Equatable, Sendable {
        let id: SectionID
        let tools: [LioTool]
    }

    static func picksTitle(_ language: LioLanguage) -> String {
        language.text("Lio’s Picks", "Lio 精选")
    }

    /// Flat 4-column compact secondary tools shown below Lio's Picks:
    /// - Omits `.metro` (already merged into `Transport`).
    /// - Omits standalone `.returnHotel` and `.hotels`.
    static func compactTools(visible: [LioTool]) -> [LioTool] {
        let available = Set(visible)
        let candidates: [LioTool] = [
            .payment, .currency,
            .menuOrder, .attractionBooking,
            .showCards, .faceToFace,
            .reminders, .convenience, .localSupport,
        ]
        let tools = candidates.filter(available.contains)
        if !available.contains(.payment), !available.contains(.currency), available.contains(.money) {
            return [.money] + tools
        }
        return tools
    }

    static func compactTitle(_ tool: LioTool, language: LioLanguage) -> String {
        switch tool {
        case .payment: language.text("Pay", "支付")
        case .currency: language.text("FX", "汇率")
        case .money: language.text("Money", "支付换汇")
        case .menuOrder: language.text("Menu", "点餐")
        case .attractionBooking: language.text("Tickets", "预约")
        case .showCards: language.text("Cards", "出示卡")
        case .faceToFace: language.text("Face-to-Face", "面对面")
        case .reminders: language.text("Reminders", "提醒")
        case .convenience: language.text("Essentials", "便利")
        case .localSupport: language.text("SOS", "求助")
        default: tool.name(language)
        }
    }

    static func compactSymbol(_ tool: LioTool) -> String {
        switch tool {
        case .payment: "wallet.pass"
        case .currency: "yensign.circle"
        case .money: "yensign.circle"
        case .menuOrder: "fork.knife"
        case .attractionBooking: "ticket"
        case .showCards: "person.text.rectangle"
        case .faceToFace: "person.2.wave.2"
        case .reminders: "bell.badge"
        case .convenience: "cross.case"
        case .localSupport: "lifepreserver"
        default: tool.symbol
        }
    }

    /// Categorised sections retained for compatibility; omits `.metro` (merged into `Transport`),
    /// standalone `.returnHotel`, and standalone `.hotels`.
    static func sections(visible: [LioTool]) -> [Section] {
        let available = Set(visible)
        let moneyCandidates: [LioTool] = [.payment, .currency]
        let moneyTools = moneyCandidates.filter(available.contains)
        let transitTools = [LioTool.reminders].filter(available.contains)
        let diningTools = [LioTool.menuOrder, .attractionBooking].filter(available.contains)
        let talkTools = [LioTool.showCards, .faceToFace].filter(available.contains)
        let helpTools = [LioTool.convenience, .localSupport].filter(available.contains)

        let raw: [(SectionID, [LioTool])] = [
            (.money, moneyTools.isEmpty && available.contains(.money) ? [.money] : moneyTools),
            (.transit, transitTools),
            (.dining, diningTools),
            (.talk, talkTools),
            (.help, helpTools)
        ]
        return raw.compactMap { id, tools in
            tools.isEmpty ? nil : Section(id: id, tools: tools)
        }
    }
}

/// First-use lightweight 3-entry welcome cards inside an empty Lio chat (`01` §二).
/// Never auto-sends or writes permanent history; tapping prefills a starter draft or skips immediately.
enum LioWelcomeEntry: String, CaseIterable, Identifiable, Sendable {
    case planTrip, alreadyInChina, needHelpNow

    var id: String { rawValue }

    var symbol: String {
        switch self {
        case .planTrip: "map"
        case .alreadyInChina: "mappin.circle"
        case .needHelpNow: "lifepreserver"
        }
    }

    var identifier: String {
        switch self {
        case .planTrip: "lio.welcome.plan"
        case .alreadyInChina: "lio.welcome.in-china"
        case .needHelpNow: "lio.welcome.help"
        }
    }

    func title(_ language: LioLanguage) -> String {
        switch self {
        case .planTrip: language.text("Plan a trip", "规划旅行")
        case .alreadyInChina: language.text("Already in China", "已经在中国")
        case .needHelpNow: language.text("Need help now", "现在需要帮助")
        }
    }

    func subtitle(_ language: LioLanguage) -> String {
        switch self {
        case .planTrip: language.text("Cities, days & a flexible draft", "城市、天数与可调整草案")
        case .alreadyInChina: language.text("Getting around, food & daily tools", "出行、餐饮与当下工具")
        case .needHelpNow: language.text("Step-by-step troubleshooting first", "先解决眼前阻碍")
        }
    }

    func starterDraft(_ language: LioLanguage) -> String {
        switch self {
        case .planTrip:
            language.text("I want to plan a trip to China: ", "我想规划一趟中国旅行：")
        case .alreadyInChina:
            language.text("I’m already in China. Right now I need help with: ", "我已经在国内了，现在想请你帮我处理：")
        case .needHelpNow:
            language.text("I need help right now: ", "我现在遇到一个问题需要帮助：")
        }
    }

    static func heading(_ language: LioLanguage) -> String {
        language.text("Where should we start?", "想从哪里开始？")
    }

    static func skipTitle(_ language: LioLanguage) -> String {
        language.text("Skip", "跳过")
    }

    static func shouldShow(hasRestoredHistory: Bool, hasTrip: Bool, dismissed: Bool) -> Bool {
        !hasRestoredHistory && !hasTrip && !dismissed
    }
}
