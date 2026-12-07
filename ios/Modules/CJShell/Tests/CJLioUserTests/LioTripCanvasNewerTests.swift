import Foundation
import Testing
@testable import CJLioUser

/// #2332: a newer version of the plan after the traveller changed the canvas on the phone.
@MainActor struct LioTripCanvasNewerTests {
    private func plan(_ version: Int64, id: String = "trip-1") -> LioPlanSummary { LioTripCanvasTests.plan(version: version, id: id) }

    private func store() -> (LioTripCanvasStore, URL) {
        let directory = FileManager.default.temporaryDirectory.appendingPathComponent("trip-canvas-newer-" + UUID().uuidString)
        return (LioTripCanvasStore(directory: directory, isCurrent: { true }), directory)
    }

    @Test func removingAPointOrAddingADayCountsAsAChangeOnThePhone() {
        var removed = LioTripCanvas(plan: plan(1))
        #expect(!removed.hasLocalChanges && removed.changedOnPhone == nil)
        removed.remove("d")
        #expect(!removed.hasUserEdits && removed.hasLocalChanges, "a removal leaves no user point behind")
        #expect(LioTripCanvas.resolved(stored: removed, plan: plan(2)) == removed, "so the removed point does not come back")
        var day = LioTripCanvas(plan: plan(1))
        day.addDay()
        #expect(day.hasLocalChanges && LioTripCanvas.resolved(stored: day, plan: plan(2)) == day)
        var nothing = LioTripCanvas(plan: plan(1))
        nothing.remove("missing")
        nothing.move("a", toDay: "day-1", at: 0)
        #expect(!nothing.hasLocalChanges, "a change that does nothing is not one")
        #expect(LioTripCanvas.resolved(stored: nothing, plan: plan(2)).sourceVersion == 2)
    }

    @Test func aFileWrittenBeforeTheMarkReadsAsBeforeAndWritesItBack() throws {
        var canvas = LioTripCanvas(plan: plan(1))
        canvas.move("c", toDay: "day-1", at: 0)
        var json = try #require(try JSONSerialization.jsonObject(with: JSONEncoder().encode(canvas)) as? [String: Any])
        #expect(json["changedOnPhone"] as? Bool == true)
        json.removeValue(forKey: "changedOnPhone")
        let old = try JSONDecoder().decode(LioTripCanvas.self, from: JSONSerialization.data(withJSONObject: json))
        #expect(old.changedOnPhone == nil && old.hasLocalChanges, "an older file still counts its user points")
        let untouched = try JSONDecoder().decode(LioTripCanvas.self, from: JSONEncoder().encode(LioTripCanvas(plan: plan(1))))
        #expect(untouched.changedOnPhone == nil && !untouched.hasLocalChanges)
    }

    @Test func theNewerVersionIsOfferedTakenAndUndone() throws {
        let (store, directory) = store()
        defer { try? FileManager.default.removeItem(at: directory) }
        let first = LioTripCanvasModel(plan: plan(1), store: store)
        #expect(first.newerPlan == nil)
        first.remove("a")
        let model = LioTripCanvasModel(plan: plan(2), store: store)
        #expect(model.canvas.point("a") == nil && model.canvas.sourceVersion == 1, "the traveller's canvas is shown")
        #expect(model.newerPlan?.tripVersion == 2 && !model.canUndo)
        model.takeNewer()
        #expect(model.canvas.point("a") != nil && model.canvas.sourceVersion == 2 && model.newerPlan == nil)
        #expect(model.notice?.kind == .newerTaken && model.notice?.text(.chinese) == "已换成 Lio 的新版本" && model.canUndo)
        #expect(try store.canvas(for: "trip-1")?.sourceVersion == 2, "the switch reached the file")
        model.undo()
        #expect(model.canvas.point("a") == nil && model.newerPlan?.tripVersion == 2, "undo brings back the changes and the offer")
        #expect(try store.canvas(for: "trip-1")?.sourceVersion == 1)
    }

    @Test func keepingMineStopsThisOfferUntilALaterVersion() throws {
        let (store, directory) = store()
        defer { try? FileManager.default.removeItem(at: directory) }
        LioTripCanvasModel(plan: plan(1), store: store).remove("a")
        let model = LioTripCanvasModel(plan: plan(2), store: store)
        model.keepMine()
        #expect(model.newerPlan == nil && model.canvas.point("a") == nil && model.canvas.sourceVersion == 2)
        #expect(model.notice?.kind == .newerDeclined && model.notice?.text(.english) == "Kept your version")
        #expect(LioTripCanvasModel(plan: plan(2), store: store).newerPlan == nil, "reopening does not ask again")
        let later = LioTripCanvasModel(plan: plan(3), store: store)
        #expect(later.newerPlan?.tripVersion == 3 && later.canvas.point("a") == nil)
    }

    @Test func aNewerVersionArrivingWhileOpenReplacesAnUntouchedCanvasAndIsOfferedForAChangedOne() {
        let untouched = LioTripCanvasModel(plan: plan(1), store: nil)
        untouched.receive(plan(2))
        #expect(untouched.canvas.sourceVersion == 2 && untouched.newerPlan == nil && !untouched.canUndo)
        untouched.receive(plan(1))
        #expect(untouched.canvas.sourceVersion == 2, "an older copy is ignored")
        untouched.receive(plan(5, id: "other"))
        #expect(untouched.canvas.tripID == "trip-1" && untouched.newerPlan == nil, "another trip is ignored")

        let changed = LioTripCanvasModel(plan: plan(1), store: nil)
        changed.remove("a")
        changed.receive(plan(2))
        #expect(changed.canvas.point("a") == nil && changed.newerPlan?.tripVersion == 2 && changed.canUndo)
        changed.receive(nil)
        #expect(changed.newerPlan?.tripVersion == 2)
    }

    /// #2427: a changed canvas switched to the newer version, on a phone that keeps it.
    private func switched() -> (LioTripCanvasStore, URL) {
        let (store, directory) = store()
        LioTripCanvasModel(plan: plan(1), store: store).remove("a")
        LioTripCanvasModel(plan: plan(2), store: store).takeNewer()
        return (store, directory)
    }

    @Test func theSwitchToTheNewerVersionCanStillBeUndoneAfterTheScreenWasLeft() throws {
        let (store, directory) = switched()
        defer { try? FileManager.default.removeItem(at: directory) }
        #expect(try store.entry(for: "trip-1").undo?.point("a") == nil, "the traveller's canvas is kept on the phone")
        let reopened = LioTripCanvasModel(plan: plan(2), store: store)
        #expect(reopened.canvas.point("a") != nil && reopened.canvas.sourceVersion == 2 && reopened.newerPlan == nil)
        #expect(reopened.canUndo && reopened.notice?.kind == .newerTaken, "the bar is back with its undo")
        reopened.undo()
        #expect(reopened.canvas.point("a") == nil && reopened.newerPlan?.tripVersion == 2, "the changes and the offer are back")
        #expect(try store.entry(for: "trip-1").undo == nil)
        let again = LioTripCanvasModel(plan: plan(2), store: store)
        #expect(!again.canUndo && again.notice == nil && again.canvas.point("a") == nil, "an undo is used once")
    }

    @Test func theKeptUndoEndsWithTheNextChangeTheBarClosingOrALaterVersion() throws {
        let (edited, editedDirectory) = switched()
        defer { try? FileManager.default.removeItem(at: editedDirectory) }
        LioTripCanvasModel(plan: plan(2), store: edited).remove("b")
        let afterEdit = LioTripCanvasModel(plan: plan(2), store: edited)
        #expect(try edited.entry(for: "trip-1").undo == nil && afterEdit.notice == nil && !afterEdit.canUndo)
        #expect(afterEdit.canvas.point("a") != nil && afterEdit.canvas.point("b") == nil, "the next change stands")

        let (closed, closedDirectory) = switched()
        defer { try? FileManager.default.removeItem(at: closedDirectory) }
        LioTripCanvasModel(plan: plan(2), store: closed).dismissNotice()
        #expect(try closed.entry(for: "trip-1").undo == nil && !LioTripCanvasModel(plan: plan(2), store: closed).canUndo)

        let (later, laterDirectory) = switched()
        defer { try? FileManager.default.removeItem(at: laterDirectory) }
        let replaced = LioTripCanvasModel(plan: plan(3), store: later)
        #expect(replaced.canvas.sourceVersion == 3 && !replaced.canUndo && replaced.notice == nil,
                "a later version replaced the switched canvas, so its undo would bring back an older trip")
        let open = LioTripCanvasModel(plan: plan(2), store: later)
        open.receive(plan(3))
        #expect(open.canvas.sourceVersion == 3 && !open.canUndo)
    }

    @Test func aKeptUndoStaysWithItsTripAndLeavesWithIt() throws {
        let (store, directory) = switched()
        defer { try? FileManager.default.removeItem(at: directory) }
        LioTripCanvasModel(plan: plan(1, id: "trip-2"), store: store).remove("a")
        #expect(try store.entry(for: "trip-1").undo != nil, "another trip's change keeps this trip's undo")
        #expect(try store.entry(for: "trip-2").undo == nil)
        try store.remove("trip-1")
        #expect(try store.entry(for: "trip-1").undo == nil && store.load().map(\.tripID) == ["trip-2"])
        let file = directory.appendingPathComponent(LioTripCanvasStore.fileName)
        let json = try #require(try JSONSerialization.jsonObject(with: Data(contentsOf: file)) as? [String: Any])
        #expect(json["undo"] == nil, "no undo left, no key written")
    }

    @Test func aKeptUndoThatCannotBeReadCostsOnlyTheUndo() throws {
        let (store, directory) = switched()
        defer { try? FileManager.default.removeItem(at: directory) }
        let file = directory.appendingPathComponent(LioTripCanvasStore.fileName)
        for broken: Any in [["tripID": "trip-1"], [["tripID": "trip-1", "canvas": "nope"]]] {
            var json = try #require(try JSONSerialization.jsonObject(with: Data(contentsOf: file)) as? [String: Any])
            json["undo"] = broken
            try JSONSerialization.data(withJSONObject: json).write(to: file)
            let entry = try store.entry(for: "trip-1")
            #expect(entry.canvas?.sourceVersion == 2 && entry.undo == nil, "the canvas still reads")
            LioTripCanvasModel(plan: plan(2), store: store).remove("b")
            #expect(try !FileManager.default.fileExists(atPath: directory.appendingPathComponent(LioTripCanvasStore.damagedCopyNames[0]).path),
                    "not counted as a damaged file")
        }
    }

    @Test func theWordsSayWhatHappensInBothLanguages() {
        #expect(LioTripCanvasNewerCopy.title(.chinese) == "Lio 更新了这趟行程" && LioTripCanvasNewerCopy.take(.english) == "Use the new version")
        #expect(LioTripCanvasNewerCopy.keep(.chinese) == "保留我的" && LioTripCanvasNewerCopy.detail(.chinese).contains("可以撤销"))
    }
}
