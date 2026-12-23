import CryptoKit
import Foundation
import Testing
@testable import CJLioUser

/// End-to-end verification of the first-edition Shanghai & Beijing pilot overlays (`#3541`)
/// through the real `g2c.content.picks.1` Ed25519 store (`LioPicksOverlayStore`) and `LioPicksCatalog`.
struct LioPicksPilotEndToEndTests {
    private static let baseTime: Int64 = 1_798_000_000 // 2026-12-23 UTC
    private static let defaultExpiry: Int64 = baseTime + 14 * 86_400

    private static let bannedCopyPattern =
        #"(?<![A-Za-z])(?:run|needs|unknown|scope|receipt|delivery|context|candidate|query|reconcil(?:e|iation)|backend|payload|idempotenc(?:y|e)|(?:version|request)\s+(?:number|id)|original\s+(?:request|action|operation)|(?:check|read|verify)\s+(?:the\s+)?result|pending\s+#\d+)(?![A-Za-z])"#

    private func repoRoot() -> URL {
        URL(fileURLWithPath: #filePath)
            .deletingLastPathComponent() // CJLioUserTests
            .deletingLastPathComponent() // Tests
            .deletingLastPathComponent() // CJShell
            .deletingLastPathComponent() // Modules
            .deletingLastPathComponent() // ios
            .deletingLastPathComponent() // repo root
    }

    private func pilotOverlayData(city: String) throws -> Data {
        let url = repoRoot().appending(path: "knowledge/places/picks/\(city).overlay.v1.json")
        return try Data(contentsOf: url)
    }

    private func makeTempDir() throws -> URL {
        let url = FileManager.default.temporaryDirectory
            .appendingPathComponent("lio-picks-pilot-e2e-\(UUID().uuidString)", isDirectory: true)
        try FileManager.default.createDirectory(at: url, withIntermediateDirectories: true)
        return url
    }

    private func signEnvelope(
        privateKey: Curve25519.Signing.PrivateKey,
        city: String,
        revision: Int,
        minBuild: Int = 105,
        issuedAt: Int64 = baseTime - 60,
        expiresAt: Int64 = defaultExpiry,
        overlayData: Data
    ) throws -> Data {
        let manifest = LioPicksOverlayStore.Manifest(
            schema: LioPicksOverlayStore.schemaVersion,
            city: city,
            revision: revision,
            minBuild: minBuild,
            issuedAt: issuedAt,
            expiresAt: expiresAt,
            payloadSHA256: LioPicksOverlayStore.sha256Hex(overlayData)
        )
        let signature = try privateKey.signature(for: manifest.canonicalBytes())
        let manifestJSON = String(decoding: manifest.canonicalBytes(), as: UTF8.self)
        return Data(
            "{\"manifest\":\(manifestJSON),\"payload\":\"\(overlayData.base64EncodedString())\",\"signature\":\"\(signature.base64EncodedString())\"}"
                .utf8
        )
    }

    private func locatePythonWithCryptography() -> String? {
        let candidates: [String?] = [
            ProcessInfo.processInfo.environment["G2C_PYTHON"],
            repoRoot().appending(path: ".venv/bin/python3").path,
            "/opt/homebrew/bin/python3",
            "/usr/bin/python3",
        ]
        for case let candidate? in candidates {
            guard FileManager.default.isExecutableFile(atPath: candidate) else { continue }
            let probe = Process()
            probe.executableURL = URL(fileURLWithPath: candidate)
            probe.arguments = ["-c", "import cryptography"]
            probe.standardOutput = Pipe()
            probe.standardError = Pipe()
            guard (try? probe.run()) != nil else { continue }
            probe.waitUntilExit()
            if probe.terminationStatus == 0 {
                return candidate
            }
        }
        return nil
    }

    private func signWithPythonPackager(
        python: String,
        seedFile: URL,
        city: String,
        overlayFile: URL,
        outFile: URL,
        revision: Int,
        issuedAt: Int64,
        expiresAt: Int64
    ) throws {
        let script = repoRoot().appending(path: "scripts/picks_pilot_pack.py").path
        let inputHandle = try FileHandle(forReadingFrom: seedFile)
        defer { try? inputHandle.close() }
        let proc = Process()
        proc.executableURL = URL(fileURLWithPath: python)
        proc.arguments = [
            "-B", script, "pack",
            "--city", city,
            "--overlay", overlayFile.path,
            "--revision", "\(revision)",
            "--min-build", "105",
            "--issued-at", "\(issuedAt)",
            "--expires-at", "\(expiresAt)",
            "--out", outFile.path,
            "--key-fd", "0",
        ]
        proc.standardInput = inputHandle
        let stdout = Pipe()
        let stderr = Pipe()
        proc.standardOutput = stdout
        proc.standardError = stderr
        try proc.run()
        proc.waitUntilExit()
        guard proc.terminationStatus == 0 else {
            let errText = String(decoding: stderr.fileHandleForReading.readDataToEndOfFile(), as: UTF8.self)
            Issue.record("Python pack failed for \(city): \(errText)")
            throw LioPicksOverlayStore.Failure.invalidSignature
        }
    }

    private func assertHonestPilotCatalog(
        _ picks: LioPicksCatalog,
        city: String,
        expectedRecommended: Int,
        expectedTotal: Int,
        asOf: Date
    ) throws {
        let banned = try NSRegularExpression(pattern: Self.bannedCopyPattern, options: [.caseInsensitive])
        let cityItems = picks.items(category: .forYou, city: city, sort: .smart, language: .english, asOf: asOf)
        #expect(cityItems.count == expectedTotal)
        let recommended = cityItems.filter(\.editorialRecommended)
        #expect(recommended.count == expectedRecommended)

        // Smart sort places every Lio Recommended item strictly ahead of non-recommended entries.
        let firstUnrecommended = cityItems.firstIndex { !$0.editorialRecommended }
        let lastRecommended = cityItems.lastIndex(where: \.editorialRecommended)
        if let firstUnrecommended, let lastRecommended {
            #expect(lastRecommended < firstUnrecommended)
        }

        for item in cityItems {
            #expect(item.place.city == city)
            #expect(item.star == nil)
            #expect(!item.hasStarRating)
            #expect(!item.hasVerifiedBadge(asOf: asOf))
            #expect(item.verifiedFacts(asOf: asOf).isEmpty)
            for key in LioPickFactKey.keys(for: item.place.category) {
                #expect(item.factState(key, asOf: asOf) == .unknown)
            }
            if item.editorialRecommended {
                let reason = try #require(item.editorial.reason)
                #expect(reason.contains("Trade-off:"))
                #expect(reason.unicodeScalars.count <= 280)
                if reason.contains("CNY") {
                    #expect(reason.contains("not a live rate"))
                }
                let range = NSRange(reason.startIndex..., in: reason)
                #expect(banned.firstMatch(in: reason, range: range) == nil)
            } else {
                #expect(item.editorial.reason == nil)
            }
        }
    }

    @Test func bundledCatalogDecodesPilotOverlaysWithZeroFabricatedFactsOrStars() throws {
        let catalog = LioPlaceCatalog.current
        let asOf = Date(timeIntervalSince1970: TimeInterval(Self.baseTime))
        #expect(!LioPicksCatalog(base: catalog, overlay: nil).offersStars)

        for (city, expectedTotal, expectedRec) in [("shanghai", 32, 13), ("beijing", 49, 21)] {
            let data = try pilotOverlayData(city: city)
            let overlay = try LioPicksOverlay.decode(from: data)
            #expect(overlay.generatedOn == LioCalendarDay(isoDate: "2026-12-23"))
            #expect(overlay.entries.count == expectedTotal)
            for placeID in overlay.entries.keys {
                let entry = try #require(catalog.entry(id: placeID))
                #expect(entry.place.city == city)
                #expect(LioPicksCategory.forYou.matches(entry.place.category))
            }
            let picks = LioPicksCatalog(base: catalog, overlay: overlay)
            try assertHonestPilotCatalog(
                picks,
                city: city,
                expectedRecommended: expectedRec,
                expectedTotal: expectedTotal,
                asOf: asOf
            )
        }
    }

    @Test @MainActor func realPilotOverlaysRoundTripThroughStoreAntiRollbackRevocationAndExpiry() async throws {
        let dir = try makeTempDir()
        defer { try? FileManager.default.removeItem(at: dir) }
        let key = Curve25519.Signing.PrivateKey()
        let catalog = LioPlaceCatalog.current
        let shRaw = try pilotOverlayData(city: "shanghai")
        let bjRaw = try pilotOverlayData(city: "beijing")
        let shEnv1 = try signEnvelope(privateKey: key, city: "shanghai", revision: 1, overlayData: shRaw)
        let bjEnv1 = try signEnvelope(privateKey: key, city: "beijing", revision: 1, overlayData: bjRaw)
        var clockNow = Date(timeIntervalSince1970: TimeInterval(Self.baseTime))

        let store = LioPicksOverlayStore(
            directory: dir,
            build: 105,
            publicKey: key.publicKey.rawRepresentation,
            origin: URL(string: "https://api.example.com"),
            baseCatalog: catalog,
            fetch: { url, _ in
                switch url.path {
                case "/v1/picks/shanghai.json": shEnv1
                case "/v1/picks/beijing.json": bjEnv1
                default: Data()
                }
            },
            clock: { clockNow }
        )

        #expect(try await store.refresh(city: "shanghai") == .adopted(1))
        #expect(try await store.refresh(city: "beijing") == .adopted(1))
        #expect(try await store.refresh(city: "shanghai") == .unchanged(1))

        let merged = LioPicksCatalog(base: catalog, overlay: .empty).resolved(using: store, city: nil, asOf: clockNow)
        try assertHonestPilotCatalog(merged, city: "shanghai", expectedRecommended: 13, expectedTotal: 32, asOf: clockNow)
        try assertHonestPilotCatalog(merged, city: "beijing", expectedRecommended: 21, expectedTotal: 49, asOf: clockNow)

        // Fresh store restores both cities independently from disk.
        let reloaded = LioPicksOverlayStore(
            directory: dir,
            build: 105,
            publicKey: key.publicKey.rawRepresentation,
            baseCatalog: catalog,
            clock: { clockNow }
        )
        #expect(try reloaded.restore(city: "shanghai") == 1)
        #expect(try reloaded.restore(city: "beijing") == 1)

        // Cross-city mismatch rejected.
        #expect(throws: LioPicksOverlayStore.Failure.cityMismatch) {
            try reloaded.install(shEnv1, city: "beijing")
        }

        // Rev 2 revokes one Shanghai recommendation (pl_sh_qibao) while keeping Beijing untouched.
        let shRev2Text = String(decoding: shRaw, as: UTF8.self)
            .replacingOccurrences(
                of: "\"pl_sh_qibao\":{\"editorial_reason\":\"Canal-side old town in Minhang with stone bridges and lane strolls accessible inside city limits. Trade-off: busier and more compact than farther water towns, and transit from the Bund still takes planning; weekday mornings are calmer.\",\"editorial_recommended\":true,",
                with: "\"pl_sh_qibao\":{\"editorial_reason\":null,\"editorial_recommended\":false,"
            )
        let shRev2Raw = Data(shRev2Text.utf8)
        #expect(shRev2Raw != shRaw)
        let shEnv2 = try signEnvelope(privateKey: key, city: "shanghai", revision: 2, overlayData: shRev2Raw)
        #expect(try reloaded.install(shEnv2, city: "shanghai") == .adopted(2))

        // Rollback to rev 1 is blocked by floor watermark.
        #expect(throws: LioPicksOverlayStore.Failure.revisionRollback) {
            try reloaded.install(shEnv1, city: "shanghai")
        }

        // Even with rev 1 passed as base overlay, rev 2 revocation strips pl_sh_qibao immediately.
        let shRev1Overlay = try LioPicksOverlay.decode(from: shRaw)
        let afterRevoke = LioPicksCatalog(base: catalog, overlay: shRev1Overlay).resolved(using: reloaded, city: nil, asOf: clockNow)
        #expect(afterRevoke.item(id: "pl_sh_qibao")?.editorialRecommended == false)
        #expect(afterRevoke.item(id: "pl_sh_waitan")?.editorialRecommended == true)
        #expect(afterRevoke.item(id: "pl_bj_gugong")?.editorialRecommended == true)
        try assertHonestPilotCatalog(afterRevoke, city: "shanghai", expectedRecommended: 12, expectedTotal: 32, asOf: clockNow)
        try assertHonestPilotCatalog(afterRevoke, city: "beijing", expectedRecommended: 21, expectedTotal: 49, asOf: clockNow)

        // Advancing clock to expires_at automatically drops both overlays.
        clockNow = Date(timeIntervalSince1970: TimeInterval(Self.defaultExpiry))
        #expect(reloaded.verifiedOverlay(for: "shanghai") == nil)
        #expect(reloaded.verifiedOverlay(for: "beijing") == nil)
    }

    @Test @MainActor func crossLanguagePythonSignedPilotEnvelopesVerifyInSwiftStore() async throws {
        guard let python = locatePythonWithCryptography() else {
            return
        }
        let dir = try makeTempDir()
        defer { try? FileManager.default.removeItem(at: dir) }

        let key = Curve25519.Signing.PrivateKey()
        let seedFile = dir.appending(path: "ephemeral_b105.seed")
        try key.rawRepresentation.write(to: seedFile, options: .atomic)
        try FileManager.default.setAttributes([.posixPermissions: 0o600], ofItemAtPath: seedFile.path)

        let shOverlayFile = repoRoot().appending(path: "knowledge/places/picks/shanghai.overlay.v1.json")
        let bjOverlayFile = repoRoot().appending(path: "knowledge/places/picks/beijing.overlay.v1.json")
        let shEnvFile = dir.appending(path: "shanghai.json")
        let bjEnvFile = dir.appending(path: "beijing.json")

        try signWithPythonPackager(
            python: python,
            seedFile: seedFile,
            city: "shanghai",
            overlayFile: shOverlayFile,
            outFile: shEnvFile,
            revision: 1,
            issuedAt: Self.baseTime - 60,
            expiresAt: Self.defaultExpiry
        )
        try signWithPythonPackager(
            python: python,
            seedFile: seedFile,
            city: "beijing",
            overlayFile: bjOverlayFile,
            outFile: bjEnvFile,
            revision: 1,
            issuedAt: Self.baseTime - 60,
            expiresAt: Self.defaultExpiry
        )

        let shEnv = try Data(contentsOf: shEnvFile)
        let bjEnv = try Data(contentsOf: bjEnvFile)
        let now = Date(timeIntervalSince1970: TimeInterval(Self.baseTime))
        let cacheDir = dir.appending(path: "cache", directoryHint: .isDirectory)
        let store = LioPicksOverlayStore(
            directory: cacheDir,
            build: 105,
            publicKey: key.publicKey.rawRepresentation,
            origin: URL(string: "https://api.example.com"),
            baseCatalog: .current,
            fetch: { url, _ in
                switch url.path {
                case "/v1/picks/shanghai.json": shEnv
                case "/v1/picks/beijing.json": bjEnv
                default: Data()
                }
            },
            clock: { now }
        )

        #expect(try await store.refresh(city: "shanghai") == .adopted(1))
        #expect(try await store.refresh(city: "beijing") == .adopted(1))

        let resolved = LioPicksCatalog(base: .current, overlay: .empty).resolved(using: store, city: nil, asOf: now)
        try assertHonestPilotCatalog(resolved, city: "shanghai", expectedRecommended: 13, expectedTotal: 32, asOf: now)
        try assertHonestPilotCatalog(resolved, city: "beijing", expectedRecommended: 21, expectedTotal: 49, asOf: now)

        // Check Build 103 public key isolation against Python-signed envelope.
        let b103Key = try #require(Data(base64Encoded: LioPicksOverlayStore.forbiddenBuild103PublicKeyBase64))
        #expect(throws: LioPicksOverlayStore.Failure.forbiddenBuild103Key) {
            try LioPicksOverlayStore.verifyEnvelope(shEnv, publicKey: b103Key, city: "shanghai", build: 105, now: now, catalog: .current)
        }
    }
}
