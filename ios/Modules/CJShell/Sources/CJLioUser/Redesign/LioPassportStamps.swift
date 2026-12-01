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
    private let validatedMessageDirectory: @MainActor () throws -> URL
    private let isCurrent: @MainActor () -> Bool

    /// The host supplies an account directory that it has validated against its own trusted root.
    public init(validatingMessageDirectory: @escaping @MainActor () throws -> URL,
                isCurrent: @escaping @MainActor () -> Bool) {
        validatedMessageDirectory = validatingMessageDirectory
        self.isCurrent = isCurrent
    }

    init(messageDirectory: URL, isCurrent: @escaping @MainActor () -> Bool) {
        self.init(validatingMessageDirectory: {
            _ = try Self.validatePath(messageDirectory, type: S_IFDIR, allowMissing: false)
            return messageDirectory
        }, isCurrent: isCurrent)
    }

    var current: Bool { isCurrent() }

    /// Idempotent. Repeated taps preserve the date of the first mark.
    public func markArrived(placeKey: String, city: String, at date: Date = .now) throws {
        var archive = try read()
        guard archive.cities[city]?[placeKey] == nil else { return }
        archive.cities[city, default: [:]][placeKey] = date
        let data = try JSONEncoder().encode(archive)
        let access = try scopedFile(directoryName: Self.directoryName, fileName: Self.fileName)
        if !access.directoryExists {
            try FileManager.default.createDirectory(at: access.directory, withIntermediateDirectories: false,
                                                    attributes: [.posixPermissions: 0o700])
        }
        var storedDirectory = access.directory
        var attributes = URLResourceValues()
        attributes.isExcludedFromBackup = true
        try storedDirectory.setResourceValues(attributes)
        #if os(iOS)
        try data.write(to: access.file, options: [.atomic, .completeFileProtection])
        #else
        try data.write(to: access.file, options: .atomic)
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

    // Passport-only metadata uses the same pinned scope and leaf checks as the stamp archive.
    func savedTripCount() throws -> Int {
        let access = try scopedFile(directoryName: LioSavedPlans.directoryName, fileName: LioSavedPlans.fileName)
        return try LioSavedPlans(directory: access.directory, isCurrent: isCurrent).load().count
    }

    func tripCityID() throws -> String? {
        let access = try scopedFile(directoryName: LioTripHomeStore.directoryName, fileName: LioTripHomeStore.fileName)
        return try LioTripHomeStore(directory: access.directory, isCurrent: isCurrent).load().profile?.cityID
    }

    private func scopedFile(directoryName: String, fileName: String) throws -> (directory: URL, directoryExists: Bool, file: URL) {
        guard isCurrent() else { throw CancellationError() }
        let messageDirectory = try validatedMessageDirectory()
        let directory = messageDirectory.appendingPathComponent(directoryName, isDirectory: true)
        let file = directory.appendingPathComponent(fileName)
        // lstat checks the original entry, including links whose target does not exist.
        let directoryExists = try Self.validatePath(directory, type: S_IFDIR)
        _ = try Self.validatePath(file, type: S_IFREG)
        return (directory, directoryExists, file)
    }

    private static func validatePath(_ url: URL, type: mode_t, allowMissing: Bool = true) throws -> Bool {
        var entry = stat()
        if lstat(url.path, &entry) == 0 {
            guard entry.st_mode & S_IFMT == type, entry.st_uid == getuid() else { throw Failure.unexpectedPath }
            if type == S_IFDIR && entry.st_mode & 0o077 != 0 { throw Failure.unexpectedPath }
            if type == S_IFREG && entry.st_nlink != 1 { throw Failure.unexpectedPath }
            return true
        }
        guard errno == ENOENT, allowMissing else { throw Failure.unexpectedPath }
        return false
    }

    private func read() throws -> Archive {
        let file = try scopedFile(directoryName: Self.directoryName, fileName: Self.fileName).file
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
