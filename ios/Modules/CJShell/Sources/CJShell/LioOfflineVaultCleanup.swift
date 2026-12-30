import CJLioUser
import Foundation

/// Cryptographically erases all per-account `LioEncryptedOfflineVault` Keychain keys and AES-GCM mirror files
/// on sign-out, account switch, or account deletion (`account_cleanup`).
@MainActor public enum LioOfflineVaultCleanup {
    public enum Failure: Error, Equatable { case stillPresent }

    public static func eraseAll(
        directory: URL = LioEncryptedOfflineVault.defaultDirectory(),
        keyStore: (any LioVaultKeyStore)? = nil
    ) throws {
        if let keyStore {
            try LioEncryptedOfflineVault.clearAll(directory: directory, keyStore: keyStore)
        } else {
            try LioEncryptedOfflineVault.clearDefaultStorageForLifecycle()
        }
    }

    /// Confirms that no encrypted offline credential mirror files remain in `directory` before
    /// account deletion reports local cleanup complete.
    public static func requireAbsent(
        directory: URL = LioEncryptedOfflineVault.defaultDirectory()
    ) throws {
        let fm = FileManager.default
        guard fm.fileExists(atPath: directory.path) else { return }
        let entries = try fm.contentsOfDirectory(atPath: directory.path)
        let hasVaultFile = entries.contains { name in
            name == LioEncryptedOfflineVault.legacyFileName
                || (name.hasPrefix("offline-credentials.") && name.hasSuffix(".aesgcm"))
        }
        guard !hasVaultFile else { throw Failure.stillPresent }
    }
}
