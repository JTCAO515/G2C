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

    @Test func theWordsSayWhatHappensInBothLanguages() {
        #expect(LioTripCanvasNewerCopy.title(.chinese) == "Lio 更新了这趟行程" && LioTripCanvasNewerCopy.take(.english) == "Use the new version")
        #expect(LioTripCanvasNewerCopy.keep(.chinese) == "保留我的" && LioTripCanvasNewerCopy.detail(.chinese).contains("可以撤销"))
    }
}
