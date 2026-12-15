import Foundation
import Testing
@testable import CJMessageHTTP
import CJTripClient
@testable import CJLioUser

@MainActor
struct LioSelectedTripReadTests {
    private let a = "lio-dialogue-aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa"
    private let b = "lio-dialogue-bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb"

    private func service(_ id: String?) -> LioService {
        .init(updates: { _ in
            AsyncStream {
                $0.yield(.snapshot(.init(turns: [], nextBefore: nil, conversationID: id)))
                $0.finish()
            }
        }, events: { _ in AsyncStream { $0.finish() } })
    }

    @MainActor private final class Host {
        let server = LioServerTripPlans(placesEnabled: true)
        let session = LioSessionAvailability(revision: UUID(), available: true)
        let disk = LioSavedPlans(directory: FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString),
                                 isCurrent: { true })
        lazy var saved = LioSavedPlansModel(store: disk)
        let chat: LioConversation
        var live = true
        var lease = true
        var history: [String] = []
        var details = 0
        var offline = false
        var backoff: (() -> Void)?
        var afterHistory: (() -> Void)?
        var afterDetail: (() -> Void)?
        var page: LioTripHistoryWire.SnapshotPage
        var detail: LioTimelineHTTP.TripStructuredResponse

        init(_ service: LioService, cid: String, corrected: Bool = false) throws {
            chat = LioConversation(service: service)
            typealias Object = [String: Any]
            var root = URL(fileURLWithPath: #filePath)
            for _ in 0..<6 { root.deleteLastPathComponent() }
            func fixture(_ name: String) throws -> Object {
                let data = try Data(contentsOf: root.appendingPathComponent("contracts/" + name))
                return try #require(JSONSerialization.jsonObject(with: data) as? Object)
            }
            func bytes(_ value: Object) throws -> Data {
                try JSONSerialization.data(withJSONObject: value, options: [.sortedKeys, .withoutEscapingSlashes])
            }
            let trips = try fixture("trip/structured-examples.4.json")
            let cases = try #require(trips["cases"] as? [String: Object])
            var content = try #require(cases["matched"]?["content"] as? Object)
            if corrected {
                var items = try #require(content["items"] as? [Object])
                var place = try #require(items[0]["place"] as? Object)
                place["address"] = "合成更正地址"
                items[0]["place"] = place
                content["items"] = items
            }
            let document = try RichStructuredTripDocument.decode(bytes(content))
            let trace = "00000000-0000-4000-8000-000000000001"
            let examples = try fixture("message/lio-trip-history-examples.4.json")
            let mixed = try #require(examples["mixed_history"] as? Object)
            var card = try #require(mixed["current"] as? Object)
            card["content_sha256"] = document.contentSHA256
            let wire: Object = ["version": "LIO-trip-history.4", "conversation_id": cid, "current": card,
                                "history": [], "next_before": NSNull(), "undo_target": NSNull()]
            page = try LioTripHistoryWire.decodeV4(bytes(wire), conversationID: cid)
            let record: Object = ["trip_id": try #require(card["trip_id"]), "version": try #require(card["trip_version"]),
                                  "content_sha256": document.contentSHA256, "content": content]
            let response: Object = ["version": "TRIP-structured-read.3", "request_id": trace, "trip": record]
            detail = .init(status: 200, requestID: trace, bytes: try bytes(response))
        }

        func source(restoring: Bool = false, journey: Bool = false, enabled: Bool = true,
                    placesEnabled: Bool = true, rebound: Bool = true) -> LioSelectedTripRead? {
            let selection = LioChatTripPlaces.Selection(history: { [self] id in
                history.append(id)
                if offline { throw URLError(.notConnectedToInternet) }
                afterHistory?()
                if id == page.conversationID { return page }
                let empty = #"{"version":"LIO-trip-history.4","conversation_id":"\#(id)","current":null,"history":[],"next_before":null,"undo_target":null}"#
                return try LioTripHistoryWire.decodeV4(Data(empty.utf8), conversationID: id)
            }, isCurrent: { [weak self] in self?.lease == true })
            let places = LioChatTripPlaces(enabled: placesEnabled, selection: selection, read: { [self] _ in
                details += 1
                if backoff != nil {
                    let bytes = Data(#"{"error":{"code":"TRIP_UNAVAILABLE","recovery":"retry_safe_read"}}"#.utf8)
                    return .init(status: 503, requestID: nil, bytes: bytes)
                }
                afterDetail?()
                return detail
            }, pause: { [self] _ in await MainActor.run { backoff?(); backoff = nil } })
            return LioSelectedTripRead(server: server, places: places, session: session, store: disk, saved: saved,
                                       conversation: chat, boundRuntime: rebound ? session.revision : nil,
                                       restoring: restoring, journey: journey, serverEnabled: enabled,
                                       isCurrent: { [weak self] in self?.live == true })
        }
    }

    @Test func firstReadBelongsToTheRootAndAllConsumersShareIt() async throws {
        let host = try Host(service(a), cid: a)
        await host.source()?.refresh()
        await host.chat.refreshTimeline()
        #expect(host.source(journey: true) == nil)
        #expect(host.source(enabled: false) == nil)
        #expect(host.source(placesEnabled: false) == nil)
        await host.source(restoring: true)?.refresh()
        await host.source(rebound: false)?.refresh()
        #expect(host.history.isEmpty)
        let source = try #require(host.source())
        await source.refresh()
        let tools = LioTaxiTripPlaces.forTools(saved: host.saved, store: host.disk, source: LioJourneySource(),
                                               client: nil, session: host.session, selectedScope: source.scope,
                                               isCurrent: { host.live })
        await host.source()?.refresh()
        let plans = source.scope.plans(host.saved)
        let trip = try #require(LioTripChecklist(.init(now: Date(), plans: plans)).plan)
        let canvas = LioTripCanvasModel(plan: trip, store: nil)
        let book = LioRoadbook(savedPlan: trip)
        func shelf(fromTrips: Bool) -> [LioRoadbook] {
            LioRoadbookShelf(kept: [], candidates: fromTrips ? [book] : [], language: .english,
                             fromTrips: fromTrips, preview: false, scope: source.scope, hadSelection: true,
                             saved: host.saved, missing: [], refused: false).books.filter { $0.source == .saved }
        }
        #expect(shelf(fromTrips: false).map(\.route) == [book.route])
        #expect(shelf(fromTrips: true).map(\.route) == [book.route])
        #expect(book.selectionAccess(opened: source.scope, current: source.scope, saved: host.saved) == .current)
        #expect(!tools.isEmpty && !canvas.mapCanvas.days.isEmpty)
        #expect(host.history == [a] && host.details == 1 && host.saved.plans.isEmpty)
        #expect(source.scope.plans(LioSavedPlansModel(store: host.disk)).isEmpty)
        host.live = false
        #expect(source.scope.plans(host.saved).isEmpty && shelf(fromTrips: false).isEmpty && shelf(fromTrips: true).isEmpty)
        #expect(book.selectionAccess(opened: source.scope, current: source.scope, saved: host.saved) == .expired)
    }

    @Test func savedTemplateStaysAvailableBeforeFirstHistoryAndIsNotRewritten() async throws {
        let host = try Host(service(a), cid: a)
        let saved = host.saved
        let template = try #require(saved.saveTemplate(LioRoadbookTemplates.beijing(.chinese)))
        let file = host.disk.directory.appendingPathComponent(LioSavedPlans.fileName)
        let before = try Data(contentsOf: file)
        #expect(host.source()?.scope.plans(saved) == [template])
        await host.chat.refreshTimeline()
        let read = try #require(host.source())
        #expect(read.scope.plans(saved) == [template])
        await read.refresh()
        #expect(read.scope.plans(saved).contains(template) && saved.plans == [template])
        #expect(try Data(contentsOf: file) == before)
        try FileManager.default.removeItem(at: host.disk.directory)
    }

    @Test func warmReturnAndABARequireFreshTimelineAndNeverRebindAnOldPage() async throws {
        let host = try Host(service(a), cid: a)
        await host.chat.refreshTimeline()
        let first = try #require(host.source())
        await first.refresh()
        for id in [b, a] {
            host.chat.suspendForSessionRefresh()
            host.chat.resumeAfterSessionRefresh(service: service(id))
            #expect(host.chat.conversationID == nil && host.source()?.key == nil)
            await host.source()?.refresh()
            await host.chat.refreshTimeline()
            await host.source()?.refresh()
            #expect(first.scope.plans(host.saved).isEmpty)
        }
        #expect(host.history == [a, b, a] && host.details == 2)
        #expect(host.source()?.scope.plans(host.saved).count == 1)
    }

    @Test func correctedAddressAfterEmptyChatDoesNotReauthorizePreviousPage() async throws {
        let host = try Host(service(a), cid: a)
        await host.chat.refreshTimeline()
        let original = try #require(host.source())
        await original.refresh()
        let saved = host.saved
        let old = try #require(original.scope.plans(saved).first)
        let book = LioRoadbook(savedPlan: old)
        let canvas = LioTripCanvasModel(plan: old, store: nil)
        let journey = LioJourneySource()
        func places(_ read: LioSelectedTripRead) -> [LioTaxiPlace] {
            LioTaxiTripPlaces.forTools(saved: saved, store: host.disk, source: journey, client: nil,
                                       session: host.session, selectedScope: read.scope, isCurrent: { host.live })
        }
        let rows = places(original)
        let earlier = try #require(rows.first)
        #expect(earlier.usable(in: rows))
        host.chat.suspendForSessionRefresh()
        host.chat.resumeAfterSessionRefresh(service: service(b))
        await host.chat.refreshTimeline()
        let empty = try #require(host.source())
        await empty.refresh()
        #expect(places(empty).isEmpty)
        canvas.receive(nil)
        #expect(canvas.mapCanvas.days.flatMap(\.points).allSatisfy { $0.address == nil })
        let corrected = try Host(service(a), cid: a, corrected: true)
        host.page = corrected.page
        host.detail = corrected.detail
        host.chat.suspendForSessionRefresh()
        host.chat.resumeAfterSessionRefresh(service: service(a))
        await host.chat.refreshTimeline()
        let current = try #require(host.source())
        await current.refresh()
        let fresh = try #require(current.scope.plans(saved).first)
        canvas.receive(fresh)
        let next = places(current)
        #expect(old.tripVersion == fresh.tripVersion && old.tripID == fresh.tripID)
        #expect(canvas.mapCanvas.days.first?.points.first?.address == "合成更正地址")
        #expect(next.first?.addressZH == "合成更正地址" && !earlier.usable(in: next))
        #expect(book.selectionAccess(opened: original.scope, current: current.scope, saved: saved) == .expired)
        #expect(saved.plans.isEmpty && host.details == 2)
    }

    @Test(arguments: ["history", "detail", "offline", "backoffLease", "backoffChat", "backoffRetry"])
    func checksAtEachAwait(_ phase: String) async throws {
        let host = try Host(service(a), cid: a)
        await host.chat.refreshTimeline()
        let source = try #require(host.source())
        switch phase {
        case "history": host.afterHistory = { [weak host] in host?.chat.retireTripSelection() }
        case "detail": host.afterDetail = { [weak host] in host?.lease = false }
        case "offline": host.offline = true
        case "backoffLease": host.backoff = { [weak host] in host?.lease = false }
        case "backoffChat": host.backoff = { [weak host] in host?.chat.retireTripSelection() }
        default: host.backoff = {}
        }
        await source.refresh()
        #expect(host.history == [a])
        let expected = phase == "history" || phase == "offline" ? 0 : phase == "backoffRetry" ? 2 : 1
        #expect(host.details == expected)
        #expect(source.scope.plans(host.saved).count == (phase == "backoffRetry" ? 1 : 0))
    }
}
