import CJCleanupClient
import CJLioUser
import Foundation

/// Removes the per-account `G2C Living` local state (`living-os/living-os.json`, Build 112-B / #B04)
/// and any residual `lio.living.state.v1` fallback key on account deletion (`account_cleanup`) or
/// invalid session (`session_invalid`) so the account's message folder reads back completely empty.
@MainActor public enum LioLivingCleanup {
    public static func erase(
        in capturedTripDirectory: DeviceCleanupDirectory,
        defaults: UserDefaults = .standard
    ) throws {
        let directory = try capturedTripDirectory.child(LioAccountFolders.livingDirectoryName)
        try directory.removeOwnedFile(named: LioAccountFolders.livingFileName)
        try directory.removeEmptyChild()
        defaults.removeObject(forKey: LioLivingStore.defaultsKey)
    }
}
