import CJCleanupClient
@testable import CJLioUser
import Foundation
import Testing
@testable import CJShell

@MainActor struct LioPassportAccountTests {
    enum Redirect: CaseIterable {
        case messageFolder, environment, account

        var redirectedIndex: Int {
            switch self {
            case .messageFolder: 0
            case .environment: 1
            case .account: 2
            }
        }
    }

    @Test(arguments: Redirect.allCases)
    func productionFactoryRefusesRedirectedAccountAncestors(_ redirect: Redirect) throws {
        let fixture = try Fixture()
        defer { try? FileManager.default.removeItem(at: fixture.root) }
        let owner = fixture.components(under: fixture.support)
        let otherEnvironment = redirect == .environment ? UUID() : fixture.environment
        let otherAccount = redirect == .account ? UUID() : fixture.account
        let adjacent = fixture.components(under: fixture.adjacentSupport, environment: otherEnvironment, account: otherAccount)
        try fixture.createDirectories(adjacent)
        let other = LioPassportStamps.developmentAccount(applicationSupport: fixture.adjacentSupport,
            environment: otherEnvironment, account: otherAccount, isCurrent: { true })
        try other.markArrived(placeKey: "their-arrival", city: "beijing")
        let archive = fixture.archive(in: adjacent[2])
        let original = try Data(contentsOf: archive)

        try fixture.createDirectories(Array(owner.prefix(redirect.redirectedIndex)))
        try FileManager.default.createSymbolicLink(at: owner[redirect.redirectedIndex],
                                                  withDestinationURL: adjacent[redirect.redirectedIndex])

        let selected = fixture.store(at: fixture.support)
        #expect(throws: CleanupFailure.unavailable) { try selected.load() }
        #expect(throws: CleanupFailure.unavailable) { try selected.savedTripCount() }
        #expect(throws: CleanupFailure.unavailable) { try selected.tripCityID() }
        #expect(throws: CleanupFailure.unavailable) { try selected.markArrived(placeKey: "wrong-account", city: "beijing") }
        #expect(try Data(contentsOf: archive) == original)
    }

    @Test func productionFactoryResolvesSupportAliasButRejectsAnAccountRootReplacedAfterBinding() throws {
        let fixture = try Fixture()
        defer { try? FileManager.default.removeItem(at: fixture.root) }
        let owner = fixture.components(under: fixture.support)
        try fixture.createDirectories(owner)
        let alias = fixture.root.appendingPathComponent("support-alias", isDirectory: true)
        try FileManager.default.createSymbolicLink(at: alias, withDestinationURL: fixture.support)
        var current = true
        let selected = fixture.store(at: alias, isCurrent: { current })
        try selected.markArrived(placeKey: "original", city: "beijing")
        #expect(try selected.count(in: "beijing") == 1)

        let oldRoot = fixture.support.appendingPathComponent("retired", isDirectory: true)
        try FileManager.default.moveItem(at: owner[2], to: oldRoot)
        try fixture.createDirectories([owner[2]])
        let replacement = fixture.store(at: fixture.support)
        try replacement.markArrived(placeKey: "replacement", city: "shanghai")
        let archive = fixture.archive(in: owner[2])
        let original = try Data(contentsOf: archive)

        #expect(throws: CleanupFailure.stale) { try selected.load() }
        #expect(throws: CleanupFailure.stale) { try selected.markArrived(placeKey: "stale", city: "shanghai") }
        #expect(try Data(contentsOf: archive) == original)
        current = false
        #expect(throws: CancellationError.self) { try selected.load() }
    }

    @Test func passportMetadataRejectsRedirectedFoldersAndFilesWithoutHidingValidStamps() throws {
        let fixture = try Fixture()
        defer { try? FileManager.default.removeItem(at: fixture.root) }
        let owner = fixture.components(under: fixture.support)
        let adjacent = fixture.components(under: fixture.adjacentSupport, account: UUID())
        try fixture.createDirectories(owner)
        try fixture.createDirectories(adjacent)

        let ownerPlans = LioSavedPlans.storageDirectory(inMessageDirectory: owner[2])
        let adjacentPlans = LioSavedPlans.storageDirectory(inMessageDirectory: adjacent[2])
        let templates = LioRoadbookTemplates.all(.english)
        let first = try #require(templates.first)
        try LioSavedPlans(directory: ownerPlans, isCurrent: { true }).saveTemplate(first)
        for template in templates {
            try LioSavedPlans(directory: adjacentPlans, isCurrent: { true }).saveTemplate(template)
        }

        let ownerHome = LioTripHomeStore.storageDirectory(inMessageDirectory: owner[2])
        let adjacentHome = LioTripHomeStore.storageDirectory(inMessageDirectory: adjacent[2])
        for (directory, city) in [(ownerHome, "beijing"), (adjacentHome, "shanghai")] {
            let profile = LioTripProfile(arrival: nil, stayDays: nil, cityID: city, startedAt: .now)
            try LioTripHomeStore(directory: directory, isCurrent: { true }).save(.init(profile: profile))
        }

        let selected = fixture.store(at: fixture.support)
        try selected.markArrived(placeKey: "own-visit", city: "beijing")
        #expect(try selected.savedTripCount() == 1)
        #expect(try selected.tripCityID() == "beijing")

        let files = FileManager.default
        try files.moveItem(at: ownerPlans, to: fixture.support.appendingPathComponent("original-plans"))
        try files.createSymbolicLink(at: ownerPlans, withDestinationURL: adjacentPlans)
        let ownerProfile = ownerHome.appendingPathComponent(LioTripHomeStore.fileName)
        let adjacentProfile = adjacentHome.appendingPathComponent(LioTripHomeStore.fileName)
        try files.moveItem(at: ownerProfile, to: fixture.support.appendingPathComponent("original-profile"))
        try files.createSymbolicLink(at: ownerProfile, withDestinationURL: adjacentProfile)

        #expect(throws: LioPassportStamps.Failure.unexpectedPath) { try selected.savedTripCount() }
        #expect(throws: LioPassportStamps.Failure.unexpectedPath) { try selected.tripCityID() }
        #expect(try selected.isArrived(placeKey: "own-visit", city: "beijing"))
    }

    private struct Fixture {
        let root = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString, isDirectory: true)
        let environment = UUID()
        let account = UUID()
        var support: URL { root.appendingPathComponent("support", isDirectory: true) }
        var adjacentSupport: URL { root.appendingPathComponent("adjacent-support", isDirectory: true) }

        init() throws { try createDirectories([root, support, adjacentSupport]) }

        func components(under support: URL, environment: UUID? = nil, account: UUID? = nil) -> [URL] {
            let messages = support.appendingPathComponent("G2CDevelopmentMessages", isDirectory: true)
            let environment = messages.appendingPathComponent((environment ?? self.environment).uuidString, isDirectory: true)
            return [messages, environment, environment.appendingPathComponent((account ?? self.account).uuidString, isDirectory: true)]
        }

        func createDirectories(_ directories: [URL]) throws {
            for directory in directories {
                try FileManager.default.createDirectory(at: directory, withIntermediateDirectories: false,
                                                        attributes: [.posixPermissions: 0o700])
            }
        }

        @MainActor func store(at support: URL, isCurrent: @escaping @MainActor () -> Bool = { true }) -> LioPassportStamps {
            LioPassportStamps.developmentAccount(applicationSupport: support, environment: environment, account: account,
                                                 isCurrent: isCurrent)
        }

        @MainActor func archive(in account: URL) -> URL {
            account.appendingPathComponent(LioPassportStamps.directoryName, isDirectory: true)
                .appendingPathComponent(LioPassportStamps.fileName)
        }
    }
}
