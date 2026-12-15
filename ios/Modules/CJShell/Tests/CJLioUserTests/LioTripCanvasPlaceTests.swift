import Foundation
import Testing
@testable import CJLioUser

@MainActor struct LioTripCanvasPlaceTests {
    private let slot = "bj-002"

    private func fixture(_ run: (LioSavedPlans, LioSavedPlansModel, LioTripCanvasStore, LioPlanSummary) throws -> Void) throws {
        let root = FileManager.default.temporaryDirectory.appendingPathComponent("canvas-place-" + UUID().uuidString)
        defer {
            do { try FileManager.default.removeItem(at: root) }
            catch { Issue.record("Could not clean up test folder: \(error)") }
        }
        let disk = LioSavedPlans(directory: LioSavedPlans.storageDirectory(inMessageDirectory: root), isCurrent: { true })
        let source = LioSavedPlansModel(store: disk)
        let home = LioTripHomeStore(directory: LioTripHomeStore.storageDirectory(inMessageDirectory: root), isCurrent: { true })
        let store = try #require(LioTripCanvasStore(tripHome: home))
        let route = LioRoadbookTemplates.beijing(.chinese)
        let original = try #require(source.saveTemplate(route))
        _ = try store.useTemplate(route)
        try run(disk, source, store, original)
    }

    private func review(_ model: LioTripCanvasModel, _ source: LioSavedPlansModel,
                        to destination: LioSavedPlansModel.Destination = .templateStop("sh-001")) throws -> LioTripCanvasModel.PlaceReview {
        let point = try #require(model.canvas.point(slot))
        let form = try #require(model.placeForm(for: point, using: source))
        return try #require(model.preview(form, destination: destination, using: source))
    }

    @Test func cancelConfirmReceiveAndUndo() throws {
        try fixture { disk, source, store, original in
            let model = LioTripCanvasModel(plan: original, store: store)
            model.shift(slot, by: 1)
            model.edit(slot, time: .some("午后"))
            model.addWish("公园")
            let previous = model.canvas
            let current = LioTripCanvasModel(plan: original, store: store)
            let t = try #require(current.timeDraft(for: slot))
            let added = try #require(current.stopDraft(for: current.canvas.days[1]))
            let cancelled = try review(model, source)
            cancelled.cancel()
            #expect(throws: LioSavedPlansModel.PlaceChangeError.self) { try model.confirm(cancelled, using: source) }
            #expect(try disk.load() == [original])
            #expect(model.canvas == previous && model.placeUndo == nil)
            let edit = try review(model, source)
            #expect(edit.change.before.place.nameZH == "故宫博物院" && edit.change.after.place.nameZH == "豫园")
            try model.confirm(edit, using: source)
            let plan = try #require(source.plans.first)
            current.receive(plan)
            let reopened = LioTripCanvasModel(plan: plan, store: store)
            for editor in [model, current, reopened] {
                #expect(editor.canvas.days.map { $0.points.map(\.id) } == previous.days.map { $0.points.map(\.id) })
                #expect(editor.canvas.point(slot)?.time == "午后" && editor.canvas.wishlist == previous.wishlist)
                #expect(editor.mapCanvas.point(slot)?.nameZH == "豫园")
                #expect(editor.mapCanvas.point(slot)?.address == "福佑路168号")
                #expect(editor.mapCanvas.legs.allSatisfy { $0.fromID != slot && $0.toID != slot })
            }
            #expect(try disk.load() == [plan])
            #expect(throws: LioSavedPlansModel.PlaceChangeError.self) { try model.confirm(edit, using: source) }
            try model.undoReplacement(using: source)
            current.receive(original)
            #expect(model.canvas.point(slot)?.nameZH == "故宫博物院" && model.canvas.point(slot)?.time == "午后")
            #expect(model.canvas.wishlist == previous.wishlist && model.placeUndo == nil)
            #expect(current.saveTime("18:00", for: t) == .changed)
            #expect(current.addStop(added, name: "晚餐", time: "") == .changed)
            #expect(try disk.load() == [original])
            #expect(throws: LioSavedPlansModel.PlaceChangeError.self) { try model.undoReplacement(using: source) }
        }
    }

    @Test(arguments: [false, true]) func staleWriterCannotReintroduceTheOldPlace(_ wish: Bool) throws {
        try fixture { disk, source, store, original in
            let editor = LioTripCanvasModel(plan: original, store: store)
            let time = try #require(editor.timeDraft(for: slot))
            let draft = try #require(source.preparePlaceChange(in: original, stopID: slot, to: .templateStop("sh-001")))
            let updated = try source.confirmPlaceChange(draft, in: original)
            let fresh = LioTripCanvasModel(plan: updated, store: store)
            if wish {
                fresh.edit(slot, time: .some("14:00"))
                let library = LioPlaceRepository(data: Data(#"{"places":[{"id":"pl_test","name_zh":"公园","name_en":"Park","category":"attraction"}]}"#.utf8))
                let park = try #require(library.place(id: "pl_test"))
                #expect(store.addWish(park, plan: original) == .failed)
                let stored = try store.canvas(for: original.tripID)
                #expect(stored?.point(slot)?.nameZH == "豫园" && stored?.point(slot)?.time == "14:00")
                #expect(store.addWish(park, plan: updated) == .added)
            } else {
                let prior = try store.canvas(for: original.tripID)
                #expect(editor.saveTime("13:40", for: time) == .notSaved)
                #expect(editor.mapCanvas.point(slot)?.nameZH == "豫园")
                #expect(try store.canvas(for: original.tripID) == prior)
                let next = try #require(editor.timeDraft(for: slot))
                #expect(editor.saveTime("13:40", for: next) == .saved)
                editor.undo()
                #expect(editor.mapCanvas.point(slot)?.nameZH == "豫园" && editor.canvas.point(slot)?.time == "09:45")
            }
            #expect(try disk.load() == [updated])
        }
    }

    @Test func noNameInferenceOrCrossSessionConfirmation() throws {
        try fixture { disk, source, store, original in
            let editor = LioTripCanvasModel(plan: original, store: store)
            let typed = try review(editor, source, to: .name("故宫博物院"))
            let second = LioSavedPlansModel(store: disk)
            #expect(throws: LioSavedPlansModel.PlaceChangeError.self) { try editor.confirm(typed, using: second) }
            #expect(try disk.load() == [original])
            let proposed = try review(editor, source, to: .name("故宫博物院"))
            try editor.confirm(proposed, using: source)
            let changed = try #require(editor.canvas.point(slot))
            #expect(changed.coordinate == nil && changed.address == nil && changed.placeID == nil)
            let chat = LioTripCanvasModel(plan: LioTripCanvasTests.plan(), store: store)
            let point = try #require(chat.canvas.point("a"))
            #expect(!chat.canReplace(point, using: source))
        }
    }

    @Test func unknownReceiptDoesNotOfferAReplayOrTheOldDestination() throws {
        try fixture { disk, _, store, original in
            let file = disk.directory.appendingPathComponent(LioSavedPlans.fileName)
            let bytes = try Data(contentsOf: file)
            let temporary = LioSavedPlans(directory: disk.directory, isCurrent: { (try? Data(contentsOf: file)) == bytes })
            let source = LioSavedPlansModel(store: temporary)
            let editor = LioTripCanvasModel(plan: original, store: store)
            let change = try review(editor, source)
            do {
                try editor.confirm(change, using: source)
                Issue.record("Lost readback cannot grant a receipt")
            } catch LioSavedPlansModel.PlaceChangeError.readBackRequired {}
            #expect(editor.sourceUnavailable && editor.mapCanvas.isEmpty && editor.placeUndo == nil)
            let committed = try Data(contentsOf: file)
            #expect(throws: LioSavedPlansModel.PlaceChangeError.self) { try editor.confirm(change, using: source) }
            let verified = try disk.load()
            let current = try #require(verified.first)
            editor.receive(current)
            #expect(editor.mapCanvas.point(slot)?.nameZH == "豫园")
            #expect(try Data(contentsOf: file) == committed)
        }
    }

    @Test func oldReviewDoesNotSurviveAnInterveningWriteOrItsUndo() throws {
        try fixture { disk, source, store, original in
            let model = LioTripCanvasModel(plan: original, store: store)
            let stale = try review(model, source)
            model.shift(slot, by: 1)
            model.undo()
            #expect(throws: LioSavedPlansModel.PlaceChangeError.self) { try model.confirm(stale, using: source) }
            let concurrent = try review(model, source)
            let other = LioTripCanvasModel(plan: original, store: store)
            other.addWish("想去")
            #expect(throws: LioSavedPlansModel.PlaceChangeError.self) { try model.confirm(concurrent, using: source) }
            #expect(try disk.load() == [original])
            #expect(try store.canvas(for: original.tripID) == other.canvas)
        }
    }
}
