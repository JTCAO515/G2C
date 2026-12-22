import CryptoKit
import Foundation
import os
import Testing
@testable import CJLioUser

struct LioPicksOverlayStoreTests {
    private static let baseTime: Int64 = 1_797_900_000 // ~2026-12-22
    private static let defaultExpiry: Int64 = baseTime + 7 * 86_400

    private func sampleCatalog() -> LioPlaceCatalog {
        let library = Data(#"""
        {
          "version": "g2c-places-app.1",
          "places": [
            {"id":"bj_h1","city":"beijing","category":"hotel","kind":"hotel","tier":"main","rank":1,"name_zh":"北京甲酒店","name_en":"Beijing Alpha Hotel","star":null,"accepts_foreigners":true,"price_band":"500-1000"},
            {"id":"bj_f1","city":"beijing","category":"food","kind":"restaurant","tier":"main","rank":1,"name_zh":"北京乙餐厅","name_en":"Beijing Beta Kitchen"},
            {"id":"sh_h1","city":"shanghai","category":"hotel","kind":"hotel","tier":"main","rank":1,"name_zh":"上海甲酒店","name_en":"Shanghai Alpha Hotel","star":null,"accepts_foreigners":true,"price_band":"500-1000"}
          ]
        }
        """#.utf8)
        return LioPlaceCatalog(library: library)
    }

    private func makeTempDir() throws -> URL {
        let url = FileManager.default.temporaryDirectory
            .appendingPathComponent("lio-picks-store-tests-\(UUID().uuidString)", isDirectory: true)
        try FileManager.default.createDirectory(at: url, withIntermediateDirectories: true)
        return url
    }

    private func makeOverlayData(
        generatedOn: String = "2026-12-22",
        entriesJSON: String
    ) -> Data {
        Data(#"{"entries":\#(entriesJSON),"generated_on":"\#(generatedOn)","schema":"g2c-picks-overlay.1"}"#.utf8)
    }

    private func verifiedEntryJSON(
        recommended: Bool = true,
        reason: String? = "Quiet courtyard",
        status: String = "satisfied",
        hours: String? = "07:00-22:00",
        verifiedOn: String? = "2026-12-22",
        reviewDueOn: String? = "2027-01-21"
    ) -> String {
        let reasonValue = reason.map { "\"\($0)\"" } ?? "null"
        let hoursValue = hours.map { "\"\($0)\"" } ?? "null"
        let verifiedValue = verifiedOn.map { "\"\($0)\"" } ?? "null"
        let dueValue = reviewDueOn.map { "\"\($0)\"" } ?? "null"
        return """
        {"editorial_recommended":\(recommended),"editorial_reason":\(reasonValue),"facts":{"english_front_desk":{"hours":\(hoursValue),"review_due_on":\(dueValue),"status":"\(status)","verified_on":\(verifiedValue)}}}
        """
    }

    private func signEnvelope(
        privateKey: Curve25519.Signing.PrivateKey,
        city: String = "beijing",
        revision: Int = 1,
        minBuild: Int = 105,
        issuedAt: Int64 = baseTime - 60,
        expiresAt: Int64 = defaultExpiry,
        overlayData: Data,
        schema: String = "g2c.content.picks.1",
        digestOverride: String? = nil,
        signatureOverride: Data? = nil,
        payloadOverride: Data? = nil,
        extraOuterField: String? = nil,
        extraManifestField: String? = nil
    ) throws -> Data {
        let digest = digestOverride ?? LioPicksOverlayStore.sha256Hex(overlayData)
        let manifest = LioPicksOverlayStore.Manifest(
            schema: schema,
            city: city,
            revision: revision,
            minBuild: minBuild,
            issuedAt: issuedAt,
            expiresAt: expiresAt,
            payloadSHA256: digest
        )
        let signature = try signatureOverride ?? privateKey.signature(for: manifest.canonicalBytes())
        let payloadB64 = (payloadOverride ?? overlayData).base64EncodedString()
        let sigB64 = signature.base64EncodedString()
        let manifestJSON = String(decoding: manifest.canonicalBytes(), as: UTF8.self)
        let patchedManifest: String
        if let extraManifestField {
            patchedManifest = String(manifestJSON.dropLast()) + "," + extraManifestField + "}"
        } else {
            patchedManifest = manifestJSON
        }
        let extra = extraOuterField.map { "," + $0 } ?? ""
        return Data("{\"manifest\":\(patchedManifest),\"payload\":\"\(payloadB64)\",\"signature\":\"\(sigB64)\"\(extra)}".utf8)
    }

    private func dayDate(_ year: Int, _ month: Int, _ day: Int) -> Date {
        LioHotelSearch.calendar.date(from: DateComponents(
            calendar: LioHotelSearch.calendar,
            timeZone: LioHotelSearch.calendar.timeZone,
            year: year,
            month: month,
            day: day,
            hour: 12
        ))!
    }

    @Test func canonicalManifestBytesMatchProtocolOrderAndFormat() {
        let manifest = LioPicksOverlayStore.Manifest(
            schema: "g2c.content.picks.1",
            city: "beijing",
            revision: 7,
            minBuild: 105,
            issuedAt: 1_797_900_000,
            expiresAt: 1_798_504_800,
            payloadSHA256: String(repeating: "a", count: 64)
        )
        let expected = #"{"city":"beijing","expires_at":1798504800,"issued_at":1797900000,"min_build":105,"payload_sha256":"aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa","revision":7,"schema":"g2c.content.picks.1"}"#
        #expect(String(decoding: manifest.canonicalBytes(), as: UTF8.self) == expected)
    }

    @Test @MainActor func validEnvelopeVerifiesLoadsAndMergesWithCatalog() async throws {
        let dir = try makeTempDir()
        defer { try? FileManager.default.removeItem(at: dir) }
        let key = Curve25519.Signing.PrivateKey()
        let catalog = sampleCatalog()
        let overlayData = makeOverlayData(entriesJSON: "{\"bj_h1\":\(verifiedEntryJSON())}")
        let envelope = try signEnvelope(privateKey: key, revision: 3, overlayData: overlayData)
        let now = Date(timeIntervalSince1970: TimeInterval(Self.baseTime))

        let store = LioPicksOverlayStore(
            directory: dir,
            build: 105,
            publicKey: key.publicKey.rawRepresentation,
            origin: URL(string: "https://api.example.com"),
            baseCatalog: catalog,
            fetch: { url, limit in
                #expect(url.absoluteString == "https://api.example.com/v1/picks/beijing.json")
                #expect(limit == LioPicksOverlayStore.maxEnvelopeBytes)
                return envelope
            },
            clock: { now }
        )

        #expect(store.isConfigured)
        #expect(store.canRefresh)
        let adoption = try await store.refresh(city: "beijing")
        #expect(adoption == .adopted(3))
        #expect(store.revision(for: "beijing", asOf: now) == 3)

        let repeatAdoption = try await store.refresh(city: "beijing")
        #expect(repeatAdoption == .unchanged(3))

        let picks = LioPicksCatalog(base: catalog, overlay: .empty).resolved(using: store, city: "beijing", asOf: now)
        let item = try #require(picks.item(id: "bj_h1"))
        #expect(item.editorialRecommended)
        #expect(item.hasVerifiedBadge(asOf: dayDate(2026, 12, 22)))

        // Fresh store instance restores verified envelope from isolated (build, city) cache directory.
        let reloaded = LioPicksOverlayStore(
            directory: dir,
            build: 105,
            publicKey: key.publicKey.rawRepresentation,
            baseCatalog: catalog,
            clock: { now }
        )
        #expect(try reloaded.restore(city: "beijing") == 3)
        #expect(reloaded.verifiedOverlay(for: "beijing", asOf: now)?.entry(for: "bj_h1")?.editorialRecommended == true)

        // Check directory permissions (0o700), file permissions (0o600), and backup exclusion.
        let cityDir = store.cacheDirectory(for: "beijing")
        let dirAttrs = try FileManager.default.attributesOfItem(atPath: cityDir.path)
        #expect((dirAttrs[.posixPermissions] as? Int) == 0o700)
        let dirValues = try cityDir.resourceValues(forKeys: [.isExcludedFromBackupKey])
        #expect(dirValues.isExcludedFromBackup == true)
        let envURL = cityDir.appending(path: "envelope.json")
        let fileAttrs = try FileManager.default.attributesOfItem(atPath: envURL.path)
        #expect((fileAttrs[.posixPermissions] as? Int) == 0o600)
    }

    @Test func rejectsTamperedPayloadManifestSignatureAndStrictJSONViolations() throws {
        let key = Curve25519.Signing.PrivateKey()
        let otherKey = Curve25519.Signing.PrivateKey()
        let catalog = sampleCatalog()
        let now = Date(timeIntervalSince1970: TimeInterval(Self.baseTime))
        let overlayData = makeOverlayData(entriesJSON: "{\"bj_h1\":\(verifiedEntryJSON())}")
        let tamperedOverlay = makeOverlayData(entriesJSON: "{\"bj_h1\":\(verifiedEntryJSON(hours: "24h"))}")

        // Tampered payload fails digest check.
        let badPayload = try signEnvelope(
            privateKey: key,
            overlayData: overlayData,
            payloadOverride: tamperedOverlay
        )
        #expect(throws: LioPicksOverlayStore.Failure.digestMismatch) {
            try LioPicksOverlayStore.verifyEnvelope(badPayload, publicKey: key.publicKey.rawRepresentation, city: "beijing", build: 105, now: now, catalog: catalog)
        }

        // Tampered manifest field (digest replaced without re-signing, matching tampered payload) fails signature check.
        let badManifest = try signEnvelope(
            privateKey: key,
            revision: 1,
            overlayData: overlayData
        )
        let manifestPatched = Data(String(decoding: badManifest, as: UTF8.self)
            .replacingOccurrences(of: "\"revision\":1", with: "\"revision\":2").utf8)
        #expect(throws: LioPicksOverlayStore.Failure.invalidSignature) {
            try LioPicksOverlayStore.verifyEnvelope(manifestPatched, publicKey: key.publicKey.rawRepresentation, city: "beijing", build: 105, now: now, catalog: catalog)
        }

        // Wrong signing key fails signature check.
        let wrongSig = try signEnvelope(privateKey: otherKey, overlayData: overlayData)
        #expect(throws: LioPicksOverlayStore.Failure.invalidSignature) {
            try LioPicksOverlayStore.verifyEnvelope(wrongSig, publicKey: key.publicKey.rawRepresentation, city: "beijing", build: 105, now: now, catalog: catalog)
        }

        // Unknown outer and manifest keys rejected.
        let extraOuter = try signEnvelope(privateKey: key, overlayData: overlayData, extraOuterField: "\"extra\":true")
        #expect(throws: LioPicksOverlayStore.Failure.unexpectedKey) {
            try LioPicksOverlayStore.verifyEnvelope(extraOuter, publicKey: key.publicKey.rawRepresentation, city: "beijing", build: 105, now: now, catalog: catalog)
        }
        let extraManifest = try signEnvelope(privateKey: key, overlayData: overlayData, extraManifestField: "\"extra\":1")
        #expect(throws: LioPicksOverlayStore.Failure.unexpectedKey) {
            try LioPicksOverlayStore.verifyEnvelope(extraManifest, publicKey: key.publicKey.rawRepresentation, city: "beijing", build: 105, now: now, catalog: catalog)
        }

        // Duplicate key and trailing garbage rejected by CJStrictJSON.
        let valid = try signEnvelope(privateKey: key, overlayData: overlayData)
        let trailing = valid + Data(" {}".utf8)
        #expect(throws: LioPicksOverlayStore.Failure.invalidJSON) {
            try LioPicksOverlayStore.verifyEnvelope(trailing, publicKey: key.publicKey.rawRepresentation, city: "beijing", build: 105, now: now, catalog: catalog)
        }
        let dup = Data(String(decoding: valid, as: UTF8.self)
            .replacingOccurrences(of: "\"schema\":\"g2c.content.picks.1\"", with: "\"schema\":\"g2c.content.picks.1\",\"schema\":\"g2c.content.picks.1\"").utf8)
        #expect(throws: LioPicksOverlayStore.Failure.invalidJSON) {
            try LioPicksOverlayStore.verifyEnvelope(dup, publicKey: key.publicKey.rawRepresentation, city: "beijing", build: 105, now: now, catalog: catalog)
        }

        // Wrong schema rejected.
        let wrongSchema = try signEnvelope(privateKey: key, overlayData: overlayData, schema: "g2c.content.1")
        #expect(throws: LioPicksOverlayStore.Failure.unsupportedSchema) {
            try LioPicksOverlayStore.verifyEnvelope(wrongSchema, publicKey: key.publicKey.rawRepresentation, city: "beijing", build: 105, now: now, catalog: catalog)
        }
    }

    @Test @MainActor func rejectsBuild103PublicKeyAndMinBuildBelow105AndOldCurrentBuild() async throws {
        let dir = try makeTempDir()
        defer { try? FileManager.default.removeItem(at: dir) }
        let key = Curve25519.Signing.PrivateKey()
        let catalog = sampleCatalog()
        let now = Date(timeIntervalSince1970: TimeInterval(Self.baseTime))
        let overlayData = makeOverlayData(entriesJSON: "{\"bj_h1\":\(verifiedEntryJSON())}")
        let b103Key = try #require(Data(base64Encoded: LioPicksOverlayStore.forbiddenBuild103PublicKeyBase64))
        let validEnv = try signEnvelope(privateKey: key, overlayData: overlayData)

        // Build 103 public key rejected by verifier.
        #expect(throws: LioPicksOverlayStore.Failure.forbiddenBuild103Key) {
            try LioPicksOverlayStore.verifyEnvelope(validEnv, publicKey: b103Key, city: "beijing", build: 105, now: now, catalog: catalog)
        }

        // Build 103 public key leaves store disabled and never calls fetch.
        let fetchCalled = OSAllocatedUnfairLock(initialState: false)
        let b103Store = LioPicksOverlayStore(
            directory: dir,
            build: 105,
            publicKey: b103Key,
            origin: URL(string: "https://api.example.com"),
            baseCatalog: catalog,
            fetch: { _, _ in
                fetchCalled.withLock { $0 = true }
                return validEnv
            },
            clock: { now }
        )
        #expect(!b103Store.isConfigured)
        #expect(b103Store.configurationFailure == .forbiddenBuild103Key)
        await #expect(throws: LioPicksOverlayStore.Failure.forbiddenBuild103Key) {
            try await b103Store.refresh(city: "beijing")
        }
        #expect(!fetchCalled.withLock { $0 })

        // min_build < 105 rejected.
        let lowMinBuild = try signEnvelope(privateKey: key, minBuild: 104, overlayData: overlayData)
        #expect(throws: LioPicksOverlayStore.Failure.invalidMinBuild) {
            try LioPicksOverlayStore.verifyEnvelope(lowMinBuild, publicKey: key.publicKey.rawRepresentation, city: "beijing", build: 105, now: now, catalog: catalog)
        }

        // Current build < 105 rejected.
        #expect(throws: LioPicksOverlayStore.Failure.unsupportedBuild) {
            try LioPicksOverlayStore.verifyEnvelope(validEnv, publicKey: key.publicKey.rawRepresentation, city: "beijing", build: 104, now: now, catalog: catalog)
        }

        // Current build >= 105 but < manifest.min_build rejected.
        let need106 = try signEnvelope(privateKey: key, minBuild: 106, overlayData: overlayData)
        #expect(throws: LioPicksOverlayStore.Failure.buildTooOld) {
            try LioPicksOverlayStore.verifyEnvelope(need106, publicKey: key.publicKey.rawRepresentation, city: "beijing", build: 105, now: now, catalog: catalog)
        }
    }

    @Test @MainActor func rejectsExpiredAndNotYetValidAndAutoDropsExpiredBadges() throws {
        let dir = try makeTempDir()
        defer { try? FileManager.default.removeItem(at: dir) }
        let key = Curve25519.Signing.PrivateKey()
        let catalog = sampleCatalog()
        let overlayData = makeOverlayData(entriesJSON: "{\"bj_h1\":\(verifiedEntryJSON())}")
        let issued = Self.baseTime
        let expires = Self.baseTime + 3_600
        let env = try signEnvelope(privateKey: key, issuedAt: issued, expiresAt: expires, overlayData: overlayData)

        // Not yet valid.
        #expect(throws: LioPicksOverlayStore.Failure.expiredOrNotYetValid) {
            try LioPicksOverlayStore.verifyEnvelope(
                env,
                publicKey: key.publicKey.rawRepresentation,
                city: "beijing",
                build: 105,
                now: Date(timeIntervalSince1970: TimeInterval(issued - 1)),
                catalog: catalog
            )
        }
        // Expired at exact expires_at boundary.
        #expect(throws: LioPicksOverlayStore.Failure.expiredOrNotYetValid) {
            try LioPicksOverlayStore.verifyEnvelope(
                env,
                publicKey: key.publicKey.rawRepresentation,
                city: "beijing",
                build: 105,
                now: Date(timeIntervalSince1970: TimeInterval(expires)),
                catalog: catalog
            )
        }

        // Installed while valid, then clock advances past expiry -> badge automatically disappears.
        var clockNow = Date(timeIntervalSince1970: TimeInterval(issued + 10))
        let store = LioPicksOverlayStore(
            directory: dir,
            build: 105,
            publicKey: key.publicKey.rawRepresentation,
            baseCatalog: catalog,
            clock: { clockNow }
        )
        #expect(try store.install(env, city: "beijing") == .adopted(1))
        #expect(store.verifiedOverlay(for: "beijing")?.entry(for: "bj_h1")?.editorialRecommended == true)

        clockNow = Date(timeIntervalSince1970: TimeInterval(expires))
        #expect(store.verifiedOverlay(for: "beijing") == nil)
        #expect(store.overlay(for: "beijing") == .empty)
        let picks = LioPicksCatalog(base: catalog, overlay: .empty).resolved(using: store, city: "beijing", asOf: clockNow)
        #expect(picks.item(id: "bj_h1")?.hasVerifiedBadge(asOf: dayDate(2026, 12, 22)) == false)
        #expect(store.restoreOverlay(for: "beijing") == .empty)
    }

    @Test @MainActor func enforcesAntiRollbackCityIsolationAndRevocation() throws {
        let dir = try makeTempDir()
        defer { try? FileManager.default.removeItem(at: dir) }
        let key = Curve25519.Signing.PrivateKey()
        let catalog = sampleCatalog()
        let now = Date(timeIntervalSince1970: TimeInterval(Self.baseTime))

        let store = LioPicksOverlayStore(
            directory: dir,
            build: 105,
            publicKey: key.publicKey.rawRepresentation,
            baseCatalog: catalog,
            clock: { now }
        )

        // Rev 5 accepted.
        let rev5Data = makeOverlayData(entriesJSON: "{\"bj_h1\":\(verifiedEntryJSON())}")
        let rev5Env = try signEnvelope(privateKey: key, revision: 5, overlayData: rev5Data)
        #expect(try store.install(rev5Env, city: "beijing") == .adopted(5))

        // Older rev 4 rejected and rev 5 remains active.
        let rev4Data = makeOverlayData(entriesJSON: "{\"bj_h1\":\(verifiedEntryJSON(hours: "old"))}")
        let rev4Env = try signEnvelope(privateKey: key, revision: 4, overlayData: rev4Data)
        #expect(throws: LioPicksOverlayStore.Failure.revisionRollback) {
            try store.install(rev4Env, city: "beijing")
        }
        #expect(store.revision(for: "beijing") == 5)

        // Same rev 5 with different payload digest rejected.
        let rev5AltData = makeOverlayData(entriesJSON: "{\"bj_h1\":\(verifiedEntryJSON(hours: "alt"))}")
        let rev5AltEnv = try signEnvelope(privateKey: key, revision: 5, overlayData: rev5AltData)
        #expect(throws: LioPicksOverlayStore.Failure.revisionRollback) {
            try store.install(rev5AltEnv, city: "beijing")
        }

        // Cross-city envelope mismatch rejected.
        let shData = makeOverlayData(entriesJSON: "{\"sh_h1\":\(verifiedEntryJSON())}")
        let shEnv = try signEnvelope(privateKey: key, city: "shanghai", revision: 1, overlayData: shData)
        #expect(throws: LioPicksOverlayStore.Failure.cityMismatch) {
            try store.install(shEnv, city: "beijing")
        }

        // Beijing envelope containing Shanghai place ID rejected.
        let mixedCityData = makeOverlayData(entriesJSON: "{\"sh_h1\":\(verifiedEntryJSON())}")
        let mixedEnv = try signEnvelope(privateKey: key, city: "beijing", revision: 6, overlayData: mixedCityData)
        #expect(throws: LioPicksOverlayStore.Failure.placeCityMismatch) {
            try store.install(mixedEnv, city: "beijing")
        }

        // Shanghai cache directory is independent from Beijing.
        #expect(try store.install(shEnv, city: "shanghai") == .adopted(1))
        #expect(store.cacheDirectory(for: "beijing") != store.cacheDirectory(for: "shanghai"))
        let build106Store = LioPicksOverlayStore(
            directory: dir,
            build: 106,
            publicKey: key.publicKey.rawRepresentation,
            baseCatalog: catalog,
            clock: { now }
        )
        #expect(build106Store.cacheDirectory(for: "beijing") != store.cacheDirectory(for: "beijing"))
        #expect(try build106Store.restore(city: "beijing") == nil)

        // Revocation rev 6 clears old editorial & verified badges immediately (including over a base overlay).
        let baseOverlay = try LioPicksOverlay.decode(from: rev5Data)
        let revokedData = makeOverlayData(
            generatedOn: "2026-12-23",
            entriesJSON: "{\"bj_h1\":\(verifiedEntryJSON(recommended: false, reason: nil, status: "unknown", hours: nil, verifiedOn: nil, reviewDueOn: nil))}"
        )
        let revokedEnv = try signEnvelope(privateKey: key, revision: 6, overlayData: revokedData)
        #expect(try store.install(revokedEnv, city: "beijing") == .adopted(6))
        let afterRevoke = LioPicksCatalog(base: catalog, overlay: baseOverlay).resolved(using: store, city: "beijing", asOf: now)
        let bjItem = try #require(afterRevoke.item(id: "bj_h1"))
        #expect(!bjItem.editorialRecommended)
        #expect(!bjItem.hasVerifiedBadge(asOf: dayDate(2026, 12, 23)))
        #expect(bjItem.factState(.englishFrontDesk, asOf: dayDate(2026, 12, 23)) == .unknown)
        // Shanghai stays intact.
        #expect(store.revision(for: "shanghai") == 1)

        // Revocation via omission (empty entries) also removes stale base entries for that city.
        let emptyBJ = makeOverlayData(generatedOn: "2026-12-24", entriesJSON: "{}")
        let rev7Env = try signEnvelope(privateKey: key, revision: 7, overlayData: emptyBJ)
        #expect(try store.install(rev7Env, city: "beijing") == .adopted(7))
        let afterOmission = LioPicksCatalog(base: catalog, overlay: baseOverlay).resolved(using: store, city: "beijing", asOf: now)
        #expect(afterOmission.item(id: "bj_h1")?.editorialRecommended == false)
        #expect(afterOmission.item(id: "bj_h1")?.hasVerifiedBadge(asOf: dayDate(2026, 12, 24)) == false)
    }

    @Test @MainActor func corruptedCacheDegradesSafelyAndPreservesAntiRollbackFloor() throws {
        let dir = try makeTempDir()
        defer { try? FileManager.default.removeItem(at: dir) }
        let key = Curve25519.Signing.PrivateKey()
        let catalog = sampleCatalog()
        let now = Date(timeIntervalSince1970: TimeInterval(Self.baseTime))

        let store = LioPicksOverlayStore(
            directory: dir,
            build: 105,
            publicKey: key.publicKey.rawRepresentation,
            baseCatalog: catalog,
            clock: { now }
        )
        let rev3Env = try signEnvelope(privateKey: key, revision: 3, overlayData: makeOverlayData(entriesJSON: "{\"bj_h1\":\(verifiedEntryJSON())}"))
        #expect(try store.install(rev3Env, city: "beijing") == .adopted(3))

        // Corrupt cached envelope on disk.
        let envURL = store.cacheDirectory(for: "beijing").appending(path: "envelope.json")
        try Data("not-valid-json".utf8).write(to: envURL, options: .atomic)

        // Fresh store degrades safely to .empty without crashing.
        let reloaded = LioPicksOverlayStore(
            directory: dir,
            build: 105,
            publicKey: key.publicKey.rawRepresentation,
            baseCatalog: catalog,
            clock: { now }
        )
        #expect(reloaded.restoreOverlay(for: "beijing") == .empty)

        // Rollback to rev 2 is still blocked by preserved floor.json.
        let rev2Env = try signEnvelope(privateKey: key, revision: 2, overlayData: makeOverlayData(entriesJSON: "{\"bj_h1\":\(verifiedEntryJSON())}"))
        #expect(throws: LioPicksOverlayStore.Failure.revisionRollback) {
            try reloaded.install(rev2Env, city: "beijing")
        }
    }

    @Test @MainActor func defaultStoreFailsClosedWithoutNetworkRequests() async throws {
        let store = LioPicksOverlayStore.unconfigured
        #expect(!store.isConfigured)
        #expect(!store.canRefresh)
        #expect(store.configurationFailure == .notConfigured)
        #expect(store.overlay(for: "beijing") == .empty)
        await #expect(throws: LioPicksOverlayStore.Failure.notConfigured) {
            try await store.refresh(city: "beijing")
        }

        // Even with origin and fetch injected, missing public key refuses to call fetch.
        let called = OSAllocatedUnfairLock(initialState: false)
        let noKeyStore = LioPicksOverlayStore(
            build: 105,
            publicKey: nil,
            origin: URL(string: "https://api.example.com"),
            fetch: { _, _ in
                called.withLock { $0 = true }
                return Data()
            }
        )
        await #expect(throws: LioPicksOverlayStore.Failure.notConfigured) {
            try await noKeyStore.refresh(city: "beijing")
        }
        #expect(!called.withLock { $0 })
    }
}
