import Foundation

// MARK: - #B01 Transit Flash Domain Models & Deterministic Turnback Engine

/// Six supported international transit hubs (mirrors backend `layover_flash.py` and Web `layover-flash.ts`).
public nonisolated enum LioTransitFlashHub: String, CaseIterable, Identifiable, Codable, Hashable, Sendable {
    case pvg = "PVG"
    case pkx = "PKX"
    case pek = "PEK"
    case can = "CAN"
    case tfu = "TFU"
    case hkg = "HKG"

    public var id: String { rawValue }

    public var isMainlandChina: Bool {
        self != .hkg
    }

    public var defaultTerminal: String {
        switch self {
        case .pvg: "T2"
        case .pkx: "Main"
        case .pek: "T3"
        case .can: "T2"
        case .tfu: "T1"
        case .hkg: "T1"
        }
    }

    public var terminals: [String] {
        switch self {
        case .pvg: ["T1", "T2"]
        case .pkx: ["Main"]
        case .pek: ["T2", "T3"]
        case .can: ["T1", "T2"]
        case .tfu: ["T1", "T2"]
        case .hkg: ["T1"]
        }
    }

    public var defaultLiveTransferMinutes: Int {
        switch self {
        case .pvg: 38
        case .pkx: 42
        case .pek: 42
        case .can: 45
        case .tfu: 48
        case .hkg: 28
        }
    }

    public var lastExpressToAirport: String {
        switch self {
        case .pvg: "21:40 / 22:00"
        case .pkx: "22:30"
        case .pek: "22:30"
        case .can: "23:00"
        case .tfu: "23:00"
        case .hkg: "00:48"
        }
    }

    public var expressFareAnchor: String {
        switch self {
        case .pvg: "RMB 50 + RMB 4–6"
        case .pkx: "RMB 35 + RMB 4–5"
        case .pek: "RMB 25 + RMB 3–5"
        case .can: "RMB 7–8"
        case .tfu: "RMB 11–13"
        case .hkg: "HK$110"
        }
    }

    public var expressOperator: String {
        switch self {
        case .pvg: "Shanghai Maglev & Shanghai Metro"
        case .pkx: "Beijing MTR / Beijing Subway"
        case .pek: "Beijing Subway"
        case .can: "Guangzhou Metro"
        case .tfu: "Chengdu Metro"
        case .hkg: "MTR Airport Express"
        }
    }

    /// Strictly pure Simplified Chinese terminal destination for BrightFace (ZERO Latin letters, ZERO greeting).
    public func pureChineseDriverMain(terminal: String) -> String {
        let resolved = terminals.contains(terminal) ? terminal : defaultTerminal
        switch (self, resolved) {
        case (.pvg, "T1"): return "上海浦东国际机场1号航站楼（国际出发）"
        case (.pvg, _): return "上海浦东国际机场2号航站楼（国际出发）"
        case (.pkx, _): return "北京大兴国际机场（国际出发）"
        case (.pek, "T2"): return "北京首都国际机场2号航站楼（国际出发）"
        case (.pek, _): return "北京首都国际机场3号航站楼（国际出发）"
        case (.can, "T1"): return "广州白云国际机场1号航站楼（国际出发）"
        case (.can, _): return "广州白云国际机场2号航站楼（国际出发）"
        case (.tfu, "T2"): return "成都天府国际机场2号航站楼（国际出发）"
        case (.tfu, _): return "成都天府国际机场1号航站楼（国际出发）"
        case (.hkg, _): return "香港国际机场一号客运大楼（离境大堂）"
        }
    }

    /// Strictly pure Simplified Chinese terminal address for BrightFace (ZERO Latin letters).
    public func pureChineseDriverAddress(terminal: String) -> String {
        let resolved = terminals.contains(terminal) ? terminal : defaultTerminal
        switch (self, resolved) {
        case (.pvg, "T1"): return "上海市浦东新区迎宾高速6000号（1号航站楼出发层）"
        case (.pvg, _): return "上海市浦东新区迎宾高速6000号（2号航站楼出发层）"
        case (.pkx, _): return "北京市大兴区榆垡镇苑景路北京大兴国际机场（4层国际出发）"
        case (.pek, "T2"): return "北京市顺义区首都机场2号航站楼（二层国际出发）"
        case (.pek, _): return "北京市顺义区首都机场3号航站楼（四层国际出发）"
        case (.can, "T1"): return "广东省广州市白云区机场大道白云国际机场1号航站楼（三层国际出发）"
        case (.can, _): return "广东省广州市白云区机场大道白云国际机场2号航站楼（三层国际出发）"
        case (.tfu, "T2"): return "四川省成都市简阳市空港大道天府国际机场2号航站楼（四层国际出发）"
        case (.tfu, _): return "四川省成都市简阳市空港大道天府国际机场1号航站楼（四层国际出发）"
        case (.hkg, _): return "香港大屿山赤鱲角香港国际机场一号客运大楼（七层离境大堂）"
        }
    }

    public func luggageSpots() -> [LioTransitFlashLuggageSpot] {
        switch self {
        case .pvg:
            return [
                LioTransitFlashLuggageSpot(
                    id: "pvg-t1",
                    terminal: "T1",
                    locationZH: "1号航站楼三层出发4-5号门 / 一层到达6-7号门",
                    locationEN: "T1 3F Departures Doors 4–5 & 1F Arrivals Doors 6–7",
                    hours: "06:00–23:00",
                    priceAnchor: "RMB 15–50 / bag / day",
                    qrLockerSupported: true
                ),
                LioTransitFlashLuggageSpot(
                    id: "pvg-t2",
                    terminal: "T2",
                    locationZH: "2号航站楼三层出发A岛（24小时）/ 二层到达10号口",
                    locationEN: "T2 3F Departures Island A (24h) & 2F Arrivals Gate 10",
                    hours: "24h (T2 3F A)",
                    priceAnchor: "RMB 15–50 / bag / day",
                    qrLockerSupported: true
                ),
            ]
        case .pkx:
            return [
                LioTransitFlashLuggageSpot(
                    id: "pkx-main",
                    terminal: "Main",
                    locationZH: "二层到达厅东/西侧、四层出发B/E岛及B1/二层扫码智能柜",
                    locationEN: "2F Arrivals East/West, 4F Departures Islands B/E & B1/2F Smart Lockers",
                    hours: "05:30–23:30 / Lockers 24h",
                    priceAnchor: "RMB 20–50 / bag / day",
                    qrLockerSupported: true
                ),
            ]
        case .pek:
            return [
                LioTransitFlashLuggageSpot(
                    id: "pek-t3",
                    terminal: "T3",
                    locationZH: "3号航站楼T3-C二层到达东西两侧24小时行李寄存",
                    locationEN: "T3-C 2F Arrivals East & West Baggage Counters (24h)",
                    hours: "24h",
                    priceAnchor: "RMB 20–50 / bag / day",
                    qrLockerSupported: true
                ),
                LioTransitFlashLuggageSpot(
                    id: "pek-t2",
                    terminal: "T2",
                    locationZH: "2号航站楼一层到达9号门 / 二层出发寄存处",
                    locationEN: "T2 1F Arrivals Gate 9 & 2F Departures Counter",
                    hours: "06:00–23:00",
                    priceAnchor: "RMB 20–50 / bag / day",
                    qrLockerSupported: true
                ),
            ]
        case .can:
            return [
                LioTransitFlashLuggageSpot(
                    id: "can-t2",
                    terminal: "T2",
                    locationZH: "2号航站楼三层云集市及一层到达厅行李寄存处",
                    locationEN: "T2 3F Cloud Market & 1F Arrivals Hall Storage",
                    hours: "05:30–23:30",
                    priceAnchor: "RMB 15–45 / bag / day",
                    qrLockerSupported: true
                ),
                LioTransitFlashLuggageSpot(
                    id: "can-t1",
                    terminal: "T1",
                    locationZH: "1号航站楼三层出发4号门、12号门 / 一层到达20号门",
                    locationEN: "T1 3F Departures Gates 4 & 12 / 1F Arrivals Gate 20",
                    hours: "05:30–23:30",
                    priceAnchor: "RMB 15–45 / bag / day",
                    qrLockerSupported: true
                ),
            ]
        case .tfu:
            return [
                LioTransitFlashLuggageSpot(
                    id: "tfu-t1",
                    terminal: "T1",
                    locationZH: "1号航站楼四层出发B岛、二层到达厅及GTC换乘中心智能柜",
                    locationEN: "T1 L4 Departures Island B, L2 Arrivals Hall & GTC Smart Lockers",
                    hours: "05:00–24:00 / Lockers 24h",
                    priceAnchor: "RMB 15–40 / bag / day",
                    qrLockerSupported: true
                ),
                LioTransitFlashLuggageSpot(
                    id: "tfu-t2",
                    terminal: "T2",
                    locationZH: "2号航站楼四层出发H岛及GTC交通中心寄存处",
                    locationEN: "T2 L4 Departures Island H & GTC Transport Center",
                    hours: "05:00–24:00",
                    priceAnchor: "RMB 15–40 / bag / day",
                    qrLockerSupported: true
                ),
            ]
        case .hkg:
            return [
                LioTransitFlashLuggageSpot(
                    id: "hkg-t1",
                    terminal: "T1",
                    locationZH: "一号客运大楼五层接机大堂A区行李寄存处",
                    locationEN: "T1 L5 Arrivals Hall A Left Baggage Counter",
                    hours: "05:30–01:30",
                    priceAnchor: "HK$14/hr or HK$165/day",
                    qrLockerSupported: false
                ),
            ]
        }
    }

    public func microRoutes() -> [LioTransitFlashMicroRoute] {
        switch self {
        case .pvg:
            return [
                LioTransitFlashMicroRoute(
                    tier: .short2h30,
                    minNetWindowMinutes: 210,
                    maxRadiusFromExpressMinutes: 12,
                    corridorZH: "浦东磁悬浮 → 龙阳路 → 地铁2号线陆家嘴站",
                    corridorEN: "PVG Maglev → Longyang Rd → Lujiazui (Line 2)",
                    stopsZH: ["陆家嘴滨江步道", "上海中心大厦广场", "生煎包茶歇"],
                    stopsEN: ["Lujiazui Riverside Promenade", "Shanghai Tower Plaza", "Shengjianbao stop"]
                ),
                LioTransitFlashMicroRoute(
                    tier: .medium4h30,
                    minNetWindowMinutes: 270,
                    maxRadiusFromExpressMinutes: 15,
                    corridorZH: "浦东磁悬浮 → 龙阳路 → 南京东路/豫园（2/10号线）",
                    corridorEN: "PVG Maglev → Longyang Rd → The Bund & Yuyuan (Line 2/10)",
                    stopsZH: ["外滩万国建筑群", "豫园老街与九曲桥", "南翔小笼包"],
                    stopsEN: ["The Bund Waterfront", "Yuyuan Old Street", "Nanxiang Xiaolongbao"]
                ),
                LioTransitFlashMicroRoute(
                    tier: .long7h,
                    minNetWindowMinutes: 420,
                    maxRadiusFromExpressMinutes: 15,
                    corridorZH: "浦东磁悬浮 → 龙阳路 → 外滩-豫园-新天地环线",
                    corridorEN: "PVG Maglev → Longyang Rd → Bund, Yuyuan & Xintiandi",
                    stopsZH: ["外滩与外白渡桥", "豫园古典园林", "新天地石库门街区"],
                    stopsEN: ["The Bund & Waibaidu Bridge", "Yu Garden Courtyard", "Xintiandi Shikumen"]
                ),
            ]
        case .pkx:
            return [
                LioTransitFlashMicroRoute(
                    tier: .short2h30,
                    minNetWindowMinutes: 210,
                    maxRadiusFromExpressMinutes: 12,
                    corridorZH: "大兴机场线 → 草桥站（19分钟）→ 19号线",
                    corridorEN: "Daxing Express → Caoqiao (19m) → Line 19",
                    stopsZH: ["草桥南中轴公园", "牛街传统清真小吃"],
                    stopsEN: ["Caoqiao South Axis Park", "Niujie Traditional Halal Snacks"]
                ),
                LioTransitFlashMicroRoute(
                    tier: .medium4h30,
                    minNetWindowMinutes: 270,
                    maxRadiusFromExpressMinutes: 15,
                    corridorZH: "大兴机场线 → 草桥 → 天坛南门 + 前门大街",
                    corridorEN: "Daxing Express → Caoqiao → Temple of Heaven & Qianmen",
                    stopsZH: ["天坛祈年殿", "前门大街老字号", "老北京铜锅涮肉"],
                    stopsEN: ["Temple of Heaven", "Qianmen Street", "Copper-Pot Lamb Hotpot"]
                ),
                LioTransitFlashMicroRoute(
                    tier: .long7h,
                    minNetWindowMinutes: 420,
                    maxRadiusFromExpressMinutes: 15,
                    corridorZH: "大兴机场线 → 草桥 → 天坛 → 大栅栏胡同",
                    corridorEN: "Daxing Express → Caoqiao → Temple of Heaven & Dashilar",
                    stopsZH: ["天坛公园全景", "杨梅竹斜街胡同", "老字号挂炉烤鸭"],
                    stopsEN: ["Temple of Heaven Park", "Yangmeizhu Xiejie Hutong", "Peking Roast Duck"]
                ),
            ]
        case .pek:
            return [
                LioTransitFlashMicroRoute(
                    tier: .short2h30,
                    minNetWindowMinutes: 210,
                    maxRadiusFromExpressMinutes: 10,
                    corridorZH: "首都机场线 → 北新桥站（终点直达）",
                    corridorEN: "Capital Airport Express → Beixinqiao Terminus",
                    stopsZH: ["北新桥老街区", "簋街京味美食"],
                    stopsEN: ["Beixinqiao Crossroads", "Guijie Lantern Food Street"]
                ),
                LioTransitFlashMicroRoute(
                    tier: .medium4h30,
                    minNetWindowMinutes: 270,
                    maxRadiusFromExpressMinutes: 12,
                    corridorZH: "首都机场线 → 北新桥 → 雍和宫 + 五道营胡同",
                    corridorEN: "Capital Airport Express → Beixinqiao → Lama Temple & Wudaoying",
                    stopsZH: ["雍和宫古刹", "国子监红墙街", "五道营胡同咖啡"],
                    stopsEN: ["Yonghegong Lama Temple", "Guozijian Street", "Wudaoying Hutong Cafes"]
                ),
                LioTransitFlashMicroRoute(
                    tier: .long7h,
                    minNetWindowMinutes: 420,
                    maxRadiusFromExpressMinutes: 15,
                    corridorZH: "首都机场线 → 北新桥 → 雍和宫 → 鼓楼什刹海",
                    corridorEN: "Capital Airport Express → Lama Temple → Drum Tower & Shichahai",
                    stopsZH: ["雍和宫", "钟鼓楼广场", "什刹海湖畔与烤鸭"],
                    stopsEN: ["Lama Temple", "Bell & Drum Towers", "Shichahai Lakes & Roast Duck"]
                ),
            ]
        case .can:
            return [
                LioTransitFlashMicroRoute(
                    tier: .short2h30,
                    minNetWindowMinutes: 210,
                    maxRadiusFromExpressMinutes: 10,
                    corridorZH: "白云机场 → 地铁3号线直达 → 珠江新城站",
                    corridorEN: "CAN → Metro Line 3 Direct → Zhujiang New Town",
                    stopsZH: ["花城广场中轴线", "珠江新城粤式早茶"],
                    stopsEN: ["Flower City Square", "Cantonese Dim Sum Tea House"]
                ),
                LioTransitFlashMicroRoute(
                    tier: .medium4h30,
                    minNetWindowMinutes: 270,
                    maxRadiusFromExpressMinutes: 15,
                    corridorZH: "白云机场 → 地铁3号线直达 → 珠江新城 + 广州塔",
                    corridorEN: "CAN → Metro Line 3 Direct → Zhujiang New Town & Canton Tower",
                    stopsZH: ["点都德粤式早茶", "花城广场与大剧院", "广州塔珠江滨江"],
                    stopsEN: ["Dian Dou De Dim Sum", "Flower City Square", "Canton Tower Riverfront"]
                ),
                LioTransitFlashMicroRoute(
                    tier: .long7h,
                    minNetWindowMinutes: 420,
                    maxRadiusFromExpressMinutes: 15,
                    corridorZH: "白云机场 → 3号线珠江新城 → 1号线沙面/永庆坊",
                    corridorEN: "CAN → Line 3 CBD → Line 1 Shamian Island",
                    stopsZH: ["珠江新城早茶", "广州塔滨江", "沙面岛与广式烧鹅"],
                    stopsEN: ["Zhujiang New Town Dim Sum", "Canton Tower Promenade", "Shamian Island & Roast Goose"]
                ),
            ]
        case .tfu:
            return [
                LioTransitFlashMicroRoute(
                    tier: .short2h30,
                    minNetWindowMinutes: 210,
                    maxRadiusFromExpressMinutes: 10,
                    corridorZH: "天府机场 → 18号线直达快车 → 火车南站/锦城广场东",
                    corridorEN: "TFU → Metro Line 18 Express → South Station / SKP",
                    stopsZH: ["成都SKP生机之塔", "担担面与甜水面"],
                    stopsEN: ["SKP Bamboo Fountain Park", "Dan Dan & Sweet Water Noodles"]
                ),
                LioTransitFlashMicroRoute(
                    tier: .medium4h30,
                    minNetWindowMinutes: 270,
                    maxRadiusFromExpressMinutes: 15,
                    corridorZH: "天府机场 → 18号线快车 → 春熙路太古里",
                    corridorEN: "TFU → Line 18 Express → Chunxi Rd & Taikoo Li",
                    stopsZH: ["春熙路爬墙熊猫", "成都太古里", "大慈寺盖碗茶"],
                    stopsEN: ["Chunxi Rd Climbing Panda", "Taikoo Li Courtyard", "Daci Temple Gaiwan Tea"]
                ),
                LioTransitFlashMicroRoute(
                    tier: .long7h,
                    minNetWindowMinutes: 420,
                    maxRadiusFromExpressMinutes: 15,
                    corridorZH: "天府机场 → 18号线快车 → 太古里 → 人民公园 → 宽窄巷子",
                    corridorEN: "TFU → Line 18 Express → Taikoo Li, People's Park & Kuanzhai Alley",
                    stopsZH: ["太古里与大慈寺", "人民公园鹤鸣茶社", "宽窄巷子"],
                    stopsEN: ["Taikoo Li & Daci Temple", "Heming Bamboo Teahouse", "Kuanzhai Alley"]
                ),
            ]
        case .hkg:
            return [
                LioTransitFlashMicroRoute(
                    tier: .short2h30,
                    minNetWindowMinutes: 210,
                    maxRadiusFromExpressMinutes: 10,
                    corridorZH: "香港机场快线 → 九龙站（22分钟直达）",
                    corridorEN: "HKG Airport Express → Kowloon Station (22m direct)",
                    stopsZH: ["西九文化区海滨长廊", "维多利亚港观景台", "九龙站港式点心"],
                    stopsEN: ["West Kowloon Waterfront", "Victoria Harbour Deck", "Kowloon Station Dim Sum"]
                ),
                LioTransitFlashMicroRoute(
                    tier: .medium4h30,
                    minNetWindowMinutes: 270,
                    maxRadiusFromExpressMinutes: 15,
                    corridorZH: "香港机场快线 → 香港站（24分钟）→ 中环码头",
                    corridorEN: "HKG Airport Express → Hong Kong Station (24m) → Central Pier",
                    stopsZH: ["中环海滨与天星码头", "天星小轮横渡维港", "尖沙咀星光大道"],
                    stopsEN: ["Central Harbourfront", "Star Ferry Crossing", "Avenue of Stars"]
                ),
                LioTransitFlashMicroRoute(
                    tier: .long7h,
                    minNetWindowMinutes: 420,
                    maxRadiusFromExpressMinutes: 15,
                    corridorZH: "香港机场快线 → 香港站 → 太平山顶 → 天星小轮",
                    corridorEN: "HKG Airport Express → Hong Kong Station → Victoria Peak & Star Ferry",
                    stopsZH: ["中环半山扶梯与蛋挞", "太平山顶全景", "天星小轮维港日落"],
                    stopsEN: ["Central Escalator & Egg Tarts", "Victoria Peak View", "Star Ferry Sunset"]
                ),
            ]
        }
    }

    public func airsideOptions() -> [LioTransitFlashAirsideOption] {
        switch self {
        case .pvg:
            return [
                LioTransitFlashAirsideOption(
                    id: "pvg-lounge",
                    category: .lounge,
                    nameZH: "浦东T2国际出发贵宾厅（D69/D73）",
                    nameEN: "PVG T2 Intl Lounge (D69 / D73)",
                    priceAnchor: "RMB 220–360 / 3h",
                    sellerName: "Airport Lounge / DragonPass"
                ),
                LioTransitFlashAirsideOption(
                    id: "pvg-rest",
                    category: .rest,
                    nameZH: "浦东机场中转钟点休息舱 / 大众空港宾馆",
                    nameEN: "PVG Hourly Transit Rest Pods / Airport Hotel",
                    priceAnchor: "RMB 180–450 / 3–4h",
                    sellerName: "Airport Rest Operator"
                ),
                LioTransitFlashAirsideOption(
                    id: "pvg-dining",
                    category: .dining,
                    nameZH: "T2候机区本帮小笼与云南米线餐区",
                    nameEN: "T2 Airside Xiaolongbao & Noodle Court",
                    priceAnchor: "RMB 55–120 / meal",
                    sellerName: "Terminal Restaurants"
                ),
            ]
        case .pkx:
            return [
                LioTransitFlashAirsideOption(
                    id: "pkx-rest",
                    category: .rest,
                    nameZH: "大兴机场遨途酒店（航站楼内钟点房）",
                    nameEN: "Aerotel Beijing (Inside PKX Terminal)",
                    priceAnchor: "RMB 380–680 / 3–6h",
                    sellerName: "Aerotel / Plaza Premium"
                ),
                LioTransitFlashAirsideOption(
                    id: "pkx-lounge",
                    category: .lounge,
                    nameZH: "大兴机场国际出发贵宾厅与淋浴间",
                    nameEN: "PKX Intl Airside Lounge & Showers",
                    priceAnchor: "RMB 240–380 / 3h",
                    sellerName: "Airport Lounge / DragonPass"
                ),
                LioTransitFlashAirsideOption(
                    id: "pkx-dining",
                    category: .dining,
                    nameZH: "五层中国园庭院与京味简餐",
                    nameEN: "5F Chinese Garden Courtyard & Terminal Dining",
                    priceAnchor: "RMB 60–150 / meal",
                    sellerName: "PKX Terminal Restaurants"
                ),
            ]
        case .pek:
            return [
                LioTransitFlashAirsideOption(
                    id: "pek-lounge",
                    category: .lounge,
                    nameZH: "首都机场T3-E国际出发贵宾休息室",
                    nameEN: "PEK T3-E Intl BGS / Air China Lounge",
                    priceAnchor: "RMB 220–360 / 3h",
                    sellerName: "BGS / Lounge Operator"
                ),
                LioTransitFlashAirsideOption(
                    id: "pek-rest",
                    category: .rest,
                    nameZH: "T3-E隔离区钟点休息舱（免入境）",
                    nameEN: "PEK T3-E Airside Hourly Sleeping Cabins",
                    priceAnchor: "RMB 200–480 / 3–4h",
                    sellerName: "PEK Airside Lounge Operator"
                ),
                LioTransitFlashAirsideOption(
                    id: "pek-dining",
                    category: .dining,
                    nameZH: "T3-E 24小时京味面档与茶饮区",
                    nameEN: "T3-E 24h Beijing Noodles & Tea Pavilion",
                    priceAnchor: "RMB 50–120 / meal",
                    sellerName: "PEK Terminal Restaurants"
                ),
            ]
        case .can:
            return [
                LioTransitFlashAirsideOption(
                    id: "can-lounge",
                    category: .lounge,
                    nameZH: "白云T2国际出发贵宾厅（淋浴+广式茶点）",
                    nameEN: "CAN T2 Intl Lounge (Showers & Dim Sum)",
                    priceAnchor: "RMB 200–350 / 3h",
                    sellerName: "Airport Lounge / DragonPass"
                ),
                LioTransitFlashAirsideOption(
                    id: "can-rest",
                    category: .rest,
                    nameZH: "白云T2航站楼睡眠舱与钟点房",
                    nameEN: "CAN T2 Sleep Pods & Hourly Rooms",
                    priceAnchor: "RMB 120–320 / 3h",
                    sellerName: "CAN Rest Pod Operator"
                ),
                LioTransitFlashAirsideOption(
                    id: "can-dining",
                    category: .dining,
                    nameZH: "T2候机区广式烧鹅与云吞面食街",
                    nameEN: "T2 Airside Roast Goose & Wonton Court",
                    priceAnchor: "RMB 48–110 / meal",
                    sellerName: "CAN Terminal Restaurants"
                ),
            ]
        case .tfu:
            return [
                LioTransitFlashAirsideOption(
                    id: "tfu-lounge",
                    category: .lounge,
                    nameZH: "天府T1国际出发贵宾厅（淋浴+担担面）",
                    nameEN: "TFU T1 Intl Lounge (Showers & Noodles)",
                    priceAnchor: "RMB 200–320 / 3h",
                    sellerName: "TFU Lounge / DragonPass"
                ),
                LioTransitFlashAirsideOption(
                    id: "tfu-rest",
                    category: .rest,
                    nameZH: "天府GTC航站楼中转钟点酒店",
                    nameEN: "TFU GTC Airport Transit Hotel (Hourly)",
                    priceAnchor: "RMB 280–520 / 4h",
                    sellerName: "TFU Airport Hotel"
                ),
                LioTransitFlashAirsideOption(
                    id: "tfu-dining",
                    category: .dining,
                    nameZH: "T1候机区川味小吃与熊猫庭院",
                    nameEN: "TFU T1 Sichuan Snacks & Panda Courtyard",
                    priceAnchor: "RMB 45–100 / meal",
                    sellerName: "TFU Terminal Restaurants"
                ),
            ]
        case .hkg:
            return [
                LioTransitFlashAirsideOption(
                    id: "hkg-lounge",
                    category: .lounge,
                    nameZH: "香港机场环亚贵宾室（1/35/60号闸口）",
                    nameEN: "Plaza Premium Lounge (T1 Gates 1 / 35 / 60)",
                    priceAnchor: "HK$640 / 3h",
                    sellerName: "Plaza Premium Lounge"
                ),
                LioTransitFlashAirsideOption(
                    id: "hkg-rest",
                    category: .rest,
                    nameZH: "香港机场遨途隔离区淋浴与休息房",
                    nameEN: "Refreshhh by Aerotel (T1 Airside)",
                    priceAnchor: "HK$250–680 / 1–3h",
                    sellerName: "Aerotel / Plaza Premium"
                ),
                LioTransitFlashAirsideOption(
                    id: "hkg-dining",
                    category: .dining,
                    nameZH: "一号客运大楼候机区烧鹅与点心食街",
                    nameEN: "HKG T1 Airside Roast Goose & Dim Sum",
                    priceAnchor: "HK$85–180 / meal",
                    sellerName: "HKG Terminal Restaurants"
                ),
            ]
        }
    }
}

public nonisolated enum LioTransitFlashRouteTier: String, CaseIterable, Identifiable, Sendable {
    case short2h30 = "2.5h"
    case medium4h30 = "4.5h"
    case long7h = "7h"

    public var id: String { rawValue }
}

public nonisolated struct LioTransitFlashLuggageSpot: Identifiable, Equatable, Sendable {
    public let id: String
    public let terminal: String
    public let locationZH: String
    public let locationEN: String
    public let hours: String
    public let priceAnchor: String
    public let qrLockerSupported: Bool
}

public nonisolated struct LioTransitFlashMicroRoute: Identifiable, Equatable, Sendable {
    public var id: String { tier.rawValue }
    public let tier: LioTransitFlashRouteTier
    public let minNetWindowMinutes: Int
    public let maxRadiusFromExpressMinutes: Int
    public let corridorZH: String
    public let corridorEN: String
    public let stopsZH: [String]
    public let stopsEN: [String]
}

public nonisolated enum LioTransitFlashAirsideCategory: String, Equatable, Sendable {
    case lounge
    case rest
    case dining
}

public nonisolated struct LioTransitFlashAirsideOption: Identifiable, Equatable, Sendable {
    public let id: String
    public let category: LioTransitFlashAirsideCategory
    public let nameZH: String
    public let nameEN: String
    public let priceAnchor: String
    public let sellerName: String
}

public nonisolated struct LioTransitFlashUnbundledItem: Identifiable, Equatable, Sendable {
    public let id: String
    public let sellerName: String
    public let priceAnchor: String
    public let isBundled: Bool
}

public nonisolated enum LioTransitFlashBlockReason: String, Equatable, Hashable, Sendable {
    case roundtripACnA = "roundtrip_a_cn_a"
    case netWindowBelow3h30 = "net_window_below_3h30"
}

public nonisolated struct LioTransitFlashInput: Equatable, Sendable {
    public var hub: LioTransitFlashHub
    public var terminal: String
    /// Local airport clock minutes from 00:00 (0..<1440).
    public var arrivalMinutesOfDay: Int
    /// Local airport clock minutes from 00:00 (0..<1440); values <= arrival roll to next day (+1440).
    public var nextDepartureMinutesOfDay: Int
    public var arrivalDelayMinutes: Int
    public var liveTransferMinutes: Int
    public var bagsCheckedThrough: Bool
    public var usesLuggageStorage: Bool
    public var isRoundtripACnA: Bool

    public init(
        hub: LioTransitFlashHub = .pvg,
        terminal: String? = nil,
        arrivalMinutesOfDay: Int = 8 * 60,
        nextDepartureMinutesOfDay: Int = 18 * 60,
        arrivalDelayMinutes: Int = 0,
        liveTransferMinutes: Int? = nil,
        bagsCheckedThrough: Bool = true,
        usesLuggageStorage: Bool = true,
        isRoundtripACnA: Bool = false
    ) {
        self.hub = hub
        let resolvedTerm = terminal.flatMap { hub.terminals.contains($0) ? $0 : nil } ?? hub.defaultTerminal
        self.terminal = resolvedTerm
        self.arrivalMinutesOfDay = ((arrivalMinutesOfDay % 1440) + 1440) % 1440
        self.nextDepartureMinutesOfDay = ((nextDepartureMinutesOfDay % 1440) + 1440) % 1440
        self.arrivalDelayMinutes = max(0, min(720, arrivalDelayMinutes))
        self.liveTransferMinutes = max(10, min(180, liveTransferMinutes ?? hub.defaultLiveTransferMinutes))
        self.bagsCheckedThrough = bagsCheckedThrough
        self.usesLuggageStorage = usesLuggageStorage
        self.isRoundtripACnA = isRoundtripACnA
    }
}

public nonisolated struct LioTransitFlashEvaluation: Equatable, Sendable {
    public let hub: LioTransitFlashHub
    public let terminal: String
    public let intlCheckinSecurityBufferMinutes: Int
    public let liveTransferMinutes: Int
    public let congestionMultiplier: Double
    public let bufferedReturnTransferMinutes: Int
    public let luggagePickupMinutes: Int
    public let totalReturnDeductionMinutes: Int
    public let inboundExitMinutes: Int
    public let earliestCityArrivalMinutes: Int
    public let latestTurnbackMinutes: Int
    public let turnbackAlertMinutes: Int
    public let netCityWindowMinutes: Int
    public let canEnterCity: Bool
    public let blockReasons: [LioTransitFlashBlockReason]
    public let recommendedRoute: LioTransitFlashMicroRoute?
    public let microRoutes: [LioTransitFlashMicroRoute]
    public let luggageSpots: [LioTransitFlashLuggageSpot]
    public let airsideOptions: [LioTransitFlashAirsideOption]
    public let unbundledItems: [LioTransitFlashUnbundledItem]
    public let separateSellersOnly: Bool
    public let combinedPackagePriceProhibited: Bool

    public var earliestCityArrivalClock: String {
        LioTransitFlashEngine.formatClock(earliestCityArrivalMinutes)
    }

    public var latestTurnbackClock: String {
        LioTransitFlashEngine.formatClock(latestTurnbackMinutes)
    }

    public var turnbackAlertClock: String {
        LioTransitFlashEngine.formatClock(turnbackAlertMinutes)
    }

    public var pureChineseDriverMain: String {
        hub.pureChineseDriverMain(terminal: terminal)
    }

    public var pureChineseDriverAddress: String {
        hub.pureChineseDriverAddress(terminal: terminal)
    }

    /// Builds a strictly pure Simplified Chinese `LioShowCardContent` with ZERO double greetings
    /// (`presentation: .driver` provides `"师傅您好，请送我到："` once; `leadZH` is `nil`; `brightFaceClosing` adds `"谢谢！"` once).
    internal func driverShowCardContent(language: LioLanguage) -> LioShowCardContent {
        let englishGloss = "\(hub.rawValue) \(terminal) International Departures"
        let localizedGloss = LioTransitFlashCopy.driverCardTravelerGloss(hub: hub, terminal: terminal, language: language)
        return LioShowCardContent(
            leadZH: nil,
            mainZH: pureChineseDriverMain,
            detailsZH: [pureChineseDriverAddress, LioTransitFlashEngine.driverCardUrgentNoteZH],
            english: [englishGloss],
            noteZH: nil,
            noteEN: nil,
            presentation: .driver,
            gloss: [localizedGloss],
            glossLanguage: language
        )
    }

    /// Projects this evaluation into a strictly zero-PII Lock Screen / Dynamic Island snapshot
    /// containing ONLY airport/terminal code, Chinese terminal label, and turnback countdown.
    public func liveActivitySnapshot(
        minutesUntilTurnback: Int? = nil,
        language: LioLanguage,
        now: Date = .now
    ) -> LioJourneyLiveActivitySnapshot {
        let fallbackMinutes = minutesUntilTurnback ?? max(0, latestTurnbackMinutes - earliestCityArrivalMinutes)
        return LioLiveActivitySnapshotBuilder.buildLayoverTurnback(
            hubCode: hub.rawValue,
            terminalCode: terminal,
            terminalNameZH: pureChineseDriverMain,
            turnbackClockLabel: latestTurnbackClock,
            minutesUntilTurnback: fallbackMinutes,
            language: language,
            now: now
        )
    }
}

public nonisolated enum LioTransitFlashEngine {
    public static let intlCheckinSecurityBufferMinutes = 150
    public static let congestionMultiplier = 1.35
    public static let luggagePickupMinutes = 20
    public static let minimumNetCityWindowMinutes = 210 // 3.5h fail-closed floor
    public static let turnbackAlertLeadMinutes = 30
    public static let inboundExitCheckedThroughMinutes = 45
    public static let inboundExitReclaimBagsMinutes = 75
    public static let driverCardUrgentNoteZH = "我要赶国际航班，请走最快路线。"

    /// Pure deterministic turnback & fail-closed evaluator (matches backend & web 1:1).
    public static func evaluate(_ input: LioTransitFlashInput) -> LioTransitFlashEvaluation {
        let hub = input.hub
        let terminal = hub.terminals.contains(input.terminal) ? input.terminal : hub.defaultTerminal

        let arr = input.arrivalMinutesOfDay
        var dep = input.nextDepartureMinutesOfDay
        if dep <= arr {
            dep += 1440
        }
        let effectiveArr = arr + input.arrivalDelayMinutes
        let transfer = input.liveTransferMinutes
        let bufferedReturn = Int(ceil(Double(transfer) * congestionMultiplier))
        let luggage = (input.usesLuggageStorage || !input.bagsCheckedThrough) ? luggagePickupMinutes : 0
        let totalReturnDeduction = intlCheckinSecurityBufferMinutes + bufferedReturn + luggage

        let latestTurnback = dep - totalReturnDeduction
        let turnbackAlert = latestTurnback - turnbackAlertLeadMinutes

        let inboundExit = input.bagsCheckedThrough
            ? inboundExitCheckedThroughMinutes
            : inboundExitReclaimBagsMinutes
        let earliestCityArrival = effectiveArr + inboundExit + transfer
        let netCityWindow = max(0, latestTurnback - earliestCityArrival)

        var reasons: [LioTransitFlashBlockReason] = []
        if input.isRoundtripACnA {
            reasons.append(.roundtripACnA)
        }
        if netCityWindow < minimumNetCityWindowMinutes {
            reasons.append(.netWindowBelow3h30)
        }

        let canEnter = reasons.isEmpty
        let routes = hub.microRoutes()
        let recommended: LioTransitFlashMicroRoute? = canEnter
            ? (routes.last { netCityWindow >= $0.minNetWindowMinutes } ?? routes.first)
            : nil

        let airside = hub.airsideOptions()
        let luggageSpots = hub.luggageSpots()
        let unbundled = buildUnbundledItems(hub: hub, luggageSpots: luggageSpots, airside: airside, canEnterCity: canEnter)

        return LioTransitFlashEvaluation(
            hub: hub,
            terminal: terminal,
            intlCheckinSecurityBufferMinutes: intlCheckinSecurityBufferMinutes,
            liveTransferMinutes: transfer,
            congestionMultiplier: congestionMultiplier,
            bufferedReturnTransferMinutes: bufferedReturn,
            luggagePickupMinutes: luggage,
            totalReturnDeductionMinutes: totalReturnDeduction,
            inboundExitMinutes: inboundExit,
            earliestCityArrivalMinutes: earliestCityArrival,
            latestTurnbackMinutes: latestTurnback,
            turnbackAlertMinutes: turnbackAlert,
            netCityWindowMinutes: netCityWindow,
            canEnterCity: canEnter,
            blockReasons: reasons,
            recommendedRoute: recommended,
            microRoutes: routes,
            luggageSpots: luggageSpots,
            airsideOptions: airside,
            unbundledItems: unbundled,
            separateSellersOnly: true,
            combinedPackagePriceProhibited: true
        )
    }

    private static func buildUnbundledItems(
        hub: LioTransitFlashHub,
        luggageSpots: [LioTransitFlashLuggageSpot],
        airside: [LioTransitFlashAirsideOption],
        canEnterCity: Bool
    ) -> [LioTransitFlashUnbundledItem] {
        var items: [LioTransitFlashUnbundledItem] = [
            LioTransitFlashUnbundledItem(
                id: "layover_pass_digital",
                sellerName: "Go2China",
                priceAnchor: "USD 4.99 iOS / USD 3.99 Web",
                isBundled: false
            ),
        ]
        if canEnterCity {
            items.append(contentsOf: [
                LioTransitFlashUnbundledItem(
                    id: "esim_24h_short",
                    sellerName: "Licensed eSIM Partner",
                    priceAnchor: "USD 2.99–4.99",
                    isBundled: false
                ),
                LioTransitFlashUnbundledItem(
                    id: "airport_express_public",
                    sellerName: hub.expressOperator,
                    priceAnchor: hub.expressFareAnchor,
                    isBundled: false
                ),
                LioTransitFlashUnbundledItem(
                    id: "airport_luggage_storage",
                    sellerName: "\(hub.rawValue) Baggage Service",
                    priceAnchor: luggageSpots.first?.priceAnchor ?? "RMB 15–50",
                    isBundled: false
                ),
                LioTransitFlashUnbundledItem(
                    id: "private_transfer_optional",
                    sellerName: "External Transfer Partner",
                    priceAnchor: "USD 75–160",
                    isBundled: false
                ),
            ])
        } else {
            if let first = airside.first {
                items.append(LioTransitFlashUnbundledItem(
                    id: "airside_lounge_optional",
                    sellerName: first.sellerName,
                    priceAnchor: first.priceAnchor,
                    isBundled: false
                ))
            }
            if airside.count > 1 {
                items.append(LioTransitFlashUnbundledItem(
                    id: "airside_rest_optional",
                    sellerName: airside[1].sellerName,
                    priceAnchor: airside[1].priceAnchor,
                    isBundled: false
                ))
            }
        }
        return items
    }

    /// Formats total minutes as `HH:MM` (or `HH:MM (+1d)` across midnight) without allocating `DateFormatter`.
    public static func formatClock(_ totalMinutes: Int) -> String {
        let dayOffset = totalMinutes >= 0 ? (totalMinutes / 1440) : -((-totalMinutes + 1439) / 1440)
        let normalized = ((totalMinutes % 1440) + 1440) % 1440
        let h = normalized / 60
        let m = normalized % 60
        let hh = h < 10 ? "0\(h)" : "\(h)"
        let mm = m < 10 ? "0\(m)" : "\(m)"
        return dayOffset > 0 ? "\(hh):\(mm) (+\(dayOffset)d)" : "\(hh):\(mm)"
    }

    /// Formats duration minutes as compact `Xh Ym` without allocating `NumberFormatter`.
    public static func formatDuration(_ minutes: Int) -> String {
        let clamped = max(0, minutes)
        let h = clamped / 60
        let m = clamped % 60
        if h == 0 { return "\(m)m" }
        if m == 0 { return "\(h)h" }
        return "\(h)h \(m)m"
    }
}
