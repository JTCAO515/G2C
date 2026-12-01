import Foundation
import Testing
@testable import CJLioUser

@MainActor struct LioPassportStampsTests {
    @Test func countsEachPlaceOncePerCityAndKeepsTheFirstDate() throws {
        let root = try temporaryRoot()
        defer { try? FileManager.default.removeItem(at: root) }
        let stamps = LioPassportStamps(messageDirectory: root, isCurrent: { true })
        let first = Date(timeIntervalSince1970: 1_800_000_000)
        let later = first.addingTimeInterval(600)
        #expect(try !stamps.isArrived(placeKey: "palace", city: "beijing"))
        try stamps.markArrived(placeKey: "palace", city: "beijing", at: first)
        let original = try Data(contentsOf: stampFile(in: root))
        try stamps.markArrived(placeKey: "palace", city: "beijing", at: later)
        #expect(try Data(contentsOf: stampFile(in: root)) == original)
        try stamps.markArrived(placeKey: "palace", city: "shanghai", at: later)
        #expect(try stamps.count(in: "beijing") == 1)
        #expect(try stamps.count(in: "shanghai") == 1)
        #expect(try stamps.count(in: "chengdu") == 0)
        #expect(try stamps.isArrived(placeKey: "palace", city: "beijing"))
        #expect(try stamps.load().map(\.arrivedAt) == [later, first])
        #expect(try stampFile(in: root).deletingLastPathComponent()
            .resourceValues(forKeys: [.isExcludedFromBackupKey]).isExcludedFromBackup == true)
        #if os(iOS)
        let attributes = try FileManager.default.attributesOfItem(atPath: stampFile(in: root).path)
        #expect(attributes[.protectionKey] as? FileProtectionType == .complete)
        #endif
    }

    @Test func retiredAccountCanNeitherReadNorWrite() throws {
        let root = try temporaryRoot()
        defer { try? FileManager.default.removeItem(at: root) }
        let first = root.appendingPathComponent("first", isDirectory: true)
        let second = root.appendingPathComponent("second", isDirectory: true)
        for directory in [first, second] { try createPrivateDirectory(directory) }
        var activeAccount = first
        let retired = LioPassportStamps(messageDirectory: first, isCurrent: { activeAccount == first })
        let current = LioPassportStamps(messageDirectory: second, isCurrent: { activeAccount == second })
        try retired.markArrived(placeKey: "secret", city: "beijing")
        let bytes = try Data(contentsOf: stampFile(in: first))
        activeAccount = second
        #expect(throws: CancellationError.self) { _ = try retired.load() }
        #expect(throws: CancellationError.self) { try retired.markArrived(placeKey: "other", city: "beijing") }
        #expect(try current.load().isEmpty)
        try current.markArrived(placeKey: "park", city: "shanghai")
        #expect(try Data(contentsOf: stampFile(in: first)) == bytes)
        #expect(try current.count(in: "shanghai") == 1)
    }

    @Test func damagedOrNewerArchiveIsNeverWrittenOver() throws {
        let root = try temporaryRoot()
        defer { try? FileManager.default.removeItem(at: root) }
        let stamps = LioPassportStamps(messageDirectory: root, isCurrent: { true })
        try stamps.markArrived(placeKey: "first", city: "beijing")
        let file = stampFile(in: root)
        let damaged = Data("invalid json".utf8)
        try damaged.write(to: file)
        #expect(throws: DecodingError.self) { try stamps.markArrived(placeKey: "other", city: "beijing") }
        #expect(try Data(contentsOf: file) == damaged)

        let newer = Data(#"{"version":2,"cities":{}}"#.utf8)
        try newer.write(to: file)
        #expect(throws: LioPassportStamps.Failure.unsupportedVersion(2)) {
            try stamps.markArrived(placeKey: "other", city: "beijing")
        }
        #expect(try Data(contentsOf: file) == newer)
    }

    @Test func redirectedPassportDirectoryCannotReadOrCreateAdjacentRecords() throws {
        let root = try temporaryRoot()
        defer { try? FileManager.default.removeItem(at: root) }
        let active = root.appendingPathComponent("active", isDirectory: true)
        let adjacent = root.appendingPathComponent("adjacent", isDirectory: true)
        try createPrivateDirectory(active)
        try FileManager.default.createDirectory(at: stampFile(in: adjacent).deletingLastPathComponent(),
                                                withIntermediateDirectories: true)
        try FileManager.default.createSymbolicLink(at: stampFile(in: active).deletingLastPathComponent(),
                                                  withDestinationURL: stampFile(in: adjacent).deletingLastPathComponent())
        let store = LioPassportStamps(messageDirectory: active, isCurrent: { true })
        #expect(throws: LioPassportStamps.Failure.unexpectedPath) {
            try store.markArrived(placeKey: "first", city: "beijing")
        }
        #expect(!FileManager.default.fileExists(atPath: stampFile(in: adjacent).path))
    }

    @Test func redirectedAccountDirectoryDoesNotBecomeAWriteTarget() throws {
        let root = try temporaryRoot()
        defer { try? FileManager.default.removeItem(at: root) }
        let active = root.appendingPathComponent("active", isDirectory: true)
        let adjacent = root.appendingPathComponent("adjacent", isDirectory: true)
        try FileManager.default.createDirectory(at: adjacent, withIntermediateDirectories: true,
                                                attributes: [.posixPermissions: 0o700])
        try FileManager.default.createSymbolicLink(at: active, withDestinationURL: adjacent)
        let store = LioPassportStamps(messageDirectory: active, isCurrent: { true })
        #expect(throws: LioPassportStamps.Failure.unexpectedPath) {
            try store.markArrived(placeKey: "first", city: "beijing")
        }
        #expect(!FileManager.default.fileExists(atPath: stampFile(in: adjacent).path))
    }

    @Test func templateSlotsUseTheSameKeysAsCanvasPlacesInBothLanguages() throws {
        #expect(Set(LioPassportPlaces.cities.map(\.id)) == ["beijing", "shanghai"])
        for city in LioPassportPlaces.cities {
            let book = try #require(LioRoadbookTemplates.all(.english).first { LioPlanSummary(template: $0).templateCityID == city.id })
            let canvas = LioTripCanvas(template: book)
            let points = canvas.segments.flatMap(\.days).flatMap(\.points)
            let keys = points.compactMap {
                LioPassportPlaces.placeKey(city: city.id, nameZH: $0.nameZH, nameEN: $0.nameEN, placeID: $0.placeID)
            }
            #expect(keys == city.stops.map(\.id))
        }
    }

    private func temporaryRoot() throws -> URL {
        let root = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString, isDirectory: true)
        try createPrivateDirectory(root)
        return root
    }

    private func createPrivateDirectory(_ directory: URL) throws {
        try FileManager.default.createDirectory(at: directory, withIntermediateDirectories: false,
                                                attributes: [.posixPermissions: 0o700])
    }

    private func stampFile(in root: URL) -> URL {
        root.appendingPathComponent(LioPassportStamps.directoryName, isDirectory: true)
            .appendingPathComponent(LioPassportStamps.fileName)
    }
}
