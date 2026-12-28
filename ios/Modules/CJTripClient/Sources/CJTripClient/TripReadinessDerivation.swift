import Foundation

/// Silent device eSIM compatibility classification (Build 110 / B110-3).
/// Mainland China (`CH/A`) dual physical SIM devices and carrier-locked phones NEVER hit a dead end:
/// they automatically switch to airport physical tourist SIM + compliant `+86` SMS secondary guidance.
public enum TripDeviceESIMEligibility: String, Equatable, Hashable, Codable, Sendable {
    case esimReady = "esim_ready"
    case mainlandChinaDualPhysicalSIM = "mainland_china_dual_sim"
    case carrierLocked = "carrier_locked"
    case hardwareUnsupported = "hardware_unsupported"

    public var supportsNativeESIM: Bool {
        self == .esimReady
    }
}

/// Non-churn fallback options shown automatically whenever a device cannot install an eSIM.
public enum TripConnectivityFallbackOption: String, CaseIterable, Identifiable, Equatable, Hashable, Sendable {
    case airportPhysicalTouristSIM = "airport_physical_tourist_sim"
    case compliantPlus86SecondaryNumber = "compliant_plus86_sms_secondary"
    case airportPocketWiFi = "airport_pocket_wifi"

    public var id: String { rawValue }
}

/// Pure, injectable detector for mainland `CH/A` models, carrier-lock state, and iOS 17.4+ one-tap support.
public struct TripDeviceCapabilitySnapshot: Equatable, Hashable, Sendable {
    public let hardwareIdentifier: String
    public let modelRegionHint: String?
    public let carrierLocked: Bool
    public let hardwareSupportsESIM: Bool
    public let osMajorVersion: Int
    public let osMinorVersion: Int

    public init(
        hardwareIdentifier: String = TripDeviceCapabilityDetector.currentHardwareIdentifier(),
        modelRegionHint: String? = nil,
        carrierLocked: Bool = false,
        hardwareSupportsESIM: Bool = true,
        osMajorVersion: Int = ProcessInfo.processInfo.operatingSystemVersion.majorVersion,
        osMinorVersion: Int = ProcessInfo.processInfo.operatingSystemVersion.minorVersion
    ) {
        self.hardwareIdentifier = hardwareIdentifier
        self.modelRegionHint = modelRegionHint
        self.carrierLocked = carrierLocked
        self.hardwareSupportsESIM = hardwareSupportsESIM
        self.osMajorVersion = osMajorVersion
        self.osMinorVersion = osMinorVersion
    }

    public var supportsAppleOneTapInstall: Bool {
        eligibility.supportsNativeESIM && (osMajorVersion > 17 || (osMajorVersion == 17 && osMinorVersion >= 4))
    }

    public var eligibility: TripDeviceESIMEligibility {
        TripDeviceCapabilityDetector.evaluate(self)
    }

    public var fallbackOptions: [TripConnectivityFallbackOption] {
        eligibility.supportsNativeESIM ? [] : TripConnectivityFallbackOption.allCases
    }
}

public enum TripDeviceCapabilityDetector {
    /// Known mainland China `CH/A` dual physical SIM markers and Apple model numbers.
    private static let mainlandMarkers: [String] = [
        "ch/a", "cn_mainland", "cn-mainland", "mainland_china", "china_mainland", "国行", "dual_physical_sim",
        "a2104", "a2108", "a2220", "a2223", "a2404", "a2408", "a2412",
        "a2635", "a2640", "a2645", "a2884", "a2888", "a2892", "a2896",
        "a3092", "a3096", "a3104", "a3108", "a3288", "a3291", "a3294", "a3297",
    ]

    /// Legacy pre-XS iPhone hardware identifiers lacking eSIM hardware.
    private static let preESIMIdentifiers: Set<String> = [
        "iphone8,1", "iphone8,2", "iphone8,4",
        "iphone9,1", "iphone9,2", "iphone9,3", "iphone9,4",
        "iphone10,1", "iphone10,2", "iphone10,3", "iphone10,4", "iphone10,5", "iphone10,6",
    ]

    public static func currentHardwareIdentifier() -> String {
        var systemInfo = utsname()
        uname(&systemInfo)
        let mirror = Mirror(reflecting: systemInfo.machine)
        let bytes = mirror.children.compactMap { element -> UInt8? in
            guard let value = element.value as? Int8, value != 0 else { return nil }
            return UInt8(bitPattern: value)
        }
        return String(decoding: bytes, as: UTF8.self)
    }

    public static func isMainlandCHADevice(hardwareIdentifier: String, modelRegionHint: String?) -> Bool {
        let combined = "\(hardwareIdentifier) \(modelRegionHint ?? "")".lowercased()
        return mainlandMarkers.contains { combined.contains($0) }
    }

    public static func evaluate(_ snapshot: TripDeviceCapabilitySnapshot) -> TripDeviceESIMEligibility {
        if isMainlandCHADevice(hardwareIdentifier: snapshot.hardwareIdentifier, modelRegionHint: snapshot.modelRegionHint) {
            return .mainlandChinaDualPhysicalSIM
        }
        if snapshot.carrierLocked {
            return .carrierLocked
        }
        let lowerHW = snapshot.hardwareIdentifier.trimmingCharacters(in: .whitespacesAndNewlines).lowercased()
        if !snapshot.hardwareSupportsESIM || preESIMIdentifiers.contains(lowerHW) {
            return .hardwareUnsupported
        }
        return .esimReady
    }
}

/// Deterministic `tripDays + 1` eSIM tier derivation (Build 110 / B110-3).
public struct TripReadinessESIMPlan: Equatable, Hashable, Sendable {
    public static let tierDays: [Int] = [3, 5, 7, 10, 15, 30, 60]
    public static let dataTiersGB: [Int] = [3, 5, 10, 15, 20, 30, 50]

    public let tripDays: Int
    public let bufferedCoverageDays: Int
    public let recommendedTierDays: Int
    public let suggestedDataGB: Int
    public let deviceSnapshot: TripDeviceCapabilitySnapshot
    public let eligibility: TripDeviceESIMEligibility
    public let fallbackOptions: [TripConnectivityFallbackOption]

    public var recommendsPhysicalSIMFallback: Bool {
        !eligibility.supportsNativeESIM
    }

    public static func derive(
        tripDays: Int,
        device: TripDeviceCapabilitySnapshot = TripDeviceCapabilitySnapshot()
    ) -> TripReadinessESIMPlan {
        let clampedTripDays = max(1, min(180, tripDays))
        let buffered = clampedTripDays + 1
        let tier = tierDays.first(where: { $0 >= buffered }) ?? tierDays.last!
        let conservativeGB = max(3, (buffered * 3 + 1) / 2)
        let dataGB = dataTiersGB.first(where: { $0 >= conservativeGB }) ?? dataTiersGB.last!
        let eligibility = device.eligibility
        return TripReadinessESIMPlan(
            tripDays: clampedTripDays,
            bufferedCoverageDays: buffered,
            recommendedTierDays: tier,
            suggestedDataGB: dataGB,
            deviceSnapshot: device,
            eligibility: eligibility,
            fallbackOptions: device.fallbackOptions
        )
    }
}

/// Deterministic 240-hour China transit visa-free `A -> China -> B` route validator (Build 110 / B110-3).
/// Explicitly catches `A -> China -> A` round trips that cause airline check-in boarding denial,
/// and recognizes Hong Kong (`HK`), Macao (`MO`), and Taiwan (`TW`) as valid distinct third regions.
public enum Transit240hRouteVerdict: String, Equatable, Hashable, Sendable {
    case validThirdRegion = "valid_third_region"
    case blockedSameOriginReturn = "blocked_same_origin_return"
    case invalidMainlandEndpoint = "invalid_mainland_endpoint"
    case incomplete = "incomplete"

    public var isEligiblePattern: Bool {
        self == .validThirdRegion
    }
}

public struct Transit240hRouteEvaluation: Equatable, Hashable, Sendable {
    public let verdict: Transit240hRouteVerdict
    public let normalizedOrigin: String?
    public let normalizedNext: String?
    public let usesHKMOTWThirdRegion: Bool

    public var isEligiblePattern: Bool { verdict.isEligiblePattern }
}

public enum Transit240hRouteValidator {
    private static let mainlandCodes: Set<String> = ["CN", "CHN", "CHINA", "MAINLAND", "MAINLAND_CHINA"]
    private static let validThirdRegionSARs: Set<String> = ["HK", "MO", "TW"]
    private static let aliases: [String: String] = [
        "HONG KONG": "HK", "HONGKONG": "HK", "HKG": "HK", "香港": "HK",
        "MACAO": "MO", "MACAU": "MO", "MFM": "MO", "澳门": "MO", "澳門": "MO",
        "TAIWAN": "TW", "TPE": "TW", "台湾": "TW", "台灣": "TW",
        "USA": "US", "UNITED STATES": "US", "AMERICA": "US", "美国": "US",
        "UK": "GB", "GBR": "GB", "UNITED KINGDOM": "GB", "英国": "GB",
        "JAPAN": "JP", "JPN": "JP", "日本": "JP",
        "SOUTH KOREA": "KR", "KOREA": "KR", "KOR": "KR", "韩国": "KR",
        "SINGAPORE": "SG", "SGP": "SG", "新加坡": "SG",
        "FRANCE": "FR", "FRA": "FR", "法国": "FR",
        "GERMANY": "DE", "DEU": "DE", "德国": "DE",
        "SPAIN": "ES", "ESP": "ES", "西班牙": "ES",
        "RUSSIA": "RU", "RUS": "RU", "俄罗斯": "RU",
        "AUSTRALIA": "AU", "AUS": "AU", "澳大利亚": "AU",
        "CANADA": "CA", "CAN": "CA", "加拿大": "CA",
        "THAILAND": "TH", "THA": "TH", "泰国": "TH",
        "CHINA": "CN", "CHN": "CN", "MAINLAND CHINA": "CN", "中国": "CN", "中国大陆": "CN",
    ]

    public static func normalizeRegion(_ raw: String?) -> String? {
        guard let raw else { return nil }
        let collapsed = raw
            .trimmingCharacters(in: .whitespacesAndNewlines)
            .uppercased()
            .split(whereSeparator: { $0.isWhitespace })
            .joined(separator: " ")
        guard !collapsed.isEmpty else { return nil }
        if let mapped = aliases[collapsed] {
            return mapped
        }
        return collapsed
    }

    public static func evaluate(origin: String?, next: String?) -> Transit240hRouteEvaluation {
        let normOrigin = normalizeRegion(origin)
        let normNext = normalizeRegion(next)
        guard let normOrigin, let normNext else {
            return Transit240hRouteEvaluation(
                verdict: .incomplete,
                normalizedOrigin: normOrigin,
                normalizedNext: normNext,
                usesHKMOTWThirdRegion: false
            )
        }
        if mainlandCodes.contains(normOrigin) || mainlandCodes.contains(normNext) {
            return Transit240hRouteEvaluation(
                verdict: .invalidMainlandEndpoint,
                normalizedOrigin: normOrigin,
                normalizedNext: normNext,
                usesHKMOTWThirdRegion: false
            )
        }
        if normOrigin == normNext {
            return Transit240hRouteEvaluation(
                verdict: .blockedSameOriginReturn,
                normalizedOrigin: normOrigin,
                normalizedNext: normNext,
                usesHKMOTWThirdRegion: false
            )
        }
        let usesSAR = validThirdRegionSARs.contains(normOrigin) || validThirdRegionSARs.contains(normNext)
        return Transit240hRouteEvaluation(
            verdict: .validThirdRegion,
            normalizedOrigin: normOrigin,
            normalizedNext: normNext,
            usesHKMOTWThirdRegion: usesSAR
        )
    }
}

/// Pure trip-level save-to-gap derivation directly over `RichStructuredTripContent`.
public struct TripReadinessStructuredSummary: Equatable, Sendable {
    public let tripDays: Int
    public let esimPlan: TripReadinessESIMPlan
    public let hasDomesticFlightIndicator: Bool
    public let stopLabels: [String]
}

public enum TripReadinessPlanDerivation {
    private static let domesticFlightKeywords: [String] = [
        "国内航班", "飞往", "航班", "domestic flight", "fly to", "airport", "机场",
    ]

    public static func derive(
        from content: RichStructuredTripContent,
        device: TripDeviceCapabilitySnapshot = TripDeviceCapabilitySnapshot()
    ) -> TripReadinessStructuredSummary {
        let tripDays: Int
        let labels: [String]
        let searchableLines: [String]

        switch content {
        case .legacy(let doc):
            let distinctDates = Set(doc.items.compactMap { item -> String? in
                if case .known(let date) = item.start.date { return date }
                return nil
            })
            tripDays = max(1, distinctDates.count)
            labels = doc.items.map(\.text)
            searchableLines = doc.items.map(\.text)
        case .calendar(let doc):
            tripDays = max(1, doc.days.count)
            labels = doc.items.map(\.value.text)
            searchableLines = doc.items.map(\.value.text)
        case .rich(let doc):
            tripDays = max(1, doc.days.count)
            labels = doc.items.map { item in
                item.place.nameZH.isEmpty ? item.calendarItem.value.text : item.place.nameZH
            }
            searchableLines = doc.items.map { item in
                "\(item.place.nameZH) \(item.place.nameEN) \(item.calendarItem.value.text) \(item.note ?? "")"
            }
        }

        let hasFlight = searchableLines.contains { raw in
            let lowered = raw.lowercased()
            return domesticFlightKeywords.contains { lowered.contains($0) }
        }
        return TripReadinessStructuredSummary(
            tripDays: tripDays,
            esimPlan: TripReadinessESIMPlan.derive(tripDays: tripDays, device: device),
            hasDomesticFlightIndicator: hasFlight,
            stopLabels: labels
        )
    }
}
