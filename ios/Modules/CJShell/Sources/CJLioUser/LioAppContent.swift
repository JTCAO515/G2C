import CryptoKit
import Foundation
import ImageIO
import Observation

/// The host selects a trusted content scope. Loopback callers cannot select the signed Beta scope.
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

    struct Snapshot: Sendable {
        let manifest: LioContentManifest
        let image: CGImage?
    }

    private struct AdoptionID: Codable, Equatable {
        let revision: Int
        let digest: String

        init(_ manifest: LioContentManifest) {
            revision = manifest.revision
            digest = manifest.payloadDigest
        }
    }

    /// A rollout miss advances latest but preserves both active bytes and their independent identity.
    private struct Record: Codable {
        let latest: Int
        let payloadDigest: String
        let active: Data?
        let adopted: AdoptionID?
    }

    private let directory: URL
    private let target: LioContentTarget
    private let origin: URL
    private let build: Int
    private let key: Curve25519.Signing.PublicKey
    private let fetch: Fetch
    private let clock: () -> Date
    let bucket: Int
    private var observed: Int
    // A view can observe expiry before the scheduled wake. Persist it without publishing during view evaluation.
    @ObservationIgnored private var readFloor = 0
    private var installed: [String: Snapshot] = [:]

    public convenience init(directory: URL, build: Int, publicKey: Data, origin: URL, fetch: @escaping Fetch) throws {
        try self.init(directory: directory, build: build, publicKey: publicKey, origin: origin,
                      fetch: fetch, clock: Date.init, draw: { Int.random(in: 0..<10_000) })
    }

    init(directory root: URL, build: Int, publicKey: Data, origin: URL, target: LioContentTarget = .local,
         fetch: @escaping Fetch, clock: @escaping () -> Date, draw: () -> Int) throws {
        // Allow only the approved 103...104 range; the scope digest below isolates cache directories per build.
        guard (103...104).contains(build), root.isFileURL, target.accepts(origin) else { throw Failure.target }
        self.target = target
        self.key = try Curve25519.Signing.PublicKey(rawRepresentation: publicKey)
        self.clock = clock
        self.origin = origin
        self.build = build
        self.fetch = fetch
        let scope = Data("g2c.content.1/\(target.rawValue)/internal/\(build)/\(origin.absoluteString)".utf8) + publicKey
        directory = root.appendingPathComponent(LioContentManifest.digest(scope), isDirectory: true)
        try FileManager.default.createDirectory(at: directory, withIntermediateDirectories: true)
        let bucketFile = root.appendingPathComponent(target == .local ? "bucket" : "hk-beta-bucket")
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

    nonisolated private static func bytes(_ url: URL, limit: Int) throws -> Data? {
        let file: FileHandle
        do { file = try FileHandle(forReadingFrom: url) }
        catch let error as CocoaError where error.code == .fileNoSuchFile || error.code == .fileReadNoSuchFile { return nil }
        let data = try file.read(upToCount: limit + 1)
        try file.close()
        guard let data, !data.isEmpty, data.count <= limit else { throw Failure.storage }
        return data
    }

    private var now: Int { Int(clock().timeIntervalSince1970) }

    private func persistTime(_ time: Int) throws {
        let file = directory.appendingPathComponent("clock")
        var persisted = 0
        if let data = try Self.bytes(file, limit: 20) {
            guard let previous = Int(String(decoding: data, as: UTF8.self)), previous > 0 else { throw Failure.storage }
            persisted = previous
        }
        readFloor = max(readFloor, persisted)
        guard time >= readFloor else { throw Failure.clock }
        readFloor = time
        if time > persisted { try Data(String(time).utf8).write(to: file, options: .atomic) }
    }

    private func checkTime() throws {
        do {
            try persistTime(now)
            observed = readFloor
        } catch {
            installed.removeAll()
            throw error
        }
    }

    func secondsUntil(_ expiry: Int) -> Double {
        max(0, Double(expiry) - clock().timeIntervalSince1970)
    }

    struct ExpiryCheck: Equatable {
        let deadline: Int
        let generation: Int
    }

    private var generation = 0

    func recheck() {
        generation += 1
        do { try checkTime() } catch { return } // checkTime has already removed unusable content.
    }

    func snapshot(for city: String) -> Snapshot? { snapshot(for: city, at: now) }

    private func snapshot(for city: String, at time: Int) -> Snapshot? {
        guard let snapshot = installed[city], time >= observed, time >= readFloor else { return nil }
        let manifest = snapshot.manifest
        // Only a newly crossed deadline warrants disk I/O on the display path.
        if let deadline = manifest.nextExpiry(after: readFloor), time >= deadline {
            do { try persistTime(time) } catch { return nil }
        }
        guard manifest.issuedAt <= time, time < manifest.expiresAt else { return nil }
        return snapshot
    }

    public func revision(for city: String) -> Int? { snapshot(for: city)?.manifest.revision }

    func intro(for place: LioPlace) -> LioContentManifest.Intro? {
        let time = now
        guard let city = place.city, let value = snapshot(for: city, at: time)?.manifest.hotels[place.id],
              time < value.validUntil else { return nil }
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

    var expiryCheck: ExpiryCheck? {
        let deadline = installed.values.compactMap { $0.manifest.nextExpiry(after: observed) }.min()
        return deadline.map { ExpiryCheck(deadline: $0, generation: generation) }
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

    nonisolated private static func readTile(_ tile: LioContentManifest.Tile, in directory: URL) throws -> CGImage {
        let file = directory.appendingPathComponent(tile.digest + ".png")
        guard let data = try Self.bytes(file, limit: tile.bytes) else { throw Failure.image }
        return try tile.decode(data)
    }

    /// Revalidate the whole envelope and the bound image before either surface can see the snapshot.
    private func cachedSnapshot(city: String) throws -> (@Sendable () throws -> Snapshot?) {
        let file = try pointer(city)
        try checkTime()
        let record = try record(file)
        let time = observed
        return { [directory, key, build, target, bucket] in
            guard (record?.active == nil) == (record?.adopted == nil) else { throw Failure.storage }
            guard let stored = record, let raw = stored.active else { return nil }
            let value = try LioContentManifest(envelope: raw, key: key, build: build, city: city)
            guard value.target == target else { throw Failure.target }
            guard stored.adopted == AdoptionID(value), value.revision <= stored.latest, bucket < value.rollout,
                  value.revision != stored.latest || value.payloadDigest == stored.payloadDigest
            else { throw Failure.storage }
            guard value.issuedAt <= time, time < value.expiresAt else { throw Failure.expired }
            return Snapshot(manifest: value, image: try value.tile.map { try Self.readTile($0, in: directory) })
        }
    }

    @discardableResult
    public func restore(city: String) throws -> Int? {
        do {
            installed[city] = try cachedSnapshot(city: city)()
            return revision(for: city)
        } catch {
            installed[city] = nil
            throw error
        }
    }

    /// Only the first, single-flight check of a newly created Beta client calls this.
    func restoreForDisplay(city: String) async throws {
        let load = try cachedSnapshot(city: city)
        let snapshot = try await Task.detached(priority: .utility, operation: load).value
        try Task.checkCancellation()
        try checkTime()
        installed[city] = snapshot
    }

    @discardableResult
    public func refresh(city: String) async throws -> Adoption {
        let file = try pointer(city)
        try checkTime()
        let base = origin.appending(path: "v1/app-content")
        let raw = try await fetch(base.appending(path: city + ".json"), LioContentManifest.limit)
        let manifest = try await Task.detached(priority: .utility) { [key, build] in
            try LioContentManifest(envelope: raw, key: key, build: build, city: city)
        }.value
        guard manifest.target == target else { throw Failure.target }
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
        let next = Record(latest: manifest.revision, payloadDigest: digest, active: matches ? raw : prior?.active,
                          adopted: matches ? AdoptionID(manifest) : prior?.adopted)
        guard matches else {
            if prior?.latest != manifest.revision { try save(next, to: file) }
            return .outsideRollout(manifest.revision)
        }
        let image: CGImage?
        var downloaded: (bytes: Data, file: URL)?
        if let tile = manifest.tile {
            do {
                image = try await Task.detached(priority: .utility) { [directory] in
                    try Self.readTile(tile, in: directory)
                }.value
            } catch {
                try Task.checkCancellation()
                // Missing or damaged cached bytes are never rendered. A verified download repairs the cache.
                let png = try await fetch(base.appending(path: "assets/" + tile.digest + ".png"), tile.bytes)
                image = try await Task.detached(priority: .utility) { try tile.decode(png) }.value
                downloaded = (png, directory.appendingPathComponent(tile.digest + ".png"))
            }
        } else { image = nil }
        if let downloaded {
            // Only the verified, digest-addressed blob can be staged off the main actor.
            try Task.checkCancellation()
            try await Task.detached(priority: .utility) {
                try downloaded.bytes.write(to: downloaded.file, options: .atomic)
            }.value
        }
        // Another response can win while a tile is in flight. No suspension between this check and adoption.
        let latest = try previous()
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
