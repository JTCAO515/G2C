@testable import CJMessageHTTP
import CJTripClient
import Foundation
import PDFKit
import Testing
@testable import CJLioUser

/// #1723: the undated chat card from #1721 (including its empty third day), with synthetic checked places.
/// Only the detail response supplies addresses, GCJ-02 coordinates and kinds. No map or taxi service is called.
@MainActor struct LioBeijingChatTripTests {
    private typealias JSON = [String: Any]
    private let trace = "00000000-0000-4000-8000-000000000001"
    private let stops: [(day: Int, id: String, zh: String, en: String, start: String, end: String)] = [
        (1, "d1a", "天安门广场", "Tiananmen Square", "08:30", "09:30"),
        (1, "d1b", "故宫博物院", "Palace Museum", "10:00", "13:00"),
        (1, "d1c", "景山公园", "Jingshan Park", "15:00", "16:30"),
        (2, "d2a", "慕田峪长城", "Mutianyu Great Wall", "09:00", "14:00")
    ]

    private func example(_ path: String) throws -> JSON {
        var root = URL(fileURLWithPath: #filePath)
        for _ in 0..<6 { root.deleteLastPathComponent() }
        let data = try Data(contentsOf: root.appendingPathComponent("contracts/" + path))
        return try #require(JSONSerialization.jsonObject(with: data) as? JSON)
    }

    private func bytes(_ value: JSON) throws -> Data {
        try JSONSerialization.data(withJSONObject: value, options: [.sortedKeys, .withoutEscapingSlashes])
    }

    private func fixture() throws -> (LioExplorationWire.Trip, Data) {
        let (page, response) = try beijingPage()
        let wire = try LioExplorationWire.decodePage(bytes(page))
        return (try #require(wire.messages.first?.trip), response)
    }

    private func beijingPage() throws -> (JSON, Data) {
        let examples = try example("message/lio-exploration-examples.4.json")
        var page = try #require(examples["structured4_undated"] as? JSON)
        var messages = try #require(page["messages"] as? [JSON])
        var card = try #require(messages[0]["trip"] as? JSON)
        card["title"] = "北京三日行"
        card["trip_id"] = "synthetic-plan-trip"
        card["trip_version"] = 1
        card["days"] = (1...3).map { day -> JSON in
            let items = stops.filter { $0.day == day }.map { stop -> JSON in
                ["item_id": stop.id, "label": stop.zh, "start_time": stop.start, "end_time": stop.end, "fixed": false]
            }
            return ["day_index": day, "items": items]
        }

        let trip = try example("trip/structured-examples.4.json")
        let cases = try #require(trip["cases"] as? [String: JSON])
        var content = try #require(cases["matched"]?["content"] as? JSON)
        content["title"] = card["title"]
        content["date_checks"] = card["date_checks"]
        content["days"] = (1...3).map { ["day_index": $0, "theme": "北京", "area": "北京"] as JSON }
        let original = try #require((content["items"] as? [JSON])?.first)
        content["items"] = try stops.enumerated().map { index, stop -> JSON in
            var item = original
            item["id"] = stop.id
            item["text"] = stop.zh
            var schedule = try #require(item["schedule"] as? [String: JSON])
            for (key, time) in [("start", stop.start), ("end", stop.end)] {
                schedule[key]?["day_index"] = stop.day
                schedule[key]?["time"] = ["state": "known", "value": time]
            }
            item["schedule"] = schedule
            var place = try #require(item["place"] as? JSON)
            place["amap_id"] = "synthetic-" + stop.id
            place["name_zh"] = stop.zh
            place["name_en"] = stop.en
            place["address"] = "合成地址 " + stop.id
            let lat = "39.90\(index)", lng = "116.30\(index)"
            place["coordinate"] = ["raw": "\(lng),\(lat)", "longitude": lng, "latitude": lat, "crs": "GCJ-02"]
            item["place"] = place
            return item
        }
        let leg = try #require((content["legs"] as? [JSON])?.first)
        content["legs"] = (0..<2).map { index -> JSON in
            var row = leg
            row["from_item_id"] = stops[index].id
            row["to_item_id"] = stops[index + 1].id
            return row
        }
        let hash = try RichStructuredTripDocument.decode(bytes(content)).contentSHA256
        card["content_sha256"] = hash
        messages[0]["trip"] = card
        page["messages"] = messages
        let record: JSON = ["trip_id": "synthetic-plan-trip", "version": 1, "content_sha256": hash, "content": content]
        let response = try bytes(["version": "TRIP-structured-read.3", "request_id": trace, "trip": record])
        return (page, response)
    }

    @Test(arguments: [true, false])
    func savedChatTripAfterReopening(placesEnabled: Bool) async throws {
        let (wire, response) = try fixture()
        let card = LioPlanSummary(wire)
        let reference = try #require(LioChatTripReference(wire))
        let directory = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString)
        defer { try? FileManager.default.removeItem(at: directory) }
        let store = LioSavedPlans(directory: directory, isCurrent: { true })
        let places = LioChatTripPlaces(enabled: placesEnabled) { [trace] id in
            #expect(placesEnabled && id == "synthetic-plan-trip")
            return .init(status: 200, requestID: trace, bytes: response)
        }
        let outcome = await LioSavedPlansModel(store: store).save(card, reference: reference, places: places)
        #expect(outcome == (placesEnabled ? .confirmed : .notRead))

        let local = LioSavedPlansModel(store: store).plans
        let saved = try #require(local.first)
        #expect(local.count == 1 && saved.source == .chat && saved.tripID == card.tripID && saved.tripVersion == 1)
        let plans = LioServerTripPlans.merged(local: local, server: [card], recent: [card.tripID])
        let home = LioTripChecklist(.init(now: Date(), plans: plans))
        #expect(plans == [saved] && home.plan == saved)
        #expect(home.schedule.map(\.number) == [1, 2] && home.moreDays == 1)
        #expect(home.schedule.flatMap(\.stops).map(\.name) == stops.map(\.zh))
        #expect(home.schedule.flatMap(\.stops).map(\.time) == stops.map(\.start))
        let book = LioRoadbook(savedPlan: saved)
        #expect(book.itinerary == saved.itinerary)
        #expect(book.itinerary.days.map { $0.stops.map(\.id) } == [["d1a", "d1b", "d1c"], ["d2a"], []])
        let destinations = LioTaxiTripPlaces.confirmed(in: local)
        let ordered = saved.itinerary.days.flatMap(\.stops)
        guard placesEnabled else {
            #expect(saved == card && destinations.isEmpty)
            for stop in ordered {
                #expect(LioPlaceActions(stop: stop, available: { $0 == .taxi }).taxi == nil)
                #expect(LioRoadbook.taxiDestination(stop.place) == nil)
            }
            return
        }
        let pdf = try #require(PDFDocument(data: LioRoadbookPDF.data(for: book, language: .chinese))?.string)
        #expect(pdf.contains("故宫博物院") && pdf.contains("慕田峪长城"))
        #expect(home.schedule.flatMap(\.stops).map { $0.name(.english) } == stops.map(\.en))
        try #require(destinations.count == stops.count && ordered.count == stops.count)
        for (index, stop) in ordered.enumerated() {
            let expected = stops[index]
            let point = try #require(stop.place.mapPoint)
            #expect(stop.kind == .sight && stop.place.driverAddress == "合成地址 " + expected.id)
            #expect(abs(point.latitude - (39.90 + Double(index) / 1000)) < 1e-9)
            #expect(abs(point.longitude - (116.30 + Double(index) / 1000)) < 1e-9)
            let route = try #require(LioPlaceActions(stop: stop, available: { $0 == .taxi }).taxi)
            let taxi = try #require(LioTaxiPlace(route: route))
            #expect(taxi.nameZH == expected.zh && taxi.addressZH == stop.place.driverAddress)
            #expect(taxi.coordinate == .init(latitude: point.latitude, longitude: point.longitude, referenceSystem: .gcj02))
            #expect(taxi == destinations[index] && taxi == LioRoadbook.taxiDestination(stop.place))
            #expect(LioPlaceActions(stop: stop, available: { _ in false }).taxi == nil)
        }
    }
}

extension LioBeijingChatTripTests {
    private typealias Page = LioTripHistoryWire.SnapshotPage
    private var cid: String { "lio-dialogue-aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa" }
    private var live: LioSessionAvailability { .init(revision: UUID(), available: true) }

    private func history(_ card: JSON?, in conversation: String) throws -> Page {
        let payload: JSON = ["version": "LIO-trip-history.4", "conversation_id": conversation,
                             "current": card.map { $0 as Any } ?? NSNull(), "history": [Any](),
                             "next_before": NSNull(), "undo_target": NSNull()]
        return try LioTripHistoryWire.decodeV4(bytes(payload), conversationID: conversation)
    }

    private func current(version: Int = 1, twin: Bool = false,
                         edit: ((inout JSON) -> Void)? = nil) throws -> (Page, Data) {
        let (page, detail) = try beijingPage()
        let messages = try #require(page["messages"] as? [JSON])
        var card = try #require(messages[0]["trip"] as? JSON)
        var envelope = try #require(JSONSerialization.jsonObject(with: detail) as? JSON)
        var record = try #require(envelope["trip"] as? JSON)
        var content = try #require(record["content"] as? JSON)
        if twin || edit != nil {
            var items = try #require(content["items"] as? [JSON])
            var first = try #require(items[0]["place"] as? JSON)
            if twin {
                first["name_zh"] = stops[1].zh
                first["name_en"] = stops[1].en
                first["address"] = "另一处入口"
            }
            edit?(&first)
            items[0]["place"] = first
            content["items"] = items
        }
        let hash = try RichStructuredTripDocument.decode(bytes(content)).contentSHA256
        card["trip_version"] = version
        card["content_sha256"] = hash
        record["version"] = version
        record["content_sha256"] = hash
        record["content"] = content
        envelope["trip"] = record
        return (try history(card, in: cid), try bytes(envelope))
    }

    private func reader(_ data: Data) -> LioChatTripPlaces {
        LioChatTripPlaces(enabled: true) { [trace] _ in .init(status: 200, requestID: trace, bytes: data) }
    }

    @Test func selectedTripFeedsTheListRoadbookAndTaxiWithoutSaving() async throws {
        let server = LioServerTripPlans(placesEnabled: true)
        let session = live, (page, detail) = try current()
        await server.refreshSelected(session: session, conversationID: cid, places: reader(detail),
                                     isCurrent: { true }) { requested in
            #expect(requested == cid)
            return page
        }
        let plans = server.displayPlans(local: [], recent: [], session: session.revision, conversationID: cid)
        let taxi = LioTaxiTripPlaces.confirmed(in: plans)
        let plan = try #require(LioTripChecklist(.init(now: Date(), plans: plans)).plan)
        #expect(server.selectedRead(session: session.revision, conversationID: cid) == .current(plan))
        let book = LioRoadbook(savedPlan: plan)
        #expect(book.itinerary.days.count == 3 && book.itinerary.days[2].stops.isEmpty)
        #expect(book.itinerary.days[0].legs.count == 2)
        #expect(taxi.count == 4 && taxi.map(\.nameZH) == stops.map(\.zh))
        for (stop, destination) in zip(book.itinerary.days.flatMap(\.stops), taxi) {
            #expect(stop.kind == .sight && destination.addressZH == "合成地址 " + stop.id)
            #expect(destination == LioRoadbook.taxiDestination(stop.place))
            #expect(destination.coordinate.referenceSystem == .gcj02)
        }
        #expect(server.plans.isEmpty)
    }

    @Test func sameIDDoesNotOverwriteOfflineDataOrAnotherSelectedPlan() async throws {
        let server = LioServerTripPlans(placesEnabled: true)
        let session = live, (page, detail) = try current(), (corrected, updated) = try current(twin: true)
        let folder = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString)
        defer { try? FileManager.default.removeItem(at: folder) }
        let disk = LioSavedPlans(directory: folder, isCurrent: { true })
        let a = try #require(page.current)
        let ref = try #require(LioChatTripReference(a))
        let fetched = try await reader(detail).selectedPlan(ref)
        let local = try #require(fetched)
        try disk.save(local)
        let template = try disk.saveTemplate(LioRoadbookTemplates.shanghai(.chinese))
        let file = folder.appendingPathComponent(LioSavedPlans.fileName)
        let before = try Data(contentsOf: file)
        await server.refreshSelected(session: session, conversationID: cid, places: reader(updated),
                                     isCurrent: { true }) { _ in corrected }
        let list = server.displayPlans(local: try disk.load(), recent: [], session: session.revision, conversationID: cid)
        #expect(list.map(\.tripID) == [template.tripID, local.tripID])
        let chosen = LioTripProfile(arrival: LioTripDay("2026-12-08"), stayDays: 2, cityID: "shanghai",
                                    planID: template.tripID, startedAt: Date())
        #expect(LioTripChecklist(.init(now: Date(), profile: chosen, plans: list)).plan == template)
        let remote = try #require(list.last)
        let rows = LioTaxiTripPlaces.confirmed(in: [remote])
        try #require(rows.count == 4)
        #expect(rows[0].nameZH == rows[1].nameZH && rows[0].coordinate != rows[1].coordinate)
        #expect(rows[0].addressZH == "另一处入口" && rows[1].addressZH == "合成地址 d1b")
        #expect(try Data(contentsOf: file) == before)
        #expect(try disk.load() == [template, local])
    }
}

extension LioBeijingChatTripTests {
    @Test func missingSelectionAndDisabledOrSuspendedReadsMakeNoRequests() async throws {
        let (page, _) = try current()
        let session = live
        let suspended = LioSessionAvailability(revision: session.revision, available: false)
        let disabled = LioServerTripPlans(placesEnabled: false)
        let server = LioServerTripPlans(placesEnabled: true)
        let cases: [(LioServerTripPlans, LioSessionAvailability?, String?, Bool)] = [
            (server, session, nil, true), (server, session, "", true), (server, nil, cid, true),
            (server, suspended, cid, true), (server, session, cid, false), (disabled, session, cid, true)
        ]
        for (model, binding, id, enabled) in cases {
            let places = LioChatTripPlaces(enabled: enabled) { _ in
                Issue.record("Unexpected detail request")
                throw CancellationError()
            }
            await model.refreshSelected(session: binding, conversationID: id, places: places, isCurrent: { true }) { _ in
                Issue.record("Unexpected history request")
                return page
            }
            #expect(model.selectedRead(session: session.revision, conversationID: cid) == .none)
        }
    }

    @Test func onlyTheExactCurrentRichVersionCanSupplyPlaces() async throws {
        let session = live
        let (page, data) = try current(), (newer, later) = try current(version: 2)
        let (_, changed) = try current(twin: true)
        var envelope = try #require(JSONSerialization.jsonObject(with: data) as? JSON)
        var record = try #require(envelope["trip"] as? JSON)
        record["trip_id"] = "another-trip"
        envelope["trip"] = record
        let wrongID = try bytes(envelope)
        record["trip_id"] = "synthetic-plan-trip"
        record["content_sha256"] = String(repeating: "a", count: 64)
        envelope["trip"] = record
        let broken = try bytes(envelope)
        for (head, detail) in [(page, later), (newer, data), (page, changed), (page, wrongID), (page, broken)] {
            let server = LioServerTripPlans(placesEnabled: true)
            await server.refreshSelected(session: session, conversationID: cid, places: reader(detail),
                                         isCurrent: { true }) { _ in head }
            #expect(server.selectedRead(session: session.revision, conversationID: cid) == .failed)
            #expect(server.displayPlans(local: [], recent: [], session: session.revision, conversationID: cid).isEmpty)
            #expect(server.missingDetails(for: session.revision).isEmpty)
        }
        // Even a matching newer document cannot be used by the wrong conversation.
        let server = LioServerTripPlans(placesEnabled: true)
        let other = "lio-dialogue-bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb"
        await server.refreshSelected(session: session, conversationID: other, places: reader(later),
                                     isCurrent: { true }) { _ in newer }
        #expect(server.selectedRead(session: session.revision, conversationID: other) == .failed)
    }

    @Test func explicitWithdrawalSurvivesFailureAndRollbackUntilReverified() async throws {
        let session = live, server = LioServerTripPlans(placesEnabled: true)
        let (head, detail) = try current(version: 2), (old, older) = try current()
        let empty = try history(nil, in: cid)
        let absent = try bytes(["version": "TRIP-structured-read.3", "request_id": trace, "trip": NSNull()] as JSON)
        let offline = LioChatTripPlaces(enabled: true) { _ in throw URLError(.notConnectedToInternet) }
        func state() -> LioServerTripPlans.SelectedRead {
            server.selectedRead(session: session.revision, conversationID: cid)
        }
        func read(_ page: Page, _ places: LioChatTripPlaces) async {
            await server.refreshSelected(session: session, conversationID: cid, places: places, isCurrent: { true }) { _ in page }
        }
        await read(empty, reader(detail))
        #expect(state() == .none)
        await read(head, offline)
        #expect(state() == .failed && server.missingDetails(for: session.revision).isEmpty)
        await read(head, reader(detail))
        guard case .current(let saved) = state() else { Issue.record("No current trip"); return }
        let template = LioPlanSummary(template: LioRoadbookTemplates.beijing(.english))
        await read(head, reader(absent))
        #expect(state() == .withdrawn)
        await read(head, offline)
        #expect(state() == .failed)
        await read(old, reader(older))
        #expect(state() == .failed)
        #expect(server.missingDetails(for: session.revision) == [saved.tripID])
        let list = server.displayPlans(local: [template, saved], recent: [], session: session.revision, conversationID: cid)
        #expect(list == [template])
        await read(head, reader(detail))
        #expect(state() == .current(saved) && server.missingDetails(for: session.revision).isEmpty)
    }

    @Test(arguments: [false, true])
    func lateDetailCannotReplaceANewerReadOrCrossSessions(switchAccount: Bool) async throws {
        let server = LioServerTripPlans(placesEnabled: true)
        let first = live, second = switchAccount ? live : first
        let (page, detail) = try current(), (newPage, changed) = try current(twin: true)
        let replacement = reader(changed)
        let delayed = LioChatTripPlaces(enabled: true) { [cid, trace] _ in
            await server.refreshSelected(session: second, conversationID: cid, places: replacement,
                                         isCurrent: { true }) { _ in newPage }
            return .init(status: 200, requestID: trace, bytes: detail)
        }
        await server.refreshSelected(session: first, conversationID: cid, places: delayed,
                                     isCurrent: { true }) { _ in page }
        if switchAccount {
            #expect(server.selectedRead(session: first.revision, conversationID: cid) == .none)
            #expect(server.displayPlans(local: [], recent: [], session: first.revision, conversationID: cid).isEmpty)
        }
        let list = server.displayPlans(local: [], recent: [], session: second.revision, conversationID: cid)
        #expect(LioTaxiTripPlaces.confirmed(in: list).first?.addressZH == "另一处入口")
        #expect(server.selectedRead(session: second.revision, conversationID: nil) == .none)
    }

    @Test func aStaleHistoryDoesNotEvenStartTheDetailRead() async throws {
        let server = LioServerTripPlans(placesEnabled: true), session = live
        let (page, _) = try current()
        let places = LioChatTripPlaces(enabled: true) { _ in
            Issue.record("The old history has no authority")
            throw CancellationError()
        }
        await server.refreshSelected(session: session, conversationID: cid, places: places, isCurrent: { true }) { _ in
            await server.refreshSelected(session: session, conversationID: nil, places: places,
                                         isCurrent: { true }) { _ in page }
            return page
        }
        #expect(server.selectedRead(session: session.revision, conversationID: cid) == .none)
    }
}

extension LioBeijingChatTripTests {
    @Test func suspensionAndCancellationDoNotExposeAPriorSession() async throws {
        let session = live, server = LioServerTripPlans(placesEnabled: true)
        let (page, detail) = try current()
        let active = LioJourneyStoreTests.Box(true)
        let old = LioPlanSummaryTests.plan(version: 1)
        await server.refreshSelected(session: session, conversationID: cid, places: reader(detail),
                                     isCurrent: { active.value }) { _ in page }
        active.value = false
        #expect(server.selectedRead(session: session.revision, conversationID: cid) == .none)
        #expect(server.displayPlans(local: [old], recent: [], session: session.revision, conversationID: cid).isEmpty)

        let task = Task { @MainActor in
            await server.refreshSelected(session: session, conversationID: self.cid, places: self.reader(detail),
                                         isCurrent: { true }) { _ in
                withUnsafeCurrentTask { $0?.cancel() }
                return page
            }
        }
        await task.value
        #expect(server.selectedRead(session: session.revision, conversationID: cid) == .none)
        #expect(server.missingDetails(for: session.revision).isEmpty)
    }

    @Test func refusalIsNotWithdrawalAndAnOlderListCannotDiscloseThePreviousAccount() async throws {
        let first = live, second = live
        let server = LioServerTripPlans(placesEnabled: true)
        let (page, detail) = try current()
        let denied = LioChatTripPlaces(enabled: true) { _ in .init(status: 403, requestID: nil, bytes: Data()) }
        await server.refreshSelected(session: first, conversationID: cid, places: reader(detail),
                                     isCurrent: { true }) { _ in page }
        guard case .current(let local) = server.selectedRead(session: first.revision, conversationID: cid)
        else { Issue.record("No selected trip"); return }
        await server.refreshSelected(session: first, conversationID: cid, places: denied,
                                     isCurrent: { true }) { _ in page }
        #expect(server.selectedRead(session: first.revision, conversationID: cid) == .failed)
        #expect(server.displayPlans(local: [local], recent: [], session: first.revision, conversationID: cid).isEmpty)
        #expect(server.missingDetails(for: first.revision).isEmpty)

        let library = LioTripLibrary(entries: {
            await server.refreshSelected(session: second, conversationID: self.cid, places: self.reader(detail),
                                         isCurrent: { true }) { _ in page }
            return [.init(tripID: "old", title: "older", calendar: nil, dayCount: nil)]
        }, record: { _ in
            Issue.record("A superseded list must not start a detail read")
            return nil
        })
        await server.refresh(library: library, localIDs: [], owner: first.revision)
        #expect(server.selectedRead(session: first.revision, conversationID: cid) == .none)
        #expect(server.selectedRead(session: second.revision, conversationID: cid) == .current(local))
        await server.refresh(library: nil, localIDs: [], owner: first.revision)
        #expect(server.selectedRead(session: second.revision, conversationID: cid) == .none)
        #expect(server.missingDetails(for: first.revision).isEmpty)
    }
}

extension LioBeijingChatTripTests {
    private var otherCID: String { "lio-dialogue-bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb" }

    private func localCopy() async throws -> LioPlanSummary {
        let (page, data) = try current()
        let ref = try #require(page.current.flatMap(LioChatTripReference.init))
        let plan = try await reader(data).selectedPlan(ref)
        return try #require(plan)
    }

    @Test func legacyHeadBlocksOldPlacesAndLowerVersions() async throws {
        let server = LioServerTripPlans(placesEnabled: true), session = live
        let local = try await localCopy()
        let examples = try example("message/lio-exploration-examples.4.json")
        let messages = try #require((examples["legacy_card2"] as? JSON)?["messages"] as? [JSON])
        var card = try #require(messages[0]["trip"] as? JSON)
        card["trip_id"] = local.tripID
        card["trip_version"] = 7
        let legacy = try history(card, in: cid)
        let unused = LioChatTripPlaces(enabled: true) { _ in
            Issue.record("A legacy card cannot request rich places")
            throw CancellationError()
        }
        await server.refreshSelected(session: session, conversationID: cid, places: unused, isCurrent: { true }) { _ in legacy }
        let rows = server.displayPlans(local: [local], recent: [], session: session.revision, conversationID: cid)
        #expect(server.selectedRead(session: session.revision, conversationID: cid) == .unavailable)
        #expect(LioTaxiTripPlaces.confirmed(in: rows).isEmpty)
        #expect(server.missingDetails(for: session.revision).isEmpty)
        let (prior, data) = try current()
        await server.refreshSelected(session: session, conversationID: cid, places: reader(data),
                                     isCurrent: { true }) { _ in prior }
        #expect(server.selectedRead(session: session.revision, conversationID: cid) == .failed)
    }

    @Test func changingConversationsCannotRestoreARefusedLocalDestination() async throws {
        let server = LioServerTripPlans(placesEnabled: true), session = live
        let local = try await localCopy(), (page, data) = try current(version: 2, twin: true)
        let denied = LioChatTripPlaces(enabled: true) { _ in .init(status: 403, requestID: nil, bytes: Data()) }
        let empty = try history(nil, in: otherCID)
        let url = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString)
        defer { try? FileManager.default.removeItem(at: url) }
        let store = LioSavedPlans(directory: url, isCurrent: { true })
        let template = try store.saveTemplate(LioRoadbookTemplates.shanghai(.english))
        try store.save(local)
        let file = url.appendingPathComponent(LioSavedPlans.fileName)
        let bytesBefore = try Data(contentsOf: file)
        let saved = LioSavedPlansModel(store: store)
        let manual = try #require(LioTaxiTripPlaces.confirmed(in: [local]).first).independent
        func list() -> [LioPlanSummary] {
            server.displayPlans(local: saved.plans, recent: [], session: session.revision, conversationID: cid)
        }
        await server.refreshSelected(session: session, conversationID: cid, places: reader(data),
                                     isCurrent: { true }) { _ in page }
        #expect(list().first?.itinerary.days[0].stops[0].place.address == "另一处入口")
        await server.refreshSelected(session: session, conversationID: cid, places: denied, isCurrent: { true }) { _ in page }
        #expect(list() == [template])
        await server.refreshSelected(session: session, conversationID: otherCID, places: denied, isCurrent: { true }) { _ in empty }
        let emptyChat = server.displayPlans(local: saved.plans, recent: [], session: session.revision, conversationID: otherCID)
        let rows = LioTaxiTripPlaces.confirmed(in: emptyChat)
        #expect(!rows.contains { $0.addressZH == "合成地址 d1a" })
        #expect(emptyChat == [template] && manual.usable(in: rows))
        await server.refreshSelected(session: session, conversationID: cid, places: denied, isCurrent: { true }) { _ in
            throw URLError(.notConnectedToInternet)
        }
        #expect(server.selectedRead(session: session.revision, conversationID: cid) == .failed)
        #expect(server.missingDetails(for: session.revision).isEmpty)
        #expect(list() == [template])
        #expect(try Data(contentsOf: file) == bytesBefore)
        await server.refreshSelected(session: session, conversationID: cid, places: reader(data),
                                     isCurrent: { true }) { _ in page }
        #expect(list().first?.itinerary.days[0].stops[0].place.address == "另一处入口")
        // Leaving A again must not offer the confirmed older version from disk.
        await server.refreshSelected(session: session, conversationID: otherCID, places: denied, isCurrent: { true }) { _ in empty }
        #expect(server.displayPlans(local: saved.plans, recent: [], session: session.revision, conversationID: otherCID) == [template])
        let next = live
        await server.refreshSelected(session: next, conversationID: otherCID, places: denied, isCurrent: { true }) { _ in empty }
        #expect(server.displayPlans(local: saved.plans, recent: [], session: next.revision, conversationID: otherCID) == saved.plans)
    }

    private func preload(_ server: LioServerTripPlans, _ session: LioSessionAvailability) async throws {
        let file = try example("trip/structured-read-examples.2.json")
        let samples = try #require(file["positive"] as? [JSON])
        let sample = try #require(samples.first { $0["name"] as? String == "base detail" }?["value"] as? JSON)
        let data = try bytes(sample)
        let record = try #require(try CalendarStructuredTripReadV2.detail(data, requestID: trace))
        let library = LioTripLibrary(entries: {
            [.init(tripID: record.tripID, title: "Legacy", calendar: nil, dayCount: nil, version: record.version)]
        }, record: { _ in .calendar(record) })
        await server.refresh(library: library, localIDs: [], owner: session.revision)
        try #require(server.plans.count == 1)
    }

    @Test func retiredSessionCannotChangeCIDToReadTheOldList() async throws {
        let server = LioServerTripPlans(placesEnabled: true), session = live
        let active = LioJourneyStoreTests.Box(true)
        try await preload(server, session)
        let (page, data) = try current()
        await server.refreshSelected(session: session, conversationID: cid, places: reader(data),
                                     isCurrent: { active.value }) { _ in page }
        active.value = false
        #expect(server.plans.isEmpty)
        for id in [cid, otherCID, nil] {
            #expect(server.displayPlans(local: [], recent: [], session: session.revision, conversationID: id).isEmpty)
        }
        #expect(server.displayPlans(local: [], recent: [], session: UUID(), conversationID: cid).isEmpty)
        let empty = try history(nil, in: otherCID)
        await server.refreshSelected(session: session, conversationID: otherCID, places: reader(data),
                                     isCurrent: { true }) { _ in empty }
        #expect(server.displayPlans(local: [], recent: [], session: session.revision, conversationID: otherCID).isEmpty)
    }

    @Test func suspendedSessionCannotReadTheOldList() async throws {
        let server = LioServerTripPlans(placesEnabled: true), session = live
        try await preload(server, session)
        let paused = LioSessionAvailability(revision: session.revision, available: false)
        let (page, data) = try current()
        await server.refreshSelected(session: paused, conversationID: cid, places: reader(data), isCurrent: { true }) { _ in
            Issue.record("A paused session cannot read")
            return page
        }
        #expect(server.displayPlans(local: [], recent: [], session: session.revision, conversationID: cid).isEmpty)
        #expect(server.plans.isEmpty)
    }

    private func missing(_ id: String, version: Int, during: @escaping @MainActor () async -> Void = {}) -> LioTripLibrary {
        LioTripLibrary(entries: {
            [.init(tripID: id, title: "Legacy", calendar: nil, dayCount: nil, version: version)]
        }, record: { _ in await during(); return nil })
    }

    @Test func lowerMissingThenCurrentReconciliation() async throws {
        let server = LioServerTripPlans(placesEnabled: true), session = live
        let (page, data) = try current(version: 2)
        let id = try #require(page.current.flatMap(LioChatTripReference.init)?.tripID)
        await server.refresh(library: missing(id, version: 1), localIDs: [], owner: session.revision)
        #expect(server.missingDetails(for: session.revision) == [id])
        await server.refreshSelected(session: session, conversationID: cid, places: reader(data),
                                     isCurrent: { true }) { _ in page }
        #expect(server.displayPlans(local: [], recent: [], session: session.revision, conversationID: cid).first?.tripVersion == 2)
    }

    @Test func lateLowerMissingCannotHideTheVerifiedPlan() async throws {
        let server = LioServerTripPlans(placesEnabled: true), session = live
        let (page, data) = try current(version: 2)
        let id = try #require(page.current.flatMap(LioChatTripReference.init)?.tripID)
        let places = reader(data)
        let old = missing(id, version: 1) { [cid] in
            await server.refreshSelected(session: session, conversationID: cid, places: places,
                                         isCurrent: { true }) { _ in page }
        }
        await server.refresh(library: old, localIDs: [], owner: session.revision)
        #expect(server.displayPlans(local: [], recent: [], session: session.revision, conversationID: cid).first?.tripVersion == 2)
        await server.refreshSelected(session: session, conversationID: cid, places: places, isCurrent: { true }) { _ in page }
        #expect(server.displayPlans(local: [], recent: [], session: session.revision, conversationID: cid).first?.tripVersion == 2)
    }
}

extension LioBeijingChatTripTests {
    @Test(arguments: [2, 3])
    func laterWithdrawalOutranksInFlightRichDetail(version: Int) async throws {
        let session = live, server = LioServerTripPlans(placesEnabled: true)
        let (page, detail) = try current(version: 2)
        let id = try #require(page.current.flatMap(LioChatTripReference.init)?.tripID)
        let library = missing(id, version: version)
        let delayed = LioChatTripPlaces(enabled: true) { [trace] _ in
            await server.refresh(library: library, localIDs: [], owner: session.revision)
            return .init(status: 200, requestID: trace, bytes: detail)
        }
        await server.refreshSelected(session: session, conversationID: cid, places: delayed,
                                     isCurrent: { true }) { _ in page }
        #expect(server.selectedRead(session: session.revision, conversationID: cid) == .withdrawn)
        #expect(server.missingDetails(for: session.revision) == [id])
        let (fresh, bytes) = try current(version: version, twin: true)
        // A different digest or an older version cannot remove the exclusion.
        await server.refreshSelected(session: session, conversationID: cid, places: reader(detail),
                                     isCurrent: { true }) { _ in fresh }
        #expect(server.missingDetails(for: session.revision) == [id])
        await server.refreshSelected(session: session, conversationID: cid, places: reader(bytes),
                                     isCurrent: { true }) { _ in fresh }
        #expect(server.missingDetails(for: session.revision).isEmpty)
        let visible = server.displayPlans(local: [], recent: [], session: session.revision, conversationID: cid)
        #expect(visible.first?.tripVersion == Int64(version))
    }

    @Test func equalRevisionUsesDispatchOrderAcrossReaders() async throws {
        let session = live, server = LioServerTripPlans(placesEnabled: true)
        let (page, data) = try current()
        let id = try #require(page.current.flatMap(LioChatTripReference.init)?.tripID)
        let places = reader(data)
        let earlier = missing(id, version: 1) { [cid] in
            await server.refreshSelected(session: session, conversationID: cid, places: places,
                                         isCurrent: { true }) { _ in page }
        }
        await server.refresh(library: earlier, localIDs: [], owner: session.revision)
        #expect(server.missingDetails(for: session.revision).isEmpty)
        #expect(server.displayPlans(local: [], recent: [], session: session.revision, conversationID: cid).count == 1)
        await server.refresh(library: missing(id, version: 1), localIDs: [], revision: 1, owner: session.revision)
        #expect(server.missingDetails(for: session.revision) == [id])
        #expect(server.selectedRead(session: session.revision, conversationID: cid) == .withdrawn)
    }
}

extension LioBeijingChatTripTests {
    enum BeforeCorrection: CaseIterable { case initial, refused, withdrawn }

    @Test(arguments: BeforeCorrection.allCases)
    func sameRevisionCorrectionCannotRestoreOldTaxiPlaces(_ path: BeforeCorrection) async throws {
        let server = LioServerTripPlans(placesEnabled: true), session = live
        let original = try await localCopy(), (page, data) = try current(twin: true)
        let folder = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString)
        defer { try? FileManager.default.removeItem(at: folder) }
        let store = LioSavedPlans(directory: folder, isCurrent: { true })
        let template = try store.saveTemplate(LioRoadbookTemplates.shanghai(.english))
        try store.save(original)
        let file = folder.appendingPathComponent(LioSavedPlans.fileName)
        let before = try Data(contentsOf: file)
        let local = try store.load()
        let empty = try history(nil, in: otherCID)
        func plans(_ id: String?) -> [LioPlanSummary] {
            server.displayPlans(local: local, recent: [], session: session.revision, conversationID: id)
        }
        switch path {
        case .initial: break
        case .refused:
            let denied = LioChatTripPlaces(enabled: true) { _ in .init(status: 403, requestID: nil, bytes: Data()) }
            await server.refreshSelected(session: session, conversationID: cid, places: denied, isCurrent: { true }) { _ in page }
            #expect(server.selectedRead(session: session.revision, conversationID: cid) == .failed)
        case .withdrawn:
            let absent = try bytes(["version": "TRIP-structured-read.3", "request_id": trace, "trip": NSNull()] as JSON)
            await server.refreshSelected(session: session, conversationID: cid, places: reader(absent),
                                         isCurrent: { true }) { _ in page }
            #expect(server.selectedRead(session: session.revision, conversationID: cid) == .withdrawn)
        }
        await server.refreshSelected(session: session, conversationID: cid, places: reader(data),
                                     isCurrent: { true }) { _ in page }
        #expect(plans(cid).first?.itinerary.days[0].stops[0].place.address == "另一处入口")
        await server.refreshSelected(session: session, conversationID: otherCID, places: reader(data),
                                     isCurrent: { true }) { _ in empty }
        let displayed = plans(otherCID)
        #expect(!LioTaxiTripPlaces.confirmed(in: displayed).contains { $0.addressZH == "合成地址 d1a" })
        #expect(displayed.contains(template))
        await server.refreshSelected(session: session, conversationID: cid, places: reader(data),
                                     isCurrent: { true }) { _ in page }
        #expect(plans(cid).first?.itinerary.days[0].stops[0].place.address == "另一处入口")
        #expect(plans(nil) == [template])
        await server.refreshSelected(session: session, conversationID: nil, places: reader(data),
                                     isCurrent: { true }) { _ in Issue.record("No CID"); return page }
        #expect(plans(nil) == [template])
        #expect(try Data(contentsOf: file) == before)
        #expect(try store.load() == local)
        let next = live
        await server.refreshSelected(session: next, conversationID: otherCID, places: reader(data),
                                     isCurrent: { true }) { _ in empty }
        #expect(server.displayPlans(local: local, recent: [], session: next.revision, conversationID: otherCID) == local)
    }
}

extension LioBeijingChatTripTests {
    @Test func matchingFullAndChatCopiesKeepTheirPlacesAfterSwitching() async throws {
        let server = LioServerTripPlans(placesEnabled: true), session = live
        let (page, data) = try current()
        let card = try #require(page.current)
        let ref = try #require(LioChatTripReference(card))
        let local = try await localCopy()
        let chat = await reader(data).plan(for: ref, summary: LioPlanSummary(card))
        try #require(chat.outcome == .confirmed)
        let empty = try history(nil, in: otherCID)
        await server.refreshSelected(session: session, conversationID: cid, places: reader(data),
                                     isCurrent: { true }) { _ in page }
        await server.refreshSelected(session: session, conversationID: otherCID, places: reader(data),
                                     isCurrent: { true }) { _ in empty }
        for copy in [local, chat.plan] {
            let list = server.displayPlans(local: [copy], recent: [], session: session.revision, conversationID: otherCID)
            #expect(list == [copy])
            #expect(LioTaxiTripPlaces.confirmed(in: list).count == 4)
        }
        let trip = local.itinerary
        let oldHotel = LioRichItinerary.Hotel(id: "lodging.0", place: trip.days[0].stops[0].place, note: nil)
        let stale = LioPlanSummary(tripID: local.tripID, tripVersion: local.tripVersion, source: .chat,
                                   startDate: local.startDate, itinerary: .init(title: trip.title, undated: trip.undated,
                                   days: trip.days, lodgingArea: trip.lodgingArea, hotels: [oldHotel]))
        #expect(server.displayPlans(local: [stale], recent: [], session: session.revision, conversationID: otherCID).isEmpty)
    }

    @Test(arguments: [true, false])
    func lateOriginalCannotReplaceEvidenceForSameName(addressOnly: Bool) async throws {
        let server = LioServerTripPlans(placesEnabled: true), session = live
        let original = try await localCopy(), (old, oldData) = try current()
        let (corrected, data) = try current { first in
            if addressOnly { first["address"] = "另一处入口" }
            else {
                first["coordinate"] = ["raw": "116.500,39.950", "longitude": "116.500", "latitude": "39.950", "crs": "GCJ-02"]
            }
        }
        let fresh = reader(data)
        let delayed = LioChatTripPlaces(enabled: true) { [cid, trace] _ in
            await server.refreshSelected(session: session, conversationID: cid, places: fresh,
                                         isCurrent: { true }) { _ in corrected }
            return .init(status: 200, requestID: trace, bytes: oldData)
        }
        await server.refreshSelected(session: session, conversationID: cid, places: delayed,
                                     isCurrent: { true }) { _ in old }
        guard case .current(let updated) = server.selectedRead(session: session.revision, conversationID: cid) else {
            Issue.record("No verified correction"); return
        }
        #expect(updated.days == original.days && updated != original)
        let empty = try history(nil, in: otherCID)
        await server.refreshSelected(session: session, conversationID: otherCID, places: fresh,
                                     isCurrent: { true }) { _ in empty }
        let stale = server.displayPlans(local: [original], recent: [], session: session.revision, conversationID: otherCID)
        #expect(LioTaxiTripPlaces.confirmed(in: stale).isEmpty)
        let current = server.displayPlans(local: [updated], recent: [], session: session.revision, conversationID: otherCID)
        #expect(current == [updated])
    }
}
