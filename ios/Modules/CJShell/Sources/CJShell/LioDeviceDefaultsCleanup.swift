import CJLioUser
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

    /// App Group UserDefaults suite shared between the main app and `G2CWidgets`.
    public static let appGroupSuiteName = LioAppGroupDefaultsStore.appGroupIdentifier

    /// Explicit keys stored in App Group `group.g2c.offline` shared UserDefaults.
    public static let appGroupKeys = [
        LioLiveActivityInteractiveStore.journeyStateKey,
        LioLiveActivityInteractiveStore.pendingActionKey,
    ]

    /// Pure filesystem directory names removed from `tmp/` on sign-out, account deletion, and launch hygiene.
    /// Uses filesystem names/prefixes only (zero compile-time coupling to optional feature modules).
    public static let temporaryExportDirectoryNames = [
        "LioRoadbookExport",
        "go2china-export",
        "LioExpensePackExport",
        "Go2ChinaExpenseExport",
        "go2china-expense-pack",
        "ExpensePackExport",
        "LioAudioGuideExport",
    ]

    /// Pure filesystem directory names removed from `Caches/` (and `Caches/Go2China/`) for Audio Guide audio caches.
    public static let audioGuideCacheDirectoryNames = [
        "LioAudioGuide",
        "G2CAudioGuide",
        "Go2ChinaAudioGuide",
        "AudioGuideCache",
        "audio-guide-cache",
        "go2china-audio-guide",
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

    /// Clears all account-owned App Group (`group.g2c.offline`) shared UserDefaults state
    /// (widget quick-launch snapshots, pending AppIntent handoffs, and any `g2c.`/`lio.` keys).
    public static func eraseAppGroupDefaults(
        suiteName: String = appGroupSuiteName,
        defaults: UserDefaults? = nil
    ) {
        let trimmed = suiteName.trimmingCharacters(in: .whitespacesAndNewlines)
        guard let target = defaults ?? (trimmed.isEmpty ? nil : UserDefaults(suiteName: trimmed)) else {
            return
        }
        for key in appGroupKeys {
            target.removeObject(forKey: key)
        }
        if !trimmed.isEmpty, let persistent = target.persistentDomain(forName: trimmed) {
            for key in persistent.keys where key.hasPrefix("g2c.") || key.hasPrefix("lio.") {
                target.removeObject(forKey: key)
            }
            let remaining = (target.persistentDomain(forName: trimmed) ?? [:]).filter {
                !$0.key.hasPrefix("g2c.") && !$0.key.hasPrefix("lio.")
            }
            if remaining.isEmpty {
                target.removePersistentDomain(forName: trimmed)
            }
        } else {
            for key in target.dictionaryRepresentation().keys where key.hasPrefix("g2c.") || key.hasPrefix("lio.") {
                target.removeObject(forKey: key)
            }
        }
    }

    /// Verifies that App Group (`group.g2c.offline`) shared UserDefaults contains zero lingering
    /// widget/intent or `g2c.`/`lio.` keys before account deletion reports completion.
    public static func requireAppGroupAbsent(
        suiteName: String = appGroupSuiteName,
        defaults: UserDefaults? = nil
    ) throws {
        let trimmed = suiteName.trimmingCharacters(in: .whitespacesAndNewlines)
        guard let target = defaults ?? (trimmed.isEmpty ? nil : UserDefaults(suiteName: trimmed)) else {
            return
        }
        guard appGroupKeys.allSatisfy({ target.object(forKey: $0) == nil }) else {
            throw Failure.stillPresent
        }
        if !trimmed.isEmpty, let persistent = target.persistentDomain(forName: trimmed) {
            let hasAccountKey = persistent.keys.contains { $0.hasPrefix("g2c.") || $0.hasPrefix("lio.") }
            guard !hasAccountKey else { throw Failure.stillPresent }
        }
    }

    /// Removes temporary plaintext export directories (`LioRoadbookExport`, `go2china-export`),
    /// Route Reel temporary videos (`tmp/go2china-route-reel-*.mp4`), Expense Pack temporary exports,
    /// and Audio Guide cache directories so a crash or sign-out/deletion never leaves personal files on disk.
    public static func removeTemporaryExports(
        temporaryDirectory: URL = FileManager.default.temporaryDirectory,
        cachesDirectory: URL? = FileManager.default.urls(for: .cachesDirectory, in: .userDomainMask).first
    ) {
        let fm = FileManager.default
        for name in temporaryExportDirectoryNames {
            let folder = temporaryDirectory.appendingPathComponent(name, isDirectory: true)
            try? fm.removeItem(at: folder)
        }
        if let tmpEntries = try? fm.contentsOfDirectory(at: temporaryDirectory, includingPropertiesForKeys: nil) {
            for entry in tmpEntries where matchesTemporaryExportEntry(entry.lastPathComponent) {
                try? fm.removeItem(at: entry)
            }
        }
        if let cachesDirectory {
            for name in audioGuideCacheDirectoryNames {
                let direct = cachesDirectory.appendingPathComponent(name, isDirectory: true)
                try? fm.removeItem(at: direct)
                let nested = cachesDirectory
                    .appendingPathComponent("Go2China", isDirectory: true)
                    .appendingPathComponent(name, isDirectory: true)
                try? fm.removeItem(at: nested)
            }
            if let cacheEntries = try? fm.contentsOfDirectory(at: cachesDirectory, includingPropertiesForKeys: nil) {
                for entry in cacheEntries where matchesAudioGuideCacheEntry(entry.lastPathComponent) {
                    try? fm.removeItem(at: entry)
                }
            }
        }
    }

    private static func matchesTemporaryExportEntry(_ name: String) -> Bool {
        let lower = name.lowercased()
        if lower.hasPrefix("go2china-route-reel-") && lower.hasSuffix(".mp4") {
            return true
        }
        if lower.hasPrefix("go2china-expense-")
            || lower.hasPrefix("g2c-expense-")
            || lower.hasPrefix("lio-expense-")
            || lower.hasPrefix("lioexpensepack")
            || lower.hasPrefix("lioexpenseexport")
            || lower.hasPrefix("go2chinaexpense")
            || lower.hasPrefix("expense-pack-")
            || lower.hasPrefix("go2china-audio-guide")
            || lower.hasPrefix("lio-audio-guide")
        {
            return true
        }
        return false
    }

    private static func matchesAudioGuideCacheEntry(_ name: String) -> Bool {
        let lower = name.lowercased()
        return lower.hasPrefix("go2china-audio-guide")
            || lower.hasPrefix("g2c-audio-guide")
            || lower.hasPrefix("lio-audio-guide")
            || lower.hasPrefix("lioaudioguide")
            || lower.hasPrefix("audioguide-cache")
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
