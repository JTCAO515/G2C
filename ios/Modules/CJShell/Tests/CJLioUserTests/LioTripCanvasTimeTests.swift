import Foundation
import Testing
@testable import CJLioUser

@MainActor struct LioTripCanvasTimeTests {
    private func withStore(_ test: (LioTripCanvasStore, LioTripCanvasModel) throws -> Void) throws {
        let directory = FileManager.default.temporaryDirectory.appendingPathComponent("trip-time-" + UUID().uuidString)
        try FileManager.default.createDirectory(at: directory, withIntermediateDirectories: true)
        defer {
            do { try FileManager.default.removeItem(at: directory) }
            catch { Issue.record("Could not clean up test store: \(error)") }
        }
        let store = LioTripCanvasStore(directory: directory, isCurrent: { true })
        try test(store, LioTripCanvasModel(plan: LioTripCanvasTests.plan(), store: store))
    }

    @Test(arguments: [("a", " 09:45 ", "09:45"), ("c", "下午", "下午"), ("d", "after lunch", "after lunch"),
                      ("a", "25:99", "25:99"), ("a", "   ", "")])
    func timeOnlyKeepsPlaceOrderAndLegs(_ id: String, _ input: String, _ expected: String) throws {
        try withStore { store, model in
            let before = model.canvas
            let draft = try #require(model.timeDraft(for: id))
            var point = draft.point
            point.time = expected.isEmpty ? nil : expected
            point.origin = .user
            #expect(model.saveTime(input, for: draft) == .saved)
            #expect(model.canvas.point(id) == point)
            #expect(model.mapCanvas.point(id) == point)
            #expect(model.canvas.days.map { $0.points.map(\.id) } == before.days.map { $0.points.map(\.id) })
            #expect(model.canvas.legs == before.legs && model.notice?.kind == .edited)
            #expect(model.saveTime(input, for: draft) == .changed)
            let reopened = LioTripCanvasModel(plan: LioTripCanvasTests.plan(), store: store)
            #expect(reopened.canvas == model.canvas && !reopened.canUndo)
            model.undo()
            let restored = try store.canvas(for: before.tripID)
            #expect(restored == before && model.canvas == before && !model.canUndo)
        }
    }

    @Test func cancellingNoChangeAndInvalidTextLeavePreviousUndoAlone() throws {
        try withStore { store, model in
            model.addWish("天坛")
            let previous = model.canvas
            let draft = try #require(model.timeDraft(for: "b"))
            #expect(model.timeDraft(for: previous.wishlist[0].id) == nil)
            #expect(model.timeDraft(for: "missing") == nil)
            #expect(model.saveTime(" 10:30 ", for: draft) == .unchanged)
            let retry = try #require(model.timeDraft(for: "b"))
            #expect(model.saveTime(String(repeating: "x", count: 41), for: retry) == .tooLong)
            let disk = try store.canvas(for: previous.tripID)
            #expect(model.canvas == previous && disk == previous && model.notice?.kind == .added)
            #expect(model.saveTime(String(repeating: "x", count: 40), for: retry) == .saved)
            model.undo()
            #expect(model.canvas == previous)
        }
    }

    @Test func oldDraftCannotFollowAnIDAcrossVersionsOrAnUnresolvedSwitch() throws {
        try withStore { _, model in
            let v1 = try #require(model.timeDraft(for: "a"))
            model.receive(LioTripCanvasTests.plan(version: 2))
            #expect(model.saveTime("11:15", for: v1) == .changed)
            model.remove("c")
            let v2 = try #require(model.timeDraft(for: "a"))
            model.receive(LioTripCanvasTests.plan(version: 3))
            #expect(model.timeDraft(for: "a") == nil)
            #expect(model.saveTime("11:15", for: v2) == .changed)
            model.takeNewer()
            #expect(model.saveTime("11:15", for: v2) == .changed)
            #expect(model.canvas.point("a")?.time == "09:00" && model.canUndo)
        }
    }

    @Test func restoringTheSameValuesDoesNotReviveAnOldForm() throws {
        try withStore { store, editor in
            let first = try #require(editor.timeDraft(for: "a"))
            let second = try #require(editor.timeDraft(for: "a"))
            editor.endTimeEdit(first)
            #expect(editor.saveTime("10:00", for: first) == .changed)
            #expect(editor.saveTime("11:00", for: second) == .saved)
            editor.undo()
            #expect(editor.canvas.point("a") == first.point)
            #expect(editor.saveTime("12:00", for: second) == .changed)
            let cancelled = try #require(editor.timeDraft(for: "a"))
            editor.endTimeEdit(cancelled)
            #expect(editor.saveTime("13:00", for: cancelled) == .changed)
            let unavailable = try #require(editor.timeDraft(for: "a"))
            editor.receive(nil)
            editor.receive(LioTripCanvasTests.plan())
            #expect(editor.saveTime("14:00", for: unavailable) == .changed)
            let current = try #require(editor.timeDraft(for: "a"))
            let reopened = LioTripCanvasModel(plan: LioTripCanvasTests.plan(), store: store)
            #expect(reopened.saveTime("15:00", for: current) == .changed)
            let saved = try store.canvas(for: editor.canvas.tripID)
            #expect(saved?.point("a") == first.point)
        }
    }

    @Test func concurrentSaveCannotConsumeAnotherEditorsUndo() throws {
        try withStore { store, editor in
            let draft = try #require(editor.timeDraft(for: "a"))
            let other = LioTripCanvasModel(plan: LioTripCanvasTests.plan(), store: store)
            other.addWish("另存")
            #expect(editor.saveTime("18:00", for: draft) == .notSaved)
            let current = try store.canvas(for: editor.canvas.tripID)
            #expect(editor.canvas.point("a")?.time == "09:00" && editor.notice == nil)
            #expect(current == other.canvas && other.canUndo && editor.saveFailed)
        }
    }

    @Test func failedSaveKeepsThePreviousUndoAndTheDraftCanBeRetried() throws {
        try withStore { store, editor in
            editor.addWish("Tea")
            let draft = try #require(editor.timeDraft(for: "b"))
            let file = store.directory.appendingPathComponent(LioTripCanvasStore.fileName)
            let archive = try Data(contentsOf: file)
            let newerFormat = Data(#"{"version":9,"canvases":[]}"#.utf8)
            try newerFormat.write(to: file)
            #expect(editor.saveTime("16:00", for: draft) == .notSaved)
            #expect(editor.canvas.point("b") == draft.point && editor.notice?.kind == .added && editor.canUndo)
            let kept = try Data(contentsOf: file)
            #expect(kept == newerFormat)
            try archive.write(to: file)
            #expect(editor.saveTime("16:00", for: draft) == .saved)
            #expect(!editor.saveFailed && editor.canvas.point("b")?.time == "16:00")
            editor.undo()
            #expect(editor.canvas.point("b") == draft.point && editor.canvas.wishlist.count == 1)
        }
    }

    @Test func staleSessionUnavailableSourceAndJourneyAreRejected() throws {
        @MainActor final class Session { var current = true }
        try withStore { store, other in
            let session = Session()
            let scoped = LioTripCanvasStore(directory: store.directory, isCurrent: { session.current })
            let editor = LioTripCanvasModel(plan: LioTripCanvasTests.plan(), store: scoped)
            let draft = try #require(editor.timeDraft(for: "b"))
            #expect(other.saveTime("14:00", for: draft) == .unavailable)
            session.current = false
            #expect(editor.saveTime("14:00", for: draft) == .unavailable)
            let local = try #require(other.timeDraft(for: "a"))
            other.receive(nil)
            #expect(other.saveTime("14:00", for: local) == .unavailable)
            let server = LioJourneyCanvasTests.Server()
            let journey = LioTripCanvasModel(journey: LioJourneyStore(client: server.client()))
            #expect(journey.saveTime("14:00", for: local) == .unavailable)
            let empty = try store.load()
            #expect(empty.isEmpty && server.sent.isEmpty && journey.writing == nil)
        }
    }
}
