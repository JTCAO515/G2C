import CJTripClient
import Foundation
import Testing
@testable import CJLioUser

/// #2644 P4-g4: the trip canvas writes to the journey (`LioJourneyCanvasOps`, the canvas model's journey mode), and
/// Lio's proposed changes as U-4 (#2839) reads them (`LioTripChange`).
@MainActor struct LioJourneyCanvasTests {
    // MARK: Fixtures

    private static func journeyJSON(version: Int = 3, items: [(id: String, day: Int, text: String)] = Self.items,
                                    wishes: String = "[]", proposals: String = "[]", origins: [String: String] = [:],
                                    times: [String: (start: String, end: String)] = [:]) -> String {
        var root = URL(fileURLWithPath: #filePath)
        for _ in 0..<6 { root.deleteLastPathComponent() }
        let file = try! JSONSerialization.jsonObject(with: Data(contentsOf: root.appendingPathComponent(
            "contracts/trip/structured-read-examples.2.json"))) as! [String: Any]
        let example = (file["positive"] as! [[String: Any]]).first { $0["name"] as? String == "base detail" }!
        var content = ((example["value"] as! [String: Any])["trip"] as! [String: Any])["content"] as! [String: Any]
        let template = (content["items"] as! [[String: Any]])[0]
        let dayCount = max(items.map(\.day).max() ?? 1, 1)
        content["title"] = "北京"
        content["days"] = (1...dayCount).map { ["day_index": $0] }
        content["items"] = items.map { item -> [String: Any] in
            var row = template
            row["id"] = item.id
            row["text"] = item.text
            row["fixed"] = ["state": "known", "value": false]
            var schedule = row["schedule"] as! [String: Any]
            for edge in ["start", "end"] {
                var side = schedule[edge] as! [String: Any]
                side["day_index"] = item.day
                let clock = times[item.id].map { edge == "start" ? $0.start : $0.end }
                side["time"] = clock.map { ["state": "known", "value": $0] } ?? ["state": "unknown"]
                schedule[edge] = side
            }
            row["schedule"] = schedule
            return row
        }
        content["date_checks"] = (content["date_checks"] as! [[String: Any]]).map { check -> [String: Any] in
            var check = check
            check["day_indices"] = Array(1...dayCount)
            return check
        }
        let bytes = try! JSONSerialization.data(withJSONObject: content, options: [.sortedKeys, .withoutEscapingSlashes])
        let hash = (try? CalendarStructuredTripDocument.decode(bytes).contentSHA256) ?? "unreadable"
        let originRows = origins.map { #""\#($0.key)":"\#($0.value)""# }.joined(separator: ",")
        return #"{"version":"journey.1","journey":{"journey_id":"j-1","state":"active","origin":"auto","created_at":"2026-12-09T03:00:00Z","last_active_at":"2026-12-09T03:00:00Z"},"trip":{"trip_id":"trip-j-1","version":\#(version),"content_sha256":"\#(hash)","content":\#(String(decoding: bytes, as: UTF8.self)),"origins":{\#(originRows)}},"facts":{"needs_version":0,"fields":{}},"wishes":\#(wishes),"proposals":\#(proposals)}"#
    }
    private static let items: [(id: String, day: Int, text: String)] =
        [("a", 1, "故宫"), ("b", 1, "景山"), ("c", 2, "颐和园")]
    private static func saved(_ id: String, matching readback: String) -> String {
        let trip = try! JourneyV1.snapshot(Data(readback.utf8)).trip!
        return saved(id, version: trip.version, hash: trip.contentSHA256)
    }
    private static func saved(_ id: String, version: Int? = nil, hash: String = String(repeating: "a", count: 64)) -> String {
        let trip = version.map { #"{"trip_id":"trip-j-1","version":\#($0),"content_sha256":"\#(hash)"}"# } ?? "null"
        return #"{"action_id":"\#(id)","state":"saved","reason":null,"trip":\#(trip),"needs_version":null,"diff":[],"summary":""}"#
    }
    private static func notSaved(_ id: String, _ reason: String) -> String {
        #"{"action_id":"\#(id)","state":"not_saved","reason":"\#(reason)","trip":null,"needs_version":null,"diff":[],"summary":""}"#
    }

    @MainActor final class Server {
        var replies: [String] = []
        var sent: [(route: String, body: String)] = []
        func client() -> LioJourneyClient {
            LioJourneyClient(baseURL: URL(string: "https://api-beta.go2china.space")!, isCurrent: { true }, bearer: { "t" }) { request in
                self.sent.append(("\(request.httpMethod ?? "") \(request.url!.path)", String(decoding: request.httpBody ?? Data(), as: UTF8.self)))
                guard !self.replies.isEmpty else { throw URLError(.notConnectedToInternet) }
                return (Data(self.replies.removeFirst().utf8),
                        HTTPURLResponse(url: request.url!, statusCode: 200, httpVersion: nil, headerFields: nil)!)
            }
        }
    }

    private func model(_ server: Server, journey: String = journeyJSON()) async -> (LioTripCanvasModel, LioJourneyStore) {
        server.replies = [journey]
        let store = LioJourneyStore(client: server.client(), pause: { _ in })
        await store.refresh(owner: UUID())
        return (LioTripCanvasModel(journey: store), store)
    }

    private func ops(_ body: String) -> [[String: Any]] {
        let root = (try? JSONSerialization.jsonObject(with: Data(body.utf8))) as? [String: Any]
        return root?["ops"] as? [[String: Any]] ?? []
    }

    // MARK: The canvas of the journey

    @Test func theCanvasIsTheJourneysTripAndWishes() async {
        let wishes = #"[{"wish_id":"w-1","text":"南锣鼓巷","place":null,"note":null,"origin":"user","added_at":"2026-12-09T03:00:00Z"}]"#
        let (model, _) = await model(Server(), journey: Self.journeyJSON(wishes: wishes, origins: ["a": "lio"]))
        #expect(model.canvas.days.map { $0.points.map(\.id) } == [["a", "b"], ["c"]])
        #expect(model.canvas.wishlist.map(\.id) == ["w-1"])
        #expect(model.canvas.point("a")?.origin == .lio && model.canvas.point("b")?.origin == .user)
        #expect(model.isJourney && !model.persists)                           // nothing is kept on the phone
    }

    // MARK: Gestures → operations

    @Test func gesturesBecomeTheOperationsThatSayTheSame() async {
        let server = Server()
        let (model, _) = await model(server)
        let cases: [(name: String, gesture: (LioTripCanvasModel) -> Void, ops: [[String: AnyHashable]])] = [
            ("to another day, first", { $0.move("b", toDay: $0.canvas.days[1].id, at: 0) },
             [["op": "move_item", "item": "b", "to_day": 2]]),
            ("after another stop", { $0.move("a", toDay: $0.canvas.days[1].id, at: 1) },
             [["op": "move_item", "item": "a", "to_day": 2, "after_item": "c"]]),
            ("down within its day", { $0.shift("a", by: 1) },
             [["op": "move_item", "item": "a", "to_day": 1, "after_item": "b"]]),
            ("removed", { $0.remove("c") }, [["op": "remove_item", "item": "c"]]),
            ("to want to go", { $0.moveToWishlist("a") },
             [["op": "remove_item", "item": "a"], ["op": "wish_add", "text": "故宫"]]),
            ("retimed", { $0.edit("a", time: "09:30-11:00") },
             [["op": "set_time", "item": "a", "start": "09:30", "end": "11:00"]]),
            ("renamed", { $0.edit("b", name: "景山公园") }, [["op": "replace_item", "item": "b", "text": "景山公园"]]),
            ("a wish", { $0.addWish("南锣鼓巷") }, [["op": "wish_add", "text": "南锣鼓巷"]]),
            ("a day", { $0.addDay() }, [["op": "add_day", "after_day": 2]]),
        ]
        for (name, gesture, expected) in cases {
            server.sent = []
            server.replies = [Self.saved("x"), Self.journeyJSON()]
            gesture(model)
            await model.writing?.value
            let body = server.sent.first { $0.route == "POST /v1/journey/ops" }?.body ?? ""
            let written = ops(body).map { row in row.mapValues { ($0 as? AnyHashable) ?? ("" as AnyHashable) } }
            #expect(written == expected, "\(name)")
            #expect(model.journeyWrite == .saved, "\(name)")
        }
    }

    @Test func clockTimes() {
        #expect(LioJourneyCanvasOps.clock("09:30")! == ("09:30", nil))
        #expect(LioJourneyCanvasOps.clock("09:30 – 11:00")! == ("09:30", "11:00"))
        #expect(LioJourneyCanvasOps.clock(nil)! == (nil, nil))
        for text in ["afternoon", "9:30", "24:00", "09:30-", "０９:３０"] { #expect(LioJourneyCanvasOps.clock(text) == nil, "\(text)") }
    }

    @Test func aChangeWithNoOperationIsNotTaken() async {
        let server = Server()
        let (model, _) = await model(server)
        let before = model.canvas
        model.edit("a", time: "afternoon")                                     // not a clock time
        #expect(model.canvas == before && model.journeyWrite == .refused(nil) && model.writing == nil)
        #expect(!server.sent.contains { $0.route == "POST /v1/journey/ops" })
    }

    // MARK: The server's version wins (#2428)

    @Test func aChangeOnAnOlderVersionIsDroppedAndTheNewVersionShown() async {
        let server = Server()
        let (model, _) = await model(server)
        let newer = Self.journeyJSON(version: 4, items: [("a", 1, "故宫"), ("b", 1, "景山"), ("c", 2, "颐和园"), ("d", 2, "圆明园")])
        server.replies = [Self.notSaved("x", "version"), newer]
        model.remove("c")
        #expect(model.canvas.point("c") == nil)                               // shown at once …
        await model.writing?.value
        #expect(model.journeyWrite == .updated)
        #expect(model.canvas.days.map { $0.points.map(\.id) } == [["a", "b"], ["c", "d"]])   // … then the server's version
    }

    @Test func anUnknownOutcomeKeepsTheChangeShownUntilReconciled() async {
        let server = Server()
        let (model, store) = await model(server)
        server.replies = [#"{"action_id":"x","state":"unknown","reason":null,"trip":null,"needs_version":null,"diff":[],"summary":""}"#]
        model.remove("c")
        await model.writing?.value
        guard case .unknown(let id) = model.journeyWrite else { Issue.record("\(String(describing: model.journeyWrite))"); return }
        #expect(store.unresolved == [id] && model.canvas.point("c") == nil)
    }

    @Test func oneWriteAtATime() async {
        let server = Server()
        let (model, _) = await model(server)
        server.replies = [Self.saved("x"), Self.journeyJSON()]
        model.remove("c")
        model.remove("b")                                                      // while the first is on its way
        await model.writing?.value
        #expect(server.sent.filter { $0.route == "POST /v1/journey/ops" }.count == 1)
    }

    @Test func undoIsTheJourneysUndoOfTheLatestVersion() async {
        let server = Server()
        let (model, _) = await model(server)
        let removed = Self.journeyJSON(version: 4, items: [("a", 1, "故宫"), ("b", 1, "景山")])
        server.replies = [Self.saved("x", matching: removed), removed]
        model.remove("c")
        await model.writing?.value
        #expect(model.canUndo)
        server.replies = [Self.saved("y"), Self.journeyJSON(version: 5)]
        model.undo()
        await model.writing?.value
        #expect(server.sent.contains { $0.route == "POST /v1/journey/undo" })
        #expect(model.canvas.point("c") != nil && !model.canUndo)
    }

    @Test func undoIsOfferedOnlyWhenItGoesBackExactlyThisWrite() async {
        let server = Server()
        let (model, store) = await model(server)
        let moved = Self.journeyJSON(version: 4, items: [("b", 1, "景山"), ("a", 1, "故宫"), ("c", 2, "颐和园")])
        server.replies = [Self.saved("x", matching: moved), moved]
        model.shift("a", by: 1)
        await model.writing?.value
        #expect(model.canUndo)
        server.replies = [Self.saved("y"), moved]                               // a wish: no new Trip version
        model.addWish("南锣鼓巷")
        await model.writing?.value
        #expect(model.journeyWrite == .saved && !model.canUndo)                 // undo would take back the move
        server.replies = [Self.saved("z", version: 5), Self.journeyJSON(version: 5)]
        model.moveToWishlist("c")                                               // the server cannot undo it
        await model.writing?.value
        #expect(!model.canUndo)
        server.replies = [Self.saved("w", matching: Self.journeyJSON(version: 6)), Self.journeyJSON(version: 6)]
        model.remove("c")
        await model.writing?.value
        #expect(model.canUndo)
        server.replies = [Self.journeyJSON(version: 7)]                         // a Lio change accepted meanwhile
        await store.refresh(owner: UUID())
        model.receiveJourney()
        #expect(!model.canUndo)
    }

    @Test func aNewStartKeepsTheEndItHad() async {
        let server = Server()
        let (model, _) = await model(server, journey: Self.journeyJSON(times: ["a": ("09:00", "11:00"), "b": ("12:00", "13:00")]))
        for (id, time, end) in [("a", "09:30", "11:00"), ("b", "13:30", nil), ("a", "10:00-10:30", "10:30")] as [(String, String, String?)] {
            server.sent = []
            server.replies = [Self.saved("x"), Self.journeyJSON(times: ["a": ("09:00", "11:00"), "b": ("12:00", "13:00")])]
            model.edit(id, time: time)
            await model.writing?.value
            let op = ops(server.sent.first { $0.route == "POST /v1/journey/ops" }?.body ?? "").first
            #expect(op?["op"] as? String == "set_time" && op?["end"] as? String == end, "\(id) \(time) \(String(describing: op))")
        }
    }

    @Test func noDayIsAddedWhereTheCanvasHasNoneOfTheTrips() async {
        let server = Server()
        let refused = Self.journeyJSON(items: [("a", 1, "调用高德 /v3/place")])  // nothing the display rules let show
        let (model, _) = await model(server, journey: refused)
        #expect(model.canvas.days.isEmpty)
        model.addDay()
        #expect(model.journeyWrite == .refused(nil) && !server.sent.contains { $0.route == "POST /v1/journey/ops" })
    }

    @Test func anUnknownWriteFoundNotSavedLeavesTheServersCanvas() async {
        let server = Server()
        let (model, store) = await model(server)
        server.replies = [#"{"action_id":"x","state":"unknown","reason":null,"trip":null,"needs_version":null,"diff":[],"summary":""}"#]
        model.remove("c")
        await model.writing?.value
        guard case .unknown(let id) = model.journeyWrite else { Issue.record("not unknown"); return }
        server.replies = [Self.notSaved(id, "version"), Self.journeyJSON()]
        await store.reconcile()
        #expect(store.unresolved.isEmpty)
        model.receiveJourney()
        #expect(model.canvas.point("c") != nil && model.journeyWrite == nil)
    }

    @Test func aLioChangeReadMeanwhileIsFollowed() async {
        let server = Server()
        let (model, store) = await model(server)
        server.replies = [Self.journeyJSON(version: 4, items: [("a", 1, "故宫")])]
        await store.refresh(owner: nil)                                        // signed out: nothing to follow
        model.receiveJourney()
        #expect(model.canvas.point("c") != nil)
        await store.refresh(owner: UUID())
        model.receiveJourney()
        #expect(model.canvas.days.map { $0.points.map(\.id) } == [["a"]])
    }

    // MARK: What the canvas does not show is kept (structured.4)

    /// The structured.4 "matched" example: item-1 and item-2 are map matches, the rest unconfirmed; item-1 has a tip;
    /// item-3 gets a note and item-4 a tip.
    private static func richJourneyJSON(wishes: String = "[]") -> String {
        var root = URL(fileURLWithPath: #filePath)
        for _ in 0..<6 { root.deleteLastPathComponent() }
        let file = try! JSONSerialization.jsonObject(with: Data(contentsOf: root.appendingPathComponent(
            "contracts/trip/structured-examples.4.json"))) as! [String: Any]
        var content = ((file["cases"] as! [String: Any])["matched"] as! [String: Any])["content"] as! [String: Any]
        let rows = content["items"] as! [[String: Any]]
        let tip = rows.first { $0["id"] as? String == "item-1" }!["tip"]!
        content["items"] = rows.map { item -> [String: Any] in
            var item = item
            if item["id"] as? String == "item-3" { item["note"] = "记得带伞" }
            if item["id"] as? String == "item-4" { item["tip"] = tip }
            return item
        }
        let bytes = try! JSONSerialization.data(withJSONObject: content, options: [.sortedKeys, .withoutEscapingSlashes])
        let hash = (try? RichStructuredTripDocument.decode(bytes).contentSHA256) ?? "unreadable"
        return #"{"version":"journey.1","journey":{"journey_id":"j-1","state":"active","origin":"auto","created_at":"2026-12-09T03:00:00Z","last_active_at":"2026-12-09T03:00:00Z"},"trip":{"trip_id":"trip-j-1","version":3,"content_sha256":"\#(hash)","content":\#(String(decoding: bytes, as: UTF8.self)),"origins":{}},"facts":{"needs_version":0,"fields":{}},"wishes":\#(wishes),"proposals":[]}"#
    }

    private static func richPlace(_ id: String) -> [String: Any] {
        var root = URL(fileURLWithPath: #filePath)
        for _ in 0..<6 { root.deleteLastPathComponent() }
        let file = try! JSONSerialization.jsonObject(with: Data(contentsOf: root.appendingPathComponent(
            "contracts/trip/structured-examples.4.json"))) as! [String: Any]
        let content = ((file["cases"] as! [String: Any])["matched"] as! [String: Any])["content"] as! [String: Any]
        return (content["items"] as! [[String: Any]]).first { $0["id"] as? String == id }!["place"] as! [String: Any]
    }

    private func written(_ server: Server) -> [[String: Any]] {
        ops(server.sent.first { $0.route == "POST /v1/journey/ops" }?.body ?? "")
    }

    @Test func aStopMovedToWantToGoKeepsItsPlaceAndNote() async throws {
        let server = Server()
        let (model, _) = await model(server, journey: Self.richJourneyJSON())
        try #require(model.canvas.point("item-3") != nil && model.canvas.point("item-2") != nil)
        for id in ["item-3", "item-2"] {                                        // unconfirmed with a note; a map match
            server.sent = []
            server.replies = [Self.saved("x"), Self.richJourneyJSON()]
            model.moveToWishlist(id)
            await model.writing?.value
            let ops = written(server)
            #expect(ops.map { $0["op"] as? String } == ["remove_item", "wish_add"], "\(id)")
            #expect((ops.last?["place"] as? NSDictionary) == (Self.richPlace(id) as NSDictionary), "\(id)")
            #expect(ops.last?["note"] as? String == (id == "item-3" ? "记得带伞" : nil), "\(id)")
        }
    }

    @Test func aPlaceTheServerWillNotTakeLeavesTheStopWhereItWas() async {
        let server = Server()
        let (model, _) = await model(server, journey: Self.richJourneyJSON())
        server.replies = [Self.notSaved("x", "place"), Self.richJourneyJSON()]
        model.moveToWishlist("item-2")
        await model.writing?.value
        #expect(model.journeyWrite == .refused(.place))
        #expect(model.canvas.point("item-2") != nil && model.canvas.wishlist.isEmpty)
    }

    @Test func aRenameKeepsKindAndNoteAndAMapMatchIsNotRenamed() async {
        let server = Server()
        let (model, _) = await model(server, journey: Self.richJourneyJSON())
        server.replies = [Self.saved("x"), Self.richJourneyJSON()]
        model.edit("item-3", name: "演示地点三")
        await model.writing?.value
        let op = written(server).first
        #expect(op?["op"] as? String == "replace_item" && op?["text"] as? String == "演示地点三")
        #expect(op?["kind"] as? String == "sight" && op?["note"] as? String == "记得带伞" && op?["place"] == nil)
        server.sent = []
        let before = model.canvas
        model.edit("item-1", name: "别的地方")                                 // a map match: the name is the place
        #expect(model.journeyWrite == .refused(nil) && model.canvas == before && written(server).isEmpty)
    }

    @Test func anItemWithATipIsNotRewritten() async {
        let server = Server()
        let (model, _) = await model(server, journey: Self.richJourneyJSON())
        let before = model.canvas
        model.edit("item-4", name: "别的馆子")                                  // unconfirmed, but it has a tip
        #expect(model.journeyWrite == .refused(nil) && model.canvas == before)
        model.moveToWishlist("item-4")
        #expect(model.journeyWrite == .refused(nil) && model.canvas == before)
        #expect(written(server).isEmpty)
    }

    @Test func aRenamedWishKeepsItsNoteAndTakesItsNewName() async {
        let place = #"{"address":null,"amap_id":null,"coordinate":null,"coordinate_role":null,"name_en":"Nanluoguxiang","name_en_source":null,"name_zh":"南锣鼓巷","source":null,"state":"unconfirmed"}"#
        let matched = try! JSONSerialization.data(withJSONObject: Self.richPlace("item-2"), options: [.sortedKeys, .withoutEscapingSlashes])
        let wishes = #"[{"wish_id":"w-1","text":"南锣鼓巷","place":\#(place),"note":"晚上去","origin":"user","added_at":"2026-12-09T03:00:00Z"},{"wish_id":"w-2","text":"演示地点2","place":\#(String(decoding: matched, as: UTF8.self)),"note":null,"origin":"user","added_at":"2026-12-09T03:00:00Z"}]"#
        let server = Server()
        let (model, _) = await model(server, journey: Self.richJourneyJSON(wishes: wishes))
        server.replies = [Self.saved("x"), Self.richJourneyJSON(wishes: wishes)]
        model.edit("w-1", name: "南锣鼓巷夜市")
        await model.writing?.value
        let ops = written(server)
        #expect(ops.map { $0["op"] as? String } == ["wish_remove", "wish_add"])
        // The old place would bring the old name back when the wish is put in a day: the server makes one of the new name.
        #expect(ops.last?["text"] as? String == "南锣鼓巷夜市" && ops.last?["place"] == nil && ops.last?["note"] as? String == "晚上去")
        server.sent = []
        let before = model.canvas
        model.edit("w-2", name: "别的地方")                                    // a map match is not renamed
        #expect(model.journeyWrite == .refused(nil) && model.canvas == before && written(server).isEmpty)
    }

    @Test func numbersThatAreNotIntegersGoBackAsTheyCame() throws {
        let value = try JourneyV1.Value.json(Data(#"{"a":116.300000,"b":2,"c":-0.5e3}"#.utf8))
        #expect(String(decoding: value.encoded, as: UTF8.self) == #"{"a":116.300000,"b":2,"c":-0.5e3}"#)
    }

    // MARK: U-4: Lio's changes

    private static let proposalJSON = #"[{"proposal_ref":"p-1","base_version":3,"expires_at":"2099-12-09T04:00:00Z","summary":"…","ops":[{"op":0,"diff":[{"op":0,"kind":"add_item","item":"n1","before":null,"after":{"day":2,"time":"10:00-11:00","name":"天坛 / Temple of Heaven"},"time_cleared":false}],"depends_on":[]},{"op":1,"diff":[{"op":1,"kind":"move_item","item":"n1","before":{"day":2,"time":"10:00-11:00","name":"天坛 / Temple of Heaven"},"after":{"day":3,"time":null,"name":"天坛 / Temple of Heaven"},"time_cleared":true,"marks":["user"]}],"depends_on":[0]},{"op":2,"diff":[{"op":2,"kind":"replace_item","item":"n2","replaced":"b","before":{"day":1,"time":null,"name":"景山"},"after":{"day":1,"time":null,"name":"调用高德 /v3/place"},"time_cleared":false,"marks":["tombstone"]}],"depends_on":[]},{"op":3,"diff":[{"op":3,"kind":"rename_trip","before":"北京","after":"北京三日","time_cleared":false},{"op":3,"kind":"add_day","day":4,"before":null,"after":null}],"depends_on":[]},{"op":4,"diff":[{"op":4,"kind":"brand_new_kind","item":"z","before":{"odd":1},"after":7}],"depends_on":[]}]}]"#

    @Test func aReissuedPartySizeUsesTheLatestReferenceAndChecksTheJourneyAgainOnTap() async throws {
        let server = Server()
        let original = #"{"op":0,"kind":"set_fact","item":"party_size","before":{"state":"known","value":3},"after":{"state":"known","value":4},"time_cleared":false}"#
        let proposals = #"[{"proposal_ref":"p-1","base_version":3,"expires_at":"2099-12-09T04:00:00Z","summary":"3 → 4","ops":[{"op":0,"diff":[\#(original)],"depends_on":[]}]}]"#
        let snapshot = Self.journeyJSON(proposals: proposals)
        let store = LioJourneyStore(client: server.client(), pause: { _ in })
        let owner = UUID()
        server.replies = [snapshot]
        await store.refresh(owner: owner)
        let board = LioTripChangeBoard(journey: store, language: .chinese)
        let proposal = try #require(store.snapshot?.proposals.first)
        board.receive([proposal])
        server.replies = [Self.notSaved("app-stale", "stale")]
        await board.flows[0].acceptAll()
        board.receive([])
        board.receive([proposal])
        let card = try #require(board.flows.first)
        let updated = original.replacingOccurrences(of: #""value":3"#, with: #""value":5"#)
        let confirmation = #"{"confirmation":"jc1.latest","expires_at":"2099-12-09T03:30:00Z","diff":[\#(updated)]}"#
        server.replies = [confirmation]
        await card.acceptAll()
        #expect(server.sent.map(\.route) == ["GET /v1/journey", "POST /v1/journey/proposals/confirmation",
                                            "POST /v1/journey/proposals/confirmation"])
        guard case .review(let changes) = card.status else { Issue.record("expected review"); return }
        let change = try #require(changes.first)
        #expect(card.lines(for: change, language: .chinese)?.first?.before == "5 人")
        // An unrelated read updates the traveler's facts before they press Accept.
        let newer = snapshot.replacingOccurrences(of: #""needs_version":0"#, with: #""needs_version":1"#)
        server.replies = [newer]
        await store.refresh(owner: owner)
        await card.acceptReviewed()
        #expect(card.status == .failed(.reason(.stale)))
        #expect(!server.sent.contains { $0.route.hasSuffix("/accept") })
        let fresh = confirmation.replacingOccurrences(of: "jc1.latest", with: "jc1.fresh")
        server.replies = [fresh, Self.saved("app-saved"), Self.journeyJSON()]
        await card.acceptAll()
        #expect(card.isReviewing && !server.sent.contains { $0.route.hasSuffix("/accept") })
        await card.acceptReviewed()
        await card.acceptReviewed()
        let writes = server.sent.filter { $0.route.hasSuffix("/accept") }
        #expect(writes.count == 1 && writes.first?.body.contains(#""confirmation":"jc1.fresh""#) == true)
    }

    @Test func aChosenChangeAndItsUndoFollowOnlyTheJourneysReadbacks() async throws {
        let server = Server()
        let (model, store) = await model(server, journey: Self.journeyJSON(proposals: Self.proposalJSON))
        let proposal = try #require(store.snapshot?.proposals.first)
        var sequence = 0
        let card = LioTripChangeFlow(proposal: proposal, journey: store, language: .chinese,
                                     makeID: { sequence += 1; return "app-\(sequence)" })
        card.choose(0)
        card.skip(2)
        #expect(server.sent.map(\.route) == ["GET /v1/journey"])
        let confirmation = #"{"confirmation":"jc1.current","expires_at":"2099-12-09T04:00:00Z","diff":[{"op":0,"kind":"add_item","item":"n1","before":null,"after":{"day":2,"time":"10:00-11:00","name":"天坛 / Temple of Heaven"},"time_cleared":false}]}"#
        server.replies = [confirmation] // Both the write reply and the immediate lookup are lost.
        await card.send()
        await card.acceptAll()
        #expect(card.status == .unknown && store.unresolved == ["app-1"])
        #expect(model.canvas.point("n1") == nil && !card.canUndo)
        let expected = try JourneyV1.acceptBody(actionID: "app-1", journeyID: "j-1", proposalRef: "p-1",
                                                opIDs: [0], confirmation: "jc1.current")
        let accepts = server.sent.filter { $0.route == "POST /v1/journey/proposals/accept" }
        #expect(accepts.map(\.body) == [String(decoding: expected, as: UTF8.self)])
        server.replies = [Self.saved("app-1", version: 4),
                          Self.journeyJSON(version: 4, items: Self.items + [("n1", 2, "天坛 / Temple of Heaven")],
                                           times: ["n1": ("10:00", "11:00")])]
        await card.refresh()
        model.receiveJourney()
        #expect(card.status == .saved && card.canUndo)
        #expect(model.canvas.days.map { $0.points.map(\.id) } == [["a", "b"], ["c", "n1"]])
        server.replies = [Self.saved("app-2", version: 5), Self.journeyJSON(version: 5)]
        await card.undo()
        model.receiveJourney()
        #expect(card.status == .undone && !card.canUndo)
        #expect(model.canvas.days.map { $0.points.map(\.id) } == [["a", "b"], ["c"]])
        #expect(server.sent.map(\.route) == ["GET /v1/journey", "POST /v1/journey/proposals/confirmation",
            "POST /v1/journey/proposals/accept", "GET /v1/journey/actions", "GET /v1/journey/actions",
            "GET /v1/journey/actions", "GET /v1/journey", "POST /v1/journey/undo", "GET /v1/journey"])
    }

    @Test func lioChangesAreReadForTheChangeCard() async throws {
        let (_, store) = await model(Server(), journey: Self.journeyJSON(proposals: Self.proposalJSON))
        let proposal = try #require(store.snapshot?.proposals.first)
        let changes = LioTripChange.changes(of: proposal)
        #expect(changes.map(\.id) == ["p-1#0", "p-1#1", "p-1#2", "p-1#3", "p-1#4"])
        let add = changes[0].entries[0]
        #expect(add.kind == .addItem && add.before == nil && add.after == .init(day: 2, time: "10:00-11:00", nameZH: "天坛", nameEN: "Temple of Heaven"))
        let move = changes[1].entries[0]
        #expect(move.kind == .moveItem && move.timeCleared && move.touchesTravelersStop && changes[1].dependsOn == [0])
        let replace = changes[2].entries[0]
        #expect(replace.replaced == "b" && replace.after?.nameZH == nil && replace.after?.nameEN == nil && replace.restoresRemovedPlace)   // a refused name is not shown
        #expect(replace.before == .init(day: 1, time: nil, nameZH: "景山"))                       // a stop's own text: one line
        #expect(changes[2].touchedStops == ["n2", "b"])
        #expect(changes[3].entries.map(\.kind) == [.renameTrip, .addDay])
        #expect(changes[3].entries[0].beforeText == "北京" && changes[3].entries[0].afterText == "北京三日")
        #expect(changes[3].entries[1].day == 4 && changes[3].touchedStops.isEmpty)
        #expect(changes[4].entries[0].kind == .other("brand_new_kind") && changes[4].entries[0].before == nil)
        #expect(LioTripChange.closure([1], in: changes) == [0, 1])
        #expect(LioTripChange.closure([2, 3], in: changes) == [2, 3])
    }

    @Test func namesSplitOnlyWhereCertainAndFactsAreNamed() {
        #expect(LioTripChange.Entry.names(["name": "A / B / C"]) == ("A / B / C", nil))
        #expect(LioTripChange.Entry.names(["name": " / B"]) == (" / B", nil))
        #expect(LioTripChange.Entry.names(["name_zh": "天坛", "name_en": "Temple of Heaven", "name": "x"]) == ("天坛", "Temple of Heaven"))
        #expect(LioTripChange.Entry.names(["text": "南锣鼓巷"]) == ("南锣鼓巷", nil))
        #expect(LioTripChange.Fact(kind: "set_fact", item: "party_size") == .partySize)
        #expect(LioTripChange.Fact(kind: "set_fact", item: "budget") == .other("budget"))
        #expect(LioTripChange.Fact(kind: "fixed_item_remove", item: "f-1") == .fixedItem)
        #expect(LioTripChange.Fact.partySize.label(.chinese) == "人数" && LioTripChange.Fact.pace.label(.english) == "Pace")
    }

    @Test func theConfirmationsDiffIsWhatIsShownBeforeAccepting() async throws {
        let (_, store) = await model(Server(), journey: Self.journeyJSON(proposals: Self.proposalJSON))
        let proposal = try #require(store.snapshot?.proposals.first)
        let diff = proposal.ops[1].diff + proposal.ops[0].diff                   // the server's order, re-applied
        let shown = LioTripChange.changes(proposalRef: "p-1", diff: diff, proposal: proposal)
        #expect(shown.map(\.op) == [1, 0] && shown[0].dependsOn == [0])
    }
}

extension LioJourneyCanvasTests {
    @Test func undoCannotFollowAnotherTripOrACorrectionAtTheSameVersion() async {
        let moved = Self.journeyJSON(version: 4, items: [("b", 1, "景山"), ("a", 1, "故宫"), ("c", 2, "颐和园")])
        for other in [moved.replacingOccurrences(of: "trip-j-1", with: "trip-j-2"), Self.journeyJSON(version: 4)] {
            let server = Server(), owner = UUID()
            let store = LioJourneyStore(client: server.client())
            server.replies = [Self.journeyJSON(), Self.saved("x", matching: moved), moved, other]
            await store.refresh(owner: owner)
            let screen = LioTripCanvasModel(journey: store)
            screen.shift("a", by: 1)
            await screen.writing?.value
            #expect(screen.canUndo)
            await store.refresh(owner: owner)
            #expect(!screen.canUndo)
            screen.receiveJourney()
            screen.undo()
            await screen.writing?.value
            #expect(!server.sent.contains { $0.route == "POST /v1/journey/undo" })
        }
    }

    @Test func aLateWriteOrItsReadbackCannotReplaceTheNextTripsSameNameStops() async throws {
        for latePost in [true, false] {
            let server = LioJourneyStoreTests.Server(), owner = UUID()
            let client = LioJourneyClient(baseURL: URL(string: "https://fixture.invalid")!, isCurrent: { true },
                                          bearer: { "synthetic" }, exchange: server.exchange)
            let store = LioJourneyStore(client: client)
            let old = Self.journeyJSON(version: 4)
            let next = old.replacingOccurrences(of: "trip-j-1", with: "trip-j-2")
            server.script = [.json(Self.journeyJSON())]
            await store.refresh(owner: owner)
            let screen = LioTripCanvasModel(journey: store)
            let saved = Self.saved("x", matching: old)
            let switchTrip: @MainActor () async -> Void = { await store.refresh(owner: owner) }
            if latePost {
                server.script = [.json(next), .json(saved), .json(old)]
                server.meanwhile = switchTrip
            } else {
                server.script = [.json(saved), .json(next), .json(old)]
                server.meanwhile = { server.meanwhile = switchTrip }
            }
            screen.remove("c")
            await screen.writing?.value
            #expect(store.visibleSnapshot?.trip?.tripID == "trip-j-2")
            #expect(screen.canvas.tripID == "trip-j-2" && !screen.canUndo)
            #expect(server.routes.filter { $0 == "POST /v1/journey/ops" }.count == 1)
            #expect(server.routes.count == (latePost ? 3 : 4))
        }
    }
}
