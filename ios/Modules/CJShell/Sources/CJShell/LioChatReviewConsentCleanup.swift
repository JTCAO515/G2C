import CJCleanupClient
import CJLioUser

/// Removes an account's chat review choice (#2790) together with its other message files. The server's record goes
/// with the account's message scope on the server side.
@MainActor public enum LioChatReviewConsentCleanup {
    public static func erase(in capturedTripDirectory: DeviceCleanupDirectory) throws {
        let consent = try capturedTripDirectory.child(LioChatReviewConsentStore.directoryName)
        try consent.removeOwnedFile(named: LioChatReviewConsentStore.fileName)
        try consent.removeEmptyChild()
    }
}
