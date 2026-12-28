/// Tools supplies the phone archive as its default. Once the host has selected a conversation,
/// use the same checked projection as Taxi. Only a deliberately kept copy can survive as an archive.
@MainActor struct LioRoadbookShelf {
    let books: [LioRoadbook]
    let archives: [LioRoadbook]

    init(kept: [LioRoadbook], candidates: [LioRoadbook], language: LioLanguage,
         fromTrips: Bool, preview: Bool, scope: LioTaxiTripPlaces.SelectedScope?,
         hadSelection: Bool, saved: LioSavedPlansModel?, missing: Set<String>, refused: Bool,
         canvasStore: LioTripCanvasStore? = nil) {
        let scoped = !preview && (scope != nil || hadSelection)
        let active: [LioRoadbook]
        if !scoped {
            active = candidates
        } else if let scope, let saved {
            let projected = scope.plans(saved).map { plan in
                LioRoadbook(savedPlan: plan, canvas: try? canvasStore?.canvas(for: plan.tripID))
            }
            // Trips already supplies its displayed order. A stale projection must not become actionable.
            active = fromTrips ? candidates.filter { item in
                item.source != .saved || projected.contains { $0.route == item.route }
            } : projected
        } else {
            active = []
        }
        let liveIDs = Set(active.map(\.id))
        archives = kept.filter {
            $0.isWithdrawn(missing, journeyAccessRefused: refused)
                || (scoped && $0.source == .saved && !$0.isSavedTemplate && !liveIDs.contains($0.id))
        }
        let restricted = Set(archives.map(\.id))
        books = LioRoadbook.library(kept: kept.filter { !restricted.contains($0.id) },
                                    candidates: active, language: language, missingDetails: missing,
                                    journeyAccessRefused: refused)
    }
}

#if os(iOS)
import SwiftUI
import UIKit

extension EnvironmentValues {
    @Entry var lioTaxiSelectedScope: LioTaxiTripPlaces.SelectedScope? = nil
    @Entry var lioMissingTripDetails: Set<String> = []
    @Entry var lioJourneyAccessRefused: Bool = false
}

/// Tools → Roadbook (#1514): roadbooks kept on this phone plus ones that can be made from trips and routes.
struct LioRoadbookLibraryView: View {
    let language: LioLanguage
    let store: LioRoadbookStore?
    /// Roadbooks that can be made now (saved trips, Lio's plans, routes). Matching kept copies include offline details.
    let candidates: [LioRoadbook]
    /// The account's saved trips (#1725): a popular route can be used as my trip from its page.
    var savedPlans: LioSavedPlansModel? = nil
    /// P05: local trip canvas store so saved-trip roadbooks and PDF exports read the current confirmed canvas.
    var canvasStore: LioTripCanvasStore? = nil
    /// #1997: given only with the trip canvas on; "Use as my trip" then makes and opens the canvas.
    var canvasUse: LioTemplateCanvasUse? = nil
    var fromOfflineAndExport = false
    @Environment(\.lioTaxiSelectedScope) private var liveScope
    @Environment(\.lioMissingTripDetails) private var missingDetails
    @Environment(\.lioJourneyAccessRefused) private var journeyAccessRefused
    @State private var kept: [LioRoadbook] = []
    @State private var readFailed = false
    @Environment(\.scenePhase) private var scenePhase
    @Environment(\.dynamicTypeSize) private var typeSize
    @Environment(\.lioRoadbookEnricher) private var injectedEnricher

    /// The host's relay, or the Debug stand-in for previews and screenshots.
    private var enricher: LioRoadbookEnricher? {
        #if DEBUG
        if LioRoadbookPreview.requested { return LioRoadbookPreview.enricher }
        #endif
        return injectedEnricher
    }

    /// Two cards per row like the Tools tab; one at accessibility text sizes.
    private var columns: [GridItem] {
        Array(repeating: GridItem(.flexible(), spacing: LioTheme.Spacing.sm, alignment: .top),
              count: typeSize.isAccessibilitySize ? 1 : 2)
    }

    @State private var hadSelection = false

    private var preview: Bool {
        #if DEBUG
        !fromOfflineAndExport && LioRoadbookPreview.requested
        #else
        false
        #endif
    }

    var body: some View {
        Group {
            if store?.isCurrent() == false {
                Text(language.pick(
                    en: "Roadbooks unavailable for this session.",
                    zh: "当前会话无法查看路书。",
                    fr: "Carnets indisponibles pour cette session.",
                    ja: "このセッションではロードブックを表示できません。",
                    ru: "Маршрутные книги недоступны в этой сессии.",
                    es: "Las guías no están disponibles en esta sesión.",
                    ko: "이 세션에서는 로드북을 볼 수 없습니다.",
                    de: "Reisehandbücher sind in dieser Sitzung nicht verfügbar."
                ))
            } else {
                content
            }
        }
        .onChange(of: liveScope != nil, initial: true) {
            if liveScope != nil { hadSelection = true }
        }
    }

    private var content: some View {
        let effectiveCanvasStore = canvasStore ?? canvasUse?.store
        let shelf = LioRoadbookShelf(kept: kept, candidates: candidates, language: language,
                                     fromTrips: fromOfflineAndExport, preview: preview,
                                     scope: liveScope, hadSelection: hadSelection, saved: savedPlans,
                                     missing: missingDetails, refused: journeyAccessRefused,
                                     canvasStore: effectiveCanvasStore)
        let books = shelf.books
        return ScrollView {
            VStack(alignment: .leading, spacing: LioTheme.Spacing.lg) {
                VStack(alignment: .leading, spacing: LioTheme.Spacing.xs) {
                    Text(language.pick(
                        en: "Only marked roadbooks are saved on this phone. Exporting a PDF doesn’t save an offline copy in the app.",
                        zh: "带有离线保存标记的路书已存到本机。导出 PDF 不会在 App 内保存离线路书。",
                        fr: "Seuls les carnets marqués sont enregistrés sur ce téléphone. Exporter un PDF n’enregistre pas de copie hors ligne dans l’app.",
                        ja: "マーク付きのロードブックのみ端末に保存されます。PDF の書き出しではアプリ内にオフライン版は保存されません。",
                        ru: "На телефоне сохраняются только отмеченные маршруты. Экспорт PDF не сохраняет офлайн-копию в приложении.",
                        es: "Solo las guías marcadas se guardan en este teléfono. Exportar un PDF no guarda una copia sin conexión en la app.",
                        ko: "표시된 로드북만 이 기기에 저장됩니다. PDF 내보내기만으로는 앱에 오프라인 사본이 저장되지 않습니다.",
                        de: "Nur markierte Reisehandbücher sind auf diesem iPhone gespeichert. Der PDF-Export speichert keine Offline-Kopie in der App."
                    ))
                    Text(LioRoadbookOfflineCopy.coldLaunchBoundary(language))
                        .font(.footnote)
                        .accessibilityIdentifier("lio.roadbook.library.cold-launch-boundary")
                }
                .foregroundStyle(LioTheme.inkSecondary)
                .fixedSize(horizontal: false, vertical: true)
                ForEach(shelf.archives) { copy in
                    NavigationLink {
                        LioRoadbookView(roadbook: copy, language: language, store: store, archiveOnly: true)
                    } label: {
                        Label(language.pick(
                            en: "View earlier offline copy",
                            zh: "查看旧离线副本",
                            fr: "Voir l’ancienne copie hors ligne",
                            ja: "以前のオフラインコピーを見る",
                            ru: "Открыть прежнюю офлайн-копию",
                            es: "Ver copia sin conexión anterior",
                            ko: "이전 오프라인 사본 보기",
                            de: "Frühere Offline-Kopie ansehen"
                        ) + " · " + copy.coverTitle(language),
                              systemImage: "clock.arrow.circlepath")
                    }
                    .accessibilityIdentifier("lio.roadbook.withdrawn.\(copy.id)")
                }
                if readFailed {
                    Label(language.pick(
                        en: "Some offline copies couldn’t be read.",
                        zh: "部分本机路书暂时打不开。",
                        fr: "Certaines copies hors ligne n’ont pas pu être ouvertes.",
                        ja: "一部のオフラインコピーを開けませんでした。",
                        ru: "Некоторые офлайн-копии не удалось открыть.",
                        es: "No se pudieron abrir algunas copias sin conexión.",
                        ko: "일부 오프라인 사본을 열 수 없습니다.",
                        de: "Einige Offline-Kopien konnten nicht geöffnet werden."
                    ),
                          systemImage: "exclamationmark.triangle")
                } else if books.isEmpty {
                    Text(language.pick(
                        en: "No roadbooks yet. Ask Lio to plan a trip in Chat, then make a roadbook from it.",
                        zh: "还没有路书。先在聊天里让 Lio 规划行程，再生成路书。",
                        fr: "Aucun carnet pour l’instant. Demandez à Lio de planifier un voyage dans le chat, puis créez un carnet.",
                        ja: "ロードブックはまだありません。チャットで Lio に旅行プランを作成してもらってからロードブックを作りましょう。",
                        ru: "Маршрутных книг пока нет. Попросите Lio составить поездку в чате, а затем создайте путеводитель.",
                        es: "Todavía no hay guías. Pídele a Lio que planifique un viaje en el chat y crea una guía a partir de él.",
                        ko: "아직 로드북이 없습니다. 채팅에서 Lio에게 여행 일정을 계획해 달라고 요청한 뒤 로드북을 만들어 보세요.",
                        de: "Noch keine Reisehandbücher. Lass Lio im Chat eine Reise planen und erstelle daraus ein Reisehandbuch."
                    ))
                        .padding(LioTheme.Spacing.md)
                        .frame(maxWidth: .infinity, alignment: .leading)
                        .lioCard(RoundedRectangle(cornerRadius: LioTheme.Radius.card))
                        .accessibilityIdentifier("lio.roadbook.empty")
                }
                if redesigned {
                    // #2696: every card with a cover, the cards of a row one height.
                    LioRoadbookLibraryGrid(books: books, columns: columns.count) { book in
                        link(book) {
                            LioRoadbookLibraryCard(roadbook: book, language: language, kept: kept.contains { $0.route == book.route })
                        }
                    }
                } else {
                    LazyVGrid(columns: columns, spacing: LioTheme.Spacing.sm) {
                        ForEach(books) { book in
                            link(book) {
                                LioRoadbookCard(roadbook: book, language: language, kept: kept.contains { $0.route == book.route })
                            }
                        }
                    }
                }
            }
            .padding(.horizontal, LioTheme.Spacing.md)
            .padding(.vertical, 18)
        }
        .foregroundStyle(LioTheme.ink)
        .modifier(LioRoadbookPageBackground(redesigned: redesigned))
        .navigationTitle((fromOfflineAndExport ? LioNaming.savedRoutes : .popularRoutes).text(language))
        .navigationBarTitleDisplayMode(.inline)
        .tint(LioTheme.vermilion)
        .onAppear(perform: reload)
        .onChange(of: scenePhase) { _, phase in if phase == .active { reload() } }
    }

    private func reload() {
        let copies = LioRoadbookCopies(store: store)
        kept = copies.books
        readFailed = copies.failure != nil
    }

    /// #2696: the R1 library (Ask Lio background, covers on every card). Off, the page is as before.
    private var redesigned: Bool { LioRedesignFlags.current[.tripHome] }

    private func link<Label: View>(_ book: LioRoadbook, @ViewBuilder label: () -> Label) -> some View {
        let effectiveCanvasStore = canvasStore ?? canvasUse?.store
        return NavigationLink {
            LioRoadbookView(roadbook: book, language: language, store: store, savedPlans: savedPlans,
                            canvasStore: effectiveCanvasStore,
                            canvasUse: canvasUse, onChange: reload, earlierCopy: book.earlierCopy(in: kept),
                            selectedScope: preview ? nil : liveScope)
                // A same-version route change must discard old detail, driver and taxi presentation state.
                .id(book.route)
                .environment(\.lioTaxiSelectedScope, preview ? nil : liveScope)
                .environment(\.lioRoadbookEnricher, enricher)
        } label: {
            label()
        }
        .buttonStyle(.plain)
        .accessibilityIdentifier("lio.roadbook.row.\(book.id)")
    }
}

/// One roadbook as a card: city, the plan's title, days and dates, and whether it is kept on this phone.
private struct LioRoadbookCard: View {
    let roadbook: LioRoadbook
    let language: LioLanguage
    let kept: Bool

    var body: some View {
        let shape = RoundedRectangle(cornerRadius: LioTheme.Radius.card)
        Group {
            if LioRedesignFlags.current[.placeImages], roadbook.source == .template, let city = roadbook.city {
                VStack(alignment: .leading, spacing: 0) {
                    LioRoadbookCover(city: city, language: language)
                    details(showCity: false)
                }
                .clipShape(shape)
            } else {
                details(showCity: true)
            }
        }
        .lioCard(shape)
        .contentShape(shape)
        .accessibilityElement(children: .combine)
    }

    private func details(showCity: Bool) -> some View {
        VStack(alignment: .leading, spacing: LioTheme.Spacing.xs) {
            HStack(alignment: .center, spacing: LioTheme.Spacing.xs) {
                Image(systemName: "book.closed")
                    .font(.title3.weight(.semibold))
                    .foregroundStyle(LioTheme.vermilion)
                    .frame(width: 36, height: 36)
                    .background(LioTheme.surfaceSunken, in: RoundedRectangle(cornerRadius: LioTheme.Radius.small))
                    .accessibilityHidden(true)
                Text(roadbook.source.title(language))
                    .font(.caption.weight(.semibold))
                    .foregroundStyle(LioTheme.inkSecondary)
                    .lineLimit(2)
            }
            if showCity {
                Text(roadbook.coverTitle(language))
                    .font(.headline)
                    .lineLimit(2)
            }
            Text(roadbook.itinerary.title)
                .font(.subheadline)
                .lineLimit(2)
            Text(roadbook.coverLine(language))
                .font(.footnote)
                .foregroundStyle(LioTheme.inkSecondary)
                .lineLimit(2)
            if kept {
                Label(language.pick(
                    en: "On this phone",
                    zh: "已离线保存",
                    fr: "Sur ce téléphone",
                    ja: "端末に保存済み",
                    ru: "На этом телефоне",
                    es: "En este teléfono",
                    ko: "이 기기에 저장됨",
                    de: "Auf diesem iPhone"
                ), systemImage: "checkmark.circle.fill")
                    .font(.footnote.weight(.semibold))
                    .foregroundStyle(LioTheme.jade)
                    .lineLimit(2)
            }
            Spacer(minLength: 0)
        }
        .fixedSize(horizontal: false, vertical: true)
        .multilineTextAlignment(.leading)
        .frame(maxWidth: .infinity, minHeight: 132, alignment: .topLeading)
        .padding(LioTheme.Spacing.md)
    }
}

/// One roadbook: cover, a day at a time split into morning / afternoon / evening, where to stay and the essentials.
struct LioRoadbookView: View {
    let roadbook: LioRoadbook
    let language: LioLanguage
    let store: LioRoadbookStore?
    /// Saved trips (#1725); a template's page offers "Use as my trip" when they can be written.
    var savedPlans: LioSavedPlansModel? = nil
    /// P05: local trip canvas store used to verify exported PDFs match the latest confirmed canvas.
    var canvasStore: LioTripCanvasStore? = nil
    /// #1997: given only with the trip canvas on; "Use as my trip" then makes and opens the canvas.
    var canvasUse: LioTemplateCanvasUse? = nil
    var onChange: () -> Void = {}
    var earlierCopy: LioRoadbook? = nil
    var archiveOnly = false
    // Keep the scope that opened this page even if a new conversation shows an identical route.
    @State var selectedScope: LioTaxiTripPlaces.SelectedScope? = nil
    @Environment(\.lioTaxiSelectedScope) private var liveScope
    @Environment(\.lioMissingTripDetails) private var missingDetails
    @Environment(\.lioJourneyAccessRefused) private var journeyAccessRefused
    private var effectiveCanvasStore: LioTripCanvasStore? { canvasStore ?? canvasUse?.store }
    private var selectionAccess: LioRoadbook.SelectionAccess {
        roadbook.selectionAccess(opened: selectedScope, current: liveScope, saved: savedPlans,
                                 canvasStore: effectiveCanvasStore)
    }

    private var readingArchive: Bool {
        archiveOnly || selectionAccess != .current
            || roadbook.isWithdrawn(missingDetails, journeyAccessRefused: journeyAccessRefused)
    }
    @State private var checkedArchive: LioRoadbookOffline.ArchiveCheck?
    private var archiveCheck: LioRoadbookOffline.ArchiveCheck? {
        guard readingArchive, scenePhase == .active, let store else { return nil }
        return .init(directory: store.directory, route: book.route)
    }
    private var presentation: LioRoadbookOffline.Presentation {
        offline.presentation(restricted: readingArchive, checked: checkedArchive, requested: archiveCheck)
    }

    private var pageTitle: String {
        switch presentation {
        case .current: book.coverTitle(language)
        case .savedCopy:
            language.pick(
                en: "Earlier offline copy",
                zh: "旧离线副本",
                fr: "Ancienne copie hors ligne",
                ja: "以前のオフラインコピー",
                ru: "Прежняя офлайн-копия",
                es: "Copia sin conexión anterior",
                ko: "이전 오프라인 사본",
                de: "Frühere Offline-Kopie"
            )
        case .unavailable:
            language.pick(
                en: "Preview unavailable",
                zh: "预览不可用",
                fr: "Aperçu indisponible",
                ja: "プレビュー不可",
                ru: "Предпросмотр недоступен",
                es: "Vista previa no disponible",
                ko: "미리보기 불가",
                de: "Vorschau nicht verfügbar"
            )
        }
    }
    @State private var replacement: LioRoadbook?
    @Environment(LioRouter.self) private var router: LioRouter?
    @State private var selectedDay: Int?
    // The existing fill task observes saves made while it is in flight.
    @State private var kept = false
    @State private var offline = LioRoadbookOffline.preview
    @Environment(\.scenePhase) private var scenePhase
    @State private var notice: String?
    @State private var sharing = LioRoadbookSharing()
    @State private var taxiPlace: LioTaxiPlace?
    @State private var driverPlace: LioRichItinerary.Place?
    @State private var filled: [String: LioRoadbookDetail] = [:]
    @State private var filling = false
    @State private var expanded: Set<String> = []
    @Environment(\.colorScheme) private var colorScheme
    @Environment(\.dynamicTypeSize) private var typeSize
    /// #2697: the outlined stop number grows with its digits, so large text stays inside the circle.
    @ScaledMetric(relativeTo: .subheadline) private var numberDiameter: CGFloat = 28
    /// Owns the fill-in task: it is cancelled only when this roadbook screen goes away for good, not when
    /// another screen (Local Support, the driver card) covers it, so a request in flight is never thrown away.
    /// It starts as nil and is made in `fill()`: the view value the task captures then only holds nil,
    /// so the task never keeps its own owner alive (#1631 review).
    @State private var filler: LioRoadbookFillTask?
    @Environment(\.lioTaxiEntry) private var taxiEntry
    #if os(iOS)
    @Environment(\.lioRoadbookEnricher) private var enricher
    #endif
    @Environment(\.accessibilityReduceMotion) private var reduceMotion

    /// #2697: the R1 look (Ask Lio background, one main action, ink rather than vermilion). Off, the page is as before.
    private var redesigned: Bool { LioRedesignFlags.current[.tripHome] }

    /// The roadbook as shown: places filled in during this visit on top of the ones it already had,
    /// reconciled with the latest confirmed canvas when reading a live saved trip (P05).
    private var reconciledState: (book: LioRoadbook, confirmedCanvas: LioTripCanvas?) {
        let base = roadbook.with(details: filled)
        guard !readingArchive, base.source == .saved, let tripID = base.savedTripID,
              let plan = savedPlans?.plans.first(where: { $0.tripID == tripID }) else {
            return (base, nil)
        }
        return base.reconciled(with: effectiveCanvasStore, plan: plan)
    }

    private var book: LioRoadbook { reconciledState.book }

    private var shareSource: LioRoadbookSharing.Source? {
        LioRoadbookSharing.source(for: book, store: store, restricted: readingArchive)
    }

    private var day: LioRichItinerary.Day? {
        book.itinerary.days.first { $0.number == selectedDay } ?? book.itinerary.days.first
    }

    var body: some View {
        Group {
            if (!archiveOnly && selectionAccess == .expired) || store?.isCurrent() == false {
                Text(language.pick(
                    en: "Roadbooks unavailable for this session.",
                    zh: "当前会话无法查看路书。",
                    fr: "Carnets indisponibles pour cette session.",
                    ja: "このセッションではロードブックを表示できません。",
                    ru: "Маршрутные книги недоступны в этой сессии.",
                    es: "Las guías no están disponibles en esta sesión.",
                    ko: "이 세션에서는 로드북을 볼 수 없습니다.",
                    de: "Reisehandbücher sind in dieser Sitzung nicht verfügbar."
                ))
            } else {
                content
            }
        }
        .onChange(of: readingArchive) {
            if readingArchive {
                filler?.task?.cancel()
                taxiPlace = nil
                driverPlace = nil
                replacement = nil
            }
        }
        .onChange(of: shareSource, initial: true) { sharing.update(shareSource) }
    }

    private var content: some View {
        ScrollView {
            VStack(alignment: .leading, spacing: LioTheme.Spacing.lg) {
                if presentation == .unavailable {
                    Label(language.pick(
                        en: "Check Trips for the latest itinerary.",
                        zh: "请前往行程页查看最新安排。",
                        fr: "Consultez Voyages pour le dernier itinéraire.",
                        ja: "最新の予定は「旅行」タブでご確認ください。",
                        ru: "Проверьте раздел «Поездки» для актуального маршрута.",
                        es: "Consulta Viajes para ver el último itinerario.",
                        ko: "최신 일정은 여행 탭에서 확인하세요.",
                        de: "Prüfe unter Reisen den aktuellen Reiseplan."
                    ),
                          systemImage: "info.circle")
                        .accessibilityIdentifier("lio.roadbook.preview.unavailable")
                    if !offline.isSaved { Text(offline.title(language)).font(.footnote) }
                } else {
                    routeHeader
                    if presentation == .current {
                        LioRoadbookOfflineCard(
                            status: offline,
                            book: book,
                            language: language,
                            onExportPDF: { export() },
                            exportingPDF: sharing.exporting
                        )
                    } else {
                        Text(offline.title(language)).font(.footnote)
                    }
                    if filling {
                        Text(language.pick(
                            en: "New details are online only until saved.",
                            zh: "新补充的详情在保存前仅供在线预览。",
                            fr: "Les nouveaux détails restent en ligne uniquement tant qu’ils ne sont pas enregistrés.",
                            ja: "新しく追加された詳細は保存するまでオンライン専用です。",
                            ru: "Новые детали доступны только онлайн до сохранения.",
                            es: "Los nuevos detalles solo estarán disponibles en línea hasta que los guardes.",
                            ko: "새로 추가된 상세 정보는 저장 전까지 온라인에서만 볼 수 있습니다.",
                            de: "Neue Details sind bis zum Speichern nur online verfügbar."
                        ))
                            .font(.footnote).foregroundStyle(LioTheme.inkSecondary)
                    }
                    if let notice {
                        Text(notice).font(.footnote).foregroundStyle(LioTheme.inkSecondary)
                            .accessibilityIdentifier("lio.roadbook.notice")
                    }
                    if book.itinerary.days.count > 1 { dayPicker }
                    if let day { dayPage(day) }
                    lodging
                    essentials
                    Text(LioRoadbook.officialNotice(language)).font(.footnote).foregroundStyle(LioTheme.inkSecondary)
                }
            }
            .padding(.horizontal, LioTheme.Spacing.md)
            .padding(.vertical, 18)
        }
        .foregroundStyle(LioTheme.ink)
        .modifier(LioRoadbookPageBackground(redesigned: redesigned))
        .navigationTitle(pageTitle)
        .navigationBarTitleDisplayMode(.inline)
        .tint(LioTheme.vermilion)
        .toolbar {
            if !readingArchive {
                ToolbarItem(placement: .topBarTrailing) {
                    Button { export() } label: {
                        Label(language.pick(
                            en: "Export PDF",
                            zh: "导出 PDF",
                            fr: "Exporter PDF",
                            ja: "PDF を書き出す",
                            ru: "Экспорт PDF",
                            es: "Exportar PDF",
                            ko: "PDF 내보내기",
                            de: "PDF exportieren"
                        ), systemImage: "square.and.arrow.up")
                    }
                    .disabled(sharing.exporting)
                    .accessibilityIdentifier("lio.roadbook.export")
                }
            }
        }
        .confirmationDialog(language.pick(
            en: "Replace the earlier offline copy?",
            zh: "替换旧离线副本？",
            fr: "Remplacer l’ancienne copie hors ligne ?",
            ja: "以前のオフラインコピーを置き換えますか？",
            ru: "Заменить прежнюю офлайн-копию?",
            es: "¿Reemplazar la copia sin conexión anterior?",
            ko: "이전 오프라인 사본을 교체할까요?",
            de: "Frühere Offline-Kopie ersetzen?"
        ),
                            isPresented: Binding(get: { replacement != nil }, set: { if !$0 { replacement = nil } }),
                            titleVisibility: .visible, presenting: replacement) { previous in
            Button(language.pick(
                en: "Replace copy",
                zh: "替换副本",
                fr: "Remplacer la copie",
                ja: "コピーを置き換える",
                ru: "Заменить копию",
                es: "Reemplazar copia",
                ko: "사본 교체",
                de: "Kopie ersetzen"
            ), role: .destructive) { keep(replacing: previous) }
            Button(language.pick(
                en: "Cancel",
                zh: "取消",
                fr: "Annuler",
                ja: "キャンセル",
                ru: "Отмена",
                es: "Cancelar",
                ko: "취소",
                de: "Abbrechen"
            ), role: .cancel) {}
        } message: { _ in
            Text(language.pick(
                en: "The earlier copy and its saved details will be replaced by this roadbook.",
                zh: "这份路书会替换旧离线副本和其中保存的详情。",
                fr: "L’ancienne copie et ses détails enregistrés seront remplacés par ce carnet.",
                ja: "以前のコピーと保存済み詳細はこのロードブックで置き換えられます。",
                ru: "Прежняя копия и её сохранённые детали будут заменены этим маршрутом.",
                es: "La copia anterior y sus detalles guardados serán reemplazados por esta guía.",
                ko: "이전 사본과 저장된 상세 정보가 이 로드북으로 교체됩니다.",
                de: "Die frühere Kopie und ihre gespeicherten Details werden durch dieses Reisehandbuch ersetzt."
            ))
        }
        .navigationDestination(isPresented: Binding(
            get: { sharing.showsPoster(for: shareSource) },
            set: { sharing.setPoster($0, for: shareSource) }
        )) {
            if sharing.showsPoster(for: shareSource) {
                LioTripPosterComposer(data: LioTripPosterData(book: book, language: language), language: language)
            }
        }
        .onAppear(perform: refreshOffline)
        .onChange(of: archiveCheck) { refreshOffline() }
        .onChange(of: scenePhase) { _, phase in if phase == .active && !readingArchive { refreshOffline() } }
        .onChange(of: filling) { _, busy in if !busy { refreshOffline() } }
        // The exported PDF may hold a saved trip: it leaves the phone only through the share sheet
        // and is removed as soon as sharing ends or the roadbook closes.
        .sheet(item: Binding(
            get: { sharing.shared(for: shareSource) },
            set: { if $0 == nil { sharing.closePDF() } }
        )) { file in
            if sharing.shared(for: shareSource)?.id == file.id {
                LioRoadbookShareSheet(items: [file.url]).ignoresSafeArea()
            }
        }
        .onDisappear { sharing.closePDF() }
        .sheet(item: $taxiPlace) { place in
            if !readingArchive, let taxiEntry {
                NavigationStack {
                    LioTaxiView(language: language, service: taxiEntry.service, tripPlaces: taxiEntry.tripPlaces,
                                recentStore: taxiEntry.recentStore, destination: place)
                }
            }
        }
        .fullScreenCover(item: Binding(get: { driverPlace.map(DriverPlace.init) }, set: { driverPlace = $0?.place })) { item in
            // The app's shared driver sign (#1550): large Chinese name and checked address, screen kept awake.
            if !readingArchive {
                LioDriverSign(language: language, nameZH: item.place.nameZH, nameEN: item.place.nameEN,
                              addressZH: LioRoadbook.driverAddress(item.place), requestZH: "请送我到这里",
                              identifierPrefix: "lio.roadbook.driver")
            }
        }
    }

    private struct DriverPlace: Identifiable {
        let place: LioRichItinerary.Place
        var id: String { place.nameZH + (place.address ?? "") }
    }

    // MARK: cover

    @ViewBuilder private var routeHeader: some View {
        if readingArchive {
            Label(language.pick(
                en: "Earlier offline copy. Addresses may have changed. Use the current trip for directions and rides.",
                zh: "这是旧离线副本，地址可能已变。请从当前行程导航或打车。",
                fr: "Ancienne copie hors ligne. Les adresses ont peut-être changé. Utilisez le voyage actuel pour les trajets et itinéraires.",
                ja: "以前のオフラインコピーです。住所が変わっている場合があります。経路案内や配車には現在の旅行をご利用ください。",
                ru: "Прежняя офлайн-копия. Адреса могли измениться. Используйте актуальную поездку для маршрутов и такси.",
                es: "Copia sin conexión anterior. Las direcciones pueden haber cambiado. Usa el viaje actual para indicaciones y trayectos.",
                ko: "이전 오프라인 사본입니다. 주소가 변경되었을 수 있으니 길찾기와 택시는 현재 일정을 이용하세요.",
                de: "Frühere Offline-Kopie. Adressen können sich geändert haben. Nutze für Navigation und Fahrten die aktuelle Reise."
            ),
                  systemImage: "clock.arrow.circlepath")
                .font(.headline).accessibilityIdentifier("lio.roadbook.archive")
            Text(book.coverTitle(language)).font(.title2.bold())
        } else {
            if redesigned { redesignedCover } else { cover }
            if let earlierCopy {
                NavigationLink {
                    LioRoadbookView(roadbook: earlierCopy, language: language, store: store, archiveOnly: true)
                } label: {
                    Label(language.pick(
                        en: "View earlier offline copy",
                        zh: "查看旧离线副本",
                        fr: "Voir l’ancienne copie hors ligne",
                        ja: "以前のオフラインコピーを見る",
                        ru: "Открыть прежнюю офлайн-копию",
                        es: "Ver copia sin conexión anterior",
                        ko: "이전 오프라인 사본 보기",
                        de: "Frühere Offline-Kopie ansehen"
                    ), systemImage: "clock.arrow.circlepath")
                }
                .accessibilityIdentifier("lio.roadbook.earlier-copy")
            }
        }
    }

    private var cover: some View {
        VStack(alignment: .leading, spacing: LioTheme.Spacing.xs) {
            Text(language.pick(
                en: "Travel roadbook",
                zh: "自由行路书",
                fr: "Carnet de voyage",
                ja: "旅のロードブック",
                ru: "Путевой маршрут",
                es: "Guía de viaje",
                ko: "여행 로드북",
                de: "Reisehandbuch"
            ))
                .font(.footnote.weight(.semibold)).foregroundStyle(LioTheme.vermilion)
            Text(book.coverTitle(language))
                .font(LioTheme.display(.largeTitle).weight(.bold))
                .accessibilityAddTraits(.isHeader)
                .accessibilityIdentifier("lio.roadbook.cover.title")
            if book.city != nil { Text(book.itinerary.title).font(.headline) }
            Text(book.coverLine(language)).font(.subheadline).foregroundStyle(LioTheme.inkSecondary)
                .accessibilityIdentifier("lio.roadbook.cover.line")
            HStack(spacing: LioTheme.Spacing.xs) {
                keepAction
                Button { export() } label: {
                    Label(language.pick(
                        en: "PDF",
                        zh: "导出 PDF",
                        fr: "PDF",
                        ja: "PDF",
                        ru: "PDF",
                        es: "PDF",
                        ko: "PDF",
                        de: "PDF"
                    ), systemImage: "doc.richtext")
                }
                .buttonStyle(LioSecondaryButtonStyle(fullWidth: false))
                .disabled(sharing.exporting)
                .accessibilityIdentifier("lio.roadbook.pdf")
                if LioRedesignFlags.current[.share] {
                    Button { sharing.setPoster(true, for: shareSource) } label: {
                        Label(LioShareCopy.poster.text(language), systemImage: "photo.on.rectangle")
                    }
                    .buttonStyle(LioSecondaryButtonStyle(fullWidth: false))
                    .accessibilityIdentifier("lio.roadbook.poster")
                }
            }
            .padding(.top, LioTheme.Spacing.xs)
            useAsTrip
            #if os(iOS)
            if enricher != nil, !book.placesToFillIn().isEmpty {
                Button { fill() } label: {
                    Label(filling
                          ? language.pick(
                              en: "Filling in…",
                              zh: "正在补充…",
                              fr: "Enrichissement…",
                              ja: "詳細を追加中…",
                              ru: "Загрузка деталей…",
                              es: "Completando…",
                              ko: "상세 정보 추가 중…",
                              de: "Wird ergänzt…"
                          )
                          : language.pick(
                              en: "Add place details",
                              zh: "补充景点信息",
                              fr: "Ajouter les détails des lieux",
                              ja: "スポット詳細を追加",
                              ru: "Добавить детали мест",
                              es: "Añadir detalles de lugares",
                              ko: "장소 상세 정보 추가",
                              de: "Ortsdetails ergänzen"
                          ), systemImage: "sparkles")
                }
                .buttonStyle(LioSecondaryButtonStyle(fullWidth: false))
                .disabled(filling)
                .accessibilityIdentifier("lio.roadbook.fill")
                Text(language.pick(
                    en: "Sends only place names and the city.",
                    zh: "只发送地点名和城市。",
                    fr: "Envoie uniquement les noms des lieux et la ville.",
                    ja: "場所名と都市名のみを送信します。",
                    ru: "Отправляются только названия мест и город.",
                    es: "Solo envía los nombres de los lugares y la ciudad.",
                    ko: "장소 이름과 도시만 전송합니다.",
                    de: "Sendet nur Ortsnamen und Stadt."
                ))
                    .font(.footnote).foregroundStyle(LioTheme.inkSecondary)
            }
            #endif
        }
        .padding(LioTheme.Spacing.md)
        .frame(maxWidth: .infinity, alignment: .leading)
        .lioCard(RoundedRectangle(cornerRadius: LioTheme.Radius.card))
    }

    /// #2697: the city photo on top, then where the route comes from, its title and dates, and one row of actions:
    /// keeping it offline is the button, the poster and filling in places sit under "More" (PDF is in the toolbar).
    private var redesignedCover: some View {
        let photo = LioRedesignFlags.current[.placeImages] ? book.city : nil
        return VStack(alignment: .leading, spacing: 0) {
            if let photo { LioRoadbookCover(city: photo, language: language) }
            VStack(alignment: .leading, spacing: LioTheme.Spacing.xs) {
                Text(book.source.title(language)).lioTypeface(.kicker).foregroundStyle(LioTheme.inkSecondary)
                Group {
                    if photo != nil {
                        Text(book.itinerary.title).lioTypeface(.section)
                    } else {
                        Text(book.coverTitle(language)).lioTypeface(.pageTitle)
                    }
                }
                .fixedSize(horizontal: false, vertical: true)
                .accessibilityAddTraits(.isHeader)
                .accessibilityIdentifier("lio.roadbook.cover.title")
                if photo == nil, book.city != nil { Text(book.itinerary.title).lioTypeface(.cardTitle) }
                Text(book.coverLine(language)).lioTypeface(.meta).foregroundStyle(LioTheme.inkSecondary)
                    .accessibilityIdentifier("lio.roadbook.cover.line")
                // At accessibility sizes the two buttons stack, so their labels are not squeezed a character a line.
                let actions = typeSize.isAccessibilitySize
                    ? AnyLayout(VStackLayout(alignment: .leading, spacing: LioTheme.Spacing.xs))
                    : AnyLayout(HStackLayout(spacing: LioTheme.Spacing.xs))
                actions {
                    keepAction
                    moreMenu
                }
                .padding(.top, LioTheme.Spacing.xs)
                useAsTrip
            }
            .padding(LioTheme.Spacing.md)
        }
        .frame(maxWidth: .infinity, alignment: .leading)
        .clipShape(RoundedRectangle(cornerRadius: LioTheme.Radius.card))
        .lioCard(RoundedRectangle(cornerRadius: LioTheme.Radius.card))
    }

    @ViewBuilder private var keepAction: some View {
        if offline.isSaved {
            Label(language.pick(
                en: "On this phone",
                zh: "已离线保存",
                fr: "Sur ce téléphone",
                ja: "端末に保存済み",
                ru: "На этом телефоне",
                es: "En este teléfono",
                ko: "이 기기에 저장됨",
                de: "Auf diesem iPhone"
            ), systemImage: "checkmark.circle.fill")
                .font(.subheadline.weight(.semibold)).foregroundStyle(LioTheme.jade)
                .frame(minHeight: 44)
                .accessibilityIdentifier("lio.roadbook.kept")
        } else if store != nil {
            Button { keep() } label: {
                Label(language.pick(
                    en: "Keep offline",
                    zh: "离线保存",
                    fr: "Garder hors ligne",
                    ja: "オフライン保存",
                    ru: "Сохранить офлайн",
                    es: "Guardar sin conexión",
                    ko: "오프라인 저장",
                    de: "Offline speichern"
                ), systemImage: "arrow.down.circle")
            }
            .buttonStyle(LioSecondaryButtonStyle(fullWidth: false))
            .accessibilityIdentifier("lio.roadbook.keep")
        }
    }

    @ViewBuilder private var moreMenu: some View {
        let poster = LioRedesignFlags.current[.share]
        let canFill = enricher != nil && !book.placesToFillIn().isEmpty
        if poster || canFill {
            Menu {
                if poster {
                    Button { sharing.setPoster(true, for: shareSource) } label: {
                        Label(LioShareCopy.poster.text(language), systemImage: "photo.on.rectangle")
                    }
                    .accessibilityIdentifier("lio.roadbook.poster")
                }
                if canFill {
                    Button { fill() } label: {
                        Text(filling
                             ? language.pick(
                                 en: "Filling in…",
                                 zh: "正在补充…",
                                 fr: "Enrichissement…",
                                 ja: "詳細を追加中…",
                                 ru: "Загрузка деталей…",
                                 es: "Completando…",
                                 ko: "상세 정보 추가 중…",
                                 de: "Wird ergänzt…"
                             )
                             : language.pick(
                                 en: "Add place details",
                                 zh: "补充景点信息",
                                 fr: "Ajouter les détails des lieux",
                                 ja: "スポット詳細を追加",
                                 ru: "Добавить детали мест",
                                 es: "Añadir detalles de lugares",
                                 ko: "장소 상세 정보 추가",
                                 de: "Ortsdetails ergänzen"
                             ))
                        Text(language.pick(
                            en: "Sends only place names and the city.",
                            zh: "只发送地点名和城市。",
                            fr: "Envoie uniquement les noms des lieux et la ville.",
                            ja: "場所名と都市名のみを送信します。",
                            ru: "Отправляются только названия мест и город.",
                            es: "Solo envía los nombres de los lugares y la ciudad.",
                            ko: "장소 이름과 도시만 전송합니다.",
                            de: "Sendet nur Ortsnamen und Stadt."
                        ))
                    }
                    .disabled(filling)
                    .accessibilityIdentifier("lio.roadbook.fill")
                }
            } label: {
                Label(language.pick(
                    en: "More",
                    zh: "更多",
                    fr: "Plus",
                    ja: "その他",
                    ru: "Ещё",
                    es: "Más",
                    ko: "더보기",
                    de: "Mehr"
                ), systemImage: "ellipsis.circle")
            }
            .buttonStyle(LioSecondaryButtonStyle(fullWidth: false))
            .accessibilityIdentifier("lio.roadbook.more")
        }
    }

    private var dayPicker: some View {
        ScrollView(.horizontal, showsIndicators: false) {
            HStack(spacing: LioTheme.Spacing.xs) {
                ForEach(book.itinerary.days) { item in
                    let selected = item.number == day?.number
                    Button {
                        withAnimation(LioTheme.Motion.animation(LioTheme.Motion.change, reduceMotion: reduceMotion)) {
                            selectedDay = item.number
                        }
                    } label: {
                        VStack(spacing: 2) {
                            Text(language.pick(
                                en: "Day \(item.number)",
                                zh: "第 \(item.number) 天",
                                fr: "Jour \(item.number)",
                                ja: "\(item.number)日目",
                                ru: "День \(item.number)",
                                es: "Día \(item.number)",
                                ko: "\(item.number)일차",
                                de: "Tag \(item.number)"
                            )).font(.subheadline.weight(.semibold))
                            if !item.area.isEmpty { Text(item.area).font(.caption).lineLimit(1) }
                        }
                        .foregroundStyle(selected && !redesigned ? LioTheme.onVermilion : LioTheme.ink)
                        .padding(.horizontal, LioTheme.Spacing.md)
                        .frame(minHeight: 48)
                        .background(dayFill(selected), in: Capsule())
                        .overlay { dayOutline(selected) }
                        .contentShape(Capsule())
                    }
                    .buttonStyle(.plain)
                    .accessibilityAddTraits(selected ? [.isSelected] : [])
                    .accessibilityIdentifier("lio.roadbook.day.\(item.number)")
                }
            }
            .padding(.vertical, 2)
        }
    }

    /// #2697: with the redesign the chosen day is a wash with a vermilion outline, not a solid vermilion pill.
    private func dayFill(_ selected: Bool) -> Color {
        guard selected else { return LioTheme.surface }
        return redesigned ? LioTheme.wash(colorScheme) : LioTheme.vermilion
    }

    @ViewBuilder private func dayOutline(_ selected: Bool) -> some View {
        if selected, redesigned {
            Capsule().stroke(LioTheme.vermilion, lineWidth: LioTheme.outlineWidth)
        } else {
            Capsule().stroke(LioTheme.hairline, lineWidth: selected ? 0 : LioTheme.outlineWidth)
        }
    }

    // MARK: a day

    private func dayPage(_ day: LioRichItinerary.Day) -> some View {
        VStack(alignment: .leading, spacing: LioTheme.Spacing.md) {
            VStack(alignment: .leading, spacing: LioTheme.Spacing.xxs) {
                Text(book.dayTitle(day, language)).font(LioTheme.display(.title2).weight(.bold))
                    .accessibilityAddTraits(.isHeader)
                let summary = [day.theme, day.area].filter { !$0.isEmpty }.joined(separator: " · ")
                if !summary.isEmpty { Text(summary).foregroundStyle(LioTheme.inkSecondary) }
            }
            let segments = LioRoadbook.segments(day)
            if segments.isEmpty {
                Text(language.pick(
                    en: "No activities planned for this day yet.",
                    zh: "这一天还没有安排。",
                    fr: "Aucune activité prévue pour cette journée.",
                    ja: "この日の予定はまだありません。",
                    ru: "На этот день пока ничего не запланировано.",
                    es: "Todavía no hay actividades previstas para este día.",
                    ko: "아직 이 날짜의 일정이 없습니다.",
                    de: "Für diesen Tag sind noch keine Aktivitäten geplant."
                ))
                    .foregroundStyle(LioTheme.inkSecondary)
            }
            ForEach(segments) { segment in
                VStack(alignment: .leading, spacing: LioTheme.Spacing.sm) {
                    Label(segment.period.title(language), systemImage: segment.period.symbol)
                        .font(.headline).foregroundStyle(redesigned ? LioTheme.ink : LioTheme.vermilion)
                        .accessibilityAddTraits(.isHeader)
                        .accessibilityIdentifier("lio.roadbook.period.\(segment.period)")
                    ForEach(segment.entries) { entry in
                        stopCard(entry)
                        if let leg = entry.legAfter {
                            Label(leg.description(language), systemImage: leg.symbol)
                                .font(.subheadline).foregroundStyle(LioTheme.inkSecondary)
                                .fixedSize(horizontal: false, vertical: true)
                                .padding(.leading, LioTheme.Spacing.md)
                                .accessibilityIdentifier("lio.roadbook.leg.\(entry.number)")
                        }
                    }
                }
            }
        }
    }

    private func stopCard(_ entry: LioRoadbookEntry) -> some View {
        let stop = entry.stop
        let address = LioRoadbook.driverAddress(stop.place)
        return VStack(alignment: .leading, spacing: LioTheme.Spacing.xs) {
            HStack(alignment: .top, spacing: LioTheme.Spacing.sm) {
                Text("\(entry.number)").font(.subheadline.weight(.bold))
                    .foregroundStyle(redesigned ? LioTheme.ink : LioTheme.onVermilion)
                    .frame(minWidth: redesigned ? numberDiameter : 28, minHeight: redesigned ? numberDiameter : 28)
                    .background(redesigned ? Color.clear : LioTheme.vermilion, in: Circle())
                    .overlay { if redesigned { Circle().stroke(LioTheme.ink, lineWidth: LioTheme.outlineWidth) } }
                    .accessibilityHidden(true)
                VStack(alignment: .leading, spacing: 2) {
                    if redesigned { stopName(stop.place) } else {
                        Text(stop.place.displayName(language)).font(.headline)
                        if language != .chinese, stop.place.nameEN != stop.place.nameZH {
                            Text(stop.place.nameZH).font(.subheadline).foregroundStyle(LioTheme.inkSecondary)
                        }
                    }
                    let meta = [stop.kind.title(language), stop.time, stop.note].compactMap { $0 }.filter { !$0.isEmpty }
                    Text(meta.joined(separator: " · ")).font(.footnote).foregroundStyle(LioTheme.inkSecondary)
                }
            }
            if !stop.text.isEmpty { Text(stop.text) }
            if let address {
                Label(address, systemImage: "mappin").font(.subheadline).textSelection(.enabled)
            } else {
                Text(language.pick(
                    en: "Suggested place — check the address before you go.",
                    zh: "地点建议，出发前请再确认地址。",
                    fr: "Lieu suggéré — vérifiez l’adresse avant de partir.",
                    ja: "おすすめスポットです。出発前に住所をご確認ください。",
                    ru: "Рекомендуемое место — уточните адрес перед выездом.",
                    es: "Lugar sugerido — comprueba la dirección antes de salir.",
                    ko: "추천 장소입니다. 출발 전 주소를 다시 확인하세요.",
                    de: "Vorgeschlagener Ort – prüfe die Adresse vor der Abfahrt."
                ))
                    .font(.footnote).foregroundStyle(LioTheme.inkSecondary)
            }
            if let tip = stop.tip, !tip.isEmpty {
                VStack(alignment: .leading, spacing: 2) {
                    Label(tip, systemImage: "exclamationmark.circle").font(.subheadline)
                    Text(language.pick(
                        en: "Check official sources",
                        zh: "以官方为准",
                        fr: "Vérifiez les sources officielles",
                        ja: "公式情報をご確認ください",
                        ru: "Проверяйте официальные источники",
                        es: "Consulta fuentes oficiales",
                        ko: "공식 정보를 확인하세요",
                        de: "Offizielle Quellen prüfen"
                    )).font(.caption).foregroundStyle(LioTheme.inkSecondary)
                }
                .padding(LioTheme.Spacing.xs)
                .frame(maxWidth: .infinity, alignment: .leading)
                .background(LioTheme.surfaceSunken, in: RoundedRectangle(cornerRadius: LioTheme.Radius.small))
            }
            // #1592: the same line the PDF carries.
            if LioAttractionBookingFeature.enabledInBuild,
               let line = LioAttractionBookingRule.roadbookLine(for: stop.place, language: language, on: .now) {
                Label(line, systemImage: "ticket")
                    .font(.subheadline)
                    .foregroundStyle(redesigned ? LioTheme.ink : LioTheme.vermilion)
                    .accessibilityIdentifier("lio.roadbook.booking.\(stop.id)")
            }
            if let detail = book.details[stop.id] {
                detailSection(detail, stopID: stop.id)
            }
            // #1740: taxi, driver card, directions and booking through the shared row and the tool router.
            if !readingArchive {
                LioPlaceActionRow(stop: stop, language: language, identifierPrefix: "lio.roadbook", compact: redesigned,
                                  roadbook: book, savedPlans: savedPlans, selectedScope: selectedScope,
                                  canvasStore: effectiveCanvasStore)
            }
        }
        .fixedSize(horizontal: false, vertical: true)
        .padding(LioTheme.Spacing.md)
        .frame(maxWidth: .infinity, alignment: .leading)
        .lioCard(RoundedRectangle(cornerRadius: LioTheme.Radius.card))
        .accessibilityIdentifier("lio.roadbook.stop.\(stop.id)")
    }

    /// #2697: Chinese on top in the stop face, the English name under it in English (spec: 中文在上、英文在下).
    @ViewBuilder private func stopName(_ place: LioRichItinerary.Place) -> some View {
        let chinese = place.nameZH.isEmpty ? place.displayName(language) : place.nameZH
        Text(chinese).lioTypeface(.hanziStop, text: chinese).fixedSize(horizontal: false, vertical: true)
        if language != .chinese, !place.nameEN.isEmpty, place.nameEN != chinese {
            Text(place.nameEN).lioTypeface(.secondary).foregroundStyle(LioTheme.inkSecondary)
        }
    }

    // MARK: place details (ROADBOOK.1)

    private func detailSection(_ detail: LioRoadbookDetail, stopID: String) -> some View {
        DisclosureGroup(isExpanded: Binding(get: { expanded.contains(stopID) },
                                            set: { if $0 { expanded.insert(stopID) } else { expanded.remove(stopID) } })) {
            VStack(alignment: .leading, spacing: LioTheme.Spacing.xs) {
                ForEach(LioRoadbookDetail.Field.allCases, id: \.self) { field in
                    VStack(alignment: .leading, spacing: 2) {
                        Text(field.title(language)).font(.footnote.weight(.semibold)).foregroundStyle(LioTheme.inkSecondary)
                        Text(detail.field(field, language)).font(.subheadline)
                    }
                    .fixedSize(horizontal: false, vertical: true)
                }
                if !detail.metro.isEmpty {
                    let sep = language.pick(en: "; ", zh: "；", fr: " ; ", ja: "、", ru: "; ", es: "; ", ko: "; ", de: "; ")
                    Label(detail.metro.map { $0.text(language) }.joined(separator: sep),
                          systemImage: "tram").font(.subheadline)
                }
                ForEach(detail.restaurants) { restaurant in
                    HStack(alignment: .top, spacing: LioTheme.Spacing.xs) {
                        VStack(alignment: .leading, spacing: 2) {
                            Text(restaurant.nameZH).font(.subheadline.weight(.semibold))
                            Text(restaurant.addressZH).font(.footnote).foregroundStyle(LioTheme.inkSecondary)
                        }
                        Spacer(minLength: 0)
                        if !readingArchive, taxiEntry != nil {
                            Button { taxiPlace = restaurant.taxiPlace } label: {
                                Image(systemName: "car.fill").frame(width: 44, height: 44)
                            }
                            .accessibilityLabel(language.pick(
                                en: LioRideFeature.enabledInBuild ? "Ride to \(restaurant.nameZH)" : "Taxi to \(restaurant.nameZH)",
                                zh: "打车去\(restaurant.nameZH)",
                                fr: "Taxi vers \(restaurant.nameZH)",
                                ja: "\(restaurant.nameZH)へ配車",
                                ru: "Такси до \(restaurant.nameZH)",
                                es: "Taxi a \(restaurant.nameZH)",
                                ko: "\(restaurant.nameZH)(으)로 택시",
                                de: "Taxi nach \(restaurant.nameZH)"
                            ))
                        }
                        if !readingArchive {
                            Button { driverPlace = restaurant.place } label: {
                                Image(systemName: "person.text.rectangle").frame(width: 44, height: 44)
                            }
                            .accessibilityLabel(language.pick(
                                en: "Show the driver",
                                zh: "给司机看",
                                fr: "Montrer au chauffeur",
                                ja: "運転手に見せる",
                                ru: "Показать водителю",
                                es: "Mostrar al conductor",
                                ko: "기사님께 보여주기",
                                de: "Fahrer zeigen"
                            ))
                        }
                    }
                }
                Text(LioRoadbook.officialNotice(language)).font(.caption).foregroundStyle(LioTheme.inkSecondary)
            }
            .padding(.top, LioTheme.Spacing.xs)
        } label: {
            Label(language.pick(
                en: "Place details",
                zh: "景点详情",
                fr: "Détails du lieu",
                ja: "スポット詳細",
                ru: "О месте",
                es: "Detalles del lugar",
                ko: "장소 상세",
                de: "Ortsdetails"
            ), systemImage: "text.book.closed").font(.subheadline.weight(.semibold))
        }
        .accessibilityIdentifier("lio.roadbook.detail.\(stopID)")
    }

    // MARK: back matter

    @ViewBuilder private var lodging: some View {
        let itinerary = book.itinerary
        if !itinerary.lodgingArea.isEmpty || !itinerary.hotels.isEmpty {
            VStack(alignment: .leading, spacing: LioTheme.Spacing.xs) {
                Label(language.pick(
                    en: "Where to stay",
                    zh: "住宿区域",
                    fr: "Où séjourner",
                    ja: "宿泊エリア",
                    ru: "Где остановиться",
                    es: "Dónde alojarse",
                    ko: "숙박 지역",
                    de: "Übernachten"
                ), systemImage: "bed.double")
                    .font(.headline).accessibilityAddTraits(.isHeader)
                if !itinerary.lodgingArea.isEmpty { Text(itinerary.lodgingArea) }
                ForEach(itinerary.hotels) { hotel in
                    VStack(alignment: .leading, spacing: 2) {
                        Text(hotel.place.displayName(language)).font(.subheadline.weight(.semibold))
                        if let note = LioRoadbook.visibleNote(hotel.note) { Text(note).font(.footnote).foregroundStyle(LioTheme.inkSecondary) }
                    }
                }
            }
            .padding(LioTheme.Spacing.md)
            .frame(maxWidth: .infinity, alignment: .leading)
            .lioCard(RoundedRectangle(cornerRadius: LioTheme.Radius.card))
        }
    }

    private var essentials: some View {
        VStack(alignment: .leading, spacing: LioTheme.Spacing.sm) {
            ForEach(LioRoadbookEssentials.sections(language)) { section in
                DisclosureGroup {
                    VStack(alignment: .leading, spacing: LioTheme.Spacing.sm) {
                        ForEach(section.items) { item in essentialItem(item) }
                        if section.id == "emergency" {
                            NavigationLink {
                                LioLocalSupportView(language: language, directory: try? LocalSupportDirectory.bundled())
                            } label: {
                                Label(language.pick(
                                    en: "Open Local Support",
                                    zh: "打开本地协助",
                                    fr: "Ouvrir l’aide locale",
                                    ja: "現地サポートを開く",
                                    ru: "Открыть местную помощь",
                                    es: "Abrir asistencia local",
                                    ko: "현지 지원 열기",
                                    de: "Hilfe vor Ort öffnen"
                                ), systemImage: "lifepreserver")
                                    .frame(minHeight: 44)
                            }
                            .accessibilityIdentifier("lio.roadbook.local-support")
                        }
                    }
                    .padding(.top, LioTheme.Spacing.xs)
                } label: {
                    Label(section.title, systemImage: section.symbol).font(.headline).foregroundStyle(LioTheme.ink)
                }
                .padding(LioTheme.Spacing.md)
                .lioCard(RoundedRectangle(cornerRadius: LioTheme.Radius.card))
                .accessibilityIdentifier("lio.roadbook.essentials.\(section.id)")
            }
        }
    }

    @ViewBuilder private func essentialItem(_ item: LioRoadbookEssentialItem) -> some View {
        VStack(alignment: .leading, spacing: 2) {
            if let phone = item.phone, let url = URL(string: "tel:" + phone) {
                Link(destination: url) {
                    Label("\(item.title)  \(phone)", systemImage: "phone.fill").font(.subheadline.weight(.semibold))
                        .frame(minHeight: 44, alignment: .leading)
                }
                .lioExternalLink()
            } else {
                Text(item.title).font(.subheadline.weight(.semibold))
            }
            if language != .chinese, let chinese = item.chinese, chinese != item.title {
                Text(chinese).font(.title3)
            }
            if let detail = item.detail { Text(detail).font(.footnote).foregroundStyle(LioTheme.inkSecondary) }
        }
        .fixedSize(horizontal: false, vertical: true)
    }

    // MARK: actions

    /// #1725: a popular route becomes the traveller's trip (its checked places, on this phone only).
    @ViewBuilder private var useAsTrip: some View {
        if roadbook.source == .template, let savedPlans, savedPlans.writable {
            if savedPlans.isSavedTemplate(roadbook) {
                HStack(spacing: LioTheme.Spacing.xs) {
                    Label(language.pick(
                        en: "Saved as my trip",
                        zh: "已用作我的行程",
                        fr: "Enregistré dans mes voyages",
                        ja: "マイ旅行として保存済み",
                        ru: "Сохранено как моя поездка",
                        es: "Guardado como mi viaje",
                        ko: "내 여행으로 저장됨",
                        de: "Als meine Reise gespeichert"
                    ), systemImage: "checkmark.circle.fill")
                        .font(.subheadline.weight(.semibold)).foregroundStyle(LioTheme.jade)
                        .frame(minHeight: 44)
                        .accessibilityIdentifier("lio.roadbook.template-saved")
                    if let canvasUse {
                        Button(LioNaming.openCanvas.text(language)) { openCanvas(canvasUse) }
                            .buttonStyle(LioSecondaryButtonStyle(fullWidth: false))
                            .accessibilityIdentifier("lio.roadbook.template-open-canvas")
                    } else if let router {
                        Button(language.pick(
                            en: "Open Trips",
                            zh: "查看行程",
                            fr: "Ouvrir Voyages",
                            ja: "旅行を開く",
                            ru: "Открыть поездки",
                            es: "Abrir Viajes",
                            ko: "여행 열기",
                            de: "Reisen öffnen"
                        )) { router.tab = .trips }
                            .buttonStyle(LioSecondaryButtonStyle(fullWidth: false))
                            .accessibilityIdentifier("lio.roadbook.template-open-trips")
                    }
                }
            } else {
                Button { useTemplate(savedPlans) } label: {
                    Label(language.pick(
                        en: "Use as my trip",
                        zh: "用作我的行程",
                        fr: "Utiliser comme mon voyage",
                        ja: "マイ旅行に使う",
                        ru: "Использовать как мою поездку",
                        es: "Usar como mi viaje",
                        ko: "내 여행으로 사용",
                        de: "Als meine Reise nutzen"
                    ), systemImage: "calendar.badge.plus")
                }
                .buttonStyle(LioSecondaryButtonStyle(fullWidth: false))
                .accessibilityIdentifier("lio.roadbook.use-template")
            }
        }
    }

    private func useTemplate(_ savedPlans: LioSavedPlansModel) {
        if savedPlans.saveTemplate(roadbook) != nil {
            notice = nil
            if let canvasUse { openCanvas(canvasUse) }
        } else {
            notice = language.pick(
                en: "Couldn’t save this route as your trip. Try again.",
                zh: "暂时无法用作我的行程，请重试。",
                fr: "Impossible d’enregistrer cet itinéraire comme votre voyage. Réessayez.",
                ja: "このルートをマイ旅行として保存できませんでした。もう一度お試しください。",
                ru: "Не удалось сохранить этот маршрут как вашу поездку. Попробуйте ещё раз.",
                es: "No se pudo guardar esta ruta como tu viaje. Inténtalo de nuevo.",
                ko: "이 경로를 내 여행으로 저장하지 못했습니다. 다시 시도해 주세요.",
                de: "Diese Route konnte nicht als deine Reise gespeichert werden. Bitte erneut versuchen."
            )
        }
    }

    /// #1997: the route becomes the trip canvas (made once; a canvas the traveller already has is kept) and opens.
    /// A canvas that could not be written still opens, from the saved route, and is kept as soon as it is changed.
    private func openCanvas(_ canvasUse: LioTemplateCanvasUse) {
        _ = try? canvasUse.store.useTemplate(roadbook, lookup: canvasUse.lookup)
        canvasUse.open(LioPlanSummary(template: roadbook).tripID)
    }

    private func refreshOffline() {
        offline = .read(book, store: store)
        checkedArchive = archiveCheck
        kept = offline.keepDetails(wasKept: kept, filling: filling)
    }

    private func keep(replacing previous: LioRoadbook? = nil) {
        guard let store, !readingArchive else { return }
        do {
            switch try book.keepOffline(in: store, replacing: previous) {
            case .confirm(let copy):
                replacement = copy
                return
            case .changed:
                notice = language.pick(
                    en: "The offline copy changed or couldn’t be read. Nothing was replaced.",
                    zh: "离线副本已更改或暂时打不开，因此未替换。",
                    fr: "La copie hors ligne a changé ou est illisible. Rien n’a été remplacé.",
                    ja: "オフラインコピーが変更されたか開けなかったため、置き換えませんでした。",
                    ru: "Офлайн-копия изменилась или не открывается. Замена не выполнена.",
                    es: "La copia sin conexión cambió o no pudo abrirse. No se reemplazó nada.",
                    ko: "오프라인 사본이 변경되었거나 열 수 없어 교체하지 않았습니다.",
                    de: "Die Offline-Kopie hat sich geändert oder ist nicht lesbar. Es wurde nichts ersetzt."
                )
            case .saved:
                notice = nil
            }
            refreshOffline()
            onChange()
        } catch {
            notice = language.pick(
                en: "Couldn’t keep this roadbook on your phone. Try again.",
                zh: "暂时无法离线保存，请重试。",
                fr: "Impossible d’enregistrer ce carnet sur votre téléphone. Réessayez.",
                ja: "このロードブックを端末に保存できませんでした。もう一度お試しください。",
                ru: "Не удалось сохранить этот маршрут на телефоне. Попробуйте ещё раз.",
                es: "No se pudo guardar esta guía en tu teléfono. Inténtalo de nuevo.",
                ko: "이 로드북을 기기에 저장하지 못했습니다. 다시 시도해 주세요.",
                de: "Dieses Reisehandbuch konnte nicht auf deinem iPhone gespeichert werden. Bitte erneut versuchen."
            )
        }
    }

    #if os(iOS)
    /// Asks the relay for every place not filled in yet, at most eight per request, and keeps the answers.
    private func fill() {
        guard !readingArchive, let enricher, !filling else { return }
        filling = true
        notice = nil
        // P1-3: capture the canvas-reconciled roadbook (`book`) rather than the initial unedited `roadbook`
        // so offline detail saves never write back deleted stops.
        let currentBook = book
        let batches = LioRoadbookWire.batches(currentBook.placesToFillIn())
        let holder = LioRoadbookFillTask()
        filler = holder
        // The task gets only these bindings and values, never `self`: through its @State storage `self`
        // reaches the holder, which would keep the task alive after the screen closes (#1631 review).
        let state = LioRoadbookFillState(filled: $filled, notice: $notice, filling: $filling, kept: $kept)
        let (store, language) = (store, language)
        holder.task = Task {
            await Self.fill(batches, enricher: enricher, roadbook: currentBook, store: store, language: language,
                            state: state)
        }
    }

    static func fill(_ batches: [[LioRoadbookPlaceQuery]], enricher: LioRoadbookEnricher,
                             roadbook: LioRoadbook, store: LioRoadbookStore?, language: LioLanguage,
                             state: LioRoadbookFillState) async {
        defer { state.filling.wrappedValue = false }
        var limited = false, missing = false, notice: String?
        for batch in batches {
            guard !Task.isCancelled else { break }
            do {
                let result = try await enricher.enrich(batch)
                guard !Task.isCancelled else { return }
                for (id, status) in result {
                    switch status {
                    case .ready(let detail): state.filled.wrappedValue[id] = detail
                    case .limited: limited = true
                    case .unavailable: missing = true
                    }
                }
            } catch let failure as LioRoadbookFailure {
                notice = failure.message(language)
                break
            } catch is CancellationError {
                break  // the screen closed or the session changed: nothing to tell
            } catch {
                notice = LioRoadbookFailure.unavailable.message(language)
                break
            }
            if limited { break }
        }
        guard !Task.isCancelled else { return }
        if notice == nil, limited { notice = LioRoadbookFailure.limited.message(language) }
        else if notice == nil, missing {
            notice = language.pick(
                en: "Some places couldn’t be filled in.",
                zh: "部分地点暂时无法补充。",
                fr: "Certains lieux n’ont pas pu être complétés.",
                ja: "一部のスポットは詳細を追加できませんでした。",
                ru: "Не удалось загрузить детали для некоторых мест.",
                es: "No se pudieron completar algunos lugares.",
                ko: "일부 장소의 상세 정보를 추가하지 못했습니다.",
                de: "Für einige Orte konnten keine Details ergänzt werden."
            )
        }
        if let notice { state.notice.wrappedValue = notice }
        if state.kept.wrappedValue, let store {
            // Keep the time the copy was first kept, not the route's own date.
            let book = roadbook.with(details: state.filled.wrappedValue)
            guard let update = LioRoadbookOffline.copyForUpdate(book, store: store) else { return }
            do {
                try store.save(update)
            } catch {
                // Same notice as a failed first keep: the copy on the phone still lacks these places.
                state.notice.wrappedValue = language.pick(
                    en: "Couldn’t keep this roadbook on your phone. Try again.",
                    zh: "暂时无法离线保存，请重试。",
                    fr: "Impossible d’enregistrer ce carnet sur votre téléphone. Réessayez.",
                    ja: "このロードブックを端末に保存できませんでした。もう一度お試しください。",
                    ru: "Не удалось сохранить этот маршрут на телефоне. Попробуйте ещё раз.",
                    es: "No se pudo guardar esta guía en tu teléfono. Inténtalo de nuevo.",
                    ko: "이 로드북을 기기에 저장하지 못했습니다. 다시 시도해 주세요.",
                    de: "Dieses Reisehandbuch konnte nicht auf deinem iPhone gespeichert werden. Bitte erneut versuchen."
                )
            }
        }
    }
    #endif

    private func export() {
        let state = reconciledState
        let exportBook = state.book
        let confirmedCanvas = state.confirmedCanvas
        let language = language
        sharing.export(shareSource, store: store) { folder in
            try await Task.detached(priority: .userInitiated) {
                try LioRoadbookPDF.writeVerified(exportBook, canvas: confirmedCanvas, language: language, to: folder)
            }.value
        } failed: {
            notice = language.pick(
                en: "Couldn’t make the PDF. Try again.",
                zh: "暂时无法生成 PDF，请重试。",
                fr: "Impossible de générer le PDF. Réessayez.",
                ja: "PDF を作成できませんでした。もう一度お試しください。",
                ru: "Не удалось создать PDF. Попробуйте ещё раз.",
                es: "No se pudo generar el PDF. Inténtalo de nuevo.",
                ko: "PDF를 생성하지 못했습니다. 다시 시도해 주세요.",
                de: "PDF konnte nicht erstellt werden. Bitte erneut versuchen."
            )
        }
    }
}

/// The system share sheet for the exported PDF (Save to Files, Print, AirDrop, Mail…).
struct LioRoadbookShareSheet: UIViewControllerRepresentable {
    let items: [Any]

    func makeUIViewController(context: Context) -> UIActivityViewController {
        UIActivityViewController(activityItems: items, applicationActivities: nil)
    }

    func updateUIViewController(_ controller: UIActivityViewController, context: Context) {}
}

/// #2697: the redesigned roadbook sits on the Ask Lio background like the other pages; off, it keeps `paper`.
private struct LioRoadbookPageBackground: ViewModifier {
    let redesigned: Bool

    func body(content: Content) -> some View {
        if redesigned {
            content.lioPage().lioNavigationBarBackground()
        } else {
            content.background(LioTheme.paper)
        }
    }
}

#if DEBUG
#Preview("Roadbook library") {
    NavigationStack {
        LioRoadbookLibraryView(language: .chinese, store: nil, candidates: LioRoadbookPreview.library(.chinese))
    }
}

#Preview("Roadbook") {
    NavigationStack {
        LioRoadbookView(roadbook: LioRoadbookPreview.beijing(.english), language: .english, store: nil)
    }
}
#endif
#endif
