import CryptoKit
import Foundation
#if canImport(Security)
import Security
#endif

/// Zero-PII offline travel credential mirror persisted strictly as AES-GCM ciphertext on disk
/// with a device-only Keychain key (Build 110 / B110-3).
/// Never stores plaintext files, passport numbers, payment card PANs, CVVs, or hotel room numbers.
public struct LioOfflineCredentialMirror: Codable, Equatable, Sendable {
    public struct ESIMMirror: Codable, Equatable, Sendable {
        public let orderID: String
        public let supplierName: String
        public let coverageLabel: String
        public let lpaPayload: String

        public init(orderID: String, supplierName: String, coverageLabel: String, lpaPayload: String) {
            self.orderID = orderID
            self.supplierName = supplierName
            self.coverageLabel = coverageLabel
            self.lpaPayload = lpaPayload
        }
    }

    public struct HotelMirror: Codable, Equatable, Sendable {
        public let hotelNameZH: String
        public let hotelNameEN: String?
        public let addressZH: String
        public let checkInDate: String
        public let checkOutDate: String

        public init(hotelNameZH: String, hotelNameEN: String?, addressZH: String, checkInDate: String, checkOutDate: String) {
            self.hotelNameZH = hotelNameZH
            self.hotelNameEN = hotelNameEN
            self.addressZH = addressZH
            self.checkInDate = checkInDate
            self.checkOutDate = checkOutDate
        }
    }

    public struct PickupMirror: Codable, Equatable, Sendable {
        public let flightNumber: String
        public let signNameZH: String
        public let signNameEN: String
        public let arrivalDate: String
        public let arrivalLocalTime: String
        public let nonCNContactMethod: String

        public init(
            flightNumber: String,
            signNameZH: String,
            signNameEN: String,
            arrivalDate: String,
            arrivalLocalTime: String,
            nonCNContactMethod: String
        ) {
            self.flightNumber = flightNumber
            self.signNameZH = signNameZH
            self.signNameEN = signNameEN
            self.arrivalDate = arrivalDate
            self.arrivalLocalTime = arrivalLocalTime
            self.nonCNContactMethod = nonCNContactMethod
        }
    }

    public let version: Int
    public let mirroredAt: Date
    public let offlineLanguagePackReady: Bool
    public let esims: [ESIMMirror]
    public let hotels: [HotelMirror]
    public let pickups: [PickupMirror]

    public init(
        mirroredAt: Date = .now,
        offlineLanguagePackReady: Bool = false,
        esims: [ESIMMirror] = [],
        hotels: [HotelMirror] = [],
        pickups: [PickupMirror] = []
    ) {
        self.version = 1
        self.mirroredAt = mirroredAt
        self.offlineLanguagePackReady = offlineLanguagePackReady
        self.esims = esims
        self.hotels = hotels
        self.pickups = pickups
    }

    public var totalCredentialCount: Int {
        esims.count + hotels.count + pickups.count
    }

    /// Strict PII check before sealing: rejects passport numbers, card PANs, CVVs, and hotel room numbers.
    public func validateZeroPII() throws {
        var fields: [String] = []
        for e in esims {
            fields.append(contentsOf: [e.orderID, e.supplierName, e.coverageLabel, e.lpaPayload])
        }
        for h in hotels {
            fields.append(contentsOf: [h.hotelNameZH, h.hotelNameEN ?? "", h.addressZH, h.checkInDate, h.checkOutDate])
        }
        for p in pickups {
            fields.append(contentsOf: [p.flightNumber, p.signNameZH, p.signNameEN, p.arrivalDate, p.arrivalLocalTime, p.nonCNContactMethod])
        }
        for field in fields where !field.isEmpty {
            if LioWalletPIIGuard.containsForbiddenPII(in: field, forbidRoomNumber: true) {
                throw LioEncryptedVaultError.forbiddenPIIDetected
            }
        }
    }
}

public enum LioEncryptedVaultError: Error, Equatable, Sendable {
    case forbiddenPIIDetected
    case keyUnavailable
    case corruptOrTamperedCiphertext
    case oversizedPayload
    case keychainStatus(Int32)
}

/// Injectable symmetric-key provider (Keychain in production, in-memory in unit tests).
public protocol LioVaultKeyStore: Sendable {
    func readKey(accountScope: String) throws -> SymmetricKey?
    func createKey(accountScope: String) throws -> SymmetricKey
    func removeKey(accountScope: String) throws
}

#if os(iOS)
/// Device-only Keychain key provider (`kSecAttrAccessibleWhenUnlockedThisDeviceOnly`, never synced to iCloud).
public struct LioKeychainVaultKeyStore: LioVaultKeyStore {
    private let service: String

    public init(service: String = "space.go2china.offline-credential-vault.v1") {
        self.service = service
    }

    public func readKey(accountScope: String) throws -> SymmetricKey? {
        var query = baseQuery(accountScope: accountScope)
        query[kSecReturnData as String] = true
        query[kSecMatchLimit as String] = kSecMatchLimitOne
        var result: CFTypeRef?
        let status = SecItemCopyMatching(query as CFDictionary, &result)
        if status == errSecItemNotFound { return nil }
        guard status == errSecSuccess, let data = result as? Data, data.count == 32 else {
            throw LioEncryptedVaultError.keychainStatus(status)
        }
        return SymmetricKey(data: data)
    }

    public func createKey(accountScope: String) throws -> SymmetricKey {
        try removeKey(accountScope: accountScope)
        let key = SymmetricKey(size: .bits256)
        var query = baseQuery(accountScope: accountScope)
        query[kSecValueData as String] = key.withUnsafeBytes { Data($0) }
        query[kSecAttrAccessible as String] = kSecAttrAccessibleWhenUnlockedThisDeviceOnly
        let status = SecItemAdd(query as CFDictionary, nil)
        guard status == errSecSuccess else {
            throw LioEncryptedVaultError.keychainStatus(status)
        }
        return key
    }

    public func removeKey(accountScope: String) throws {
        let status = SecItemDelete(baseQuery(accountScope: accountScope) as CFDictionary)
        guard status == errSecSuccess || status == errSecItemNotFound else {
            throw LioEncryptedVaultError.keychainStatus(status)
        }
    }

    private func baseQuery(accountScope: String) -> [String: Any] {
        [
            kSecClass as String: kSecClassGenericPassword,
            kSecAttrService as String: service,
            kSecAttrAccount as String: accountScope,
            kSecAttrSynchronizable as String: false,
        ]
    }
}
#endif

/// Off-main-actor serial AES-GCM vault storing encrypted offline credential mirrors with zero plaintext on disk.
public actor LioEncryptedOfflineVault {
    public static let fileName = "offline-credentials.aesgcm"
    public static let maximumCiphertextBytes = 512_000

    private let directory: URL
    private let accountScope: String
    private let keyStore: any LioVaultKeyStore

    public init(directory: URL, accountScope: String, keyStore: any LioVaultKeyStore) {
        self.directory = directory
        self.accountScope = accountScope
        self.keyStore = keyStore
    }

    public var ciphertextFileURL: URL {
        directory.appendingPathComponent(Self.fileName, isDirectory: false)
    }

    private var aad: Data {
        Data("g2c.offline.vault.v1:\(accountScope)".utf8)
    }

    public func save(_ mirror: LioOfflineCredentialMirror) throws {
        try mirror.validateZeroPII()
        let encoder = JSONEncoder()
        encoder.dateEncodingStrategy = .iso8601
        let plaintext = try encoder.encode(mirror)
        let key: SymmetricKey
        if let existing = try keyStore.readKey(accountScope: accountScope) {
            key = existing
        } else {
            key = try keyStore.createKey(accountScope: accountScope)
        }
        let sealed = try AES.GCM.seal(plaintext, using: key, authenticating: aad)
        guard let combined = sealed.combined, combined.count <= Self.maximumCiphertextBytes else {
            throw LioEncryptedVaultError.oversizedPayload
        }
        try FileManager.default.createDirectory(
            at: directory,
            withIntermediateDirectories: true,
            attributes: [.posixPermissions: 0o700]
        )
        var dirURL = directory
        var values = URLResourceValues()
        values.isExcludedFromBackup = true
        try? dirURL.setResourceValues(values)

        let fileURL = ciphertextFileURL
        #if os(iOS)
        try combined.write(to: fileURL, options: [.atomic, .completeFileProtection])
        #else
        try combined.write(to: fileURL, options: .atomic)
        #endif
        var mutableFile = fileURL
        try? mutableFile.setResourceValues(values)
    }

    public func load() throws -> LioOfflineCredentialMirror? {
        let fileURL = ciphertextFileURL
        guard FileManager.default.fileExists(atPath: fileURL.path) else {
            return nil
        }
        let combined = try Data(contentsOf: fileURL)
        guard combined.count <= Self.maximumCiphertextBytes else {
            throw LioEncryptedVaultError.oversizedPayload
        }
        guard let key = try keyStore.readKey(accountScope: accountScope) else {
            throw LioEncryptedVaultError.keyUnavailable
        }
        do {
            let box = try AES.GCM.SealedBox(combined: combined)
            let plaintext = try AES.GCM.open(box, using: key, authenticating: aad)
            let decoder = JSONDecoder()
            decoder.dateDecodingStrategy = .iso8601
            let decoded = try decoder.decode(LioOfflineCredentialMirror.self, from: plaintext)
            try decoded.validateZeroPII()
            return decoded
        } catch let error as LioEncryptedVaultError {
            throw error
        } catch {
            throw LioEncryptedVaultError.corruptOrTamperedCiphertext
        }
    }

    /// Atomically removes both ciphertext file and device Keychain key (logout / account erasure).
    public func clear() throws {
        let fileURL = ciphertextFileURL
        if FileManager.default.fileExists(atPath: fileURL.path) {
            try FileManager.default.removeItem(at: fileURL)
        }
        try keyStore.removeKey(accountScope: accountScope)
    }
}

/// Helper building a sanitized `LioOfflineCredentialMirror` from a live `LioTravelWalletSnapshot`.
extension LioOfflineCredentialMirror {
    static func fromWalletSnapshot(
        _ snapshot: LioTravelWalletSnapshot,
        languagePackReady: Bool,
        now: Date = .now
    ) -> LioOfflineCredentialMirror {
        let safeESIMs = snapshot.esims
            .filter { $0.isPrivacySafe && $0.status.isConfirmed }
            .map {
                ESIMMirror(
                    orderID: $0.orderID,
                    supplierName: $0.supplierName,
                    coverageLabel: $0.coverageLabel,
                    lpaPayload: $0.lpaPayload
                )
            }
        let safeHotels = snapshot.hotels
            .filter { $0.isPrivacySafe }
            .compactMap { hotel -> HotelMirror? in
                guard let nameZH = LioTripPublicShowCardSanitizer.sanitizePublicText(hotel.hotelNameZH),
                      let addrZH = LioTripPublicShowCardSanitizer.sanitizePublicText(hotel.addressZH) else {
                    return nil
                }
                return HotelMirror(
                    hotelNameZH: nameZH,
                    hotelNameEN: LioTripPublicShowCardSanitizer.sanitizePublicText(hotel.hotelNameEN),
                    addressZH: addrZH,
                    checkInDate: hotel.checkInDate,
                    checkOutDate: hotel.checkOutDate
                )
            }
        let safePickups = snapshot.pickups
            .filter { $0.isPrivacySafe }
            .map {
                PickupMirror(
                    flightNumber: $0.flightNumber,
                    signNameZH: $0.signNameZH,
                    signNameEN: $0.signNameEN,
                    arrivalDate: $0.arrivalDate,
                    arrivalLocalTime: $0.arrivalLocalTime,
                    nonCNContactMethod: $0.nonCNContactMethod
                )
            }
        return LioOfflineCredentialMirror(
            mirroredAt: now,
            offlineLanguagePackReady: languagePackReady,
            esims: safeESIMs,
            hotels: safeHotels,
            pickups: safePickups
        )
    }
}
