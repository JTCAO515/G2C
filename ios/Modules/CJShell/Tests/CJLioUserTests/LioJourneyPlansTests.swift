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

    private func snapshot(content: [String: Any]?, hash: String, journey: Bool = true,
                          adoptedFrom: Any? = nil) throws -> JourneyV1.Snapshot {
        var trip: Any = NSNull()
        if let content {
            trip = ["trip_id": "trip-j-1", "version": 4, "content_sha256": hash, "content": content, "origins": [String: String]()]
        }
        var row: [String: Any] = ["journey_id": "j-1", "state": "active", "origin": adoptedFrom == nil ? "auto" : "adopted",
                                  "created_at": "2026-12-09T03:00:00Z", "last_active_at": "2026-12-09T03:00:00Z"]
        if let adoptedFrom { row["adopted_from"] = adoptedFrom }
        let journeyValue: Any = journey ? row : NSNull()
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
        let a = source.store(client: client(), session: first).store
        #expect(source.store(client: client(), session: first).store === a)      // same session: the same store
        let b = source.store(client: client(), session: resumed).store        // a resumed session: its own store
        #expect(b !== a && source.store === b)
    }

    // MARK: #2831 review: text the display rules refuse

    private func rich(_ change: (inout [String: Any]) -> Void) throws -> JourneyV1.Snapshot {
        var content = try richContent("matched")
        change(&content)
        return try snapshot(content: content, hash: RichStructuredTripDocument.decode(canonical(content)).contentSHA256)
    }
    private static let refused = "调用高德 /v3/place"

    private func editItem(_ content: inout [String: Any], _ index: Int, _ change: (inout [String: Any]) -> Void) {
        var items = content["items"] as! [[String: Any]]
        change(&items[index])
        content["items"] = items
    }

    @Test func aRefusedNoteNoLongerHidesAStructuredFourTrip() throws {
        let value = try rich { content in self.editItem(&content, 0) { $0["note"] = Self.refused } }
        let plan = try #require(LioJourneyPlans.plan(of: value))
        let whole = try #require(LioJourneyPlans.plan(of: rich { _ in }))
        #expect(plan.tripID == "trip-j-1" && plan.tripVersion == 4)
        #expect(plan.days.map { $0.items.map(\.label) } == whole.days.map { $0.items.map(\.label) })   // every stop, by name
        #expect(plan.itinerary.days.flatMap(\.stops).allSatisfy { $0.note == nil && !$0.place.matched })   // names and times only
        #expect(!String(describing: plan).contains("高德"))
    }

    @Test func aRefusedNameFallsBackAndARefusedTitleIsReplaced() throws {
        let value = try rich { content in
            content["title"] = Self.refused
            self.editItem(&content, 0) { item in
                var place = item["place"] as! [String: Any]
                place["name_zh"] = Self.refused
                item["place"] = place
            }
        }
        let plan = try #require(LioJourneyPlans.plan(of: value))
        #expect(plan.title == LioTripDisplayText.fallbackTitle)                      // #2857 review P3-3: never blank
        #expect(plan.days.flatMap(\.items).first?.label == "演示地点1 / demonstration stop 1")   // the stop's own text
        #expect(!String(describing: plan).contains("高德"))
    }

    @Test func aStopWithNoNameThatMayBeShownIsNotListed() throws {
        let whole = try #require(LioJourneyPlans.plan(of: rich { _ in }))
        let value = try rich { content in
            self.editItem(&content, 0) { item in
                item["text"] = Self.refused
                var place = item["place"] as! [String: Any]
                place["name_zh"] = Self.refused
                item["place"] = place
            }
        }
        let plan = try #require(LioJourneyPlans.plan(of: value))
        #expect(plan.stopCount == whole.stopCount - 1)
        #expect(!String(describing: plan).contains("高德"))
    }

    @Test func structuredThreeGoesThroughTheSameRules() throws {
        var content = try calendarContent()
        content["title"] = Self.refused
        let hash = try CalendarStructuredTripDocument.decode(canonical(content)).contentSHA256
        let plan = try #require(LioJourneyPlans.plan(of: snapshot(content: content, hash: hash)))
        #expect(plan.title == LioTripDisplayText.fallbackTitle && plan.stopCount > 0)
    }

    @Test func aStructuredThreeStopWhoseNameIsRefusedIsNotListed() throws {
        var whole = try calendarContent()
        var two = whole["items"] as! [[String: Any]]
        var copy = two[0]
        copy["id"] = "item-second"
        copy["text"] = "颐和园"
        two.append(copy)
        whole["items"] = two
        var content = whole
        var items = content["items"] as! [[String: Any]]
        items[0]["text"] = Self.refused
        content["items"] = items
        func plan(_ value: [String: Any]) throws -> LioPlanSummary {
            let hash = try CalendarStructuredTripDocument.decode(canonical(value)).contentSHA256
            return try #require(LioJourneyPlans.plan(of: snapshot(content: value, hash: hash)))
        }
        #expect(try plan(content).stopCount == plan(whole).stopCount - 1)
        #expect(!String(describing: try plan(content)).contains("高德"))
    }

    /// #2297 with the journey off: the server's trips on the trip home and under "All trips" go through the same rules.
    @Test func theServersTripsGoThroughTheSameRules() throws {
        var content = try calendarContent()
        content["title"] = Self.refused
        var items = content["items"] as! [[String: Any]]
        var copy = items[0]
        copy["id"] = "item-second"
        copy["text"] = "颐和园"
        items.append(copy)
        items[0]["text"] = Self.refused
        content["items"] = items
        let document = try CalendarStructuredTripDocument.decode(canonical(content))
        let record = CalendarStructuredTripRecord(tripID: "trip-s-1", version: 2, content: .calendar(document))
        let plan = try #require(LioPlanSummary(serverTrip: .calendar(record)))
        #expect(plan.title == LioTripDisplayText.fallbackTitle)
        #expect(!String(describing: plan).contains("高德"))
        let opened = LioItinerary(record)                                       // the "All trips" page
        #expect(opened.title == LioTripDisplayText.fallbackTitle && !String(describing: opened).contains("高德"))
        #expect(LioTripDisplayText.title(Self.refused, .english) == "Your China trip")
        #expect(LioTripDisplayText.title("北京三日", .english) == "北京三日")            // text that passes is as before
    }

    // MARK: #2831 review: an adopted Trip and the phone's copy of the old one

    @Test func thePhonesCopyOfTheAdoptedTripIsNotListedBesideIt() throws {
        let content = try richContent("matched")
        let hash = try RichStructuredTripDocument.decode(canonical(content)).contentSHA256
        let value = try snapshot(content: content, hash: hash, adoptedFrom: ["trip_id": "trip-old", "version": 2])
        #expect(value.journey?.adoptedFrom?.tripID == "trip-old" && value.journey?.adoptedFrom?.version == 2)
        let plans = LioJourneyPlans.merged(journey: value, local: [local("trip-old"), local("saved-a")])
        #expect(plans.map(\.tripID) == ["trip-j-1", "saved-a"])
    }

    @Test func anUnreadableAdoptedFromIsIgnoredNotFatal() throws {
        let content = try richContent("matched")
        let hash = try RichStructuredTripDocument.decode(canonical(content)).contentSHA256
        for odd: Any in [NSNull(), "trip-old", ["trip_id": "trip-old"], ["trip_id": 7, "version": 2]] {
            let value = try snapshot(content: content, hash: hash, adoptedFrom: odd)
            #expect(value.journey?.adoptedFrom == nil)
            #expect(LioJourneyPlans.merged(journey: value, local: [local("trip-old")]).map(\.tripID) == ["trip-j-1", "trip-old"])
        }
    }

    // MARK: #2831 review: the journey belongs to the account, not to one session

    @MainActor final class Host {
        var current = true
        var reads = 0
        var replies: [String] = []
        var sent: [String] = []
        /// Runs once, while the next request is on its way (for example: the session is replaced).
        var meanwhile: (@MainActor () async -> Void)?
        func client(_ owner: LioJourneyClient.Owner?) -> LioJourneyClient {
            LioJourneyClient(baseURL: URL(string: "https://api-beta.go2china.space")!, owner: owner,
                             isCurrent: { self.current }, bearer: { "t" }) { request in
                self.sent.append("\(request.httpMethod ?? "") \(request.url!.path)" + (request.url!.query.map { "?" + $0 } ?? ""))
                if let hook = self.meanwhile {
                    self.meanwhile = nil
                    await hook()
                }
                guard !self.replies.isEmpty else { throw URLError(.notConnectedToInternet) }
                return (Data(self.replies.removeFirst().utf8),
                        HTTPURLResponse(url: request.url!, statusCode: 200, httpVersion: nil, headerFields: nil)!)
            }
        }
    }
    private static let journeyJSON = #"{"version":"journey.1","journey":{"journey_id":"j-1","state":"active","origin":"auto","created_at":"2026-12-09T03:00:00Z","last_active_at":"2026-12-09T03:00:00Z"},"trip":null,"facts":{"needs_version":0,"fields":{}},"wishes":[],"proposals":[]}"#

    @MainActor @Test func aResumedSessionOfTheSameAccountKeepsTheJourneyOffline() async {
        let account = LioJourneyClient.Owner(environment: UUID(), account: UUID())
        let first = Host(), resumed = Host()
        first.replies = [Self.journeyJSON]
        let source = LioJourneySource()
        await source.refresh(client: first.client(account), session: UUID())
        #expect(source.snapshot?.journey?.journeyID == "j-1")
        first.current = false
        await source.refresh(client: resumed.client(account), session: UUID())   // offline: the read fails
        #expect(resumed.sent == ["GET /v1/journey"])                               // through the new session's client
        #expect(source.snapshot?.journey?.journeyID == "j-1")                     // the last read stays
    }

    @MainActor @Test func aWriteTheLostSessionSentIsSettledThroughTheNextOne() async throws {
        let account = LioJourneyClient.Owner(environment: UUID(), account: UUID())
        let first = Host(), resumed = Host()
        first.replies = [Self.journeyJSON]
        let source = LioJourneySource()
        await source.refresh(client: first.client(account), session: UUID())
        let store = try #require(source.store)
        // The write goes out; its session ends before the answer (a resume from the background).
        #expect(await store.apply([.wishAdd("颐和园")], actionID: "app-W1") == .unknown(actionID: "app-W1"))
        #expect(store.unresolved == ["app-W1"])
        first.current = false
        resumed.replies = [Self.journeyJSON,
                           #"{"action_id":"app-W1","state":"saved","reason":null,"trip":null,"needs_version":null,"diff":[],"summary":""}"#,
                           Self.journeyJSON]
        await source.refresh(client: resumed.client(account), session: UUID())
        #expect(source.store === store && store.unresolved.isEmpty)
        #expect(resumed.sent == ["GET /v1/journey", "GET /v1/journey/actions?id=app-W1", "GET /v1/journey"])
    }

    /// #2857 review P3-2: the session is replaced while a write is on its way. The same account's store keeps the
    /// write (no new generation), so the next session reconciles it by its id.
    @MainActor @Test func aWriteOnItsWayWhenTheSessionIsReplacedIsReconciled() async throws {
        let account = LioJourneyClient.Owner(environment: UUID(), account: UUID())
        let first = Host(), resumed = Host()
        first.replies = [Self.journeyJSON]
        let source = LioJourneySource()
        await source.refresh(client: first.client(account), session: UUID())
        let store = try #require(source.store)
        resumed.replies = [Self.journeyJSON]
        first.meanwhile = {
            first.current = false                                                 // the old session ends …
            await source.refresh(client: resumed.client(account), session: UUID())   // … the next one begins
        }
        #expect(await store.apply([.wishAdd("颐和园")], actionID: "app-W2") == .unknown(actionID: "app-W2"))
        #expect(source.store === store && store.unresolved == ["app-W2"])
        resumed.replies = [#"{"action_id":"app-W2","state":"saved","reason":null,"trip":null,"needs_version":null,"diff":[],"summary":""}"#,
                           Self.journeyJSON]
        await store.reconcile()
        #expect(store.unresolved.isEmpty)
        #expect(resumed.sent.suffix(2) == ["GET /v1/journey/actions?id=app-W2", "GET /v1/journey"])
    }

    /// #2857 review P3-5: the same session id under another account is not the same store.
    @MainActor @Test func theSameSessionUnderAnotherAccountIsNotTheSameStore() {
        let source = LioJourneySource()
        let session = UUID()
        let a = source.store(client: Host().client(.init(environment: UUID(), account: UUID())), session: session).store
        let b = source.store(client: Host().client(.init(environment: UUID(), account: UUID())), session: session).store
        #expect(a !== b)
    }

    @MainActor @Test func anotherAccountStartsFromNothing() async {
        let host = Host()
        host.replies = [Self.journeyJSON]
        let source = LioJourneySource()
        await source.refresh(client: host.client(.init(environment: UUID(), account: UUID())), session: UUID())
        let before = source.store
        await source.refresh(client: Host().client(.init(environment: UUID(), account: UUID())), session: UUID())
        #expect(source.store !== before && source.snapshot == nil)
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

    @Test func flagIsListedInTheManifestAndOnForRelease() throws {
        let manifestURL = Self.root.appendingPathComponent("tooling/release/app_flags.json")
        let manifest = try #require(JSONSerialization.jsonObject(with: Data(contentsOf: manifestURL)) as? [String: Any])
        let flags = try #require(manifest["flags"] as? [[String: String]])
        #expect(flags.contains(["setting": "G2C_JOURNEY_ENABLED", "plist": "G2CJourneyEnabled"]))
        let release = try #require(manifest["release"] as? [String: Any])
        // Build 104 turns G2C_JOURNEY_ENABLED on in release.on (#2640, #3471); the Info.plist/project checks above keep it off unless passed.
        #expect(((release["on"] as? [String]) ?? []).contains("G2C_JOURNEY_ENABLED"))
    }
}

// #1723: the server is the only copy. Use the real journey decoder and the same tools as the pages.
extension LioJourneyPlansTests {
    private func reply(_ street: String, trip: String = "trip-j-1") throws -> String {
        var content = try richContent("matched")
        for index in 0..<3 {
            editItem(&content, index) { item in
                var place = item["place"] as! [String: Any]
                place["name_zh"] = "同名公园"
                if index < 2 { place["address"] = "\(street)路\(index + 1)号" }
                item["place"] = place
            }
        }
        let hash = try RichStructuredTripDocument.decode(canonical(content)).contentSHA256
        var root = try #require(JSONSerialization.jsonObject(with: Data(Self.journeyJSON.utf8)) as? [String: Any])
        root["trip"] = ["trip_id": trip, "version": 4, "content_sha256": hash, "content": content, "origins": [:]] as [String: Any]
        return String(decoding: try canonical(root), as: UTF8.self)
    }

    @MainActor @Test func aCorrectedTripFeedsTheMapRoadbookAndTaxiEvenWithoutAPhoneCopy() async throws {
        let host = Host(), source = LioJourneySource(), revision = UUID()
        let client = host.client(.init(environment: UUID(), account: UUID()))
        host.replies = [try reply("甲"), try reply("乙")]
        await source.refresh(client: client, session: revision)
        let store = try #require(source.displayStore(client: client, session: revision))
        let screen = LioTripCanvasModel(journey: store)
        let first = try #require(store.displayPlans([]).first)
        let kept = LioRoadbook(savedPlan: first).kept(at: Date(timeIntervalSince1970: 123))
        let original = store.displayIdentity
        await source.refresh(client: client, session: revision)
        #expect(original != store.displayIdentity)
        screen.receiveJourney()
        let plans = store.displayPlans([])
        let plan = try #require(LioTripChecklist(.init(now: .now, plans: plans)).plan)
        #expect(first.tripVersion == plan.tripVersion && first.tripID == plan.tripID)
        let book = LioRoadbook.library(kept: [kept], candidates: [LioRoadbook(savedPlan: plan)],
                                      language: .chinese, missingDetails: store.withdrawnTripIDs)
        #expect(book.first { $0.id == kept.id }?.itinerary == plan.itinerary)
        #expect(LioTripMapPlaces.from(canvas: screen.mapCanvas) == LioTripMapPlaces.from(itinerary: plan.itinerary))
        #expect(screen.canvas.days.flatMap(\.points).map(\.kind) == plan.itinerary.days.flatMap(\.stops).map(\.kind))
        let taxi = LioTaxiTripPlaces.confirmed(in: plans).filter { $0.nameZH == "同名公园" }
        #expect(taxi.map(\.addressZH) == ["乙路1号", "乙路2号"])
        #expect(Set(taxi.map(\.coordinate.longitude)).count == 2)
        await source.refresh(client: client, session: revision) // offline
        #expect(store.displayPlans([]) == plans)
        host.replies = [Self.journeyJSON]
        await source.refresh(client: client, session: revision)
        screen.receiveJourney()
        #expect(screen.mapCanvas.days.isEmpty && store.displayPlans([first]).isEmpty)
        #expect(!LioRoadbook.library(kept: [kept], candidates: [], language: .chinese,
                                    missingDetails: store.withdrawnTripIDs).contains { $0.source == .saved })
        host.replies = [try reply("丙", trip: "trip-j-2")]
        await source.refresh(client: client, session: revision)
        screen.receiveJourney()
        let next = store.displayPlans([first])
        #expect(next.map(\.tripID) == ["trip-j-2"] && screen.canvas.tripID == "trip-j-2")
        #expect(LioTaxiTripPlaces.confirmed(in: next).first?.addressZH == "丙路1号")
        #expect(host.sent == Array(repeating: "GET /v1/journey", count: 5))
    }

    @MainActor @Test func aLateReplyCannotRestoreTheTripAfterRebindingOrSwitchingAccounts() async throws {
        let owner = LioJourneyClient.Owner(environment: UUID(), account: UUID())
        let first = Host(), resumed = Host(), source = LioJourneySource()
        let a = first.client(owner), b = resumed.client(owner), old = UUID(), current = UUID()
        first.replies = [try reply("甲"), try reply("乙")]
        await source.refresh(client: a, session: old)
        let store = try #require(source.displayStore(client: a, session: old))
        #expect(source.displayStore(client: b, session: current) == nil)
        resumed.replies = [Self.journeyJSON]
        first.meanwhile = { await source.refresh(client: b, session: current) }
        await source.refresh(client: a, session: old)
        #expect(source.displayStore(client: b, session: current) === store)
        #expect(source.displayStore(client: a, session: old) == nil)
        #expect(store.displayPlans([]).isEmpty && store.withdrawnTripIDs == ["trip-j-1"])
        let other = first.client(.init(environment: owner.environment, account: UUID()))
        #expect(source.displayStore(client: other, session: current) == nil)
        #expect(source.displayStore(client: first.client(nil), session: current) == nil)
        await source.refresh(client: other, session: current)
        #expect(!LioTripCanvasModel(journey: store).follows(source.store))
        #expect(source.store?.withdrawnTripIDs == [])
    }

    @MainActor @Test func aLateEnsureNeverRetargetsAnEditToTheNewTrip() async throws {
        let host = Host(), source = LioJourneySource(), revision = UUID()
        let client = host.client(.init(environment: UUID(), account: UUID()))
        host.replies = [#"{"version":"journey.1","journey":null,"trip":null,"facts":null,"wishes":[],"proposals":[]}"#]
        await source.refresh(client: client, session: revision)
        let store = try #require(source.displayStore(client: client, session: revision))
        host.replies = [try reply("乙", trip: "trip-j-2"), Self.journeyJSON]
        host.meanwhile = { await source.refresh(client: client, session: revision) }
        let outcome = await store.apply([.wishAdd("故宫")], actionID: "app-old")
        #expect(outcome == .failed(.unavailable))
        #expect(store.visibleSnapshot?.trip?.tripID == "trip-j-2")
        #expect(host.sent == ["GET /v1/journey", "POST /v1/journey/ensure", "GET /v1/journey"])
    }

    @MainActor @Test func refusalStaysHiddenOfflineUntilConfirmedAgain() async throws {
        let server = LioJourneyStoreTests.Server(), owner = UUID()
        let client = LioJourneyClient(baseURL: URL(string: "https://fixture.invalid")!, isCurrent: { true },
                                      bearer: { "synthetic" }, exchange: server.exchange)
        let store = LioJourneyStore(client: client)
        for status in [403, 401] {
            server.script = [.json(try reply("甲")), .status(status, "{}"), .offline, .json(try reply("乙"))]
            await store.refresh(owner: owner)
            let original = try #require(store.displayPlans([]).first)
            let screen = LioTripCanvasModel(journey: store)
            for _ in 0..<2 {
                await store.refresh(owner: owner)
                #expect(!screen.follows(store) && screen.mapCanvas.days.isEmpty)
                #expect(store.displayPlans([original, local("other")]).map(\.tripID) == ["other"])
            }
            await store.refresh(owner: owner)
            #expect(screen.follows(store) && store.displayPlans([]).first != original)
        }
    }
}

extension LioJourneyPlansTests {
    enum Request: CaseIterable { case write, lookup, reconcile, confirmation, ensure }

    @MainActor @Test(arguments: [401, 403], Request.allCases)
    func deniedJourneyRequestsHidePlacesButKeepTheOriginalAction(_ status: Int, _ request: Request) async throws {
        let server = LioJourneyStoreTests.Server(), owner = UUID()
        let client = LioJourneyClient(baseURL: URL(string: "https://fixture.invalid")!, isCurrent: { true },
                                      bearer: { "synthetic" }, exchange: server.exchange)
        let store = LioJourneyStore(client: client)
        server.script = [.json(try reply("甲"))]
        await store.refresh(owner: owner)
        let screen = LioTripCanvasModel(journey: store)
        let plan = try #require(store.displayPlans([]).first)
        let kept = LioRoadbook(savedPlan: plan).kept(at: Date(timeIntervalSince1970: 123))
        let denial = LioJourneyStoreTests.Server.Reply.status(status, "{}")
        let failure: LioJourneyFailure = status == 401 ? .signInRequired : .denied
        let id = "app-1723"
        let unknown = request == .lookup || request == .reconcile
        server.script = [denial]
        switch request {
        case .write:
            #expect(await store.apply([.wishAdd("故宫")], actionID: id) == .failed(failure))
        case .lookup, .reconcile:
            server.script = request == .lookup ? [.offline, denial] : [.offline, .offline, denial]
            #expect(await store.apply([.wishAdd("故宫")], actionID: id) == .unknown(actionID: id))
            if request == .reconcile {
                #expect(screen.follows(store) && store.displayPlans([]) == [plan])
                await store.reconcile()
            }
        case .confirmation:
            #expect(await store.confirmation(proposalRef: "p-1", opIDs: [1]) == .failure(failure))
        case .ensure:
            #expect(await store.ensure() == nil)
        }
        #expect(server.script.isEmpty)
        for offline in [false, true] {
            if offline {
                server.script = [.offline]
                await store.refresh(owner: owner)
            }
            #expect(store.displayPlans([plan, local("other")]).map(\.tripID) == ["other"])
            #expect(LioTaxiTripPlaces.confirmed(in: store.displayPlans([])).isEmpty)
            #expect(!screen.follows(store) && screen.mapCanvas.days.isEmpty)
            #expect(!LioRoadbook.library(kept: [kept], candidates: [], language: .chinese,
                                        missingDetails: store.withdrawnTripIDs).contains { $0.source == .saved })
            #expect(store.unresolved == (unknown ? [id] : []))
        }
        server.script = [.json(try reply("乙"))]
        if unknown {
            let saved = #"{"action_id":"app-1723","state":"saved","reason":null,"trip":null,"needs_version":null,"diff":[],"summary":""}"#
            server.script.insert(.json(saved), at: 0)
            await store.reconcile()
            #expect(server.routes.filter { $0 == "POST /v1/journey/ops" }.count == 1)
            let lookups = server.routes.filter { $0.contains("/actions") }
            #expect(lookups == Array(repeating: "GET /v1/journey/actions?id=app-1723", count: request == .lookup ? 2 : 3))
            #expect(store.unresolved.isEmpty && store.takeSettled(id) != nil)
        } else {
            await store.refresh(owner: owner)
        }
        #expect(screen.follows(store) && !store.withdrawnTripIDs.contains(plan.tripID))
        #expect(LioTaxiTripPlaces.confirmed(in: store.displayPlans([])).first?.addressZH == "乙路1号")
    }
}

extension LioJourneyPlansTests {
    @MainActor @Test func lateRefusalCannotHideAReboundSessionOrANewerTrip() async throws {
        for change in ["owner", "session", "trip", "correction", "offline"] {
            let server = LioJourneyStoreTests.Server(), owner = UUID()
            let client = LioJourneyClient(baseURL: URL(string: "https://fixture.invalid")!, isCurrent: { true },
                                          bearer: { "synthetic" }, exchange: server.exchange)
            let store = LioJourneyStore(client: client)
            server.script = [.json(try reply("甲"))]
            await store.refresh(owner: owner)
            let other = try reply("乙", trip: change == "trip" ? "trip-j-2" : "trip-j-1")
            let offline = change == "session" || change == "offline"
            server.script = [offline ? .offline : .json(other), .status(403, "{}")]
            server.meanwhile = {
                if change == "session" { store.rebind(client: client) }
                await store.refresh(owner: change == "owner" ? UUID() : owner)
            }
            #expect(await store.apply([.wishAdd("故宫")], actionID: "app-late") == .failed(.denied))
            let places = LioTaxiTripPlaces.confirmed(in: store.displayPlans([]))
            if change == "offline" {
                #expect(places.isEmpty) // An offline attempt is not a new authorization.
            } else {
                #expect(places.first?.addressZH == (offline ? "甲路1号" : "乙路1号"))
            }
        }
    }

    @MainActor @Test func earlierReadCannotUndoANewerRefusal() async throws {
        let server = LioJourneyStoreTests.Server(), owner = UUID()
        let client = LioJourneyClient(baseURL: URL(string: "https://fixture.invalid")!, isCurrent: { true },
                                      bearer: { "synthetic" }, exchange: server.exchange)
        let store = LioJourneyStore(client: client)
        server.script = [.json(try reply("甲")), .status(401, "{}"), .json(try reply("乙"))]
        await store.refresh(owner: owner)
        server.meanwhile = {
            #expect(await store.confirmation(proposalRef: "p-1", opIDs: [1]) == .failure(.signInRequired))
        }
        await store.refresh(owner: owner)
        #expect(store.displayPlans([]).isEmpty && store.withdrawnTripIDs == ["trip-j-1"])
    }
}

private extension LioJourneyStoreTests.Server {
    func journeyClient(_ owner: LioJourneyClient.Owner? = nil) -> LioJourneyClient {
        LioJourneyClient(baseURL: URL(string: "https://fixture.invalid")!, owner: owner,
                         isCurrent: { true }, bearer: { "synthetic" }, exchange: exchange)
    }
}

extension LioJourneyPlansTests {
    @MainActor @Test(arguments: [401, 403], [Request.write, .lookup, .reconcile])
    func inFlightSnapshotCannotRestoreDeniedPlaces(_ status: Int, _ request: Request) async throws {
        let server = LioJourneyStoreTests.Server(), owner = UUID()
        let client = server.journeyClient()
        let store = LioJourneyStore(client: client)
        let original = try reply("甲")
        server.script = [.json(original)]
        await store.refresh(owner: owner)
        let screen = LioTripCanvasModel(journey: store)
        let plan = try #require(store.displayPlans([]).first)
        let kept = LioRoadbook(savedPlan: plan).kept(at: Date(timeIntervalSince1970: 123))
        let id = "app-race"
        if request == .reconcile {
            server.script = [.offline, .offline]
            #expect(await store.apply([.wishAdd("故宫")], actionID: id) == .unknown(actionID: id))
        }

        // Begin a GET while the write or action lookup is on the wire. Deliver its 200 only after the refusal.
        let release = AsyncStream<Void>.makeStream()
        var read: Task<Bool, Never>?
        let startRead: @MainActor () async -> Void = {
            let started = AsyncStream<Void>.makeStream()
            server.meanwhile = {
                started.continuation.finish()
                for await _ in release.stream {}
            }
            read = Task {
                defer { started.continuation.finish() }
                return await store.refresh(owner: owner)
            }
            for await _ in started.stream {}
        }
        server.script = [.status(status, "{}"), .json(original), .offline, .json(try reply("乙"))]
        if request == .lookup {
            server.script.insert(.offline, at: 0)
            server.meanwhile = { server.meanwhile = startRead }
        } else {
            server.meanwhile = startRead
        }
        if request == .reconcile {
            await store.reconcile()
        } else {
            let outcome = await store.apply([.wishAdd("故宫")], actionID: id)
            let reason: LioJourneyFailure = status == 401 ? .signInRequired : .denied
            #expect(outcome == (request == .write ? .failed(reason) : .unknown(actionID: id)))
        }
        #expect(store.displayPlans([]).isEmpty && !screen.follows(store))
        release.continuation.finish()
        #expect(await read?.value == false)
        for offline in [false, true] {
            if offline { await store.refresh(owner: owner) }
            #expect(store.displayPlans([]).isEmpty && !screen.follows(store))
            #expect(LioTaxiTripPlaces.confirmed(in: store.displayPlans([plan])).isEmpty)
            #expect(!LioRoadbook.library(kept: [kept], candidates: [], language: .chinese,
                                        missingDetails: store.withdrawnTripIDs).contains { $0.source == .saved })
        }
        await store.refresh(owner: owner)
        #expect(LioTaxiTripPlaces.confirmed(in: store.displayPlans([])).first?.addressZH == "乙路1号")
        #expect(store.unresolved == (request == .write ? [] : [id]))
        #expect(server.routes.filter { $0 == "POST /v1/journey/ops" }.count == 1)
        #expect(server.routes.filter { $0.contains("/actions") }.allSatisfy { $0.hasSuffix("?id=app-race") })
    }

    @MainActor @Test(arguments: [401, 403])
    func refusalAfterTimeoutStillWithdrawsThePreviousRead(_ status: Int) async throws {
        let server = LioJourneyStoreTests.Server(), owner = UUID()
        let client = server.journeyClient()
        let store = LioJourneyStore(client: client)
        server.script = [.json(try reply("甲")), .offline, .status(status, "{}")]
        await store.refresh(owner: owner)
        server.meanwhile = { await store.refresh(owner: owner) }
        await store.refresh(owner: owner)
        #expect(store.displayPlans([]).isEmpty)
        server.script = [.json(try reply("乙")), .status(status, "{}")]
        server.meanwhile = { await store.refresh(owner: owner) }
        await store.refresh(owner: owner)
        #expect(LioTaxiTripPlaces.confirmed(in: store.displayPlans([])).first?.addressZH == "乙路1号")
    }

    @MainActor @Test(arguments: [401, 403])
    func confirmationRetryUsesTheSessionOfTheActualRequest(_ status: Int) async throws {
        let server = LioJourneyStoreTests.Server(), owner = UUID()
        let client = server.journeyClient()
        let active = LioJourneyStoreTests.Box<LioJourneyStore?>(nil)
        let store = LioJourneyStore(client: client, pause: { _ in await active.value?.refresh(owner: owner) })
        active.value = store
        defer { active.value = nil }
        server.script = [.json(try reply("甲")), .status(503, #"{"failure":"busy"}"#),
                         .json(try reply("乙")), .status(status, "{}"), .offline]
        await store.refresh(owner: owner)
        let failure: LioJourneyFailure = status == 401 ? .signInRequired : .denied
        #expect(await store.confirmation(proposalRef: "p-1", opIDs: [1]) == .failure(failure))
        #expect(store.displayPlans([]).isEmpty)
        await store.refresh(owner: owner)
        #expect(store.displayPlans([]).isEmpty && server.routes.count == 5)
        try #require(server.bodies.count == 5)
        #expect(server.bodies[1] == server.bodies[3])
    }

    @MainActor @Test(arguments: [401, 403])
    func withdrawnBooksRemainReadOnlyBetweenSessionsOfTheirOwner(_ status: Int) async throws {
        let server = LioJourneyStoreTests.Server(), source = LioJourneySource()
        let owner = LioJourneyClient.Owner(environment: UUID(), account: UUID())
        let first = server.journeyClient(owner), resumed = server.journeyClient(owner), session = UUID()
        server.script = [.json(try reply("甲")), .status(status, "{}"), .offline, .json(try reply("乙"))]
        await source.refresh(client: first, session: UUID())
        let store = try #require(source.store)
        let screen = LioTripCanvasModel(journey: store)
        let kept = LioRoadbook(savedPlan: try #require(store.displayPlans([]).first)).kept(at: .now)
        _ = await store.apply([.wishAdd("故宫")], actionID: "app-book")
        for rebound in [false, true] {
            if rebound { await source.refresh(client: resumed, session: session) }
            let current = source.displayStore(client: resumed, session: session)
            #expect(!screen.follows(current) && screen.mapCanvas.days.isEmpty)
            let plans = current?.displayPlans([]) ?? []
            #expect(LioTaxiTripPlaces.confirmed(in: plans).isEmpty)
            #expect(!LioRoadbook.library(kept: [kept], candidates: [], language: .chinese,
                                        missingDetails: source.withdrawnTripIDs(for: resumed)).contains { $0.source == .saved })
        }
        #expect(source.withdrawnTripIDs(for: server.journeyClient(nil)).isEmpty)
        #expect(source.withdrawnTripIDs(for: server.journeyClient(.init(environment: owner.environment, account: UUID()))).isEmpty)
        #expect(source.withdrawnTripIDs(for: server.journeyClient(.init(environment: UUID(), account: owner.account))).isEmpty)
        await source.refresh(client: resumed, session: session)
        #expect(source.withdrawnTripIDs(for: resumed).isEmpty && screen.follows(store))
        #expect(LioTaxiTripPlaces.confirmed(in: store.displayPlans([])).first?.addressZH == "乙路1号")
    }
}

extension LioJourneyPlansTests {
    /// The GET was issued first. Deliver its unchanged content on either side of the later request's refusal.
    @MainActor @Test(arguments: [401, 403], [Request.write, .lookup, .reconcile, .confirmation])
    func olderReadAndLaterRefusal(_ status: Int, _ path: Request) async throws {
        for readFirst in [true, false] {
            let server = LioJourneyStoreTests.Server(), owner = UUID()
            let store = LioJourneyStore(client: server.journeyClient())
            let original = try reply("甲"), id = "app-order"
            server.script = [.json(original)]
            await store.refresh(owner: owner)
            let screen = LioTripCanvasModel(journey: store)
            let kept = LioRoadbook(savedPlan: try #require(store.displayPlans([]).first)).kept()
            if path == .reconcile {
                server.script = [.offline, .offline]
                #expect(await store.apply([.wishAdd("故宫")], actionID: id) == .unknown(actionID: id))
            }

            let denial = LioJourneyStoreTests.Server.Reply.status(status, "{}")
            server.script = readFirst ? [.json(original), denial] : [denial, .json(original)]
            let readGate = AsyncStream<Void>.makeStream(), readStarted = AsyncStream<Void>.makeStream()
            server.meanwhile = {
                readStarted.continuation.finish()
                for await _ in readGate.stream {}
            }
            let read = Task {
                defer { readStarted.continuation.finish() }
                return await store.refresh(owner: owner)
            }
            for await _ in readStarted.stream {}
            let gate = AsyncStream<Void>.makeStream(), started = AsyncStream<Void>.makeStream()
            let pause: @MainActor () async -> Void = {
                started.continuation.finish()
                for await _ in gate.stream {}
            }
            if path == .lookup {
                server.script.insert(.offline, at: 0)
                server.meanwhile = { server.meanwhile = pause }
            } else {
                server.meanwhile = pause
            }
            let later = Task {
                defer { started.continuation.finish() }
                switch path {
                case .confirmation: _ = await store.confirmation(proposalRef: "p-1", opIDs: [1])
                case .reconcile: await store.reconcile()
                default: _ = await store.apply([.wishAdd("故宫")], actionID: id)
                }
            }
            for await _ in started.stream {}
            if readFirst {
                readGate.continuation.finish()
                #expect(await read.value)
            }
            gate.continuation.finish()
            await later.value
            if !readFirst {
                readGate.continuation.finish()
                #expect(await read.value == false)
            }
            for offline in [false, true] {
                if offline { await store.refresh(owner: owner) }
                #expect(store.displayPlans([]).isEmpty && !screen.follows(store))
                #expect(LioTaxiTripPlaces.confirmed(in: store.displayPlans([])).isEmpty)
                #expect(kept.isWithdrawn(store.withdrawnTripIDs))
            }
            #expect(store.unresolved == (path == .lookup || path == .reconcile ? [id] : []))
            server.script = [.json(try reply("乙"))]
            await store.refresh(owner: owner)
            #expect(LioTaxiTripPlaces.confirmed(in: store.displayPlans([])).first?.addressZH == "乙路1号")
        }
    }
}

extension LioJourneyPlansTests {
    @MainActor @Test(arguments: [401, 403], [false, true])
    func coldDenialKeepsOnlyJourneyBooksReadOnly(_ status: Int, _ switchBack: Bool) async throws {
        let directory = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString)
        defer { try? FileManager.default.removeItem(at: directory) }
        let books = LioRoadbookStore(directory: directory)
        let server = LioJourneyStoreTests.Server()
        let owner = LioJourneyClient.Owner(environment: UUID(), account: UUID())
        let a = server.journeyClient(owner), b = server.journeyClient(.init(environment: owner.environment, account: UUID()))
        var source = LioJourneySource()
        let original = try reply("甲")
        server.script = [.json(original)]
        await source.refresh(client: a, session: UUID())
        let plan = try #require(source.store?.displayPlans([]).first)
        let other = local("other-trip-j-1")
        try books.save(LioRoadbook(savedPlan: plan).kept())
        try books.save(LioRoadbook(savedPlan: other).kept())
        func active() -> [LioRoadbook] {
            LioRoadbook.library(kept: books.load(), candidates: [], language: .chinese,
                                missingDetails: source.withdrawnTripIDs(for: a),
                                journeyAccessRefused: source.accessRefused(for: a)).filter { $0.source == .saved }
        }
        func taxiCount() -> Int {
            active().flatMap { $0.itinerary.days.flatMap(\.stops) }.compactMap { LioRoadbook.taxiDestination($0.place) }.count
        }
        // No explicit denial: an offline session can use its own books.
        server.script = [.offline]
        await source.refresh(client: a, session: UUID())
        #expect(active().count == 2 && taxiCount() == 2)
        if switchBack {
            await source.refresh(client: b, session: UUID())
            #expect(source.withdrawnTripIDs(for: b).isEmpty && source.store?.displayPlans([]).isEmpty == true)
        } else {
            source = LioJourneySource()
        }
        let session = UUID()
        server.script = [.status(status, "{}"), .offline, .json(original)]
        for _ in 0..<2 {
            await source.refresh(client: a, session: session)
            #expect(books.load().count == 2)
            #expect(active().map(\.id) == [LioRoadbook(savedPlan: other).id])
            #expect(taxiCount() == 0)
            #expect(source.store?.displayPlans([plan, other]) == [other])
            #expect(source.withdrawnTripIDs(for: b).isEmpty)
        }
        await source.refresh(client: a, session: session)
        #expect(active().count == 2)
        #expect(taxiCount() == 2)
        #expect(books.load().count == 2)
    }
}

extension LioJourneyPlansTests {
    @MainActor @Test(arguments: [401, 403], [true, false])
    func restoredRoadbookObeysTheCurrentRefusalEvenWhenTheFileWasUnreadable(_ status: Int, _ wholeDirectory: Bool) async throws {
        let fm = FileManager.default
        let root = fm.temporaryDirectory.appendingPathComponent(UUID().uuidString)
        defer { try? fm.removeItem(at: root) }
        let books = LioRoadbookStore(directory: root.appendingPathComponent("books"))
        let server = LioJourneyStoreTests.Server()
        let owner = LioJourneyClient.Owner(environment: UUID(), account: UUID())
        let a = server.journeyClient(owner), b = server.journeyClient(.init(environment: owner.environment, account: UUID()))
        let original = try reply("甲")
        let first = LioJourneySource()
        server.script = [.json(original)]
        await first.refresh(client: a, session: UUID())
        let plan = try #require(first.store?.displayPlans([]).first)
        try books.save(LioRoadbook(savedPlan: plan).kept())
        let file = try #require(fm.contentsOfDirectory(at: books.directory, includingPropertiesForKeys: nil)
            .first { $0.pathExtension == "json" })
        let opened = try #require(LioRoadbookCopies(store: books).books.first)
        let other = LioRoadbook(savedPlan: local("other-trip-j-1")).kept()
        try books.save(other)

        let source = LioJourneySource(), session = UUID()
        let unavailable = wholeDirectory ? books.directory : file
        let backup = root.appendingPathComponent("held")
        try fm.moveItem(at: unavailable, to: backup)
        if !wholeDirectory { try fm.createDirectory(at: file, withIntermediateDirectories: false) }
        let failed = LioRoadbookCopies(store: books)
        #expect(!failed.books.contains { $0.id == opened.id })
        if !wholeDirectory { #expect(failed.failure == .skippedFiles) }
        server.script = [.status(status, "{}"), .offline, .json(original)]
        await source.refresh(client: a, session: session)
        if !wholeDirectory { try fm.removeItem(at: file) }
        try fm.moveItem(at: backup, to: unavailable)

        func active() -> [LioRoadbook] {
            LioRoadbook.library(kept: LioRoadbookCopies(store: books).books, candidates: [], language: .chinese,
                                missingDetails: source.withdrawnTripIDs(for: a),
                                journeyAccessRefused: source.accessRefused(for: a)).filter { $0.source == .saved }
        }
        func readOnly() -> Bool {
            opened.isWithdrawn(source.withdrawnTripIDs(for: a), journeyAccessRefused: source.accessRefused(for: a))
        }
        for offline in [false, true] {
            if offline { await source.refresh(client: a, session: session) }
            #expect(source.store?.accessRefused == true)
            #expect(source.accessRefused(for: server.journeyClient(owner)))
            #expect(!source.accessRefused(for: b) && !source.accessRefused(for: nil))
            #expect(!source.accessRefused(for: server.journeyClient(.init(environment: UUID(), account: owner.account))))
            #expect(books.load().count == 2)
            #expect(active().map(\.id) == [other.id])
            #expect(readOnly())
            #expect(active().flatMap { $0.itinerary.days.flatMap(\.stops) }.compactMap { LioRoadbook.taxiDestination($0.place) }.isEmpty)
            #expect(source.withdrawnTripIDs(for: b).isEmpty)
        }
        await source.refresh(client: a, session: session)
        #expect(!readOnly())
        #expect(active().count == 2)
        #expect(active().flatMap { $0.itinerary.days.flatMap(\.stops) }.compactMap { LioRoadbook.taxiDestination($0.place) }.count == 2)
    }
}

// #1723: the taxi tool may open before the Trips tab binds its Journey.
extension LioJourneyPlansTests {
    @MainActor private final class TaxiHost {
        let root = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString)
        let owner = LioJourneyClient.Owner(environment: UUID(), account: UUID())
        let source = LioJourneySource(), server = LioJourneyStoreTests.Server()
        var session = LioSessionAvailability(revision: UUID(), available: true)
        var current = true

        func store(_ identity: LioJourneyClient.Owner) -> LioSavedPlans {
            let directory = root.appendingPathComponent(identity.environment.uuidString, isDirectory: true)
                .appendingPathComponent(identity.account.uuidString, isDirectory: true)
            return LioSavedPlans(directory: LioSavedPlans.storageDirectory(inMessageDirectory: directory),
                                 isCurrent: { self.current })
        }

        func places(_ model: LioSavedPlansModel, _ store: LioSavedPlans,
                    _ client: LioJourneyClient?, active: Bool = true) -> [LioTaxiPlace] {
            LioTaxiTripPlaces.forTools(saved: model, store: store, source: source, client: client,
                                       session: session, isCurrent: { active })
        }
    }

    @MainActor @Test func taxiBeforeTripsShowsOnlyTheSavedTemplateOfThisSession() throws {
        let host = TaxiHost()
        defer { try? FileManager.default.removeItem(at: host.root) }
        let client = host.server.journeyClient(host.owner), store = host.store(host.owner)
        let template = try store.saveTemplate(LioRoadbookTemplates.all(.chinese)[0])
        let expected = LioTaxiTripPlaces.confirmed(in: [template])
        #expect(expected.count == 12)
        let model = LioSavedPlansModel(store: store)
        #expect(host.places(model, store, client) == expected)
        #expect(host.places(model, store, client, active: false).isEmpty)
        #expect(host.places(model, store, host.server.journeyClient()).isEmpty)
        host.session = .init(revision: UUID(), available: false)
        #expect(host.places(model, store, client).isEmpty)
        host.session = .init(revision: UUID(), available: true)
        let resumed = host.store(host.owner)
        #expect(host.places(model, resumed, client).isEmpty)
        #expect(host.places(LioSavedPlansModel(store: resumed), resumed, client) == expected)
        for other in [LioJourneyClient.Owner(environment: UUID(), account: host.owner.account),
                      LioJourneyClient.Owner(environment: host.owner.environment, account: UUID())] {
            let next = host.server.journeyClient(other), nextStore = host.store(other)
            #expect(host.places(model, store, next).isEmpty)
            #expect(host.places(model, nextStore, next).isEmpty)
            let shanghai = try nextStore.saveTemplate(LioRoadbookTemplates.all(.english)[1])
            let own = LioTaxiTripPlaces.confirmed(in: [shanghai])
            #expect(!own.isEmpty && own != expected)
            #expect(host.places(LioSavedPlansModel(store: nextStore), nextStore, next) == own)
        }
        host.current = false
        #expect(host.places(model, store, client).isEmpty)
        host.current = true
        model.remove(template)
        #expect(host.places(model, store, client).isEmpty && host.server.routes.isEmpty)
    }

    @MainActor @Test func neitherChatNorAnotherRoutesContentsCanStandInForASavedTemplate() throws {
        let host = TaxiHost()
        defer { try? FileManager.default.removeItem(at: host.root) }
        let client = host.server.journeyClient(host.owner), store = host.store(host.owner)
        let templates = LioRoadbookTemplates.all(.chinese).map(LioPlanSummary.init(template:))
        let first = templates[0]
        let chat = LioPlanSummary(tripID: "trip-j-1", tripVersion: 1, source: .chat, startDate: nil, itinerary: first.itinerary)
        try store.save(chat)
        let legacy = LioTaxiTripPlaces.confirmed(in: [chat])
        #expect(!legacy.isEmpty)
        let model = LioSavedPlansModel(store: store)
        #expect(host.places(model, store, nil) == legacy)
        #expect(host.places(model, store, client).isEmpty)
        for (source, content) in [(LioPlanSummary.Source.template, templates[1]), (.chat, first)] {
            let replacement = LioPlanSummary(tripID: first.tripID, tripVersion: 0, source: source,
                                             startDate: nil, itinerary: content.itinerary)
            try store.save(replacement)
            #expect(host.places(LioSavedPlansModel(store: store), store, client).isEmpty)
        }
    }

    @MainActor @Test func taxiFollowsTheBoundJourneyAndDoesNotReviveAWithdrawnTemplateID() async throws {
        let host = TaxiHost()
        defer { try? FileManager.default.removeItem(at: host.root) }
        let client = host.server.journeyClient(host.owner), store = host.store(host.owner)
        let plan = try store.saveTemplate(LioRoadbookTemplates.all(.chinese)[0])
        let model = LioSavedPlansModel(store: store)
        let expected = LioTaxiTripPlaces.confirmed(in: [plan])
        host.server.script = [.offline, .json(try reply("甲")), .offline, .status(403, "{}"),
                              .json(try reply("乙", trip: plan.tripID)), .json(Self.journeyJSON)]
        func refresh() async {
            await host.source.refresh(client: client, session: host.session.revision)
        }
        await refresh()
        #expect(host.places(model, store, client) == expected)
        await refresh()
        let bound = host.places(model, store, client)
        #expect(bound.first?.addressZH == "甲路1号" && bound.count > expected.count)
        await refresh()
        #expect(host.places(model, store, client) == bound)
        await refresh()
        #expect(host.places(model, store, client) == expected)
        await refresh()
        let sameID = host.places(model, store, client)
        #expect(sameID.first?.addressZH == "乙路1号" && sameID.count == 2)
        await refresh()
        #expect(host.places(model, store, client).isEmpty)
        host.session = .init(revision: UUID(), available: true)
        let resumed = host.store(host.owner)
        #expect(host.places(LioSavedPlansModel(store: resumed), resumed, client).isEmpty)
        #expect(host.server.routes == Array(repeating: "GET /v1/journey", count: 6))
    }
}

extension LioJourneyPlansTests {
    @MainActor @Test(arguments: [false, true])
    func taxiAfterSuccessfulEmptyReadUsesTheSameConfirmedChatStopsAsTrips(_ hasJourney: Bool) async throws {
        let host = TaxiHost()
        defer { try? FileManager.default.removeItem(at: host.root) }
        let store = host.store(host.owner), client = host.server.journeyClient(host.owner)
        let trace = LioChatTripPlacesTests.trace, id = LioChatTripPlacesTests.tripID
        let content = try richContent("matched")
        let hash = try RichStructuredTripDocument.decode(canonical(content)).contentSHA256
        let trip: [String: Any] = ["trip_id": id, "version": 4, "content_sha256": hash, "content": content]
        let bytes = try canonical(["version": "TRIP-structured-read.3", "request_id": trace, "trip": trip] as [String: Any])
        let read = LioChatTripPlaces(enabled: true, read: { requested in
            #expect(requested == id)
            return .init(status: 200, requestID: trace, bytes: bytes)
        })
        let card = LioPlanSummary(tripID: id, tripVersion: 3, title: "北京", startDate: nil, undated: true, days: local(id).days)
        let reference = LioChatTripReference(tripID: id, tripVersion: 3, contentSHA256: hash)
        let outcome = await LioSavedPlansModel(store: store).save(card, reference: reference, places: read)
        #expect(outcome == .replaced)
        let model = LioSavedPlansModel(store: store)
        #expect(model.plans.first?.tripVersion == 4)
        #expect(host.places(model, store, client).isEmpty && host.server.routes.isEmpty)

        let empty = hasJourney ? Self.journeyJSON
            : #"{"version":"journey.1","journey":null,"trip":null,"facts":null,"wishes":[],"proposals":[]}"#
        host.server.script = [.json(empty), .offline, .offline, .status(403, "{}"), .offline,
                              .json(empty), .json(try reply("乙", trip: id)), .json(empty)]
        func refresh() async {
            await host.source.refresh(client: client, session: host.session.revision)
        }
        await refresh()
        let bound = try #require(host.source.displayStore(client: client, session: host.session.revision))
        let snapshot = try #require(bound.visibleSnapshot)
        #expect((snapshot.journey != nil) == hasJourney && snapshot.trip == nil)
        let expected = LioTaxiTripPlaces.confirmed(in: bound.displayPlans(model.plans))
        #expect(expected.count == 2) // The third stop in matched has no confirmed location.
        #expect(host.places(model, store, client) == expected)
        await refresh()
        #expect(host.places(model, store, client) == expected)
        let other = host.server.journeyClient(.init(environment: host.owner.environment, account: UUID()))
        #expect(host.places(model, store, other).isEmpty)
        host.session = .init(revision: UUID(), available: true)
        let resumed = host.store(host.owner), reopened = LioSavedPlansModel(store: resumed)
        func places() -> [LioTaxiPlace] { host.places(reopened, resumed, client) }
        #expect(places().isEmpty)
        await refresh() // Same account, re-bound offline, last successful read retained.
        #expect(places() == expected && host.places(model, resumed, client).isEmpty)
        await refresh()
        #expect(places().isEmpty)
        await refresh()
        #expect(places().isEmpty)
        await refresh()
        #expect(places() == expected)
        let before = places()
        let selected = try #require(before.first)
        let pickup = try #require(before.last).independent
        var request = LioTaxiRequestState()
        request.start(.handoff, route: .init(pickup: pickup, destination: selected))
        let pending = try #require(request.current)
        await refresh()
        let late = LioTaxiEndpoints(pickup: pickup, destination: selected, candidates: before)
        #expect(late.driver(selected) == nil)
        #expect(late.route == nil)
        #expect(!request.accepts(pending, route: late.route))
        #expect(places().first?.addressZH == "乙路1号")
        await refresh() // The same ID was explicitly withdrawn. Its phone copy must not reappear.
        #expect(bound.withdrawnTripIDs.contains(id) && places().isEmpty)
        #expect(host.server.routes == Array(repeating: "GET /v1/journey", count: 8))
    }
}

// #1723: the taxi page stays open while the user visits Trips.
extension LioJourneyPlansTests {
    @MainActor @Test(arguments: [401, 403, 200])
    func aTripDestinationExpiresWithoutRebindingToAnEqualManualPlace(_ status: Int) async throws {
        let host = TaxiHost()
        defer { try? FileManager.default.removeItem(at: host.root) }
        let store = host.store(host.owner), client = host.server.journeyClient(host.owner)
        try store.saveTemplate(LioRoadbookTemplates.all(.chinese)[0])
        let model = LioSavedPlansModel(store: store)
        let original = try reply("甲")
        host.server.script = [.json(original), .offline, status == 200 ? .json(Self.journeyJSON) : .status(status, "{}"),
                              .offline, .json(original), .json(try reply("乙"))]
        func refresh() async { await host.source.refresh(client: client, session: host.session.revision) }
        func choices() -> [LioTaxiPlace] { host.places(model, store, client) }
        await refresh()
        let before = choices()
        let chosen = try #require(before.first)
        let other = before[1], template = try #require(before.last)
        #expect(chosen.nameZH == other.nameZH && chosen.id != other.id)
        #expect(chosen.tripReference != nil && template.tripReference != nil)
        let manual = chosen.independent
        #expect(chosen == manual && !chosen.sameSelection(as: manual))
        let recent = LioTaxiRecentPlaces(directory: host.root.appendingPathComponent("recents"))
        _ = try recent.record(manual)
        let bytes = try Data(contentsOf: host.root.appendingPathComponent("recents").appendingPathComponent(LioTaxiRecentPlaces.fileName))
        let live = LioTaxiEndpoints(pickup: template, destination: chosen, candidates: before)
        var requests = LioTaxiRequestState()
        requests.start(.handoff, route: try #require(live.route))
        let operation = try #require(requests.current)
        await refresh()
        #expect(chosen.usable(in: choices()) && live.driver(chosen) == chosen)
        await refresh()
        // A late result may still hold the previous array while the view is catching up.
        let stale = LioTaxiEndpoints(pickup: template, destination: chosen, candidates: before)
        #expect(stale.expired && stale.route == nil && stale.driver(chosen) == nil)
        #expect(!requests.accepts(operation, route: stale.route))
        let swapped = LioTaxiEndpoints(pickup: chosen, destination: manual, candidates: choices())
        #expect(swapped.pickup == nil && swapped.driver(manual) == manual)
        #expect(template.usable(in: choices()) && manual.usable(in: choices()))
        let loaded = try #require(recent.load().first)
        #expect(loaded.tripReference == nil && loaded.sameSelection(as: manual))
        await refresh()
        #expect(!chosen.usable(in: choices()))
        await refresh()
        let recovered = LioTaxiEndpoints(pickup: stale.pickup, destination: stale.destination, candidates: choices())
        #expect(recovered.destination == nil && recovered.route == nil)
        let selectedAgain = try #require(choices().first)
        #expect(selectedAgain.addressZH == "甲路1号" && selectedAgain.usable(in: choices()))
        await refresh()
        let updated = try #require(choices().first)
        #expect(updated.id == selectedAgain.id && updated.addressZH == "乙路1号")
        #expect(!selectedAgain.usable(in: before) && !selectedAgain.usable(in: choices()))
        #expect(updated.usable(in: choices()) && manual.usable(in: choices()))
        let unchanged = try Data(contentsOf: host.root.appendingPathComponent("recents").appendingPathComponent(LioTaxiRecentPlaces.fileName))
        #expect(bytes == unchanged)
        #expect(host.server.routes == Array(repeating: "GET /v1/journey", count: 6))
    }

    @MainActor @Test func identicalPlacesFromAnotherTripOrAccountDoNotValidateTheSelection() async throws {
        let host = TaxiHost()
        let client = host.server.journeyClient(host.owner), store = host.store(host.owner)
        let model = LioSavedPlansModel(store: store)
        let original = try reply("甲")
        let otherTrip = try reply("甲", trip: "trip-j-2")
        host.server.script = [.json(original), .json(otherTrip), .json(otherTrip)]
        await host.source.refresh(client: client, session: host.session.revision)
        let initial = host.places(model, store, client)
        let a = try #require(initial.first)
        await host.source.refresh(client: client, session: host.session.revision)
        let second = host.places(model, store, client)
        let b = try #require(second.first)
        #expect(a == b && !a.usable(in: second) && !a.usable(in: initial))
        #expect(b.usable(in: second) && a.independent.usable(in: second))
        let other = LioJourneyClient.Owner(environment: host.owner.environment, account: UUID())
        let otherStore = host.store(other), next = host.server.journeyClient(other)
        let otherModel = LioSavedPlansModel(store: otherStore)
        await host.source.refresh(client: next, session: host.session.revision)
        let switched = host.places(otherModel, otherStore, next)
        #expect(switched.first == b && !b.usable(in: switched))
        #expect(b.independent.usable(in: switched))
    }
}

extension LioJourneyPlansTests {
    // Retain the same candidate array across a session change, without waiting for a view update.
    @MainActor @Test func taxiReferencesAreTransientAndCannotOutliveTheHost() async throws {
        let host = TaxiHost(), store = host.store(host.owner), client = host.server.journeyClient(host.owner)
        let model = LioSavedPlansModel(store: store)
        host.server.script = [.json(try reply("丙"))]
        await host.source.refresh(client: client, session: host.session.revision)
        let candidates = LioTaxiTripPlaces.forTools(saved: model, store: store, source: host.source,
                                                    client: client, session: host.session, isCurrent: { host.current })
        let chosen = try #require(candidates.first)
        let encoder = JSONEncoder()
        encoder.outputFormatting = [.sortedKeys]
        let bytes = try encoder.encode(chosen)
        #expect(try encoder.encode(chosen.independent) == bytes)
        let history = try JSONDecoder().decode(LioTaxiPlace.self, from: bytes)
        #expect(history == chosen && history.tripReference == nil)
        #expect(chosen.usable(in: candidates))
        host.current = false
        let endpoints = LioTaxiEndpoints(pickup: nil, destination: chosen, candidates: candidates)
        #expect(endpoints.destination == nil && endpoints.driver(chosen) == nil)
    }
}

extension LioJourneyPlansTests {
    @MainActor @Test(arguments: [401, 403, 200])
    func recoveryBeforeRedrawNeverReplaysAnOldTaxiAction(_ status: Int) async throws {
        let host = TaxiHost(), store = host.store(host.owner), client = host.server.journeyClient(host.owner)
        let model = LioSavedPlansModel(store: store)
        let original = try reply("甲")
        host.server.script = [.json(original), .offline, status == 200 ? .json(Self.journeyJSON) : .status(status, "{}"),
                              .json(original)]
        func refresh() async { await host.source.refresh(client: client, session: host.session.revision) }
        await refresh()
        let before = host.places(model, store, client)
        let chosen = try #require(before.first), pickup = try #require(before.last).independent
        var requests = LioTaxiRequestState()
        requests.start(.handoff, route: .init(pickup: pickup, destination: chosen))
        let old = try #require(requests.current)
        await refresh()
        #expect(chosen.usable(in: before))
        await refresh()
        await refresh() // No read of the endpoints, no onChange and no retire() between publications.
        let after = host.places(model, store, client)
        let stale = LioTaxiEndpoints(pickup: pickup, destination: chosen, candidates: before)
        #expect(stale.driver(chosen) == nil && stale.route == nil)
        #expect(!requests.accepts(old, route: stale.route))
        #expect(!chosen.usable(in: after))
        let swapped = LioTaxiEndpoints(pickup: chosen, destination: pickup, candidates: before)
        #expect(swapped.pickup == nil && swapped.destination == pickup)
        let again = try #require(after.first)
        #expect(again == chosen && again.usable(in: after) && chosen.independent.usable(in: after))
        let renewed = LioTaxiEndpoints(pickup: pickup, destination: again, candidates: after)
        #expect(renewed.driver(chosen) == nil && renewed.driver(again) == again)
        #expect(!renewed.accepts(old, in: requests))
        requests.retire()
        requests.start(.handoff, route: try #require(renewed.route))
        let fresh = try #require(requests.current)
        #expect(renewed.accepts(fresh, in: requests) && !renewed.accepts(old, in: requests))
    }

    @MainActor @Test func sameVersionTakeoverOfALocalPointInvalidatesTheOriginalArray() async throws {
        let host = TaxiHost()
        defer { try? FileManager.default.removeItem(at: host.root) }
        let store = host.store(host.owner), client = host.server.journeyClient(host.owner)
        let original = try JourneyV1.snapshot(Data(reply("甲", trip: "trip-1").utf8))
        try store.save(try #require(LioJourneyPlans.plan(of: original)))
        let model = LioSavedPlansModel(store: store)
        host.server.script = [.json(Self.journeyJSON), .offline, .json(try reply("乙", trip: "trip-1"))]
        func refresh() async { await host.source.refresh(client: client, session: host.session.revision) }
        await refresh()
        let before = host.places(model, store, client)
        let chosen = try #require(before.first)
        await refresh()
        #expect(chosen.usable(in: before))
        await refresh()
        let new = try #require(host.places(model, store, client).first)
        #expect(chosen.id == new.id && chosen.addressZH != new.addressZH)
        #expect(!chosen.usable(in: before) && chosen.independent.usable(in: before))
    }
}

extension LioJourneyPlansTests {
    @MainActor @Test func aFreshVersionOrSessionCannotAuthorizeAnEarlierTaxiCallback() async throws {
        let host = TaxiHost()
        defer { try? FileManager.default.removeItem(at: host.root) }
        let store = host.store(host.owner), client = host.server.journeyClient(host.owner)
        try store.saveTemplate(LioRoadbookTemplates.all(.english)[0])
        let model = LioSavedPlansModel(store: store)
        let original = try reply("丙")
        var root = try #require(JSONSerialization.jsonObject(with: Data(original.utf8)) as? [String: Any])
        var trip = try #require(root["trip"] as? [String: Any])
        trip["version"] = 5 // Same place, content and trip ID.
        root["trip"] = trip
        let next = String(decoding: try canonical(root), as: UTF8.self)
        host.server.script = [.json(original), .json(original), .json(next), .offline]
        func refresh() async { await host.source.refresh(client: client, session: host.session.revision) }
        await refresh()
        let before = host.places(model, store, client)
        let selected = try #require(before.first), template = try #require(before.last)
        await refresh()
        #expect(selected.usable(in: before))
        await refresh()
        let after = host.places(model, store, client)
        let newer = try #require(after.first)
        #expect(selected == newer && !selected.usable(in: before))
        #expect(template.usable(in: after) && newer.usable(in: after))
        host.session = .init(revision: UUID(), available: true)
        await refresh()
        #expect(!newer.usable(in: after))
        #expect(!template.usable(in: before))
        #expect(template.independent.usable(in: before))
    }
}
