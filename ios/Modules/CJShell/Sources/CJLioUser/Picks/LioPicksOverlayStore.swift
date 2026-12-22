import CJStrictJSON
import CryptoKit
import Foundation
import Observation
#if canImport(Darwin)
import Darwin
#elseif canImport(Glibc)
import Glibc
#endif

/// Independent Build >= 105 signed city feed store (`g2c.content.picks.1`).
///
/// Isolation boundaries (`DEC-04` & `DEC-05`):
/// - Separate feed schema (`g2c.content.picks.1`) from Build 103's `g2c.content.1`.
/// - Separate cache directory (`G2CPicksContent/b<build>/<city>`) with `0o700` and backup exclusion.
/// - Rejects Build 103's public key and any `min_build < 105` or `build < min_build`.
/// - Fails closed by default: until a Build >= 105 public key is configured, zero network calls run
///   and zero unsigned or cached content is admitted.
@MainActor @Observable
final class LioPicksOverlayStore {
    nonisolated static let schemaVersion = "g2c.content.picks.1"
    nonisolated static let minimumSupportedBuild = 105
    nonisolated static let maxEnvelopeBytes = 1_500_000
    nonisolated static let maxOverlayBytes = LioPicksOverlay.maxBytes
    nonisolated static let maxRevision = 2_147_483_647
    nonisolated static let maxLifetimeSeconds: Int64 = 30 * 86_400
    nonisolated static let maxIssuedAt: Int64 = 1 << 62
    nonisolated static let forbiddenBuild103PublicKeyBase64 = "KWF5UnEtWRD0n9z+ODL/1HuvmnT6tR9HxtqPQ/dvDV8="
    nonisolated static let forbiddenBuild103PublicKey = Data(base64Encoded: forbiddenBuild103PublicKeyBase64)!
    /// Production Build >= 105 public key is intentionally unset until generated offline.
    nonisolated static let defaultPublicKeyBase64: String? = nil
    nonisolated static let cacheFolderName = "G2CPicksContent"

    typealias Fetch = @Sendable (URL, Int) async throws -> Data

    enum Failure: Error, Equatable, Sendable {
        case notConfigured
        case unsupportedBuild
        case invalidPublicKey
        case forbiddenBuild103Key
        case invalidOrigin
        case unknownCity
        case tooLarge
        case invalidJSON
        case missingField
        case unexpectedKey
        case invalidManifest
        case unsupportedSchema
        case cityMismatch
        case invalidRevision
        case invalidMinBuild
        case buildTooOld
        case invalidLifetime
        case expiredOrNotYetValid
        case revisionRollback
        case invalidDigest
        case invalidBase64
        case digestMismatch
        case invalidSignature
        case invalidOverlay(LioPicksOverlay.DecodeError)
        case placeCityMismatch
        case storage
    }

    struct Manifest: Equatable, Sendable {
        let schema: String
        let city: String
        let revision: Int
        let minBuild: Int
        let issuedAt: Int64
        let expiresAt: Int64
        let payloadSHA256: String

        nonisolated func isValid(at date: Date) -> Bool {
            guard let now = LioPicksOverlayStore.epochSeconds(from: date) else { return false }
            return issuedAt <= now && now < expiresAt
        }

        /// Produces canonical UTF-8 JSON bytes matching `picks_protocol.canonical_manifest_bytes`.
        nonisolated func canonicalBytes() -> Data {
            let text = "{"
                + "\"city\":" + LioPicksOverlayStore.jsonStringLiteral(city)
                + ",\"expires_at\":\(expiresAt)"
                + ",\"issued_at\":\(issuedAt)"
                + ",\"min_build\":\(minBuild)"
                + ",\"\(LioPicksOverlayStore.payloadDigestKey)\":" + LioPicksOverlayStore.jsonStringLiteral(payloadSHA256)
                + ",\"revision\":\(revision)"
                + ",\"schema\":" + LioPicksOverlayStore.jsonStringLiteral(schema)
                + "}"
            return Data(text.utf8)
        }
    }

    struct VerifiedEnvelope: Equatable, Sendable {
        let manifest: Manifest
        let overlay: LioPicksOverlay
        let rawEnvelope: Data
    }

    enum Adoption: Equatable, Sendable {
        case adopted(Int)
        case unchanged(Int)
    }

    private struct FloorRecord: Equatable, Sendable {
        let revision: Int
        let sha256: String

        func encoded() -> Data {
            Data("{\"revision\":\(revision),\"sha256\":\"\(sha256)\"}".utf8)
        }

        static func decode(from data: Data) throws -> FloorRecord {
            var reader = StrictJSONReader<FloorPolicy>(bytes: Array(data))
            let document: StrictJSONValue
            do {
                document = try reader.document()
            } catch {
                throw Failure.storage
            }
            guard case let .object(obj) = document, Set(obj.keys) == ["revision", "sha256"] else {
                throw Failure.storage
            }
            guard let revision = try? LioPicksOverlayStore.parseInt(obj["revision"], in: 1...LioPicksOverlayStore.maxRevision),
                  case let .string(digest) = obj["sha256"],
                  LioPicksOverlayStore.isHex64(digest) else {
                throw Failure.storage
            }
            return FloorRecord(revision: revision, sha256: digest)
        }
    }

    private enum EnvelopePolicy: StrictJSONPolicy {
        static let failure = LioPicksOverlayStore.Failure.invalidJSON
        static let maximumDepth = 6
        static let requiresObjectRoot = true
    }

    private enum FloorPolicy: StrictJSONPolicy {
        static let failure = LioPicksOverlayStore.Failure.storage
        static let maximumDepth = 2
        static let requiresObjectRoot = true
    }

    private enum EnvelopeKey: String, CaseIterable {
        case manifest
        case payload
        case signature
    }

    nonisolated private static let envelopeKeys = Set(EnvelopeKey.allCases.map(\.rawValue))
    nonisolated private static let payloadDigestKey = EnvelopeKey.payload.rawValue + "_sha256"
    nonisolated private static let manifestKeys: Set<String> = [
        "schema", "city", "revision", "min_build", "issued_at", "expires_at", payloadDigestKey
    ]
    private static let envelopeFilename = "envelope.json"
    private static let floorFilename = "floor.json"
    private static let maxFloorBytes = 256

    static let unconfigured = LioPicksOverlayStore()

    private let rootDirectory: URL
    private let build: Int
    private let signingKey: Curve25519.Signing.PublicKey?
    private let disabledReason: Failure?
    private let origin: URL?
    private let baseCatalog: LioPlaceCatalog
    private let fetch: Fetch?
    private let clock: () -> Date
    private var installed: [String: VerifiedEnvelope] = [:]
    private var managedCities: Set<String> = []

    var isConfigured: Bool { disabledReason == nil && signingKey != nil }
    var canRefresh: Bool { isConfigured && origin != nil && fetch != nil }
    var configurationFailure: Failure? { disabledReason }
    var currentDate: Date { clock() }

    nonisolated static var defaultDirectory: URL {
        URL.applicationSupportDirectory.appending(path: cacheFolderName, directoryHint: .isDirectory)
    }

    nonisolated static func currentAppBuild(bundle: Bundle = .main) -> Int {
        guard let raw = bundle.object(forInfoDictionaryKey: "CFBundleVersion") as? String,
              let parsed = Int(raw.trimmingCharacters(in: .whitespacesAndNewlines)),
              parsed > 0 else {
            return 0
        }
        return parsed
    }

    /// Default fail-closed initializer: no public key, no origin, no network transport.
    init() {
        self.rootDirectory = Self.defaultDirectory
        self.build = Self.currentAppBuild()
        self.signingKey = nil
        self.disabledReason = .notConfigured
        self.origin = nil
        self.baseCatalog = .current
        self.fetch = nil
        self.clock = Date.init
    }

    /// Configurable store initializer. Invalid builds (< 105), missing keys, malformed keys,
    /// Build 103's key, or disallowed origins leave the store fail-closed without throwing or fetching.
    init(
        directory: URL = defaultDirectory,
        build: Int = currentAppBuild(),
        publicKey: Data?,
        origin: URL? = nil,
        baseCatalog: LioPlaceCatalog = .current,
        fetch: Fetch? = nil,
        clock: @escaping () -> Date = Date.init
    ) {
        self.rootDirectory = directory
        self.build = build
        self.origin = origin
        self.baseCatalog = baseCatalog
        self.fetch = fetch
        self.clock = clock

        guard build >= Self.minimumSupportedBuild else {
            self.signingKey = nil
            self.disabledReason = .unsupportedBuild
            return
        }
        guard let publicKey else {
            self.signingKey = nil
            self.disabledReason = .notConfigured
            return
        }
        do {
            let key = try Self.validatedPublicKey(publicKey)
            if let origin, !Self.isAllowedOrigin(origin) {
                self.signingKey = nil
                self.disabledReason = .invalidOrigin
            } else {
                self.signingKey = key
                self.disabledReason = nil
            }
        } catch let failure as Failure {
            self.signingKey = nil
            self.disabledReason = failure
        } catch {
            self.signingKey = nil
            self.disabledReason = .invalidPublicKey
        }
    }

    // MARK: - Pure Verification

    nonisolated static func validatedPublicKey(_ data: Data) throws -> Curve25519.Signing.PublicKey {
        guard data.count == 32 else { throw Failure.invalidPublicKey }
        guard data != forbiddenBuild103PublicKey else { throw Failure.forbiddenBuild103Key }
        do {
            let key = try Curve25519.Signing.PublicKey(rawRepresentation: data)
            guard key.rawRepresentation != forbiddenBuild103PublicKey else { throw Failure.forbiddenBuild103Key }
            return key
        } catch let failure as Failure {
            throw failure
        } catch {
            throw Failure.invalidPublicKey
        }
    }

    nonisolated static func isAllowedOrigin(_ origin: URL) -> Bool {
        guard let parts = URLComponents(url: origin, resolvingAgainstBaseURL: false),
              let scheme = parts.scheme?.lowercased(),
              let host = parts.host?.lowercased(), !host.isEmpty,
              parts.user == nil, parts.password == nil,
              parts.query == nil, parts.fragment == nil,
              parts.path.isEmpty || parts.path == "/" else {
            return false
        }
        if scheme == "https" { return true }
        return scheme == "http" && ["localhost", "127.0.0.1", "[::1]"].contains(host)
    }

    nonisolated static func verifyEnvelope(
        _ data: Data,
        publicKey: Data,
        city: String,
        build: Int,
        now: Date = .now,
        minRevision: Int = 1,
        catalog: LioPlaceCatalog = .current
    ) throws -> VerifiedEnvelope {
        guard build >= minimumSupportedBuild else { throw Failure.unsupportedBuild }
        let key = try validatedPublicKey(publicKey)
        return try verifyEnvelope(
            data,
            signingKey: key,
            city: city,
            build: build,
            now: now,
            minRevision: minRevision,
            catalog: catalog
        )
    }

    nonisolated private static func verifyEnvelope(
        _ data: Data,
        signingKey: Curve25519.Signing.PublicKey,
        city: String,
        build: Int,
        now: Date,
        minRevision: Int,
        catalog: LioPlaceCatalog
    ) throws -> VerifiedEnvelope {
        guard build >= minimumSupportedBuild else { throw Failure.unsupportedBuild }
        guard signingKey.rawRepresentation != forbiddenBuild103PublicKey else { throw Failure.forbiddenBuild103Key }
        let cityPlaceIDs = try validateCity(city, in: catalog)
        guard !data.isEmpty, data.count <= maxEnvelopeBytes else { throw Failure.tooLarge }

        var reader = StrictJSONReader<EnvelopePolicy>(bytes: Array(data))
        let root: StrictJSONValue
        do {
            root = try reader.document()
        } catch {
            throw Failure.invalidJSON
        }
        guard case let .object(outer) = root else { throw Failure.invalidJSON }
        guard Set(outer.keys) == envelopeKeys else {
            throw envelopeKeys.isSubset(of: outer.keys) ? Failure.unexpectedKey : Failure.missingField
        }

        let manifest = try parseManifest(
            outer[EnvelopeKey.manifest.rawValue],
            expectedCity: city,
            build: build,
            now: now,
            minRevision: minRevision,
            catalog: catalog
        )
        let decodedBody = try decodeStrictBase64(outer[EnvelopeKey.payload.rawValue])
        let signature = try decodeStrictBase64(outer[EnvelopeKey.signature.rawValue])
        guard !decodedBody.isEmpty, decodedBody.count <= maxOverlayBytes else { throw Failure.tooLarge }
        guard signature.count == 64 else { throw Failure.invalidSignature }
        guard sha256Hex(decodedBody) == manifest.payloadSHA256 else { throw Failure.digestMismatch }
        guard signingKey.isValidSignature(signature, for: manifest.canonicalBytes()) else {
            throw Failure.invalidSignature
        }

        let overlay: LioPicksOverlay
        do {
            overlay = try LioPicksOverlay.decode(from: decodedBody)
        } catch let error as LioPicksOverlay.DecodeError {
            throw Failure.invalidOverlay(error)
        } catch {
            throw Failure.invalidOverlay(.invalidJSON)
        }
        for placeID in overlay.entries.keys {
            guard cityPlaceIDs.contains(placeID) else { throw Failure.placeCityMismatch }
        }
        return VerifiedEnvelope(manifest: manifest, overlay: overlay, rawEnvelope: data)
    }

    // MARK: - Store State & Cache Operations

    /// Returns the currently loaded, verified, non-expired overlay for `city`, or `nil`.
    func verifiedOverlay(for city: String, asOf date: Date? = nil) -> LioPicksOverlay? {
        guard isConfigured, let snapshot = installed[city], snapshot.manifest.isValid(at: date ?? clock()) else {
            return nil
        }
        return snapshot.overlay
    }

    /// Returns the verified non-expired revision for `city`, or `nil`.
    func revision(for city: String, asOf date: Date? = nil) -> Int? {
        guard isConfigured, let snapshot = installed[city], snapshot.manifest.isValid(at: date ?? clock()) else {
            return nil
        }
        return snapshot.manifest.revision
    }

    /// Pure non-throwing overlay lookup with fallback (never returns expired verified badges).
    func overlay(for city: String, fallback: LioPicksOverlay = .empty, asOf date: Date? = nil) -> LioPicksOverlay {
        verifiedOverlay(for: city, asOf: date) ?? fallback
    }

    /// Merges currently installed, verified, non-expired city overlay(s) onto `base`.
    /// Entries belonging to an active city are replaced as a whole so revocations take effect immediately.
    /// Once a city has been taken over by the signed feed (in memory or via on-disk cache traces),
    /// missing, expired, corrupted, or `recheck()`-dropped snapshots strip that city's entries from
    /// `base` rather than falling back and resurrecting revoked badges.
    func mergedOverlay(with base: LioPicksOverlay, city: String? = nil, asOf date: Date? = nil) -> LioPicksOverlay {
        guard isConfigured else { return base }
        let checkDate = date ?? clock()
        let cities: [String]
        if let city {
            cities = [city]
        } else {
            cities = Array(managedCities.union(installed.keys).union(diskManagedCities())).sorted()
        }
        var mergedEntries = base.entries
        var latestDay = base.generatedOn
        var changed = false
        for targetCity in cities {
            guard let cityIDs = try? Self.validateCity(targetCity, in: baseCatalog) else {
                continue
            }
            if let snapshot = installed[targetCity], snapshot.manifest.isValid(at: checkDate) {
                changed = true
                for id in cityIDs {
                    mergedEntries.removeValue(forKey: id)
                }
                for (placeID, entry) in snapshot.overlay.entries where cityIDs.contains(placeID) {
                    mergedEntries[placeID] = entry
                }
                if let day = snapshot.overlay.generatedOn {
                    if let current = latestDay {
                        latestDay = max(current, day)
                    } else {
                        latestDay = day
                    }
                }
            } else if managedCities.contains(targetCity)
                || installed[targetCity] != nil
                || hasSignedCacheTrace(for: targetCity) {
                var removedAny = false
                for id in cityIDs {
                    if mergedEntries.removeValue(forKey: id) != nil {
                        removedAny = true
                    }
                }
                if removedAny {
                    changed = true
                }
            }
        }
        guard changed else { return base }
        return LioPicksOverlay(generatedOn: latestDay, entries: mergedEntries)
    }

    /// Drops any expired in-memory snapshots.
    func recheck() {
        let now = clock()
        installed = installed.filter { $0.value.manifest.isValid(at: now) }
    }

    /// Restores and re-verifies the cached envelope for `(build, city)`.
    /// On missing cache returns `nil`; on corruption, missing floor alongside envelope, symlink,
    /// expiry, rollback, or disabled store clears memory and throws.
    @discardableResult
    func restore(city: String) throws -> Int? {
        guard let key = try requireActiveKey() else { throw Failure.notConfigured }
        _ = try Self.validateCity(city, in: baseCatalog)
        let dir = cacheDirectory(for: city)
        if hasSignedCacheTrace(for: city) {
            managedCities.insert(city)
        }
        do {
            try ensureExistingDirectoriesNotSymlinks(for: dir)
            guard let floor = try readFloor(in: dir) else {
                if lstatState(dir.appending(path: Self.envelopeFilename)) != .missing {
                    managedCities.insert(city)
                    throw Failure.storage
                }
                installed.removeValue(forKey: city)
                return nil
            }
            managedCities.insert(city)
            guard let raw = try readRegularFile(dir.appending(path: Self.envelopeFilename), limit: Self.maxEnvelopeBytes) else {
                installed.removeValue(forKey: city)
                return nil
            }
            let verified = try Self.verifyEnvelope(
                raw,
                signingKey: key,
                city: city,
                build: build,
                now: clock(),
                minRevision: floor.revision,
                catalog: baseCatalog
            )
            if verified.manifest.revision == floor.revision,
               verified.manifest.payloadSHA256 != floor.sha256 {
                throw Failure.revisionRollback
            }
            installed[city] = verified
            return verified.manifest.revision
        } catch {
            installed.removeValue(forKey: city)
            throw error
        }
    }

    /// Safe restore helper that degrades missing, corrupted, or expired cache to `fallback`.
    func restoreOverlay(for city: String, fallback: LioPicksOverlay = .empty) -> LioPicksOverlay {
        do {
            _ = try restore(city: city)
            return overlay(for: city, fallback: fallback)
        } catch {
            installed.removeValue(forKey: city)
            return fallback
        }
    }

    /// Verifies and atomically persists a signed `g2c.content.picks.1` envelope for `(build, city)`.
    /// Rejects older revisions (and same-revision equivocation) without overwriting the valid cache.
    @discardableResult
    func install(_ envelopeData: Data, city: String) throws -> Adoption {
        guard let key = try requireActiveKey() else { throw Failure.notConfigured }
        _ = try Self.validateCity(city, in: baseCatalog)
        let dir = cacheDirectory(for: city)
        if hasSignedCacheTrace(for: city) {
            managedCities.insert(city)
        }
        try ensureExistingDirectoriesNotSymlinks(for: dir)
        let currentFloor = try readFloor(in: dir)
        if currentFloor != nil {
            managedCities.insert(city)
        } else if lstatState(dir.appending(path: Self.envelopeFilename)) != .missing {
            managedCities.insert(city)
            installed.removeValue(forKey: city)
            throw Failure.storage
        }
        let activeRevision = installed[city]?.manifest.revision ?? 0
        let minRevision = max(1, max(currentFloor?.revision ?? 0, activeRevision))

        let verified = try Self.verifyEnvelope(
            envelopeData,
            signingKey: key,
            city: city,
            build: build,
            now: clock(),
            minRevision: minRevision,
            catalog: baseCatalog
        )

        if let floor = currentFloor,
           verified.manifest.revision == floor.revision,
           verified.manifest.payloadSHA256 != floor.sha256 {
            throw Failure.revisionRollback
        }
        if let active = installed[city],
           verified.manifest.revision == active.manifest.revision,
           verified.manifest.payloadSHA256 != active.manifest.payloadSHA256 {
            throw Failure.revisionRollback
        }

        let isSameAsFloor = currentFloor.map {
            $0.revision == verified.manifest.revision && $0.sha256 == verified.manifest.payloadSHA256
        } ?? false
        let isSameAsInstalled = installed[city].map {
            $0.manifest.revision == verified.manifest.revision && $0.manifest.payloadSHA256 == verified.manifest.payloadSHA256
        } ?? false

        if isSameAsFloor && isSameAsInstalled {
            return .unchanged(verified.manifest.revision)
        }

        try ensureDirectory(dir)
        // Persist the monotonic floor watermark before writing envelope.json so a crash between
        // the two writes never leaves a newer envelope ahead of an older floor. If a prior crash
        // persisted floor.json at (revision, sha256) before envelope.json was written or loaded,
        // retrying the same (revision, sha256) repairs envelope.json and populates installed[city]
        // while preserving the idempotent `.unchanged(revision)` return value.
        if !isSameAsFloor {
            let nextFloor = FloorRecord(revision: verified.manifest.revision, sha256: verified.manifest.payloadSHA256)
            try writeProtectedFile(nextFloor.encoded(), to: dir.appending(path: Self.floorFilename))
            managedCities.insert(city)
        }
        try writeProtectedFile(envelopeData, to: dir.appending(path: Self.envelopeFilename))
        installed[city] = verified
        managedCities.insert(city)
        return isSameAsFloor ? .unchanged(verified.manifest.revision) : .adopted(verified.manifest.revision)
    }

    /// Fetches, verifies, and atomically adopts the latest signed city envelope.
    /// Fails closed without calling `fetch` whenever unconfigured, invalid, or targeting build < 105.
    @discardableResult
    func refresh(city: String) async throws -> Adoption {
        guard try requireActiveKey() != nil else { throw Failure.notConfigured }
        guard let origin else { throw Failure.notConfigured }
        guard Self.isAllowedOrigin(origin) else { throw Failure.invalidOrigin }
        guard let fetch else { throw Failure.notConfigured }
        _ = try Self.validateCity(city, in: baseCatalog)

        let url = origin.appending(path: "v1/picks").appending(path: city + ".json")
        let data = try await fetch(url, Self.maxEnvelopeBytes)
        try Task.checkCancellation()
        return try install(data, city: city)
    }

    func cacheDirectory(for city: String) -> URL {
        rootDirectory
            .appending(path: "b\(build)", directoryHint: .isDirectory)
            .appending(path: city, directoryHint: .isDirectory)
    }

    // MARK: - Private Helpers

    private func requireActiveKey() throws -> Curve25519.Signing.PublicKey? {
        if let disabledReason {
            installed.removeAll()
            throw disabledReason
        }
        guard let signingKey else {
            installed.removeAll()
            throw Failure.notConfigured
        }
        return signingKey
    }

    private func ensureDirectory(_ directory: URL) throws {
        guard rootDirectory.isFileURL else { throw Failure.storage }
        let buildDir = rootDirectory.appending(path: "b\(build)", directoryHint: .isDirectory)
        let rootParent = rootDirectory.deletingLastPathComponent()
        do {
            try FileManager.default.createDirectory(at: rootParent, withIntermediateDirectories: true)
        } catch {
            throw Failure.storage
        }
        for target in [rootDirectory, buildDir, directory] {
            try ensureProtectedDirectory(target)
        }
    }

    private func ensureProtectedDirectory(_ target: URL) throws {
        guard target.isFileURL else { throw Failure.storage }
        let createResult: Int32 = target.withUnsafeFileSystemRepresentation { path in
            guard let path else { return -1 }
            var info = stat()
            if lstat(path, &info) == 0 {
                return (info.st_mode & S_IFMT) == S_IFDIR ? 0 : -1
            }
            guard errno == ENOENT else { return -1 }
            if mkdir(path, 0o700) == 0 {
                return 0
            }
            if errno == EEXIST {
                return lstat(path, &info) == 0 && (info.st_mode & S_IFMT) == S_IFDIR ? 0 : -1
            }
            return -1
        }
        guard createResult == 0 else { throw Failure.storage }

        let fd: Int32 = target.withUnsafeFileSystemRepresentation { path in
            guard let path else { return -1 }
            return open(path, O_RDONLY | O_DIRECTORY | O_NOFOLLOW | O_CLOEXEC)
        }
        guard fd >= 0 else { throw Failure.storage }
        defer { _ = close(fd) }
        guard fchmod(fd, 0o700) == 0 else { throw Failure.storage }
        do {
            var resourceValues = URLResourceValues()
            resourceValues.isExcludedFromBackup = true
            var mutableURL = target
            try mutableURL.setResourceValues(resourceValues)
        } catch {
            throw Failure.storage
        }
    }

    private func ensureExistingDirectoriesNotSymlinks(for cityDir: URL) throws {
        guard rootDirectory.isFileURL else { throw Failure.storage }
        let buildDir = rootDirectory.appending(path: "b\(build)", directoryHint: .isDirectory)
        for target in [rootDirectory, buildDir, cityDir] {
            let status: Int32 = target.withUnsafeFileSystemRepresentation { path in
                guard let path else { return -1 }
                var info = stat()
                if lstat(path, &info) == 0 {
                    return (info.st_mode & S_IFMT) == S_IFDIR ? 0 : -1
                }
                return errno == ENOENT ? 1 : -1
            }
            if status == 1 { return }
            if status != 0 { throw Failure.storage }
        }
    }

    private func allCatalogCities() -> Set<String> {
        Set(baseCatalog.entries.compactMap { entry -> String? in
            guard !entry.isDevelopment, let city = entry.place.city,
                  city.wholeMatch(of: /[a-z0-9_-]{1,64}/) != nil else {
                return nil
            }
            return city
        })
    }

    private func hasSignedCacheTrace(for city: String) -> Bool {
        guard rootDirectory.isFileURL else { return false }
        let buildDir = rootDirectory.appending(path: "b\(build)", directoryHint: .isDirectory)
        let cityDir = cacheDirectory(for: city)
        for target in [rootDirectory, buildDir] {
            let state = lstatState(target)
            switch state {
            case .missing: return false
            case .directory: continue
            case .otherOrError: return true
            }
        }
        return lstatState(cityDir) != .missing
    }

    private func diskManagedCities() -> Set<String> {
        guard rootDirectory.isFileURL else { return [] }
        switch lstatState(rootDirectory) {
        case .missing: return []
        case .directory: break
        case .otherOrError: return allCatalogCities()
        }
        let buildDir = rootDirectory.appending(path: "b\(build)", directoryHint: .isDirectory)
        switch lstatState(buildDir) {
        case .missing: return []
        case .directory: break
        case .otherOrError: return allCatalogCities()
        }
        let fd: Int32 = buildDir.withUnsafeFileSystemRepresentation { path in
            guard let path else { return -1 }
            return open(path, O_RDONLY | O_DIRECTORY | O_NOFOLLOW | O_CLOEXEC)
        }
        guard fd >= 0 else { return allCatalogCities() }
        defer { _ = close(fd) }
        guard let names = try? FileManager.default.contentsOfDirectory(atPath: buildDir.path) else {
            return allCatalogCities()
        }
        var found: Set<String> = []
        for name in names where (try? Self.validateCity(name, in: baseCatalog)) != nil {
            found.insert(name)
        }
        return found
    }

    private enum LstatState {
        case missing
        case directory
        case otherOrError
    }

    private func lstatState(_ url: URL) -> LstatState {
        url.withUnsafeFileSystemRepresentation { path in
            guard let path else { return .otherOrError }
            var info = stat()
            if lstat(path, &info) == 0 {
                return (info.st_mode & S_IFMT) == S_IFDIR ? .directory : .otherOrError
            }
            return errno == ENOENT ? .missing : .otherOrError
        }
    }

    private func writeProtectedFile(_ data: Data, to destination: URL) throws {
        guard destination.isFileURL else { throw Failure.storage }
        let parent = destination.deletingLastPathComponent()
        let tempURL = parent.appending(path: ".\(destination.lastPathComponent).tmp.\(UUID().uuidString)")

        let fd: Int32 = tempURL.withUnsafeFileSystemRepresentation { path in
            guard let path else { return -1 }
            return open(path, O_CREAT | O_EXCL | O_WRONLY | O_NOFOLLOW | O_CLOEXEC, 0o600)
        }
        guard fd >= 0 else { throw Failure.storage }
        var fdClosed = false
        var shouldUnlink = true
        defer {
            if !fdClosed { _ = close(fd) }
            if shouldUnlink {
                _ = tempURL.withUnsafeFileSystemRepresentation { path -> Int32 in
                    guard let path else { return -1 }
                    return unlink(path)
                }
            }
        }

        guard fchmod(fd, 0o600) == 0 else { throw Failure.storage }
        let wroteAll = data.withUnsafeBytes { rawBuffer -> Bool in
            guard let base = rawBuffer.baseAddress else { return rawBuffer.isEmpty }
            var offset = 0
            while offset < rawBuffer.count {
                let written = write(fd, base.advanced(by: offset), rawBuffer.count - offset)
                if written < 0 {
                    if errno == EINTR { continue }
                    return false
                }
                if written == 0 { return false }
                offset += written
            }
            return true
        }
        guard wroteAll else { throw Failure.storage }
        guard fsync(fd) == 0 else { throw Failure.storage }
        fdClosed = true
        guard close(fd) == 0 else { throw Failure.storage }

        do {
            var resourceValues = URLResourceValues()
            resourceValues.isExcludedFromBackup = true
            var mutableTemp = tempURL
            try mutableTemp.setResourceValues(resourceValues)
        } catch {
            throw Failure.storage
        }

        let destIsSafe: Bool = destination.withUnsafeFileSystemRepresentation { path in
            guard let path else { return false }
            var info = stat()
            if lstat(path, &info) == 0 {
                return (info.st_mode & S_IFMT) == S_IFREG
            }
            return errno == ENOENT
        }
        guard destIsSafe else { throw Failure.storage }

        let renamed: Int32 = tempURL.withUnsafeFileSystemRepresentation { src in
            guard let src else { return -1 }
            return destination.withUnsafeFileSystemRepresentation { dst in
                guard let dst else { return -1 }
                return rename(src, dst)
            }
        }
        guard renamed == 0 else { throw Failure.storage }
        shouldUnlink = false

        let dirFD: Int32 = parent.withUnsafeFileSystemRepresentation { path in
            guard let path else { return -1 }
            return open(path, O_RDONLY | O_DIRECTORY | O_NOFOLLOW | O_CLOEXEC)
        }
        guard dirFD >= 0 else { throw Failure.storage }
        defer { _ = close(dirFD) }
        guard fsync(dirFD) == 0 else { throw Failure.storage }
    }

    private func readFloor(in directory: URL) throws -> FloorRecord? {
        guard let data = try readRegularFile(directory.appending(path: Self.floorFilename), limit: Self.maxFloorBytes) else {
            return nil
        }
        return try FloorRecord.decode(from: data)
    }

    private func readRegularFile(_ url: URL, limit: Int) throws -> Data? {
        guard url.isFileURL else { throw Failure.storage }
        var openError: Int32 = 0
        let fd: Int32 = url.withUnsafeFileSystemRepresentation { path in
            guard let path else {
                openError = EINVAL
                return -1
            }
            let handle = open(path, O_RDONLY | O_NOFOLLOW | O_CLOEXEC)
            if handle < 0 { openError = errno }
            return handle
        }
        if fd < 0 {
            if openError == ENOENT { return nil }
            throw Failure.storage
        }
        defer { _ = close(fd) }

        var info = stat()
        guard fstat(fd, &info) == 0, (info.st_mode & S_IFMT) == S_IFREG else {
            throw Failure.storage
        }
        guard info.st_size > 0, info.st_size <= Int64(limit) else {
            throw Failure.storage
        }

        let maxBytes = limit + 1
        var data = Data()
        data.reserveCapacity(min(Int(info.st_size), limit))
        var chunk = [UInt8](repeating: 0, count: min(maxBytes, 16_384))
        while data.count < maxBytes {
            let want = min(chunk.count, maxBytes - data.count)
            let count = chunk.withUnsafeMutableBytes { buffer -> Int in
                guard let base = buffer.baseAddress else { return -1 }
                return read(fd, base, want)
            }
            if count < 0 {
                if errno == EINTR { continue }
                throw Failure.storage
            }
            if count == 0 { break }
            data.append(contentsOf: chunk[0..<count])
        }
        guard !data.isEmpty, data.count <= limit else {
            throw Failure.storage
        }
        return data
    }

    nonisolated private static func parseManifest(
        _ value: StrictJSONValue?,
        expectedCity: String,
        build: Int,
        now: Date,
        minRevision: Int,
        catalog: LioPlaceCatalog
    ) throws -> Manifest {
        guard case let .object(obj) = value else { throw Failure.invalidManifest }
        guard Set(obj.keys) == manifestKeys else {
            throw manifestKeys.isSubset(of: obj.keys) ? Failure.unexpectedKey : Failure.missingField
        }
        guard case let .string(schema) = obj["schema"], schema == schemaVersion else {
            throw Failure.unsupportedSchema
        }
        guard case let .string(city) = obj["city"], !city.isEmpty else {
            throw Failure.unknownCity
        }
        _ = try validateCity(city, in: catalog)
        guard city == expectedCity else { throw Failure.cityMismatch }

        let revision = try parseInt(obj["revision"], in: 1...maxRevision, failure: .invalidRevision)
        guard revision >= minRevision else { throw Failure.revisionRollback }

        let minBuild = try parseInt(obj["min_build"], in: minimumSupportedBuild...maxRevision, failure: .invalidMinBuild)
        guard build >= minBuild else { throw Failure.buildTooOld }

        let issuedAt = try parseInt64(obj["issued_at"], in: 1...maxIssuedAt, failure: .invalidLifetime)
        let expiresAt = try parseInt64(obj["expires_at"], in: (issuedAt + 1)...(issuedAt + maxLifetimeSeconds), failure: .invalidLifetime)
        guard let nowSeconds = epochSeconds(from: now), issuedAt <= nowSeconds, nowSeconds < expiresAt else {
            throw Failure.expiredOrNotYetValid
        }

        guard case let .string(digest) = obj[payloadDigestKey], isHex64(digest) else {
            throw Failure.invalidDigest
        }

        return Manifest(
            schema: schema,
            city: city,
            revision: revision,
            minBuild: minBuild,
            issuedAt: issuedAt,
            expiresAt: expiresAt,
            payloadSHA256: digest
        )
    }

    nonisolated private static func validateCity(_ city: String, in catalog: LioPlaceCatalog) throws -> Set<String> {
        guard city.wholeMatch(of: /[a-z0-9_-]{1,64}/) != nil else { throw Failure.unknownCity }
        let ids = Set(catalog.entries.compactMap { entry -> String? in
            guard !entry.isDevelopment, entry.place.city == city else { return nil }
            return entry.id
        })
        guard !ids.isEmpty else { throw Failure.unknownCity }
        return ids
    }

    nonisolated private static func parseInt(
        _ value: StrictJSONValue?,
        in bounds: ClosedRange<Int>,
        failure: Failure = .invalidManifest
    ) throws -> Int {
        guard case let .number(token) = value,
              !token.isEmpty,
              token.utf8.allSatisfy({ (48...57).contains($0) }),
              let parsed = Int(token),
              bounds.contains(parsed) else {
            throw failure
        }
        return parsed
    }

    nonisolated private static func parseInt64(
        _ value: StrictJSONValue?,
        in bounds: ClosedRange<Int64>,
        failure: Failure = .invalidManifest
    ) throws -> Int64 {
        guard case let .number(token) = value,
              !token.isEmpty,
              token.utf8.allSatisfy({ (48...57).contains($0) }),
              let parsed = Int64(token),
              bounds.contains(parsed) else {
            throw failure
        }
        return parsed
    }

    nonisolated private static func decodeStrictBase64(_ value: StrictJSONValue?) throws -> Data {
        guard case let .string(encoded) = value,
              let decoded = Data(base64Encoded: encoded),
              decoded.base64EncodedString() == encoded else {
            throw Failure.invalidBase64
        }
        return decoded
    }

    nonisolated private static func isHex64(_ value: String) -> Bool {
        value.utf8.count == 64 && value.utf8.allSatisfy { (48...57).contains($0) || (97...102).contains($0) }
    }

    nonisolated static func sha256Hex(_ data: Data) -> String {
        SHA256.hash(data: data).map { String(format: "%02x", $0) }.joined()
    }

    nonisolated private static func epochSeconds(from date: Date) -> Int64? {
        let seconds = date.timeIntervalSince1970
        guard seconds.isFinite, seconds >= 0, seconds < Double(Int64.max) else { return nil }
        return Int64(floor(seconds))
    }

    nonisolated private static func jsonStringLiteral(_ text: String) -> String {
        var out = "\""
        out.reserveCapacity(text.utf8.count + 2)
        for scalar in text.unicodeScalars {
            switch scalar.value {
            case 0x22: out += "\\\""
            case 0x5C: out += "\\\\"
            case 0x08: out += "\\b"
            case 0x0C: out += "\\f"
            case 0x0A: out += "\\n"
            case 0x0D: out += "\\r"
            case 0x09: out += "\\t"
            case 0x00..<0x20: out += String(format: "\\u%04x", scalar.value)
            default: out.unicodeScalars.append(scalar)
            }
        }
        out += "\""
        return out
    }
}
