import Foundation

/// Runtime release-channel policy for App Store v1.0 (`G2CAppStore`) builds.
///
/// SwiftPM targets do not receive Xcode app target `SWIFT_ACTIVE_COMPILATION_CONDITIONS`,
/// so `CJLioUser` reads the signed bundle's `Info.plist` keys (`G2CAppStoreRelease` and
/// `G2CStorefrontPolicy`) and keeps all demo/beta/placeholder surfaces strictly off in
/// App Store releases.
public enum LioAppStoreReleaseFeature {
    public static let infoKey = "G2CAppStoreRelease"
    public static let storefrontPolicyKey = "G2CStorefrontPolicy"
    public static let overseasStorefrontPolicy = "overseas_excluding_mainland_china"

    public static let termsURL = URL(string: "https://go2china.space/terms")!
    public static let privacyURL = URL(string: "https://go2china.space/privacy")!
    public static let supportEmail = "admin@go2china.space"

    public static func isAppStoreRelease(info: [String: Any]? = Bundle.main.infoDictionary) -> Bool {
        if let flag = info?[infoKey] as? Bool { return flag }
        if let text = info?[infoKey] as? String {
            let trimmed = text.trimmingCharacters(in: .whitespacesAndNewlines).lowercased()
            return trimmed == "yes" || trimmed == "true" || trimmed == "1"
        }
        return false
    }

    public static func isOverseasOnlyStorefront(info: [String: Any]? = Bundle.main.infoDictionary) -> Bool {
        (info?[storefrontPolicyKey] as? String) == overseasStorefrontPolicy
    }

    /// Beta badges, internal tester labels, and invitation-code shortcuts are hidden in App Store Release.
    public static func showsBetaChrome(info: [String: Any]? = Bundle.main.infoDictionary) -> Bool {
        !isAppStoreRelease(info: info)
    }

    /// Hides the non-purchasable "Coming soon" subscription preview in App Store Release (Apple 2.1(b)),
    /// while preserving `LioSubscriptionView` intact for StoreKit 2 integration.
    public static func showsPlaceholderSubscription(info: [String: Any]? = Bundle.main.infoDictionary) -> Bool {
        !isAppStoreRelease(info: info)
    }

    /// Shows the live StoreKit 2 Trip Pass store (ADR-0006 2026-12-28 revision).
    /// Fail-closed in App Store Release unless explicitly opted in via `G2CTripPassStoreEnabled`
    /// (prevents Apple 2.1(b) rejection before App Store Connect SKUs are approved & ready).
    public static func showsTripPassStore(info: [String: Any]? = Bundle.main.infoDictionary) -> Bool {
        if let flag = info?["G2CTripPassStoreEnabled"] as? Bool {
            return flag
        }
        if let raw = info?["G2CTripPassStoreEnabled"] as? String {
            let trimmed = raw.trimmingCharacters(in: .whitespacesAndNewlines).lowercased()
            if trimmed == "yes" || trimmed == "true" || trimmed == "1" { return true }
            if trimmed == "no" || trimmed == "false" || trimmed == "0" { return false }
        }
        return !isAppStoreRelease(info: info)
    }

    /// Hides the empty eSIM toolkit card in App Store Release unless live carrier plans are active.
    public static func showsESIMToolkitEntry(
        info: [String: Any]? = Bundle.main.infoDictionary,
        hasLivePlans: Bool = false
    ) -> Bool {
        guard isAppStoreRelease(info: info) else { return true }
        return hasLivePlans && (info?["G2CCommerceESIMEnabled"] as? String == "YES")
    }
}
