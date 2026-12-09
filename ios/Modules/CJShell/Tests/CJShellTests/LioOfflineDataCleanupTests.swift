import CJCleanupClient
import Darwin
import Foundation
import Testing
@testable import CJLioUser
@testable import CJShell

/// #2854 (A-10, PR2): what the offline view shows lives in the account's message folder. Account deletion removes all
/// of it, the hotel's phone included, and the cleanup's own read-back (the folder must be empty) proves it.
@MainActor struct LioOfflineDataCleanupTests {
    @Test func accountDeletionRemovesEverythingTheOfflineViewShowsAndReadsBackEmpty() throws {
        let root = try temporaryRoot()
        defer { try? FileManager.default.removeItem(at: root) }
        let selected = try account("selected", at: root), other = try account("other", at: root)
        for directory in [selected, other] {
            try LioOfflineFixture.seed(messageDirectory: directory)
            var details = LioShowCardDetails(); details.bookingName = "SYNTHETIC OFFLINE"
            try LioShowCardDetailsStore(directory: LioShowCardDetailsStore.storageDirectory(inMessageDirectory: directory),
                                        isCurrent: { true }).save(details)
        }
        let before = LioOfflineAccount(messageDirectory: selected, accountID: "selected", isCurrent: { true })
        #expect(try before.hotelStore.load()?.phone == "010 6512 8899")
        #expect(try before.detailsStore.load().bookingName == "SYNTHETIC OFFLINE")
        #expect(!before.roadbooks(language: .english).isEmpty)

        // The account-deletion steps for these files, in the order the cleanup runs them.
        let captured = try DeviceCleanupDirectory(existingPrivateDirectory: selected)
        try LioSavedPlansCleanup.erase(in: captured)
        try LioReturnHotelCleanup.erase(in: captured)
        try LioShowCardDetailsCleanup.erase(in: captured)
        try LioRoadbookCleanup.erase(in: captured)
        try captured.requireEmpty()

        let after = LioOfflineAccount(messageDirectory: selected, accountID: "selected", isCurrent: { true })
        #expect(try after.hotelStore.load() == nil, "the phone is gone with the hotel")
        #expect(try after.detailsStore.load() == LioShowCardDetails(), "nothing remembered")
        #expect(after.roadbooks(language: .english).isEmpty)
        // Another account on the phone keeps its own.
        let kept = LioOfflineAccount(messageDirectory: other, accountID: "other", isCurrent: { true })
        #expect(try kept.hotelStore.load()?.phone == "010 6512 8899")
        #expect(try kept.detailsStore.load().bookingName == "SYNTHETIC OFFLINE")
    }

    @Test func aPhoneLeftBehindKeepsTheReadBackFromPassing() throws {
        let root = try temporaryRoot()
        defer { try? FileManager.default.removeItem(at: root) }
        let selected = try account("selected", at: root)
        try LioOfflineFixture.seed(messageDirectory: selected)
        let captured = try DeviceCleanupDirectory(existingPrivateDirectory: selected)
        // Every step but the hotel's: only the hotel (with its phone) is left, and the read-back must not pass.
        try LioSavedPlansCleanup.erase(in: captured)
        try LioShowCardDetailsCleanup.erase(in: captured)
        try LioRoadbookCleanup.erase(in: captured)
        let left = try FileManager.default.contentsOfDirectory(atPath: selected.path)
        #expect(left == [LioReturnHotelStore.directoryName])
        #expect(throws: CleanupFailure.unavailable) { try captured.requireEmpty() }
        try LioReturnHotelCleanup.erase(in: captured)
        try captured.requireEmpty()
    }

    private func temporaryRoot() throws -> URL {
        let physical = try #require(realpath(FileManager.default.temporaryDirectory.path, nil))
        defer { free(physical) }
        let root = URL(fileURLWithPath: String(cString: physical))
            .appendingPathComponent("offline-cleanup-" + UUID().uuidString, isDirectory: true)
        try FileManager.default.createDirectory(at: root, withIntermediateDirectories: false,
                                               attributes: [.posixPermissions: 0o700])
        return root
    }

    private func account(_ name: String, at root: URL) throws -> URL {
        let url = root.appendingPathComponent(name, isDirectory: true)
        try FileManager.default.createDirectory(at: url, withIntermediateDirectories: false, attributes: [.posixPermissions: 0o700])
        return url
    }
}
