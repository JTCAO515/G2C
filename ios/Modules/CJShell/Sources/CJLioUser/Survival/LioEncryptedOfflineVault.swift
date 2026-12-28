import CryptoKit
import Foundation
#if canImport(Security)
import Security
#endif

/// Strict NFKC + zero-width/format-stripped + homoglyph-aware PII detector shared across
/// `LioEncryptedOfflineVault` and `LioChinaReadyT72Rules` (Build 110 / B110-3).
/// Aligns with `LioLiveActivityPrivacyGuard` + `LioWalletPIIGuard` and blocks fullwidth passports/rooms,
/// phone numbers (+86/+1/11-digit CN), 18-digit Chinese IDs, emails, and Chinese floor/room expressions.
public enum LioStrictPIIScanner {
    private static let extraChineseRoomPatterns: [NSRegularExpression] = {
        func compile(_ pattern: String) -> NSRegularExpression {
            try! NSRegularExpression(pattern: pattern, options: [.caseInsensitive])
        }
        return [
            // 8-language room / suite / apt / unit labels (EN, ZH, JA, KO, FR, ES, RU, DE).
            compile(#"(?:\b(?:room|rm|suite|ste|apt|apartment|unit|chambre|habitaci[oó]n|hab|cuarto|zimmer|wohnung)\b|房间(?:号(?:码)?)?|房号|客房号?|客室(?:番号)?|号室|객실\s*(?:번호)?|호실|комната|номер)\s*(?:no\.?|nr\.?|num(?:ber)?|#|号(?:码)?|番号|번호|номер)?\s*(?:为|是)?\s*[:：#.=\-]?\s*[A-Z]?-?[0-9]{1,5}(?:-[0-9]{1,4})?[A-Z]?"#),
            // Chinese floor + room combinations: "12楼808", "12层808室", "12F 808", "B1层203"
            compile(#"(?:[A-Z]?\d{1,3})\s*(?:楼|层|F)\s*[-#]?\s*\d{2,5}[A-Z]?(?:\s*(?:室|房|号房|号室))?"#),
            // Alphanumeric room suffix (explicit room/unit suffixes; never matches street "延安中路1218号"):
            compile(#"(?<![0-9A-Za-z])\d{2,5}[A-Z]?\s*(?:室|号室|号房|房(?:间)?|호실?)(?![0-9A-Za-z])"#),
            // Explicit Chinese room labels with verbs: "房号为808", "房间是1208A", "客房号：305"
            compile(#"(?:房号|房间号|客房号|房间|客房|套房号?)\s*(?:为|是|:|：|#|=|\-)?\s*[A-Z]?-?\d{1,5}[A-Z]?"#),
            // Numero sign + room digits: "№ 808", "No.808室"
            compile(#"(?:№)\s*[A-Z]?-?\d{2,5}[A-Z]?"#),
            compile(#"(?:\bNo\.?)\s*[A-Z]?-?\d{2,5}[A-Z]?\s*(?:室|房|(?:room|rm)\b)"#),
        ]
    }()

    private static func unifyDashes(_ text: String) -> String {
        var out = ""
        out.reserveCapacity(text.count)
        for scalar in text.unicodeScalars {
            switch scalar.value {
            case 0x2010, 0x2011, 0x2012, 0x2013, 0x2014, 0x2015, 0x2212, 0xFE58, 0xFE63, 0xFF0D:
                out.append("-")
            default:
                out.unicodeScalars.append(scalar)
            }
        }
        return out
    }

    /// Produces normalized scanning variants: whitespace/zero-width stripped, NFKC folded, and dash unified.
    public static func normalizedVariants(for raw: String) -> [String] {
        let stripped = LioLiveActivityPrivacyGuard.normalizeWhitespace(raw)
        guard !stripped.isEmpty else { return [] }
        let nfkc = unifyDashes(stripped.precomposedStringWithCompatibilityMapping)
        let compact = nfkc.replacingOccurrences(of: " ", with: "")
        var variants: [String] = []
        for candidate in [stripped, nfkc, compact] where !candidate.isEmpty {
            if !variants.contains(candidate) {
                variants.append(candidate)
            }
        }
        return variants
    }

    public static func containsForbiddenPII(_ raw: String, allowStreetNumberSuffix: Bool = true) -> Bool {
        let variants = normalizedVariants(for: raw)
        guard !variants.isEmpty else { return false }
        for variant in variants {
            let liveCategories = LioLiveActivityPrivacyGuard.matchedCategories(in: variant)
            for category in liveCategories {
                if category == .hotelRoom && allowStreetNumberSuffix {
                    // Live Activity rejects bare street numbers like "延安中路1218号"; for hotel
                    // address mirrors we enforce explicit room/floor/suite detection below instead.
                    continue
                }
                return true
            }
            if LioWalletPIIGuard.containsForbiddenPII(in: variant, forbidRoomNumber: true) {
                return true
            }
            let range = NSRange(variant.startIndex..<variant.endIndex, in: variant)
            for regex in extraChineseRoomPatterns {
                if regex.firstMatch(in: variant, options: [], range: range) != nil {
                    return true
                }
            }
        }
        return false
    }
}

/// Zero-PII offline travel credential mirror persisted strictly as per-account AES-GCM ciphertext on disk
/// with a device-only Keychain key (Build 110 / B110-3).
/// Never stores plaintext files, passport numbers, national IDs, phones, emails, payment card PANs, CVVs, or room numbers.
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

    /// Strict NFKC + zero-width-aware PII check before sealing:
    /// rejects passports, Chinese IDs, phones, emails, payment card PANs, CVVs, and hotel room numbers.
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
            if LioStrictPIIScanner.containsForbiddenPII(field) {
                throw LioEncryptedVaultError.forbiddenPIIDetected
            }
        }
    }
}

public enum LioEncryptedVaultError: Error, Equatable, Sendable {
    case invalidAccountScope
    case forbiddenPIIDetected
    case keyUnavailable
    case corruptOrTamperedCiphertext
    case oversizedPayload
    case backupExclusionFailed
    case keychainStatus(Int32)
}

/// Injectable symmetric-key provider (Keychain in production, in-memory in unit tests).
public protocol LioVaultKeyStore: Sendable {
    func readKey(accountScope: String) throws -> SymmetricKey?
    func createKey(accountScope: String) throws -> SymmetricKey
    func removeKey(accountScope: String) throws
    /// Removes ALL vault keys across all accounts (used on sign-out / account erasure).
    func removeAllKeys() throws
}

#if os(iOS)
/// Device-only Keychain key provider (`kSecAttrAccessibleWhenUnlockedThisDeviceOnly`, never synced to iCloud).
public struct LioKeychainVaultKeyStore: LioVaultKeyStore {
    public static let defaultService = "space.go2china.offline-credential-vault.v1"
    private let service: String

    public init(service: String = LioKeychainVaultKeyStore.defaultService) {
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

    public func removeAllKeys() throws {
        let query: [String: Any] = [
            kSecClass as String: kSecClassGenericPassword,
            kSecAttrService as String: service,
            kSecAttrSynchronizable as String: false,
        ]
        let status = SecItemDelete(query as CFDictionary)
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

/// Off-main-actor serial AES-GCM vault storing strictly per-account encrypted offline credential mirrors
/// (`offline-credentials.<sha16(accountScope)>.aesgcm`) with zero plaintext on disk and fail-closed backup exclusion.
public actor LioEncryptedOfflineVault {
    public static let directoryName = "G2COfflineVault"
    public static let legacyFileName = "offline-credentials.aesgcm"
    public static let maximumCiphertextBytes = 512_000

    private let directory: URL
    private let accountScope: String
    private let keyStore: any LioVaultKeyStore

    public init(directory: URL, accountScope: String, keyStore: any LioVaultKeyStore) {
        self.directory = directory
        self.accountScope = accountScope.trimmingCharacters(in: .whitespacesAndNewlines)
        self.keyStore = keyStore
    }

    public static func defaultDirectory() -> URL {
        let base = FileManager.default.urls(for: .applicationSupportDirectory, in: .userDomainMask).first
            ?? FileManager.default.temporaryDirectory
        return base.appendingPathComponent(directoryName, isDirectory: true)
    }

    /// Per-account isolated filename derived from `SHA256(accountScope)` so accounts never overwrite each other.
    public static func fileName(for accountScope: String) -> String {
        let digest = SHA256.hash(data: Data("g2c.offline.vault.file.v1:\(accountScope)".utf8))
        let hex16 = digest.prefix(8).map { String(format: "%02x", $0) }.joined()
        return "offline-credentials.\(hex16).aesgcm"
    }

    public var ciphertextFileURL: URL {
        directory.appendingPathComponent(Self.fileName(for: accountScope), isDirectory: false)
    }

    private var aad: Data {
        Data("g2c.offline.vault.v1:\(accountScope)".utf8)
    }

    public func save(_ mirror: LioOfflineCredentialMirror) throws {
        guard !accountScope.isEmpty else {
            throw LioEncryptedVaultError.invalidAccountScope
        }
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
        do {
            try dirURL.setResourceValues(values)
        } catch {
            throw LioEncryptedVaultError.backupExclusionFailed
        }

        let fileURL = ciphertextFileURL
        #if os(iOS)
        try combined.write(to: fileURL, options: [.atomic, .completeFileProtection])
        #else
        try combined.write(to: fileURL, options: .atomic)
        #endif
        var mutableFile = fileURL
        do {
            try mutableFile.setResourceValues(values)
        } catch {
            try? FileManager.default.removeItem(at: fileURL)
            throw LioEncryptedVaultError.backupExclusionFailed
        }
    }

    public func load() throws -> LioOfflineCredentialMirror? {
        guard !accountScope.isEmpty else {
            throw LioEncryptedVaultError.invalidAccountScope
        }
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

    /// Cryptographic erasure first: deletes the Keychain key BEFORE removing the ciphertext file
    /// so even a filesystem failure can never leave an orphaned live key behind.
    public func clear() throws {
        var firstError: Error?
        if !accountScope.isEmpty {
            do {
                try keyStore.removeKey(accountScope: accountScope)
            } catch {
                firstError = error
            }
        }
        let fileURL = ciphertextFileURL
        if FileManager.default.fileExists(atPath: fileURL.path) {
            do {
                try FileManager.default.removeItem(at: fileURL)
            } catch {
                if firstError == nil { firstError = error }
            }
        }
        if let firstError {
            throw firstError
        }
    }

    /// Deletes ALL vault keys under the service FIRST, then deletes ALL encrypted mirror files
    /// (both per-account `offline-credentials.<sha16>.aesgcm` and any legacy `offline-credentials.aesgcm`).
    /// Used on sign-out, account switch, and account deletion cleanup.
    public static func clearAll(
        directory: URL = defaultDirectory(),
        keyStore: any LioVaultKeyStore
    ) throws {
        var firstError: Error?
        do {
            try keyStore.removeAllKeys()
        } catch {
            firstError = error
        }
        let fm = FileManager.default
        if fm.fileExists(atPath: directory.path) {
            do {
                let contents = try fm.contentsOfDirectory(at: directory, includingPropertiesForKeys: nil)
                for item in contents {
                    let name = item.lastPathComponent
                    if name == legacyFileName || (name.hasPrefix("offline-credentials.") && name.hasSuffix(".aesgcm")) {
                        do {
                            try fm.removeItem(at: item)
                        } catch {
                            if firstError == nil { firstError = error }
                        }
                    }
                }
            } catch {
                if firstError == nil { firstError = error }
            }
        }
        if let firstError {
            throw firstError
        }
    }

    /// Lifecycle hook invoked on sign-out and account deletion inside `CJShell`.
    public static func clearDefaultStorageForLifecycle() throws {
        #if os(iOS)
        try clearAll(directory: defaultDirectory(), keyStore: LioKeychainVaultKeyStore())
        #else
        struct NoOpMacKeyStore: LioVaultKeyStore {
            func readKey(accountScope: String) throws -> SymmetricKey? { nil }
            func createKey(accountScope: String) throws -> SymmetricKey { SymmetricKey(size: .bits256) }
            func removeKey(accountScope: String) throws {}
            func removeAllKeys() throws {}
        }
        try clearAll(directory: defaultDirectory(), keyStore: NoOpMacKeyStore())
        #endif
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
            .filter {
                $0.isPrivacySafe && $0.status.isConfirmed
                    && !LioStrictPIIScanner.containsForbiddenPII($0.lpaPayload)
            }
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
                guard !LioStrictPIIScanner.containsForbiddenPII(hotel.hotelNameZH),
                      !LioStrictPIIScanner.containsForbiddenPII(hotel.addressZH),
                      let nameZH = LioTripPublicShowCardSanitizer.sanitizePublicText(hotel.hotelNameZH),
                      let addrZH = LioTripPublicShowCardSanitizer.sanitizePublicText(hotel.addressZH) else {
                    return nil
                }
                let safeEN: String?
                if let en = hotel.hotelNameEN, !LioStrictPIIScanner.containsForbiddenPII(en) {
                    safeEN = LioTripPublicShowCardSanitizer.sanitizePublicText(en)
                } else {
                    safeEN = nil
                }
                return HotelMirror(
                    hotelNameZH: nameZH,
                    hotelNameEN: safeEN,
                    addressZH: addrZH,
                    checkInDate: hotel.checkInDate,
                    checkOutDate: hotel.checkOutDate
                )
            }
        let safePickups = snapshot.pickups
            .filter {
                $0.isPrivacySafe
                    && !LioStrictPIIScanner.containsForbiddenPII($0.signNameZH)
                    && !LioStrictPIIScanner.containsForbiddenPII($0.signNameEN)
                    && !LioStrictPIIScanner.containsForbiddenPII($0.nonCNContactMethod)
            }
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
