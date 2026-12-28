import CJCleanupClient
import CJLioUser

/// Removes the per-account Visa Stay Countdown record (`visa-stay-countdown/visa-stay-countdown.json`)
/// on account deletion (`account_cleanup`) or invalid session (`session_invalid`) so the account's
/// message folder reads back completely empty (`requireEmpty`).
@MainActor public enum LioVisaStayCountdownCleanup {
    public static func erase(in capturedTripDirectory: DeviceCleanupDirectory) throws {
        let directory = try capturedTripDirectory.child(LioAccountFolders.visaStayCountdownDirectoryName)
        try directory.removeOwnedFile(named: LioAccountFolders.visaStayCountdownFileName)
        try directory.removeEmptyChild()
    }
}
