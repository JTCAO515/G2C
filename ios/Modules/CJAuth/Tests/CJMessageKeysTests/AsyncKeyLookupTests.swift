import Foundation
import Testing
@testable import CJMessageKeys

@MainActor private final class BackgroundReaderStorage: MessageKeyPersistence {
    let record: MessageKeyRecord
    var readOffMainThread = false
    private let flag = OffMainThreadBox()

    init(record: MessageKeyRecord) {
        self.record = record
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

    var backgroundReader: (@Sendable () throws -> MessageKeyRecord?)? {
        let record = self.record
        let flag = self.flag
        return {
            flag.mark(!Thread.isMainThread)
            return record
        }
    }

    func read() throws -> MessageKeyRecord? { record }
    func add(_ record: MessageKeyRecord) throws {}
    func remove(expectedID: UUID) throws {}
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

    @Test func existingAsyncRejectsInvalidatedProvider() async throws {
        let ns = MessageKeyNamespace(environment: UUID(), account: UUID(), purpose: .localMessageStorageV1)
        let record = MessageKeyRecord(id: UUID(), bytes: Data(repeating: 9, count: 32))
        let storage = BackgroundReaderStorage(record: record)
        let provider = ScopedMessageKeyProvider(namespace: ns, persistence: storage)
        let op = try provider.begin(.lookup)
        provider.invalidate()
        await #expect(throws: MessageKeyFailure.staleOperation) {
            _ = try await provider.existingAsync(expectedID: record.id, for: op)
        }
    }
}
