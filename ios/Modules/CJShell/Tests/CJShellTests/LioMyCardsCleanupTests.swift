import CJCleanupClient
import CJMessageClient
import CJTripClient
import Darwin
import Foundation
import Testing
@testable import CJLioUser
@testable import CJShell

@MainActor struct LioMyCardsCleanupTests {
    @Test func erasesOnlyTheSelectedAccountsMyCards() throws {
        let root = try temporaryRoot()
        defer { try? FileManager.default.removeItem(at: root) }
        let selected = try seedAccount("selected", at: root, bytes: Data([1]))
        let adjacent = try seedAccount("adjacent", at: root, bytes: Data([2]))
        let tripRoot = root.appendingPathComponent("trip-journal", isDirectory: true)
        try FileManager.default.createDirectory(at: tripRoot, withIntermediateDirectories: false,
                                                attributes: [.posixPermissions: 0o700])
        try TripPendingStore.requireEmptyNamespace(directory: tripRoot)
        let scope = try StorageScope(environment: UUID().uuidString, account: UUID().uuidString)
        try EncryptedFileStorage(directory: selected, keys: NoKeys()).clearLocalSnapshot(scope: scope)
        let account = try DeviceCleanupDirectory(existingPrivateDirectory: selected)
        try LioMyCardsCleanup.erase(in: account)
        try account.requireEmpty()
        try TripPendingStore.requireEmptyNamespace(directory: tripRoot)
        try LioMyCardsCleanup.erase(in: account)
        #expect(try Data(contentsOf: cardsFile(in: adjacent)) == Data([2]))
    }

    @Test func accountCleanupErasesSavedStoreWalletAndLeavesOtherAccountsIntact() throws {
        let root = try temporaryRoot()
        defer { try? FileManager.default.removeItem(at: root) }
        let selected = try accountDirectory("selected", at: root)
        let adjacent = try accountDirectory("adjacent", at: root)

        let selectedStore = LioMyCardsStore(
            directory: LioMyCardsStore.storageDirectory(inMessageDirectory: selected),
            isCurrent: { true }
        )
        let adjacentStore = LioMyCardsStore(
            directory: LioMyCardsStore.storageDirectory(inMessageDirectory: adjacent),
            isCurrent: { true }
        )
        let phrase = try #require(LioMyPhraseCard(chinese: "不要辣", english: "No spice"))
        try selectedStore.upsertPhrase(phrase)
        try adjacentStore.upsertPhrase(phrase)

        // Plan A: before account_cleanup/session_invalid, the per-account file stays recoverable.
        #expect(try selectedStore.load(requiresReadableArchive: true).phrases == [phrase])

        let captured = try DeviceCleanupDirectory(existingPrivateDirectory: selected)
        try LioMyCardsCleanup.erase(in: captured)
        try captured.requireEmpty()

        #expect(try selectedStore.load().isEmpty)
        #expect(try adjacentStore.load().phrases == [phrase])
    }

    @Test func unknownRecordsKeepCleanupIncompleteAndArePreserved() throws {
        let root = try temporaryRoot()
        defer { try? FileManager.default.removeItem(at: root) }
        let selected = try seedAccount("selected", at: root, bytes: Data([1]))
        let known = cardsFile(in: selected)
        let unknown = known.deletingLastPathComponent().appendingPathComponent("unknown")
        try Data([3]).write(to: unknown)
        let account = try DeviceCleanupDirectory(existingPrivateDirectory: selected)
        #expect(throws: CleanupFailure.unavailable) { try LioMyCardsCleanup.erase(in: account) }
        #expect(!FileManager.default.fileExists(atPath: known.path))
        #expect(try Data(contentsOf: unknown) == Data([3]))
    }

    @Test func coexistsWithReturnHotelAndShowCardDetailsCleanup() throws {
        let root = try temporaryRoot()
        defer { try? FileManager.default.removeItem(at: root) }
        let selected = try seedAccount("selected", at: root, bytes: Data([1]))
        let hotelFile = LioReturnHotelStore.storageDirectory(inMessageDirectory: selected)
            .appendingPathComponent(LioReturnHotelStore.fileName)
        let detailsFile = LioShowCardDetailsStore.storageDirectory(inMessageDirectory: selected)
            .appendingPathComponent(LioShowCardDetailsStore.fileName)
        for file in [hotelFile, detailsFile] {
            try FileManager.default.createDirectory(at: file.deletingLastPathComponent(), withIntermediateDirectories: false,
                                                    attributes: [.posixPermissions: 0o700])
            try Data([9]).write(to: file)
        }
        let account = try DeviceCleanupDirectory(existingPrivateDirectory: selected)
        try LioReturnHotelCleanup.erase(in: account)
        try LioShowCardDetailsCleanup.erase(in: account)
        #expect(throws: CleanupFailure.unavailable) { try account.requireEmpty() }
        try LioMyCardsCleanup.erase(in: account)
        try account.requireEmpty()
    }

    private final class NoKeys: MessageEncryptionKeyProvider {
        func existing(for scope: StorageScope, expectedID: UUID?) throws -> MessageStorageKey? {
            Issue.record("Local cleanup requested a key")
            return nil
        }
    }

    private func temporaryRoot() throws -> URL {
        let physical = try #require(realpath(FileManager.default.temporaryDirectory.path, nil))
        defer { free(physical) }
        let root = URL(fileURLWithPath: String(cString: physical))
            .appendingPathComponent("my-cards-cleanup-" + UUID().uuidString, isDirectory: true)
        try FileManager.default.createDirectory(at: root, withIntermediateDirectories: false,
                                                attributes: [.posixPermissions: 0o700])
        return root
    }

    private func accountDirectory(_ name: String, at root: URL) throws -> URL {
        let account = root.appendingPathComponent(name, isDirectory: true)
        try FileManager.default.createDirectory(at: account, withIntermediateDirectories: false,
                                                attributes: [.posixPermissions: 0o700])
        return account
    }

    private func seedAccount(_ name: String, at root: URL, bytes: Data) throws -> URL {
        let account = try accountDirectory(name, at: root)
        let file = cardsFile(in: account)
        try FileManager.default.createDirectory(at: file.deletingLastPathComponent(), withIntermediateDirectories: false,
                                                attributes: [.posixPermissions: 0o700])
        try bytes.write(to: file)
        return account
    }

    private func cardsFile(in account: URL) -> URL {
        LioMyCardsStore.storageDirectory(inMessageDirectory: account)
            .appendingPathComponent(LioMyCardsStore.fileName)
    }
}
