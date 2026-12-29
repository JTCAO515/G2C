import CryptoKit
import Foundation
import Testing
@testable import CJLioUser

@MainActor private final class Signal {
    private var fired = false
    private var waiter: CheckedContinuation<Void, Never>?

    func fire() {
        fired = true
        let continuation = waiter
        waiter = nil
        continuation?.resume()
    }

    func wait() async {
        if fired || Task.isCancelled { return }
        await withTaskCancellationHandler {
            await withCheckedContinuation { continuation in
                if fired || Task.isCancelled {
                    continuation.resume()
                } else {
                    waiter = continuation
                }
            }
        } onCancel: {
            Task { @MainActor in self.fire() }
        }
    }
}

@MainActor private final class ContentFixture {
    let directory = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString)
    let key = Curve25519.Signing.PrivateKey()
    let origin = URL(string: "http://127.0.0.1:8080")!
    let ids = LioPlaceCatalog.current.hotels.filter { $0.place.city == "beijing" && !$0.isDevelopment }.map(\.id)
    var now = 1_797_825_600
    var document: Data?
    var image: Data?
    var requests: [String] = []
    var delay: CheckedContinuation<Void, Never>?
    let assetStarted = Signal()

    func releaseAsset() {
        waiting = false
        let continuation = delay
        delay = nil
        continuation?.resume()
    }

    func remove() throws {
        try FileManager.default.removeItem(at: directory)
    }

    func pointer() throws -> URL {
        let installation = directory.appending(path: "one")
        let files = try FileManager.default.contentsOfDirectory(at: installation, includingPropertiesForKeys: nil)
        let scope = try #require(files.first { $0.lastPathComponent != "bucket" })
        return scope.appending(path: "beijing.plist")
    }

    func png(_ scale: Int) throws -> Data {
        let base = URL(fileURLWithPath: #filePath).deletingLastPathComponent().deletingLastPathComponent()
            .deletingLastPathComponent()
        return try Data(contentsOf: base.appending(path:
            "Sources/CJLioUser/Resources/LioAssets.xcassets/MetroTile-beijing.imageset/tile@\(scale)x.png"))
    }

    func fetch(_ url: URL, _ limit: Int) async throws -> Data {
        #expect(url.host == origin.host && url.query == nil && url.fragment == nil)
        requests.append(url.path)
        if url.path == "/v1/app-content/beijing.json", let document {
            #expect(limit == 65536)
            return document
        }
        if url.path.hasPrefix("/v1/app-content/assets/"), let image {
            if waiting {
                await withCheckedContinuation { continuation in
                    delay = continuation
                    assetStarted.fire()
                }
            }
            return image
        }
        throw URLError(.notConnectedToInternet)
    }
    var waiting = false

    func client(bucket: Int = 4999, installation: String = "one", build: Int = 103) throws -> LioAppContent {
        try LioAppContent(directory: directory.appending(path: installation), build: build,
                          publicKey: key.publicKey.rawRepresentation, origin: origin,
                          fetch: { try await self.fetch($0, $1) },
                          clock: { Date(timeIntervalSince1970: TimeInterval(self.now)) }, draw: { bucket })
    }

    func betaClient() throws -> LioAppContent {
        let hk = URL(string: "https://api-beta.go2china.space")!
        return try LioAppContent(directory: directory.appending(path: "one"), build: 103,
                                  publicKey: key.publicKey.rawRepresentation, origin: hk, target: .hongKong,
                                  fetch: { url, limit in
            let request = try LioContentTarget.hongKong.request(url)
            #expect(request.httpMethod == "GET" && request.httpBody == nil)
            #expect(request.allHTTPHeaderFields?.count == 1 && !request.httpShouldHandleCookies)
            #expect(request.value(forHTTPHeaderField: "X-G2C-Content") == "internal-103")
            return try await self.fetch(self.origin.appending(path: url.path), limit)
        }, clock: { Date(timeIntervalSince1970: TimeInterval(self.now)) }, draw: { 2499 })
    }

    func betaEnvelope(_ revision: Int, _ png: Data? = nil, rollout: Int = 10000) throws -> Data {
        var content = payload(revision, png, rollout: rollout)
        content["environment"] = "hk-beta"
        return try signed(content)
    }

    func payload(_ revision: Int, _ png: Data? = nil, rollout: Int = 10_000, build: Int = 103) -> [String: Any] {
        let hotel: [String: Any] = [
            "id": ids[0], "intro_short_zh": "合成介绍 \(revision)", "intro_short_en": "Fixture \(revision)",
            "source": "curated-bj-01", "verified_at": now - 60, "valid_until": now + 100
        ]
        var value: [String: Any] = [
            "schema": "g2c.content.1", "environment": "local", "channel": "internal", "city": "beijing",
            "capabilities": ["metro_tile", "hotel_intro", "stay_order"], "min_build": build, "max_build": build,
            "issued_at": now, "expires_at": now + 600, "rollout_bps": rollout, "revision": revision,
            "metro_tile": NSNull(), "hotels": [hotel], "stay_order": Array(ids.reversed())
        ]
        if let png { value["metro_tile"] = ["bytes": png.count, "sha256": LioContentManifest.digest(png)] }
        return value
    }

    func signed(_ value: [String: Any]) throws -> Data {
        try signedBytes(JSONSerialization.data(withJSONObject: value, options: [.sortedKeys]))
    }

    func signedBytes(_ bytes: Data) throws -> Data {
        try JSONSerialization.data(withJSONObject: [
            "payload": bytes.base64EncodedString(), "signature": key.signature(for: bytes).base64EncodedString()
        ])
    }

    func rejected(_ client: LioAppContent, keeping revision: Int?) async {
        do {
            _ = try await client.refresh(city: "beijing")
            Issue.record("Accepted invalid content")
        } catch {
            #expect(client.revision(for: "beijing") == revision)
        }
    }
}

@MainActor struct LioAppContentTests {
    @Test func signedBetaBuildAndExactAnonymousResourcePaths() throws {
        // LioBetaContent stays strictly bound to the authorized internal-103 channel (build "103" only).
        for value: String? in [nil, "102", "104", "0103", "103 "] {
            #expect(!LioBetaContent.eligible(build: value, beta: true, device: true))
        }
        #expect(!LioBetaContent.eligible(build: "103", beta: false, device: true))
        #expect(!LioBetaContent.eligible(build: "103", beta: true, device: false))
        #expect(LioBetaContent.eligible(build: "103", beta: true, device: true))
        let target = LioContentTarget.hongKong
        let host = "https://api-beta.go2china.space"
        let path = "/v1/app-content/beijing.json"
        for text in ["https://example.com" + path, "http://api-beta.go2china.space" + path, host + ":443" + path,
                     host + path + "?a=b", host + path + "#q", host + "/v1/app-content/shanghai.json",
                     host + "/v1/app-content/assets/not-a-digest.png", host + "/v1/app-content/../beijing.json"] {
            let url = try #require(URL(string: text))
            #expect(throws: LioAppContent.Failure.target) { try target.request(url) }
        }
        let endpoint = try #require(URL(string: host))
        #expect(!LioContentTarget.local.accepts(endpoint))
        #expect(!target.accepts(ContentFixture().origin))
        #expect(try LioContentTarget.local.request(ContentFixture().origin).value(forHTTPHeaderField: "X-G2C-Content") == nil)
    }

    @Test func controlledBuildRangeIsolatesCachesPerBuild() async throws {
        let f = ContentFixture()
        defer { try? f.remove() }
        for rejectedBuild in [0, 102, 105] {
            #expect(throws: LioAppContent.Failure.target) { try f.client(build: rejectedBuild) }
        }
        let build103 = try f.client(build: 103)
        let build104 = try f.client(build: 104)
        let doc103 = try f.signed(f.payload(1, build: 103))
        let doc104 = try f.signed(f.payload(2, build: 104))
        var spanning = f.payload(3, build: 103)
        spanning["max_build"] = 104
        let docSpanning = try f.signed(spanning)

        f.document = doc103
        #expect(try await build103.refresh(city: "beijing") == .adopted(1))
        #expect(try build104.restore(city: "beijing") == nil)
        await f.rejected(build104, keeping: nil)

        // LioContentManifest pins exact min_build == max_build == build until multi-build manifests are authorized.
        f.document = docSpanning
        await f.rejected(build103, keeping: 1)
        await f.rejected(build104, keeping: nil)

        f.document = doc104
        #expect(try await build104.refresh(city: "beijing") == .adopted(2))
        await f.rejected(build103, keeping: 1)
        #expect(try f.client(build: 103).restore(city: "beijing") == 1)
        #expect(try f.client(build: 104).restore(city: "beijing") == 2)

        let installation = f.directory.appending(path: "one")
        let scopes = try FileManager.default.contentsOfDirectory(at: installation, includingPropertiesForKeys: nil)
            .filter { $0.lastPathComponent != "bucket" }
        #expect(scopes.count == 2)
        for scope in scopes {
            #expect(FileManager.default.fileExists(atPath: scope.appending(path: "beijing.plist").path))
        }
        #expect(f.requests.allSatisfy { $0 == "/v1/app-content/beijing.json" })
    }

    @Test func betaAndLocalRejectEachOthersSignedContentsAndKeepSeparateStorage() async throws {
        let f = ContentFixture()
        let local = try f.client()
        defer { try? f.remove() }
        let hk = try f.betaClient()
        #expect(local.bucket == 4999 && hk.bucket == 2499)
        f.document = try f.signed(f.payload(4))
        try await local.refresh(city: "beijing")
        #expect(try hk.restore(city: "beijing") == nil)
        await f.rejected(hk, keeping: nil)
        let picture = try f.png(2)
        f.document = try f.betaEnvelope(1, picture)
        f.image = picture
        #expect(try await hk.refresh(city: "beijing") == .adopted(1))
        #expect(hk.snapshot(for: "beijing")?.image?.width == 248)
        #expect(f.requests.last == "/v1/app-content/assets/" + LioContentManifest.digest(picture) + ".png")
        await f.rejected(local, keeping: 4)
        #expect(try f.client().restore(city: "beijing") == 4)
        #expect(try f.betaClient().restore(city: "beijing") == 1)
    }

    @Test func betaDisplayAndManualCheckTrackWhatIsActuallyActive() async throws {
        let f = ContentFixture()
        defer { try? f.remove() }
        func controller() -> LioBetaContent {
            LioBetaContent(clock: { Date(timeIntervalSince1970: Double(f.now)) }) { try f.betaClient() }
        }
        let live = controller()
        f.document = try f.betaEnvelope(1)
        await live.check()
        #expect(live.state == .current(1))
        #expect(live.client?.revision(for: "beijing") == 1)
        f.document = try f.betaEnvelope(2, rollout: 2499)
        f.now += 60
        await live.check()
        #expect(f.requests.count == 1)
        await live.check(manual: true)
        #expect(live.state == .outside(2))
        #expect(live.client?.revision(for: "beijing") == 1)
        let cold = controller()
        f.document = nil
        await cold.check()
        #expect(cold.state == .offline && cold.client?.revision(for: "beijing") == 1)
        f.document = try f.signed(f.payload(3))
        await cold.check(manual: true)
        #expect(cold.state == .rejected && cold.client?.revision(for: "beijing") == 1)
        f.now += 301
        f.document = try f.betaEnvelope(3)
        await cold.check()
        #expect(cold.state == .current(3))
        f.now += 600
        cold.client?.recheck()
        #expect(cold.client?.revision(for: "beijing") == nil)
    }

    @Test(.timeLimit(.minutes(1))) func concurrentManualAndAutomaticChecksUseOneRequestPair() async throws {
        let f = ContentFixture()
        defer { try? f.remove() }
        let live = LioBetaContent { try f.betaClient() }
        f.image = try f.png(2)
        f.document = try f.betaEnvelope(1, f.image)
        f.waiting = true
        let checking = Task {
            await live.check()
            f.assetStarted.fire()
        }
        await f.assetStarted.wait()
        guard f.delay != nil else {
            f.releaseAsset()
            checking.cancel()
            await checking.value
            Issue.record("Missing tile request")
            return
        }
        await live.check(manual: true)
        await live.check()
        #expect(live.state == .checking && live.client?.revision(for: "beijing") == nil)
        #expect(f.requests.count == 2)
        f.releaseAsset()
        await checking.value
        #expect(live.state == .current(1) && f.requests.count == 2)
    }

    @Test func sameInstallationRolloutOfflineAndRollback() async throws {
        let f = ContentFixture()
        let inside = try f.client()
        defer { try? f.remove() }
        let outside = try f.client(bucket: 5000, installation: "two")
        let a = try f.png(2), b = try f.png(3)
        let catalog = LioPlaceCatalog.current
        let place = try #require(catalog.entry(id: f.ids[0])).place
        #expect(f.ids.count == 6)
        #expect(throws: LioAppContent.Failure.target) { try f.client(build: 102) }
        #expect(f.requests.isEmpty)
        f.document = try f.signed(f.payload(1, a))
        f.image = a
        for client in [inside, outside] {
            #expect(try await client.refresh(city: "beijing") == .adopted(1))
            #expect(client.snapshot(for: "beijing")?.image?.width == 248)
        }
        let before = try #require(f.document)
        var next = f.payload(2, b, rollout: 5000)
        next["stay_order"] = f.ids
        f.document = try f.signed(next)
        f.image = b
        #expect(try await outside.refresh(city: "beijing") == .outsideRollout(2))
        #expect(outside.revision(for: "beijing") == 1)
        #expect(f.requests.last == "/v1/app-content/beijing.json")
        #expect(try await inside.refresh(city: "beijing") == .adopted(2))
        #expect(inside.snapshot(for: "beijing")?.image?.width == 372)
        #expect(inside.intro(for: place)?.text(.chinese) == "合成介绍 2")
        #expect(inside.intro(for: place)?.text(.english) == "Fixture 2")
        #expect(inside.snapshot(for: "shanghai") == nil)
        let restarted = try f.client(bucket: 9000)
        #expect(restarted.bucket == inside.bucket)
        f.document = nil
        #expect(try restarted.restore(city: "beijing") == 2)
        await f.rejected(restarted, keeping: 2)
        f.document = before
        await f.rejected(restarted, keeping: 2)
        await f.rejected(outside, keeping: 1)
        var rollback = f.payload(1, a)
        rollback["revision"] = 3
        f.document = try f.signed(rollback)
        f.image = nil
        let reads = f.requests.count
        #expect(try await restarted.refresh(city: "beijing") == .adopted(3))
        #expect(f.requests.count == reads + 1)
        #expect(restarted.snapshot(for: "beijing")?.image?.width == 248)
        #expect(restarted.intro(for: place)?.text(.english) == "Fixture 1")
        #expect(try await restarted.refresh(city: "beijing") == .unchanged(3))
        var selection = LioStaySelection()
        let previous = selection.results(in: catalog, language: .english)
        let shown = selection.results(in: catalog, language: .english, content: restarted)
        #expect(shown.filter { $0.place.city == "beijing" }.map(\.id) == Array(f.ids.reversed()))
        #expect(previous.map(\.place.city) == shown.map(\.place.city))
        #expect(previous.filter { $0.place.city != "beijing" } == shown.filter { $0.place.city != "beijing" })
        selection.selectCity("beijing")
        selection.filter.band = .under500
        #expect(selection.results(in: catalog, language: .english, content: restarted).map(\.id) == ["pl_bj_shoudujichangwanfeng", "pl_bj_haidianyalexuan"])
        selection.byName = true
        #expect(selection.results(in: catalog, language: .english, content: restarted)
                == selection.results(in: catalog, language: .english))
        var bundled = f.payload(4)
        bundled["hotels"] = []
        bundled["stay_order"] = []
        f.document = try f.signed(bundled)
        #expect(try await restarted.refresh(city: "beijing") == .adopted(4))
        #expect(restarted.snapshot(for: "beijing")?.image == nil && restarted.intro(for: place) == nil)
        #expect(restarted.smartOrder(previous) == previous)
    }

    @Test func signatureShapeExpiryAndAuthority() async throws {
        let f = ContentFixture()
        let client = try f.client()
        defer { try? f.remove() }
        let payload = f.payload(1)
        f.document = try ContentFixture().signed(payload)
        await f.rejected(client, keeping: nil)
        let body = try JSONSerialization.data(withJSONObject: payload)
        let duplicate = Data("{\"revision\":1,".utf8) + body.dropFirst()
        f.document = try f.signedBytes(duplicate)
        await f.rejected(client, keeping: nil)
        f.document = Data(repeating: 65, count: 65537)
        await f.rejected(client, keeping: nil)
        let invalid: [String: Any] = [
            "schema": "g2c.content.2", "environment": "prod", "channel": "public", "city": "shanghai",
            "revision": true, "rollout_bps": 0, "min_build": 102, "max_build": 104, "capabilities": ["stay_order"],
            "issued_at": f.now + 1, "expires_at": f.now + 2_592_001, "action": "pay", "stay_order": [f.ids[0]],
            "metro_tile": ["sha256": String(repeating: "a", count: 64), "bytes": 2097153]
        ]
        for (key, value) in invalid {
            var row = payload
            row[key] = value
            f.document = try f.signed(row)
            await f.rejected(client, keeping: nil)
        }
        let hotel = try #require((payload["hotels"] as? [[String: Any]])?.first)
        let changes: [(String, Any)] = [
            ("id", "other"), ("price", 5), ("source", "https://invalid.example"), ("intro_short_en", ""),
            ("intro_short_zh", "<b>test"), ("intro_short_en", "example.com"), ("intro_short_en", "ＴＥＬ:123"),
            ("intro_short_zh", "a\nb"), ("intro_short_zh", String(repeating: "汉", count: 281)),
            ("verified_at", f.now + 1), ("valid_until", f.now)
        ]
        for (key, value) in changes {
            var row = payload
            row["hotels"] = [hotel.merging([key: value]) { _, updated in updated }]
            f.document = try f.signed(row)
            await f.rejected(client, keeping: nil)
        }
        #expect(f.requests.allSatisfy { $0 == "/v1/app-content/beijing.json" })
    }

    @Test func damagedOrInterruptedTileAndClockRollback() async throws {
        let f = ContentFixture()
        let client = try f.client()
        defer { try? f.remove() }
        let a = try f.png(2), b = try f.png(3)
        let place = try #require(LioPlaceCatalog.current.entry(id: f.ids[0])).place
        f.document = try f.signed(f.payload(1, a))
        f.image = a
        try await client.refresh(city: "beijing")
        f.document = try f.signed(f.payload(2, b))
        for image in [nil, a, Data(b.dropLast())] {
            f.image = image
            await f.rejected(client, keeping: 1)
        }
        let bad = Data("not an image".utf8)
        f.document = try f.signed(f.payload(2, bad))
        f.image = bad
        await f.rejected(client, keeping: 1)
        let fresh = try f.client()
        #expect(try fresh.restore(city: "beijing") == 1)
        f.now += 100
        fresh.recheck()
        #expect(fresh.intro(for: place) == nil && fresh.revision(for: "beijing") == 1)
        f.now += 500
        fresh.recheck()
        #expect(fresh.revision(for: "beijing") == nil)
        f.now -= 590
        #expect(throws: LioAppContent.Failure.clock) { try f.client().restore(city: "beijing") }
        f.now += 590
        #expect(throws: LioAppContent.Failure.expired) { try f.client().restore(city: "beijing") }
    }

    @Test func corruptDiskIsRejectedAndAnIntactDownloadCanRepairTheImage() async throws {
        let f = ContentFixture()
        let first = try f.client()
        defer { try? f.remove() }
        let tile = try f.png(2)
        f.image = tile
        f.document = try f.signed(f.payload(1, tile))
        try await first.refresh(city: "beijing")
        let installation = f.directory.appending(path: "one")
        let children = try FileManager.default.contentsOfDirectory(at: installation, includingPropertiesForKeys: nil)
        let scope = try #require(children.first { $0.lastPathComponent != "bucket" })
        let png = scope.appending(path: LioContentManifest.digest(tile) + ".png")
        try Data(tile.dropLast()).write(to: png)
        let restarted = try f.client()
        #expect(throws: LioAppContent.Failure.image) { try restarted.restore(city: "beijing") }
        #expect(restarted.revision(for: "beijing") == nil)
        #expect(try await restarted.refresh(city: "beijing") == .adopted(1))
        #expect(try Data(contentsOf: png) == tile)
        let pointer = scope.appending(path: "beijing.plist")
        try Data("damaged".utf8).write(to: pointer)
        #expect(throws: (any Error).self) { try restarted.restore(city: "beijing") }
        #expect(restarted.revision(for: "beijing") == nil)
        try Data("10000".utf8).write(to: installation.appending(path: "bucket"))
        #expect(throws: LioAppContent.Failure.storage) { try f.client() }
    }

    @Test func rejectedTargetsAndTamperingNeverFetchAnAsset() async throws {
        let f = ContentFixture()
        let client = try f.client()
        defer { try? f.remove() }
        for origin in ["http://example.com", "http://127.0.0.1/subpath", "http://127.0.0.1/?query"] {
            let url = try #require(URL(string: origin))
            #expect(throws: LioAppContent.Failure.target) {
                try LioAppContent(directory: f.directory, build: 103, publicKey: f.key.publicKey.rawRepresentation,
                                  origin: url) { _, _ in throw URLError(.unsupportedURL) }
            }
        }
        await #expect(throws: LioAppContent.Failure.target) { try await client.refresh(city: "../beijing") }
        #expect(f.requests.isEmpty)
        let first = f.payload(1)
        let raw = try f.signed(first)
        var outer = try #require(JSONSerialization.jsonObject(with: raw) as? [String: String])
        for replacement in ["!", outer["signature"]!.replacingOccurrences(of: "=", with: "")] {
            var changed = outer
            changed["signature"] = replacement
            f.document = try JSONSerialization.data(withJSONObject: changed)
            await f.rejected(client, keeping: nil)
        }
        outer["payload"] = try JSONSerialization.data(withJSONObject: f.payload(2)).base64EncodedString()
        f.document = try JSONSerialization.data(withJSONObject: outer)
        await #expect(throws: LioAppContent.Failure.signature) { try await client.refresh(city: "beijing") }
        f.document = raw
        try await client.refresh(city: "beijing")
        var changed = first
        changed["stay_order"] = []
        f.document = try f.signed(changed)
        await #expect(throws: LioAppContent.Failure.replay) { try await client.refresh(city: "beijing") }
        let otherKey = Curve25519.Signing.PrivateKey().publicKey.rawRepresentation
        let isolated = try LioAppContent(directory: f.directory.appending(path: "one"), build: 103,
                                         publicKey: otherKey, origin: f.origin) { _, _ in throw URLError(.cancelled) }
        #expect(try isolated.restore(city: "beijing") == nil)
        #expect(f.requests.allSatisfy { $0 == "/v1/app-content/beijing.json" })
    }

    @Test(arguments: [2499, 2500])
    func onlyTheOriginalActiveEnvelopeCanSurviveRestart(bucket: Int) async throws {
        let f = ContentFixture()
        let current = try f.client(bucket: bucket)
        defer { try? f.remove() }
        let a = try f.png(2), b = try f.png(3)
        let one = try f.signed(f.payload(1, a))
        let two = try f.signed(f.payload(2, b, rollout: 2500))
        let three = try f.signed(f.payload(3, a, rollout: 2500))
        for (document, image) in [(one, a), (two, b), (three, a)] {
            f.document = document
            f.image = image
            try await current.refresh(city: "beijing")
        }
        let expected = bucket == 2499 ? 3 : 1
        let normal = try f.client()
        #expect(try normal.restore(city: "beijing") == expected)
        f.document = two
        await #expect(throws: LioAppContent.Failure.replay) { try await normal.refresh(city: "beijing") }

        // Replace only the active bytes. Both replacements are valid signatures for this installation.
        let file = try f.pointer()
        let object = try PropertyListSerialization.propertyList(from: Data(contentsOf: file), format: nil)
        var record = try #require(object as? [String: Any])
        #expect(record["latest"] as? Int == 3)
        record["active"] = bucket == 2499 ? two : try f.signed(f.payload(1, b))
        try b.write(to: file.deletingLastPathComponent().appending(path: LioContentManifest.digest(b) + ".png"))
        try PropertyListSerialization.data(fromPropertyList: record, format: .binary, options: 0).write(to: file)
        let restarted = try f.client()
        #expect(throws: LioAppContent.Failure.storage) { try restarted.restore(city: "beijing") }
        #expect(restarted.revision(for: "beijing") == nil)
    }

    @Test func unboundCacheDoesNotAuthorizeRestoreOrPreventANewSignedAdoption() async throws {
        let f = ContentFixture()
        let client = try f.client()
        defer { try? f.remove() }
        f.document = try f.signed(f.payload(1))
        try await client.refresh(city: "beijing")
        let file = try f.pointer()
        let object = try PropertyListSerialization.propertyList(from: Data(contentsOf: file), format: nil)
        var record = try #require(object as? [String: Any])
        record["adopted"] = nil
        try PropertyListSerialization.data(fromPropertyList: record, format: .binary, options: 0).write(to: file)
        let next = try f.client()
        #expect(throws: LioAppContent.Failure.storage) { try next.restore(city: "beijing") }
        f.document = try f.signed(f.payload(2))
        #expect(try await next.refresh(city: "beijing") == .adopted(2))
        #expect(try f.client().restore(city: "beijing") == 2)
    }

    @Test(arguments: [100, 600])
    func observingExpiryPreventsResurrectionWithoutATimer(boundary: Int) async throws {
        let f = ContentFixture()
        let client = try f.client()
        defer { try? f.remove() }
        let place = try #require(LioPlaceCatalog.current.entry(id: f.ids[0])).place
        f.document = try f.signed(f.payload(3))
        try await client.refresh(city: "beijing")
        f.now += boundary - 1
        client.recheck()
        func visible(_ reader: LioAppContent) -> Bool {
            boundary == 100 ? reader.intro(for: place) != nil : reader.revision(for: "beijing") != nil
        }
        #expect(visible(client))
        f.now += 2
        #expect(!visible(client))
        f.now -= 2
        #expect(!visible(client))
        client.recheck()
        #expect(!visible(client))
        let restarted = try f.client()
        #expect(throws: LioAppContent.Failure.clock) { try restarted.restore(city: "beijing") }
        #expect(!visible(restarted))
        f.now += 2
        if boundary == 100 {
            #expect(try restarted.restore(city: "beijing") == 3)
            #expect(restarted.intro(for: place) == nil)
        } else {
            #expect(throws: LioAppContent.Failure.expired) { try restarted.restore(city: "beijing") }
        }
    }

    @Test func recheckingReschedulesEvenWhenTheDeadlineIsUnchanged() async throws {
        let f = ContentFixture()
        let client = try f.client()
        defer { try? f.remove() }
        f.document = try f.signed(f.payload(1))
        try await client.refresh(city: "beijing")
        let first = try #require(client.expiryCheck)
        #expect(client.secondsUntil(first.deadline) == 100)
        f.now += 99
        client.recheck()
        let second = try #require(client.expiryCheck)
        #expect(second != first && second.deadline == first.deadline)
        #expect(client.secondsUntil(second.deadline) == 1)
        client.recheck()
        #expect(client.expiryCheck != second)
        #expect(try f.client().restore(city: "beijing") == 1)
        f.now += 1
        client.recheck()
        #expect(client.expiryCheck?.deadline == f.now + 500)
    }

    @Test(.timeLimit(.minutes(1))) func staleDownloadCannotUndoNewerRevision() async throws {
        let f = ContentFixture()
        let client = try f.client()
        defer { try? f.remove() }
        f.image = try f.png(2)
        f.document = try f.signed(f.payload(1, f.image))
        f.waiting = true
        let late = Task {
            defer { f.assetStarted.fire() }
            return try await client.refresh(city: "beijing")
        }
        await f.assetStarted.wait()
        guard f.delay != nil else {
            f.releaseAsset()
            late.cancel()
            _ = await late.result
            Issue.record("The asset request never started")
            return
        }
        do {
            f.document = try f.signed(f.payload(2))
            try await client.refresh(city: "beijing")
        } catch {
            f.releaseAsset()
            late.cancel()
            _ = await late.result
            throw error
        }
        f.releaseAsset()
        await #expect(throws: LioAppContent.Failure.replay) { try await late.value }
        #expect(try f.client().restore(city: "beijing") == 2)
    }
}
