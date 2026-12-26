import Foundation
import Testing
@testable import CJMessageKeys

private actor LookupGate {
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

@MainActor private final class BackgroundReaderStorage: MessageKeyPersistence {
    var record: MessageKeyRecord?
    let gate: LookupGate?
    private let flag = OffMainThreadBox()

    init(record: MessageKeyRecord?, gate: LookupGate? = nil) {
        self.record = record
        self.gate = gate
    }

    private final class OffMainThreadBox: @unchecked Sendable {
        let lock = NSLock()
        var ranOffMain = false
        func mark(_ value: Bool) {
            lock.lock(); defer { lock.unlock() }
            ranOffMain = value
        }
        func read() -> Bool {
            lock.lock(); defer { lock.unlock() }
            return ranOffMain
        }
    }

    var ranOffMain: Bool { flag.read() }

    private nonisolated static func isOffMainThread() -> Bool {
        !Thread.isMainThread
    }

    var backgroundReader: (@Sendable () async throws -> MessageKeyRecord?)? {
        let record = self.record
        let flag = self.flag
        let gate = self.gate
        return {
            flag.mark(Self.isOffMainThread())
            if let gate {
                await gate.pause()
            }
            return record
        }
    }

    func read() throws -> MessageKeyRecord? { record }
    func add(_ record: MessageKeyRecord) throws { self.record = record }
    func remove(expectedID: UUID) throws {
        guard record?.id == expectedID else { throw MessageKeyFailure.keyMismatch }
        record = nil
    }
}

@Suite @MainActor struct AsyncKeyLookupTests {
    @Test func existingAsyncExecutesBackgroundReaderOffMainThreadAndEnforcesExpectedID() async throws {
        let ns = MessageKeyNamespace(environment: UUID(), account: UUID(), purpose: .localMessageStorageV1)
        let record = MessageKeyRecord(id: UUID(), bytes: Data(repeating: 42, count: 32))
        let storage = BackgroundReaderStorage(record: record)
        let provider = ScopedMessageKeyProvider(namespace: ns, persistence: storage)

        let loaded = try await provider.existingAsync(expectedID: record.id, for: provider.begin(.lookup))
        #expect(loaded?.id == record.id)
        #expect(storage.ranOffMain)

        await #expect(throws: MessageKeyFailure.keyMismatch) {
            _ = try await provider.existingAsync(expectedID: UUID(), for: provider.begin(.lookup))
        }
    }

    @Test func independentScopedProvidersForSameNamespaceDoNotCollideDuringSuspendedAsyncLookup() async throws {
        let ns = MessageKeyNamespace(environment: UUID(), account: UUID(), purpose: .localMessageStorageV1)
        let record = MessageKeyRecord(id: UUID(), bytes: Data(repeating: 17, count: 32))
        let gate = LookupGate()
        let positionStorage = BackgroundReaderStorage(record: record, gate: gate)
        let messageStorage = BackgroundReaderStorage(record: record)
        let positionProvider = ScopedMessageKeyProvider(namespace: ns, persistence: positionStorage)
        let messageProvider = ScopedMessageKeyProvider(namespace: ns, persistence: messageStorage)

        // Mirrors DevelopmentMessageHost: LioChatPositionStore uses its own dedicated provider
        // while ExistingMessageKeyAdapter performs synchronous lookups on a separate provider instance.
        let asyncOp = try positionProvider.begin(.lookup)
        let asyncTask = Task { @MainActor in
            try await positionProvider.existingAsync(expectedID: record.id, for: asyncOp)
        }
        await gate.waitForEntry(count: 1)

        let syncOp = try messageProvider.begin(.lookup)
        let syncKey = try messageProvider.existing(expectedID: record.id, for: syncOp)
        #expect(syncKey?.id == record.id)
        #expect(positionProvider.isCurrent(asyncOp))

        await gate.releaseAll()
        let asyncKey = try await asyncTask.value
        #expect(asyncKey?.id == record.id)
        #expect(positionStorage.ranOffMain)
    }

    @Test func reentrantBeginLookupOnSameProviderStrictlyInvalidatesSuspendedExistingAsync() async throws {
        let ns = MessageKeyNamespace(environment: UUID(), account: UUID(), purpose: .localMessageStorageV1)
        let record = MessageKeyRecord(id: UUID(), bytes: Data(repeating: 23, count: 32))
        let gate = LookupGate()
        let storage = BackgroundReaderStorage(record: record, gate: gate)
        let provider = ScopedMessageKeyProvider(namespace: ns, persistence: storage)

        // Strict single-slot `current == operation` security fence (required by CJOfflineTrip CanonicalKeyTests):
        // any re-entrant begin(.lookup) on the SAME provider must immediately retire the earlier operation.
        let op1 = try provider.begin(.lookup)
        let task1 = Task { @MainActor in
            try await provider.existingAsync(expectedID: record.id, for: op1)
        }
        await gate.waitForEntry(count: 1)

        let syncOp = try provider.begin(.lookup)
        #expect(!provider.isCurrent(op1))
        let syncKey = try provider.existing(expectedID: record.id, for: syncOp)
        #expect(syncKey?.id == record.id)

        // Reusing an already-consumed lookup operation also fails as stale.
        #expect(throws: MessageKeyFailure.staleOperation) {
            _ = try provider.existing(expectedID: record.id, for: syncOp)
        }

        await gate.releaseAll()
        await #expect(throws: MessageKeyFailure.staleOperation) {
            _ = try await task1.value
        }
    }

    @Test func suspendedExistingAsyncFailsAsStaleWhenInvalidatedOrMutatedMidFlight() async throws {
        let ns = MessageKeyNamespace(environment: UUID(), account: UUID(), purpose: .localMessageStorageV1)
        let record = MessageKeyRecord(id: UUID(), bytes: Data(repeating: 9, count: 32))

        // 1. invalidate() while suspended in CheckedContinuation-gated backgroundReader.
        let gate1 = LookupGate()
        let storage1 = BackgroundReaderStorage(record: record, gate: gate1)
        let provider1 = ScopedMessageKeyProvider(namespace: ns, persistence: storage1)
        let op1 = try provider1.begin(.lookup)
        let task1 = Task { @MainActor in
            try await provider1.existingAsync(expectedID: record.id, for: op1)
        }
        await gate1.waitForEntry(count: 1)
        provider1.invalidate()
        #expect(!provider1.isCurrent(op1))
        await gate1.releaseAll()
        await #expect(throws: MessageKeyFailure.staleOperation) {
            _ = try await task1.value
        }

        // 2. clear() supersedes current while lookup is suspended, failing the in-flight lookup as stale.
        let gate2 = LookupGate()
        let storage2 = BackgroundReaderStorage(record: record, gate: gate2)
        let provider2 = ScopedMessageKeyProvider(namespace: ns, persistence: storage2)
        let op2 = try provider2.begin(.lookup)
        let task2 = Task { @MainActor in
            try await provider2.existingAsync(expectedID: record.id, for: op2)
        }
        await gate2.waitForEntry(count: 1)
        try provider2.clear(expectedID: record.id, storageState: .confirmedEmpty, for: provider2.begin(.clear))
        #expect(!provider2.isCurrent(op2))
        await gate2.releaseAll()
        await #expect(throws: MessageKeyFailure.staleOperation) {
            _ = try await task2.value
        }

        // 3. create() supersedes current while lookup is suspended, failing the in-flight lookup as stale.
        let gate3 = LookupGate()
        let storage3 = BackgroundReaderStorage(record: nil, gate: gate3)
        let provider3 = ScopedMessageKeyProvider(namespace: ns, persistence: storage3, randomBytes: { Data(repeating: 3, count: 32) })
        let op3 = try provider3.begin(.lookup)
        let task3 = Task { @MainActor in
            try await provider3.existingAsync(expectedID: nil, for: op3)
        }
        await gate3.waitForEntry(count: 1)
        _ = try provider3.create(storageState: .confirmedEmpty, for: provider3.begin(.create))
        #expect(!provider3.isCurrent(op3))
        await gate3.releaseAll()
        await #expect(throws: MessageKeyFailure.staleOperation) {
            _ = try await task3.value
        }
    }
}
