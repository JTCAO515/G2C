import Foundation
import Testing
@testable import CJLioUser

/// #2428: the local canvas, outside the journey write path.
@MainActor struct LioTripCanvasMergeTests {
    private func plan(_ version: Int64, dates: [String?]) -> LioPlanSummary {
        let days = dates.enumerated().map { index, date in
            LioPlanSummary.Day(number: index + 1, date: date, items: [
                .init(id: "stop-\(version)-\(index)", label: "Lio", startTime: nil, endTime: nil, fixed: nil)
            ])
        }
        return LioPlanSummary(tripID: "trip", tripVersion: version, title: "Trip \(version)",
                              startDate: dates.first ?? nil, undated: dates.allSatisfy { $0 == nil }, days: days)
    }

    private func store() -> LioTripCanvasStore {
        let directory = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString)
        return LioTripCanvasStore(directory: directory, isCurrent: { true })
    }

    @Test func movesWithDateAndKeepsMissingDatesInTheInboxAcrossReopenAndUndo() throws {
        let store = store()
        defer { try? FileManager.default.removeItem(at: store.directory) }
        var original = LioTripCanvas(plan: plan(1, dates: ["2026-12-01", "2026-12-02"]))
        original.addWish(id: "first", name: "西湖")
        original.addWish(id: "second", name: "茶馆", nameEN: "Teahouse", placeID: "tea",
                         coordinate: .init(latitude: 30.2, longitude: 120.1))
        original.moveToEnd("first", ofDay: "day-1")
        original.moveToEnd("second", ofDay: "day-2")
        original.edit("second", time: "15:00")
        original.addWish(id: "wish", name: "灵隐寺", nameEN: "Lingyin Temple")
        try store.save(original)

        let newer = plan(2, dates: ["2026-12-02", "2026-12-03"])
        let model = LioTripCanvasModel(plan: newer, store: store)
        #expect(model.canvas == original && model.newerPlan == newer)
        model.takeNewer()
        let merged = model.canvas
        #expect(merged.title == newer.title && merged.sourceVersion == 2 && merged.isValid)
        #expect(merged.days[0].points.map(\.id) == ["stop-2-0", "second"])
        #expect(merged.point("second") == original.point("second"))
        #expect(merged.days[1].points.map(\.id) == ["stop-2-1"])
        #expect(merged.wishlist.map(\.id) == ["wish", "first"])
        #expect(merged.wishlist.first == original.wishlist.first && merged.wishlist.last == original.point("first"))
        #expect(!model.saveFailed && model.newerPlan == nil && !model.isJourney && model.journeyWrite == nil)
        #expect(try store.entry(for: "trip").undo == original)

        let reopened = LioTripCanvasModel(plan: newer, store: store)
        #expect(reopened.canvas == merged && reopened.canUndo && reopened.notice?.kind == .newerTaken)
        reopened.undo()
        let restored = LioTripCanvasModel(plan: newer, store: store)
        #expect(restored.canvas == original && restored.newerPlan == newer && !restored.canUndo)
        #expect(try store.entry(for: "trip").undo == nil)
        restored.takeNewer()
        #expect(restored.canvas == merged)
    }

    @Test func undatedDaysUseTheirNumberAndAnotherVersionNeedsAnotherChoice() {
        let model = LioTripCanvasModel(plan: plan(1, dates: [nil, nil]), store: nil, makeID: { "mine" })
        model.addWish("West Lake")
        model.moveToEnd("mine", ofDay: "day-2")
        model.receive(plan(2, dates: [nil, nil]))
        model.takeNewer()
        #expect(model.canvas.days[1].points.map(\.id) == ["stop-2-1", "mine"])
        model.receive(plan(3, dates: [nil]))
        #expect(model.canvas.sourceVersion == 2 && model.newerPlan?.tripVersion == 3)
        model.takeNewer()
        #expect(model.canvas.wishlist.map(\.id) == ["mine"] && model.canvas.pointCount == 2)
        model.undo()
        #expect(model.canvas.days[1].points.last?.id == "mine")
    }

    @Test func wishlistWinsOnceAndSharedScheduledStopsFollowTheExplicitChoice() {
        let model = LioTripCanvasModel(plan: LioTripCanvasTests.plan(), store: nil)
        model.moveToWishlist("a")
        model.edit("b", name: "我的故宫")
        model.moveToEnd("c", ofDay: "day-2")
        model.remove("d")
        let original = model.canvas
        model.receive(LioTripCanvasTests.plan(version: 2))
        model.keepMine()
        #expect(model.canvas.days == original.days && model.canvas.wishlist == original.wishlist)
        model.receive(LioTripCanvasTests.plan(version: 3))
        model.takeNewer()
        #expect(model.canvas.wishlist == original.wishlist && model.canvas.legs.isEmpty)
        #expect(model.canvas.days[0].points.map(\.id) == ["b", "c"])
        #expect(model.canvas.point("b")?.nameZH == "故宫" && model.canvas.point("d") != nil)
        #expect(model.canvas.isValid && model.canvas.pointCount == 5)
        model.undo()
        #expect(model.canvas.days == original.days && model.canvas.wishlist == original.wishlist)
    }

    @Test func aFullInboxNeverCostsTheTravellerTheirCanvasOrUndo() throws {
        let store = store()
        defer { try? FileManager.default.removeItem(at: store.directory) }
        var original = LioTripCanvas(plan: plan(1, dates: [nil, nil]))
        original.addWish(id: "last", name: "Extra")
        original.moveToEnd("last", ofDay: "day-2")
        for index in 0..<LioTripCanvas.maximumWishlist { original.addWish(id: "w-\(index)", name: "Wish") }
        try store.save(original)
        let model = LioTripCanvasModel(plan: plan(2, dates: [nil, nil]), store: store)
        model.takeNewer()
        let full = model.canvas
        #expect(full.sourceVersion == 2 && full.isValid)
        model.receive(plan(3, dates: [nil]))
        model.takeNewer()
        #expect(model.saveFailed && model.canvas == full && model.newerPlan?.tripVersion == 3)
        let entry = try store.entry(for: "trip")
        #expect(entry.canvas == full && entry.undo == original)
        model.undo()
        #expect(model.canvas == original && !model.saveFailed)
    }

    @Test func aWishSavedElsewhereWhileOpenSurvivesAStaleSwitchAndStaleUndo() throws {
        let store = store()
        defer { try? FileManager.default.removeItem(at: store.directory) }
        let older = plan(1, dates: [nil])
        let newer = plan(2, dates: [nil])
        let screen = LioTripCanvasModel(plan: older, store: store)
        screen.addWish("A")
        screen.receive(newer)
        let other = LioTripCanvasModel(plan: older, store: store)
        other.addWish("B")
        screen.takeNewer()
        #expect(screen.saveFailed && screen.newerPlan == newer && screen.notice?.kind != .newerTaken)
        #expect(try store.canvas(for: "trip") == other.canvas)

        let fresh = LioTripCanvasModel(plan: newer, store: store)
        fresh.takeNewer()
        #expect(fresh.canvas.wishlist.map(\.nameZH) == ["A", "B"])
        let edited = LioTripCanvasModel(plan: newer, store: store)
        edited.addWish("C")
        fresh.undo()
        #expect(fresh.saveFailed && fresh.canvas.sourceVersion == 2)
        #expect(try store.canvas(for: "trip") == edited.canvas)
    }

    @Test func aMergeFillingTheInboxRejectsAnotherMoveWithoutLosingTheStoredUndo() throws {
        let store = store()
        defer { try? FileManager.default.removeItem(at: store.directory) }
        var original = LioTripCanvas(plan: plan(1, dates: [nil, nil]))
        original.addWish(id: "extra", name: "Extra")
        original.moveToEnd("extra", ofDay: "day-2")
        for index in 1..<LioTripCanvas.maximumWishlist { original.addWish(id: "w-\(index)", name: "Wish") }
        try store.save(original)
        let newer = plan(2, dates: [nil])
        let model = LioTripCanvasModel(plan: newer, store: store)
        model.takeNewer()
        let full = model.canvas
        try #require(full.wishlist.count == LioTripCanvas.maximumWishlist && full.isValid)

        model.moveToWishlist("stop-2-0")
        model.drop("stop-2-0", onto: "w-1")
        #expect(model.canvas == full && model.notice?.kind == .newerTaken && model.canUndo)
        let reopened = LioTripCanvasModel(plan: newer, store: store)
        #expect(reopened.canvas == full && reopened.canUndo)
        reopened.undo()
        let restored = LioTripCanvasModel(plan: newer, store: store)
        #expect(restored.canvas == original && !restored.canUndo && restored.newerPlan == newer)

        restored.takeNewer()
        restored.drop("extra", onto: "w-1")
        #expect(restored.canvas.wishlist.first?.id == "extra" && restored.canvas.isValid)
        #expect(try store.canvas(for: "trip") == restored.canvas)
    }

    @Test func anOlderScreenCannotRestoreOrClearAReplacedUndoForAnIdenticalCanvas() throws {
        let store = store()
        defer { try? FileManager.default.removeItem(at: store.directory) }
        let newer = LioTripCanvasTests.plan(version: 2)
        let first = LioTripCanvasModel(plan: LioTripCanvasTests.plan(), store: store)
        first.addWish("Wish")
        first.edit("a", name: "First")
        first.receive(newer)
        first.takeNewer()
        let stale = LioTripCanvasModel(plan: newer, store: store)
        let other = LioTripCanvasModel(plan: newer, store: store)
        other.undo()
        other.edit("a", name: "Second")
        let second = other.canvas
        other.takeNewer()
        try #require(first.canvas == other.canvas && second.point("a")?.nameZH == "Second")

        stale.dismissNotice()
        #expect(stale.saveFailed && stale.canUndo)
        first.undo()
        #expect(first.saveFailed && first.canvas == other.canvas)
        let reopened = LioTripCanvasModel(plan: newer, store: store)
        #expect(reopened.canvas == other.canvas && reopened.canUndo)
        reopened.undo()
        #expect(try store.canvas(for: newer.tripID) == second)
    }

    @Test func dismissingTheUndoOnAnotherScreenInvalidatesTheOldUndo() throws {
        let store = store()
        defer { try? FileManager.default.removeItem(at: store.directory) }
        let newer = plan(2, dates: [nil])
        let first = LioTripCanvasModel(plan: plan(1, dates: [nil]), store: store)
        first.addWish("Wish")
        first.receive(newer)
        first.takeNewer()
        let other = LioTripCanvasModel(plan: newer, store: store)
        other.dismissNotice()
        first.undo()
        #expect(first.saveFailed && first.canvas == other.canvas)
        let reopened = LioTripCanvasModel(plan: newer, store: store)
        #expect(reopened.canvas == other.canvas && !reopened.canUndo)
    }

    @Test func invalidCanvasOrUndoCannotReplaceAReadableArchive() throws {
        let store = store()
        defer { try? FileManager.default.removeItem(at: store.directory) }
        let original = LioTripCanvas(plan: plan(1, dates: [nil]))
        let current = LioTripCanvas(plan: plan(2, dates: [nil]))
        try store.save(current, undo: original)
        let file = store.directory.appendingPathComponent(LioTripCanvasStore.fileName)
        let bytes = try Data(contentsOf: file)
        var invalid = current
        invalid.wishlist = (0...LioTripCanvas.maximumWishlist).map {
            .init(id: "w-\($0)", nameZH: "想去", nameEN: "Wish", kind: .unspecified, origin: .user)
        }
        #expect(throws: LioTripCanvasStore.SaveError.invalidEntry) { try store.save(invalid) }
        #expect(throws: LioTripCanvasStore.SaveError.invalidEntry) { try store.save(current, undo: invalid) }
        #expect(try Data(contentsOf: file) == bytes)
    }
}
