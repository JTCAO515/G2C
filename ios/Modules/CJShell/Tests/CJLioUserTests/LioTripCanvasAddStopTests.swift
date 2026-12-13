import Foundation
import Testing
@testable import CJLioUser

@MainActor struct LioTripCanvasAddStopTests {
    private func withStore(_ test: (LioTripCanvasStore, LioTripCanvasModel) throws -> Void) throws {
        let directory = FileManager.default.temporaryDirectory.appendingPathComponent("trip-add-stop-" + UUID().uuidString)
        defer {
            if FileManager.default.fileExists(atPath: directory.path) {
                do { try FileManager.default.removeItem(at: directory) }
                catch { Issue.record("Could not clean up test store: \(error)") }
            }
        }
        let store = LioTripCanvasStore(directory: directory, isCurrent: { true })
        try test(store, LioTripCanvasModel(plan: LioTripCanvasTests.plan(), store: store))
    }

    @Test(arguments: ["", "  18:30  "])
    func oneDayOneSaveOneUndo(time: String) throws {
        try withStore { store, editor in
            editor.addWish("北海公园")
            let original = editor.canvas
            let draft = try #require(editor.stopDraft(for: original.days[1]))
            #expect(draft.number == 2 && draft.dayID == "day-2")
            #expect(editor.addStop(draft, name: "  晚餐  ", time: time) == .added)
            let added = editor.canvas
            let stop = try #require(added.point(draft.id))
            #expect(added.days[1].points.map(\.id) == ["d", "e", draft.id])
            #expect(stop.nameZH == "晚餐" && stop.nameEN == "晚餐" && stop.origin == .user)
            #expect(stop.time == (time.isEmpty ? nil : "18:30"))
            #expect(stop.address == nil && stop.coordinate == nil && stop.placeID == nil)
            #expect(added.legs == original.legs && added.wishlist == original.wishlist)
            #expect(editor.addStop(draft, name: "晚餐", time: time) == .changed)
            #expect(editor.canvas == added && editor.notice?.kind == .added)
            let reopened = LioTripCanvasModel(plan: LioTripCanvasTests.plan(), store: store)
            #expect(reopened.canvas == added && !reopened.canUndo)
            editor.undo()
            let restored = try store.canvas(for: original.tripID)
            #expect(editor.canvas == original && restored == original && !editor.canUndo)
        }
    }

    @Test func aRejectedInputCanBeCorrectedWithoutLosingThePreviousUndo() throws {
        try withStore { store, editor in
            editor.remove("c")
            let original = editor.canvas
            let draft = try #require(editor.stopDraft(for: original.days[0]))
            for (name, time) in [("  ", ""), (String(repeating: "x", count: 121), ""), ("Tea", String(repeating: "x", count: 41))] {
                #expect(editor.addStop(draft, name: name, time: time) == .invalid)
            }
            let stored = try store.canvas(for: original.tripID)
            #expect(stored == original && editor.notice?.kind == .removed && editor.canUndo)
            #expect(editor.addStop(draft, name: "Tea", time: "afternoon") == .added)
            editor.undo()
            #expect(editor.canvas == original)
        }
    }

    @Test func staleAdditionAndUndoNeverReplaceAnotherScreensEdit() throws {
        try withStore { store, first in
            let second = LioTripCanvasModel(plan: LioTripCanvasTests.plan(), store: store)
            let draft = try #require(first.stopDraft(for: first.canvas.days[1]))
            let stale = try #require(second.stopDraft(for: second.canvas.days[1]))
            #expect(first.addStop(draft, name: "Dinner", time: "") == .added)
            #expect(second.addStop(stale, name: "Other", time: "") == .notSaved)
            #expect(second.saveFailed && second.notice == nil && second.canvas.point(stale.id) == nil)
            let other = LioTripCanvasModel(plan: LioTripCanvasTests.plan(), store: store)
            other.addWish("Tomorrow")
            first.undo()
            let saved = try store.canvas(for: first.canvas.tripID)
            #expect(first.saveFailed && first.canUndo && first.canvas.point(draft.id) != nil)
            #expect(saved == other.canvas && saved?.wishlist.first?.nameZH == "Tomorrow")
        }
    }

    @Test func aNewPlanCannotSilentlyRetargetAnOpenDraftOrDiscardTheAddition() throws {
        try withStore { store, editor in
            let old = try #require(editor.stopDraft(for: editor.canvas.days[1]))
            editor.receive(LioTripCanvasTests.plan(version: 2))
            #expect(editor.addStop(old, name: "Dinner", time: "") == .changed)
            let draft = try #require(editor.stopDraft(for: editor.canvas.days[1]))
            #expect(editor.addStop(draft, name: "Dinner", time: "") == .added)
            let pending = try #require(editor.stopDraft(for: editor.canvas.days[0]))
            let newer = LioTripCanvasTests.plan(version: 3)
            editor.receive(newer)
            #expect(!editor.canAddStop && editor.addStop(pending, name: "Tea", time: "") == .changed)
            editor.takeNewer()
            let reopened = LioTripCanvasModel(plan: newer, store: store)
            #expect(reopened.canvas.days[1].points.last?.id == draft.id && reopened.canUndo)
            reopened.undo()
            #expect(reopened.canvas.sourceVersion == 2 && reopened.canvas.point(draft.id) != nil)
        }
    }

    @Test func onlyTheOriginalCurrentPhoneStoreMayAcceptTheDraft() throws {
        try withStore { store, editor in
            let draft = try #require(editor.stopDraft(for: editor.canvas.days[0]))
            let different = LioTripCanvasStore(directory: store.directory, isCurrent: { true })
            let next = LioTripCanvasModel(plan: LioTripCanvasTests.plan(), store: different)
            #expect(next.addStop(draft, name: "Dinner", time: "") == .unavailable)
            editor.receive(nil)
            #expect(editor.addStop(draft, name: "Dinner", time: "") == .unavailable)
            let server = LioJourneyCanvasTests.Server()
            let journey = LioTripCanvasModel(journey: LioJourneyStore(client: server.client()))
            #expect(!journey.canAddStop && journey.addStop(draft, name: "Dinner", time: "") == .unavailable)
            #expect(server.sent.isEmpty && journey.writing == nil)
            let saved = try store.load()
            #expect(saved.isEmpty)
        }
    }

    @Test func signingOutWithTheSheetOpenPreventsTheWrite() throws {
        @MainActor final class Session { var current = true }
        try withStore { store, _ in
            let session = Session()
            let scoped = LioTripCanvasStore(directory: store.directory, isCurrent: { session.current })
            let editor = LioTripCanvasModel(plan: LioTripCanvasTests.plan(), store: scoped)
            let draft = try #require(editor.stopDraft(for: editor.canvas.days[0]))
            session.current = false
            #expect(!editor.canAddStop && editor.addStop(draft, name: "Dinner", time: "") == .unavailable)
            let saved = try store.load()
            #expect(saved.isEmpty && editor.notice == nil && !editor.canUndo)
        }
    }

    @Test func limitedByTheTripNotByTheInbox() {
        var canvas = LioTripCanvas(plan: LioTripCanvasTests.plan())
        for i in 0..<LioTripCanvas.maximumWishlist { canvas.addWish(id: "w-\(i)", name: "Wish") }
        #expect(canvas.addStop(id: "fresh", toDay: "day-2", name: "Dinner", time: "") != nil)
        #expect(canvas.addStop(id: "fresh", toDay: "day-2", name: "Duplicate", time: "") == nil)
        #expect(canvas.addStop(id: "other", toDay: "missing", name: "Unknown", time: "") == nil)
        for i in canvas.pointCount..<LioTripCanvas.maximumPoints {
            _ = canvas.addStop(id: "p-\(i)", toDay: "day-1", name: "Stop", time: "")
        }
        #expect(canvas.pointCount == LioTripCanvas.maximumPoints && canvas.isValid)
        #expect(canvas.addStop(id: "overflow", toDay: "day-1", name: "Stop", time: "") == nil)
    }
}
