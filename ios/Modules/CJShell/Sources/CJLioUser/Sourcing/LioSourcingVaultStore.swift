import CryptoKit
import Foundation
import Observation
#if canImport(Security)
import Security
#endif

public enum LioSourcingVaultFailure: Error, Equatable, Sendable {
    case inactive
    case invalidRecord
    case vaultTooLarge
    case unavailable
}

/// Static isolation attestation confirming buyer trade secrets stay physically separated from
/// public catalogues, shared cloud backups, and LLM prompts (ADR-0010 §4).
public struct LioSourcingVaultIsolationAttestation: Equatable, Sendable {
    public let encryptedAtRestAlgorithm: String
    public let excludedFromICloudBackup: Bool
    public let neverSharedWithLLM: Bool
    public let neverUploadedToPublicCatalog: Bool
    public let containerFolderName: String

    public static let enforced = LioSourcingVaultIsolationAttestation(
        encryptedAtRestAlgorithm: "AES-256-GCM",
        excludedFromICloudBackup: true,
        neverSharedWithLLM: true,
        neverUploadedToPublicCatalog: true,
        containerFolderName: "SourcingVault"
    )
}

/// On-device CryptoKit AES-GCM encrypted Sourcing CRM Vault (architecture aligned with `LocalMedicalCardFileStore`).
///
/// Security guarantees:
/// - Ciphertext lives in `SourcingVault/vault.aesgcm` with POSIX `0o700`, `isExcludedFromBackup = true`,
///   and `.completeFileProtection` on iOS.
/// - Authenticated encryption (`AES.GCM`) binds ciphertext to the vault `aadTag` so cross-container
///   file swaps fail closed.
/// - Device-bound Keychain symmetric key (`kSecAttrAccessibleAfterFirstUnlockThisDeviceOnly`) is never
///   reused when no vault file exists on disk.
/// - Completely isolated from `LioMemory`, `LioSavedPlans`, and Lio chat history.
@MainActor
public struct LioSourcingVaultFileStore {
    public struct Keys: Sendable {
        public let read: @MainActor () throws -> SymmetricKey?
        public let create: @MainActor () throws -> SymmetricKey
        public let remove: @MainActor () throws -> Void

        public init(
            read: @escaping @MainActor () throws -> SymmetricKey?,
            create: @escaping @MainActor () throws -> SymmetricKey,
            remove: @escaping @MainActor () throws -> Void
        ) {
            self.read = read
            self.create = create
            self.remove = remove
        }
    }

    private struct Envelope: Codable {
        let version: Int
        let records: [LioSourcingSampleRecord]
    }

    public static let maxVaultBytes = 2_097_152 // 2 MB cap
    public static let maxRecordCount = 500
    public static let fileName = "vault.aesgcm"

    public let directory: URL
    public let aadTag: Data
    public let keys: Keys

    public var vaultFileURL: URL { directory.appending(path: Self.fileName) }

    public init(directory: URL, aadTag: Data, keys: Keys) {
        self.directory = directory
        self.aadTag = aadTag
        self.keys = keys
    }

    /// Default device-local encrypted container under Application Support, excluded from iCloud backup.
    public static func defaultDeviceStore(accountTag: String = "default-buyer") -> LioSourcingVaultFileStore {
        let base = FileManager.default.urls(for: .applicationSupportDirectory, in: .userDomainMask).first
            ?? FileManager.default.temporaryDirectory
        let safeTag = accountTag.unicodeScalars.filter { CharacterSet.alphanumerics.contains($0) || $0 == "-" || $0 == "_" }
        let suffix = safeTag.isEmpty ? "default" : String(String.UnicodeScalarView(safeTag))
        let dir = base
            .appending(path: "Go2China", directoryHint: .isDirectory)
            .appending(path: LioSourcingVaultIsolationAttestation.enforced.containerFolderName, directoryHint: .isDirectory)
            .appending(path: suffix, directoryHint: .isDirectory)
        let aad = Data("g2c.sourcing.vault.v1.\(suffix)".utf8)
        let service = "space.go2china.app.sourcing.vault.key"
        let account = "vault.\(suffix)"
        return LioSourcingVaultFileStore(
            directory: dir,
            aadTag: aad,
            keys: Self.keychainKeys(service: service, account: account)
        )
    }

    public func load() throws -> [LioSourcingSampleRecord] {
        guard let size = try existingFileSize() else { return [] }
        guard size <= Self.maxVaultBytes, let key = try keys.read() else {
            throw LioSourcingVaultFailure.unavailable
        }
        let bytes = try Data(contentsOf: vaultFileURL)
        let box: AES.GCM.SealedBox
        let plaintext: Data
        do {
            box = try AES.GCM.SealedBox(combined: bytes)
            plaintext = try AES.GCM.open(box, using: key, authenticating: aadTag)
        } catch {
            throw LioSourcingVaultFailure.unavailable
        }
        let envelope = try JSONDecoder().decode(Envelope.self, from: plaintext)
        guard envelope.version == 1, envelope.records.count <= Self.maxRecordCount else {
            throw LioSourcingVaultFailure.invalidRecord
        }
        for record in envelope.records {
            try record.validate()
        }
        return envelope.records
    }

    public func save(_ records: [LioSourcingSampleRecord]) throws {
        guard records.count <= Self.maxRecordCount else {
            throw LioSourcingVaultFailure.vaultTooLarge
        }
        for record in records {
            try record.validate()
        }
        let existing = try existingFileSize()
        let key: SymmetricKey
        if existing != nil {
            guard let stored = try keys.read() else { throw LioSourcingVaultFailure.unavailable }
            key = stored
        } else {
            // Never reuse a stale Keychain key when no encrypted vault file exists in this install.
            try keys.remove()
            key = try keys.create()
        }
        let payloadData = try JSONEncoder().encode(Envelope(version: 1, records: records))
        let sealed = try AES.GCM.seal(payloadData, using: key, authenticating: aadTag)
        guard let combined = sealed.combined, combined.count <= Self.maxVaultBytes else {
            throw LioSourcingVaultFailure.vaultTooLarge
        }

        try FileManager.default.createDirectory(
            at: directory,
            withIntermediateDirectories: true,
            attributes: [.posixPermissions: 0o700]
        )
        try excludeFromBackup(directory)
        #if os(iOS)
        try combined.write(to: vaultFileURL, options: [.atomic, .completeFileProtection])
        #else
        try combined.write(to: vaultFileURL, options: .atomic)
        #endif
        try excludeFromBackup(vaultFileURL)
    }

    /// Saves an optional sample photo strictly inside the same excluded-from-backup local vault folder
    /// and returns an opaque local reference filename (never uploaded anywhere).
    public func saveSamplePhotoData(_ data: Data) throws -> String {
        guard !data.isEmpty, data.count <= 10_485_760 else {
            throw LioSourcingVaultFailure.vaultTooLarge
        }
        let photosDir = directory.appending(path: "Photos", directoryHint: .isDirectory)
        try FileManager.default.createDirectory(
            at: photosDir,
            withIntermediateDirectories: true,
            attributes: [.posixPermissions: 0o700]
        )
        try excludeFromBackup(photosDir)
        let ref = "sample-\(UUID().uuidString.lowercased()).jpg"
        let target = photosDir.appending(path: ref)
        #if os(iOS)
        try data.write(to: target, options: [.atomic, .completeFileProtection])
        #else
        try data.write(to: target, options: .atomic)
        #endif
        try excludeFromBackup(target)
        return ref
    }

    public func clear() throws {
        let keyRemoval = Result { try keys.remove() }
        let fileRemoval = Result {
            if try existingFileSize() != nil {
                try FileManager.default.removeItem(at: vaultFileURL)
            }
            let photosDir = directory.appending(path: "Photos", directoryHint: .isDirectory)
            if FileManager.default.fileExists(atPath: photosDir.path) {
                try FileManager.default.removeItem(at: photosDir)
            }
        }
        try keyRemoval.get()
        try fileRemoval.get()
        try requireAbsent()
    }

    public func requireAbsent() throws {
        guard try existingFileSize() == nil, try keys.read() == nil else {
            throw LioSourcingVaultFailure.unavailable
        }
    }

    private func existingFileSize() throws -> Int? {
        do {
            let metadata = try vaultFileURL.resourceValues(forKeys: [.isRegularFileKey, .isSymbolicLinkKey, .fileSizeKey])
            guard metadata.isRegularFile == true, metadata.isSymbolicLink == false, let size = metadata.fileSize else {
                throw LioSourcingVaultFailure.unavailable
            }
            return size
        } catch let error as CocoaError where Self.isMissing(error) {
            return nil
        }
    }

    private func excludeFromBackup(_ url: URL) throws {
        var mutableURL = url
        var values = URLResourceValues()
        values.isExcludedFromBackup = true
        try mutableURL.setResourceValues(values)
    }

    private static func isMissing(_ error: CocoaError) -> Bool {
        error.code == .fileNoSuchFile || error.code == .fileReadNoSuchFile
    }

    private static func keychainKeys(service: String, account: String) -> Keys {
        #if canImport(Security)
        return Keys(
            read: {
                let attrs: [String: Any] = [
                    kSecClass as String: kSecClassGenericPassword,
                    kSecAttrService as String: service,
                    kSecAttrAccount as String: account,
                    kSecReturnData as String: true,
                    kSecMatchLimit as String: kSecMatchLimitOne,
                ]
                var item: CFTypeRef?
                let status = SecItemCopyMatching(attrs as CFDictionary, &item)
                if status == errSecItemNotFound { return nil }
                guard status == errSecSuccess, let raw = item as? Data, raw.count == 32 else {
                    throw LioSourcingVaultFailure.unavailable
                }
                return SymmetricKey(data: raw)
            },
            create: {
                let key = SymmetricKey(size: .bits256)
                let raw = key.withUnsafeBytes { Data($0) }
                let attrs: [String: Any] = [
                    kSecClass as String: kSecClassGenericPassword,
                    kSecAttrService as String: service,
                    kSecAttrAccount as String: account,
                    kSecAttrAccessible as String: kSecAttrAccessibleAfterFirstUnlockThisDeviceOnly,
                    kSecValueData as String: raw,
                ]
                let status = SecItemAdd(attrs as CFDictionary, nil)
                guard status == errSecSuccess else {
                    throw LioSourcingVaultFailure.unavailable
                }
                return key
            },
            remove: {
                let attrs: [String: Any] = [
                    kSecClass as String: kSecClassGenericPassword,
                    kSecAttrService as String: service,
                    kSecAttrAccount as String: account,
                ]
                let status = SecItemDelete(attrs as CFDictionary)
                guard status == errSecSuccess || status == errSecItemNotFound else {
                    throw LioSourcingVaultFailure.unavailable
                }
            }
        )
        #else
        return Keys(
            read: { nil },
            create: { SymmetricKey(size: .bits256) },
            remove: {}
        )
        #endif
    }
}

/// Observable SwiftUI model for the encrypted on-device Sourcing CRM Vault.
@MainActor
@Observable
public final class LioSourcingVaultModel {
    public private(set) var records: [LioSourcingSampleRecord] = []
    public private(set) var hasLoadError: Bool = false
    public private(set) var hasLoaded: Bool = false
    public var defaultFXRateCNYPerUSD: Double = LioSourcingSampleRecord.defaultFXRateCNYPerUSD

    private let store: LioSourcingVaultFileStore
    private let isCurrent: @MainActor () -> Bool

    public init(
        store: LioSourcingVaultFileStore = .defaultDeviceStore(),
        isCurrent: @escaping @MainActor () -> Bool = { true }
    ) {
        self.store = store
        self.isCurrent = isCurrent
    }

    public func loadIfNeeded() {
        guard !hasLoaded else { return }
        reload()
    }

    public func reload() {
        guard isCurrent() else {
            records = []
            hasLoadError = false
            hasLoaded = true
            return
        }
        do {
            records = try store.load().sorted { $0.updatedAt > $1.updatedAt }
            hasLoadError = false
        } catch {
            records = []
            hasLoadError = true
        }
        hasLoaded = true
    }

    @discardableResult
    public func upsert(_ record: LioSourcingSampleRecord) throws -> LioSourcingSampleRecord {
        guard isCurrent() else { throw LioSourcingVaultFailure.inactive }
        var updated = record
        updated.updatedAt = Date()
        try updated.validate()
        var next = records
        if let idx = next.firstIndex(where: { $0.id == updated.id }) {
            next[idx] = updated
        } else {
            next.insert(updated, at: 0)
        }
        try store.save(next)
        records = next
        hasLoadError = false
        return updated
    }

    public func delete(id: UUID) throws {
        guard isCurrent() else { throw LioSourcingVaultFailure.inactive }
        let next = records.filter { $0.id != id }
        if next.isEmpty {
            try store.clear()
        } else {
            try store.save(next)
        }
        records = next
    }

    public func savePhoto(_ data: Data) throws -> String {
        guard isCurrent() else { throw LioSourcingVaultFailure.inactive }
        return try store.saveSamplePhotoData(data)
    }

    public func clearAll() throws {
        guard isCurrent() else { throw LioSourcingVaultFailure.inactive }
        try store.clear()
        records = []
        hasLoadError = false
    }

    public func exportCSVData() -> Data {
        LioSourcingCSVExporter.exportCSVData(records)
    }

    public func exportCSVString() -> String {
        LioSourcingCSVExporter.exportCSVString(records)
    }

    public func writeTemporaryCSVFile() throws -> URL {
        let dir = FileManager.default.temporaryDirectory
        let url = dir.appending(path: "Go2China-Sourcing-List.csv")
        try exportCSVData().write(to: url, options: .atomic)
        return url
    }
}
