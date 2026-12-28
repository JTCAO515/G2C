import Foundation
import Observation
import OSLog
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
        /// A live preview can be exported without a store. Archive verification always requires one.
        let directory: URL?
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

/// One screen's PDF and poster. The source can disappear and come back unchanged during a single export.
@MainActor @Observable final class LioRoadbookSharing {
    typealias Source = LioRoadbookOffline.ArchiveCheck

    static func source(for book: LioRoadbook, store: LioRoadbookStore?, restricted: Bool) -> Source? {
        guard !restricted, store?.isCurrent() != false else { return nil }
        return Source(directory: store?.directory, route: book.route)
    }

    struct File: Identifiable {
        let url: URL
        let directory: URL
        var id: URL { url }
    }

    private var source: Source?
    private var pending: UUID?
    private var file: File?
    var exporting: Bool { pending != nil }
    private var composingPoster = false

    func setPoster(_ presented: Bool, for current: Source?) {
        composingPoster = presented && current != nil && current == source
    }

    func showsPoster(for current: Source?) -> Bool {
        composingPoster && current != nil && current == source
    }

    func update(_ next: Source?) {
        guard next != source else { return }
        closePDF()
        composingPoster = false
        source = next
    }

    func shared(for current: Source?) -> File? {
        guard let current, current == source else { return nil }
        return file
    }

    func closePDF() {
        pending = nil
        if let file { Self.remove(file.directory) }
        file = nil
    }

    /// Invalidate synchronously. A detached writer may finish even after cancellation, so its own
    /// directory is cleaned after it returns. It cannot overwrite or remove a newer export.
    @discardableResult
    func export(_ current: Source?, store: LioRoadbookStore?, root: URL = LioRoadbookPDF.exportDirectory,
                write: @escaping @Sendable (URL) async throws -> URL,
                failed: @escaping @MainActor () -> Void) -> Task<Void, Never>? {
        guard let current, current == source, store?.isCurrent() != false, !exporting, file == nil else { return nil }
        let id = UUID()
        pending = id
        let directory = root.appendingPathComponent(id.uuidString, isDirectory: true)
        return Task {
            defer {
                if pending == id { pending = nil }
                if file?.directory != directory { Self.remove(directory) }
            }
            @MainActor func stillCurrent() -> Bool {
                pending == id && source == current && store?.isCurrent() != false && !Task.isCancelled
            }
            guard stillCurrent() else { return }
            do {
                let url = try await write(directory)
                guard stillCurrent() else { return }
                file = File(url: url, directory: directory)
            } catch {
                if stillCurrent() { failed() }
            }
        }
    }

    private static func remove(_ directory: URL) {
        do {
            try FileManager.default.removeItem(at: directory)
        } catch CocoaError.fileNoSuchFile {
            // Invalidated before the writer created its folder.
        } catch {
            Logger().error("Could not remove the temporary roadbook export.")
        }
    }
}

/// P04: Honest 7-language disclosure of the offline cold-launch verification boundary and
/// direct recommendation to export a local PDF to the system Files app.
enum LioRoadbookOfflineCopy {
    static func coldLaunchBoundary(_ language: LioLanguage) -> String {
        LioTripLocaleCopy.pick(
            language,
            en: "If you force-close and reopen the app while offline, an internet connection is required to verify your account. Export a local PDF and save it to the Files app so you can always open it offline.",
            zh: "如果彻底关闭 App 后在断网状态下重新打开，需要联网核验账号安全；建议提前导出本地 PDF 存至系统「文件」App，确保断网随时可看。",
            fr: "Si vous fermez complètement l’app et la rouvrez hors ligne, une connexion est requise pour vérifier votre compte. Exportez un PDF local et enregistrez-le dans l’app Fichiers pour y accéder sans réseau.",
            ja: "アプリを完全終了したあとオフラインで再起動すると、アカウント確認のため通信が必要です。オフラインでも確実に閲覧できるよう、ローカル PDF を書き出して「ファイル」アプリに保存しておくことをおすすめします。",
            ru: "Если полностью закрыть приложение и снова открыть его без сети, потребуется интернет для проверки аккаунта. Экспортируйте локальный PDF и сохраните его в приложение «Файлы» для гарантированного офлайн-доступа.",
            es: "Si cierras por completo la app y la vuelves a abrir sin conexión, necesitarás internet para verificar tu cuenta. Exporta un PDF local y guárdalo en la app Archivos para tenerlo siempre disponible sin conexión.",
            ko: "앱을 완전히 종료한 뒤 오프라인에서 다시 열면 계정 확인을 위해 인터넷 연결이 필요합니다. 오프라인에서도 언제든 볼 수 있도록 로컬 PDF를 내보내 ‘파일’ 앱에 저장해 두세요."
        )
    }

    static func exportPDFToFiles(_ language: LioLanguage) -> String {
        LioTripLocaleCopy.pick(
            language,
            en: "Export PDF to Files",
            zh: "导出 PDF 存至「文件」",
            fr: "Exporter le PDF vers Fichiers",
            ja: "PDF を「ファイル」に保存",
            ru: "Экспортировать PDF в «Файлы»",
            es: "Exportar PDF a Archivos",
            ko: "PDF를 ‘파일’에 저장"
        )
    }
}

#if os(iOS)
struct LioRoadbookOfflineCard: View {
    let status: LioRoadbookOffline
    let book: LioRoadbook
    let language: LioLanguage
    var onExportPDF: (() -> Void)? = nil
    var exportingPDF = false

    var body: some View {
        VStack(alignment: .leading, spacing: LioTheme.Spacing.xs) {
            Label(status.title(language), systemImage: status.isSaved ? "checkmark.circle" : "info.circle")
                .font(.subheadline.weight(.semibold))
            Text(status.coverage(book, language))
            Text(language.text("Only this route is covered. Check hotel addresses and offline translation separately. Adding place details requires internet.",
                               "仅限本条路线。酒店地址和离线翻译需另行核对。补充地点详情需要联网。"))
                .foregroundStyle(LioTheme.inkSecondary)
            Text(LioRoadbookOfflineCopy.coldLaunchBoundary(language))
                .foregroundStyle(LioTheme.inkSecondary)
                .accessibilityIdentifier("lio.roadbook.offline.cold-launch-boundary")
            if let onExportPDF {
                Button(action: onExportPDF) {
                    Label(LioRoadbookOfflineCopy.exportPDFToFiles(language), systemImage: "doc.richtext")
                }
                .buttonStyle(LioSecondaryButtonStyle(fullWidth: false))
                .disabled(exportingPDF)
                .accessibilityIdentifier("lio.roadbook.offline.export-pdf")
            }
        }
        .font(.footnote)
        .fixedSize(horizontal: false, vertical: true)
        .padding(LioTheme.Spacing.md)
        .frame(maxWidth: .infinity, alignment: .leading)
        .lioCard(RoundedRectangle(cornerRadius: LioTheme.Radius.card))
        .accessibilityElement(children: onExportPDF == nil ? .combine : .contain)
        .accessibilityIdentifier("lio.roadbook.offline")
    }
}
#endif
