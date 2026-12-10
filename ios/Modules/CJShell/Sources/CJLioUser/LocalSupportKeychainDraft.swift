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
    /// Scopes whose pre-#2906 plaintext item is known gone in this process, so a keystroke's save skips the lookup.
    /// Only an older build could write the item again, and it never runs at the same time as this one.
    private static var plaintextGone = Set<String>()

    /// The App supplies the application identifier read from its signed entitlement.
    public init(applicationIdentifier: String) { self.applicationIdentifier = applicationIdentifier }

    public func storage(for scope: Scope, isCurrent: @escaping @MainActor () -> Bool) -> LocalSupportDraftStorage {
        LocalSupportDraftStorage(load: {
            guard isCurrent() else { throw Failure.inactiveScope }
            return try load(scope)
        }, save: { value in
            guard isCurrent() else { throw Failure.inactiveScope }
            try save(value, in: scope)
        }, clear: {
            guard isCurrent() else { throw Failure.inactiveScope }
            try clear(scope)
        })
    }

    /// Used by the App after fencing the scope's UI and before reporting cleanup complete.
    public func clear(_ scope: Scope) throws { try store(scope).clear() }

    public func requireAbsent(_ scope: Scope) throws { try store(scope).requireAbsent() }

    private func load(_ scope: Scope) throws -> String? { try store(scope).load() }

    private func save(_ value: String, in scope: Scope) throws { try store(scope).save(value) }

    /// #2906: encrypted file in Application Support, key in the Keychain (this device only), like the medical card.
    private func store(_ scope: Scope) throws -> LocalSupportDraftFileStore {
        let support = try FileManager.default.url(for: .applicationSupportDirectory, in: .userDomainMask,
                                                  appropriateFor: nil, create: false)
        let directory = support.appending(path: "G2CLocalSupportDraft", directoryHint: .isDirectory)
            .appending(path: scope.slot, directoryHint: .isDirectory)
        let keyItem = item(service: "G2C.LocalSupport.draft.encryption.v1", scope)
        let plaintextItem = item(service: "G2C.LocalSupport.draft.v1", scope)
        return LocalSupportDraftFileStore(directory: directory, scope: Data(scope.slot.utf8),
            keys: .init(read: {
                var match = keyItem
                match[kSecReturnData as String] = true
                match[kSecMatchLimit as String] = kSecMatchLimitOne
                var result: CFTypeRef?
                let status = SecItemCopyMatching(match as CFDictionary, &result)
                if status == errSecItemNotFound { return nil }
                guard status == errSecSuccess, let bytes = result as? Data, bytes.count == 32 else {
                    throw Failure.keychain(status)
                }
                return SymmetricKey(data: bytes)
            }, create: {
                let key = SymmetricKey(size: .bits256)
                var added = keyItem
                added[kSecValueData as String] = key.withUnsafeBytes { Data($0) }
                added[kSecAttrAccessible as String] = kSecAttrAccessibleWhenUnlockedThisDeviceOnly
                let status = SecItemAdd(added as CFDictionary, nil)
                guard status == errSecSuccess else { throw Failure.keychain(status) }
                return key
            }, remove: { try Self.delete(keyItem) }),
            legacy: .init(read: {
                if Self.plaintextGone.contains(scope.slot) { return nil }
                var match = plaintextItem
                match[kSecReturnData as String] = true
                match[kSecMatchLimit as String] = kSecMatchLimitOne
                var result: CFTypeRef?
                let status = SecItemCopyMatching(match as CFDictionary, &result)
                if status == errSecItemNotFound {
                    Self.plaintextGone.insert(scope.slot)
                    return nil
                }
                guard status == errSecSuccess else { throw Failure.keychain(status) }
                guard let data = result as? Data, let text = String(data: data, encoding: .utf8) else {
                    throw Failure.invalidRecord
                }
                return text
            }, isPresent: {
                let status = SecItemCopyMatching(plaintextItem as CFDictionary, nil)
                if status == errSecItemNotFound { return false }
                guard status == errSecSuccess else { throw Failure.keychain(status) }
                return true
            }, remove: {
                try Self.delete(plaintextItem)
                Self.plaintextGone.insert(scope.slot)
            }))
    }

    private static func delete(_ item: [String: Any]) throws {
        let status = SecItemDelete(item as CFDictionary)
        guard status == errSecSuccess || status == errSecItemNotFound else { throw Failure.keychain(status) }
    }

    private func item(service: String, _ scope: Scope) -> [String: Any] {
        [
            kSecClass as String: kSecClassGenericPassword,
            kSecAttrService as String: service,
            kSecAttrAccount as String: scope.slot,
            kSecAttrAccessGroup as String: applicationIdentifier,
            kSecAttrSynchronizable as String: false,
        ]
    }
}
#endif
