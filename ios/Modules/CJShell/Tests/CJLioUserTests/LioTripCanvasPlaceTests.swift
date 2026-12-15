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
        let binding = LioCanvasSession(root: root, home: home, plans: disk, isCurrent: { true })
        let session = try #require(binding)
        let store = try #require(LioTripCanvasStore(tripHome: home)).binding(session, source: source)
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
            let home = LioTripHomeStore(directory: store.directory, isCurrent: { true })
            let binding = LioCanvasSession(root: store.directory.deletingLastPathComponent(),
                                           home: home, plans: temporary, isCurrent: { true })
            let session = try #require(binding)
            let scoped = try #require(LioTripCanvasStore(tripHome: home)).binding(session, source: source)
            let editor = LioTripCanvasModel(plan: original, store: scoped)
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

    @Test func differentCurrentAccountWithSameBeijingTemplateIsNotAuthority() throws {
        try fixture { diskA, sourceA, store, a in
            try fixture { diskB, sourceB, _, b in
                #expect(a == b && sourceA.available && sourceB.available)
                let editor = LioTripCanvasModel(plan: a, store: store)
                let point = try #require(editor.canvas.point(slot))
                #expect(!editor.canReplace(point, using: sourceB))
                if let wrong = editor.placeForm(for: point, using: sourceB),
                   let proposed = editor.preview(wrong, destination: .templateStop("sh-001"), using: sourceB) {
                    #expect(throws: LioSavedPlansModel.PlaceChangeError.self) {
                        try editor.confirm(proposed, using: sourceB)
                    }
                }
                #expect(try diskA.load() == [a])
                #expect(try diskB.load() == [b])
            }
        }
    }

    @Test func staleDeletionChecksTheSlotBeforeItDisappears() throws {
        try fixture { _, source, store, original in
            let old = LioTripCanvasModel(plan: original, store: store)
            let active = LioTripCanvasModel(plan: original, store: store)
            try active.confirm(review(active, source), using: source)
            let revised = try #require(source.plans.first)
            old.remove(slot)
            #expect(old.saveFailed && old.canvas.point(slot)?.nameZH == "豫园")
            let reopened = LioTripCanvasModel(plan: revised, store: store)
            #expect(reopened.canvas.point(slot)?.nameZH == "豫园")
            try active.undoReplacement(using: source)
            #expect(active.canvas.point(slot)?.nameZH == "故宫博物院")
        }
    }

    @Test func undoRestoresTheCompleteLocalPointAndSurvivesAnotherSave() throws {
        try fixture { _, source, store, original in
            var local = try #require(try store.canvas(for: original.tripID))
            local.segments[0].days[0].points[1].placeID = "local-museum"
            try store.save(local)
            let editor = LioTripCanvasModel(plan: original, store: store)
            editor.edit(slot, name: "我的故宫")
            let before = editor.canvas
            let watching = LioTripCanvasModel(plan: original, store: store)
            try editor.confirm(review(editor, source), using: source)
            watching.receive(source.plans.first)
            #expect(watching.canvas.point(slot)?.nameZH == "豫园")
            try editor.undoReplacement(using: source)
            watching.receive(original)
            #expect(watching.canvas == before)
            #expect(editor.canvas == before)
            let draft = try #require(editor.timeDraft(for: slot))
            #expect(editor.saveTime("11:00", for: draft) == .saved)
            let reopened = LioTripCanvasModel(plan: original, store: store)
            var expected = try #require(before.point(slot))
            expected.time = "11:00"
            #expect(reopened.canvas.point(slot) == expected)
        }
    }

    @Test func skippedIntermediatePlanStillRetiresTimeForm() throws {
        try fixture { _, source, store, original in
            let old = LioTripCanvasModel(plan: original, store: store)
            let draft = try #require(old.timeDraft(for: slot))
            let active = LioTripCanvasModel(plan: original, store: store)
            try active.confirm(review(active, source), using: source)
            try active.undoReplacement(using: source)
            #expect(source.plans == [original])
            #expect(old.saveTime("13:00", for: draft) == .changed)
        }
    }

    @Test func unlocatedDisplayNameDoesNotLockOutTheNextReplacement() throws {
        try fixture { _, source, store, original in
            let editor = LioTripCanvasModel(plan: original, store: store)
            try editor.confirm(review(editor, source, to: .name("角楼旁")), using: source)
            editor.edit(slot, name: "碰面处")
            #expect(!editor.saveFailed && editor.canvas.point(slot)?.nameZH == "碰面处")
            let changed = try #require(source.plans.first)
            let reopened = LioTripCanvasModel(plan: changed, store: store)
            #expect(reopened.canvas.point(slot)?.nameZH == "碰面处")
            let next = try review(editor, source)
            try editor.confirm(next, using: source)
            #expect(editor.canvas.point(slot)?.nameZH == "豫园")
        }
    }

    @Test func unrelatedPlanDoesNotRevokeUndo() throws {
        try fixture { _, source, store, original in
            let editor = LioTripCanvasModel(plan: original, store: store)
            try editor.confirm(review(editor, source), using: source)
            editor.receive(LioTripCanvasTests.plan(id: "another"))
            try editor.undoReplacement(using: source)
            #expect(source.plans == [original])
        }
    }


    @Test func missingOrMismatchedSessionCannotAuthorizeAnyPhase() throws {
        try fixture { disk, source, store, original in
            let root = store.directory.deletingLastPathComponent()
            let home = LioTripHomeStore(directory: store.directory, isCurrent: { true })
            let current = LioJourneyStoreTests.Box(true)
            let binding = LioCanvasSession(root: root, home: home, plans: disk, isCurrent: { current.value })
            let paired = try #require(binding)
            let raw = try #require(LioTripCanvasStore(tripHome: home))
            let samePath = LioSavedPlans(directory: disk.directory, isCurrent: { true })
            let different = LioSavedPlansModel(store: samePath)
            let point = try #require(try store.canvas(for: original.tripID)?.point(slot))
            for unbound in [raw, store.binding(paired, source: source), raw.binding(paired, source: different)] {
                let editor = LioTripCanvasModel(plan: original, store: unbound)
                #expect(!editor.canReplace(point, using: source))
                #expect(!editor.canReplace(point, using: different))
            }
            let editor = LioTripCanvasModel(plan: original, store: raw.binding(paired, source: source))
            let form = try #require(editor.placeForm(for: point, using: source))
            #expect(editor.preview(form, destination: .name("新地点"), using: different) == nil)
            let first = try #require(editor.preview(form, destination: .name("新地点"), using: source))
            current.value = false
            #expect(throws: LioSavedPlansModel.PlaceChangeError.self) { try editor.confirm(first, using: source) }
            #expect(try disk.load() == [original])
            current.value = true
            try editor.confirm(review(editor, source), using: source)
            let changed = try disk.load()
            #expect(throws: LioSavedPlansModel.PlaceChangeError.self) { try editor.undoReplacement(using: different) }
            current.value = false
            #expect(throws: LioSavedPlansModel.PlaceChangeError.self) { try editor.undoReplacement(using: source) }
            #expect(try disk.load() == changed)
        }
    }

    @Test(arguments: [false, true])
    func replacementUndoKeepsSlotOwnership(lateReader: Bool) throws {
        try fixture { _, source, store, original in
            let editor = LioTripCanvasModel(plan: original, store: store)
            editor.edit(slot, name: "我的故宫")
            let museum = try #require(editor.canvas.point(slot))
            #expect(museum.placeID == "pl_bj_gugong")
            if !lateReader {
                let first = try #require(editor.canvas.point("bj-001"))
                let form = try #require(editor.placeForm(for: first, using: source))
                let change = try #require(editor.preview(form, destination: .templateStop("sh-002"), using: source))
                try editor.confirm(change, using: source)
            }
            let before = editor.canvas
            let prior = try #require(source.plans.first)
            try editor.confirm(review(editor, source), using: source)
            let writer = lateReader ? LioTripCanvasModel(plan: source.plans.first, store: store) : editor
            #expect(writer.canvas.point(slot)?.nameZH == "豫园")
            try editor.undoReplacement(using: source)
            if lateReader { writer.receive(prior) }
            #expect(writer.canvas.point(slot) == museum)
            #expect(writer.canvas == before)
            let draft = try #require(writer.timeDraft(for: slot))
            #expect(writer.saveTime("15:20", for: draft) == .saved)
            var expected = museum
            expected.time = "15:20"
            let reopened = LioTripCanvasModel(plan: prior, store: store)
            #expect(reopened.canvas.point(slot) == expected)
            #expect(reopened.canvas.point("bj-001") == before.point("bj-001"))
        }
    }

    @Test func oldMenuCannotDeleteReplacement() throws {
        try fixture { _, source, store, original in
            let editor = LioTripCanvasModel(plan: original, store: store)
            let watching = LioTripCanvasModel(plan: original, store: store)
            let shown = try #require(watching.canvas.point(slot))
            let generation = watching.templateGeneration
            let delayedDelete = { watching.removePresented(shown, generation: generation) }
            try editor.confirm(review(editor, source), using: source)
            let plan = try #require(source.plans.first)
            watching.receive(plan)
            #expect(watching.canvas.point(slot)?.nameZH == "豫园")
            #expect(!delayedDelete())
            #expect(!watching.removePresented(shown, generation: watching.templateGeneration))
            #expect(watching.canvas.point(slot)?.nameZH == "豫园")
            #expect(LioTripCanvasModel(plan: plan, store: store).canvas.point(slot)?.nameZH == "豫园")
            try editor.undoReplacement(using: source)
            watching.receive(original)
            #expect(watching.canvas.point(slot) == shown)
            #expect(!delayedDelete())
            #expect(watching.removePresented(shown, generation: watching.templateGeneration))
            #expect(watching.canvas.point(slot) == nil)
            watching.undo()
            #expect(watching.canvas.point(slot) == shown)
        }
    }

    private enum MenuMove: CaseIterable {
        case wish, up, down, day

        @MainActor func perform(on page: LioTripCanvasModel, point: LioTripCanvas.Point,
                                generation: UUID, target: String) -> Bool {
            page.performPresented(point, generation: generation) { id in
                switch self {
                case .wish: page.moveToWishlist(id)
                case .up: page.shift(id, by: -1)
                case .down: page.shift(id, by: 1)
                case .day: page.moveToEnd(id, ofDay: target)
                }
            }
        }
    }

    private enum Delivery: CaseIterable { case beforeRefresh, afterRefresh, skippedUndo, refreshedUndo }

    @Test(arguments: MenuMove.allCases, Delivery.allCases)
    private func delayedMenuMove(_ move: MenuMove, _ delivery: Delivery) throws {
        try fixture { disk, source, store, original in
            let editor = LioTripCanvasModel(plan: original, store: store)
            let page = LioTripCanvasModel(plan: original, store: store)
            let shown = try #require(page.canvas.point(slot))
            let generation = page.templateGeneration
            let target = page.canvas.days[1].id
            try editor.confirm(review(editor, source), using: source)
            let changed = try #require(source.plans.first)
            switch delivery {
            case .beforeRefresh: break
            case .afterRefresh: page.receive(changed)
            case .skippedUndo: try editor.undoReplacement(using: source)
            case .refreshedUndo:
                page.receive(changed)
                try editor.undoReplacement(using: source)
                page.receive(original)
            }
            let before = page.canvas
            let entry = try store.entry(for: original.tripID)
            #expect(!move.perform(on: page, point: shown, generation: generation, target: target))
            if delivery == .afterRefresh {
                let current = try #require(page.canvas.point(slot))
                #expect(current.nameZH == "豫园")
                let map = LioTripMapInput(canvas: page.mapCanvas, language: .chinese)
                #expect(map.days[0].points.first { $0.id == slot }?.name == "豫园")
                #expect(changed.itinerary.days[0].stops.first { $0.id == slot }?.place.nameZH == "豫园")
                #expect(!move.perform(on: page, point: current, generation: generation, target: target))
                #expect(!move.perform(on: page, point: shown, generation: page.templateGeneration, target: target))
            }
            #expect(page.canvas == before && !page.saveFailed && page.notice == nil)
            let after = try store.entry(for: original.tripID)
            #expect(after == entry)
            #expect(try disk.load() == source.plans)
            if delivery == .afterRefresh || delivery == .beforeRefresh {
                try editor.undoReplacement(using: source)
            }
            page.receive(original)
            #expect(page.canvas.point(slot) == shown)
            #expect(try disk.load() == [original])
        }
    }

    @Test(arguments: MenuMove.allCases)
    private func freshMenuMoveAndUndo(_ move: MenuMove) throws {
        try fixture { disk, source, store, original in
            let page = LioTripCanvasModel(plan: original, store: store)
            try page.confirm(review(page, source), using: source)
            let changed = try #require(source.plans.first)
            let before = page.canvas
            let point = try #require(before.point(slot))
            let generation = page.templateGeneration
            let target = before.days[1].id
            #expect(point.nameZH == "豫园" && point.time == "09:45")
            #expect(move.perform(on: page, point: point, generation: generation, target: target))
            switch move {
            case .wish: #expect(page.canvas.wishlist.last == point)
            case .up: #expect(page.canvas.days[0].points.first == point)
            case .down: #expect(page.canvas.days[0].points[2] == point)
            case .day: #expect(page.canvas.days[1].points.last == point)
            }
            #expect(LioTripCanvasModel(plan: changed, store: store).canvas == page.canvas)
            page.undo()
            #expect(page.canvas == before)
            #expect(!move.perform(on: page, point: point, generation: generation, target: target))
            #expect(LioTripCanvasModel(plan: changed, store: store).canvas == before)
            #expect(try disk.load() == [changed])
        }
    }

    private enum DragMove: CaseIterable { case wish, day, reorder, changedTarget }

    @Test(arguments: DragMove.allCases, Delivery.allCases)
    private func delayedDrop(_ move: DragMove, _ delivery: Delivery) throws {
        try fixture { disk, source, store, original in
            let editor = LioTripCanvasModel(plan: original, store: store)
            let page = LioTripCanvasModel(plan: original, store: store)
            let id = move == .changedTarget ? "bj-003" : slot
            let pageID = page.openDragPage()
            let point = try #require(page.canvas.point(id))
            let item = page.beginDrag(point, generation: page.templateGeneration, page: pageID)
            try editor.confirm(review(editor, source), using: source)
            let changed = try #require(source.plans.first)
            switch delivery {
            case .beforeRefresh: break
            case .afterRefresh: page.receive(changed)
            case .skippedUndo: try editor.undoReplacement(using: source)
            case .refreshedUndo:
                page.receive(changed)
                try editor.undoReplacement(using: source)
                page.receive(original)
            }
            let before = page.canvas
            let entry = try store.entry(for: original.tripID)
            let destination: LioTripCanvasModel.DropTarget
            switch move {
            case .wish: destination = .wishlist
            case .day: destination = .day(page.canvas.days[1])
            case .reorder, .changedTarget:
                let target = move == .changedTarget ? slot : "bj-003"
                destination = .point(try #require(page.canvas.point(target)))
            }
            #expect(!page.acceptDrop([item], on: destination, generation: page.templateGeneration, page: pageID))
            if delivery == .afterRefresh {
                let map = LioTripMapInput(canvas: page.mapCanvas, language: .chinese)
                let pins = map.days.flatMap { $0.points }.filter { $0.id == slot }.map { $0.name }
                let saved = try #require(try disk.load().first)
                let road = saved.itinerary.days.flatMap { $0.stops }.filter { $0.id == slot }.map { $0.place.nameZH }
                #expect(pins == ["豫园"])
                #expect(road == ["豫园"])
            }
            #expect(page.canvas == before && !page.saveFailed && page.notice == nil)
            let after = try store.entry(for: original.tripID)
            #expect(after == entry)
            #expect(try disk.load() == source.plans)
            if delivery == .afterRefresh || delivery == .beforeRefresh {
                try editor.undoReplacement(using: source)
            }
            #expect(try disk.load() == [original])
        }
    }

    @Test func dropRequiresLocalOneUseHandleAndCurrentPage() throws {
        try fixture { _, source, store, original in
            let page = LioTripCanvasModel(plan: original, store: store)
            let other = LioTripCanvasModel(plan: original, store: store)
            let opening = page.openDragPage()
            let old = page.templateGeneration
            let point = try #require(page.canvas.point(slot))
            let item = page.beginDrag(point, generation: old, page: opening)
            let encoded = try JSONEncoder().encode(item)
            let fields = try JSONDecoder().decode([String: UUID].self, from: encoded)
            #expect(Set(fields.keys) == ["token"])
            #expect(!other.acceptDrop([item], on: .wishlist, generation: other.templateGeneration, page: other.openDragPage()))
            page.closeDragPage(opening)
            #expect(!page.acceptDrop([item], on: .wishlist, generation: old, page: opening))
            let current = page.openDragPage()
            #expect(!page.acceptDrop([item], on: .wishlist, generation: old, page: current))
            let previous = page.beginDrag(point, generation: old, page: current)
            let fresh = page.beginDrag(point, generation: old, page: current)
            let decoded = try JSONDecoder().decode(LioCanvasDragItem.self, from: JSONEncoder().encode(fresh))
            #expect(!page.acceptDrop([previous], on: .wishlist, generation: old, page: current))
            #expect(!page.acceptDrop([LioCanvasDragItem()], on: .wishlist, generation: old, page: current))
            #expect(!page.acceptDrop([fresh, fresh], on: .wishlist, generation: old, page: current))
            #expect(!page.acceptDrop([fresh], on: .wishlist, generation: old, page: opening))
            #expect(page.canvas == other.canvas)
            #expect(page.acceptDrop([decoded], on: .wishlist, generation: old, page: current))
            #expect(page.canvas.wishlist.last?.id == slot)
            page.undo()
            #expect(page.canvas == other.canvas)
            #expect(!page.acceptDrop([decoded], on: .wishlist, generation: page.templateGeneration, page: current))
            #expect(source.isSaved(original))
        }
    }

    @Test func freshDragRejectsOldTargetsAndCanReorderMoveAndUndo() throws {
        try fixture { _, source, store, original in
            let page = LioTripCanvasModel(plan: original, store: store)
            let pageID = page.openDragPage()
            let old = page.templateGeneration
            let oldDay = page.canvas.days[0]
            let oldTarget = try #require(page.canvas.point(slot))
            try page.confirm(review(page, source), using: source)
            let changed = try #require(source.plans.first)
            let before = page.canvas
            let point = try #require(before.point("bj-003"))
            let target = try #require(before.point(slot))
            let stale = page.beginDrag(oldTarget, generation: old, page: pageID)
            #expect(!page.acceptDrop([stale], on: .wishlist, generation: page.templateGeneration, page: pageID))
            @MainActor func move(_ to: LioTripCanvasModel.DropTarget, generation: UUID? = nil) -> Bool {
                let current = page.templateGeneration
                let drag = page.beginDrag(point, generation: current, page: pageID)
                return page.acceptDrop([drag], on: to, generation: generation ?? current, page: pageID)
            }
            #expect(!move(.point(oldTarget)))
            #expect(!move(.day(oldDay)))
            #expect(!move(.point(target), generation: old))
            #expect(page.canvas == before && page.placeUndo != nil)
            #expect(move(.point(target)))
            #expect(page.canvas.days[0].points[1].id == point.id)
            #expect(page.canvas.days[0].points[2] == target)
            page.undo()
            #expect(page.canvas == before)
            #expect(move(.day(before.days[1])))
            #expect(page.canvas.days[1].points.last?.id == point.id)
            page.undo()
            #expect(page.canvas == before)
            #expect(move(.wishlist))
            #expect(page.canvas.wishlist.last?.id == point.id)
            let wish = try #require(page.canvas.wishlist.last)
            let drag = page.beginDrag(wish, generation: page.templateGeneration, page: pageID)
            #expect(page.acceptDrop([drag], on: .point(target), generation: page.templateGeneration, page: pageID))
            #expect(page.canvas.days[0].points[1].id == point.id && page.canvas.wishlist.isEmpty)
            #expect(LioTripCanvasModel(plan: changed, store: store).canvas == page.canvas)
        }
    }

    @Test func retiringSessionRejectsDropWithoutTouchingStorageOrUndo() throws {
        try fixture { disk, source, store, original in
            let root = store.directory.deletingLastPathComponent()
            let home = LioTripHomeStore(directory: store.directory, isCurrent: { true })
            let current = LioJourneyStoreTests.Box(true)
            let binding = LioCanvasSession(root: root, home: home, plans: disk, isCurrent: { current.value })
            let session = try #require(binding)
            let bound = try #require(LioTripCanvasStore(tripHome: home)).binding(session, source: source)
            let page = LioTripCanvasModel(plan: original, store: bound)
            let pageID = page.openDragPage()
            try page.confirm(review(page, source), using: source)
            let before = page.canvas
            let point = try #require(before.point(slot))
            let item = page.beginDrag(point, generation: page.templateGeneration, page: pageID)
            let entry = try store.entry(for: original.tripID)
            current.value = false
            #expect(!page.acceptDrop([item], on: .wishlist, generation: page.templateGeneration, page: pageID))
            #expect(page.canvas == before && page.placeUndo != nil && !page.saveFailed)
            let after = try store.entry(for: original.tripID)
            #expect(after == entry)
            #expect(try disk.load() == source.plans)
        }
    }
}
