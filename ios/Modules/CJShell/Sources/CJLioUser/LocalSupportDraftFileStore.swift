import CryptoKit
import Foundation

enum LocalSupportDraftFailure: Error, Equatable {
    case unavailable, invalidRecord
}

/// Serial off-main-actor execution queue for `LocalSupportDraftFileIO` so Keychain IPC, AES-GCM
/// encryption/decryption, JSON encoding, and atomic file writes never block `@MainActor` and never
/// race with synchronous cleanup (`clear`).
///
/// Also maintains a process-wide monotonic per-scope `clearEpoch` table (mirroring `LioChatPositionStore`'s
/// epoch fence) so any in-flight `saveAsync`, `loadAsync`, or `clearAsync` whose `isCurrent()` check ran
/// before sign-out / account cleanup cannot resurrect `draft.aesgcm`, recreate a Keychain key, or wipe a
/// newly signed-in session's draft.
final class LocalSupportDraftSerialQueue: @unchecked Sendable {
    static let shared = LocalSupportDraftSerialQueue()
    private let queue = DispatchQueue(label: "space.go2china.lio.local-support-draft.io", qos: .userInitiated)
    private let epochLock = NSLock()
    private var clearEpochs: [String: UInt64] = [:]
    private var writeGenerations: [String: UInt64] = [:]

    private final class CancellationFlag: @unchecked Sendable {
        private let lock = NSLock()
        private var cancelled = false

        func cancel() {
            lock.lock()
            cancelled = true
            lock.unlock()
        }

        var isCancelled: Bool {
            lock.lock()
            defer { lock.unlock() }
            return cancelled
        }
    }

    func currentEpoch(for scopeKey: String) -> UInt64 {
        epochLock.lock()
        defer { epochLock.unlock() }
        return clearEpochs[scopeKey, default: 0]
    }

    @discardableResult
    func advanceEpoch(for scopeKey: String) -> UInt64 {
        epochLock.lock()
        defer { epochLock.unlock() }
        let next = clearEpochs[scopeKey, default: 0] &+ 1
        clearEpochs[scopeKey] = next
        return next
    }

    func currentWriteGeneration(for scopeKey: String) -> UInt64 {
        epochLock.lock()
        defer { epochLock.unlock() }
        return writeGenerations[scopeKey, default: 0]
    }

    @discardableResult
    func advanceWriteGeneration(for scopeKey: String) -> UInt64 {
        epochLock.lock()
        defer { epochLock.unlock() }
        let next = writeGenerations[scopeKey, default: 0] &+ 1
        writeGenerations[scopeKey] = next
        return next
    }

    func run<T: Sendable>(_ work: @escaping @Sendable () throws -> T) async throws -> T {
        try Task.checkCancellation()
        let flag = CancellationFlag()
        return try await withTaskCancellationHandler {
            try await withCheckedThrowingContinuation { continuation in
                queue.async {
                    if flag.isCancelled {
                        continuation.resume(throwing: CancellationError())
                        return
                    }
                    do {
                        continuation.resume(returning: try work())
                    } catch {
                        continuation.resume(throwing: error)
                    }
                }
            }
        } onCancel: {
            flag.cancel()
        }
    }

    func sync<T>(_ work: () throws -> T) rethrows -> T {
        try queue.sync(execute: work)
    }
}

/// Pure `Sendable` off-main-actor worker sharing the exact encryption, migration, and atomic-file
/// contract of `LocalSupportDraftFileStore` without requiring `@MainActor`.
struct LocalSupportDraftFileIO: Sendable {
    struct Keys: Sendable {
        let read: @Sendable () throws -> SymmetricKey?
        let create: @Sendable () throws -> SymmetricKey
        let remove: @Sendable () throws -> Void
    }

    struct Legacy: Sendable {
        let read: @Sendable () throws -> String?
        let isPresent: @Sendable () throws -> Bool
        let remove: @Sendable () throws -> Void
    }

    private struct Record: Codable, Sendable {
        let version: Int
        let text: String
    }

    let directory: URL
    let scope: Data
    let keys: Keys
    let legacy: Legacy
    var file: URL { directory.appending(path: "draft.aesgcm") }

    func load() throws -> String? {
        try migrate()
        guard let size = try existingFileSize() else { return nil }
        guard size <= LocalSupportDraftFileStore.maximumFileBytes, let key = try keys.read() else {
            throw LocalSupportDraftFailure.unavailable
        }
        let bytes = try Data(contentsOf: file)
        let plaintext = try AES.GCM.open(AES.GCM.SealedBox(combined: bytes), using: key, authenticating: scope)
        let record = try JSONDecoder().decode(Record.self, from: plaintext)
        guard record.version == 1 else { throw LocalSupportDraftFailure.invalidRecord }
        return record.text
    }

    func save(_ text: String) throws {
        try migrate()
        try write(text)
    }

    func clear() throws {
        let legacyRemoval = Result { try legacy.remove() }
        let keyRemoval = Result { try keys.remove() }
        let fileRemoval = Result {
            if try existingFileSize() != nil { try FileManager.default.removeItem(at: file) }
        }
        try legacyRemoval.get()
        try keyRemoval.get()
        try fileRemoval.get()
        try requireAbsent()
    }

    func requireAbsent() throws {
        guard try existingFileSize() == nil, try keys.read() == nil, try !legacy.isPresent() else {
            throw LocalSupportDraftFailure.unavailable
        }
    }

    private func migrate() throws {
        guard let plaintext = try legacy.read() else { return }
        try write(plaintext)
        try legacy.remove()
    }

    private func write(_ text: String) throws {
        let data = try JSONEncoder().encode(Record(version: 1, text: text))
        let key: SymmetricKey
        if try existingFileSize() != nil {
            guard let stored = try keys.read() else { throw LocalSupportDraftFailure.unavailable }
            key = stored
        } else {
            try keys.remove()
            key = try keys.create()
        }
        let box = try AES.GCM.seal(data, using: key, authenticating: scope)
        guard let bytes = box.combined, bytes.count <= LocalSupportDraftFileStore.maximumFileBytes else {
            throw LocalSupportDraftFailure.unavailable
        }
        try FileManager.default.createDirectory(at: directory, withIntermediateDirectories: true,
                                                attributes: [.posixPermissions: 0o700])
        try excludeFromBackup(directory)
        #if os(iOS)
        try bytes.write(to: file, options: [.atomic, .completeFileProtection])
        #else
        try bytes.write(to: file, options: .atomic)
        #endif
        try excludeFromBackup(file)
    }

    private func existingFileSize() throws -> Int? {
        do {
            let metadata = try file.resourceValues(forKeys: [.isRegularFileKey, .isSymbolicLinkKey, .fileSizeKey])
            guard metadata.isRegularFile == true, metadata.isSymbolicLink == false, let size = metadata.fileSize else {
                throw LocalSupportDraftFailure.unavailable
            }
            return size
        } catch let error as CocoaError where error.code == .fileNoSuchFile || error.code == .fileReadNoSuchFile {
            return nil
        }
    }

    private func excludeFromBackup(_ url: URL) throws {
        var stored = url
        var values = URLResourceValues()
        values.isExcludedFromBackup = true
        try stored.setResourceValues(values)
    }
}

/// #2906: the help draft is encrypted the same way as the medical card. The ciphertext stays in the App's
/// excluded-from-backup container and is deleted with the App; the device-bound Keychain key that may outlive
/// the App cannot reveal a draft on its own.
///
/// The plaintext Keychain item used before #2906 is kept per scope (guest or one account), like the new file.
/// On this scope's first load or save it is migrated (总控 reminders 634): encrypted into this scope's file, then
/// removed, so no draft is lost and a draft left by a removed App only returns to its own scope. The item always
/// wins over an existing file: both exist only after a stop between writing and removing (same text) or after
/// running an older build again (the item is newer). Clearing removes all three.
/// Items of other scopes are untouched until that scope is used or cleared.
@MainActor struct LocalSupportDraftFileStore {
    struct Keys {
        let read: @MainActor () throws -> SymmetricKey?
        let create: @MainActor () throws -> SymmetricKey
        let remove: @MainActor () throws -> Void
    }

    /// The plaintext Keychain item from before #2906.
    struct Legacy {
        let read: @MainActor () throws -> String?
        /// Presence only, without reading the text (`requireAbsent`).
        let isPresent: @MainActor () throws -> Bool
        let remove: @MainActor () throws -> Void
    }

    private struct Record: Codable {
        let version: Int
        let text: String
    }

    /// Room for a migrated pre-#2906 draft: 1000 characters were counted as grapheme clusters, without a byte cap.
    nonisolated static let maximumFileBytes = 262_144

    let directory: URL
    let scope: Data
    let keys: Keys
    let legacy: Legacy
    var file: URL { directory.appending(path: "draft.aesgcm") }

    func load() throws -> String? {
        try migrate()
        guard let size = try existingFileSize() else { return nil }
        guard size <= Self.maximumFileBytes, let key = try keys.read() else { throw LocalSupportDraftFailure.unavailable }
        let bytes = try Data(contentsOf: file)
        let plaintext = try AES.GCM.open(AES.GCM.SealedBox(combined: bytes), using: key, authenticating: scope)
        let record = try JSONDecoder().decode(Record.self, from: plaintext)
        guard record.version == 1 else { throw LocalSupportDraftFailure.invalidRecord }
        return record.text
    }

    func save(_ text: String) throws {
        try migrate()
        try write(text)
    }

    /// Writes the encrypted file before removing the plaintext item; a stop in between leaves both, and the next
    /// use writes the same text again.
    private func migrate() throws {
        guard let plaintext = try legacy.read() else { return }
        try write(plaintext)
        try legacy.remove()
    }

    private func write(_ text: String) throws {
        let data = try JSONEncoder().encode(Record(version: 1, text: text))
        let key: SymmetricKey
        if try existingFileSize() != nil {
            guard let stored = try keys.read() else { throw LocalSupportDraftFailure.unavailable }
            key = stored
        } else {
            // A Keychain key may outlive App removal. Never reuse it when this installation has no draft file.
            try keys.remove()
            key = try keys.create()
        }
        let box = try AES.GCM.seal(data, using: key, authenticating: scope)
        guard let bytes = box.combined, bytes.count <= Self.maximumFileBytes else {
            throw LocalSupportDraftFailure.unavailable
        }
        try FileManager.default.createDirectory(at: directory, withIntermediateDirectories: true,
                                                attributes: [.posixPermissions: 0o700])
        try excludeFromBackup(directory)
        #if os(iOS)
        try bytes.write(to: file, options: [.atomic, .completeFileProtection])
        #else
        try bytes.write(to: file, options: .atomic)
        #endif
        try excludeFromBackup(file)
    }

    /// Attempts all three removals, so one failure never leaves the others behind, then requires all absent.
    func clear() throws {
        let legacyRemoval = Result { try legacy.remove() }
        let keyRemoval = Result { try keys.remove() }
        let fileRemoval = Result {
            if try existingFileSize() != nil { try FileManager.default.removeItem(at: file) }
        }
        try legacyRemoval.get()
        try keyRemoval.get()
        try fileRemoval.get()
        try requireAbsent()
    }

    func requireAbsent() throws {
        guard try existingFileSize() == nil, try keys.read() == nil, try !legacy.isPresent() else {
            throw LocalSupportDraftFailure.unavailable
        }
    }

    private func existingFileSize() throws -> Int? {
        do {
            let metadata = try file.resourceValues(forKeys: [.isRegularFileKey, .isSymbolicLinkKey, .fileSizeKey])
            guard metadata.isRegularFile == true, metadata.isSymbolicLink == false, let size = metadata.fileSize else {
                throw LocalSupportDraftFailure.unavailable
            }
            return size
        } catch let error as CocoaError where error.code == .fileNoSuchFile || error.code == .fileReadNoSuchFile {
            return nil
        }
    }

    private func excludeFromBackup(_ url: URL) throws {
        var stored = url
        var values = URLResourceValues()
        values.isExcludedFromBackup = true
        try stored.setResourceValues(values)
    }
}
