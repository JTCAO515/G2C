import CryptoKit
import Foundation
import ImageIO
import Observation

/// One per installation, supplied by the local/internal host. No key or origin ships in the app.
/// The transport receives only a fixed public resource URL and its maximum byte count.
@MainActor @Observable
public final class LioAppContent {
    public enum Failure: Error, Equatable {
        case target, manifest, signature, image, expired, replay, clock, storage, response
    }
    public enum Adoption: Equatable, Sendable {
        case adopted(Int), unchanged(Int), outsideRollout(Int)
    }
    public typealias Fetch = @Sendable (URL, Int) async throws -> Data

    struct Snapshot {
        let manifest: LioContentManifest
        let image: CGImage?
    }

    /// The signed envelope is the only pointer to immutable, digest-addressed images.
    /// Remember newer out-of-cohort revisions too, without discarding the active envelope.
    private struct Record: Codable {
        let latest: Int
        let payloadDigest: String
        let active: Data?
    }

    private let directory: URL
    private let origin: URL
    private let build: Int
    private let key: Curve25519.Signing.PublicKey
    private let fetch: Fetch
    private let clock: () -> Date
    let bucket: Int
    private var observed: Int
    private var installed: [String: Snapshot] = [:]

    public convenience init(directory: URL, build: Int, publicKey: Data, origin: URL, fetch: @escaping Fetch) throws {
        try self.init(directory: directory, build: build, publicKey: publicKey, origin: origin,
                      fetch: fetch, clock: Date.init, draw: { Int.random(in: 0..<10_000) })
    }

    init(directory root: URL, build: Int, publicKey: Data, origin: URL, fetch: @escaping Fetch,
         clock: @escaping () -> Date, draw: () -> Int) throws {
        guard build == 103, root.isFileURL, let parts = URLComponents(url: origin, resolvingAgainstBaseURL: false),
              ["localhost", "127.0.0.1", "[::1]"].contains(parts.host),
              parts.scheme == "https" || parts.scheme == "http",
              parts.user == nil, parts.password == nil, parts.query == nil, parts.fragment == nil,
              parts.path.isEmpty || parts.path == "/" else { throw Failure.target }
        self.key = try Curve25519.Signing.PublicKey(rawRepresentation: publicKey)
        self.clock = clock
        self.origin = origin
        self.build = build
        self.fetch = fetch
        let scope = Data("g2c.content.1/local/internal/\(build)/\(origin.absoluteString)".utf8) + publicKey
        directory = root.appendingPathComponent(LioContentManifest.digest(scope), isDirectory: true)
        try FileManager.default.createDirectory(at: directory, withIntermediateDirectories: true)
        let bucketFile = root.appendingPathComponent("bucket")
        if let bytes = try Self.bytes(bucketFile, limit: 4) {
            guard let value = Int(String(decoding: bytes, as: UTF8.self)), (0..<10_000).contains(value),
                  Data(String(value).utf8) == bytes else { throw Failure.storage }
            bucket = value
        } else {
            bucket = draw()
            try Data(String(bucket).utf8).write(to: bucketFile, options: .withoutOverwriting)
        }
        observed = 0
    }

    private static func bytes(_ url: URL, limit: Int) throws -> Data? {
        let file: FileHandle
        do { file = try FileHandle(forReadingFrom: url) }
        catch let error as CocoaError where error.code == .fileNoSuchFile || error.code == .fileReadNoSuchFile { return nil }
        let data = try file.read(upToCount: limit + 1)
        try file.close()
        guard let data, !data.isEmpty, data.count <= limit else { throw Failure.storage }
        return data
    }

    private var now: Int { Int(clock().timeIntervalSince1970) }

    /// Persist the last observed wall time at refresh, launch and visible expiry boundaries.
    /// A clock moved backwards may not bring expired facts back.
    private func checkTime() throws {
        let time = now
        let file = directory.appendingPathComponent("clock")
        if let data = try Self.bytes(file, limit: 20) {
            guard let previous = Int(String(decoding: data, as: UTF8.self)), previous > 0 else { throw Failure.storage }
            observed = max(observed, previous)
        }
        guard time >= observed else {
            installed.removeAll()
            throw Failure.clock
        }
        if time > observed {
            try Data(String(time).utf8).write(to: file, options: .atomic)
            observed = time
        }
    }

    func secondsUntil(_ expiry: Int) -> Double {
        max(0, Double(expiry) - clock().timeIntervalSince1970)
    }

    func recheck() {
        do { try checkTime() } catch { installed.removeAll() }
    }

    func snapshot(for city: String) -> Snapshot? {
        let time = now
        guard time >= observed, let snapshot = installed[city],
              snapshot.manifest.issuedAt <= time, time < snapshot.manifest.expiresAt else { return nil }
        return snapshot
    }

    public func revision(for city: String) -> Int? { snapshot(for: city)?.manifest.revision }

    func intro(for place: LioPlace) -> LioContentManifest.Intro? {
        guard let city = place.city, let value = snapshot(for: city)?.manifest.hotels[place.id],
              now < value.validUntil else { return nil }
        return value
    }

    /// Preserve every other city's positions, the original IDs and all local filters.
    func smartOrder(_ entries: [LioPlaceCatalog.Entry]) -> [LioPlaceCatalog.Entry] {
        var result = entries
        for city in installed.keys {
            guard let order = snapshot(for: city)?.manifest.order, !order.isEmpty else { continue }
            let slots = entries.indices.filter { entries[$0].place.city == city && !entries[$0].isDevelopment }
            let ranked = order.compactMap { id in slots.first { entries[$0].id == id }.map { entries[$0] } }
            guard ranked.count == slots.count else { continue }
            for (slot, entry) in zip(slots, ranked) { result[slot] = entry }
        }
        return result
    }

    var nextExpiry: Int? {
        installed.values.flatMap { item in
            [item.manifest.expiresAt] + item.manifest.hotels.values.map(\.validUntil)
        }.filter { $0 > observed }.min()
    }

    private func pointer(_ city: String) throws -> URL {
        guard city == "beijing", LioMetroCity.named(city) != nil else { throw Failure.target }
        return directory.appendingPathComponent(city + ".plist")
    }

    private func record(_ file: URL) throws -> Record? {
        guard let data = try Self.bytes(file, limit: LioContentManifest.limit + 1024) else { return nil }
        let value = try PropertyListDecoder().decode(Record.self, from: data)
        guard (1...2_147_483_647).contains(value.latest),
              value.payloadDigest.wholeMatch(of: /[a-f0-9]{64}/) != nil else { throw Failure.storage }
        return value
    }

    private func readTile(_ tile: LioContentManifest.Tile) throws -> CGImage {
        let file = directory.appendingPathComponent(tile.digest + ".png")
        guard let data = try Self.bytes(file, limit: tile.bytes) else { throw Failure.image }
        return try tile.decode(data)
    }

    /// No network. Revalidate the signature, cohort and entire picture before publishing to either page.
    @discardableResult
    public func restore(city: String) throws -> Int? {
        let file = try pointer(city)
        try checkTime()
        do {
            guard let stored = try record(file), let raw = stored.active else {
                installed[city] = nil
                return nil
            }
            let value = try LioContentManifest(envelope: raw, key: key, build: build, city: city)
            guard value.revision <= stored.latest, bucket < value.rollout,
                  value.revision != stored.latest || value.payloadDigest == stored.payloadDigest
            else { throw Failure.storage }
            guard value.issuedAt <= observed, observed < value.expiresAt else { throw Failure.expired }
            installed[city] = Snapshot(manifest: value, image: try value.tile.map(readTile))
            return value.revision
        } catch {
            installed[city] = nil
            throw error
        }
    }

    @discardableResult
    public func refresh(city: String) async throws -> Adoption {
        let file = try pointer(city)
        try checkTime()
        let base = origin.appending(path: "v1/app-content")
        let raw = try await fetch(base.appending(path: city + ".json"), LioContentManifest.limit)
        let manifest = try LioContentManifest(envelope: raw, key: key, build: build, city: city)
        let digest = manifest.payloadDigest
        func previous() throws -> Record? {
            try Task.checkCancellation()
            try checkTime()
            guard manifest.issuedAt <= observed, observed < manifest.expiresAt,
                  manifest.hotels.values.allSatisfy({ observed < $0.validUntil }) else { throw Failure.expired }
            let stored = try record(file)
            if let stored, stored.latest > manifest.revision ||
                (stored.latest == manifest.revision && stored.payloadDigest != digest) { throw Failure.replay }
            return stored
        }
        let prior = try previous()
        let matches = bucket < manifest.rollout
        let next = Record(latest: manifest.revision, payloadDigest: digest, active: matches ? raw : prior?.active)
        guard matches else {
            if prior?.latest != manifest.revision { try save(next, to: file) }
            return .outsideRollout(manifest.revision)
        }
        let image: CGImage?
        var downloaded: (bytes: Data, file: URL)?
        if let tile = manifest.tile {
            do { image = try readTile(tile) }
            catch {
                // Missing or damaged cached bytes are never rendered. A verified download repairs the cache.
                let png = try await fetch(base.appending(path: "assets/" + tile.digest + ".png"), tile.bytes)
                image = try tile.decode(png)
                downloaded = (png, directory.appendingPathComponent(tile.digest + ".png"))
            }
        } else { image = nil }
        // Another response can win while a tile is in flight. No suspension between this check and adoption.
        let latest = try previous()
        if let downloaded {
            try downloaded.bytes.write(to: downloaded.file, options: .atomic)
        }
        if latest?.latest == manifest.revision, revision(for: city) == manifest.revision {
            return .unchanged(manifest.revision)
        }
        try save(next, to: file)
        installed[city] = Snapshot(manifest: manifest, image: image)
        return .adopted(manifest.revision)
    }

    private func save(_ record: Record, to file: URL) throws {
        let data = try PropertyListEncoder().encode(record)
        try data.write(to: file, options: .atomic)
    }
}
