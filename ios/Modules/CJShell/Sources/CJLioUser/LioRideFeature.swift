import Foundation

/// JT-20261217-001 item 10. One default-off switch for the English name "Ride" and the route map on the taxi page.
/// With it off, every word, route and test is the earlier "Taxi" behaviour; Chinese text is unchanged either way.
enum LioRideFeature {
    static let infoKey = "G2CRideMapEnabled"
    static func enabled(infoValue: Any?) -> Bool { infoValue as? String == "YES" }

    static var enabledInBuild: Bool {
        if enabled(infoValue: Bundle.main.object(forInfoDictionaryKey: infoKey)) { return true }
        #if DEBUG
        return ProcessInfo.processInfo.arguments.contains("--lio-ride-map")
        #else
        return false
        #endif
    }

    /// The earlier English wording of a "Ride" phrase.
    static func legacy(_ english: String) -> String {
        english.replacingOccurrences(of: "Ride", with: "Taxi").replacingOccurrences(of: "ride", with: "taxi")
    }

    static func english(_ text: String, enabled: Bool = enabledInBuild) -> String {
        enabled ? text : legacy(text)
    }
}

extension LioLanguage {
    /// `text` for a phrase that says "Ride" in English once the switch is on.
    func ride(_ english: String, _ chinese: String, enabled: Bool = LioRideFeature.enabledInBuild) -> String {
        text(LioRideFeature.english(english, enabled: enabled), chinese)
    }
}
