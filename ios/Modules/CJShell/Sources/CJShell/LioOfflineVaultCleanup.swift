import CJLioUser
import Foundation

/// Cryptographically erases all per-account `LioEncryptedOfflineVault` Keychain keys and AES-GCM mirror files
/// on sign-out, account switch, or account deletion (`account_cleanup`).
@MainActor public enum LioOfflineVaultCleanup {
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
}
