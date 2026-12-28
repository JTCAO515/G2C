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
                Text(language.text("Roadbooks unavailable for this session.", "当前会话无法查看路书。"))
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
                    Text(language.text("Only marked roadbooks are saved on this phone. Exporting a PDF doesn’t save an offline copy in the app.",
                                       "带有离线保存标记的路书已存到本机。导出 PDF 不会在 App 内保存离线路书。"))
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
                        Label(language.text("View earlier offline copy", "查看旧离线副本") + " · " + copy.coverTitle(language),
                              systemImage: "clock.arrow.circlepath")
                    }
                    .accessibilityIdentifier("lio.roadbook.withdrawn.\(copy.id)")
                }
                if readFailed {
                    Label(language.text("Some offline copies couldn’t be read.", "部分本机路书暂时打不开。"),
                          systemImage: "exclamationmark.triangle")
                } else if books.isEmpty {
                    Text(language.text("No roadbooks yet. Ask Lio to plan a trip in Chat, then make a roadbook from it.",
                                       "还没有路书。先在聊天里让 Lio 规划行程，再生成路书。"))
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
                Label(language.text("On this phone", "已离线保存"), systemImage: "checkmark.circle.fill")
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
        case .savedCopy: language.text("Earlier offline copy", "旧离线副本")
        case .unavailable: language.text("Preview unavailable", "预览不可用")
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
                Text(language.text("Roadbooks unavailable for this session.", "当前会话无法查看路书。"))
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
                    Label(language.text("Check Trips for the latest itinerary.", "请前往行程页查看最新安排。"),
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
                        Text(language.text("New details are online only until saved.", "新补充的详情在保存前仅供在线预览。"))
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
                        Label(language.text("Export PDF", "导出 PDF"), systemImage: "square.and.arrow.up")
                    }
                    .disabled(sharing.exporting)
                    .accessibilityIdentifier("lio.roadbook.export")
                }
            }
        }
        .confirmationDialog(language.text("Replace the earlier offline copy?", "替换旧离线副本？"),
                            isPresented: Binding(get: { replacement != nil }, set: { if !$0 { replacement = nil } }),
                            titleVisibility: .visible, presenting: replacement) { previous in
            Button(language.text("Replace copy", "替换副本"), role: .destructive) { keep(replacing: previous) }
            Button(language.text("Cancel", "取消"), role: .cancel) {}
        } message: { _ in
            Text(language.text("The earlier copy and its saved details will be replaced by this roadbook.",
                               "这份路书会替换旧离线副本和其中保存的详情。"))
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
            Label(language.text("Earlier offline copy. Addresses may have changed. Use the current trip for directions and rides.",
                                "这是旧离线副本，地址可能已变。请从当前行程导航或打车。"),
                  systemImage: "clock.arrow.circlepath")
                .font(.headline).accessibilityIdentifier("lio.roadbook.archive")
            Text(book.coverTitle(language)).font(.title2.bold())
        } else {
            if redesigned { redesignedCover } else { cover }
            if let earlierCopy {
                NavigationLink {
                    LioRoadbookView(roadbook: earlierCopy, language: language, store: store, archiveOnly: true)
                } label: {
                    Label(language.text("View earlier offline copy", "查看旧离线副本"), systemImage: "clock.arrow.circlepath")
                }
                .accessibilityIdentifier("lio.roadbook.earlier-copy")
            }
        }
    }

    private var cover: some View {
        VStack(alignment: .leading, spacing: LioTheme.Spacing.xs) {
            Text(language.text("Travel roadbook", "自由行路书"))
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
                    Label(language.text("PDF", "导出 PDF"), systemImage: "doc.richtext")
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
                    Label(filling ? language.text("Filling in…", "正在补充…")
                                  : language.text("Add place details", "补充景点信息"), systemImage: "sparkles")
                }
                .buttonStyle(LioSecondaryButtonStyle(fullWidth: false))
                .disabled(filling)
                .accessibilityIdentifier("lio.roadbook.fill")
                Text(language.text("Sends only place names and the city.", "只发送地点名和城市。"))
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
            Label(language.text("On this phone", "已离线保存"), systemImage: "checkmark.circle.fill")
                .font(.subheadline.weight(.semibold)).foregroundStyle(LioTheme.jade)
                .frame(minHeight: 44)
                .accessibilityIdentifier("lio.roadbook.kept")
        } else if store != nil {
            Button { keep() } label: {
                Label(language.text("Keep offline", "离线保存"), systemImage: "arrow.down.circle")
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
                        Text(filling ? language.text("Filling in…", "正在补充…")
                                     : language.text("Add place details", "补充景点信息"))
                        Text(language.text("Sends only place names and the city.", "只发送地点名和城市。"))
                    }
                    .disabled(filling)
                    .accessibilityIdentifier("lio.roadbook.fill")
                }
            } label: {
                Label(language.text("More", "更多"), systemImage: "ellipsis.circle")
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
                            Text(language.text("Day \(item.number)", "第 \(item.number) 天")).font(.subheadline.weight(.semibold))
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
                Text(language.text("No activities planned for this day yet.", "这一天还没有安排。"))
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
                        if language == .english, stop.place.nameEN != stop.place.nameZH {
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
                Text(language.text("Suggested place — check the address before you go.", "地点建议，出发前请再确认地址。"))
                    .font(.footnote).foregroundStyle(LioTheme.inkSecondary)
            }
            if let tip = stop.tip, !tip.isEmpty {
                VStack(alignment: .leading, spacing: 2) {
                    Label(tip, systemImage: "exclamationmark.circle").font(.subheadline)
                    Text(language.text("Check official sources", "以官方为准")).font(.caption).foregroundStyle(LioTheme.inkSecondary)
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
        if language == .english, !place.nameEN.isEmpty, place.nameEN != chinese {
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
                    Label(detail.metro.map { $0.text(language) }.joined(separator: language.text("; ", "；")),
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
                            .accessibilityLabel(language.text(LioRideFeature.enabledInBuild ? "Ride to \(restaurant.nameZH)" : "Taxi to \(restaurant.nameZH)", "打车去\(restaurant.nameZH)"))
                        }
                        if !readingArchive {
                            Button { driverPlace = restaurant.place } label: {
                                Image(systemName: "person.text.rectangle").frame(width: 44, height: 44)
                            }
                            .accessibilityLabel(language.text("Show the driver", "给司机看"))
                        }
                    }
                }
                Text(LioRoadbook.officialNotice(language)).font(.caption).foregroundStyle(LioTheme.inkSecondary)
            }
            .padding(.top, LioTheme.Spacing.xs)
        } label: {
            Label(language.text("Place details", "景点详情"), systemImage: "text.book.closed").font(.subheadline.weight(.semibold))
        }
        .accessibilityIdentifier("lio.roadbook.detail.\(stopID)")
    }

    // MARK: back matter

    @ViewBuilder private var lodging: some View {
        let itinerary = book.itinerary
        if !itinerary.lodgingArea.isEmpty || !itinerary.hotels.isEmpty {
            VStack(alignment: .leading, spacing: LioTheme.Spacing.xs) {
                Label(language.text("Where to stay", "住宿区域"), systemImage: "bed.double")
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
                                Label(language.text("Open Local Support", "打开本地协助"), systemImage: "lifepreserver")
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
            if language == .english, let chinese = item.chinese, chinese != item.title {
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
                    Label(language.text("Saved as my trip", "已用作我的行程"), systemImage: "checkmark.circle.fill")
                        .font(.subheadline.weight(.semibold)).foregroundStyle(LioTheme.jade)
                        .frame(minHeight: 44)
                        .accessibilityIdentifier("lio.roadbook.template-saved")
                    if let canvasUse {
                        Button(LioNaming.openCanvas.text(language)) { openCanvas(canvasUse) }
                            .buttonStyle(LioSecondaryButtonStyle(fullWidth: false))
                            .accessibilityIdentifier("lio.roadbook.template-open-canvas")
                    } else if let router {
                        Button(language.text("Open Trips", "查看行程")) { router.tab = .trips }
                            .buttonStyle(LioSecondaryButtonStyle(fullWidth: false))
                            .accessibilityIdentifier("lio.roadbook.template-open-trips")
                    }
                }
            } else {
                Button { useTemplate(savedPlans) } label: {
                    Label(language.text("Use as my trip", "用作我的行程"), systemImage: "calendar.badge.plus")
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
            notice = language.text("Couldn’t save this route as your trip. Try again.", "暂时无法用作我的行程，请重试。")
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
                notice = language.text("The offline copy changed or couldn’t be read. Nothing was replaced.",
                                       "离线副本已更改或暂时打不开，因此未替换。")
            case .saved:
                notice = nil
            }
            refreshOffline()
            onChange()
        } catch {
            notice = language.text("Couldn’t keep this roadbook on your phone. Try again.", "暂时无法离线保存，请重试。")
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
            notice = language.text("Some places couldn’t be filled in.", "部分地点暂时无法补充。")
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
                state.notice.wrappedValue = language.text("Couldn’t keep this roadbook on your phone. Try again.",
                                                          "暂时无法离线保存，请重试。")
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
            notice = language.text("Couldn’t make the PDF. Try again.", "暂时无法生成 PDF，请重试。")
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
