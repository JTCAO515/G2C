import CJMessageClient
import CJMessageKeys
import CryptoKit
import Darwin
import Foundation

/// Process-wide per-directory serializer keyed by `(st_dev, st_ino)`.
///
/// Guarantees two invariants across all `LioChatPositionStore` instances targeting the same directory
/// (including separate active-session and retired-cleanup instances):
/// 1. Non-reentrant FIFO async serialization for `saveAsync` so concurrent async writes never
///    interleave across `await` suspension points or overwrite newer payloads with older ones.
/// 2. Mutual exclusion (`ioLock`) + atomic epoch fencing (`writeEpoch` / `retireEpoch`) across
///    `saveAsync` disk commits, synchronous `save`, `load`, `invalidate`, and `clearRetiredPosition`.
///    `ioLock` is NEVER held across any `await` or `@MainActor` hop, making lock-order deadlocks
///    impossible while guaranteeing an in-flight `saveAsync` can never resurrect a deleted file or
///    overwrite a newer synchronous `save` / `leaveBlank`.
private nonisolated final class LioPositionDirectoryCoordinator: @unchecked Sendable {
    nonisolated struct DirectoryKey: Hashable, Sendable {
        let dev: dev_t
        let ino: ino_t
    }

    nonisolated struct EpochState {
        var writeEpoch: UInt64 = 0
        var retireEpoch: UInt64 = 0
    }

    private nonisolated final class Registry: @unchecked Sendable {
        private let lock = NSLock()
        private var entries: [DirectoryKey: LioPositionDirectoryCoordinator] = [:]

        func coordinator(for key: DirectoryKey) -> LioPositionDirectoryCoordinator {
            lock.lock()
            defer { lock.unlock() }
            if let existing = entries[key] { return existing }
            let created = LioPositionDirectoryCoordinator()
            entries[key] = created
            return created
        }
    }

    private static let registry = Registry()

    static func shared(dev: dev_t, ino: ino_t) -> LioPositionDirectoryCoordinator {
        registry.coordinator(for: DirectoryKey(dev: dev, ino: ino))
    }

    private let ioLock = NSLock()
    private var epochs = EpochState()

    private let queueLock = NSLock()
    private var activeAsync = false
    private var waiters: [CheckedContinuation<Void, Never>] = []

    /// Executes synchronous, non-suspending filesystem/fence work under the per-directory mutex.
    /// Callers MUST NOT await or hop to another actor while inside `body`.
    func withIOLock<T>(_ body: (inout EpochState) throws -> T) rethrows -> T {
        ioLock.lock()
        defer { ioLock.unlock() }
        return try body(&epochs)
    }

    /// Non-reentrant FIFO async serialization for background saves on this directory.
    /// Executes `operation` off the caller's actor (e.g. off `@MainActor`) with cancellation forwarding.
    func runSerializedAsync<T: Sendable>(
        _ operation: @escaping @Sendable () async throws -> T
    ) async throws -> T {
        await acquireAsyncTurn()
        defer { releaseAsyncTurn() }
        try Task.checkCancellation()
        let task = Task.detached(priority: .userInitiated) {
            try await operation()
        }
        return try await withTaskCancellationHandler {
            try await task.value
        } onCancel: {
            task.cancel()
        }
    }

    private func acquireAsyncTurn() async {
        let immediate: Bool = {
            queueLock.lock()
            defer { queueLock.unlock() }
            if !activeAsync {
                activeAsync = true
                return true
            }
            return false
        }()
        if immediate { return }
        await withCheckedContinuation { (continuation: CheckedContinuation<Void, Never>) in
            var resumeImmediately = false
            queueLock.lock()
            if !activeAsync {
                activeAsync = true
                resumeImmediately = true
            } else {
                waiters.append(continuation)
            }
            queueLock.unlock()
            if resumeImmediately {
                continuation.resume()
            }
        }
    }

    private func releaseAsyncTurn() {
        let next: CheckedContinuation<Void, Never>? = {
            queueLock.lock()
            defer { queueLock.unlock() }
            if !waiters.isEmpty {
                return waiters.removeFirst()
            }
            activeAsync = false
            return nil
        }()
        next?.resume()
    }
}

private nonisolated final class PositionInvalidationFlag: @unchecked Sendable {
    private let lock = NSLock()
    private var invalidated = false

    func markInvalidated() {
        lock.lock()
        invalidated = true
        lock.unlock()
    }

    var isInvalidated: Bool {
        lock.lock()
        defer { lock.unlock() }
        return invalidated
    }
}

/// Pure Sendable filesystem/crypto helper shared by synchronous and off-main-actor paths.
private nonisolated struct PositionIOContext: Sendable {
    static let prefix = Data("CJLIOP01".utf8)
    static let headerSize = 44
    static let maximumBytes = 1_048_576

    nonisolated struct Envelope: Sendable {
        let id: UUID
        let header: Data
        let ciphertext: Data
    }

    let directory: URL
    let dev: dev_t
    let ino: ino_t
    let binding: Data
    let coordinator: LioPositionDirectoryCoordinator
    let invalidation: PositionInvalidationFlag

    func checkNotInvalidated() throws {
        guard !invalidation.isInvalidated else { throw RecoveryError.inactive }
    }

    func envelope(_ bytes: Data) throws -> Envelope {
        guard bytes.starts(with: Self.prefix), bytes.count > Self.headerSize,
              let value = String(data: bytes[8..<Self.headerSize], encoding: .utf8),
              let id = UUID(uuidString: value), id.uuidString == value else { throw RecoveryError.invalidSnapshot }
        return .init(id: id, header: Data(bytes.prefix(Self.headerSize)), ciphertext: Data(bytes.dropFirst(Self.headerSize)))
    }

    func open(_ envelope: Envelope, key: MessageEncryptionKey) throws -> Data {
        try key.withSymmetricKey {
            try AES.GCM.open(AES.GCM.SealedBox(combined: envelope.ciphertext), using: $0,
                             authenticating: binding + envelope.header)
        }
    }

    func seal(_ bytes: Data, key: MessageEncryptionKey) throws -> Data {
        let header = Self.prefix + Data(key.id.uuidString.utf8)
        let cipher = try key.withSymmetricKey {
            try AES.GCM.seal(bytes, using: $0, authenticating: binding + header)
        }
        guard let combined = cipher.combined else { throw RecoveryError.invalidSnapshot }
        return header + combined
    }

    func validateDirectory() throws {
        var current = stat()
        guard lstat(directory.path, &current) == 0, current.st_dev == dev,
              current.st_ino == ino, current.st_uid == getuid(),
              current.st_mode & S_IFMT == S_IFDIR, current.st_mode & 0o077 == 0 else { throw RecoveryError.unsafeDirectory }
    }

    func directoryHandle() throws -> Int32 {
        try validateDirectory()
        let fd = Darwin.open(directory.path, O_RDONLY | O_DIRECTORY | O_NOFOLLOW | O_CLOEXEC)
        guard fd >= 0 else { throw RecoveryError.unsafeDirectory }
        var current = stat()
        guard fstat(fd, &current) == 0, current.st_dev == dev, current.st_ino == ino else {
            close(fd); throw RecoveryError.unsafeDirectory
        }
        return fd
    }

    func read(_ directory: Int32) throws -> Data? {
        let fd = openat(directory, LioChatPositionStore.filename, O_RDONLY | O_NOFOLLOW | O_CLOEXEC | O_NONBLOCK)
        guard fd >= 0 else {
            if errno == ENOENT { return nil }
            throw RecoveryError.unsafeDirectory
        }
        defer { close(fd) }
        var entry = stat()
        let maximum = Self.maximumBytes + Self.headerSize + 28
        guard fstat(fd, &entry) == 0, entry.st_mode & S_IFMT == S_IFREG, entry.st_nlink == 1,
              entry.st_uid == getuid(), entry.st_mode & 0o077 == 0,
              entry.st_size <= maximum else { throw RecoveryError.unsafeDirectory }
        let handle = FileHandle(fileDescriptor: fd, closeOnDealloc: false)
        var bytes = Data()
        while let chunk = try handle.read(upToCount: maximum + 1 - bytes.count), !chunk.isEmpty {
            bytes.append(chunk)
            guard bytes.count <= maximum else { throw RecoveryError.invalidSnapshot }
        }
        return bytes
    }

    func writeAtomically(_ sealed: Data) throws {
        try validateDirectory()
        var path = directory.appendingPathComponent(LioChatPositionStore.filename)
        #if os(iOS)
        try sealed.write(to: path, options: [.atomic, .completeFileProtection])
        #else
        try sealed.write(to: path, options: .atomic)
        #endif
        try FileManager.default.setAttributes([.posixPermissions: 0o600], ofItemAtPath: path.path)
        var values = URLResourceValues()
        values.isExcludedFromBackup = true
        try? path.setResourceValues(values)
        try validateDirectory()
    }
}

/// App-owned encrypted navigation/draft state; never a message or write receipt.
@MainActor final class LioChatPositionStore {
    nonisolated static let filename = "lio-position.cjlio"
    private let namespace: MessageKeyNamespace
    private let keys: any CJMessageKeys.MessageEncryptionKeyProvider
    private let validate: @MainActor @Sendable () throws -> Void
    private let io: PositionIOContext

    init(directory: URL, namespace: MessageKeyNamespace, keys: any CJMessageKeys.MessageEncryptionKeyProvider,
         validate: @escaping @MainActor @Sendable () throws -> Void) throws {
        guard namespace.purpose == .localMessageStorageV1, keys.namespace == namespace else {
            throw MessageKeyFailure.invalidConfiguration
        }
        guard directory.isFileURL,
              directory.standardizedFileURL.path == directory.resolvingSymlinksInPath().path else {
            throw RecoveryError.unsafeDirectory
        }
        var identity = stat()
        guard lstat(directory.path, &identity) == 0, identity.st_mode & S_IFMT == S_IFDIR,
              identity.st_uid == getuid(), identity.st_mode & 0o077 == 0 else { throw RecoveryError.unsafeDirectory }
        self.namespace = namespace
        self.keys = keys
        self.validate = validate
        let binding = Data(("CJLIO-position.1\u{0}" + namespace.environment.uuidString + "\u{0}" + namespace.account.uuidString
                            + "\u{0}" + namespace.purpose.rawValue).utf8)
        let coordinator = LioPositionDirectoryCoordinator.shared(dev: identity.st_dev, ino: identity.st_ino)
        self.io = PositionIOContext(
            directory: directory,
            dev: identity.st_dev,
            ino: identity.st_ino,
            binding: binding,
            coordinator: coordinator,
            invalidation: PositionInvalidationFlag()
        )
    }

    /// Synchronously fences out this store and drains any active disk commit under the per-directory lock.
    /// Any in-flight `saveAsync` that has not yet committed will immediately abort before touching disk.
    func invalidate() {
        io.coordinator.withIOLock { epochs in
            io.invalidation.markInvalidated()
            epochs.writeEpoch &+= 1
            epochs.retireEpoch &+= 1
        }
    }

    /// Only the existing authorized cleanup host may call this after retiring consumers.
    /// Acquires the per-directory lock (waiting for any active atomic write to finish) and bumps
    /// the fence epoch before unlinking so no in-flight `saveAsync` can resurrect the file.
    func clearRetiredPosition() throws {
        try io.coordinator.withIOLock { epochs in
            epochs.writeEpoch &+= 1
            epochs.retireEpoch &+= 1
            let fd = try io.directoryHandle(); defer { close(fd) }
            var entry = stat()
            if fstatat(fd, Self.filename, &entry, AT_SYMLINK_NOFOLLOW) == 0 {
                guard entry.st_mode & S_IFMT == S_IFREG, entry.st_nlink == 1,
                      entry.st_uid == getuid(), entry.st_mode & 0o077 == 0 else { throw RecoveryError.unsafeDirectory }
                guard unlinkat(fd, Self.filename, 0) == 0 else { throw RecoveryError.persistenceUnknown }
            } else if errno != ENOENT { throw RecoveryError.persistenceUnknown }
            guard fsync(fd) == 0, fstatat(fd, Self.filename, &entry, AT_SYMLINK_NOFOLLOW) != 0,
                  errno == ENOENT else { throw RecoveryError.persistenceUnknown }
            try io.validateDirectory()
        }
    }

    func load() throws -> Data? {
        try io.checkNotInvalidated()
        try validate()
        let rawBytes: Data? = try io.coordinator.withIOLock { _ in
            try io.checkNotInvalidated()
            let fd = try io.directoryHandle(); defer { close(fd) }
            return try io.read(fd)
        }
        guard let bytes = rawBytes else {
            _ = try existingKey(expectedID: nil)
            return nil
        }
        let envelope = try io.envelope(bytes)
        let key = try existingKey(expectedID: envelope.id)
        let plain = try io.open(envelope, key: key)
        try io.checkNotInvalidated()
        try validate()
        try io.validateDirectory()
        return plain
    }

    /// Off-main-actor FIFO-serialized write: Keychain lookup, AES-GCM open/seal, atomic disk write,
    /// and POSIX permission/directory checks all execute off `@MainActor` under the per-directory
    /// non-reentrant coordinator and epoch fence.
    func saveAsync(_ bytes: Data) async throws {
        guard bytes.count <= PositionIOContext.maximumBytes else { throw RecoveryError.invalidSnapshot }
        try io.checkNotInvalidated()
        try validate()
        let io = self.io
        let validate = self.validate
        let resolveKey: @Sendable (UUID?) async throws -> MessageEncryptionKey = { [self] expectedID in
            try await self.existingKeyAsync(expectedID: expectedID)
        }
        try await io.coordinator.runSerializedAsync {
            try Task.checkCancellation()
            try await MainActor.run {
                try io.checkNotInvalidated()
                try validate()
            }
            let (startWriteEpoch, previous): (UInt64, PositionIOContext.Envelope?) = try io.coordinator.withIOLock { epochs in
                try io.checkNotInvalidated()
                let fd = try io.directoryHandle(); defer { close(fd) }
                let envelope = try io.read(fd).map(io.envelope)
                return (epochs.writeEpoch, envelope)
            }
            let key = try await resolveKey(previous?.id)
            try Task.checkCancellation()
            // An unreadable old draft is evidence, never permission to replace it.
            if let previous { _ = try io.open(previous, key: key) }
            let sealed = try io.seal(bytes, key: key)
            try await MainActor.run {
                try io.checkNotInvalidated()
                try validate()
            }
            try Task.checkCancellation()
            try io.coordinator.withIOLock { epochs in
                try io.checkNotInvalidated()
                // Abort if clearRetiredPosition(), invalidate(), or a synchronous save/leaveBlank
                // committed after we began reading this directory.
                guard epochs.writeEpoch == startWriteEpoch else { throw RecoveryError.inactive }
                try io.writeAtomically(sealed)
            }
            try await MainActor.run {
                try io.checkNotInvalidated()
                try validate()
            }
        }
    }

    func save(_ bytes: Data) throws {
        guard bytes.count <= PositionIOContext.maximumBytes else { throw RecoveryError.invalidSnapshot }
        try io.checkNotInvalidated()
        try validate()
        let (startRetireEpoch, previous): (UInt64, PositionIOContext.Envelope?) = try io.coordinator.withIOLock { epochs in
            try io.checkNotInvalidated()
            let fd = try io.directoryHandle(); defer { close(fd) }
            let envelope = try io.read(fd).map(io.envelope)
            return (epochs.retireEpoch, envelope)
        }
        let key = try existingKey(expectedID: previous?.id)
        // An unreadable old draft is evidence, never permission to replace it.
        if let previous { _ = try io.open(previous, key: key) }
        let sealed = try io.seal(bytes, key: key)
        try io.checkNotInvalidated()
        try validate()
        try io.coordinator.withIOLock { epochs in
            try io.checkNotInvalidated()
            guard epochs.retireEpoch == startRetireEpoch else { throw RecoveryError.inactive }
            let fd = try io.directoryHandle(); defer { close(fd) }
            if let latestDisk = try io.read(fd).map(io.envelope) {
                guard latestDisk.id == key.id else { throw MessageKeyFailure.staleOperation }
                _ = try io.open(latestDisk, key: key)
            }
            // Bump writeEpoch atomically so any in-flight saveAsync started earlier cannot overwrite us.
            epochs.writeEpoch &+= 1
            try io.writeAtomically(sealed)
        }
        try io.checkNotInvalidated()
        try validate()
    }

    private func existingKey(expectedID: UUID?) throws -> MessageEncryptionKey {
        guard keys.namespace == namespace else { throw MessageKeyFailure.inactiveNamespace }
        let operation = try keys.begin(.lookup)
        guard keys.isCurrent(operation) else { throw MessageKeyFailure.staleOperation }
        guard let key = try keys.existing(expectedID: expectedID, for: operation) else { throw RecoveryError.keyUnavailable }
        guard keys.isCurrent(operation), key.namespace == namespace,
              expectedID == nil || key.id == expectedID else { throw MessageKeyFailure.staleOperation }
        try io.checkNotInvalidated()
        try validate()
        return key
    }

    private func existingKeyAsync(expectedID: UUID?) async throws -> MessageEncryptionKey {
        guard keys.namespace == namespace else { throw MessageKeyFailure.inactiveNamespace }
        let operation = try keys.begin(.lookup)
        guard keys.isCurrent(operation) else { throw MessageKeyFailure.staleOperation }
        guard let key = try await keys.existingAsync(expectedID: expectedID, for: operation) else {
            throw RecoveryError.keyUnavailable
        }
        guard keys.isCurrent(operation), key.namespace == namespace,
              expectedID == nil || key.id == expectedID else { throw MessageKeyFailure.staleOperation }
        try io.checkNotInvalidated()
        try validate()
        return key
    }
}
