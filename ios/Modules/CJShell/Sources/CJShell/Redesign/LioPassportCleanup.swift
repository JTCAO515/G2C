import CJCleanupClient
import CJLioUser

/// Account deletion already captures the account folder and fences its retired writers.
@MainActor public enum LioPassportCleanup {
    public static func erase(in account: DeviceCleanupDirectory) throws {
        let passport = try account.child(LioPassportStamps.directoryName)
        try passport.removeOwnedFile(named: LioPassportStamps.fileName)
        try passport.removeEmptyChild()
    }
}
