import Foundation
import Testing
import CJTripClient
@testable import CJLioUser

/// #2297 (build 60 feedback): the trip home shows the server's trips beside the phone's saved plans, behind
/// `G2CTripHomeServerTripsEnabled`.
@MainActor struct LioServerTripPlansTests {
    private struct Unavailable: Error {}

    /// A server record built from the contract's example ("base detail" is undated, "dated detail" starts 2026-12-01),
    /// under another trip id and version.
    private static func record(_ id: String, version: Int = 1, dated: Bool = false) throws -> LioTripLibrary.Record {
        var root = URL(fileURLWithPath: #filePath)
        for _ in 0..<6 { root.deleteLastPathComponent() }
        let bytes = try Data(contentsOf: root.appendingPathComponent("contracts/trip/structured-read-examples.2.json"))
        let file = try #require(JSONSerialization.jsonObject(with: bytes) as? [String: Any])
        let examples = try #require(file["positive"] as? [[String: Any]])
        let name = dated ? "dated detail" : "base detail"
        var value = try #require(examples.first { $0["name"] as? String == name }?["value"] as? [String: Any])
        var trip = try #require(value["trip"] as? [String: Any])
        trip["trip_id"] = id
        trip["version"] = version
        value["trip"] = trip
        let record = try #require(try CalendarStructuredTripReadV2.detail(JSONSerialization.data(withJSONObject: value),
            requestID: "00000000-0000-4000-8000-000000000001"))
        return .calendar(record)
    }

    private static func entry(_ id: String, version: Int? = 1) -> LioTripLibrary.Entry {
        .init(tripID: id, title: id, calendar: nil, dayCount: nil, version: version)
    }

    private static func local(_ id: String) -> LioPlanSummary {
        LioPlanSummary(tripID: id, tripVersion: 1, title: "On this phone", startDate: nil, undated: true,
                       days: [.init(number: 1, date: nil, items: [.init(id: "a", label: "外滩", startTime: nil, endTime: nil, fixed: nil)])])
    }

    /// Every refresh in these tests comes after the minimum interval, so none is skipped; the throttle has its own tests.
    nonisolated(unsafe) private static var clock = ContinuousClock.now
    private static func later() -> ContinuousClock.Instant {
        clock = clock.advanced(by: LioServerTripPlans.minimumInterval + .seconds(1))
        return clock
    }

    @MainActor final class Reads {
        var listed = 0
        var details: [String] = []
    }

    // MARK: a server record as a plan

    @Test func aServerTripBecomesAPlanWithNamesAndTimesOnly() throws {
        let undated = try #require(LioPlanSummary(serverTrip: Self.record("trip-a", version: 3)))
        #expect(undated.tripID == "trip-a")
        #expect(undated.tripVersion == 3)
        #expect(undated.source == .chat)
        #expect(undated.undated && undated.startDate == nil)
        #expect(undated.days.map(\.number) == [1, 2, 3])
        #expect(undated.days[0].items.map(\.startTime) == ["09:00"])
        #expect(undated.itinerary.days.flatMap(\.stops).allSatisfy { !$0.place.matched && $0.place.point == nil })

        let dated = try #require(LioPlanSummary(serverTrip: Self.record("trip-b", dated: true)))
        #expect(dated.startDate == "2026-12-01")
        #expect(!dated.undated)
        #expect(dated.days.map(\.date) == ["2026-12-01", "2026-12-02", "2026-12-03"])
    }

    // MARK: what the home lists

    @Test func aTripSavedOnThisPhoneIsListedOnceAsThePhoneHasIt() throws {
        let phone = Self.local("trip-a")
        let server = [try #require(LioPlanSummary(serverTrip: Self.record("trip-a"))),
                      try #require(LioPlanSummary(serverTrip: Self.record("trip-b")))]
        let merged = LioServerTripPlans.merged(local: [phone], server: server, recent: [])
        #expect(merged.map(\.tripID) == ["trip-a", "trip-b"])
        #expect(merged[0].title == "On this phone")
    }

    @Test func theChatsLatestTripLeadsThenThePhonesPlansThenTheRest() throws {
        let server = try ["trip-x", "trip-y", "trip-z"].map { try #require(LioPlanSummary(serverTrip: Self.record($0))) }
        let merged = LioServerTripPlans.merged(local: [Self.local("phone-1"), Self.local("phone-2")], server: server,
                                               recent: ["trip-z", "trip-y", "phone-2"])
        // Oldest first in the chat, so trip-y is the newest; a phone plan keeps its place even when the chat names it.
        #expect(merged.map(\.tripID) == ["trip-y", "trip-z", "phone-1", "phone-2", "trip-x"])
    }

    @Test func withNothingFromTheServerTheListIsThePhonesOwn() {
        let phone = [Self.local("phone-1"), Self.local("phone-2")]
        #expect(LioServerTripPlans.merged(local: phone, server: [], recent: ["phone-2"]) == phone)
        #expect(LioServerTripPlans.merged(local: [], server: [], recent: []).isEmpty)
    }

    // MARK: reading

    @Test func readsTheTripsThePhoneDoesNotHave() async throws {
        let reads = Reads()
        let library = LioTripLibrary(entries: {
            reads.listed += 1
            return [Self.entry("trip-a"), Self.entry("trip-b")]
        }, record: { id in
            reads.details.append(id)
            return try Self.record(id)
        })
        let model = LioServerTripPlans()
        await model.refresh(library: library, localIDs: ["trip-a"], owner: nil, now: Self.later())
        #expect(model.plans.map(\.tripID) == ["trip-b"])
        #expect(reads.details == ["trip-b"], "a trip saved on this phone is not read again")
    }

    @Test func aListThatCannotBeReadKeepsWhatWasShown() async throws {
        var fails = false
        let library = LioTripLibrary(entries: {
            if fails { throw Unavailable() }
            return [Self.entry("trip-a")]
        }, record: { try Self.record($0) })
        let model = LioServerTripPlans()
        await model.refresh(library: library, localIDs: [], owner: nil, now: Self.later())
        #expect(model.plans.map(\.tripID) == ["trip-a"])
        fails = true
        await model.refresh(library: library, localIDs: [], owner: nil, now: Self.later())
        #expect(model.plans.map(\.tripID) == ["trip-a"])

        let never = LioServerTripPlans()
        await never.refresh(library: library, localIDs: [], owner: nil, now: Self.later())
        #expect(never.plans.isEmpty, "a first read that fails shows the phone's plans alone")
    }

    @Test func aTripWhoseDetailFailsIsLeftOutOrKeepsItsEarlierCopy() async throws {
        var failing: Set<String> = ["trip-b"]
        var version = 1
        let library = LioTripLibrary(entries: {
            [Self.entry("trip-a", version: version), Self.entry("trip-b", version: version)]
        }, record: { id in
            if failing.contains(id) { throw Unavailable() }
            return try Self.record(id, version: version)
        })
        let model = LioServerTripPlans()
        await model.refresh(library: library, localIDs: [], owner: nil, now: Self.later())
        #expect(model.plans.map(\.tripID) == ["trip-a"], "the other trip still shows")

        failing = ["trip-a"]
        version = 2
        await model.refresh(library: library, localIDs: [], owner: nil, now: Self.later())
        #expect(model.plans.map(\.tripID) == ["trip-a", "trip-b"])
        #expect(model.plans.map(\.tripVersion) == [1, 2], "trip-a keeps the copy already shown")
    }

    @Test func anUnchangedTripIsNotReadAgainAndAChangedOneIs() async throws {
        let reads = Reads()
        var version = 1
        let library = LioTripLibrary(entries: { [Self.entry("trip-a", version: version)] }, record: { id in
            reads.details.append(id)
            return try Self.record(id, version: version)
        })
        let model = LioServerTripPlans()
        await model.refresh(library: library, localIDs: [], owner: nil, now: Self.later())
        await model.refresh(library: library, localIDs: [], owner: nil, now: Self.later())
        #expect(reads.details == ["trip-a"])
        version = 2
        await model.refresh(library: library, localIDs: [], owner: nil, now: Self.later())
        #expect(reads.details == ["trip-a", "trip-a"])
        #expect(model.plans.map(\.tripVersion) == [2])
    }

    @Test func aTripTheServerNoLongerListsOrReturnsLeavesTheHome() async throws {
        var listed = ["trip-a", "trip-b"]
        var gone: Set<String> = []
        let library = LioTripLibrary(entries: { listed.map { Self.entry($0, version: nil) } }, record: { id in
            gone.contains(id) ? nil : try Self.record(id)
        })
        let model = LioServerTripPlans()
        await model.refresh(library: library, localIDs: [], owner: nil, now: Self.later())
        #expect(model.plans.map(\.tripID) == ["trip-a", "trip-b"])
        listed = ["trip-b"]          // an undo withdrew trip-a
        await model.refresh(library: library, localIDs: [], owner: nil, now: Self.later())
        #expect(model.plans.map(\.tripID) == ["trip-b"])
        gone = ["trip-b"]            // `trip: null`
        await model.refresh(library: library, localIDs: [], owner: nil, now: Self.later())
        #expect(model.plans.isEmpty)
    }

    @Test func anotherAccountsTripsAreDroppedBeforeAnythingIsRead() async throws {
        var fails = false
        let library = LioTripLibrary(entries: {
            if fails { throw Unavailable() }
            return [Self.entry("trip-a")]
        }, record: { try Self.record($0) })
        let model = LioServerTripPlans()
        let first = UUID()
        await model.refresh(library: library, localIDs: [], owner: first, now: Self.later())
        #expect(model.plans.map(\.tripID) == ["trip-a"])
        fails = true
        await model.refresh(library: library, localIDs: [], owner: UUID(), now: Self.later())
        #expect(model.plans.isEmpty, "a failed read under a new session must not leave the previous account's trips")
    }

    @Test func withoutALibraryNothingIsShown() async {
        let model = LioServerTripPlans()
        await model.refresh(library: nil, localIDs: [], owner: nil, now: Self.later())
        #expect(model.plans.isEmpty)
    }

    @Test func oneVisitReadsAFewTripsAndLaterVisitsFillInTheRest() async throws {
        let reads = Reads()
        let total = LioServerTripPlans.maximumCount + 5
        let library = LioTripLibrary(entries: { (0..<total).map { Self.entry("trip-\($0)") } }, record: { id in
            reads.details.append(id)
            return try Self.record(id)
        })
        let model = LioServerTripPlans()
        await model.refresh(library: library, localIDs: [], owner: nil, now: Self.later())
        #expect(reads.details == (0..<LioServerTripPlans.readsPerRefresh).map { "trip-\($0)" })
        #expect(model.plans.count == LioServerTripPlans.readsPerRefresh)
        for _ in 0..<10 { await model.refresh(library: library, localIDs: [], owner: nil, now: Self.later()) }
        #expect(model.plans.map(\.tripID) == (0..<LioServerTripPlans.maximumCount).map { "trip-\($0)" })
        #expect(reads.details.count == LioServerTripPlans.maximumCount, "each trip is read once while its version stays")
    }

    @Test func theOpenChatsTripsAreReadFirst() async throws {
        let reads = Reads()
        let library = LioTripLibrary(entries: { (0..<10).map { Self.entry("trip-\($0)") } }, record: { id in
            reads.details.append(id)
            return try Self.record(id)
        })
        let model = LioServerTripPlans()
        await model.refresh(library: library, localIDs: [], recent: ["trip-8", "trip-9"], owner: nil, now: Self.later())
        #expect(reads.details == ["trip-9", "trip-8", "trip-0", "trip-1", "trip-2"])
        #expect(model.plans.map(\.tripID) == ["trip-0", "trip-1", "trip-2", "trip-8", "trip-9"], "kept in the listing's order")
    }

    @Test func aChangedTripBeyondThisVisitsReadsKeepsItsEarlierCopy() async throws {
        var version = 1
        let count = LioServerTripPlans.readsPerRefresh + 1
        let library = LioTripLibrary(entries: { (0..<count).map { Self.entry("trip-\($0)", version: version) } },
                                     record: { try Self.record($0, version: version) })
        let model = LioServerTripPlans()
        await model.refresh(library: library, localIDs: [], owner: nil, now: Self.later())
        await model.refresh(library: library, localIDs: [], owner: nil, now: Self.later())
        #expect(model.plans.count == count)
        version = 2
        await model.refresh(library: library, localIDs: [], owner: nil, now: Self.later())
        #expect(model.plans.map(\.tripVersion) == Array(repeating: 2, count: count - 1) + [1])
    }

    // MARK: throttle (#2305)

    @Test func comingBackWithinTheIntervalReadsNothingAgain() async throws {
        let reads = Reads()
        let library = LioTripLibrary(entries: {
            reads.listed += 1
            return [Self.entry("trip-a")]
        }, record: { try Self.record($0) })
        let model = LioServerTripPlans()
        let start = ContinuousClock.now
        await model.refresh(library: library, localIDs: [], owner: nil, now: start)
        await model.refresh(library: library, localIDs: [], owner: nil, now: start.advanced(by: .seconds(5)))
        #expect(reads.listed == 1)
        await model.refresh(library: library, localIDs: [], owner: nil,
                            now: start.advanced(by: LioServerTripPlans.minimumInterval + .seconds(1)))
        #expect(reads.listed == 2)
        #expect(model.plans.map(\.tripID) == ["trip-a"])
    }

    @Test func aChangeInWhatTheListDependsOnReadsAtOnce() async throws {
        let reads = Reads()
        let library = LioTripLibrary(entries: {
            reads.listed += 1
            return [Self.entry("trip-a")]
        }, record: { try Self.record($0) })
        let model = LioServerTripPlans()
        let start = ContinuousClock.now
        await model.refresh(library: library, localIDs: [], owner: nil, now: start)
        await model.refresh(library: library, localIDs: ["trip-z"], owner: nil, now: start)
        await model.refresh(library: library, localIDs: ["trip-z"], recent: ["trip-a"], owner: nil, now: start)
        await model.refresh(library: library, localIDs: ["trip-z"], recent: ["trip-a"], revision: 1, owner: nil, now: start)
        #expect(reads.listed == 4, "the phone's list, the chat's trips and an undo each read again")
        await model.refresh(library: library, localIDs: [], owner: UUID(), now: start)
        #expect(reads.listed == 5, "another session reads at once")
    }

    @Test func aReadThatFailedIsTriedAgainOnTheNextVisit() async throws {
        let reads = Reads()
        var fails = true
        let library = LioTripLibrary(entries: {
            reads.listed += 1
            if fails { throw Unavailable() }
            return [Self.entry("trip-a")]
        }, record: { try Self.record($0) })
        let model = LioServerTripPlans()
        let start = ContinuousClock.now
        await model.refresh(library: library, localIDs: [], owner: nil, now: start)
        fails = false
        await model.refresh(library: library, localIDs: [], owner: nil, now: start.advanced(by: .seconds(1)))
        #expect(reads.listed == 2)
        #expect(model.plans.map(\.tripID) == ["trip-a"])
    }

    // MARK: the switch

    @Test func theSwitchIsOffUnlessTheBuildSaysYES() {
        #expect(LioTripHomeServerTripsFeature.infoKey == "G2CTripHomeServerTripsEnabled")
        #expect(LioTripHomeServerTripsFeature.enabled(infoValue: "YES"))
        for value: Any? in [nil, "", "NO", "yes", "1", true, 1, "$(G2C_TRIP_HOME_SERVER_TRIPS_ENABLED)"] {
            #expect(!LioTripHomeServerTripsFeature.enabled(infoValue: value))
        }
    }

    @Test func infoPlistReadsTheFlagFromABuildSettingThatNoConfigurationSets() throws {
        let ios = URL(fileURLWithPath: #filePath)
            .deletingLastPathComponent().deletingLastPathComponent().deletingLastPathComponent()
            .deletingLastPathComponent().deletingLastPathComponent()
        let plist = try String(contentsOf: ios.appendingPathComponent("App/Info.plist"), encoding: .utf8)
        let project = try String(contentsOf: ios.appendingPathComponent("CJProbeApp.xcodeproj/project.pbxproj"), encoding: .utf8)
        #expect(plist.contains("<key>G2CTripHomeServerTripsEnabled</key><string>$(G2C_TRIP_HOME_SERVER_TRIPS_ENABLED)</string>"))
        #expect(!project.contains("G2C_TRIP_HOME_SERVER_TRIPS_ENABLED"), "off unless the release script passes it")
    }

    @Test func flagIsListedInTheManifest() throws {
        let root = URL(fileURLWithPath: #filePath)
            .deletingLastPathComponent().deletingLastPathComponent().deletingLastPathComponent()
            .deletingLastPathComponent().deletingLastPathComponent().deletingLastPathComponent()
        let manifestURL = root.appendingPathComponent("tooling/release/app_flags.json")
        let manifest = try #require(JSONSerialization.jsonObject(with: Data(contentsOf: manifestURL)) as? [String: Any])
        let flags = try #require(manifest["flags"] as? [[String: String]])
        #expect(flags.contains(["setting": "G2C_TRIP_HOME_SERVER_TRIPS_ENABLED", "plist": "G2CTripHomeServerTripsEnabled"]))
    }
}
