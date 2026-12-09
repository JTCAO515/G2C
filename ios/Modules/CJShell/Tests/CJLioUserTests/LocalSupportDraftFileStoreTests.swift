import CryptoKit
import Foundation
import Testing
@testable import CJLioUser

/// #2906: the help draft no longer sits in the Keychain as plaintext, so nothing readable outlives App removal.
@MainActor struct LocalSupportDraftFileStoreTests {
    @Test func theDraftRoundTripsWithoutPlaintextOnDiskAndClearRemovesFileAndKey() throws {
        let fixture = Fixture()
        defer { fixture.removeDirectory() }
        let store = fixture.store()

        #expect(try store.load() == nil)
        try store.save("Synthetic help sentence")
        #expect(try store.load() == "Synthetic help sentence")
        #expect(try Data(contentsOf: fixture.file).range(of: Data("Synthetic help".utf8)) == nil)
        try store.save("Second synthetic sentence")
        #expect(try store.load() == "Second synthetic sentence")
        #expect(fixture.created == 1)

        try store.clear()
        try store.requireAbsent()
        #expect(fixture.key == nil)
        #expect(!FileManager.default.fileExists(atPath: fixture.file.path))
        #expect(try store.load() == nil)
    }

    @Test func afterAppRemovalTheLeftoverKeyRevealsNothingAndIsReplaced() throws {
        let fixture = Fixture()
        defer { fixture.removeDirectory() }
        let store = fixture.store()
        try store.save("Synthetic help sentence")
        let oldBytes = try Data(contentsOf: fixture.file)

        fixture.removeDirectory()          // the App's container goes with the App; the Keychain key stays
        #expect(fixture.key != nil)
        #expect(try store.load() == nil)

        try store.save("New installation")
        #expect(fixture.created == 2)
        try oldBytes.write(to: fixture.file)
        #expect(throws: (any Error).self) { try store.load() }
    }

    @Test func thePlaintextItemFromBeforeIsMigratedOnFirstLoadEncryptedThenRemoved() throws {
        let fixture = Fixture()
        defer { fixture.removeDirectory() }
        fixture.legacy = "Written before the update"
        let store = fixture.store()
        #expect(try store.load() == "Written before the update")
        #expect(fixture.legacy == nil)
        #expect(try Data(contentsOf: fixture.file).range(of: Data("before the update".utf8)) == nil)
        #expect(try store.load() == "Written before the update")
    }

    @Test func aSaveMigratesFirstThenWritesTheNewText() throws {
        let fixture = Fixture()
        defer { fixture.removeDirectory() }
        fixture.legacy = "Written before the update"
        try fixture.store().save("Typed after the update")
        #expect(fixture.legacy == nil)
        #expect(try fixture.store().load() == "Typed after the update")
    }

    @Test func aStopBetweenWritingAndRemovingIsFinishedOnTheNextUse() throws {
        let fixture = Fixture()
        defer { fixture.removeDirectory() }
        fixture.legacy = "Written before the update"
        fixture.failsLegacyRemoval = true
        #expect(throws: LocalSupportDraftFailure.unavailable) { try fixture.store().load() }
        #expect(FileManager.default.fileExists(atPath: fixture.file.path))
        #expect(fixture.legacy != nil)
        fixture.failsLegacyRemoval = false
        #expect(try fixture.store().load() == "Written before the update")
        #expect(fixture.legacy == nil)
    }

    @Test func aDraftWrittenInAnOlderBuildAfterTheUpdateIsNotLost() throws {
        let fixture = Fixture()
        defer { fixture.removeDirectory() }
        try fixture.store().save("Written in this build")
        fixture.legacy = "Written later in an older build"
        #expect(try fixture.store().load() == "Written later in an older build")
        #expect(fixture.legacy == nil)
    }

    @Test func theLongestDraftAnOlderBuildCouldStoreStillMigrates() throws {
        let fixture = Fixture()
        defer { fixture.removeDirectory() }
        let family = String(repeating: "👨‍👩‍👧‍👦", count: LocalSupportDraft.limit)
        #expect(family.count == LocalSupportDraft.limit)
        fixture.legacy = family
        #expect(try fixture.store().load() == family)
        #expect(fixture.legacy == nil)
    }

    @Test func requireAbsentChecksThePlaintextItemWithoutReadingIt() throws {
        let fixture = Fixture()
        defer { fixture.removeDirectory() }
        fixture.legacy = "Written before the update"
        fixture.failsLegacyRead = true
        #expect(throws: LocalSupportDraftFailure.unavailable) { try fixture.store().requireAbsent() }
    }

    @Test func anUnreadablePlaintextItemIsNeitherMigratedNorRemoved() throws {
        let fixture = Fixture()
        defer { fixture.removeDirectory() }
        fixture.legacy = "x"
        fixture.failsLegacyRead = true
        #expect(throws: LocalSupportDraftFailure.invalidRecord) { try fixture.store().load() }
        #expect(fixture.legacy != nil)
        #expect(!FileManager.default.fileExists(atPath: fixture.file.path))
    }

    @Test func clearingRemovesThePlaintextItemWithoutMigratingIt() throws {
        let fixture = Fixture()
        defer { fixture.removeDirectory() }
        fixture.legacy = "Written before the update"
        try fixture.store().clear()
        #expect(fixture.legacy == nil)
        #expect(!FileManager.default.fileExists(atPath: fixture.file.path))
        #expect(fixture.key == nil)
    }

    @Test func requireAbsentFailsWhileAnyOfFileKeyOrPlaintextItemRemains() throws {
        let fixture = Fixture()
        defer { fixture.removeDirectory() }
        let store = fixture.store()
        try store.requireAbsent()

        fixture.legacy = "Written before the update"
        #expect(throws: LocalSupportDraftFailure.unavailable) { try store.requireAbsent() }
        fixture.legacy = nil

        try store.save("Synthetic help sentence")
        #expect(throws: LocalSupportDraftFailure.unavailable) { try store.requireAbsent() }
        try FileManager.default.removeItem(at: fixture.file)
        #expect(throws: LocalSupportDraftFailure.unavailable) { try store.requireAbsent() }
    }

    @Test func aFailedKeyRemovalStillRemovesTheFileAndThePlaintextItem() throws {
        let fixture = Fixture()
        defer { fixture.removeDirectory() }
        let store = fixture.store()
        try store.save("Synthetic help sentence")
        fixture.legacy = "Written before the update"
        fixture.failsKeyRemoval = true
        #expect(throws: LocalSupportDraftFailure.unavailable) { try store.clear() }
        #expect(!FileManager.default.fileExists(atPath: fixture.file.path))
        #expect(fixture.legacy == nil)

        fixture.failsKeyRemoval = false
        try store.clear()
        try store.requireAbsent()
    }

    @Test func aDraftCannotBeOpenedUnderAnotherScope() throws {
        let fixture = Fixture()
        defer { fixture.removeDirectory() }
        try fixture.store().save("Synthetic help sentence")
        #expect(throws: (any Error).self) { try fixture.store(scope: "guest").load() }
    }

    @Test func theLargestDraftTheEditorAllowsFitsTheFileLimit() throws {
        let fixture = Fixture()
        defer { fixture.removeDirectory() }
        // Control characters are escaped six-fold in JSON: the worst case for the editor's byte limit.
        let longest = String(repeating: "\u{1}", count: 400) + String(repeating: "👨‍👩‍👧‍👦", count: 600)
        #expect(longest.count == LocalSupportDraft.limit && longest.utf8.count <= LocalSupportDraft.byteLimit)
        try fixture.store().save(longest)
        #expect(try fixture.store().load() == longest)
    }

    @MainActor private final class Fixture {
        let directory = FileManager.default.temporaryDirectory.appending(path: UUID().uuidString, directoryHint: .isDirectory)
        var key: SymmetricKey?
        var created = 0
        var failsKeyRemoval = false
        var legacy: String?
        var failsLegacyRemoval = false
        var failsLegacyRead = false
        var file: URL { directory.appending(path: "draft.aesgcm") }

        func store(scope: String = "account.selected") -> LocalSupportDraftFileStore {
            LocalSupportDraftFileStore(directory: directory, scope: Data(scope.utf8), keys: .init(
                read: { self.key },
                create: {
                    let value = SymmetricKey(size: .bits256)
                    self.key = value
                    self.created += 1
                    return value
                },
                remove: {
                    guard !self.failsKeyRemoval else { throw LocalSupportDraftFailure.unavailable }
                    self.key = nil
                }
            ), legacy: .init(read: {
                guard !self.failsLegacyRead else { throw LocalSupportDraftFailure.invalidRecord }
                return self.legacy
            }, isPresent: { self.legacy != nil }, remove: {
                guard !self.failsLegacyRemoval else { throw LocalSupportDraftFailure.unavailable }
                self.legacy = nil
            }))
        }

        func removeDirectory() {
            if FileManager.default.fileExists(atPath: directory.path) {
                do { try FileManager.default.removeItem(at: directory) }
                catch { Issue.record("Could not remove the test directory.") }
            }
        }
    }
}
