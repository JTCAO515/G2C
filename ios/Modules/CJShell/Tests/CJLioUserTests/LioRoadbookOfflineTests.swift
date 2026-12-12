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
