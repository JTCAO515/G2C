#if os(iOS)
import CryptoKit
import Foundation
import Security

@MainActor public struct LocalSupportKeychainDraft {
    public enum Scope: Hashable, Sendable {
        case guest
        case account(environment: UUID, account: UUID)

        fileprivate var slot: String {
            switch self {
            case .guest: "guest"
            case .account(let environment, let account):
                "account.\(environment.uuidString).\(account.uuidString)"
            }
        }
    }

    public enum Failure: Error {
        case invalidRecord, inactiveScope, keychain(OSStatus)
    }

    private let applicationIdentifier: String
    /// Thread-safe set of scopes whose pre-#2906 plaintext item is known gone in this process,
    /// shared across `@MainActor` sync paths and off-main-actor serial async persistence.
    private final class PlaintextGoneRegistry: @unchecked Sendable {
        private let lock = NSLock()
        private var slots = Set<String>()

        func contains(_ slot: String) -> Bool {
            lock.lock()
            defer { lock.unlock() }
            return slots.contains(slot)
        }

        func insert(_ slot: String) {
            lock.lock()
            slots.insert(slot)
            lock.unlock()
        }
    }

    private nonisolated static let plaintextGone = PlaintextGoneRegistry()

    /// The App supplies the application identifier read from its signed entitlement.
    public init(applicationIdentifier: String) { self.applicationIdentifier = applicationIdentifier }

    public func storage(for scope: Scope, isCurrent: @escaping @MainActor () -> Bool) -> LocalSupportDraftStorage {
        let appID = applicationIdentifier
        let epochKey = Self.epochKey(applicationIdentifier: appID, scope: scope)
        return Self.makeStorage(
            queue: .shared,
            epochKey: epochKey,
            isCurrent: isCurrent,
            makeIO: { try Self.makeIO(applicationIdentifier: appID, scope: scope) }
        )
    }

    /// Used by the App after fencing the scope's UI and before reporting cleanup complete.
    /// Drains `LocalSupportDraftSerialQueue` and bumps the per-scope `clearEpoch` fence so no
    /// in-flight `saveAsync` / `loadAsync` / `clearAsync` can resurrect files/keys or wipe a new session.
    public func clear(_ scope: Scope) throws {
        let appID = applicationIdentifier
        let epochKey = Self.epochKey(applicationIdentifier: appID, scope: scope)
        try Self.clearScoped(queue: .shared, epochKey: epochKey) {
            try Self.makeIO(applicationIdentifier: appID, scope: scope)
        }
    }

    public func requireAbsent(_ scope: Scope) throws {
        let appID = applicationIdentifier
        try LocalSupportDraftSerialQueue.shared.sync {
            try Self.makeIO(applicationIdentifier: appID, scope: scope).requireAbsent()
        }
    }

    private nonisolated static func epochKey(applicationIdentifier: String, scope: Scope) -> String {
        [applicationIdentifier, scope.slot].joined(separator: "|")
    }

    static func clearScoped(
        queue: LocalSupportDraftSerialQueue,
        epochKey: String,
        makeIO: () throws -> LocalSupportDraftFileIO
    ) throws {
        try queue.sync {
            _ = queue.advanceEpoch(for: epochKey)
            _ = queue.advanceWriteGeneration(for: epochKey)
            try makeIO().clear()
        }
    }

    static func makeStorage(
        queue: LocalSupportDraftSerialQueue,
        epochKey: String,
        isCurrent: @escaping @MainActor () -> Bool,
        makeIO: @escaping @Sendable () throws -> LocalSupportDraftFileIO,
        beforeAsyncEnqueue: (@Sendable () async -> Void)? = nil
    ) -> LocalSupportDraftStorage {
        LocalSupportDraftStorage(
            load: {
                guard isCurrent() else { throw Failure.inactiveScope }
                let capturedEpoch = queue.currentEpoch(for: epochKey)
                return try queue.sync {
                    guard queue.currentEpoch(for: epochKey) == capturedEpoch else {
                        throw Failure.inactiveScope
                    }
                    return try makeIO().load()
                }
            },
            save: { value in
                guard isCurrent() else { throw Failure.inactiveScope }
                let capturedEpoch = queue.currentEpoch(for: epochKey)
                try queue.sync {
                    guard queue.currentEpoch(for: epochKey) == capturedEpoch else {
                        throw Failure.inactiveScope
                    }
                    // Advance monotonic writeGeneration so any in-flight cancelled/stale saveAsync
                    // cannot overwrite this newer synchronous flush even if already queued.
                    _ = queue.advanceWriteGeneration(for: epochKey)
                    try makeIO().save(value)
                }
            },
            clear: {
                guard isCurrent() else { throw Failure.inactiveScope }
                try Self.clearScoped(queue: queue, epochKey: epochKey, makeIO: makeIO)
            },
            loadAsync: {
                try Task.checkCancellation()
                guard let capturedEpoch: UInt64 = await MainActor.run(body: {
                    guard isCurrent() else { return nil }
                    return queue.currentEpoch(for: epochKey)
                }) else {
                    throw Failure.inactiveScope
                }
                if let beforeAsyncEnqueue { await beforeAsyncEnqueue() }
                try Task.checkCancellation()
                let loaded = try await queue.run {
                    guard queue.currentEpoch(for: epochKey) == capturedEpoch else {
                        throw Failure.inactiveScope
                    }
                    return try makeIO().load()
                }
                guard await MainActor.run(body: {
                    isCurrent() && queue.currentEpoch(for: epochKey) == capturedEpoch
                }) else {
                    throw Failure.inactiveScope
                }
                return loaded
            },
            saveAsync: { value in
                try Task.checkCancellation()
                guard let captured: (epoch: UInt64, writeGen: UInt64) = await MainActor.run(body: {
                    guard isCurrent() else { return nil }
                    return (queue.currentEpoch(for: epochKey), queue.advanceWriteGeneration(for: epochKey))
                }) else {
                    throw Failure.inactiveScope
                }
                if let beforeAsyncEnqueue { await beforeAsyncEnqueue() }
                try Task.checkCancellation()
                try await queue.run {
                    guard queue.currentEpoch(for: epochKey) == captured.epoch else {
                        throw Failure.inactiveScope
                    }
                    guard queue.currentWriteGeneration(for: epochKey) == captured.writeGen else {
                        throw CancellationError()
                    }
                    try makeIO().save(value)
                }
                guard await MainActor.run(body: {
                    isCurrent() && queue.currentEpoch(for: epochKey) == captured.epoch
                }) else {
                    throw Failure.inactiveScope
                }
            },
            clearAsync: {
                try Task.checkCancellation()
                guard let captured: (epoch: UInt64, writeGen: UInt64) = await MainActor.run(body: {
                    guard isCurrent() else { return nil }
                    return (queue.currentEpoch(for: epochKey), queue.advanceWriteGeneration(for: epochKey))
                }) else {
                    throw Failure.inactiveScope
                }
                if let beforeAsyncEnqueue { await beforeAsyncEnqueue() }
                try Task.checkCancellation()
                try await queue.run {
                    guard queue.currentEpoch(for: epochKey) == captured.epoch else {
                        throw Failure.inactiveScope
                    }
                    guard queue.currentWriteGeneration(for: epochKey) == captured.writeGen else {
                        throw CancellationError()
                    }
                    try makeIO().clear()
                }
            }
        )
    }

    /// #2906: encrypted file in Application Support, key in the Keychain (this device only), like the medical card.
    private nonisolated static func makeIO(applicationIdentifier: String, scope: Scope) throws -> LocalSupportDraftFileIO {
        let support = try FileManager.default.url(for: .applicationSupportDirectory, in: .userDomainMask,
                                                  appropriateFor: nil, create: false)
        let directory = support.appending(path: "G2CLocalSupportDraft", directoryHint: .isDirectory)
            .appending(path: scope.slot, directoryHint: .isDirectory)
        let slot = scope.slot
        let readKey: @Sendable () throws -> SymmetricKey? = {
            var match = Self.item(service: "G2C.LocalSupport.draft.encryption.v1", slot: slot, applicationIdentifier: applicationIdentifier)
            match[kSecReturnData as String] = true
            match[kSecMatchLimit as String] = kSecMatchLimitOne
            var result: CFTypeRef?
            let status = SecItemCopyMatching(match as CFDictionary, &result)
            if status == errSecItemNotFound { return nil }
            guard status == errSecSuccess, let bytes = result as? Data, bytes.count == 32 else {
                throw Failure.keychain(status)
            }
            return SymmetricKey(data: bytes)
        }
        let createKey: @Sendable () throws -> SymmetricKey = {
            let key = SymmetricKey(size: .bits256)
            var added = Self.item(service: "G2C.LocalSupport.draft.encryption.v1", slot: slot, applicationIdentifier: applicationIdentifier)
            added[kSecValueData as String] = key.withUnsafeBytes { Data($0) }
            added[kSecAttrAccessible as String] = kSecAttrAccessibleWhenUnlockedThisDeviceOnly
            let status = SecItemAdd(added as CFDictionary, nil)
            guard status == errSecSuccess else { throw Failure.keychain(status) }
            return key
        }
        let removeKey: @Sendable () throws -> Void = {
            try Self.delete(Self.item(service: "G2C.LocalSupport.draft.encryption.v1", slot: slot, applicationIdentifier: applicationIdentifier))
        }
        let readLegacy: @Sendable () throws -> String? = {
            if Self.plaintextGone.contains(slot) { return nil }
            var match = Self.item(service: "G2C.LocalSupport.draft.v1", slot: slot, applicationIdentifier: applicationIdentifier)
            match[kSecReturnData as String] = true
            match[kSecMatchLimit as String] = kSecMatchLimitOne
            var result: CFTypeRef?
            let status = SecItemCopyMatching(match as CFDictionary, &result)
            if status == errSecItemNotFound {
                Self.plaintextGone.insert(slot)
                return nil
            }
            guard status == errSecSuccess else { throw Failure.keychain(status) }
            guard let data = result as? Data, let text = String(data: data, encoding: .utf8) else {
                throw Failure.invalidRecord
            }
            return text
        }
        let isLegacyPresent: @Sendable () throws -> Bool = {
            let query = Self.item(service: "G2C.LocalSupport.draft.v1", slot: slot, applicationIdentifier: applicationIdentifier)
            let status = SecItemCopyMatching(query as CFDictionary, nil)
            if status == errSecItemNotFound { return false }
            guard status == errSecSuccess else { throw Failure.keychain(status) }
            return true
        }
        let removeLegacy: @Sendable () throws -> Void = {
            try Self.delete(Self.item(service: "G2C.LocalSupport.draft.v1", slot: slot, applicationIdentifier: applicationIdentifier))
            Self.plaintextGone.insert(slot)
        }
        return LocalSupportDraftFileIO(
            directory: directory,
            scope: Data(slot.utf8),
            keys: .init(read: readKey, create: createKey, remove: removeKey),
            legacy: .init(read: readLegacy, isPresent: isLegacyPresent, remove: removeLegacy)
        )
    }

    private nonisolated static func delete(_ item: [String: Any]) throws {
        let status = SecItemDelete(item as CFDictionary)
        guard status == errSecSuccess || status == errSecItemNotFound else { throw Failure.keychain(status) }
    }

    private nonisolated static func item(service: String, slot: String, applicationIdentifier: String) -> [String: Any] {
        [
            kSecClass as String: kSecClassGenericPassword,
            kSecAttrService as String: service,
            kSecAttrAccount as String: slot,
            kSecAttrAccessGroup as String: applicationIdentifier,
            kSecAttrSynchronizable as String: false,
        ]
    }
}
#endif
