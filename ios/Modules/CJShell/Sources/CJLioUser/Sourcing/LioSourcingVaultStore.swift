import CryptoKit
import Foundation
import Observation
#if canImport(Security)
import Security
#endif
#if os(iOS)
import SwiftUI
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

/// Account-scoped Keychain + filesystem vault coordinator aligned with `LocalMedicalCardVault`.
///
/// Each signed-in `(environment, account)` receives an isolated folder, AAD tag, and Keychain
/// entry bound to `kSecAttrAccessGroup` + `kSecAttrAccessibleWhenUnlockedThisDeviceOnly` +
/// `kSecAttrSynchronizable = kCFBooleanFalse`. Never uses a global shared fallback slot.
@MainActor
public struct LioSourcingVault {
    public struct Owner: Sendable, Equatable {
        public let environment: UUID
        public let account: UUID

        public init(environment: UUID, account: UUID) {
            self.environment = environment
            self.account = account
        }

        public var slot: String { environment.uuidString + "." + account.uuidString }
    }

    public static let keychainService = "G2C.SourcingVault.encryption.v1"

    private let applicationIdentifier: String
    private let baseDirectory: URL?

    public init(applicationIdentifier: String, baseDirectory: URL? = nil) {
        self.applicationIdentifier = applicationIdentifier
        self.baseDirectory = baseDirectory
    }

    public func model(for owner: Owner, isCurrent: @escaping @MainActor () -> Bool) throws -> LioSourcingVaultModel {
        let store = try fileStore(for: owner)
        return LioSourcingVaultModel(store: store, isCurrent: isCurrent)
    }

    public func clear(_ owner: Owner) throws {
        try fileStore(for: owner).clear()
    }

    public func requireAbsent(_ owner: Owner) throws {
        try fileStore(for: owner).requireAbsent()
    }

    public func fileStore(for owner: Owner) throws -> LioSourcingVaultFileStore {
        let root: URL
        if let baseDirectory {
            root = baseDirectory
        } else {
            root = try FileManager.default.url(
                for: .applicationSupportDirectory,
                in: .userDomainMask,
                appropriateFor: nil,
                create: false
            )
        }
        let directory = root
            .appending(path: "Go2China", directoryHint: .isDirectory)
            .appending(path: LioSourcingVaultIsolationAttestation.enforced.containerFolderName, directoryHint: .isDirectory)
            .appending(path: owner.slot, directoryHint: .isDirectory)
        let aad = Data("g2c.sourcing.vault.v1.\(owner.slot)".utf8)
        let keys = Self.keychainKeys(
            service: Self.keychainService,
            account: owner.slot,
            accessGroup: applicationIdentifier
        )
        return LioSourcingVaultFileStore(directory: directory, aadTag: aad, keys: keys)
    }

    public static func buildKeychainQuery(
        service: String,
        account: String,
        accessGroup: String
    ) -> [String: Any] {
        #if canImport(Security)
        return [
            kSecClass as String: kSecClassGenericPassword,
            kSecAttrService as String: service,
            kSecAttrAccount as String: account,
            kSecAttrAccessGroup as String: accessGroup,
            kSecAttrSynchronizable as String: kCFBooleanFalse as Any,
        ]
        #else
        return [:]
        #endif
    }

    private static func keychainKeys(
        service: String,
        account: String,
        accessGroup: String
    ) -> LioSourcingVaultFileStore.Keys {
        #if canImport(Security)
        let baseQuery = buildKeychainQuery(service: service, account: account, accessGroup: accessGroup)
        return LioSourcingVaultFileStore.Keys(
            read: {
                var query = baseQuery
                query[kSecReturnData as String] = true
                query[kSecMatchLimit as String] = kSecMatchLimitOne
                var item: CFTypeRef?
                let status = SecItemCopyMatching(query as CFDictionary, &item)
                if status == errSecItemNotFound { return nil }
                guard status == errSecSuccess, let raw = item as? Data, raw.count == 32 else {
                    throw LioSourcingVaultFailure.unavailable
                }
                return SymmetricKey(data: raw)
            },
            create: {
                let key = SymmetricKey(size: .bits256)
                var item = baseQuery
                item[kSecAttrAccessible as String] = kSecAttrAccessibleWhenUnlockedThisDeviceOnly
                item[kSecValueData as String] = key.withUnsafeBytes { Data($0) }
                guard SecItemAdd(item as CFDictionary, nil) == errSecSuccess else {
                    throw LioSourcingVaultFailure.unavailable
                }
                return key
            },
            remove: {
                let status = SecItemDelete(baseQuery as CFDictionary)
                guard status == errSecSuccess || status == errSecItemNotFound else {
                    throw LioSourcingVaultFailure.unavailable
                }
            }
        )
        #else
        return LioSourcingVaultFileStore.Keys(
            read: { nil },
            create: { SymmetricKey(size: .bits256) },
            remove: {}
        )
        #endif
    }
}

/// On-device CryptoKit AES-256-GCM encrypted Sourcing CRM Vault (aligned with `LocalMedicalCardFileStore`).
///
/// Security guarantees:
/// - Vault metadata (`vault.aesgcm`) and sample photos (`Photos/sample-<uuid>.enc`) are both encrypted
///   with AES-256-GCM under the account's Keychain key and account-bound AAD, with POSIX `0o700`,
///   `isExcludedFromBackup = true`, and `.completeFileProtection` on iOS.
/// - Temporary CSV exports live strictly inside `Exports/` under the same protected, backup-excluded
///   container and are wiped on every mutation, clear, dismiss, sign-out, and account deletion.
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

    public static let maxVaultBytes = 2_097_152 // 2 MB cap for metadata envelope
    public static let maxPhotoBytes = 10_485_760 // 10 MB cap per sample photo
    public static let maxRecordCount = 500
    public static let fileName = "vault.aesgcm"
    public static let photosFolderName = "Photos"
    public static let exportsFolderName = "Exports"
    public static let exportFileName = "Go2China-Sourcing-List.csv"

    public let directory: URL
    public let aadTag: Data
    public let keys: Keys

    public var vaultFileURL: URL { directory.appending(path: Self.fileName) }
    public var photosDirectoryURL: URL { directory.appending(path: Self.photosFolderName, directoryHint: .isDirectory) }
    public var exportsDirectoryURL: URL { directory.appending(path: Self.exportsFolderName, directoryHint: .isDirectory) }
    public var exportCSVFileURL: URL { exportsDirectoryURL.appending(path: Self.exportFileName) }

    public init(directory: URL, aadTag: Data, keys: Keys) {
        self.directory = directory
        self.aadTag = aadTag
        self.keys = keys
    }

    public func load() throws -> [LioSourcingSampleRecord] {
        guard let size = try existingFileSize(vaultFileURL) else { return [] }
        guard size <= Self.maxVaultBytes, let key = try keys.read() else {
            throw LioSourcingVaultFailure.unavailable
        }
        let bytes = try Data(contentsOf: vaultFileURL)
        let plaintext: Data
        do {
            let box = try AES.GCM.SealedBox(combined: bytes)
            plaintext = try AES.GCM.open(box, using: key, authenticating: aadTag)
        } catch {
            throw LioSourcingVaultFailure.unavailable
        }
        let envelope: Envelope
        do {
            envelope = try JSONDecoder().decode(Envelope.self, from: plaintext)
        } catch {
            throw LioSourcingVaultFailure.unavailable
        }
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
        let key = try resolveWriteKey()
        let payloadData = try JSONEncoder().encode(Envelope(version: 1, records: records))
        let sealed = try AES.GCM.seal(payloadData, using: key, authenticating: aadTag)
        guard let combined = sealed.combined, combined.count <= Self.maxVaultBytes else {
            throw LioSourcingVaultFailure.vaultTooLarge
        }

        try ensureProtectedDirectory(directory)
        try writeProtectedData(combined, to: vaultFileURL)
    }

    /// Encrypts a sample photo with AES-256-GCM using the vault key + photo-bound AAD inside `Photos/`,
    /// excluded from iCloud backup and protected with `.completeFileProtection`.
    public func saveSamplePhotoData(_ data: Data) throws -> String {
        guard !data.isEmpty, data.count <= Self.maxPhotoBytes else {
            throw LioSourcingVaultFailure.vaultTooLarge
        }
        let key = try resolveWriteKey()
        let ref = "sample-\(UUID().uuidString.lowercased()).enc"
        let photoAAD = photoAADTag(for: ref)
        let sealed = try AES.GCM.seal(data, using: key, authenticating: photoAAD)
        guard let combined = sealed.combined else {
            throw LioSourcingVaultFailure.unavailable
        }
        try ensureProtectedDirectory(directory)
        try ensureProtectedDirectory(photosDirectoryURL)
        let target = photosDirectoryURL.appending(path: ref)
        try writeProtectedData(combined, to: target)
        return ref
    }

    /// Decrypts a locally stored AES-256-GCM sample photo after validating single-segment path safety.
    public func loadSamplePhotoData(referenceID: String) throws -> Data {
        guard LioSourcingSampleRecord.isValidPhotoReferenceID(referenceID) else {
            throw LioSourcingVaultFailure.invalidRecord
        }
        let target = photosDirectoryURL.appending(path: referenceID)
        guard try existingFileSize(target) != nil, let key = try keys.read() else {
            throw LioSourcingVaultFailure.unavailable
        }
        let bytes = try Data(contentsOf: target)
        do {
            let box = try AES.GCM.SealedBox(combined: bytes)
            return try AES.GCM.open(box, using: key, authenticating: photoAADTag(for: referenceID))
        } catch {
            throw LioSourcingVaultFailure.unavailable
        }
    }

    /// Deletes a single sample photo file (safe single-segment reference check enforced).
    public func deleteSamplePhoto(referenceID: String) throws {
        guard LioSourcingSampleRecord.isValidPhotoReferenceID(referenceID) else {
            throw LioSourcingVaultFailure.invalidRecord
        }
        let target = photosDirectoryURL.appending(path: referenceID)
        if FileManager.default.fileExists(atPath: target.path) {
            try FileManager.default.removeItem(at: target)
        }
    }

    /// Writes a temporary UTF-8 BOM CSV file inside the protected, backup-excluded `Exports/` directory.
    public func writeProtectedCSVExport(_ data: Data) throws -> URL {
        try clearTemporaryExports()
        try ensureProtectedDirectory(directory)
        try ensureProtectedDirectory(exportsDirectoryURL)
        try writeProtectedData(data, to: exportCSVFileURL)
        return exportCSVFileURL
    }

    /// Removes all temporary exported CSV files immediately.
    public func clearTemporaryExports() throws {
        if FileManager.default.fileExists(atPath: exportsDirectoryURL.path) {
            try FileManager.default.removeItem(at: exportsDirectoryURL)
        }
    }

    public func clear() throws {
        let keyRemoval = Result { try keys.remove() }
        let fileRemoval = Result {
            if FileManager.default.fileExists(atPath: vaultFileURL.path) {
                try FileManager.default.removeItem(at: vaultFileURL)
            }
            if FileManager.default.fileExists(atPath: photosDirectoryURL.path) {
                try FileManager.default.removeItem(at: photosDirectoryURL)
            }
            try clearTemporaryExports()
            if FileManager.default.fileExists(atPath: directory.path) {
                let remaining = try FileManager.default.contentsOfDirectory(atPath: directory.path)
                if remaining.isEmpty {
                    try FileManager.default.removeItem(at: directory)
                }
            }
        }
        try keyRemoval.get()
        try fileRemoval.get()
        try requireAbsent()
    }

    public func requireAbsent() throws {
        guard try existingFileSize(vaultFileURL) == nil,
              !FileManager.default.fileExists(atPath: photosDirectoryURL.path),
              !FileManager.default.fileExists(atPath: exportsDirectoryURL.path),
              try keys.read() == nil else {
            throw LioSourcingVaultFailure.unavailable
        }
    }

    private func resolveWriteKey() throws -> SymmetricKey {
        let hasVaultFile = try existingFileSize(vaultFileURL) != nil
        let hasEncryptedPhotos = hasAnyEncryptedPhotos()
        if hasVaultFile || hasEncryptedPhotos {
            guard let stored = try keys.read() else { throw LioSourcingVaultFailure.unavailable }
            return stored
        }
        // Never reuse a stale Keychain key when neither vault ciphertext nor encrypted photos exist.
        try keys.remove()
        return try keys.create()
    }

    private func hasAnyEncryptedPhotos() -> Bool {
        guard let entries = try? FileManager.default.contentsOfDirectory(atPath: photosDirectoryURL.path) else {
            return false
        }
        return !entries.isEmpty
    }

    private func photoAADTag(for ref: String) -> Data {
        var combined = aadTag
        combined.append(Data(".photo.\(ref)".utf8))
        return combined
    }

    private func ensureProtectedDirectory(_ url: URL) throws {
        try FileManager.default.createDirectory(
            at: url,
            withIntermediateDirectories: true,
            attributes: [.posixPermissions: 0o700]
        )
        try excludeFromBackup(url)
    }

    private func writeProtectedData(_ data: Data, to url: URL) throws {
        #if os(iOS)
        try data.write(to: url, options: [.atomic, .completeFileProtection])
        #else
        try data.write(to: url, options: .atomic)
        #endif
        try excludeFromBackup(url)
    }

    private func existingFileSize(_ url: URL) throws -> Int? {
        do {
            let metadata = try url.resourceValues(forKeys: [.isRegularFileKey, .isSymbolicLinkKey, .fileSizeKey])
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
}

/// Observable SwiftUI model for the account-scoped encrypted on-device Sourcing CRM Vault.
///
/// Hard safety invariants:
/// - Fail-closed writes: if `hasLoadError == true`, `upsert`, `delete`, `savePhoto`, and CSV export
///   refuse and throw `.unavailable` so historical ciphertext is NEVER overwritten.
/// - Atomic photo lifecycle: sample photos are encrypted on save only; failed writes roll back newly
///   created photo files, and replaced/removed/deleted record photos are reclaimed immediately.
/// - Export hygiene: temporary CSV files live inside the protected `Exports/` subfolder and are wiped
///   automatically on every mutation, delete, clear, reload, and view dismissal.
@MainActor
@Observable
public final class LioSourcingVaultModel {
    public private(set) var records: [LioSourcingSampleRecord] = []
    public private(set) var hasLoadError: Bool = false
    public private(set) var hasLoaded: Bool = false
    public private(set) var exportedCSVURL: URL?
    public var defaultFXRateCNYPerUSD: Double = LioSourcingSampleRecord.defaultFXRateCNYPerUSD

    private let store: LioSourcingVaultFileStore
    private let isCurrent: @MainActor () -> Bool

    public init(
        store: LioSourcingVaultFileStore,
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
        clearTemporaryCSVExport()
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
    public func upsert(
        _ record: LioSourcingSampleRecord,
        newPhotoData: Data? = nil,
        removeExistingPhoto: Bool = false
    ) throws -> LioSourcingSampleRecord {
        guard isCurrent() else { throw LioSourcingVaultFailure.inactive }
        guard !hasLoadError else { throw LioSourcingVaultFailure.unavailable }

        var updated = record
        updated.updatedAt = Date()
        if removeExistingPhoto && newPhotoData == nil {
            updated.photoReferenceID = nil
        }
        try updated.validate()

        let existingIndex = records.firstIndex(where: { $0.id == updated.id })
        let priorPhotoRef = existingIndex.flatMap { records[$0].photoReferenceID }
        var createdPhotoRef: String?

        if let newPhotoData {
            let ref = try store.saveSamplePhotoData(newPhotoData)
            createdPhotoRef = ref
            updated.photoReferenceID = ref
        }

        var next = records
        if let idx = existingIndex {
            next[idx] = updated
        } else {
            next.insert(updated, at: 0)
        }

        do {
            try store.save(next)
        } catch {
            if let createdPhotoRef {
                try? store.deleteSamplePhoto(referenceID: createdPhotoRef)
            }
            if existingIndex == nil && records.isEmpty {
                try? store.clear()
            }
            throw error
        }

        if let priorPhotoRef,
           priorPhotoRef != updated.photoReferenceID,
           !next.contains(where: { $0.photoReferenceID == priorPhotoRef }) {
            try? store.deleteSamplePhoto(referenceID: priorPhotoRef)
        }

        clearTemporaryCSVExport()
        records = next
        hasLoadError = false
        return updated
    }

    public func delete(id: UUID) throws {
        guard isCurrent() else { throw LioSourcingVaultFailure.inactive }
        guard !hasLoadError else { throw LioSourcingVaultFailure.unavailable }

        let removedPhotoRef = records.first(where: { $0.id == id })?.photoReferenceID
        let next = records.filter { $0.id != id }
        if next.isEmpty {
            try store.clear()
        } else {
            try store.save(next)
            if let removedPhotoRef,
               !next.contains(where: { $0.photoReferenceID == removedPhotoRef }) {
                try? store.deleteSamplePhoto(referenceID: removedPhotoRef)
            }
        }
        clearTemporaryCSVExport()
        records = next
    }

    public func loadPhotoData(referenceID: String) throws -> Data {
        guard isCurrent() else { throw LioSourcingVaultFailure.inactive }
        guard !hasLoadError else { throw LioSourcingVaultFailure.unavailable }
        return try store.loadSamplePhotoData(referenceID: referenceID)
    }

    public func clearAll() throws {
        guard isCurrent() else { throw LioSourcingVaultFailure.inactive }
        try store.clear()
        exportedCSVURL = nil
        records = []
        hasLoadError = false
        hasLoaded = true
    }

    public func exportCSVData() -> Data {
        LioSourcingCSVExporter.exportCSVData(records)
    }

    public func exportCSVString() -> String {
        LioSourcingCSVExporter.exportCSVString(records)
    }

    @discardableResult
    public func prepareTemporaryCSVExport() throws -> URL {
        guard isCurrent() else { throw LioSourcingVaultFailure.inactive }
        guard !hasLoadError, !records.isEmpty else { throw LioSourcingVaultFailure.unavailable }
        let url = try store.writeProtectedCSVExport(exportCSVData())
        exportedCSVURL = url
        return url
    }

    public func clearTemporaryCSVExport() {
        try? store.clearTemporaryExports()
        exportedCSVURL = nil
    }
}

#if os(iOS)
private enum LioSourcingVaultModelKey: EnvironmentKey {
    static let defaultValue: LioSourcingVaultModel? = nil
}

extension EnvironmentValues {
    var lioSourcingVault: LioSourcingVaultModel? {
        get { self[LioSourcingVaultModelKey.self] }
        set { self[LioSourcingVaultModelKey.self] = newValue }
    }
}

public extension View {
    /// Injects the account-scoped encrypted Sourcing CRM Vault into the view hierarchy.
    func lioSourcingVault(_ model: LioSourcingVaultModel?) -> some View {
        environment(\.lioSourcingVault, model)
    }
}
#endif
