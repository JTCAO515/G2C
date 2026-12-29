import CJCleanupClient
import Darwin
import Foundation
import Testing
@testable import CJLioUser
@testable import CJShell

/// Verifies `LioLivingCleanup` erases per-account `living-os/living-os.json` on account deletion /
/// invalid session without touching adjacent accounts, and leaves `DeviceCleanupDirectory.requireEmpty()` clean.
@MainActor struct LioLivingCleanupTests {
    @Test func eraseRemovesAccountLivingFileAndLeavesAdjacentAccountIntact() throws {
        let root = try temporaryRoot()
        defer { try? FileManager.default.removeItem(at: root) }
        let selected = try accountDirectory("selected", at: root)
        let adjacent = try accountDirectory("adjacent", at: root)

        let entry = try #require(LioLivingDay(iso: "2026-04-01"))
        let expiry = try #require(LioLivingDay(iso: "2027-04-01"))
        for dir in [selected, adjacent] {
            let store = LioLivingStore(directory: LioAccountFolders.living(inMessageDirectory: dir))
            store.selectCity(.dali)
            store.updatePermit(type: .zWork, expiryDay: expiry)
            #expect(store.addStayInterval(entryDay: entry, exitDay: nil))
        }

        let suite = "lio.living.cleanup.\(UUID().uuidString)"
        let defaults = try #require(UserDefaults(suiteName: suite))
        defer { defaults.removePersistentDomain(forName: suite) }
        defaults.set(Data("{}".utf8), forKey: LioLivingStore.defaultsKey)

        let captured = try DeviceCleanupDirectory(existingPrivateDirectory: selected)
        #expect(throws: CleanupFailure.unavailable) { try captured.requireEmpty() }
        try LioLivingCleanup.erase(in: captured, defaults: defaults)
        try captured.requireEmpty()
        #expect(defaults.object(forKey: LioLivingStore.defaultsKey) == nil)

        // Idempotent re-erase on empty folder succeeds cleanly.
        try LioLivingCleanup.erase(in: captured, defaults: defaults)

        // Adjacent account stays intact.
        let adjacentStore = LioLivingStore(directory: LioAccountFolders.living(inMessageDirectory: adjacent))
        adjacentStore.reload()
        #expect(adjacentStore.state.selectedCity == .dali)
        #expect(adjacentStore.state.permitExpiryDay == expiry)
        #expect(adjacentStore.state.stayIntervals.count == 1)
    }

    @Test func strayFileInLivingDirectoryKeepsCleanupIncomplete() throws {
        let root = try temporaryRoot()
        defer { try? FileManager.default.removeItem(at: root) }
        let selected = try accountDirectory("selected", at: root)
        let livingDir = LioAccountFolders.living(inMessageDirectory: selected)
        try FileManager.default.createDirectory(at: livingDir, withIntermediateDirectories: true,
                                                attributes: [.posixPermissions: 0o700])
        try Data([1]).write(to: livingDir.appendingPathComponent("stray.bin"))

        let captured = try DeviceCleanupDirectory(existingPrivateDirectory: selected)
        #expect(throws: CleanupFailure.unavailable) { try LioLivingCleanup.erase(in: captured) }
    }

    private func temporaryRoot() throws -> URL {
        let physical = try #require(realpath(FileManager.default.temporaryDirectory.path, nil))
        defer { free(physical) }
        let root = URL(fileURLWithPath: String(cString: physical))
            .appendingPathComponent("living-acct-cleanup-" + UUID().uuidString, isDirectory: true)
        try FileManager.default.createDirectory(at: root, withIntermediateDirectories: false,
                                                attributes: [.posixPermissions: 0o700])
        return root
    }

    private func accountDirectory(_ name: String, at root: URL) throws -> URL {
        let url = root.appendingPathComponent(name, isDirectory: true)
        try FileManager.default.createDirectory(at: url, withIntermediateDirectories: false,
                                                attributes: [.posixPermissions: 0o700])
        return url
    }
}
