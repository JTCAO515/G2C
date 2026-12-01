import Darwin
import Foundation

/// The first explicit arrival at each place, scoped to the account's message directory.
@MainActor public struct LioPassportStamps {
    public static let directoryName = "passport"
    public static let fileName = "stamps.json"

    public struct Stamp: Equatable, Sendable {
        public let placeKey: String
        public let city: String
        public let arrivedAt: Date
    }

    enum Failure: Error, Equatable {
        case unsupportedVersion(Int)
        case unexpectedPath
    }

    private struct Archive: Codable {
        var version = 1
        var cities: [String: [String: Date]] = [:]
    }

    let id = UUID()
    private let messageDirectory: URL
    private let directory: URL
    private var file: URL { directory.appendingPathComponent(Self.fileName) }
    private let isCurrent: @MainActor () -> Bool

    public init(messageDirectory: URL, isCurrent: @escaping @MainActor () -> Bool) {
        self.messageDirectory = messageDirectory.standardizedFileURL
        directory = self.messageDirectory.appendingPathComponent(Self.directoryName, isDirectory: true)
        self.isCurrent = isCurrent
    }

    var current: Bool { isCurrent() }

    /// Idempotent. Repeated taps preserve the date of the first mark.
    public func markArrived(placeKey: String, city: String, at date: Date = .now) throws {
        var archive = try read()
        guard archive.cities[city]?[placeKey] == nil else { return }
        archive.cities[city, default: [:]][placeKey] = date
        let data = try JSONEncoder().encode(archive)
        try validateAccess()
        try FileManager.default.createDirectory(at: directory, withIntermediateDirectories: true,
                                                attributes: [.posixPermissions: 0o700])
        var storedDirectory = directory
        var attributes = URLResourceValues()
        attributes.isExcludedFromBackup = true
        try storedDirectory.setResourceValues(attributes)
        #if os(iOS)
        try data.write(to: file, options: [.atomic, .completeFileProtection])
        #else
        try data.write(to: file, options: .atomic)
        #endif
    }

    public func isArrived(placeKey: String, city: String) throws -> Bool {
        try read().cities[city]?[placeKey] != nil
    }

    public func count(in city: String) throws -> Int {
        try read().cities[city]?.count ?? 0
    }

    /// Newest arrivals first, with a stable order when two timestamps are equal.
    public func load() throws -> [Stamp] {
        let archive = try read()
        return archive.cities.flatMap { city, places in
            places.map { Stamp(placeKey: $0.key, city: city, arrivedAt: $0.value) }
        }.sorted {
            if $0.arrivedAt != $1.arrivedAt { return $0.arrivedAt > $1.arrivedAt }
            return ($0.city, $0.placeKey) < ($1.city, $1.placeKey)
        }
    }

    private func validateAccess() throws {
        guard isCurrent() else { throw CancellationError() }
        // lstat checks the original entry, including links whose target does not exist.
        try validatePath(messageDirectory, type: S_IFDIR, allowMissing: false)
        try validatePath(directory, type: S_IFDIR)
        try validatePath(file, type: S_IFREG)
    }

    private func validatePath(_ url: URL, type: mode_t, allowMissing: Bool = true) throws {
        var entry = stat()
        if lstat(url.path, &entry) == 0 {
            guard entry.st_mode & S_IFMT == type, entry.st_uid == getuid() else { throw Failure.unexpectedPath }
            if type == S_IFDIR && entry.st_mode & 0o077 != 0 { throw Failure.unexpectedPath }
            if type == S_IFREG && entry.st_nlink != 1 { throw Failure.unexpectedPath }
        } else if errno != ENOENT || !allowMissing {
            throw Failure.unexpectedPath
        }
    }

    private func read() throws -> Archive {
        try validateAccess()
        let data: Data
        do {
            data = try Data(contentsOf: file)
        } catch let error as CocoaError where error.code == .fileReadNoSuchFile {
            return Archive()
        }
        let archive = try JSONDecoder().decode(Archive.self, from: data)
        guard archive.version == 1 else { throw Failure.unsupportedVersion(archive.version) }
        return archive
    }
}
