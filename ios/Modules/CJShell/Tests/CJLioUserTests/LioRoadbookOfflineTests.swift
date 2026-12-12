import Foundation
import SwiftUI
import Testing
@testable import CJLioUser

@MainActor struct LioRoadbookOfflineTests {
    private let directory = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString)
    private let book = LioRoadbookTests.roadbook()

    @Test func currentCopyNeedsMatchingContentAndAccount() throws {
        defer { try? FileManager.default.removeItem(at: directory) }
        let store = LioRoadbookStore(directory: directory)
        #expect(LioRoadbookOffline.read(book, store: nil) == .preview)
        #expect(LioRoadbookOffline.read(book, store: store) == .missing)
        let time = Date(timeIntervalSince1970: 1_800_123_456)
        try store.save(book.kept(at: time))
        #expect(LioRoadbookOffline.read(book, store: store) == .saved(time))
        let changed = LioRoadbookTests.roadbook(LioRoadbookTests.itinerary(stopsPerDay: 1))
        #expect(LioRoadbookOffline.read(changed, store: store) == .different)
        let inactive = LioRoadbookStore(directory: directory, isCurrent: { false })
        #expect(LioRoadbookOffline.read(book, store: inactive) == .preview)
        #expect(LioRoadbookCopies(store: inactive).books.isEmpty)
        try store.remove(book.id)
        #expect(LioRoadbookOffline.read(book, store: store) == .missing)
    }

    @Test func corruptFileDoesNotCountAsSavedOrHideOtherCopies() throws {
        defer { try? FileManager.default.removeItem(at: directory) }
        let store = LioRoadbookStore(directory: directory)
        try store.save(book)
        let file = try #require(FileManager.default.contentsOfDirectory(at: directory, includingPropertiesForKeys: nil).first)
        try Data("broken".utf8).write(to: file)
        #expect(store.contains(book.id))
        #expect(LioRoadbookOffline.read(book, store: store) == .unreadable)
        let other = LioRoadbookTests.roadbook(id: "other")
        #expect(LioRoadbookOffline.read(other, store: store) == .missing)
        try store.save(other)
        let copies = LioRoadbookCopies(store: store)
        #expect(copies.failure == .skippedFiles)
        #expect(copies.books.map(\.id) == ["other"])
    }

    @Test func coverageOnlyCountsUsableStopAddresses() {
        let stops = [LioRoadbookTests.stop("a", nil),
                     LioRoadbookTests.stop("b", nil, place: LioRoadbookTests.place("乙", "B", matched: false)),
                     LioRoadbookTests.stop("c", nil, place: LioRoadbookTests.place("丙", "C", address: " "))]
        let day = LioRichItinerary.Day(number: 1, date: nil, theme: "", area: "", stops: stops, legs: [])
        let route = LioRoadbookTests.roadbook(.init(title: "Test", undated: true, days: [day], lodgingArea: "", hotels: []))
        #expect(LioRoadbookOffline.missing.coverage(route, .english).contains("Preview · Stops with driver addresses: 1/3"))
        #expect(LioRoadbookOffline.saved(.now).coverage(route, .chinese).contains("离线行程 · 有司机可用地址的站点 1/3"))
        let empty = LioRoadbookTests.roadbook(LioRoadbookTests.itinerary(stopsPerDay: 0))
        #expect(LioRoadbookOffline.saved(.now).coverage(empty, .chinese) == "路书中没有行程站点。")
    }

    #if os(iOS)
    @MainActor @Observable fileprivate final class FillProgress {
        var filled: [String: LioRoadbookDetail] = [:]
        var kept = true
        var filling = true
        var notice: String?
    }

    @Test func foregroundRefreshBetweenBatchesKeepsAllDetails() async throws {
        defer { try? FileManager.default.removeItem(at: directory) }
        let store = LioRoadbookStore(directory: directory)
        let route = LioRoadbookTests.roadbook(LioRoadbookTests.itinerary(stopsPerDay: 3))
        try store.save(route)
        let detail = try #require(try LioRoadbookWire.read(Data(LioRoadbookDetailTests.reply.utf8),
            asked: LioRoadbookDetailTests.places.map(\.id))["d1s2"]?.detail)
        let batches = LioRoadbookWire.batches(route.placesToFillIn())
        #expect(batches.map(\.count) == [8, 1])
        let progress = FillProgress()
        let bindings = Bindable(progress)
        let state = LioRoadbookFillState(filled: bindings.filled, notice: bindings.notice,
                                         filling: bindings.filling, kept: bindings.kept)
        let enricher = LioRoadbookEnricher { batch in
            if batch.count == 1 {
                #expect(progress.filled.count == 8)
                let shown = route.with(details: progress.filled)
                let status = LioRoadbookOffline.read(shown, store: store)
                #expect(status == .different)
                progress.kept = status.keepDetails(wasKept: progress.kept, filling: progress.filling)
                #expect(progress.kept)
                #expect(!status.keepDetails(wasKept: false, filling: true))
            }
            return Dictionary(uniqueKeysWithValues: batch.map { ($0.id, .ready(detail)) })
        }
        await LioRoadbookView.fill(batches, enricher: enricher, roadbook: route, store: store,
                                   language: .chinese, state: state)
        #expect(!progress.filling && progress.notice == nil)
        let reopened = try #require(store.load().first)
        #expect(reopened.details.count == 9)
        #expect(reopened.details == progress.filled)
        #expect(reopened.createdAt == route.createdAt)
    }

    @Test func fillCannotRestoreDeletedOrOverwriteChangedCopies() throws {
        defer { try? FileManager.default.removeItem(at: directory) }
        let store = LioRoadbookStore(directory: directory)
        try store.save(book)
        let inactive = LioRoadbookStore(directory: directory, isCurrent: { false })
        #expect(LioRoadbookOffline.copyForUpdate(book, store: inactive) == nil)
        try store.save(LioRoadbookTests.roadbook(LioRoadbookTests.itinerary(stopsPerDay: 1)))
        #expect(LioRoadbookOffline.copyForUpdate(book, store: store) == nil)
        try store.remove(book.id)
        #expect(LioRoadbookOffline.copyForUpdate(book, store: store) == nil)
    }

    @Test func rendersOfflineCardInBothLanguages() {
        for language in [LioLanguage.chinese, .english] {
            for status in [LioRoadbookOffline.missing, .preview, .unreadable, .different, .saved(.now)] {
                let card = LioRoadbookOfflineCard(status: status, book: book, language: language)
                let renderer = ImageRenderer(content: card.frame(width: 320))
                #expect(renderer.uiImage != nil)
            }
        }
    }
    #endif
}
