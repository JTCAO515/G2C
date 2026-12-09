import CJTripClient
import Foundation
import Testing
@testable import CJLioUser

/// #2644 P4-g2: the trip home's list while the journey is the source, and the switch that turns it on.
struct LioJourneyPlansTests {
    private static var root: URL {
        var root = URL(fileURLWithPath: #filePath)
        for _ in 0..<6 { root.deleteLastPathComponent() }
        return root
    }

    private func richContent(_ name: String) throws -> [String: Any] {
        let data = try Data(contentsOf: Self.root.appendingPathComponent("contracts/trip/structured-examples.4.json"))
        let file = try #require(JSONSerialization.jsonObject(with: data) as? [String: Any])
        let cases = try #require(file["cases"] as? [String: [String: Any]])
        return try #require(cases[name]?["content"] as? [String: Any])
    }

    private func calendarContent(_ name: String = "dated detail") throws -> [String: Any] {
        let data = try Data(contentsOf: Self.root.appendingPathComponent("contracts/trip/structured-read-examples.2.json"))
        let file = try #require(JSONSerialization.jsonObject(with: data) as? [String: Any])
        let examples = try #require(file["positive"] as? [[String: Any]])
        let value = try #require(examples.first { $0["name"] as? String == name }?["value"] as? [String: Any])
        return try #require((value["trip"] as? [String: Any])?["content"] as? [String: Any])
    }

    private func canonical(_ value: Any) throws -> Data {
        try JSONSerialization.data(withJSONObject: value, options: [.sortedKeys, .withoutEscapingSlashes])
    }

    private func snapshot(content: [String: Any]?, hash: String, journey: Bool = true) throws -> JourneyV1.Snapshot {
        var trip: Any = NSNull()
        if let content {
            trip = ["trip_id": "trip-j-1", "version": 4, "content_sha256": hash, "content": content, "origins": [String: String]()]
        }
        let journeyValue: Any = journey ? ["journey_id": "j-1", "state": "active", "origin": "auto",
                                           "created_at": "2026-12-09T03:00:00Z", "last_active_at": "2026-12-09T03:00:00Z"] : NSNull()
        let root: [String: Any] = ["version": "journey.1", "journey": journeyValue, "trip": journey ? trip : NSNull(),
                                   "facts": journey ? ["needs_version": 0, "fields": [String: Any]()] as Any : NSNull(),
                                   "wishes": [Any](), "proposals": [Any]()]
        return try JourneyV1.snapshot(canonical(root))
    }

    private func local(_ id: String) -> LioPlanSummary {
        LioPlanSummary(tripID: id, tripVersion: 1, title: id, startDate: nil, undated: true,
                       days: [.init(number: 1, date: nil, items: [.init(id: "\(id)-1", label: "故宫", startTime: nil, endTime: nil, fixed: nil)])])
    }

    @Test func aStructuredFourTripLeadsWithItsPlacesConfirmed() throws {
        let content = try richContent("matched")
        let hash = try RichStructuredTripDocument.decode(canonical(content)).contentSHA256
        let value = try snapshot(content: content, hash: hash)
        let plans = LioJourneyPlans.merged(journey: value, local: [local("saved-a"), local("trip-j-1")])
        #expect(plans.map(\.tripID) == ["trip-j-1", "saved-a"])            // the journey first, never twice
        #expect(plans[0].tripVersion == 4)
        let places = plans[0].itinerary.days.flatMap(\.stops).map(\.place)
        #expect(places.contains { $0.matched && $0.point != nil })          // #1723: not names only
    }

    @Test func aStructuredThreeTripShowsNamesAndTimes() throws {
        let content = try calendarContent()
        let hash = try CalendarStructuredTripDocument.decode(canonical(content)).contentSHA256
        let plan = try #require(LioJourneyPlans.plan(of: snapshot(content: content, hash: hash)))
        #expect(plan.tripID == "trip-j-1" && plan.tripVersion == 4 && plan.startDate == "2026-12-01")
        #expect(plan.itinerary.days.flatMap(\.stops).allSatisfy { !$0.place.matched })
    }

    @Test func anOlderTripShowsToo() throws {
        let content = try calendarContent("structured.1 content unchanged")
        let hash = try StructuredTripDocument.decode(canonical(content)).contentSHA256
        let plan = try #require(LioJourneyPlans.plan(of: snapshot(content: content, hash: hash)))
        #expect(plan.tripID == "trip-j-1" && plan.tripVersion == 4 && plan.stopCount > 0)
    }

    @MainActor @Test func theSourceFollowsTheHostsCurrentSession() {
        func client() -> LioJourneyClient {
            LioJourneyClient(baseURL: URL(string: "https://api-beta.go2china.space")!, isCurrent: { true }, bearer: { "t" }) { _ in
                throw URLError(.notConnectedToInternet)
            }
        }
        let source = LioJourneySource()
        let first = UUID(), resumed = UUID()
        let a = source.store(client: client(), session: first)
        #expect(source.store(client: client(), session: first) === a)      // same session: the same store
        let b = source.store(client: client(), session: resumed)          // a resumed session: its own store
        #expect(b !== a && source.store === b)
    }

    @Test func withoutAJourneyOrATripThePhonesPlansStayAsTheyWere() throws {
        let saved = [local("saved-a"), local("saved-b")]
        #expect(LioJourneyPlans.merged(journey: nil, local: saved) == saved)
        #expect(LioJourneyPlans.merged(journey: try snapshot(content: nil, hash: ""), local: saved) == saved)
        #expect(LioJourneyPlans.merged(journey: try snapshot(content: nil, hash: "", journey: false), local: saved) == saved)
    }

    // MARK: the switch

    @Test func theSwitchIsOffUnlessTheBuildSaysYES() {
        #expect(LioJourneyFeature.infoKey == "G2CJourneyEnabled")
        #expect(LioJourneyFeature.enabled(infoValue: "YES"))
        for value: Any? in [nil, "", "NO", "yes", "1", true, 1, "$(G2C_JOURNEY_ENABLED)"] {
            #expect(!LioJourneyFeature.enabled(infoValue: value))
        }
    }

    @Test func infoPlistReadsTheFlagFromABuildSettingThatNoConfigurationSets() throws {
        let ios = Self.root.appendingPathComponent("ios")
        let plist = try String(contentsOf: ios.appendingPathComponent("App/Info.plist"), encoding: .utf8)
        let project = try String(contentsOf: ios.appendingPathComponent("CJProbeApp.xcodeproj/project.pbxproj"), encoding: .utf8)
        #expect(plist.contains("<key>G2CJourneyEnabled</key><string>$(G2C_JOURNEY_ENABLED)</string>"))
        #expect(!project.contains("G2C_JOURNEY_ENABLED"), "off unless the release script passes it")
    }

    @Test func flagIsListedInTheManifestAndOffForRelease() throws {
        let manifestURL = Self.root.appendingPathComponent("tooling/release/app_flags.json")
        let manifest = try #require(JSONSerialization.jsonObject(with: Data(contentsOf: manifestURL)) as? [String: Any])
        let flags = try #require(manifest["flags"] as? [[String: String]])
        #expect(flags.contains(["setting": "G2C_JOURNEY_ENABLED", "plist": "G2CJourneyEnabled"]))
        let release = try #require(manifest["release"] as? [String: Any])
        #expect(!((release["on"] as? [String]) ?? []).contains("G2C_JOURNEY_ENABLED"))
    }
}
