import Foundation

/// #1260 "Where am I?": the traveller's position as a Chinese address, from Local Support. Behind
/// `G2CLocalAddressEnabled`, off unless the build says YES. It uses the Nearby relay's reverse lookup, so without
/// Nearby there is no entry either. Nothing is sent until the traveller taps the button.
enum LioLocalAddressFeature {
    static let infoKey = "G2CLocalAddressEnabled"
    static func enabled(infoValue: Any?) -> Bool { infoValue as? String == "YES" }

    static var enabledInBuild: Bool {
        if enabled(infoValue: Bundle.main.object(forInfoDictionaryKey: "G2CLocalAddressEnabled")) { return true }
        #if DEBUG
        return ProcessInfo.processInfo.arguments.contains("--lio-local-address-preview")
        #else
        return false
        #endif
    }
}

enum LioLocalAddressResult: Equatable {
    case address(String)
    /// iOS gave no position: permission is off, or no fix was found.
    case noPosition
    /// #1748: the in-app location choice has not been made.
    case consentNeeded
    /// Device position is outside mainland China.
    case outsideMainland
    case offline, signInRequired, notEnabled, limitReached, unavailable

    init(failure: Error) {
        if let code = (failure as? URLError)?.code,
           [.notConnectedToInternet, .networkConnectionLost, .dataNotAllowed].contains(code) {
            self = .offline
            return
        }
        switch failure as? LioNearbyFailure {
        case .locationDenied: self = .noPosition
        case .consentNeeded: self = .consentNeeded
        case .outsideMainland: self = .outsideMainland
        case .signInRequired: self = .signInRequired
        case .notEnabled: self = .notEnabled
        case .quotaExceeded, .rateLimited: self = .limitReached
        case .timedOut, .unavailable, nil: self = .unavailable
        }
    }

    /// Position first, then its address. No position means nothing is sent.
    @MainActor static func lookup(
        position: @MainActor () async throws -> LioTaxiPlace.Coordinate,
        reverse: @MainActor (LioTaxiPlace.Coordinate) async throws -> String?
    ) async -> Self {
        do {
            let here = try await position()
            guard LioMainlandCoordinates.isLikelyInMainlandChina(here) else {
                return .outsideMainland
            }
            guard let address = try await reverse(here), !address.isEmpty else { return .unavailable }
            return .address(address)
        } catch {
            return Self(failure: error)
        }
    }

    /// What to say instead of an address; nil when there is one.
    func message(_ language: LioLanguage) -> String? {
        switch self {
        case .address: nil
        case .noPosition:
            language.text("Your location isn’t available. Check that location access is on, then try again.",
                          "没有取得位置。请确认已允许定位，再试一次。")
        case .consentNeeded:
            language.text("Use your location to look up the address.", "使用你的位置，才能找到地址。")
        case .outsideMainland:
            language.text("Chinese street address lookup covers mainland China. Tap below to preview Beijing or Shanghai.",
                          "中文地址功能目前覆盖中国大陆。点击下方体验北京或上海示例地址。")
        case .offline:
            language.text("Connect to the internet to look up your address.", "联网后可查看当前位置的中文地址。")
        case .signInRequired:
            language.text("Sign in again, then try again.", "请重新登录后重试。")
        case .notEnabled:
            language.text("Address lookup isn’t available for this account.", "此账号暂未开通地址功能。")
        case .limitReached:
            language.text("Too many lookups for now. Try again later.", "查找次数暂时达到上限，请稍后再试。")
        case .unavailable:
            language.text("Your address couldn’t be found. Try again.", "暂时查不到当前位置的地址，请重试。")
        }
    }
}
