import CJCleanupClient
import CJLioUser

/// Removes the trip home's profile and ticks, the trip canvas (#1995) with the copies kept of a damaged canvas file, and
/// the record the one-time autosave notice (#1994, since removed) left on older installs, all in the same folder, for an
/// account together with its other message files.
@MainActor public enum LioTripHomeCleanup {
    public static func erase(in capturedTripDirectory: DeviceCleanupDirectory) throws {
        let tripHome = try capturedTripDirectory.child(LioTripHomeStore.directoryName)
        try tripHome.removeOwnedFile(named: LioTripHomeStore.fileName)
        try tripHome.removeOwnedFile(named: LioTripCanvasStore.fileName)
        for name in LioTripCanvasStore.damagedCopyNames { try tripHome.removeOwnedFile(named: name) }   // copies of a damaged canvas file
        try tripHome.removeOwnedFile(named: "autosave-notice.json")   // the removed autosave notice's record
        try tripHome.removeEmptyChild()
        LioTripHomeStore.invalidateMemoryCache()
    }
}
