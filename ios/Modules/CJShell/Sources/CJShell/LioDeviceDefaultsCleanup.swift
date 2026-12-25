import Foundation

/// Values stored in the app's shared UserDefaults rather than an account folder:
/// the nationality chosen in Local Support, the arrival checklist progress, and local banner/welcome dismissal
/// records (which carry `tripID` and dates). Deleting the account removes them (JT 2026-11-25).
public enum LioDeviceDefaultsCleanup {
    /// Exact shared UserDefaults keys cleared on account deletion.
    /// Must match the `@AppStorage` keys in LioLocalSupportView, LioArrivalView and the arrival checklist,
    /// plus the legacy unscoped Toolkit arrival banner dismissal key.
    public static let keys = [
        "lio.local-support.nationality",
        "lio.arrival.progress.v1",
        "lio.toolkit.arrival.dismissed.v1",
        "lio.visaStay.arrivalDay",
        "lio.visaStay.policy",
    ]

    /// Scoped UserDefaults key prefixes (carrying `<scope>` hashes) cleared on account deletion.
    /// Must match `LioStageBannerDismissals` and `LioArrivalBannerDismissal`.
    public static let keyPrefixes = [
        "lio.stageBanner.dismissed.v1.",
        "lio.welcome.dismissed.v1.",
        "lio.toolkit.arrival.dismissed.v1.",
    ]

    /// Only account deletion (`account_cleanup`) clears them; `session_invalid` and `offline_expired` cleanups keep them.
    public static func applies(to cleanupReason: String) -> Bool { cleanupReason == "account_cleanup" }

    public static func erase(in defaults: UserDefaults = .standard) {
        for key in keys { defaults.removeObject(forKey: key) }
        for key in defaults.dictionaryRepresentation().keys where matchesPrefix(key) {
            defaults.removeObject(forKey: key)
        }
    }

    /// Account cleanup confirms that nothing is left before it reports the step done.
    public static func requireAbsent(in defaults: UserDefaults = .standard) throws {
        guard keys.allSatisfy({ defaults.object(forKey: $0) == nil }) else { throw Failure.stillPresent }
        let remainingPrefixed = defaults.dictionaryRepresentation().keys.contains { key in
            matchesPrefix(key) && defaults.object(forKey: key) != nil
        }
        guard !remainingPrefixed else { throw Failure.stillPresent }
    }

    private static func matchesPrefix(_ key: String) -> Bool {
        keyPrefixes.contains { key.hasPrefix($0) }
    }

    public enum Failure: Error, Equatable { case stillPresent }
}
