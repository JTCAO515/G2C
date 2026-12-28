import CJCleanupClient
import CJLioUser

/// Removes the per-account Payment Readiness checklist (`payment-readiness/payment-readiness.json`)
/// on account deletion (`account_cleanup`) or invalid session (`session_invalid`) so the account's
/// message folder reads back completely empty (`requireEmpty`).
@MainActor public enum LioPaymentReadinessCleanup {
    public static func erase(in capturedTripDirectory: DeviceCleanupDirectory) throws {
        let directory = try capturedTripDirectory.child(LioAccountFolders.paymentReadinessDirectoryName)
        try directory.removeOwnedFile(named: LioAccountFolders.paymentReadinessFileName)
        try directory.removeEmptyChild()
    }
}
