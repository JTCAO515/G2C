import CJCleanupClient
import CJLioUser
import Foundation
import Testing
@testable import CJShell

@MainActor struct LioPassportCleanupTests {
    @Test func accountDeletionRemovesOnlyTheSelectedPassportEvenWhenTheArchiveIsUnreadable() throws {
        let root = FileManager.default.temporaryDirectory.resolvingSymlinksInPath()
            .appendingPathComponent(UUID().uuidString, isDirectory: true)
        let selected = root.appendingPathComponent("selected", isDirectory: true)
        let adjacent = root.appendingPathComponent("adjacent", isDirectory: true)
        defer { try? FileManager.default.removeItem(at: root) }
        for folder in [selected, adjacent] {
            try FileManager.default.createDirectory(at: folder, withIntermediateDirectories: true,
                                                    attributes: [.posixPermissions: 0o700])
        }
        let selectedStore = LioPassportStamps(messageDirectory: selected, isCurrent: { true })
        let adjacentStore = LioPassportStamps(messageDirectory: adjacent, isCurrent: { true })
        try selectedStore.markArrived(placeKey: "first", city: "beijing")
        try adjacentStore.markArrived(placeKey: "park", city: "shanghai")
        let passport = selected.appendingPathComponent(LioPassportStamps.directoryName, isDirectory: true)
        try Data("unreadable".utf8).write(to: passport.appendingPathComponent(LioPassportStamps.fileName))
        let account = try DeviceCleanupDirectory(existingPrivateDirectory: selected)

        try LioPassportCleanup.erase(in: account)
        try account.requireEmpty()
        try LioPassportCleanup.erase(in: account)
        #expect(!FileManager.default.fileExists(atPath: passport.path))
        #expect(try adjacentStore.isArrived(placeKey: "park", city: "shanghai"))
    }
}
