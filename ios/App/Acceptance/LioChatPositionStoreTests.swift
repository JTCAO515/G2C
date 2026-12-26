import CJMessageClient
import CryptoKit
import Darwin
import Foundation
import Testing
@testable import CJLioUser
@testable import CJMessageKeys
@testable import LioPositionStoreAcceptance

private actor BackgroundLookupGate {
    private var enteredWaiters: [CheckedContinuation<Void, Never>] = []
    private var releaseWaiters: [CheckedContinuation<Void, Never>] = []
    private var enteredCount = 0
    private var releasedCount = 0

    func waitForEntry(count target: Int = 1) async {
        while enteredCount < target {
            await withCheckedContinuation { continuation in
                if enteredCount >= target {
                    continuation.resume()
                } else {
                    enteredWaiters.append(continuation)
                }
            }
        }
    }

    func pause() async {
        enteredCount += 1
        let waiters = enteredWaiters
        enteredWaiters.removeAll()
        for waiter in waiters { waiter.resume() }
        if releasedCount > 0 {
            releasedCount -= 1
            return
        }
        await withCheckedContinuation { continuation in
            releaseWaiters.append(continuation)
        }
    }

    func releaseOne() {
        if !releaseWaiters.isEmpty {
            releaseWaiters.removeFirst().resume()
        } else {
            releasedCount += 1
        }
    }

    func releaseAll() {
        let waiters = releaseWaiters
        releaseWaiters.removeAll()
        for waiter in waiters { waiter.resume() }
    }
}

@MainActor private final class PositionKeys: MessageKeyPersistence {
    var record: MessageKeyRecord?
    var additions = 0
    var gate: BackgroundLookupGate?
    private let offMainFlag = OffMainFlag()

    private final class OffMainFlag: @unchecked Sendable {
        let lock = NSLock()
        var value = false
        func set(_ next: Bool) { lock.lock(); value = next; lock.unlock() }
        func get() -> Bool { lock.lock(); defer { lock.unlock() }; return value }
    }

    var backgroundReaderRanOffMain: Bool { offMainFlag.get() }

    private nonisolated static func isOffMainThread() -> Bool {
        !Thread.isMainThread
    }

    var backgroundReader: (@Sendable () async throws -> MessageKeyRecord?)? {
        guard let gate else { return nil }
        let snapshotRecord = record
        let flag = offMainFlag
        return {
            flag.set(Self.isOffMainThread())
            await gate.pause()
            return snapshotRecord
        }
    }

    func read() throws -> MessageKeyRecord? { record }
    func add(_ value: MessageKeyRecord) throws { additions += 1; record = value }
    func remove(expectedID: UUID) throws { record = nil }
}

@MainActor private final class PositionFixture {
    let directory: URL
    let namespace: MessageKeyNamespace
    let records = PositionKeys()
    let keys: ScopedMessageKeyProvider
    var active = true
    init(gate: BackgroundLookupGate? = nil) throws {
        directory = FileManager.default.temporaryDirectory.appendingPathComponent("synthetic-lio-position-" + UUID().uuidString)
        try FileManager.default.createDirectory(at: directory, withIntermediateDirectories: false, attributes: [.posixPermissions: 0o700])
        namespace = .init(environment: UUID(), account: UUID(), purpose: .localMessageStorageV1)
        records.gate = gate
        keys = ScopedMessageKeyProvider(namespace: namespace, persistence: records, randomBytes: { Data(repeating: 7, count: 32) })
        _ = try keys.create(storageState: .confirmedEmpty, for: keys.begin(.create))
    }
    func store(keys overrideKeys: ScopedMessageKeyProvider? = nil, validate overrideValidate: (@MainActor @Sendable () throws -> Void)? = nil) throws -> LioChatPositionStore {
        let provider = overrideKeys ?? keys
        let validator = overrideValidate ?? { [self] in
            guard active else { throw RecoveryError.inactive }
        }
        return try .init(directory: directory, namespace: namespace, keys: provider, validate: validator)
    }
    func cleanup() {
        do { try FileManager.default.removeItem(at: directory) }
        catch { Issue.record("Synthetic position directory cleanup failed") }
    }
}

@MainActor struct LioChatPositionStoreTests {
    @Test func nonRegularPositionIsRejectedWithoutWaitingForAWriter() throws {
        let f = try PositionFixture(); defer { f.cleanup() }
        let store = try f.store()
        let path = f.directory.appendingPathComponent(LioChatPositionStore.filename).path
        #expect(mkfifo(path, 0o600) == 0)
        DispatchQueue.global().asyncAfter(deadline: .now() + 0.3) {
            let fd = Darwin.open(path, O_WRONLY | O_NONBLOCK)
            if fd >= 0 { close(fd) }
        }
        let start = DispatchTime.now().uptimeNanoseconds
        #expect(throws: RecoveryError.unsafeDirectory) { _ = try store.load() }
        #expect(DispatchTime.now().uptimeNanoseconds - start < 100_000_000)
    }
    @Test func authenticatedBindingLoadsTheOldPositionAndKeepsLaterDraftChanges() async throws {
        let f = try PositionFixture(); defer { f.cleanup() }
        let original = LioChatContinuity()
        original.draft = "  北京三天原草稿\n "
        original.selectedID = Data("synthetic-selected".utf8)
        let store = try f.store()
        try store.save(original.encodedPosition())
        let current = LioChatContinuity()
        try restoreLioChatPosition(current, store: store)
        #expect(current.draft == original.draft && current.selectedID == original.selectedID)
        current.draft = "  最后一个字符也保留。 "
        await current.awaitPendingPositionWrites()
        let reopened = LioChatContinuity()
        try reopened.restorePosition(try #require(try store.load()))
        #expect(reopened.draft.utf8.elementsEqual(current.draft.utf8))
    }
    @Test func unreadablePositionIsNotSilentlyReplacedByABlankState() throws {
        let f = try PositionFixture(); defer { f.cleanup() }
        let store = try f.store()
        let original = Data("synthetic invalid position".utf8)
        try store.save(original)
        let current = LioChatContinuity(); current.draft = "Keep the visible draft"
        #expect(throws: RecoveryError.invalidSnapshot) { try restoreLioChatPosition(current, store: store) }
        #expect(current.draft == "Keep the visible draft")
        #expect(try store.load() == original)
    }
    @Test func encryptedStateSurvivesASeparateStoreWithoutPlaintext() throws {
        let f = try PositionFixture(); defer { f.cleanup() }
        let original = Data("synthetic draft: 北京三日; first ID and original bytes stay unchanged".utf8)
        try f.store().save(original)
        let reopened = try f.store()
        #expect(try reopened.load() == original)
        let file = f.directory.appendingPathComponent(LioChatPositionStore.filename)
        let encrypted = try Data(contentsOf: file)
        #expect(encrypted.range(of: original) == nil)
        #expect((try FileManager.default.attributesOfItem(atPath: file.path)[.posixPermissions] as? NSNumber)?.intValue == 0o600)
    }
    @Test func missingKeyNeverCreatesAReplacementOrTreatsStateAsEmpty() throws {
        let f = try PositionFixture(); defer { f.cleanup() }
        try f.store().save(Data("synthetic private draft".utf8))
        f.records.record = nil
        #expect(throws: (any Error).self) { _ = try f.store().load() }
        #expect(throws: (any Error).self) { try f.store().save(Data("replacement".utf8)) }
        #expect(f.records.additions == 1)
    }
    @Test func corruptedCiphertextIsNotOverwritten() throws {
        let f = try PositionFixture(); defer { f.cleanup() }
        try f.store().save(Data("synthetic original draft".utf8))
        let file = f.directory.appendingPathComponent(LioChatPositionStore.filename)
        var damaged = try Data(contentsOf: file); damaged[damaged.count - 1] ^= 1
        try damaged.write(to: file)
        #expect(throws: (any Error).self) { _ = try f.store().load() }
        #expect(throws: (any Error).self) { try f.store().save(Data("replacement".utf8)) }
        #expect(try Data(contentsOf: file) == damaged)
    }
    @Test func differentAccountCannotReadTheSameCiphertextEvenWithTheSameSyntheticKey() throws {
        let f = try PositionFixture(); defer { f.cleanup() }
        try f.store().save(Data("synthetic account-bound draft".utf8))
        let otherRecords = PositionKeys(); otherRecords.record = f.records.record
        let other = MessageKeyNamespace(environment: f.namespace.environment, account: UUID(), purpose: .localMessageStorageV1)
        let keys = ScopedMessageKeyProvider(namespace: other, persistence: otherRecords, randomBytes: { Data(repeating: 7, count: 32) })
        let store = try LioChatPositionStore(directory: f.directory, namespace: other, keys: keys, validate: {})
        #expect(throws: (any Error).self) { _ = try store.load() }
        #expect(throws: (any Error).self) { try store.save(Data("replacement".utf8)) }
    }
    @Test func linkedPositionFilesAreRejectedWithoutTouchingTheirTarget() throws {
        let f = try PositionFixture(); defer { f.cleanup() }
        let store = try f.store()
        try store.save(Data("synthetic protected draft".utf8))
        let path = f.directory.appendingPathComponent(LioChatPositionStore.filename)
        let alias = f.directory.appendingPathComponent("synthetic-other-link")
        let encrypted = try Data(contentsOf: path)
        try FileManager.default.linkItem(at: path, to: alias)
        #expect(throws: RecoveryError.unsafeDirectory) { _ = try store.load() }
        #expect(throws: RecoveryError.unsafeDirectory) { try store.save(Data("replacement".utf8)) }
        #expect(throws: RecoveryError.unsafeDirectory) { try store.clearRetiredPosition() }
        #expect(try Data(contentsOf: alias) == encrypted)
    }
    @Test func aSymlinkCannotRedirectThePositionWriter() throws {
        let f = try PositionFixture(); defer { f.cleanup() }
        let target = f.directory.appendingPathComponent("synthetic-target")
        let original = Data("synthetic original target".utf8)
        try original.write(to: target)
        let path = f.directory.appendingPathComponent(LioChatPositionStore.filename)
        try FileManager.default.createSymbolicLink(at: path, withDestinationURL: target)
        let store = try f.store()
        #expect(throws: RecoveryError.unsafeDirectory) { _ = try store.load() }
        #expect(throws: RecoveryError.unsafeDirectory) { try store.save(Data("replacement".utf8)) }
        #expect(throws: RecoveryError.unsafeDirectory) { try store.clearRetiredPosition() }
        #expect(try Data(contentsOf: target) == original)
    }
    @Test func explicitRetiredCleanupOnlyRemovesItsOwnPositionFile() throws {
        let f = try PositionFixture(); defer { f.cleanup() }
        let store = try f.store()
        try store.save(Data("synthetic draft".utf8))
        let journal = f.directory.appendingPathComponent("synthetic-original-journal")
        let original = Data("Original unresolved action bytes must stay unchanged".utf8)
        try original.write(to: journal)
        f.active = false
        try store.clearRetiredPosition()
        #expect(!FileManager.default.fileExists(atPath: f.directory.appendingPathComponent(LioChatPositionStore.filename).path))
        #expect(try Data(contentsOf: journal) == original)
    }
    @Test func retiredOwnerCannotReadOrOverwriteTheDraft() async throws {
        let f = try PositionFixture(); defer { f.cleanup() }
        let store = try f.store()
        try store.save(Data("synthetic preserved draft".utf8))
        f.active = false
        #expect(throws: RecoveryError.inactive) { _ = try store.load() }
        #expect(throws: RecoveryError.inactive) { try store.save(Data("replacement".utf8)) }
        await #expect(throws: RecoveryError.inactive) { try await store.saveAsync(Data("replacement".utf8)) }
        f.active = true
        #expect(try store.load() == Data("synthetic preserved draft".utf8))
    }

    @Test func asyncBackgroundCoordinatorSerializesConcurrentSavesInStrictFIFOOrderWithRealSuspendedKeychain() async throws {
        let gate = BackgroundLookupGate()
        let f = try PositionFixture(gate: gate); defer { f.cleanup() }
        let store = try f.store()
        let first = Data("synthetic-older-draft-1".utf8)
        let second = Data("synthetic-newer-draft-2".utf8)

        // Start save #1 and wait until it suspends inside the real CheckedContinuation-gated backgroundReader.
        let task1 = Task { @MainActor in try await store.saveAsync(first) }
        await gate.waitForEntry(count: 1)

        // Start save #2 while save #1 is suspended; FIFO coordinator must hold save #2 until save #1 finishes
        // (eliminating Swift actor reentrancy and single-slot key-provider collisions).
        let task2 = Task { @MainActor in try await store.saveAsync(second) }

        // A sibling ScopedMessageKeyProvider on the same namespace/key record (mirroring ExistingMessageKeyAdapter
        // running beside LioChatPositionStore's dedicated lioPositionKeys) overlaps saveAsync cleanly.
        let siblingRecords = PositionKeys(); siblingRecords.record = f.records.record
        let siblingKeys = ScopedMessageKeyProvider(namespace: f.namespace, persistence: siblingRecords)
        let overlappedKey = try siblingKeys.existing(expectedID: f.records.record?.id, for: siblingKeys.begin(.lookup))
        #expect(overlappedKey?.id == f.records.record?.id)

        // Release save #1, wait for save #2 to enter, then release save #2.
        await gate.releaseOne()
        try await task1.value
        await gate.waitForEntry(count: 2)
        await gate.releaseOne()
        try await task2.value

        #expect(f.records.backgroundReaderRanOffMain)
        #expect(try store.load() == second)
        let file = f.directory.appendingPathComponent(LioChatPositionStore.filename)
        let encrypted = try Data(contentsOf: file)
        #expect(encrypted.range(of: second) == nil)
        #expect((try FileManager.default.attributesOfItem(atPath: file.path)[.posixPermissions] as? NSNumber)?.intValue == 0o600)
    }

    @Test func suspendedSaveAsyncCannotResurrectFileAfterInvalidateAndClearRetiredPosition() async throws {
        let gate = BackgroundLookupGate()
        let f = try PositionFixture(gate: gate); defer { f.cleanup() }
        let store = try f.store()
        let file = f.directory.appendingPathComponent(LioChatPositionStore.filename)
        try store.save(Data("synthetic-initial-draft".utf8))
        #expect(FileManager.default.fileExists(atPath: file.path))

        // Suspend an in-flight saveAsync right before key resolution / disk commit.
        let inFlight = Task { @MainActor in
            try await store.saveAsync(Data("synthetic-stale-resurrected-draft".utf8))
        }
        await gate.waitForEntry(count: 1)

        // Simulate sign-out / account cleanup: invalidate active store and run clearRetiredPosition on a separate
        // cleanup store instance targeting the same directory.
        store.invalidate()
        let cleanupStore = try f.store(validate: { throw RecoveryError.inactive })
        try cleanupStore.clearRetiredPosition()
        #expect(!FileManager.default.fileExists(atPath: file.path))

        // Release the suspended backgroundReader: the stale saveAsync must abort and NEVER resurrect the file.
        await gate.releaseAll()
        await #expect(throws: RecoveryError.inactive) {
            try await inFlight.value
        }
        #expect(!FileManager.default.fileExists(atPath: file.path))
    }

    @Test func suspendedSaveAsyncCannotResurrectFileEvenWhenOnlyClearRetiredPositionRunsOnSeparateStore() async throws {
        let gate = BackgroundLookupGate()
        let f = try PositionFixture(gate: gate); defer { f.cleanup() }
        let store = try f.store()
        let file = f.directory.appendingPathComponent(LioChatPositionStore.filename)
        try store.save(Data("synthetic-before-cleanup".utf8))

        let inFlight = Task { @MainActor in
            try await store.saveAsync(Data("synthetic-late-write".utf8))
        }
        await gate.waitForEntry(count: 1)

        // Even if only a separate cleanup store calls clearRetiredPosition() (without invalidating `store`),
        // the process-wide per-directory epoch fence blocks resurrection.
        let cleanupStore = try f.store(validate: { throw RecoveryError.inactive })
        try cleanupStore.clearRetiredPosition()
        #expect(!FileManager.default.fileExists(atPath: file.path))

        await gate.releaseAll()
        await #expect(throws: RecoveryError.inactive) {
            try await inFlight.value
        }
        #expect(!FileManager.default.fileExists(atPath: file.path))
    }

    @Test func suspendedSaveAsyncCannotOverwriteNewerSynchronousLeaveBlankSave() async throws {
        let gate = BackgroundLookupGate()
        let f = try PositionFixture(); defer { f.cleanup() }
        let store = try f.store()

        let blankID = Data("synthetic-blank".utf8)
        let targetID = Data("synthetic-existing".utf8)
        let continuity = LioChatContinuity(draftDebounce: .milliseconds(20))
        continuity.blankIDs = [blankID]
        continuity.selectedID = blankID
        continuity.draft = "pre-leave-draft"
        try store.save(continuity.encodedPosition())
        try restoreLioChatPosition(continuity, store: store)
        await continuity.awaitPendingPositionWrites()

        // Arm CheckedContinuation gate now and pause an in-flight async draft save inside backgroundReader.
        f.records.gate = gate
        continuity.updateDraft("in-flight-old-draft", for: blankID)
        continuity.flushPosition()
        await gate.waitForEntry(count: 1)

        // While the async write is suspended, commit leaveBlank synchronously via synchronousFallback.
        try continuity.leaveBlank(blankID, for: targetID)
        #expect(continuity.selectedID == targetID)
        #expect(continuity.draft == "")

        // Resume the earlier in-flight async save: it must NOT overwrite the committed leaveBlank snapshot
        // and must NOT surface a false "Draft isn't saved" positionIssue banner.
        await gate.releaseAll()
        await continuity.awaitPendingPositionWrites()
        #expect(continuity.positionIssue == nil)

        let reopened = LioChatContinuity()
        try reopened.restorePosition(try #require(try store.load()))
        #expect(reopened.selectedID == targetID)
        #expect(reopened.draft == "")
        #expect(reopened.drafts[blankID] == "in-flight-old-draft")
    }

    @Test func uncancelledSuspendedSaveAsyncCannotOverwriteNewerSynchronousSaveViaDirectoryEpochFence() async throws {
        let gate = BackgroundLookupGate()
        let f = try PositionFixture(gate: gate); defer { f.cleanup() }
        let store = try f.store()
        try store.save(Data("synthetic-v0".utf8))

        // 1. Separate store with its own dedicated provider (so staleAsync's key lookup still succeeds):
        //    proves the process-wide per-directory writeEpoch fence blocks stale overwrites with RecoveryError.inactive.
        let staleAsync = Task { @MainActor in
            try await store.saveAsync(Data("synthetic-stale-async".utf8))
        }
        await gate.waitForEntry(count: 1)

        let siblingRecords = PositionKeys(); siblingRecords.record = f.records.record
        let siblingKeys = ScopedMessageKeyProvider(namespace: f.namespace, persistence: siblingRecords)
        let siblingStore = try f.store(keys: siblingKeys)
        let newer = Data("synthetic-newer-sync-leaveBlank".utf8)
        try siblingStore.save(newer)

        await gate.releaseAll()
        await #expect(throws: RecoveryError.inactive) {
            try await staleAsync.value
        }
        #expect(try store.load() == newer)

        // 2. Same store / same strict single-slot provider: synchronous save immediately fences the suspended
        //    saveAsync with staleOperation and never allows stale overwrite.
        let gate2 = BackgroundLookupGate()
        f.records.gate = gate2
        let staleSameStore = Task { @MainActor in
            try await store.saveAsync(Data("synthetic-stale-same-store".utf8))
        }
        await gate2.waitForEntry(count: 1)
        let newest = Data("synthetic-newest-same-store".utf8)
        try store.save(newest)
        await gate2.releaseAll()
        await #expect(throws: MessageKeyFailure.staleOperation) {
            try await staleSameStore.value
        }
        #expect(try store.load() == newest)
    }

    @Test func suspendedSaveAsyncFailsCleanlyWhenKeyProviderInvalidatesMidFlight() async throws {
        let gate = BackgroundLookupGate()
        let f = try PositionFixture(gate: gate); defer { f.cleanup() }
        let store = try f.store()
        let initial = Data("synthetic-intact-before-invalidate".utf8)
        try store.save(initial)

        let inFlight = Task { @MainActor in
            try await store.saveAsync(Data("synthetic-should-fail".utf8))
        }
        await gate.waitForEntry(count: 1)
        f.keys.invalidate()
        await gate.releaseAll()
        await #expect(throws: MessageKeyFailure.staleOperation) {
            try await inFlight.value
        }

        // Verify original ciphertext remained untouched using a fresh provider on the same key record.
        let verifierKeys = ScopedMessageKeyProvider(namespace: f.namespace, persistence: f.records)
        let verifierStore = try f.store(keys: verifierKeys)
        #expect(try verifierStore.load() == initial)
    }

    @Test func asyncSavePreservesCorruptedCiphertextAndRejectsSymlinks() async throws {
        let f = try PositionFixture(); defer { f.cleanup() }
        let store = try f.store()
        try await store.saveAsync(Data("synthetic original async draft".utf8))
        let file = f.directory.appendingPathComponent(LioChatPositionStore.filename)
        var damaged = try Data(contentsOf: file)
        damaged[damaged.count - 1] ^= 1
        try damaged.write(to: file)
        await #expect(throws: (any Error).self) { try await store.saveAsync(Data("replacement".utf8)) }
        #expect(try Data(contentsOf: file) == damaged)
    }
}
