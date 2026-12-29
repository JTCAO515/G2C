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

    /// Active passenger terminals per hub.
    /// Guangzhou Baiyun (`CAN`) active terminals are `T2` and `T3` (old `T1` closed for renovation).
    public var terminals: [String] {
        switch self {
        case .pvg: ["T1", "T2"]
        case .pkx: ["Main"]
        case .pek: ["T2", "T3"]
        case .can: ["T2", "T3"]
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
        case .can: "23:00 (T2 L3) · T3 GTC"
        case .tfu: "23:00"
        case .hkg: "00:48"
        }
    }

    public var expressFareAnchor: String {
        switch self {
        case .pvg: "RMB 50 + RMB 4–6"
        case .pkx: "RMB 35 + RMB 4–5"
        case .pek: "RMB 25 + RMB 3–5"
        case .can: "RMB 7–8 (T2 L3)"
        case .tfu: "RMB 11–13"
        case .hkg: "HK$110"
        }
    }

    public var expressOperator: String {
        switch self {
        case .pvg: "Shanghai Maglev & Shanghai Metro"
        case .pkx: "Beijing MTR / Beijing Subway"
        case .pek: "Beijing Subway"
        case .can: "Guangzhou Metro & Intercity Rail"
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
        case (.can, "T3"): return "广州白云国际机场3号航站楼（国际出发）"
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
        case (.can, "T3"): return "广东省广州市白云区广州白云国际机场3号航站楼（国际出发层）"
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
                    hours: "06:00–23:00",
                    priceAnchor: "RMB 15–50 / bag / day",
                    qrLockerSupported: true
                ),
                LioTransitFlashLuggageSpot(
                    id: "pvg-t2",
                    terminal: "T2",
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
                    hours: "24h",
                    priceAnchor: "RMB 20–50 / bag / day",
                    qrLockerSupported: true
                ),
                LioTransitFlashLuggageSpot(
                    id: "pek-t2",
                    terminal: "T2",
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
                    hours: "05:30–23:30",
                    priceAnchor: "RMB 15–45 / bag / day",
                    qrLockerSupported: true
                ),
                LioTransitFlashLuggageSpot(
                    id: "can-t3",
                    terminal: "T3",
                    hours: "T3 GTC / Lockers 24h",
                    priceAnchor: "RMB 15–45 / bag / day",
                    qrLockerSupported: true
                ),
            ]
        case .tfu:
            return [
                LioTransitFlashLuggageSpot(
                    id: "tfu-t1",
                    terminal: "T1",
                    hours: "05:00–24:00 / Lockers 24h",
                    priceAnchor: "RMB 15–40 / bag / day",
                    qrLockerSupported: true
                ),
                LioTransitFlashLuggageSpot(
                    id: "tfu-t2",
                    terminal: "T2",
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
                LioTransitFlashMicroRoute(tier: .short2h30, minNetWindowMinutes: 210, maxRadiusFromExpressMinutes: 12),
                LioTransitFlashMicroRoute(tier: .medium4h30, minNetWindowMinutes: 270, maxRadiusFromExpressMinutes: 15),
                LioTransitFlashMicroRoute(tier: .long7h, minNetWindowMinutes: 420, maxRadiusFromExpressMinutes: 15),
            ]
        case .pkx:
            return [
                LioTransitFlashMicroRoute(tier: .short2h30, minNetWindowMinutes: 210, maxRadiusFromExpressMinutes: 12),
                LioTransitFlashMicroRoute(tier: .medium4h30, minNetWindowMinutes: 270, maxRadiusFromExpressMinutes: 15),
                LioTransitFlashMicroRoute(tier: .long7h, minNetWindowMinutes: 420, maxRadiusFromExpressMinutes: 15),
            ]
        case .pek:
            return [
                LioTransitFlashMicroRoute(tier: .short2h30, minNetWindowMinutes: 210, maxRadiusFromExpressMinutes: 10),
                LioTransitFlashMicroRoute(tier: .medium4h30, minNetWindowMinutes: 270, maxRadiusFromExpressMinutes: 12),
                LioTransitFlashMicroRoute(tier: .long7h, minNetWindowMinutes: 420, maxRadiusFromExpressMinutes: 15),
            ]
        case .can:
            return [
                LioTransitFlashMicroRoute(tier: .short2h30, minNetWindowMinutes: 210, maxRadiusFromExpressMinutes: 10),
                LioTransitFlashMicroRoute(tier: .medium4h30, minNetWindowMinutes: 270, maxRadiusFromExpressMinutes: 15),
                LioTransitFlashMicroRoute(tier: .long7h, minNetWindowMinutes: 420, maxRadiusFromExpressMinutes: 15),
            ]
        case .tfu:
            return [
                LioTransitFlashMicroRoute(tier: .short2h30, minNetWindowMinutes: 210, maxRadiusFromExpressMinutes: 10),
                LioTransitFlashMicroRoute(tier: .medium4h30, minNetWindowMinutes: 270, maxRadiusFromExpressMinutes: 15),
                LioTransitFlashMicroRoute(tier: .long7h, minNetWindowMinutes: 420, maxRadiusFromExpressMinutes: 15),
            ]
        case .hkg:
            return [
                LioTransitFlashMicroRoute(tier: .short2h30, minNetWindowMinutes: 210, maxRadiusFromExpressMinutes: 10),
                LioTransitFlashMicroRoute(tier: .medium4h30, minNetWindowMinutes: 270, maxRadiusFromExpressMinutes: 15),
                LioTransitFlashMicroRoute(tier: .long7h, minNetWindowMinutes: 420, maxRadiusFromExpressMinutes: 15),
            ]
        }
    }

    public func airsideOptions() -> [LioTransitFlashAirsideOption] {
        switch self {
        case .pvg:
            return [
                LioTransitFlashAirsideOption(id: "pvg-lounge", category: .lounge, priceAnchor: "RMB 220–360 / 3h", sellerName: "Airport Lounge / DragonPass"),
                LioTransitFlashAirsideOption(id: "pvg-rest", category: .rest, priceAnchor: "RMB 180–450 / 3–4h", sellerName: "Airport Rest Operator"),
                LioTransitFlashAirsideOption(id: "pvg-dining", category: .dining, priceAnchor: "RMB 55–120 / meal", sellerName: "Terminal Restaurants"),
            ]
        case .pkx:
            return [
                LioTransitFlashAirsideOption(id: "pkx-rest", category: .rest, priceAnchor: "RMB 380–680 / 3–6h", sellerName: "Aerotel / Plaza Premium"),
                LioTransitFlashAirsideOption(id: "pkx-lounge", category: .lounge, priceAnchor: "RMB 240–380 / 3h", sellerName: "Airport Lounge / DragonPass"),
                LioTransitFlashAirsideOption(id: "pkx-dining", category: .dining, priceAnchor: "RMB 60–150 / meal", sellerName: "PKX Terminal Restaurants"),
            ]
        case .pek:
            return [
                LioTransitFlashAirsideOption(id: "pek-lounge", category: .lounge, priceAnchor: "RMB 220–360 / 3h", sellerName: "BGS / Lounge Operator"),
                LioTransitFlashAirsideOption(id: "pek-rest", category: .rest, priceAnchor: "RMB 200–480 / 3–4h", sellerName: "PEK Airside Lounge Operator"),
                LioTransitFlashAirsideOption(id: "pek-dining", category: .dining, priceAnchor: "RMB 50–120 / meal", sellerName: "PEK Terminal Restaurants"),
            ]
        case .can:
            return [
                LioTransitFlashAirsideOption(id: "can-lounge", category: .lounge, priceAnchor: "RMB 200–350 / 3h", sellerName: "Airport Lounge / DragonPass"),
                LioTransitFlashAirsideOption(id: "can-rest", category: .rest, priceAnchor: "RMB 120–320 / 3h", sellerName: "CAN Rest Pod Operator"),
                LioTransitFlashAirsideOption(id: "can-dining", category: .dining, priceAnchor: "RMB 48–110 / meal", sellerName: "CAN Terminal Restaurants"),
            ]
        case .tfu:
            return [
                LioTransitFlashAirsideOption(id: "tfu-lounge", category: .lounge, priceAnchor: "RMB 200–320 / 3h", sellerName: "TFU Lounge / DragonPass"),
                LioTransitFlashAirsideOption(id: "tfu-rest", category: .rest, priceAnchor: "RMB 280–520 / 4h", sellerName: "TFU Airport Hotel"),
                LioTransitFlashAirsideOption(id: "tfu-dining", category: .dining, priceAnchor: "RMB 45–100 / meal", sellerName: "TFU Terminal Restaurants"),
            ]
        case .hkg:
            return [
                LioTransitFlashAirsideOption(id: "hkg-lounge", category: .lounge, priceAnchor: "HK$640 / 3h", sellerName: "Plaza Premium Lounge"),
                LioTransitFlashAirsideOption(id: "hkg-rest", category: .rest, priceAnchor: "HK$250–680 / 1–3h", sellerName: "Aerotel / Plaza Premium"),
                LioTransitFlashAirsideOption(id: "hkg-dining", category: .dining, priceAnchor: "HK$85–180 / meal", sellerName: "HKG Terminal Restaurants"),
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
    public let hours: String
    public let priceAnchor: String
    public let qrLockerSupported: Bool
}

public nonisolated struct LioTransitFlashMicroRoute: Identifiable, Equatable, Sendable {
    public var id: String { tier.rawValue }
    public let tier: LioTransitFlashRouteTier
    public let minNetWindowMinutes: Int
    public let maxRadiusFromExpressMinutes: Int
}

public nonisolated enum LioTransitFlashAirsideCategory: String, Equatable, Sendable {
    case lounge
    case rest
    case dining
}

public nonisolated struct LioTransitFlashAirsideOption: Identifiable, Equatable, Sendable {
    public let id: String
    public let category: LioTransitFlashAirsideCategory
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
    case layoverExceeds24h = "layover_exceeds_24h"
    case roundtripACnA = "roundtrip_a_cn_a"
    case nationalityNotVerified = "nationality_not_verified"
    case visaNotEligible = "visa_not_eligible"
    case netWindowBelow3h30 = "net_window_below_3h30"
}

/// Strictly zero-PII target identifying only an airport hub IATA code and terminal code
/// so Lock Screen `go2china://live-activity/layover-turnback` taps open the exact terminal's
/// pure-Chinese BrightFace driver card without touching hotel cards or storing personal data.
public nonisolated struct LioTransitFlashPinnedTerminal: Identifiable, Equatable, Hashable, Sendable {
    public let hub: LioTransitFlashHub
    public let terminal: String

    public var id: String { "\(hub.rawValue)-\(terminal)" }

    public init(hub: LioTransitFlashHub, terminal: String) {
        self.hub = hub
        self.terminal = hub.terminals.contains(terminal) ? terminal : hub.defaultTerminal
    }

    /// Parses a zero-PII Live Activity title such as `"PVG T2"` or `"CAN T3"`.
    public static func parse(primaryTitle: String?) -> LioTransitFlashPinnedTerminal? {
        guard let raw = primaryTitle?.trimmingCharacters(in: .whitespacesAndNewlines), !raw.isEmpty else {
            return nil
        }
        let parts = raw.split(separator: " ", maxSplits: 1).map(String.init)
        guard let hubCode = parts.first, let hub = LioTransitFlashHub(rawValue: hubCode.uppercased()) else {
            return nil
        }
        let term = parts.count > 1 ? parts[1] : hub.defaultTerminal
        return LioTransitFlashPinnedTerminal(hub: hub, terminal: term)
    }
}

/// In-memory zero-PII store for the active pinned layover terminal. Cleared on sign-out / account reset.
@MainActor
public final class LioTransitFlashPinnedTerminalStore {
    public static let shared = LioTransitFlashPinnedTerminalStore()
    private var current: LioTransitFlashPinnedTerminal?

    public init() {}

    public func save(_ target: LioTransitFlashPinnedTerminal) {
        current = target
    }

    public func load() -> LioTransitFlashPinnedTerminal? {
        current
    }

    public func clear() {
        current = nil
    }
}

public nonisolated struct LioTransitFlashInput: Equatable, Sendable {
    public var hub: LioTransitFlashHub
    public var terminal: String
    /// ISO-2 passport country code (e.g. `"US"`, `"DE"`, `"GB"`, or `"OTHER"`).
    public var nationalityCode: String
    /// Local airport clock minutes from 00:00 (0..<1440).
    public var arrivalMinutesOfDay: Int
    /// Local airport clock minutes from 00:00 (0..<1440); values <= arrival roll to next day (+1440).
    public var nextDepartureMinutesOfDay: Int
    /// Optional additional whole days for multi-day stopovers (triggers `>24h` fail-closed guard).
    public var extraLayoverDays: Int
    /// Inbound arrival delay in minutes (unified cross-platform range `0...480`).
    public var arrivalDelayMinutes: Int
    /// Live airport-to-city transfer minutes (unified cross-platform range `15...150`).
    public var liveTransferMinutes: Int
    public var bagsCheckedThrough: Bool
    public var usesLuggageStorage: Bool
    public var isRoundtripACnA: Bool

    public init(
        hub: LioTransitFlashHub = .pvg,
        terminal: String? = nil,
        nationalityCode: String = "US",
        arrivalMinutesOfDay: Int = 8 * 60,
        nextDepartureMinutesOfDay: Int = 18 * 60,
        extraLayoverDays: Int = 0,
        arrivalDelayMinutes: Int = 0,
        liveTransferMinutes: Int? = nil,
        bagsCheckedThrough: Bool = true,
        usesLuggageStorage: Bool = true,
        isRoundtripACnA: Bool = false
    ) {
        self.hub = hub
        let resolvedTerm = terminal.flatMap { hub.terminals.contains($0) ? $0 : nil } ?? hub.defaultTerminal
        self.terminal = resolvedTerm
        self.nationalityCode = nationalityCode.trimmingCharacters(in: .whitespacesAndNewlines).uppercased()
        self.arrivalMinutesOfDay = ((arrivalMinutesOfDay % 1440) + 1440) % 1440
        self.nextDepartureMinutesOfDay = ((nextDepartureMinutesOfDay % 1440) + 1440) % 1440
        self.extraLayoverDays = max(0, min(30, extraLayoverDays))
        self.arrivalDelayMinutes = max(LioTransitFlashEngine.minArrivalDelayMinutes, min(LioTransitFlashEngine.maxArrivalDelayMinutes, arrivalDelayMinutes))
        self.liveTransferMinutes = max(LioTransitFlashEngine.minLiveTransferMinutes, min(LioTransitFlashEngine.maxLiveTransferMinutes, liveTransferMinutes ?? hub.defaultLiveTransferMinutes))
        self.bagsCheckedThrough = bagsCheckedThrough
        self.usesLuggageStorage = usesLuggageStorage
        self.isRoundtripACnA = isRoundtripACnA
    }
}

public nonisolated struct LioTransitFlashEvaluation: Equatable, Sendable {
    public let hub: LioTransitFlashHub
    public let terminal: String
    public let arrivalMinutes: Int
    public let effectiveArrivalMinutes: Int
    public let nextDepartureMinutes: Int
    public let scheduledLayoverMinutes: Int
    public let totalLayoverMinutes: Int
    public let intlCheckinSecurityBufferMinutes: Int
    public let liveTransferMinutes: Int
    public let bufferedReturnTransferMinutes: Int
    public let luggagePickupMinutes: Int
    public let totalReturnDeductionMinutes: Int
    public let inboundExitMinutes: Int
    public let earliestCityArrivalMinutes: Int
    public let latestTurnbackMinutes: Int
    public let turnbackAlertMinutes: Int
    public let turnbackFeasible: Bool
    public let netCityWindowMinutes: Int
    public let canEnterCity: Bool
    public let usesHKGSARRules: Bool
    public let blockReasons: [LioTransitFlashBlockReason]
    public let recommendedRoute: LioTransitFlashMicroRoute?
    public let microRoutes: [LioTransitFlashMicroRoute]
    public let luggageSpots: [LioTransitFlashLuggageSpot]
    public let airsideOptions: [LioTransitFlashAirsideOption]
    public let unbundledItems: [LioTransitFlashUnbundledItem]
    public let freeL0Tool: Bool
    public let separateSellersOnly: Bool
    public let combinedPackagePriceProhibited: Bool

    public var canPinLiveActivity: Bool {
        canEnterCity && turnbackFeasible
    }

    public var earliestCityArrivalClock: String {
        LioTransitFlashEngine.formatClock(earliestCityArrivalMinutes)
    }

    public var latestTurnbackClock: String? {
        turnbackFeasible ? LioTransitFlashEngine.formatClock(latestTurnbackMinutes) : nil
    }

    public var turnbackAlertClock: String? {
        turnbackFeasible ? LioTransitFlashEngine.formatClock(turnbackAlertMinutes) : nil
    }

    public var pureChineseDriverMain: String {
        hub.pureChineseDriverMain(terminal: terminal)
    }

    public var pureChineseDriverAddress: String {
        hub.pureChineseDriverAddress(terminal: terminal)
    }

    /// Computes remaining minutes until `latestTurnbackMinutes` against real Beijing/HKG local clock (UTC+8).
    /// Returns `0` when the turnback redline has passed (NEVER substitutes total `netCityWindowMinutes`).
    public func remainingMinutesUntilTurnback(
        now: Date = .now,
        referenceMinutesOfDay: Int? = nil
    ) -> Int {
        guard turnbackFeasible else { return 0 }
        let nowMod = referenceMinutesOfDay.map { (($0 % 1440) + 1440) % 1440 }
            ?? LioTransitFlashEngine.chinaLocalMinutesOfDay(for: now)
        let currentTimelineMinute: Int
        if nextDepartureMinutes > 1440 && nowMod < arrivalMinutes && nowMod <= (nextDepartureMinutes - 1440) {
            currentTimelineMinute = nowMod + 1440
        } else {
            currentTimelineMinute = nowMod
        }
        return max(0, latestTurnbackMinutes - currentTimelineMinute)
    }

    /// Builds a strictly pure Simplified Chinese `LioShowCardContent` with ZERO double greetings.
    internal func driverShowCardContent(language: LioLanguage) -> LioShowCardContent {
        LioTransitFlashEngine.driverShowCardContent(hub: hub, terminal: terminal, language: language)
    }

    /// Projects a feasible, city-eligible evaluation into a strictly zero-PII Lock Screen / Dynamic Island snapshot.
    /// Returns `nil` (fail-closed) when `!canPinLiveActivity` (e.g., airside stay required or redline infeasible).
    public func liveActivitySnapshot(
        minutesUntilTurnback: Int? = nil,
        referenceMinutesOfDay: Int? = nil,
        language: LioLanguage,
        now: Date = .now
    ) -> LioJourneyLiveActivitySnapshot? {
        guard canPinLiveActivity, let clock = latestTurnbackClock else {
            return nil
        }
        let remaining = max(
            0,
            minutesUntilTurnback ?? remainingMinutesUntilTurnback(now: now, referenceMinutesOfDay: referenceMinutesOfDay)
        )
        return LioLiveActivitySnapshotBuilder.buildLayoverTurnback(
            hubCode: hub.rawValue,
            terminalCode: terminal,
            terminalNameZH: pureChineseDriverMain,
            turnbackClockLabel: clock,
            minutesUntilTurnback: remaining,
            language: language,
            now: now
        )
    }
}

public nonisolated enum LioTransitFlashEngine {
    public static let intlCheckinSecurityBufferMinutes = 150
    public static let congestionNumerator = 135
    public static let congestionDenominator = 100
    public static let luggagePickupMinutes = 20
    public static let minimumNetCityWindowMinutes = 210 // 3.5h fail-closed floor
    public static let maxLayoverMinutes = 1440 // 24h fail-closed ceiling
    public static let turnbackAlertLeadMinutes = 30
    public static let inboundExitCheckedThroughMinutes = 45
    public static let inboundExitReclaimBagsMinutes = 75
    public static let minArrivalDelayMinutes = 0
    public static let maxArrivalDelayMinutes = 480
    public static let minLiveTransferMinutes = 15
    public static let maxLiveTransferMinutes = 150
    public static let driverCardUrgentNoteZH = "我要赶国际航班，请走最快路线。"

    private static let chinaTimeZone = TimeZone(identifier: "Asia/Shanghai") ?? TimeZone(secondsFromGMT: 8 * 3600)!

    /// Exact integer ceiling for `liveTransferMinutes * 1.35` (avoids IEEE-754 float drift such as 180*1.35 -> 244).
    public static func ceilCongestedTransferMinutes(_ liveTransferMinutes: Int) -> Int {
        let clamped = max(0, liveTransferMinutes)
        return (clamped * congestionNumerator + congestionDenominator - 1) / congestionDenominator
    }

    /// Returns minutes since 00:00 in UTC+8 (Beijing / Hong Kong local airport time) using Gregorian calendar
    /// without allocating any `DateFormatter`.
    public static func chinaLocalMinutesOfDay(for date: Date) -> Int {
        var cal = Calendar(identifier: .gregorian)
        cal.timeZone = chinaTimeZone
        let comps = cal.dateComponents([.hour, .minute], from: date)
        return (comps.hour ?? 0) * 60 + (comps.minute ?? 0)
    }

    /// Builds a strictly pure Simplified Chinese `LioShowCardContent` with ZERO double greetings
    /// (`presentation: .driver` provides `"师傅您好，请送我到："` once; `leadZH` is `nil`; `brightFaceClosing` adds `"谢谢！"` once).
    internal static func driverShowCardContent(
        hub: LioTransitFlashHub,
        terminal: String,
        language: LioLanguage
    ) -> LioShowCardContent {
        let resolvedTerminal = hub.terminals.contains(terminal) ? terminal : hub.defaultTerminal
        let englishGloss = "\(hub.rawValue) \(resolvedTerminal) International Departures"
        let localizedGloss = LioTransitFlashCopy.driverCardTravelerGloss(
            hub: hub,
            terminal: resolvedTerminal,
            language: language
        )
        return LioShowCardContent(
            leadZH: nil,
            mainZH: hub.pureChineseDriverMain(terminal: resolvedTerminal),
            detailsZH: [hub.pureChineseDriverAddress(terminal: resolvedTerminal), driverCardUrgentNoteZH],
            english: [englishGloss],
            noteZH: nil,
            noteEN: nil,
            presentation: .driver,
            gloss: [localizedGloss],
            glossLanguage: language
        )
    }

    /// Public deterministic turnback & fail-closed evaluator backed by bundled `LioArrivalRules`.
    public static func evaluate(
        _ input: LioTransitFlashInput,
        referenceDate: Date = .now,
        showsESIMItem: Bool = LioAppStoreReleaseFeature.showsESIMToolkitEntry()
    ) -> LioTransitFlashEvaluation {
        evaluate(
            input,
            rules: try? LioArrivalRules.bundled(),
            referenceDate: referenceDate,
            showsESIMItem: showsESIMItem
        )
    }

    /// Internal testable evaluator allowing explicit `LioArrivalRules` injection.
    internal static func evaluate(
        _ input: LioTransitFlashInput,
        rules: LioArrivalRules?,
        referenceDate: Date = .now,
        showsESIMItem: Bool = LioAppStoreReleaseFeature.showsESIMToolkitEntry()
    ) -> LioTransitFlashEvaluation {
        let hub = input.hub
        let terminal = hub.terminals.contains(input.terminal) ? input.terminal : hub.defaultTerminal

        let arr = input.arrivalMinutesOfDay
        var dep = input.nextDepartureMinutesOfDay
        if dep <= arr {
            dep += 1440
        }
        dep += input.extraLayoverDays * 1440

        let effectiveArr = arr + input.arrivalDelayMinutes
        let scheduledLayover = max(0, dep - arr)
        let totalLayover = max(0, dep - effectiveArr)

        let transfer = input.liveTransferMinutes
        let bufferedReturn = ceilCongestedTransferMinutes(transfer)
        let luggage = (input.usesLuggageStorage || !input.bagsCheckedThrough) ? luggagePickupMinutes : 0
        let totalReturnDeduction = intlCheckinSecurityBufferMinutes + bufferedReturn + luggage

        let latestTurnback = dep - totalReturnDeduction
        let turnbackAlert = latestTurnback - turnbackAlertLeadMinutes
        let turnbackFeasible = latestTurnback > effectiveArr

        let inboundExit = input.bagsCheckedThrough
            ? inboundExitCheckedThroughMinutes
            : inboundExitReclaimBagsMinutes
        let earliestCityArrival = effectiveArr + inboundExit + transfer
        let netCityWindow = turnbackFeasible ? max(0, latestTurnback - earliestCityArrival) : 0

        var reasons: [LioTransitFlashBlockReason] = []
        if scheduledLayover > maxLayoverMinutes || totalLayover > maxLayoverMinutes {
            reasons.append(.layoverExceeds24h)
        }

        if hub.isMainlandChina {
            if input.isRoundtripACnA {
                reasons.append(.roundtripACnA)
            }
            let nat = input.nationalityCode
            if nat.isEmpty || nat == "OTHER" {
                reasons.append(.nationalityNotVerified)
            } else if let rules {
                let today = LioArrivalDay(date: referenceDate)
                let stayDays = max(1, (dep / 1440) - (arr / 1440) + 1)
                let trip = LioArrivalTrip(
                    countryCode: nat,
                    arrival: today,
                    stayDays: stayDays,
                    onwardToThirdCountry: !input.isRoundtripACnA
                )
                let decision = rules.evaluate(trip, today: today)
                switch decision.outcome {
                case .visaFree, .transit:
                    break
                case .visaRequired:
                    reasons.append(.visaNotEligible)
                case .checkOfficial:
                    reasons.append(.nationalityNotVerified)
                }
            } else {
                reasons.append(.nationalityNotVerified)
            }
        }

        if netCityWindow < minimumNetCityWindowMinutes || !turnbackFeasible {
            reasons.append(.netWindowBelow3h30)
        }

        let canEnter = reasons.isEmpty
        let routes = hub.microRoutes()
        let recommended: LioTransitFlashMicroRoute? = canEnter
            ? (routes.last { netCityWindow >= $0.minNetWindowMinutes } ?? routes.first)
            : nil

        let airside = hub.airsideOptions()
        let luggageSpots = hub.luggageSpots()
        let unbundled = buildUnbundledItems(
            hub: hub,
            luggageSpots: luggageSpots,
            airside: airside,
            canEnterCity: canEnter,
            showsESIMItem: showsESIMItem
        )

        return LioTransitFlashEvaluation(
            hub: hub,
            terminal: terminal,
            arrivalMinutes: arr,
            effectiveArrivalMinutes: effectiveArr,
            nextDepartureMinutes: dep,
            scheduledLayoverMinutes: scheduledLayover,
            totalLayoverMinutes: totalLayover,
            intlCheckinSecurityBufferMinutes: intlCheckinSecurityBufferMinutes,
            liveTransferMinutes: transfer,
            bufferedReturnTransferMinutes: bufferedReturn,
            luggagePickupMinutes: luggage,
            totalReturnDeductionMinutes: totalReturnDeduction,
            inboundExitMinutes: inboundExit,
            earliestCityArrivalMinutes: earliestCityArrival,
            latestTurnbackMinutes: latestTurnback,
            turnbackAlertMinutes: turnbackAlert,
            turnbackFeasible: turnbackFeasible,
            netCityWindowMinutes: netCityWindow,
            canEnterCity: canEnter,
            usesHKGSARRules: !hub.isMainlandChina,
            blockReasons: reasons,
            recommendedRoute: recommended,
            microRoutes: routes,
            luggageSpots: luggageSpots,
            airsideOptions: airside,
            unbundledItems: unbundled,
            freeL0Tool: true,
            separateSellersOnly: true,
            combinedPackagePriceProhibited: true
        )
    }

    /// Free L0 tool: ONLY independent field services (zero fictitious digital SKUs).
    /// eSIM item is strictly gated by `showsESIMItem` (defaults to `LioAppStoreReleaseFeature.showsESIMToolkitEntry()`).
    private static func buildUnbundledItems(
        hub: LioTransitFlashHub,
        luggageSpots: [LioTransitFlashLuggageSpot],
        airside: [LioTransitFlashAirsideOption],
        canEnterCity: Bool,
        showsESIMItem: Bool
    ) -> [LioTransitFlashUnbundledItem] {
        var items: [LioTransitFlashUnbundledItem] = []
        if canEnterCity {
            items.append(
                LioTransitFlashUnbundledItem(
                    id: "airport_express_public",
                    sellerName: hub.expressOperator,
                    priceAnchor: hub.expressFareAnchor,
                    isBundled: false
                )
            )
            items.append(
                LioTransitFlashUnbundledItem(
                    id: "airport_luggage_storage",
                    sellerName: "\(hub.rawValue) Baggage Service",
                    priceAnchor: luggageSpots.first?.priceAnchor ?? "RMB 15–50",
                    isBundled: false
                )
            )
            if showsESIMItem {
                items.append(
                    LioTransitFlashUnbundledItem(
                        id: "esim_24h_short",
                        sellerName: "Licensed eSIM Partner",
                        priceAnchor: "USD 2.99–4.99",
                        isBundled: false
                    )
                )
            }
            items.append(
                LioTransitFlashUnbundledItem(
                    id: "private_transfer_optional",
                    sellerName: "External Transfer Partner",
                    priceAnchor: "USD 75–160",
                    isBundled: false
                )
            )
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

    /// Formats total minutes as `HH:MM`, `HH:MM (+Nd)`, or `HH:MM (-Nd)` without allocating `DateFormatter`.
    public static func formatClock(_ totalMinutes: Int) -> String {
        let dayOffset = totalMinutes >= 0 ? (totalMinutes / 1440) : -((-totalMinutes + 1439) / 1440)
        let normalized = ((totalMinutes % 1440) + 1440) % 1440
        let h = normalized / 60
        let m = normalized % 60
        let hh = h < 10 ? "0\(h)" : "\(h)"
        let mm = m < 10 ? "0\(m)" : "\(m)"
        if dayOffset > 0 { return "\(hh):\(mm) (+\(dayOffset)d)" }
        if dayOffset < 0 { return "\(hh):\(mm) (\(dayOffset)d)" }
        return "\(hh):\(mm)"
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
