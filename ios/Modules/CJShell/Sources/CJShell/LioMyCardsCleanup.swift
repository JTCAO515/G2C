import CJCleanupClient
import CJLioUser

/// Removes the local My Cards wallet (`LioMyCardsStore`) for an account on account deletion (`account_cleanup`)
/// or invalid session (`session_invalid`). On sign-out (Plan A), in-memory state and transient UI are cleared while
/// the per-account file stays isolated on disk so the same account can recover it on the next sign-in.
@MainActor public enum LioMyCardsCleanup {
    public static func erase(in capturedTripDirectory: DeviceCleanupDirectory) throws {
        let cards = try capturedTripDirectory.child(LioMyCardsStore.directoryName)
        try cards.removeOwnedFile(named: LioMyCardsStore.fileName)
        try cards.removeEmptyChild()
    }
}
