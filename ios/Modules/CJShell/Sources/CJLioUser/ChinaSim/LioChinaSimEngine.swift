import CryptoKit
import Foundation

/// Play mode for China Sim (supports full 5-level clearance and 4-level core quick play).
public enum LioChinaSimMode: String, CaseIterable, Codable, Hashable, Sendable {
    case fullFive = "full5"
    case quickFour = "quick4"

    public var levels: [LioChinaSimLevel] {
        switch self {
        case .fullFive:
            [.breakfastScanPay, .highSpeedRailGate, .tableMenuDecode, .rideTailCode, .airportTaxAndNia]
        case .quickFour:
            [.breakfastScanPay, .highSpeedRailGate, .tableMenuDecode, .rideTailCode]
        }
    }
}

/// The five interactive 45s-60s rehearsal levels in China Sim.
public enum LioChinaSimLevel: String, CaseIterable, Codable, Hashable, Identifiable, Sendable {
    case breakfastScanPay = "pay_scan"
    case highSpeedRailGate = "hsr_gate"
    case tableMenuDecode = "menu_decode"
    case rideTailCode = "ride_code"
    case airportTaxAndNia = "airport_nia"

    public var id: String { rawValue }

    public var timeLimitSeconds: Int {
        switch self {
        case .breakfastScanPay, .highSpeedRailGate, .tableMenuDecode: 60
        case .rideTailCode, .airportTaxAndNia: 45
        }
    }
}

/// Five station platform floor marker colors used in Level 2 (12306 boarding).
public enum LioChinaSimPlatformColor: String, CaseIterable, Codable, Hashable, Identifiable, Sendable {
    case blue, yellow, green, purple, orange
    public var id: String { rawValue }
}

/// Speed & accuracy clearance tier awarded on the 9:16 China Ready Passport Stamp.
public enum LioChinaSimRank: String, CaseIterable, Codable, Hashable, Sendable {
    case s = "S"
    case a = "A"
    case b = "B"

    public var topPercentile: Int {
        switch self {
        case .s: 5
        case .a: 18
        case .b: 38
        }
    }
}

/// Pure Simplified Chinese BrightFace card text and fixed non-PII training constants.
public enum LioChinaSimConstants {
    /// Strictly pure Simplified Chinese (zero Latin, Kana, Hangul, Cyrillic).
    public static let brightFaceAllergyZH = "我有严重食物过敏，不能吃花生、花生油和猪油。请确认完全不含这些食材，谢谢！"
    public static let breakfastVoiceZH = "收款二十八元，支付成功！"
    public static let ridePromptVoiceZH = "您好，请问手机尾号是多少？"
    public static let virtualTail4 = "7392"
    public static let virtualPlateZH = "沪A·D8829"
    public static let virtualTicketCar = "04"
    public static let correctPlatformColor: LioChinaSimPlatformColor = .green
    public static let firstBillRMB = 28
    public static let secondBillRMB = 240
    public static let foreignCardThresholdRMB = 200
    public static let feeSavedRMB = 7.20
    public static let optionalTeaFeeRMB = 8
    public static let disclaimerEN = "Educational Simulation — Not affiliated with Alipay, WeChat, Amap, or 12306."
}

/// Feedback category for visual styling and optional audio cues.
public enum LioChinaSimFeedbackKind: String, Equatable, Hashable, Sendable {
    case idle
    case info
    case success
    case easterEgg
    case mistake
}

/// Strongly typed feedback code resolved through `LioChinaSimCopy` in all 8 languages.
public enum LioChinaSimFeedbackCode: String, CaseIterable, Equatable, Hashable, Sendable {
    case ready
    case pay28Paid
    case payCashNoChange
    case paySplitSavedFee
    case pay240FeeTrap
    case hsrPassportGateOK
    case hsrMainlandIDBlocked
    case hsrCar04Boarded
    case hsrWrongColorZone
    case menuLensRevealed
    case menuTeaFeeRemoved
    case menuTeaFeeRestored
    case menuUseLensFirst
    case menuPeanutTrap
    case menuLardTrap
    case menuTeaFeeStillChecked
    case menuSafeOrderReady
    case menuBrightFaceShown
    case rideTail4Matched
    case rideTail4Mismatch
    case ridePlateVerified
    case ridePlateMismatch
    case niaOfficialFreeOK
    case niaFakePaidPhishing
    case niaTerminalTout
    case taxCustomsVerified
    case taxClawbackTrap
    case taxCheckedBagTrap
}

/// Every user interaction handled deterministically by `LioChinaSimEngine`.
public enum LioChinaSimAction: Equatable, Hashable, Sendable {
    case payConfirm28
    case payTryCash
    case paySplit240
    case paySingle240
    case hsrChooseMainlandIDLane
    case hsrChoosePassportLane
    case hsrChoosePlatformColor(LioChinaSimPlatformColor)
    case menuActivateLens
    case menuToggleTeaFee
    case menuChoosePeanutDish
    case menuChooseLardDish
    case menuChooseSafeDish
    case menuConfirmBrightFaceShown
    case rideChooseTail4(String)
    case rideChoosePlate(String)
    case niaChooseOfficialFree
    case niaChooseFakePaid49
    case niaChooseTerminalTout
    case taxChooseCustomsBeforeBagDrop
    case taxChooseSkipCustoms
    case taxChoosePackCheckedFirst
}

public struct LioChinaSimLevelRecord: Equatable, Hashable, Sendable {
    public let level: LioChinaSimLevel
    public var completed: Bool = false
    public var mistakes: Int = 0
    public var elapsedSeconds: Int = 0
    public var bonusUnlocked: Bool = false
}

/// Full offline state snapshot for a China Sim session (zero network, zero LLM).
public struct LioChinaSimState: Equatable, Hashable, Sendable {
    public let mode: LioChinaSimMode
    public let levels: [LioChinaSimLevel]
    public var currentIndex: Int = 0
    public var subStep: Int = 0
    public var levelElapsedSeconds: Int = 0
    public var totalElapsedSeconds: Int = 0
    public var mistakes: Int = 0
    public var score: Int = 0
    public var splitFeeSavedRMB: Double = 0
    public var menuLensActive: Bool = false
    public var menuTeaFeeRemoved: Bool = false
    public var menuBrightFaceShown: Bool = false
    public var feedbackKind: LioChinaSimFeedbackKind = .idle
    public var feedbackCode: LioChinaSimFeedbackCode = .ready
    public var voiceSubtitleZH: String? = nil
    public var isCompleted: Bool = false
    public var records: [LioChinaSimLevel: LioChinaSimLevelRecord]

    public var currentLevel: LioChinaSimLevel? {
        guard !isCompleted, currentIndex >= 0, currentIndex < levels.count else { return nil }
        return levels[currentIndex]
    }

    public var clearedCount: Int {
        levels.filter { records[$0]?.completed == true }.count
    }

    public var rank: LioChinaSimRank {
        let fastLimit = mode == .quickFour ? 110 : 145
        if mistakes == 0 && totalElapsedSeconds <= fastLimit {
            return .s
        }
        if mistakes <= 2 {
            return .a
        }
        return .b
    }

    public var weakestLevel: LioChinaSimLevel? {
        var worst: LioChinaSimLevel?
        var worstMistakes = 0
        for level in levels {
            let count = records[level]?.mistakes ?? 0
            if count > worstMistakes {
                worstMistakes = count
                worst = level
            }
        }
        return worst
    }

    public init(mode: LioChinaSimMode = .fullFive) {
        self.mode = mode
        self.levels = mode.levels
        var initialRecords: [LioChinaSimLevel: LioChinaSimLevelRecord] = [:]
        for level in LioChinaSimLevel.allCases {
            initialRecords[level] = LioChinaSimLevelRecord(level: level)
        }
        self.records = initialRecords
    }
}

/// Pure deterministic state reducer for China Sim.
public enum LioChinaSimEngine {
    public static func start(mode: LioChinaSimMode = .fullFive) -> LioChinaSimState {
        LioChinaSimState(mode: mode)
    }

    public static func advanceClock(_ state: LioChinaSimState, by seconds: Int = 1) -> LioChinaSimState {
        guard !state.isCompleted, seconds > 0, let level = state.currentLevel else { return state }
        var next = state
        next.levelElapsedSeconds = min(level.timeLimitSeconds, state.levelElapsedSeconds + seconds)
        next.totalElapsedSeconds += seconds
        var rec = next.records[level] ?? LioChinaSimLevelRecord(level: level)
        rec.elapsedSeconds += seconds
        next.records[level] = rec
        return next
    }

    public static func apply(_ action: LioChinaSimAction, to state: LioChinaSimState) -> LioChinaSimState {
        guard !state.isCompleted, let level = state.currentLevel else { return state }
        switch level {
        case .breakfastScanPay:
            return handleLevel1(action, state: state)
        case .highSpeedRailGate:
            return handleLevel2(action, state: state)
        case .tableMenuDecode:
            return handleLevel3(action, state: state)
        case .rideTailCode:
            return handleLevel4(action, state: state)
        case .airportTaxAndNia:
            return handleLevel5(action, state: state)
        }
    }

    private static func recordMistake(
        _ state: LioChinaSimState,
        level: LioChinaSimLevel,
        code: LioChinaSimFeedbackCode
    ) -> LioChinaSimState {
        var next = state
        next.mistakes += 1
        next.score = max(0, next.score - 25)
        next.feedbackKind = .mistake
        next.feedbackCode = code
        var rec = next.records[level] ?? LioChinaSimLevelRecord(level: level)
        rec.mistakes += 1
        next.records[level] = rec
        return next
    }

    private static func completeLevel(
        _ state: LioChinaSimState,
        level: LioChinaSimLevel,
        kind: LioChinaSimFeedbackKind,
        code: LioChinaSimFeedbackCode,
        bonus: Bool = false,
        voiceZH: String? = nil,
        mutate: ((inout LioChinaSimState) -> Void)? = nil
    ) -> LioChinaSimState {
        var next = state
        mutate?(&next)
        let remaining = max(0, level.timeLimitSeconds - min(level.timeLimitSeconds, next.levelElapsedSeconds))
        let timeBonus = max(10, remaining * 2)
        next.score += 200 + timeBonus + (bonus ? 50 : 0)
        next.feedbackKind = kind
        next.feedbackCode = code
        if let voiceZH {
            next.voiceSubtitleZH = voiceZH
        }
        var rec = next.records[level] ?? LioChinaSimLevelRecord(level: level)
        rec.completed = true
        rec.bonusUnlocked = rec.bonusUnlocked || bonus
        next.records[level] = rec

        let nextIdx = next.currentIndex + 1
        next.currentIndex = nextIdx
        next.subStep = 0
        next.levelElapsedSeconds = 0
        next.isCompleted = nextIdx >= next.levels.count
        return next
    }

    private static func handleLevel1(_ action: LioChinaSimAction, state: LioChinaSimState) -> LioChinaSimState {
        if state.subStep == 0 {
            switch action {
            case .payConfirm28:
                var next = state
                next.subStep = 1
                next.score += 80
                next.feedbackKind = .success
                next.feedbackCode = .pay28Paid
                next.voiceSubtitleZH = LioChinaSimConstants.breakfastVoiceZH
                return next
            case .payTryCash:
                return recordMistake(state, level: .breakfastScanPay, code: .payCashNoChange)
            default:
                return state
            }
        }
        switch action {
        case .paySplit240:
            return completeLevel(
                state,
                level: .breakfastScanPay,
                kind: .easterEgg,
                code: .paySplitSavedFee,
                bonus: true,
                voiceZH: "已分两笔各120元支付，省下7.20元手续费！"
            ) { $0.splitFeeSavedRMB = LioChinaSimConstants.feeSavedRMB }
        case .paySingle240:
            return recordMistake(state, level: .breakfastScanPay, code: .pay240FeeTrap)
        default:
            return state
        }
    }

    private static func handleLevel2(_ action: LioChinaSimAction, state: LioChinaSimState) -> LioChinaSimState {
        if state.subStep == 0 {
            switch action {
            case .hsrChoosePassportLane:
                var next = state
                next.subStep = 1
                next.score += 80
                next.feedbackKind = .success
                next.feedbackCode = .hsrPassportGateOK
                next.voiceSubtitleZH = "外籍护照核对通过，请按绿色地标前往04号车厢。"
                return next
            case .hsrChooseMainlandIDLane:
                return recordMistake(state, level: .highSpeedRailGate, code: .hsrMainlandIDBlocked)
            default:
                return state
            }
        }
        if case .hsrChoosePlatformColor(let color) = action {
            if color == LioChinaSimConstants.correctPlatformColor {
                return completeLevel(
                    state,
                    level: .highSpeedRailGate,
                    kind: .success,
                    code: .hsrCar04Boarded,
                    voiceZH: "04号车厢绿色地标核对完成，顺利登车！"
                )
            }
            return recordMistake(state, level: .highSpeedRailGate, code: .hsrWrongColorZone)
        }
        return state
    }

    private static func handleLevel3(_ action: LioChinaSimAction, state: LioChinaSimState) -> LioChinaSimState {
        switch action {
        case .menuActivateLens:
            var next = state
            next.menuLensActive = true
            next.feedbackKind = .info
            next.feedbackCode = .menuLensRevealed
            return next
        case .menuToggleTeaFee:
            var next = state
            next.menuTeaFeeRemoved.toggle()
            next.feedbackKind = .info
            next.feedbackCode = next.menuTeaFeeRemoved ? .menuTeaFeeRemoved : .menuTeaFeeRestored
            return next
        case .menuChoosePeanutDish where state.subStep == 0:
            if !state.menuLensActive {
                return recordMistake(state, level: .tableMenuDecode, code: .menuUseLensFirst)
            }
            return recordMistake(state, level: .tableMenuDecode, code: .menuPeanutTrap)
        case .menuChooseLardDish where state.subStep == 0:
            if !state.menuLensActive {
                return recordMistake(state, level: .tableMenuDecode, code: .menuUseLensFirst)
            }
            return recordMistake(state, level: .tableMenuDecode, code: .menuLardTrap)
        case .menuChooseSafeDish where state.subStep == 0:
            if !state.menuLensActive {
                return recordMistake(state, level: .tableMenuDecode, code: .menuUseLensFirst)
            }
            if !state.menuTeaFeeRemoved {
                return recordMistake(state, level: .tableMenuDecode, code: .menuTeaFeeStillChecked)
            }
            var next = state
            next.subStep = 1
            next.score += 90
            next.feedbackKind = .success
            next.feedbackCode = .menuSafeOrderReady
            next.voiceSubtitleZH = nil
            return next
        case .menuConfirmBrightFaceShown where state.subStep == 1:
            return completeLevel(
                state,
                level: .tableMenuDecode,
                kind: .success,
                code: .menuBrightFaceShown
            ) { $0.menuBrightFaceShown = true }
        default:
            return state
        }
    }

    private static func handleLevel4(_ action: LioChinaSimAction, state: LioChinaSimState) -> LioChinaSimState {
        if state.subStep == 0 {
            if case .rideChooseTail4(let digits) = action {
                if digits == LioChinaSimConstants.virtualTail4 {
                    var next = state
                    next.subStep = 1
                    next.score += 80
                    next.feedbackKind = .success
                    next.feedbackCode = .rideTail4Matched
                    next.voiceSubtitleZH = "尾号7392核对正确，请核对车牌后上车。"
                    return next
                }
                return recordMistake(state, level: .rideTailCode, code: .rideTail4Mismatch)
            }
            return state
        }
        if case .rideChoosePlate(let plate) = action {
            if plate == LioChinaSimConstants.virtualPlateZH {
                return completeLevel(
                    state,
                    level: .rideTailCode,
                    kind: .success,
                    code: .ridePlateVerified,
                    voiceZH: "已核对沪A·D8829，系好安全带出发！"
                )
            }
            return recordMistake(state, level: .rideTailCode, code: .ridePlateMismatch)
        }
        return state
    }

    private static func handleLevel5(_ action: LioChinaSimAction, state: LioChinaSimState) -> LioChinaSimState {
        if state.subStep == 0 {
            switch action {
            case .niaChooseOfficialFree:
                var next = state
                next.subStep = 1
                next.score += 85
                next.feedbackKind = .success
                next.feedbackCode = .niaOfficialFreeOK
                next.voiceSubtitleZH = "官方免费入境卡核对完成，前往退税海关查验。"
                return next
            case .niaChooseFakePaid49:
                return recordMistake(state, level: .airportTaxAndNia, code: .niaFakePaidPhishing)
            case .niaChooseTerminalTout:
                return recordMistake(state, level: .airportTaxAndNia, code: .niaTerminalTout)
            default:
                return state
            }
        }
        switch action {
        case .taxChooseCustomsBeforeBagDrop:
            return completeLevel(
                state,
                level: .airportTaxAndNia,
                kind: .success,
                code: .taxCustomsVerified,
                voiceZH: "离境海关核销完成，信用卡预授权已释放！"
            )
        case .taxChooseSkipCustoms:
            return recordMistake(state, level: .airportTaxAndNia, code: .taxClawbackTrap)
        case .taxChoosePackCheckedFirst:
            return recordMistake(state, level: .airportTaxAndNia, code: .taxCheckedBagTrap)
        default:
            return state
        }
    }
}

/// Strictly zero-PII sanitizer for optional virtual nickname & departure city on the 9:16 passport stamp.
public struct LioChinaSimSanitizedIdentity: Equatable, Hashable, Sendable {
    public let nickname: String
    public let departureCity: String
    public let piiBlocked: Bool
}

public enum LioChinaSimSanitizer {
    private static let emailRegex = try! NSRegularExpression(
        pattern: #"(?:[A-Z0-9._%+-]+@[A-Z0-9.-]*)|(?:@[A-Z0-9.-]+\.[A-Z]{2,})"#,
        options: [.caseInsensitive]
    )
    private static let phoneOrCardRegex = try! NSRegularExpression(
        pattern: #"(?:\+?\d(?:[\s.\-–—−_()·•/]*\d){6,})"#
    )
    private static let passportRegex = try! NSRegularExpression(
        pattern: #"\b[A-Z]{1,2}[\s.\-–—]?\d{6,9}\b|护照|passport|身份证|居民证"#,
        options: [.caseInsensitive]
    )
    private static let roomRegex = try! NSRegularExpression(
        pattern: #"\b(?:room|rm|suite|apt|unit)\s*#?\s*\d{2,5}\b|房号|房间\s*\d+"#,
        options: [.caseInsensitive]
    )
    private static let wechatRegex = try! NSRegularExpression(
        pattern: #"\bwxid_[A-Z0-9_-]{3,}\b|\b(?:wechat|vx|weixin)\s*[:#\-]?\s*[A-Z0-9_.\-]{3,}|(?:v信|微信(?:号)?)\s*[:#\-]?\s*[A-Z0-9_.\-]{2,}|v信|微信号"#,
        options: [.caseInsensitive]
    )
    private static let urlRegex = try! NSRegularExpression(pattern: #"https?://|www\."#, options: [.caseInsensitive])

    private static func normalizeForPIICheck(_ raw: String) -> String {
        let nfkc = raw.precomposedStringWithCompatibilityMapping
        var out = String.UnicodeScalarView()
        out.reserveCapacity(nfkc.unicodeScalars.count)
        for scalar in nfkc.unicodeScalars {
            // Strip all Unicode format characters (\p{Cf}) and soft hyphen (U+00AD).
            if scalar.properties.generalCategory == .format || scalar.value == 0x00AD {
                continue
            }
            switch scalar.value {
            case 0x2010...0x2015, 0x2212, 0xFE58, 0xFE63, 0xFF0D:
                out.append(UnicodeScalar(0x2D)!) // "-"
            case 0x00B7, 0x2022, 0x2024, 0x2027, 0x3002, 0xFF0E:
                out.append(UnicodeScalar(0x2E)!) // "."
            default:
                out.append(scalar)
            }
        }
        return String(out)
            .split(whereSeparator: \.isWhitespace)
            .joined(separator: " ")
            .trimmingCharacters(in: .whitespacesAndNewlines)
    }

    public static func containsPII(_ raw: String) -> Bool {
        let normalized = normalizeForPIICheck(raw)
        if normalized.isEmpty { return false }
        if LioWalletPIIGuard.containsForbiddenPII(in: normalized, forbidRoomNumber: true) {
            return true
        }
        let digitCount = normalized.unicodeScalars.filter { (0x30...0x39).contains($0.value) }.count
        if digitCount >= 7 {
            return true
        }
        let range = NSRange(normalized.startIndex..., in: normalized)
        for regex in [emailRegex, phoneOrCardRegex, passportRegex, roomRegex, wechatRegex, urlRegex] {
            if regex.firstMatch(in: normalized, range: range) != nil {
                return true
            }
        }
        return false
    }

    public static func sanitize(
        nickname rawNickname: String,
        city rawCity: String,
        defaultNickname: String = "Explorer",
        defaultCity: String = "Shanghai"
    ) -> LioChinaSimSanitizedIdentity {
        // Evaluate PII strictly on the FULL untruncated input BEFORE clamping length.
        let nickBlocked = !rawNickname.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty
            && containsPII(rawNickname)
        let cityBlocked = !rawCity.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty
            && containsPII(rawCity)
        let cleanNick = nickBlocked ? "" : clampText(rawNickname, maxLength: 18)
        let cleanCity = cityBlocked ? "" : clampText(rawCity, maxLength: 24)
        return LioChinaSimSanitizedIdentity(
            nickname: cleanNick.isEmpty ? defaultNickname : cleanNick,
            departureCity: cleanCity.isEmpty ? defaultCity : cleanCity,
            piiBlocked: nickBlocked || cityBlocked
        )
    }

    private static func clampText(_ raw: String, maxLength: Int) -> String {
        let filtered = raw.unicodeScalars.filter { scalar in
            scalar.properties.generalCategory != .format
                && scalar.value != 0x00AD
                && scalar.value >= 0x20
                && scalar.value != 0x7F
                && !(0x80...0x9F).contains(scalar.value)
                && !["<", ">", "\"", "'", "`", "\\"].contains(Character(scalar))
        }
        let collapsed = String(filtered)
            .split(whereSeparator: \.isWhitespace)
            .joined(separator: " ")
            .trimmingCharacters(in: .whitespacesAndNewlines)
        return String(collapsed.prefix(maxLength))
    }
}

/// Shareable 9:16 passport stamp metadata with zero-PII Universal Link attribution.
public struct LioChinaSimStampSummary: Equatable, Hashable, Sendable {
    public let mode: LioChinaSimMode
    public let language: LioLanguage
    public let rank: LioChinaSimRank
    public let clearedLevels: Int
    public let totalLevels: Int
    public let totalElapsedSeconds: Int
    public let score: Int
    public let feeSavedRMB: Double
    public let nickname: String
    public let departureCity: String
    public let piiBlocked: Bool
    public let anonymousRef: String
    public let universalLinkURL: String

    public static func make(
        from state: LioChinaSimState,
        language: LioLanguage,
        rawNickname: String = "",
        rawCity: String = ""
    ) -> LioChinaSimStampSummary {
        let identity = LioChinaSimSanitizer.sanitize(nickname: rawNickname, city: rawCity)
        let safeSeconds = max(1, min(999, state.totalElapsedSeconds))
        let seed = "g2c.sim.ios.v1:\(language.wireCode):\(state.mode.rawValue):\(state.rank.rawValue):\(safeSeconds):\(state.score)"
        let digest = SHA256.hash(data: Data(seed.utf8))
        let anonRef = String(digest.map { String(format: "%02x", $0) }.joined().prefix(10))
        let link = "https://go2china.space/r/sim?l=\(language.wireCode)&m=\(state.mode.rawValue)&r=\(state.rank.rawValue)&s=\(safeSeconds)&ref=\(anonRef)"
        return LioChinaSimStampSummary(
            mode: state.mode,
            language: language,
            rank: state.rank,
            clearedLevels: state.clearedCount,
            totalLevels: state.levels.count,
            totalElapsedSeconds: safeSeconds,
            score: state.score,
            feeSavedRMB: state.splitFeeSavedRMB,
            nickname: identity.nickname,
            departureCity: identity.departureCity,
            piiBlocked: identity.piiBlocked,
            anonymousRef: anonRef,
            universalLinkURL: link
        )
    }

    public var formattedDuration: String {
        let minutes = totalElapsedSeconds / 60
        let seconds = totalElapsedSeconds % 60
        return "\(minutes)m \(seconds < 10 ? "0" : "")\(seconds)s"
    }
}
