import Foundation
import Testing
@testable import CJLioUser

@MainActor struct LioTripMapDriverTests {
    private func place(_ id: String, name: String = "甲园", english: String = "Park A",
                       address: String? = "甲路", longitude: Double? = 116) -> LioTripMapPlace {
        .init(id: id, nameZH: name, nameEN: english, address: address,
              latitude: longitude == nil ? nil : 39, longitude: longitude, day: 1, number: 2, time: nil)
    }

    @Test func onlyTheExplicitlyOpenedDestinationCanBeShown() {
        let a = place("target")
        let b = place("target", name: "乙园", english: "Park B", address: "乙路", longitude: 118)
        let other = place("manual", address: "同名路", longitude: 117)
        let opened = LioTripMapDriver(opened: a, sessionIsCurrent: { true })
        #expect(opened.visible(in: [a, other], selected: a.id) == a)
        #expect(opened.visible(in: [b, other], selected: a.id) == nil)
        #expect(opened.visible(in: [], selected: a.id) == nil)
        #expect(opened.visible(in: [a, other], selected: other.id) == nil)
        #expect(opened.visible(in: [a], selected: nil) == nil)
        for changed in [place("target", address: nil, longitude: nil), place("target", longitude: 118),
                        place("target", address: "乙路"), place("target", english: "Other"), place("target", name: "乙园")] {
            #expect(opened.visible(in: [changed], selected: a.id) == nil)
        }
        let manual = LioTripMapDriver(opened: other, sessionIsCurrent: { true })
        #expect(manual.visible(in: [b, other], selected: other.id) == other)
        let reopened = LioTripMapDriver(opened: b, sessionIsCurrent: { true })
        #expect(reopened.visible(in: [b], selected: b.id) == b)
    }

    @Test func oldSessionCannotShowAnIdenticalPlace() {
        let a = place("target")
        final class Session { var isCurrent = true }
        let session = Session()
        let old = LioTripMapDriver(opened: a, sessionIsCurrent: { session.isCurrent })
        #expect(old.visible(in: [a], selected: a.id) == a)
        session.isCurrent = false
        #expect(old.visible(in: [a], selected: a.id) == nil)
    }
}

extension LioTripMapDriverTests {
    @Test(arguments: [true, false])
    func templateUndoCannotReviveAnOpenSign(withoutIntermediateRead: Bool) throws {
        let directory = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString)
        defer { try? FileManager.default.removeItem(at: directory) }
        let saved = LioSavedPlansModel(store: LioSavedPlans(directory: directory, isCurrent: { true }))
        let plan = try #require(saved.saveTemplate(LioRoadbookTemplates.beijing(.chinese)))
        let places = LioTripMapPlaces.from(itinerary: plan.itinerary)
        let a = try #require(places.first { $0.id == "bj-002" })
        let other = try #require(places.first { $0.id == "bj-001" })
        func open(_ place: LioTripMapPlace) -> LioTripMapDriver {
            LioTripMapDriver(opened: place, sessionIsCurrent: { true }, saved: saved, templateID: plan.tripID)
        }
        let old = open(a), unaffected = open(other)
        let manual = place("manual", name: a.nameZH, english: a.nameEN, address: a.address, longitude: a.longitude)
        let independent = open(manual)
        let cancelled = try #require(saved.preparePlaceChange(in: plan, stopID: a.id, to: .templateStop("sh-001")))
        saved.cancelPlaceChange(cancelled)
        #expect(throws: (any Error).self) { try saved.confirmPlaceChange(cancelled, in: plan) }
        #expect(old.visible(in: places, selected: a.id) == a)
        let change = try #require(saved.preparePlaceChange(in: plan, stopID: a.id, to: .templateStop("sh-001")))
        let updated = try saved.confirmPlaceChange(change, in: plan)
        if !withoutIntermediateRead {
            #expect(old.visible(in: places, selected: a.id) == nil)
            #expect(open(a).visible(in: places, selected: a.id) == nil)
            let b = try #require(LioTripMapPlaces.from(itinerary: updated.itinerary).first { $0.id == a.id })
            #expect(open(b).visible(in: [b], selected: b.id) == b)
        }
        let restored = try saved.undoPlaceChange(change, in: updated)
        #expect(restored == plan)
        #expect(old.visible(in: places, selected: a.id) == nil)
        #expect(open(a).visible(in: places, selected: a.id) == a)
        #expect(unaffected.visible(in: places, selected: other.id) == other)
        #expect(independent.visible(in: [manual], selected: manual.id) == manual)
    }
}

extension LioTripMapDriverTests {
    @Test func sameNameDoesNotRestoreTrustOrCrossAccounts() throws {
        let root = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString)
        defer { try? FileManager.default.removeItem(at: root) }
        let first = LioSavedPlansModel(store: LioSavedPlans(directory: root.appendingPathComponent("first"), isCurrent: { true }))
        let second = LioSavedPlansModel(store: LioSavedPlans(directory: root.appendingPathComponent("second"), isCurrent: { true }))
        let book = LioRoadbookTemplates.beijing(.chinese)
        let plan = try #require(first.saveTemplate(book))
        let copy = try #require(second.saveTemplate(book))
        let places = LioTripMapPlaces.from(itinerary: plan.itinerary)
        let a = try #require(places.first { $0.id == "bj-002" })
        let sign = LioTripMapDriver(opened: a, sessionIsCurrent: { true }, saved: first, templateID: plan.tripID)
        #expect(sign.belongs(to: first, templateID: plan.tripID))
        #expect(!sign.belongs(to: second, templateID: copy.tripID))
        #expect(!sign.belongs(to: first, templateID: "other"))
        let unrelated = try #require(second.preparePlaceChange(in: copy, stopID: a.id, to: .name(a.nameZH)))
        _ = try second.confirmPlaceChange(unrelated, in: copy)
        #expect(sign.visible(in: places, selected: a.id) == a)
        let change = try #require(first.preparePlaceChange(in: plan, stopID: a.id, to: .name(a.nameZH)))
        let typed = try first.confirmPlaceChange(change, in: plan)
        _ = try first.undoPlaceChange(change, in: typed)
        #expect(sign.visible(in: places, selected: a.id) == nil)
    }
}

extension LioTripMapDriverTests {
    @Test func manualReplacementInBothMaps() throws {
        let directory = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString)
        defer { try? FileManager.default.removeItem(at: directory) }
        let saved = LioSavedPlansModel(store: .init(directory: directory, isCurrent: { true }))
        let plan = try #require(saved.saveTemplate(LioRoadbookTemplates.beijing(.chinese)))
        let slot = "bj-002"
        func destination(_ item: LioTripMapPlace) -> LioTripMapDestination {
            .resolve(item, saved: saved, templateID: plan.tripID)
        }
        let original = LioTripMapPlaces.from(itinerary: plan.itinerary)
        let old = try #require(original.first { $0.id == slot })
        #expect(destination(old).allowsDirections)
        let change = try #require(saved.preparePlaceChange(in: plan, stopID: slot, to: .name(old.nameZH)))
        let typed = try saved.confirmPlaceChange(change, in: plan)
        let canvas = LioTripCanvasModel(plan: typed, store: nil)
        for rows in [LioTripMapPlaces.from(itinerary: typed.itinerary), LioTripMapPlaces.from(canvas: canvas.mapCanvas)] {
            let item = try #require(rows.first { $0.id == slot })
            #expect(item.coordinate == nil && item.address == nil)
            #expect(destination(item) != .unavailable)
            #expect(!destination(item).allowsDirections)
        }
        #expect(destination(old) == .unavailable)
        #expect(!destination(old).allowsDirections)
        let other = try #require(original.first { $0.id == "bj-001" })
        #expect(destination(other).allowsDirections)
        let manual = place("independent", name: old.nameZH, address: nil, longitude: nil)
        #expect(destination(manual) == .independent)
        #expect(destination(manual).allowsDirections)
        #expect(LioTripMapDestination.resolve(old, saved: nil, templateID: nil) == .independent)
        let addressOnly = LioRichItinerary.Place(nameZH: old.nameZH, nameEN: old.nameEN,
                                                 address: "甲路", matched: true, point: nil)
        #expect(LioTripMapDestination.template(addressOnly).allowsDirections)
        _ = try saved.undoPlaceChange(change, in: typed)
        #expect(destination(old).allowsDirections)
    }

    @Test func unreadableArchiveRetiresTheSign() throws {
        let directory = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString)
        defer { try? FileManager.default.removeItem(at: directory) }
        let store = LioSavedPlans(directory: directory, isCurrent: { true })
        let saved = LioSavedPlansModel(store: store)
        let book = LioRoadbookTemplates.beijing(.chinese)
        let plan = try #require(saved.saveTemplate(book))
        let places = LioTripMapPlaces.from(itinerary: plan.itinerary)
        let a = try #require(places.first { $0.id == "bj-002" })
        func open() -> LioTripMapDriver {
            LioTripMapDriver(opened: a, sessionIsCurrent: { true }, saved: saved, templateID: plan.tripID)
        }
        let old = open()
        #expect(old.visible(in: places, selected: a.id) == a)
        let archive = directory.appendingPathComponent(LioSavedPlans.fileName)
        let bytes = try Data(contentsOf: archive)
        try Data(#"{"version":999}"#.utf8).write(to: archive, options: .atomic)
        #expect(saved.saveTemplate(book) == nil)
        try #require(saved.unreadable && saved.plans == [plan])
        #expect(LioTripMapDestination.resolve(a, saved: saved, templateID: plan.tripID) == .unavailable)
        #expect(old.visible(in: places, selected: a.id) == nil)
        let duringFailure = open()
        #expect(duringFailure.visible(in: places, selected: a.id) == nil)
        try bytes.write(to: archive, options: .atomic)
        saved.save(plan)
        try #require(!saved.unreadable && saved.plans == [plan])
        #expect(old.visible(in: places, selected: a.id) == nil)
        #expect(duringFailure.visible(in: places, selected: a.id) == nil)
        #expect(open().visible(in: places, selected: a.id) == a)
        let recovered = LioSavedPlansModel(store: store)
        #expect(!old.belongs(to: recovered, templateID: plan.tripID))
        let next = LioTripMapDriver(opened: a, sessionIsCurrent: { true }, saved: recovered, templateID: plan.tripID)
        #expect(next.visible(in: places, selected: a.id) == a)
    }
}
