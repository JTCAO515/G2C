import Foundation
import SwiftUI

/// Only the account store can establish that a copy is readable. A route or PDF is not evidence.
@MainActor struct LioRoadbookCopies {
    let books: [LioRoadbook]
    enum Failure { case skippedFiles, directory }
    let failure: Failure?

    init(store: LioRoadbookStore?) {
        guard let store, store.isCurrent() else {
            books = []
            failure = nil
            return
        }
        books = store.load()
        // load() deliberately skips unreadable archives, including ones with no remaining preview.
        do {
            let files = try FileManager.default.contentsOfDirectory(at: store.directory, includingPropertiesForKeys: nil)
            failure = files.filter { $0.pathExtension == "json" }.count > books.count ? .skippedFiles : nil
        } catch CocoaError.fileReadNoSuchFile {
            failure = nil
        } catch {
            failure = .directory
        }
    }
}

enum LioRoadbookOffline: Equatable {
    case preview, missing, unreadable, different, saved(Date)

    @MainActor static func read(_ book: LioRoadbook, store: LioRoadbookStore?) -> Self {
        guard let store, store.isCurrent() else { return .preview }
        let copies = LioRoadbookCopies(store: store)
        guard let copy = copies.books.first(where: { $0.id == book.id }) else {
            return store.contains(book.id) || copies.failure == .directory ? .unreadable : .missing
        }
        guard sameRoute(copy, book), copy.details == book.details else { return .different }
        return .saved(copy.createdAt)
    }

    private static func sameRoute(_ copy: LioRoadbook, _ book: LioRoadbook) -> Bool {
        copy.itinerary == book.itinerary && copy.source == book.source && copy.city == book.city
    }

    /// Recheck when the account folder, route or details change, even for the same trip version.
    struct ArchiveCheck: Equatable {
        let directory: URL
        let route: LioRoadbook.Route

        static func == (lhs: Self, rhs: Self) -> Bool {
            lhs.directory == rhs.directory && lhs.route == rhs.route && lhs.route.book.details == rhs.route.book.details
        }
    }

    enum Presentation { case current, savedCopy, unavailable }

    func presentation(restricted: Bool, checked: ArchiveCheck?, requested: ArchiveCheck?) -> Presentation {
        guard restricted else { return .current }
        guard isSaved, let checked, checked == requested else { return .unavailable }
        return .savedCopy
    }

    /// A foreground refresh can see details from an unfinished batch that are not on disk yet.
    func keepDetails(wasKept: Bool, filling: Bool) -> Bool {
        isSaved || (filling && wasKept && self == .different)
    }

    /// Only extend an existing, readable copy. Never recreate a removed copy or replace other edits.
    @MainActor static func copyForUpdate(_ book: LioRoadbook, store: LioRoadbookStore) -> LioRoadbook? {
        guard let copy = store.load().first(where: { $0.id == book.id }),
              sameRoute(copy, book),
              copy.details.allSatisfy({ book.details[$0.key] == $0.value }) else { return nil }
        return book.kept(at: copy.createdAt)
    }

    var isSaved: Bool {
        if case .saved = self { return true }
        return false
    }

    func title(_ language: LioLanguage) -> String {
        switch self {
        case .preview: language.text("Preview only · Offline saving unavailable", "仅供预览 · 当前无法离线保存")
        case .missing: language.text("Preview · Not saved offline", "预览 · 路书尚未离线保存")
        case .unreadable: language.text("Couldn’t verify an offline copy", "暂时打不开本机副本")
        case .different: language.text("This version isn’t saved offline", "本机副本与当前版本不同")
        case .saved(let date):
            language.text("Saved on this phone · ", "本机保存于 ") + date.formatted(date: .abbreviated, time: .shortened)
        }
    }

    func coverage(_ book: LioRoadbook, _ language: LioLanguage) -> String {
        let stops = book.itinerary.days.flatMap(\.stops)
        guard !stops.isEmpty else { return language.text("No itinerary stops.", "路书中没有行程站点。") }
        let count = stops.filter {
            guard let address = LioRoadbook.driverAddress($0.place) else { return false }
            return !address.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty
        }.count
        let prefix = isSaved ? language.text("Offline itinerary", "离线行程") : language.text("Preview", "预览")
        return prefix + language.text(" · Stops with driver addresses: \(count)/\(stops.count)",
                                      " · 有司机可用地址的站点 \(count)/\(stops.count)")
    }
}

#if os(iOS)
struct LioRoadbookOfflineCard: View {
    let status: LioRoadbookOffline
    let book: LioRoadbook
    let language: LioLanguage

    var body: some View {
        VStack(alignment: .leading, spacing: LioTheme.Spacing.xs) {
            Label(status.title(language), systemImage: status.isSaved ? "checkmark.circle" : "info.circle")
                .font(.subheadline.weight(.semibold))
            Text(status.coverage(book, language))
            Text(language.text("Only this route is covered. Check hotel addresses and offline translation separately. Adding place details requires internet.",
                               "仅限本条路线。酒店地址和离线翻译需另行核对。补充地点详情需要联网。"))
                .foregroundStyle(LioTheme.inkSecondary)
        }
        .font(.footnote)
        .fixedSize(horizontal: false, vertical: true)
        .padding(LioTheme.Spacing.md)
        .frame(maxWidth: .infinity, alignment: .leading)
        .lioCard(RoundedRectangle(cornerRadius: LioTheme.Radius.card))
        .accessibilityElement(children: .combine)
        .accessibilityIdentifier("lio.roadbook.offline")
    }
}
#endif
