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

extension LioRoadbookOfflineTests {
    @Test func onlyAVerifiedMatchingCopyCanBeReadAfterWithdrawal() throws {
        defer { try? FileManager.default.removeItem(at: directory) }
        let store = LioRoadbookStore(directory: directory)
        let check = LioRoadbookOffline.ArchiveCheck(directory: directory, route: book.route)
        for status in [LioRoadbookOffline.preview, .missing, .unreadable, .different] {
            #expect(status.presentation(restricted: false, checked: nil, requested: nil) == .current)
            #expect(status.presentation(restricted: true, checked: check, requested: check) == .unavailable)
        }
        let keptAt = Date(timeIntervalSince1970: 1_800_123_456)
        try store.save(book.kept(at: keptAt))
        let status = LioRoadbookOffline.read(book, store: store)
        #expect(status == .saved(keptAt))
        #expect(status.presentation(restricted: true, checked: nil, requested: check) == .unavailable)
        #expect(status.presentation(restricted: true, checked: check, requested: check) == .savedCopy)
        // The app went into the background. A return must establish that the copy is still current.
        #expect(status.presentation(restricted: true, checked: check, requested: nil) == .unavailable)
        let other = LioRoadbookOffline.ArchiveCheck(directory: directory.appendingPathComponent("other"), route: book.route)
        #expect(status.presentation(restricted: true, checked: check, requested: other) == .unavailable)
        let changed = LioRoadbookTests.roadbook(LioRoadbookTests.itinerary(stopsPerDay: 1))
        try store.save(changed)
        let reread = LioRoadbookOffline.read(book, store: store)
        #expect(reread.presentation(restricted: true, checked: check, requested: check) == .unavailable)
        #expect(reread.presentation(restricted: false, checked: nil, requested: nil) == .current)
        #expect(store.load().first?.route == changed.route)
    }

    @Test func matchingRouteWithDifferentDetailsCannotReuseTheSavedResult() throws {
        let book = LioRoadbookTests.roadbook(LioRoadbookTests.itinerary(stopsPerDay: 3))
        defer { try? FileManager.default.removeItem(at: directory) }
        let store = LioRoadbookStore(directory: directory)
        try store.save(book)
        let detail = try #require(try LioRoadbookWire.read(Data(LioRoadbookDetailTests.reply.utf8),
            asked: LioRoadbookDetailTests.places.map(\.id))["d1s2"]?.detail)
        let filled = book.with(details: ["d1s2": detail])
        #expect(filled.route == book.route && filled.details != book.details)
        let before = LioRoadbookOffline.ArchiveCheck(directory: directory, route: book.route)
        let after = LioRoadbookOffline.ArchiveCheck(directory: directory, route: filled.route)
        let saved = LioRoadbookOffline.read(book, store: store)
        #expect(saved.presentation(restricted: true, checked: before, requested: after) == .unavailable)
        let mismatch = LioRoadbookOffline.read(filled, store: store)
        #expect(mismatch.presentation(restricted: true, checked: after, requested: after) == .unavailable)
        try store.save(filled)
        let restored = LioRoadbookOffline.read(filled, store: store)
        #expect(restored.presentation(restricted: true, checked: after, requested: after) == .savedCopy)
        #expect(store.load().first?.details == filled.details)
    }
}

// #1723: suspend the writer, change what the screen may show, then deliver the old PDF.
extension LioRoadbookOfflineTests {
    private final class Session { var current = true }
    enum Change: CaseIterable { case denied, withdrawn, restored, retired, account, trip, details, closed }

    @Test(arguments: Change.allCases, [false, true])
    func aLateExportCannotOpenSharing(_ change: Change, _ kept: Bool) async throws {
        defer { try? FileManager.default.removeItem(at: directory) }
        let session = Session()
        let store = LioRoadbookStore(directory: directory.appendingPathComponent("books"), isCurrent: { session.current })
        let root = directory.appendingPathComponent("exports")
        let plan = LioPlanSummary(tripID: "trip-j-1", tripVersion: 1, source: .chat, startDate: nil, itinerary: book.itinerary)
        let original = LioRoadbook(savedPlan: plan)
        if kept { try store.save(original) }
        let sharing = LioRoadbookSharing()
        let source = try #require(LioRoadbookSharing.source(for: original, store: store, restricted: false))
        sharing.update(source)
        let began = AsyncStream<Void>.makeStream(), finish = AsyncStream<Void>.makeStream()
        let pending = sharing.export(source, store: store, root: root) { folder in
            began.continuation.finish()
            for await _ in finish.stream {}
            // Even a writer ignoring cancellation returns a file.
            return try LioRoadbookPDF.write(original, language: .chinese, to: folder)
        } failed: { Issue.record("A retired export must not report a new failure") }
        let task = try #require(pending)
        for await _ in began.stream {}
        #expect(sharing.exporting && sharing.shared(for: source) == nil)
        var next: LioRoadbookSharing.Source? = source
        switch change {
        case .denied, .withdrawn, .restored:
            let restricted = original.isWithdrawn(change == .withdrawn ? [plan.tripID] : [],
                                                  journeyAccessRefused: change != .withdrawn)
            next = LioRoadbookSharing.source(for: original, store: store, restricted: restricted)
            #expect(next == nil)
            sharing.update(next)
            if change == .restored { next = source }
        case .retired:
            session.current = false // No redraw: the completion must check the captured account itself.
        case .account:
            next = .init(directory: directory.appendingPathComponent("other"), route: original.route)
        case .trip:
            next = .init(directory: store.directory, route: book.route)
        case .details:
            let detail = LioRoadbookDetail(poiID: "fixture", content: [:], metro: [], restaurants: [])
            next = .init(directory: store.directory, route: original.with(details: ["d1s0": detail]).route)
        case .closed:
            sharing.closePDF()
        }
        sharing.update(next)
        finish.continuation.finish()
        await task.value
        #expect(!sharing.exporting && sharing.shared(for: next) == nil && sharing.shared(for: source) == nil)
        #expect(try FileManager.default.contentsOfDirectory(atPath: root.path).isEmpty)
        session.current = true
        #expect(store.load().map(\.route) == (kept ? [original.route] : []))
    }

    @Test func aNewOfflineExportSurvivesThePreviousCompletionAndCleansOnlyItsOwnFile() async throws {
        defer { try? FileManager.default.removeItem(at: directory) }
        let store = LioRoadbookStore(directory: directory.appendingPathComponent("books"))
        try store.save(book)
        let root = directory.appendingPathComponent("exports")
        try FileManager.default.createDirectory(at: root, withIntermediateDirectories: true)
        let sibling = root.appendingPathComponent("unrelated.pdf")
        try Data("untouched".utf8).write(to: sibling)
        let sharing = LioRoadbookSharing()
        let source = try #require(LioRoadbookSharing.source(for: book, store: store, restricted: false))
        let original = book
        sharing.update(source)
        let began = AsyncStream<Void>.makeStream(), finish = AsyncStream<Void>.makeStream()
        let old = sharing.export(source, store: store, root: root) { folder in
            began.continuation.finish()
            for await _ in finish.stream {}
            return try LioRoadbookPDF.write(original, language: .english, to: folder)
        } failed: { Issue.record("Stale failure") }
        let task = try #require(old)
        for await _ in began.stream {}
        sharing.update(nil)
        sharing.update(source)
        let current = sharing.export(source, store: store, root: root) { folder in
            try LioRoadbookPDF.write(original, language: .english, to: folder)
        } failed: { Issue.record("Offline export failed") }
        await current?.value
        finish.continuation.finish()
        await task.value
        let file = try #require(sharing.shared(for: source))
        #expect(try Data(contentsOf: file.url).starts(with: Data("%PDF".utf8)))
        #expect(sharing.shared(for: nil) == nil)
        sharing.closePDF()
        #expect(try FileManager.default.contentsOfDirectory(atPath: root.path) == ["unrelated.pdf"])
        #expect(try Data(contentsOf: sibling) == Data("untouched".utf8))
        #expect(store.load().first?.route == book.route)
    }

    @Test func thePosterClosesOnRestrictionAndNeverReopensItself() throws {
        let sharing = LioRoadbookSharing()
        let source = try #require(LioRoadbookSharing.source(for: book, store: nil, restricted: false))
        sharing.update(source)
        sharing.setPoster(true, for: source)
        #expect(sharing.showsPoster(for: source))
        #expect(!sharing.showsPoster(for: nil))
        sharing.update(nil)
        sharing.setPoster(true, for: source)
        sharing.update(source)
        #expect(!sharing.showsPoster(for: source))
        sharing.setPoster(true, for: source)
        sharing.update(.init(directory: directory, route: book.route))
        #expect(!sharing.showsPoster(for: source))
    }
}
