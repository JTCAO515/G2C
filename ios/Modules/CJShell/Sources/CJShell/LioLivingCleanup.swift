import CJCleanupClient
import CJLioUser

/// Removes the per-account `G2C Living` local state (`living-os/living-os.json`, Build 112-B / #B04)
/// on account deletion (`account_cleanup`) or invalid session (`session_invalid`) so the account's
/// message folder reads back completely empty (`requireEmpty`).
@MainActor public enum LioLivingCleanup {
    public static func erase(in capturedTripDirectory: DeviceCleanupDirectory) throws {
        let directory = try capturedTripDirectory.child(LioAccountFolders.livingDirectoryName)
        try directory.removeOwnedFile(named: LioAccountFolders.livingFileName)
        try directory.removeEmptyChild()
    }
}
