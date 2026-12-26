import Foundation
import Security

public enum MessageKeyProtection: Sendable {
    case whenUnlockedThisDeviceOnly, afterFirstUnlockThisDeviceOnly
    var value: CFString {
        switch self {
        case .whenUnlockedThisDeviceOnly: kSecAttrAccessibleWhenUnlockedThisDeviceOnly
        case .afterFirstUnlockThisDeviceOnly: kSecAttrAccessibleAfterFirstUnlockThisDeviceOnly
        }
    }
}

@MainActor struct MessageKeychainOperations {
    var read: ([String: Any]) -> (OSStatus, [String: Any]?)
    var add: ([String: Any]) -> OSStatus
    var delete: ([String: Any]) -> OSStatus
    var isSystemKeychain = false
    #if os(iOS)
    static var system: Self {
        Self(read: { query in
            var result: CFTypeRef?
            let status = SecItemCopyMatching(query as CFDictionary, &result)
            return (status, result as? [String: Any])
        }, add: { SecItemAdd($0 as CFDictionary, nil) }, delete: { SecItemDelete($0 as CFDictionary) },
           isSystemKeychain: true)
    }
    #endif
}

@MainActor final class KeychainMessageKeys: MessageKeyPersistence {
    let namespace: MessageKeyNamespace
    let applicationIdentifier: String
    let protection: MessageKeyProtection
    let operations: MessageKeychainOperations
    nonisolated private static let recordPrefix = Data("CJMKEY1".utf8)
    private var prefix: Data { Self.recordPrefix }

    init(namespace: MessageKeyNamespace, applicationIdentifier: String,
         protection: MessageKeyProtection, operations: MessageKeychainOperations) throws {
        guard !applicationIdentifier.isEmpty, applicationIdentifier.contains("."),
              !applicationIdentifier.contains("*"), !applicationIdentifier.contains(where: \.isWhitespace) else {
            throw MessageKeyFailure.invalidConfiguration
        }
        self.namespace = namespace; self.applicationIdentifier = applicationIdentifier
        self.protection = protection; self.operations = operations
    }
    var query: [String: Any] {
        Self.baseQuery(service: namespace.service, slot: namespace.slot, applicationIdentifier: applicationIdentifier)
    }
    private nonisolated static func baseQuery(service: String, slot: String, applicationIdentifier: String) -> [String: Any] {
        [kSecClass as String: kSecClassGenericPassword,
         kSecAttrService as String: service, kSecAttrAccount as String: slot,
         kSecAttrAccessGroup as String: applicationIdentifier, kSecAttrSynchronizable as String: false]
    }
    private nonisolated static func decodeRecord(status: OSStatus, result: [String: Any]?) throws -> MessageKeyRecord? {
        if status == errSecItemNotFound { return nil }
        guard status == errSecSuccess else { throw MessageKeyFailure.keychain(status) }
        guard let data = result?[kSecValueData as String] as? Data,
              data.count == recordPrefix.count + 36 + 32, data.starts(with: recordPrefix),
              let idText = String(data: data.dropFirst(recordPrefix.count).prefix(36), encoding: .utf8),
              let id = UUID(uuidString: idText),
              result?[kSecAttrGeneric as String] as? Data == Data(id.uuidString.utf8) else {
            throw MessageKeyFailure.malformedRecord
        }
        return MessageKeyRecord(id: id, bytes: Data(data.suffix(32)))
    }
    var backgroundReader: (@Sendable () async throws -> MessageKeyRecord?)? {
        #if os(iOS)
        guard operations.isSystemKeychain else { return nil }
        let service = namespace.service
        let slot = namespace.slot
        let appID = applicationIdentifier
        return {
            var request = Self.baseQuery(service: service, slot: slot, applicationIdentifier: appID)
            request[kSecReturnData as String] = true
            request[kSecReturnAttributes as String] = true
            request[kSecMatchLimit as String] = kSecMatchLimitOne
            var result: CFTypeRef?
            let status = SecItemCopyMatching(request as CFDictionary, &result)
            return try Self.decodeRecord(status: status, result: result as? [String: Any])
        }
        #else
        return nil
        #endif
    }
    func read() throws -> MessageKeyRecord? {
        var request = query
        request[kSecReturnData as String] = true
        request[kSecReturnAttributes as String] = true
        request[kSecMatchLimit as String] = kSecMatchLimitOne
        let (status, result) = operations.read(request)
        return try Self.decodeRecord(status: status, result: result)
    }
    func add(_ record: MessageKeyRecord) throws {
        guard record.bytes.count == 32 else { throw MessageKeyFailure.malformedRecord }
        var request = query
        request[kSecAttrGeneric as String] = Data(record.id.uuidString.utf8)
        request[kSecAttrAccessible as String] = protection.value
        request[kSecValueData as String] = prefix + Data(record.id.uuidString.utf8) + record.bytes
        let status = operations.add(request)
        guard status == errSecSuccess else { throw MessageKeyFailure.keychain(status) }
    }
    func remove(expectedID: UUID) throws {
        var request = query
        // Exact version predicate: an old key ID cannot delete a replacement item.
        request[kSecAttrGeneric as String] = Data(expectedID.uuidString.utf8)
        let status = operations.delete(request)
        guard status == errSecSuccess else { throw MessageKeyFailure.keychain(status) }
    }
}

#if os(iOS)
extension ScopedMessageKeyProvider {
    public convenience init(namespace: MessageKeyNamespace, applicationIdentifier: String,
                            protection: MessageKeyProtection) throws {
        let store = try KeychainMessageKeys(namespace: namespace, applicationIdentifier: applicationIdentifier,
                                          protection: protection, operations: .system)
        self.init(namespace: namespace, persistence: store)
    }
}
#endif
