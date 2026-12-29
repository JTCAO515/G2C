import Foundation

/// Values stored in the app's shared UserDefaults rather than an account folder:
/// the nationality chosen in Local Support, the arrival checklist progress, and local banner/welcome dismissal
/// records (which carry `tripID` and dates). Deleting the account removes them (JT 2026-11-25).
public enum LioDeviceDefaultsCleanup {
    /// Exact shared UserDefaults keys cleared on account deletion.
    /// Must match the `@AppStorage` keys in LioLocalSupportView, LioArrivalView, LioTaxiView,
    /// LioPaymentReadinessView, LioDiagnosticLog, LioTimingLog, and the arrival checklist,
    /// plus the legacy unscoped Toolkit arrival banner dismissal key.
    public static let keys = [
        "lio.local-support.nationality",
        "lio.arrival.progress.v1",
        "lio.toolkit.arrival.dismissed.v1",
        "lio.visaStay.arrivalDay",
        "lio.visaStay.policy",
        "lio.paymentReadiness.completed",
        "g2c.lio.problem-notes.v1",
        "lio.timing.v1",
        "lio.taxi.search-city.v1",
        "lio.taxi.seen-guide.v1",
        "lio.living.state.v1",
    ]

    /// User/account-specific UserDefaults keys cleared immediately on sign-out or A -> B account switch
    /// so personal nationality, arrival, payment readiness, taxi city, and diagnostic notes never bleed across accounts.
    public static let signOutKeys = [
        "lio.local-support.nationality",
        "lio.arrival.progress.v1",
        "lio.toolkit.arrival.dismissed.v1",
        "lio.visaStay.arrivalDay",
        "lio.visaStay.policy",
        "lio.paymentReadiness.completed",
        "g2c.lio.problem-notes.v1",
        "lio.timing.v1",
        "lio.taxi.search-city.v1",
        "lio.taxi.seen-guide.v1",
        "lio.living.state.v1",
    ]

    /// Legacy keys retired by current builds (e.g. `lio.taxi.search-city.v1`, retired when taxi search
    /// switched to explicit city confirmation) that are still erased on account deletion and sign-out.
    public static let legacyKeys: Set<String> = [
        "lio.taxi.search-city.v1",
    ]

    /// Scoped UserDefaults key prefixes (carrying `<scope>` hashes) cleared on account deletion and sign-out.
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
        removeTemporaryExports()
    }

    /// Clears cross-account UserDefaults keys, scoped banner dismissals, and temporary plaintext export folders
    /// on sign-out / account switch so no previous account's preferences or trip IDs leak to the next user.
    public static func eraseForSignOut(in defaults: UserDefaults = .standard) {
        for key in signOutKeys { defaults.removeObject(forKey: key) }
        for key in defaults.dictionaryRepresentation().keys where matchesPrefix(key) {
            defaults.removeObject(forKey: key)
        }
        removeTemporaryExports()
    }

    /// Removes temporary plaintext export directories (`LioRoadbookExport` and `go2china-export`)
    /// so a crash during sharing cannot leave personal PDF/JSON files in `tmp/` across sessions.
    public static func removeTemporaryExports(
        temporaryDirectory: URL = FileManager.default.temporaryDirectory
    ) {
        let fm = FileManager.default
        for name in ["LioRoadbookExport", "go2china-export"] {
            let folder = temporaryDirectory.appendingPathComponent(name, isDirectory: true)
            try? fm.removeItem(at: folder)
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
