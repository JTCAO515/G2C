import CJCleanupClient
import CJLioUser

/// Removes the local My Cards wallet (`LioMyCardsStore`) for an account on sign-out, account deletion, or invalid session.
@MainActor public enum LioMyCardsCleanup {
    public static func erase(in capturedTripDirectory: DeviceCleanupDirectory) throws {
        let cards = try capturedTripDirectory.child(LioMyCardsStore.directoryName)
        try cards.removeOwnedFile(named: LioMyCardsStore.fileName)
        try cards.removeEmptyChild()
    }

    /// Explicit sign-out cleanup helper: erases only the selected account's My Cards wallet.
    public static func clearOnSignOut(in capturedTripDirectory: DeviceCleanupDirectory) throws {
        try erase(in: capturedTripDirectory)
    }
}
