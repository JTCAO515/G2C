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

        // Check directory permissions (0o700), file permissions (0o600), and backup exclusion across all cache levels.
        let buildDir = dir.appending(path: "b105", directoryHint: .isDirectory)
        let cityDir = store.cacheDirectory(for: "beijing")
        for targetDir in [dir, buildDir, cityDir] {
            let dirAttrs = try FileManager.default.attributesOfItem(atPath: targetDir.path)
            #expect((dirAttrs[.posixPermissions] as? Int) == 0o700)
            let dirValues = try targetDir.resourceValues(forKeys: [.isExcludedFromBackupKey])
            #expect(dirValues.isExcludedFromBackup == true)
        }
        for filename in ["envelope.json", "floor.json"] {
            let fileURL = cityDir.appending(path: filename)
            let fileAttrs = try FileManager.default.attributesOfItem(atPath: fileURL.path)
            #expect((fileAttrs[.posixPermissions] as? Int) == 0o600)
            let fileValues = try fileURL.resourceValues(forKeys: [.isExcludedFromBackupKey])
            #expect(fileValues.isExcludedFromBackup == true)
        }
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

        // Tampered manifest field (revision replaced without re-signing) fails signature check.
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

        // Invalid origin leaves store disabled with nil signingKey and never calls fetch.
        let badOriginStore = LioPicksOverlayStore(
            build: 105,
            publicKey: Curve25519.Signing.PrivateKey().publicKey.rawRepresentation,
            origin: URL(string: "http://example.com"),
            fetch: { _, _ in
                called.withLock { $0 = true }
                return Data()
            }
        )
        #expect(!badOriginStore.isConfigured)
        #expect(!badOriginStore.canRefresh)
        #expect(badOriginStore.configurationFailure == .invalidOrigin)
        await #expect(throws: LioPicksOverlayStore.Failure.invalidOrigin) {
            try await badOriginStore.refresh(city: "beijing")
        }
        #expect(!called.withLock { $0 })
    }

    @Test @MainActor func rejectsDanglingSymlinksMissingFloorAndRepairsFloorFirstCrash() throws {
        let key = Curve25519.Signing.PrivateKey()
        let catalog = sampleCatalog()
        let now = Date(timeIntervalSince1970: TimeInterval(Self.baseTime))
        let baseData = makeOverlayData(entriesJSON: "{\"bj_h1\":\(verifiedEntryJSON()),\"sh_h1\":\(verifiedEntryJSON())}")
        let baseOverlay = try LioPicksOverlay.decode(from: baseData)
        let rev3Data = makeOverlayData(entriesJSON: "{\"bj_h1\":\(verifiedEntryJSON())}")
        let rev3Env = try signEnvelope(privateKey: key, revision: 3, overlayData: rev3Data)
        let rev2Env = try signEnvelope(privateKey: key, revision: 2, overlayData: rev3Data)

        // 1. Dangling symlink floor.json fails closed in restore, install, and mergedOverlay.
        do {
            let dir = try makeTempDir()
            defer { try? FileManager.default.removeItem(at: dir) }
            let store = LioPicksOverlayStore(directory: dir, build: 105, publicKey: key.publicKey.rawRepresentation, baseCatalog: catalog, clock: { now })
            let cityDir = store.cacheDirectory(for: "beijing")
            try FileManager.default.createDirectory(at: cityDir, withIntermediateDirectories: true)
            try FileManager.default.createSymbolicLink(
                atPath: cityDir.appending(path: "floor.json").path,
                withDestinationPath: dir.appending(path: "nonexistent-floor").path
            )
            // Fresh store without calling restore must still refuse to fall back to baseOverlay.
            let preRestore = LioPicksCatalog(base: catalog, overlay: baseOverlay).resolved(using: store, city: "beijing", asOf: now)
            #expect(preRestore.item(id: "bj_h1")?.editorialRecommended == false)
            #expect(preRestore.item(id: "sh_h1")?.editorialRecommended == true)

            #expect(throws: LioPicksOverlayStore.Failure.storage) {
                try store.restore(city: "beijing")
            }
            #expect(throws: LioPicksOverlayStore.Failure.storage) {
                try store.install(rev3Env, city: "beijing")
            }
            let afterRestore = LioPicksCatalog(base: catalog, overlay: baseOverlay).resolved(using: store, city: nil, asOf: now)
            #expect(afterRestore.item(id: "bj_h1")?.editorialRecommended == false)
            #expect(afterRestore.item(id: "sh_h1")?.editorialRecommended == true)
        }

        // 2. Dangling symlink envelope.json fails closed in restore and mergedOverlay (with or without floor.json).
        do {
            let dir = try makeTempDir()
            defer { try? FileManager.default.removeItem(at: dir) }
            let store = LioPicksOverlayStore(directory: dir, build: 105, publicKey: key.publicKey.rawRepresentation, baseCatalog: catalog, clock: { now })
            #expect(try store.install(rev3Env, city: "beijing") == .adopted(3))
            let envURL = store.cacheDirectory(for: "beijing").appending(path: "envelope.json")
            try FileManager.default.removeItem(at: envURL)
            try FileManager.default.createSymbolicLink(
                atPath: envURL.path,
                withDestinationPath: dir.appending(path: "nonexistent-envelope").path
            )
            let reloaded = LioPicksOverlayStore(directory: dir, build: 105, publicKey: key.publicKey.rawRepresentation, baseCatalog: catalog, clock: { now })
            #expect(throws: LioPicksOverlayStore.Failure.storage) {
                try reloaded.restore(city: "beijing")
            }
            #expect(reloaded.verifiedOverlay(for: "beijing") == nil)
            let resolved = LioPicksCatalog(base: catalog, overlay: baseOverlay).resolved(using: reloaded, city: "beijing", asOf: now)
            #expect(resolved.item(id: "bj_h1")?.editorialRecommended == false)
            #expect(resolved.item(id: "sh_h1")?.editorialRecommended == true)
        }

        // 3. envelope.json present while floor.json is missing fails closed (never falls back to minRevision 1).
        do {
            let dir = try makeTempDir()
            defer { try? FileManager.default.removeItem(at: dir) }
            let store = LioPicksOverlayStore(directory: dir, build: 105, publicKey: key.publicKey.rawRepresentation, baseCatalog: catalog, clock: { now })
            #expect(try store.install(rev3Env, city: "beijing") == .adopted(3))
            try FileManager.default.removeItem(at: store.cacheDirectory(for: "beijing").appending(path: "floor.json"))

            let reloaded = LioPicksOverlayStore(directory: dir, build: 105, publicKey: key.publicKey.rawRepresentation, baseCatalog: catalog, clock: { now })
            #expect(throws: LioPicksOverlayStore.Failure.storage) {
                try reloaded.restore(city: "beijing")
            }
            #expect(reloaded.verifiedOverlay(for: "beijing") == nil)
            #expect(reloaded.revision(for: "beijing") == nil)
            let resolved = LioPicksCatalog(base: catalog, overlay: baseOverlay).resolved(using: reloaded, city: "beijing", asOf: now)
            #expect(resolved.item(id: "bj_h1")?.editorialRecommended == false)
            #expect(resolved.item(id: "sh_h1")?.editorialRecommended == true)
        }

        // 4. Crash after floor.json write leaves floor ahead of missing envelope.json;
        // rollback is blocked and retrying the same (rev, sha256) repairs envelope.json idempotently.
        do {
            let dir = try makeTempDir()
            defer { try? FileManager.default.removeItem(at: dir) }
            let store = LioPicksOverlayStore(directory: dir, build: 105, publicKey: key.publicKey.rawRepresentation, baseCatalog: catalog, clock: { now })
            #expect(try store.install(rev3Env, city: "beijing") == .adopted(3))
            let envURL = store.cacheDirectory(for: "beijing").appending(path: "envelope.json")
            try FileManager.default.removeItem(at: envURL)

            let reloaded = LioPicksOverlayStore(directory: dir, build: 105, publicKey: key.publicKey.rawRepresentation, baseCatalog: catalog, clock: { now })
            #expect(try reloaded.restore(city: "beijing") == nil)
            let whileMissing = LioPicksCatalog(base: catalog, overlay: baseOverlay).resolved(using: reloaded, city: nil, asOf: now)
            #expect(whileMissing.item(id: "bj_h1")?.editorialRecommended == false)
            #expect(whileMissing.item(id: "sh_h1")?.editorialRecommended == true)

            #expect(throws: LioPicksOverlayStore.Failure.revisionRollback) {
                try reloaded.install(rev2Env, city: "beijing")
            }
            #expect(try reloaded.install(rev3Env, city: "beijing") == .unchanged(3))
            #expect(reloaded.revision(for: "beijing") == 3)
            #expect(FileManager.default.fileExists(atPath: envURL.path))
        }
    }

    @Test @MainActor func rejectsMissingFloorWithRemainingZeroByteOrSymlinkEnvelopeWithoutDowngradeOrBadgeRevival() throws {
        let key = Curve25519.Signing.PrivateKey()
        let catalog = sampleCatalog()
        let now = Date(timeIntervalSince1970: TimeInterval(Self.baseTime))
        let badgeDate = dayDate(2026, 12, 22)
        let baseData = makeOverlayData(entriesJSON: "{\"bj_h1\":\(verifiedEntryJSON()),\"sh_h1\":\(verifiedEntryJSON())}")
        let baseOverlay = try LioPicksOverlay.decode(from: baseData)
        let rev5Data = makeOverlayData(entriesJSON: "{\"bj_h1\":\(verifiedEntryJSON(hours: "07:00-22:00"))}")
        let rev5Env = try signEnvelope(privateKey: key, revision: 5, overlayData: rev5Data)
        let rev2Data = makeOverlayData(entriesJSON: "{\"bj_h1\":\(verifiedEntryJSON(hours: "08:00-20:00"))}")
        let rev2Env = try signEnvelope(privateKey: key, revision: 2, overlayData: rev2Data)

        enum EnvelopeVariant {
            case preservedRev5
            case zeroByte
            case danglingSymlink
        }

        for variant in [EnvelopeVariant.preservedRev5, .zeroByte, .danglingSymlink] {
            let dir = try makeTempDir()
            defer { try? FileManager.default.removeItem(at: dir) }
            let store = LioPicksOverlayStore(directory: dir, build: 105, publicKey: key.publicKey.rawRepresentation, baseCatalog: catalog, clock: { now })
            #expect(try store.install(rev5Env, city: "beijing") == .adopted(5))

            let cityDir = store.cacheDirectory(for: "beijing")
            let floorURL = cityDir.appending(path: "floor.json")
            let envURL = cityDir.appending(path: "envelope.json")
            try FileManager.default.removeItem(at: floorURL)

            switch variant {
            case .preservedRev5:
                break
            case .zeroByte:
                try FileManager.default.removeItem(at: envURL)
                #expect(FileManager.default.createFile(atPath: envURL.path, contents: Data()))
            case .danglingSymlink:
                try FileManager.default.removeItem(at: envURL)
                try FileManager.default.createSymbolicLink(
                    atPath: envURL.path,
                    withDestinationPath: dir.appending(path: "nonexistent-envelope").path
                )
            }

            let reloaded = LioPicksOverlayStore(directory: dir, build: 105, publicKey: key.publicKey.rawRepresentation, baseCatalog: catalog, clock: { now })
            #expect(throws: LioPicksOverlayStore.Failure.storage) {
                try reloaded.restore(city: "beijing")
            }
            #expect(throws: LioPicksOverlayStore.Failure.storage) {
                try reloaded.install(rev2Env, city: "beijing")
            }
            #expect(!FileManager.default.fileExists(atPath: floorURL.path))
            #expect(reloaded.verifiedOverlay(for: "beijing") == nil)
            #expect(reloaded.revision(for: "beijing") == nil)

            switch variant {
            case .preservedRev5:
                #expect(try Data(contentsOf: envURL) == rev5Env)
            case .zeroByte:
                #expect(try Data(contentsOf: envURL).isEmpty)
            case .danglingSymlink:
                var info = stat()
                #expect(lstat(envURL.path, &info) == 0)
                #expect((info.st_mode & S_IFMT) == S_IFLNK)
            }

            for cityArg in [Optional("beijing"), nil] {
                let resolved = LioPicksCatalog(base: catalog, overlay: baseOverlay).resolved(using: reloaded, city: cityArg, asOf: now)
                let bjItem = try #require(resolved.item(id: "bj_h1"))
                #expect(!bjItem.editorialRecommended)
                #expect(!bjItem.hasVerifiedBadge(asOf: badgeDate))
                #expect(resolved.item(id: "sh_h1")?.editorialRecommended == true)
            }

            // Same-instance install after floor.json removal also fails closed and clears active memory.
            #expect(throws: LioPicksOverlayStore.Failure.storage) {
                try store.install(rev2Env, city: "beijing")
            }
            #expect(!FileManager.default.fileExists(atPath: floorURL.path))
            #expect(store.verifiedOverlay(for: "beijing") == nil)
            #expect(store.revision(for: "beijing") == nil)
            let sameStoreResolved = LioPicksCatalog(base: catalog, overlay: baseOverlay).resolved(using: store, city: "beijing", asOf: now)
            #expect(sameStoreResolved.item(id: "bj_h1")?.editorialRecommended == false)
            #expect(sameStoreResolved.item(id: "bj_h1")?.hasVerifiedBadge(asOf: badgeDate) == false)
        }
    }

    @Test @MainActor func revokedCityNeverFallsBackToBaseOverlayAfterExpiryRecheckOrCorruption() throws {
        let dir = try makeTempDir()
        defer { try? FileManager.default.removeItem(at: dir) }
        let key = Curve25519.Signing.PrivateKey()
        let catalog = sampleCatalog()
        let issued = Self.baseTime
        let expires = Self.baseTime + 3_600
        var clockNow = Date(timeIntervalSince1970: TimeInterval(issued + 10))

        let baseData = makeOverlayData(entriesJSON: "{\"bj_h1\":\(verifiedEntryJSON()),\"sh_h1\":\(verifiedEntryJSON())}")
        let baseOverlay = try LioPicksOverlay.decode(from: baseData)
        let revokedData = makeOverlayData(
            generatedOn: "2026-12-23",
            entriesJSON: "{\"bj_h1\":\(verifiedEntryJSON(recommended: false, reason: nil, status: "unknown", hours: nil, verifiedOn: nil, reviewDueOn: nil))}"
        )
        let revokedEnv = try signEnvelope(
            privateKey: key,
            revision: 6,
            issuedAt: issued,
            expiresAt: expires,
            overlayData: revokedData
        )

        let store = LioPicksOverlayStore(
            directory: dir,
            build: 105,
            publicKey: key.publicKey.rawRepresentation,
            baseCatalog: catalog,
            clock: { clockNow }
        )
        #expect(try store.install(revokedEnv, city: "beijing") == .adopted(6))

        // While valid: Beijing is revoked, Shanghai from baseOverlay stays intact.
        let activeMerged = LioPicksCatalog(base: catalog, overlay: baseOverlay).resolved(using: store, city: nil, asOf: clockNow)
        #expect(activeMerged.item(id: "bj_h1")?.editorialRecommended == false)
        #expect(activeMerged.item(id: "bj_h1")?.hasVerifiedBadge(asOf: dayDate(2026, 12, 23)) == false)
        #expect(activeMerged.item(id: "sh_h1")?.editorialRecommended == true)

        // After expiry: Beijing must NOT resurrect from baseOverlay (single-city or multi-city merge).
        clockNow = Date(timeIntervalSince1970: TimeInterval(expires))
        for cityArg in [Optional("beijing"), nil] {
            let expiredMerged = LioPicksCatalog(base: catalog, overlay: baseOverlay).resolved(using: store, city: cityArg, asOf: clockNow)
            #expect(expiredMerged.item(id: "bj_h1")?.editorialRecommended == false)
            #expect(expiredMerged.item(id: "bj_h1")?.hasVerifiedBadge(asOf: dayDate(2026, 12, 23)) == false)
            #expect(expiredMerged.item(id: "sh_h1")?.editorialRecommended == true)
        }

        // After recheck() drops the expired in-memory snapshot: still never resurrects from baseOverlay.
        store.recheck()
        #expect(store.verifiedOverlay(for: "beijing") == nil)
        for cityArg in [Optional("beijing"), nil] {
            let afterRecheck = LioPicksCatalog(base: catalog, overlay: baseOverlay).resolved(using: store, city: cityArg, asOf: clockNow)
            #expect(afterRecheck.item(id: "bj_h1")?.editorialRecommended == false)
            #expect(afterRecheck.item(id: "bj_h1")?.hasVerifiedBadge(asOf: dayDate(2026, 12, 23)) == false)
            #expect(afterRecheck.item(id: "sh_h1")?.editorialRecommended == true)
        }

        // Fresh store with corrupted envelope.json: never resurrects from baseOverlay (before or after restoreOverlay).
        let envURL = store.cacheDirectory(for: "beijing").appending(path: "envelope.json")
        try Data("corrupted".utf8).write(to: envURL, options: .atomic)
        let corruptStore = LioPicksOverlayStore(directory: dir, build: 105, publicKey: key.publicKey.rawRepresentation, baseCatalog: catalog, clock: { clockNow })
        let beforeRestore = LioPicksCatalog(base: catalog, overlay: baseOverlay).resolved(using: corruptStore, city: nil, asOf: clockNow)
        #expect(beforeRestore.item(id: "bj_h1")?.editorialRecommended == false)
        #expect(beforeRestore.item(id: "sh_h1")?.editorialRecommended == true)
        #expect(corruptStore.restoreOverlay(for: "beijing") == .empty)
        let afterRestore = LioPicksCatalog(base: catalog, overlay: baseOverlay).resolved(using: corruptStore, city: "beijing", asOf: clockNow)
        #expect(afterRestore.item(id: "bj_h1")?.editorialRecommended == false)
        #expect(afterRestore.item(id: "sh_h1")?.editorialRecommended == true)

        // Corrupted floor.json: restore throws storage and mergedOverlay still strips Beijing from baseOverlay.
        let floorURL = store.cacheDirectory(for: "beijing").appending(path: "floor.json")
        try Data("{bad".utf8).write(to: floorURL, options: .atomic)
        let corruptFloorStore = LioPicksOverlayStore(directory: dir, build: 105, publicKey: key.publicKey.rawRepresentation, baseCatalog: catalog, clock: { clockNow })
        #expect(throws: LioPicksOverlayStore.Failure.storage) {
            try corruptFloorStore.restore(city: "beijing")
        }
        let afterCorruptFloor = LioPicksCatalog(base: catalog, overlay: baseOverlay).resolved(using: corruptFloorStore, city: "beijing", asOf: clockNow)
        #expect(afterCorruptFloor.item(id: "bj_h1")?.editorialRecommended == false)
        #expect(afterCorruptFloor.item(id: "sh_h1")?.editorialRecommended == true)
    }

    @Test @MainActor func mergesMultipleCitiesViaNilCitySelector() throws {
        let dir = try makeTempDir()
        defer { try? FileManager.default.removeItem(at: dir) }
        let key = Curve25519.Signing.PrivateKey()
        let catalog = sampleCatalog()
        let now = Date(timeIntervalSince1970: TimeInterval(Self.baseTime))
        let store = LioPicksOverlayStore(directory: dir, build: 105, publicKey: key.publicKey.rawRepresentation, baseCatalog: catalog, clock: { now })

        let bjRevoked = makeOverlayData(
            generatedOn: "2026-12-23",
            entriesJSON: "{\"bj_h1\":\(verifiedEntryJSON(recommended: false, reason: nil, status: "unknown", hours: nil, verifiedOn: nil, reviewDueOn: nil))}"
        )
        let shActive = makeOverlayData(
            generatedOn: "2026-12-24",
            entriesJSON: "{\"sh_h1\":\(verifiedEntryJSON(reason: "Bund view"))}"
        )
        let bjEnv = try signEnvelope(privateKey: key, city: "beijing", revision: 2, overlayData: bjRevoked)
        let shEnv = try signEnvelope(privateKey: key, city: "shanghai", revision: 3, overlayData: shActive)
        #expect(try store.install(bjEnv, city: "beijing") == .adopted(2))
        #expect(try store.install(shEnv, city: "shanghai") == .adopted(3))

        let baseOverlay = try LioPicksOverlay.decode(from: makeOverlayData(entriesJSON: "{\"bj_h1\":\(verifiedEntryJSON())}"))
        let merged = store.mergedOverlay(with: baseOverlay, city: nil, asOf: now)
        let resolved = LioPicksCatalog(base: catalog, overlay: merged)
        #expect(resolved.item(id: "bj_h1")?.editorialRecommended == false)
        #expect(resolved.item(id: "sh_h1")?.editorialRecommended == true)
        #expect(resolved.item(id: "sh_h1")?.editorial.reason == "Bund view")
        #expect(merged.generatedOn?.description == "2026-12-24")
    }

    @Test func rejectsInvalidNumericTypesLimitsBase64SignaturesHexAndLifetime() throws {
        let key = Curve25519.Signing.PrivateKey()
        let catalog = sampleCatalog()
        let now = Date(timeIntervalSince1970: TimeInterval(Self.baseTime))
        let overlayData = makeOverlayData(entriesJSON: "{\"bj_h1\":\(verifiedEntryJSON())}")
        let validEnv = try signEnvelope(privateKey: key, overlayData: overlayData)
        let validText = String(decoding: validEnv, as: UTF8.self)

        // Non-integer manifest numbers (float, scientific, negative, string, bool, zero).
        let badRevisions = ["1.0", "1e5", "-1", "\"1\"", "true", "0"]
        for bad in badRevisions {
            let patched = Data(validText.replacingOccurrences(of: "\"revision\":1", with: "\"revision\":\(bad)").utf8)
            #expect(throws: LioPicksOverlayStore.Failure.invalidRevision) {
                try LioPicksOverlayStore.verifyEnvelope(patched, publicKey: key.publicKey.rawRepresentation, city: "beijing", build: 105, now: now, catalog: catalog)
            }
        }
        let badMinBuild = Data(validText.replacingOccurrences(of: "\"min_build\":105", with: "\"min_build\":105.0").utf8)
        #expect(throws: LioPicksOverlayStore.Failure.invalidMinBuild) {
            try LioPicksOverlayStore.verifyEnvelope(badMinBuild, publicKey: key.publicKey.rawRepresentation, city: "beijing", build: 105, now: now, catalog: catalog)
        }
        let badIssuedAt = Data(validText.replacingOccurrences(of: "\"issued_at\":\(Self.baseTime - 60)", with: "\"issued_at\":\(Self.baseTime - 60).5").utf8)
        #expect(throws: LioPicksOverlayStore.Failure.invalidLifetime) {
            try LioPicksOverlayStore.verifyEnvelope(badIssuedAt, publicKey: key.publicKey.rawRepresentation, city: "beijing", build: 105, now: now, catalog: catalog)
        }

        // Empty and oversized envelopes.
        #expect(throws: LioPicksOverlayStore.Failure.tooLarge) {
            try LioPicksOverlayStore.verifyEnvelope(Data(), publicKey: key.publicKey.rawRepresentation, city: "beijing", build: 105, now: now, catalog: catalog)
        }
        #expect(throws: LioPicksOverlayStore.Failure.tooLarge) {
            try LioPicksOverlayStore.verifyEnvelope(
                Data(repeating: 0x20, count: LioPicksOverlayStore.maxEnvelopeBytes + 1),
                publicKey: key.publicKey.rawRepresentation,
                city: "beijing",
                build: 105,
                now: now,
                catalog: catalog
            )
        }

        // Oversized decoded payload (> 1_048_576 bytes) inside an envelope under maxEnvelopeBytes.
        let oversizedPayload = Data(repeating: 0x61, count: LioPicksOverlayStore.maxOverlayBytes + 1)
        let oversizedPayloadEnv = try signEnvelope(privateKey: key, overlayData: oversizedPayload)
        #expect(oversizedPayloadEnv.count <= LioPicksOverlayStore.maxEnvelopeBytes)
        #expect(throws: LioPicksOverlayStore.Failure.tooLarge) {
            try LioPicksOverlayStore.verifyEnvelope(oversizedPayloadEnv, publicKey: key.publicKey.rawRepresentation, city: "beijing", build: 105, now: now, catalog: catalog)
        }

        // Non-canonical Base64 (whitespace and non-zero unused padding bits).
        let payloadB64 = overlayData.base64EncodedString()
        let spacedPayload = Data(validText.replacingOccurrences(of: "\"payload\":\"\(payloadB64)\"", with: "\"payload\":\"\(payloadB64)\\n\"").utf8)
        #expect(throws: LioPicksOverlayStore.Failure.invalidBase64) {
            try LioPicksOverlayStore.verifyEnvelope(spacedPayload, publicKey: key.publicKey.rawRepresentation, city: "beijing", build: 105, now: now, catalog: catalog)
        }
        let nonCanonicalBytes = Data([0x7b, 0x7d]) // "{}" -> base64 "e30=", unused pad bits make "e31=" non-canonical
        let nonCanonicalEnv = try signEnvelope(privateKey: key, overlayData: nonCanonicalBytes)
        let nonCanonicalText = String(decoding: nonCanonicalEnv, as: UTF8.self)
            .replacingOccurrences(of: "\"payload\":\"e30=\"", with: "\"payload\":\"e31=\"")
        #expect(throws: LioPicksOverlayStore.Failure.invalidBase64) {
            try LioPicksOverlayStore.verifyEnvelope(Data(nonCanonicalText.utf8), publicKey: key.publicKey.rawRepresentation, city: "beijing", build: 105, now: now, catalog: catalog)
        }

        // 63-byte and 65-byte signatures rejected.
        for length in [63, 65] {
            let wrongLenSigEnv = try signEnvelope(privateKey: key, overlayData: overlayData, signatureOverride: Data(repeating: 0x01, count: length))
            #expect(throws: LioPicksOverlayStore.Failure.invalidSignature) {
                try LioPicksOverlayStore.verifyEnvelope(wrongLenSigEnv, publicKey: key.publicKey.rawRepresentation, city: "beijing", build: 105, now: now, catalog: catalog)
            }
        }

        // Uppercase hex payload_sha256 rejected even when properly signed.
        let upperDigest = LioPicksOverlayStore.sha256Hex(overlayData).uppercased()
        let upperDigestEnv = try signEnvelope(privateKey: key, overlayData: overlayData, digestOverride: upperDigest)
        #expect(throws: LioPicksOverlayStore.Failure.invalidDigest) {
            try LioPicksOverlayStore.verifyEnvelope(upperDigestEnv, publicKey: key.publicKey.rawRepresentation, city: "beijing", build: 105, now: now, catalog: catalog)
        }

        // Invalid lifetimes: expires_at <= issued_at and > 30 days.
        for badExpiry in [Self.baseTime - 60, Self.baseTime - 61, (Self.baseTime - 60) + LioPicksOverlayStore.maxLifetimeSeconds + 1] {
            let badLifeEnv = try signEnvelope(privateKey: key, issuedAt: Self.baseTime - 60, expiresAt: badExpiry, overlayData: overlayData)
            #expect(throws: LioPicksOverlayStore.Failure.invalidLifetime) {
                try LioPicksOverlayStore.verifyEnvelope(badLifeEnv, publicKey: key.publicKey.rawRepresentation, city: "beijing", build: 105, now: now, catalog: catalog)
            }
        }
        let maxLifeEnv = try signEnvelope(
            privateKey: key,
            issuedAt: Self.baseTime - 60,
            expiresAt: (Self.baseTime - 60) + LioPicksOverlayStore.maxLifetimeSeconds,
            overlayData: overlayData
        )
        #expect(try LioPicksOverlayStore.verifyEnvelope(maxLifeEnv, publicKey: key.publicKey.rawRepresentation, city: "beijing", build: 105, now: now, catalog: catalog).manifest.revision == 1)
    }
}
