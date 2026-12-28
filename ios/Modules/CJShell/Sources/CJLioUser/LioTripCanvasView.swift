#if os(iOS)
import SwiftUI

extension LioCanvasDragItem: Transferable {
    static var transferRepresentation: some TransferRepresentation {
        CodableRepresentation(contentType: .data).visibility(.ownProcess)
    }
}

extension EnvironmentValues {
    @Entry var lioCanvasSession: LioCanvasSession? = nil
}

public extension View {
    @MainActor func lioCanvasSession(root: URL, home: LioTripHomeStore, plans: LioSavedPlans,
                                     isCurrent: @escaping @MainActor () -> Bool) -> some View {
        environment(\.lioCanvasSession, LioCanvasSession(root: root, home: home, plans: plans, isCurrent: isCurrent))
    }
}

/// #1995 (T-2): the trip canvas screen behind `G2CTripCanvasEnabled`. It reads the canvas model on first show, so the
/// trip home's frequent redraws never reread the file.
struct LioTripCanvasScreen: View {
    let language: LioLanguage
    /// The trip this canvas follows (the saved plan); nil shows a canvas of its own with only "want to go" and days to add.
    let plan: LioPlanSummary?
    let store: LioTripCanvasStore?
    var openChat: (() -> Void)?
    /// The map view's place (#1996 / T-3). Nil shows a placeholder where it will go; the timeline never depends on it.
    var map: ((LioTripCanvas) -> AnyView)?
    /// #2010: the label's own switch. With it off the canvas is exactly what it was.
    var memoryLabelEnabled = LioTripMemoryLabelFeature.enabledInBuild
    var canvasEnabled = LioTripCanvasFeature.enabledInBuild
    /// When embedded inside Trips → Itinerary, the host owns the ScrollView, navigation chrome,
    /// top overview header, and optional top-level `LioTripChangeSection`.
    var embedded = false
    /// Optional change board owned by the host (`Itinerary`) so stop rows highlight touched stops
    /// without duplicating `LioTripChangeSection`.
    var externalChanges: LioTripChangeBoard? = nil
    /// False when the host renders `LioTripChangeSection` above the canvas.
    var showsChangeSection = true
    /// False when the host provides its own top-level `Today / Itinerary / Map` switcher.
    var showsModePicker = true
    /// Phase 2 Itinerary layered inputs (only used when `embedded == true`).
    var todayDayNumber: Int? = nil
    var savedHotel: LioStayHotel? = nil
    var fixedItems: [LioTripsFixedItemStatus] = []
    var itineraryHotels: [LioRichItinerary.Hotel] = []
    var arrivalNumber: String? = nil
    var tripArrivalDate: LioTripDay? = nil
    var tripDepartureDate: LioTripDay? = nil
    var currentAccountID: String? = nil
    var onBrowseHotels: ((String?) -> Void)? = nil
    var onShowHotelDriver: ((LioTripsHotelMatch) -> Void)? = nil
    var onSelectStopPass: ((LioTripStopPass) -> Void)? = nil
    var onAskCity: ((String, String?) -> Void)? = nil
    /// Optional observer so the host's Map tab projects the map-safe canvas (`model.mapCanvas`),
    /// or `nil` when the canvas is unavailable in this session.
    var onCanvasChange: ((LioTripCanvas?) -> Void)? = nil
    @State private var model: LioTripCanvasModel?
    /// U-4 (#2839): the change cards of the journey's pending proposals; nil while the journey is off.
    @State private var changes: LioTripChangeBoard?
    /// #2644 P4-g4: set while the journey is on; the canvas of the journey's Trip (or of a journey with no Trip yet)
    /// writes through it.
    @Environment(\.lioJourneyStore) private var journey
    @Environment(\.lioMissingTripDetails) private var missingDetails

    /// #2644 P4-g4: the journey's canvas when the plan is the journey's Trip (or there is none), else the phone's.
    @Environment(\.lioCanvasSession) private var session
    @Environment(\.lioSavedPlans) private var source

    private func makeModel() -> LioTripCanvasModel {
        let store = self.store?.binding(session, source: source)
        guard let journey else { return LioTripCanvasModel(plan: plan, store: store) }
        let journeyTrip: String? = journey.visibleSnapshot?.trip?.tripID
        let planTrip: String? = plan?.tripID
        if planTrip == nil || planTrip == journeyTrip { return LioTripCanvasModel(journey: journey, store: store) }
        return LioTripCanvasModel(plan: plan, store: store)
    }

    /// What the canvas follows in the journey: the Trip version, the wishes, and the writes still unresolved. Built in
    /// steps with plain types: one expression was too slow for the type checker on CI.
    private var journeyKey: [String] {
        guard let journey else { return [] }
        let snapshot = journey.visibleSnapshot
        var key: [String] = [snapshot?.journey?.journeyID ?? "", snapshot?.trip?.tripID ?? "",
                             String(snapshot?.trip?.version ?? 0), snapshot?.trip?.contentSHA256 ?? ""]
        for wish in snapshot?.wishes ?? [] { key.append(wish.wishID) }
        key.append("|")
        key.append(contentsOf: journey.unresolved)
        return key
    }

    private var proposalRefs: [String] {
        journey?.visibleSnapshot?.proposals.map(\.proposalRef) ?? []
    }

    private func publishMapCanvas() {
        onCanvasChange?(LioTripsEmbeddedCanvasGate.mapCanvas(for: model, journey: journey, storeCurrent: store?.current))
    }

    private func handleInitialTask() {
        if model == nil { model = makeModel() }
        model?.receive(plan, missingDetails: missingDetails)
        publishMapCanvas()
        if showsChangeSection, externalChanges == nil, changes == nil,
           let board = LioTripChangeBoard.make(journey: journey, language: language) {
            board.receive(journey?.visibleSnapshot?.proposals ?? [])
            changes = board
        }
    }

    private func handleProposalsChange() {
        guard showsChangeSection, externalChanges == nil else { return }
        changes?.receive(journey?.visibleSnapshot?.proposals ?? [])
    }

    private func handlePlanIDChange(_ newID: String?) {
        guard let current = model, current.canvas.tripID != newID else { return }
        let fresh = makeModel()
        model = fresh
        fresh.receive(plan, missingDetails: missingDetails)
        publishMapCanvas()
    }

    private func handleSourceChange() {
        model?.receive(plan, missingDetails: missingDetails)
        publishMapCanvas()
    }

    private func handleJourneyKeyChange() {
        model?.receiveJourney()
        publishMapCanvas()
    }

    private var screenContent: some View {
        Group {
            if let model, !model.follows(journey) || (!model.isJourney && (!model.sessionIsCurrent || store?.current == false)) {
                Text(language.pick(
                    en: "This trip is unavailable in this session.",
                    zh: "当前会话无法查看这趟行程。",
                    fr: "Ce voyage est indisponible pour cette session.",
                    ja: "このセッションではこの旅行を表示できません。",
                    ru: "Эта поездка недоступна в текущей сессии.",
                    es: "Este viaje no está disponible en esta sesión.",
                    ko: "이 세션에서는 이 여행을 볼 수 없습니다.",
                    de: "Diese Reise ist in dieser Sitzung nicht verfügbar."
                ))
                    .onAppear { publishMapCanvas() }
            } else if let model {
                let effectiveChanges = showsChangeSection
                    ? (externalChanges ?? LioTripChangeBoard.shown(changes, onJourneyCanvas: model.isJourney))
                    : externalChanges
                LioTripCanvasView(language: language, model: model, openChat: openChat, map: map,
                                  memoryLabel: .make(for: plan, labelEnabled: memoryLabelEnabled, canvasEnabled: canvasEnabled),
                                  templateCity: plan?.templateCityID,
                                  changes: effectiveChanges,
                                  embedded: embedded,
                                  showsChangeSection: showsChangeSection,
                                  showsModePicker: showsModePicker,
                                  todayDayNumber: todayDayNumber,
                                  savedHotel: savedHotel,
                                  fixedItems: fixedItems,
                                  itineraryHotels: itineraryHotels,
                                  arrivalNumber: arrivalNumber,
                                  tripArrivalDate: tripArrivalDate,
                                  tripDepartureDate: tripDepartureDate,
                                  currentAccountID: currentAccountID,
                                  onBrowseHotels: onBrowseHotels,
                                  onShowHotelDriver: onShowHotelDriver,
                                  onSelectStopPass: onSelectStopPass,
                                  onAskCity: onAskCity)
            } else if embedded {
                ProgressView()
                    .frame(maxWidth: .infinity, minHeight: 88)
            } else {
                LioPageCanvas()
            }
        }
    }

    private var mapObservedContent: some View {
        screenContent
            .task { handleInitialTask() }
            .onAppear { model?.refreshLocalWishes() }
            .onChange(of: language) {
                if showsChangeSection { changes?.use(language) }
            }
            .onChange(of: model?.mapCanvas) { publishMapCanvas() }
            .onChange(of: model?.sourceUnavailable) { publishMapCanvas() }
            .onChange(of: journey.map(ObjectIdentifier.init)) { publishMapCanvas() }
            .onChange(of: journey?.accessRefused) { publishMapCanvas() }
    }

    var body: some View {
        mapObservedContent
            // U-4 (#2839): proposals arriving or leaving with the journey's reads.
            .onChange(of: proposalRefs) { handleProposalsChange() }
            // #2644 P4-g4: the journey read again (a Lio change accepted elsewhere) while the canvas is open.
            .onChange(of: journeyKey) { handleJourneyKeyChange() }
            // #1723: checked places can change even when the trip version stays the same.
            .onChange(of: plan?.tripID) { _, newID in handlePlanIDChange(newID) }
            .onChange(of: plan) { handleSourceChange() }
            .onChange(of: missingDetails) { handleSourceChange() }
    }
}

/// The trip as days of points, one row each, with a thumbnail (a placeholder for now), the time, and the way to the next
/// point. A row can be dragged to another place in its day, to another day, or into "want to go", or moved with its menu
/// (the same moves, without dragging). Deleting and every move can be undone from the bar at the bottom.
struct LioTripCanvasView: View {
    enum Mode: Hashable { case timeline, map }

    let language: LioLanguage
    let model: LioTripCanvasModel
    var openChat: (() -> Void)?
    var map: ((LioTripCanvas) -> AnyView)?
    /// #2010: "Based on your preferences" for the whole plan; nil shows nothing.
    var memoryLabel: LioTripMemoryLabel?
    var templateCity: String?
    /// U-4 (#2839): the journey's change cards; nil (the journey off, or a canvas of the phone's own) draws nothing.
    var changes: LioTripChangeBoard?
    /// True when rendered inline inside Trips → Itinerary without its own ScrollView or navigation chrome.
    var embedded = false
    /// False when the host already renders `LioTripChangeSection` at the top level.
    var showsChangeSection = true
    /// False when the host provides its own top-level `Today / Itinerary / Map` switcher.
    var showsModePicker = true
    /// Phase 2 Itinerary layered inputs (only used when `embedded == true`).
    var todayDayNumber: Int? = nil
    var savedHotel: LioStayHotel? = nil
    var fixedItems: [LioTripsFixedItemStatus] = []
    var itineraryHotels: [LioRichItinerary.Hotel] = []
    var arrivalNumber: String? = nil
    var tripArrivalDate: LioTripDay? = nil
    var tripDepartureDate: LioTripDay? = nil
    var currentAccountID: String? = nil
    var onBrowseHotels: ((String?) -> Void)? = nil
    var onShowHotelDriver: ((LioTripsHotelMatch) -> Void)? = nil
    var onSelectStopPass: ((LioTripStopPass) -> Void)? = nil
    var onAskCity: ((String, String?) -> Void)? = nil
    @Environment(\.lioTripCanvasDraft) private var prefillChat
    @Environment(\.lioAttachComposerChip) private var attachComposerChip
    @Environment(\.lioPassportStamps) private var passportStore
    @Environment(\.scenePhase) private var scenePhase
    @State private var passport = LioTripCanvasPassport()
    @State private var expandedSegmentIDs: Set<String> = []
    @State private var expandedDayIDs: Set<String> = []
    @State private var initializedExpansion = false
    @State private var expansionTripID: String?
    @Environment(\.accessibilityReduceMotion) private var reduceMotion
    /// #2339: the arrival card on screen, behind G2C_RD_SHARE_LION_ENABLED.
    @State private var arrivalCard: LioArrivalStampCardData?
    @Environment(LioRouter.self) private var router: LioRouter?
    @State private var mode: Mode = .timeline
    @Environment(\.lioSavedPlans) private var savedPlans
    @State private var replacing: LioTripCanvasModel.PlaceForm?
    @State private var replacementProblem: String?
    @State private var editing: LioTripCanvas.Point?
    @State private var editGeneration: UUID?
    @State private var adding: LioTripCanvasModel.StopDraft?
    @State private var editingTime: LioTripCanvasModel.TimeDraft?
    @State private var scrollTarget: String?
    @Environment(\.dynamicTypeSize) private var typeSize
    @State private var wish = ""
    /// The id of the row or card a drag is over, for its outline.
    @State private var targeted: String?
    @State private var dragPage: UUID?
    @ScaledMetric(relativeTo: .body) private var thumbnailSize: CGFloat = 56
    @Environment(\.colorScheme) private var colorScheme

    private var canvas: LioTripCanvas { model.canvas }
    // #2136 B: keep the entry closed until the combined driver-card checks pass.
    private var replacementSource: LioSavedPlansModel? {
        #if DEBUG && targetEnvironment(simulator)
        if ProcessInfo.processInfo.arguments.contains("--lio-template-replacement-acceptance") { return savedPlans }
        #endif
        return nil
    }

    private var hasRedesignRows: Bool { LioRedesignFlags.current[.placeImages] }
    private var activePassport: LioPassportStamps? {
        guard LioRedesignFlags.current[.passport], let passportStore, passportStore.current else { return nil }
        return passportStore
    }
    private var stampStoreID: UUID? {
        scenePhase == .active && (router == nil || router?.tab == .trips) ? activePassport?.id : nil
    }

    var body: some View {
        ScrollViewReader { proxy in
            content
                .sheet(item: $adding, onDismiss: { revealChange(proxy) }) { draft in
                    LioTripCanvasAddStopSheet(language: language, draft: draft) { name, time in
                        let result = model.addStop(draft, name: name, time: time)
                        if result == .added { scrollTarget = draft.id }
                        return result
                    }
                }
                .sheet(item: $editingTime, onDismiss: { revealChange(proxy) }) { draft in
                    LioTripCanvasTimeSheet(language: language, draft: draft) { time in
                        let result = model.saveTime(time, for: draft)
                        if result == .saved { scrollTarget = draft.point.id }
                        return result
                    }
                    .onDisappear { model.endTimeEdit(draft) }
                }
        }
    }

    private var acceptsDrags: Bool {
        (!showsModePicker || mode == .timeline) && scenePhase == .active && (router == nil || router?.tab == .trips)
    }

    private func updateDragPage(_ active: Bool) {
        if let dragPage { model.closeDragPage(dragPage) }
        dragPage = active ? model.openDragPage() : nil
        targeted = nil
    }

    private func revealChange(_ proxy: ScrollViewProxy) {
        if let scrollTarget {
            proxy.scrollTo(scrollTarget, anchor: .center)
            self.scrollTarget = nil
        }
    }

    private var bodyStack: some View {
        VStack(alignment: .leading, spacing: LioTheme.Spacing.md) {
            if !embedded { header }
            if showsChangeSection, let changes {
                LioTripChangeSection(board: changes, tripTitle: canvas.title, language: language)
            }
            if model.sourceUnavailable {
                Label(language.pick(
                    en: "Trip details unavailable. Previous trip locations are hidden.",
                    zh: "无法查看行程详情，已隐藏之前的地点标记。",
                    fr: "Détails du voyage indisponibles. Les anciens lieux du voyage sont masqués.",
                    ja: "旅行の詳細を表示できないため、以前のスポット表示を隠しています。",
                    ru: "Детали поездки недоступны. Прежние места поездки скрыты.",
                    es: "Detalles del viaje no disponibles. Se ocultaron los lugares anteriores.",
                    ko: "여행 상세 정보를 불러올 수 없어 이전 장소 표시를 숨겼습니다.",
                    de: "Reisedetails nicht verfügbar. Frühere Orte der Reise sind ausgeblendet."
                ),
                      systemImage: "exclamationmark.triangle")
                    .font(.footnote).accessibilityIdentifier("lio.trip-canvas.unavailable")
            } else if model.newerPlan != nil {
                LioTripCanvasNewerVersion(language: language, takeNewer: { model.takeNewer() }, keepMine: { model.keepMine() })
            }
            if let memoryLabel {
                LioTripMemoryLabelView(label: memoryLabel, language: language,
                                       open: router.map { router in { router.openMemory(itemID: $0) } })
            }
            if showsModePicker {
                modePicker
                switch mode {
                case .timeline: timeline
                case .map: mapSlot
                }
            } else {
                timeline
            }
            if passport.hasProblem {
                Label(LioTripCanvasCopy.stampProblem(language), systemImage: "exclamationmark.triangle")
                    .lioTypeface(.meta).foregroundStyle(LioTheme.inkSecondary)
                    .accessibilityIdentifier("lio.trip-canvas.stamp-failed")
            }
            if model.saveFailed {
                Label(language.pick(
                    en: "This change could not be saved on this phone.",
                    zh: "这次改动没能存到手机上。",
                    fr: "Cette modification n’a pas pu être enregistrée sur ce téléphone.",
                    ja: "この変更はこの端末に保存できませんでした。",
                    ru: "Не удалось сохранить это изменение на телефоне.",
                    es: "No se pudo guardar este cambio en este teléfono.",
                    ko: "이 변경 사항을 이 기기에 저장하지 못했습니다.",
                    de: "Diese Änderung konnte nicht auf diesem iPhone gespeichert werden."
                ),
                      systemImage: "exclamationmark.triangle")
                    .font(.footnote).foregroundStyle(LioTheme.inkSecondary)
                    .accessibilityIdentifier("lio.trip-canvas.save-failed")
            }
            if embedded { undoBar }
        }
        .frame(maxWidth: .infinity, alignment: .leading)
    }

    @ViewBuilder private var content: some View {
        Group {
            if embedded {
                bodyStack
            } else {
                ScrollView {
                    bodyStack
                        .padding(LioTheme.Spacing.md)
                }
                .lioPage()
                .navigationTitle(LioNaming.editTrip.text(language))
                .navigationBarTitleDisplayMode(.inline)
                .lioNavigationBarBackground()
                .toolbarColorScheme(colorScheme, for: .navigationBar)
                .safeAreaInset(edge: .bottom) { undoBar }
            }
        }
        .sheet(item: $replacing) { form in
            LioTemplatePlaceSheet(language: language, model: model, form: form)
        }
        .alert(language.pick(
            en: "Place change",
            zh: "更换地点",
            fr: "Changement de lieu",
            ja: "スポットの変更",
            ru: "Замена места",
            es: "Cambio de lugar",
            ko: "장소 변경",
            de: "Ort ändern"
        ), isPresented: Binding(
            get: { replacementProblem != nil }, set: { if !$0 { replacementProblem = nil } }
        )) {
            Button(language.pick(
                en: "OK",
                zh: "好",
                fr: "OK",
                ja: "OK",
                ru: "ОК",
                es: "Aceptar",
                ko: "확인",
                de: "OK"
            )) {}
        } message: {
            if let replacementProblem { Text(replacementProblem) }
        }
        .sheet(item: $editing) { point in
            let generation = editGeneration
            LioTripCanvasEditSheet(language: language, point: point, template: canvas.source == .template) { name, time in
                guard let generation, model.performPresented(point, generation: generation, { id in
                    model.edit(id, name: name, in: language, time: time)
                }) else {
                    replacementProblem = language.pick(
                        en: "The trip changed. Check the place before editing.",
                        zh: "行程有变化，请核对地点后重新修改。",
                        fr: "Le voyage a changé. Vérifiez le lieu avant de le modifier.",
                        ja: "旅行が変更されました。編集前に場所を確認してください。",
                        ru: "Поездка изменилась. Проверьте место перед редактированием.",
                        es: "El viaje ha cambiado. Comprueba el lugar antes de editarlo.",
                        ko: "여행이 변경되었습니다. 수정하기 전에 장소를 확인해 주세요.",
                        de: "Die Reise hat sich geändert. Prüfe den Ort vor dem Bearbeiten."
                    )
                    return
                }
            }
        }
        .sheet(item: $arrivalCard) { LioArrivalStampCardSheet(data: $0, language: language) }
        .task(id: stampStoreID) { passport.load(stampStoreID == nil ? nil : activePassport) }
        .onAppear { updateDragPage(acceptsDrags) }
        .onChange(of: acceptsDrags) { updateDragPage(acceptsDrags) }
        .onDisappear { updateDragPage(false) }
        .accessibilityIdentifier("lio.trip-canvas")
    }

    // MARK: - Header

    private var header: some View {
        VStack(alignment: .leading, spacing: LioTheme.Spacing.xxs) {
            Text(canvas.title.isEmpty
                 ? language.pick(
                     en: "Your China trip",
                     zh: "这趟中国之行",
                     fr: "Votre voyage en Chine",
                     ja: "中国旅行",
                     ru: "Ваша поездка в Китай",
                     es: "Tu viaje a China",
                     ko: "중국 여행",
                     de: "Deine Chinareise"
                 )
                 : canvas.title)
                .font(LioTheme.display(.title).weight(.bold))
                .foregroundStyle(LioTheme.ink)
                .fixedSize(horizontal: false, vertical: true)
                .accessibilityAddTraits(.isHeader)
            Text(summary)
                .font(.subheadline).foregroundStyle(LioTheme.inkSecondary)
        }
        .accessibilityElement(children: .combine)
        .accessibilityIdentifier("lio.trip-canvas.header")
    }

    private var summary: String {
        let days = canvas.days.count
        let placed = canvas.days.reduce(0) { $0 + $1.points.count }
        let daysText = LioTripLocaleCopy.plural(
            days,
            language: language,
            en: .init(other: "{count} days"),
            zh: .init(other: "{count} 天"),
            fr: .init(one: "{count} jour", many: "{count} jours", other: "{count} jours"),
            ja: .init(other: "{count}日間"),
            ru: .init(one: "{count} день", few: "{count} дня", many: "{count} дней", other: "{count} дней"),
            es: .init(one: "{count} día", many: "{count} días", other: "{count} días"),
            ko: .init(other: "{count}일"),
            de: .init(one: "{count} Tag", other: "{count} Tage")
        )
        let placedText = LioTripLocaleCopy.plural(
            placed,
            language: language,
            en: .init(other: "{count} places"),
            zh: .init(other: "{count} 个地点"),
            fr: .init(one: "{count} lieu", many: "{count} lieux", other: "{count} lieux"),
            ja: .init(other: "{count}か所"),
            ru: .init(one: "{count} место", few: "{count} места", many: "{count} мест", other: "{count} мест"),
            es: .init(one: "{count} lugar", many: "{count} lugares", other: "{count} lugares"),
            ko: .init(other: "{count}곳"),
            de: .init(one: "{count} Ort", other: "{count} Orte")
        )
        let line = "\(daysText) · \(placedText)"
        let wishes = canvas.wishlist.count
        return wishes == 0 ? line : line + language.pick(
            en: " · \(wishes) to go",
            zh: " · 想去 \(wishes) 个",
            fr: " · \(wishes) envies",
            ja: " · 行きたい \(wishes)件",
            ru: " · хочу посетить: \(wishes)",
            es: " · \(wishes) por visitar",
            ko: " · 가고 싶은 곳 \(wishes)곳",
            de: " · \(wishes) vorgemerkt"
        )
    }

    /// Timeline and map. The map is T-3's; until it is wired the tab says so instead of doing nothing.
    private var modePicker: some View {
        Picker(language.pick(
            en: "View",
            zh: "视图",
            fr: "Vue",
            ja: "表示",
            ru: "Вид",
            es: "Vista",
            ko: "보기",
            de: "Ansicht"
        ), selection: $mode) {
            Text(language.pick(
                en: "Timeline",
                zh: "时间线",
                fr: "Chronologie",
                ja: "タイムライン",
                ru: "План по дням",
                es: "Cronología",
                ko: "타임라인",
                de: "Zeitplan"
            )).tag(Mode.timeline)
            Text(language.pick(
                en: "Map",
                zh: "地图",
                fr: "Carte",
                ja: "地図",
                ru: "Карта",
                es: "Mapa",
                ko: "지도",
                de: "Karte"
            )).tag(Mode.map)
        }
        .pickerStyle(.segmented)
        .accessibilityIdentifier("lio.trip-canvas.mode")
    }

    @ViewBuilder private var mapSlot: some View {
        if let map {
            let display = model.mapCanvas
            if !model.sourceUnavailable, display != canvas {
                Label(language.pick(
                    en: "Your edits are kept. Map pins that conflict with the current trip are hidden.",
                    zh: "已保留你的编辑。与当前行程不一致的地图标记已隐藏。",
                    fr: "Vos modifications sont conservées. Les repères en conflit avec le voyage actuel sont masqués.",
                    ja: "編集内容は保持されます。現在の旅行と一致しない地図ピンは非表示です。",
                    ru: "Ваши правки сохранены. Метки на карте, не совпадающие с текущей поездкой, скрыты.",
                    es: "Se conservan tus cambios. Los pines que no coinciden con el viaje actual están ocultos.",
                    ko: "편집 내용은 유지됩니다. 현재 여행과 맞지 않는 지도 핀은 숨겨집니다.",
                    de: "Deine Änderungen bleiben erhalten. Karten-Pins, die nicht zur aktuellen Reise passen, sind ausgeblendet."
                ),
                      systemImage: "exclamationmark.triangle")
                    .font(.footnote).foregroundStyle(LioTheme.inkSecondary)
            }
            // Dismiss any old pin or driver sheet when its source disappears.
            map(display).id(model.sourceUnavailable)
        } else {
            VStack(spacing: LioTheme.Spacing.xs) {
                Image(systemName: "map").font(.title).foregroundStyle(LioTheme.inkSecondary).accessibilityHidden(true)
                Text(LioRedesignFlags.current[.tripHome] ? LioTripCanvasCopy.mapPlaceholder(language)
                    : language.pick(
                        en: "The map view is coming soon.",
                        zh: "地图视图即将上线。",
                        fr: "La vue carte arrive bientôt.",
                        ja: "地図表示は近日公開予定です。",
                        ru: "Режим карты скоро появится.",
                        es: "La vista de mapa llegará pronto.",
                        ko: "지도 보기는 곧 지원됩니다.",
                        de: "Die Kartenansicht folgt in Kürze."
                    ))
                    .font(.subheadline).foregroundStyle(LioTheme.inkSecondary)
                    .multilineTextAlignment(.center)
            }
            .frame(maxWidth: .infinity, minHeight: 160)
            .padding(LioTheme.Spacing.md)
            .lioCard(RoundedRectangle(cornerRadius: LioTheme.Radius.card))
            .accessibilityElement(children: .combine)
            .accessibilityIdentifier("lio.trip-canvas.map-placeholder")
        }
    }

    // MARK: - Timeline

    @ViewBuilder private var timeline: some View {
        if canvas.days.isEmpty { emptyTrip }
        if embedded && !canvas.segments.isEmpty {
            let isSingleCity = !canvas.isMultiCity
            let resolvedPlanHotels = itineraryHotels.isEmpty
                ? (savedPlans?.plans.first(where: { $0.tripID == canvas.tripID })?.itinerary.hotels ?? [])
                : itineraryHotels
            VStack(alignment: .leading, spacing: LioTheme.Spacing.sm) {
                ForEach(canvas.segments) { segment in
                    cityAccordionCard(
                        segment,
                        isSingleCity: isSingleCity,
                        itineraryHotels: resolvedPlanHotels
                    )
                }
            }
            .onAppear { ensureDefaultExpansion() }
            .onChange(of: canvas.tripID) { ensureDefaultExpansion(force: true) }
            .onChange(of: canvas.segments.map(\.id)) { ensureDefaultExpansion(force: false) }
        } else {
            ForEach(canvas.segments) { segment in
                if let name = segment.name {
                    Text(name)
                        .font(LioTheme.display(.title3).weight(.semibold)).foregroundStyle(LioTheme.ink)
                        .accessibilityAddTraits(.isHeader)
                }
                ForEach(segment.days) { day in dayCard(day) }
            }
        }
        Button { model.addDay() } label: {
            Label(language.pick(
                en: "Add a day",
                zh: "加一天",
                fr: "Ajouter un jour",
                ja: "日を追加",
                ru: "Добавить день",
                es: "Añadir un día",
                ko: "날짜 추가",
                de: "Tag hinzufügen"
            ), systemImage: "plus")
        }
        .buttonStyle(LioSecondaryButtonStyle())
        .accessibilityIdentifier("lio.trip-canvas.add-day")
        wishlistCard
    }

    private func ensureDefaultExpansion(force: Bool = false) {
        if force || !initializedExpansion || expansionTripID != canvas.tripID {
            initializedExpansion = true
            expansionTripID = canvas.tripID
            if let defaultID = LioTripsCityExpansion.defaultExpandedSegmentID(in: canvas, todayDayNumber: todayDayNumber) {
                expandedSegmentIDs = [defaultID]
            } else {
                expandedSegmentIDs = []
            }
            expandedDayIDs = []
            return
        }
        let validSegmentIDs = Set(canvas.segments.map(\.id))
        expandedSegmentIDs.formIntersection(validSegmentIDs)
        if expandedSegmentIDs.isEmpty,
           let defaultID = LioTripsCityExpansion.defaultExpandedSegmentID(in: canvas, todayDayNumber: todayDayNumber) {
            expandedSegmentIDs = [defaultID]
        }
        let validDayIDs = Set(canvas.days.map(\.id))
        expandedDayIDs.formIntersection(validDayIDs)
    }

    private func cityAccordionCard(
        _ segment: LioTripCanvas.Segment,
        isSingleCity: Bool,
        itineraryHotels: [LioRichItinerary.Hotel]
    ) -> some View {
        let cityTitle = LioTripsCityExpansion.cityLabel(for: segment, fallbackCity: templateCity.flatMap(LioMetroCity.named)?.name(in: language), language: language)
        let cityID = LioTripsCityResolver.cityID(from: segment.name)
            ?? LioTripsCityResolver.cityID(from: segment.days.first?.area)
            ?? (isSingleCity ? templateCity : nil)
        let isExpanded = expandedSegmentIDs.contains(segment.id)
        let hotelMatch = LioTripsHotelMatch.resolve(
            cityName: segment.name ?? segment.days.first?.area ?? cityTitle,
            isSingleCityTrip: isSingleCity,
            fixedItems: fixedItems,
            savedHotel: savedHotel,
            itineraryHotels: itineraryHotels,
            language: language
        )
        let dayCountText = LioTripLocaleCopy.days(segment.days.count, language)
        let hasTouchedStops = segment.days.contains { day in day.points.contains(where: touched) }

        return VStack(alignment: .leading, spacing: LioTheme.Spacing.sm) {
            HStack(spacing: LioTheme.Spacing.sm) {
                Button {
                    withAnimation(LioTheme.Motion.animation(LioTheme.Motion.micro, reduceMotion: reduceMotion)) {
                        if isExpanded { expandedSegmentIDs.remove(segment.id) } else { expandedSegmentIDs.insert(segment.id) }
                    }
                } label: {
                    HStack(spacing: LioTheme.Spacing.sm) {
                        cityThumbnail(cityID: cityID, title: cityTitle)
                        VStack(alignment: .leading, spacing: 2) {
                            HStack(spacing: LioTheme.Spacing.xs) {
                                Text(cityTitle)
                                    .font(LioTheme.display(.title3).weight(.bold))
                                    .foregroundStyle(LioTheme.ink)
                                    .lineLimit(1)
                                    .truncationMode(.tail)
                                if hasTouchedStops && !isExpanded {
                                    Circle()
                                        .fill(LioTheme.vermilion)
                                        .frame(width: 8, height: 8)
                                        .accessibilityHidden(true)
                                }
                            }
                        }
                        Spacer(minLength: LioTheme.Spacing.xs)
                        Text(dayCountText)
                            .font(.subheadline)
                            .foregroundStyle(LioGlassPalette.muted)
                            .fixedSize(horizontal: true, vertical: false)
                        Image(systemName: isExpanded ? "chevron.up" : "chevron.down")
                            .font(.footnote.weight(.semibold))
                            .foregroundStyle(LioGlassPalette.muted)
                            .accessibilityHidden(true)
                    }
                    .frame(maxWidth: .infinity, minHeight: 56, alignment: .leading)
                    .contentShape(Rectangle())
                }
                .buttonStyle(.plain)
                .accessibilityValue(LioTripsPhase2Copy.dayRowHint(expanded: isExpanded, language))
                .accessibilityIdentifier("lio.trips.itinerary.city.\(segment.id)")

                if let onAskCity {
                    Menu {
                        Button {
                            onAskCity(cityTitle, cityID)
                        } label: {
                            Label(LioTripsPhase2Copy.askAboutCity(cityTitle, language), systemImage: "bubble.left")
                        }
                    } label: {
                        Image(systemName: "ellipsis")
                            .font(.subheadline.weight(.semibold))
                            .foregroundStyle(LioGlassPalette.muted)
                            .frame(width: 44, height: 44)
                            .contentShape(Rectangle())
                    }
                    .accessibilityLabel(LioTripsPhase2Copy.askAboutCity(cityTitle, language))
                    .accessibilityIdentifier("lio.trips.itinerary.city.\(segment.id).menu")
                }
            }

            if isExpanded {
                cityHotelRow(match: hotelMatch, cityTitle: cityTitle, cityID: cityID, segmentID: segment.id)
                VStack(alignment: .leading, spacing: 2) {
                    ForEach(Array(segment.days.enumerated()), id: \.element.id) { index, day in
                        let number = canvas.dayNumber(day.id) ?? (index + 1)
                        let isToday = todayDayNumber != nil && number == todayDayNumber
                        let isDayExpanded = expandedDayIDs.contains(day.id)
                        cityDayRow(
                            day: day,
                            number: number,
                            isFirst: index == 0,
                            isLast: index == segment.days.count - 1,
                            isToday: isToday,
                            isExpanded: isDayExpanded
                        )
                    }
                }
            }
        }
        .padding(.horizontal, LioTheme.Spacing.md)
        .padding(.vertical, LioTheme.Spacing.sm)
        .frame(maxWidth: .infinity, alignment: .leading)
        .lioCard(RoundedRectangle(cornerRadius: LioTheme.Radius.card))
        .accessibilityElement(children: .contain)
        .accessibilityIdentifier("lio.trips.itinerary.city-card.\(segment.id)")
    }

    @ViewBuilder
    private func cityThumbnail(cityID: String?, title: String) -> some View {
        let shape = RoundedRectangle(cornerRadius: LioTheme.Radius.small, style: .continuous)
        if let cityID, let image = LioMetroTile.image(for: cityID) {
            Image(decorative: image, scale: 1)
                .resizable()
                .scaledToFill()
                .frame(width: 68, height: 48)
                .clipShape(shape)
                .contentShape(shape)
                .allowsHitTesting(false)
                .accessibilityHidden(true)
        } else {
            ZStack {
                shape.fill(LioTripsGlassPalette.plumSoft)
                Text(String(title.prefix(1)))
                    .font(LioTheme.display(.title3).weight(.bold))
                    .foregroundStyle(LioGlassPalette.selected)
            }
            .frame(width: 68, height: 48)
            .allowsHitTesting(false)
            .accessibilityHidden(true)
        }
    }

    @ViewBuilder
    private func cityHotelRow(match: LioTripsHotelMatch?, cityTitle: String, cityID: String?, segmentID: String) -> some View {
        if let match {
            HStack(spacing: LioTheme.Spacing.sm) {
                Image(systemName: "bed.double")
                    .font(.subheadline)
                    .foregroundStyle(LioGlassPalette.muted)
                    .frame(width: 24)
                    .accessibilityHidden(true)
                Text(match.name)
                    .font(.subheadline.weight(.medium))
                    .foregroundStyle(LioTheme.ink)
                    .lineLimit(2)
                    .fixedSize(horizontal: false, vertical: true)
                Spacer(minLength: LioTheme.Spacing.xs)
                hotelBadge(match)
                if match.canShowDriverCard || (attachComposerChip != nil && currentAccountID != nil) {
                    Menu {
                        if match.canShowDriverCard, let onShowHotelDriver {
                            Button { onShowHotelDriver(match) } label: {
                                Label(LioTripsMapScopeCopy.showCard(language), systemImage: "person.text.rectangle")
                            }
                        }
                        if let attachComposerChip, let accountID = currentAccountID,
                           let chip = LioComposerContextChip.hotel(
                               placeID: match.placeID,
                               nameZH: match.nameZH ?? match.name,
                               nameEN: match.nameEN ?? match.name,
                               coordinate: match.coordinate,
                               ownerAccountID: accountID
                           ) {
                            Button {
                                attachComposerChip(chip)
                            } label: {
                                Label(LioTripCanvasCopy.askLio(language), systemImage: "bubble.left")
                            }
                        }
                    } label: {
                        Image(systemName: "ellipsis.circle")
                            .font(.subheadline)
                            .foregroundStyle(LioGlassPalette.muted)
                            .frame(width: 44, height: 44)
                            .contentShape(Rectangle())
                    }
                    .accessibilityLabel(match.name)
                }
            }
            .frame(minHeight: 44)
            .padding(.leading, 4)
            .accessibilityElement(children: .contain)
            .accessibilityIdentifier("lio.trips.itinerary.city.\(segmentID).hotel")
        } else if let onBrowseHotels {
            Button {
                onBrowseHotels(cityID)
            } label: {
                HStack(spacing: LioTheme.Spacing.sm) {
                    Image(systemName: "bed.double")
                        .font(.subheadline)
                        .foregroundStyle(LioGlassPalette.muted)
                        .frame(width: 24)
                        .accessibilityHidden(true)
                    Text(LioTripsPhase2Copy.noStayYet(cityTitle, language))
                        .font(.footnote)
                        .foregroundStyle(LioGlassPalette.muted)
                        .lineLimit(1)
                    Spacer(minLength: LioTheme.Spacing.xs)
                    Text(LioTripsPhase2Copy.browseHotels(language))
                        .font(.footnote.weight(.semibold))
                        .foregroundStyle(LioGlassPalette.selected)
                    Image(systemName: "chevron.right")
                        .font(.caption2.weight(.semibold))
                        .foregroundStyle(LioGlassPalette.muted)
                        .accessibilityHidden(true)
                }
                .frame(maxWidth: .infinity, minHeight: 44, alignment: .leading)
                .padding(.leading, 4)
                .contentShape(Rectangle())
            }
            .buttonStyle(.plain)
            .accessibilityIdentifier("lio.trips.itinerary.city.\(segmentID).add-hotel")
        }
    }

    @ViewBuilder
    private func hotelBadge(_ match: LioTripsHotelMatch) -> some View {
        let info: (label: String?, isBooked: Bool) = {
            switch match.source {
            case .fixedItem(let status):
                return (status.label(language), status == .booked)
            case .savedStayHotel:
                return (LioTripsPhase2Copy.savedOnPhoneLabel(language), false)
            case .itinerarySuggestion:
                return (LioTripsPhase2Copy.planSuggestionLabel(language), false)
            }
        }()
        if let label = info.label {
            Text(label)
                .font(.caption2.weight(.semibold))
                .foregroundStyle(info.isBooked ? LioTheme.jade : LioGlassPalette.muted)
                .padding(.horizontal, 8)
                .padding(.vertical, 3)
                .background(LioTheme.surfaceSunken, in: Capsule())
        }
    }

    private func cityDayRow(
        day: LioTripCanvas.Day,
        number: Int,
        isFirst: Bool,
        isLast: Bool,
        isToday: Bool,
        isExpanded: Bool
    ) -> some View {
        let generation = model.templateGeneration
        let page = dragPage
        let themeText = dayThemeSummary(day)
        let dayTouched = day.points.contains(where: touched)
        let rowShape = RoundedRectangle(cornerRadius: LioTheme.Radius.small, style: .continuous)

        return VStack(alignment: .leading, spacing: LioTheme.Spacing.xs) {
            Button {
                withAnimation(LioTheme.Motion.animation(LioTheme.Motion.micro, reduceMotion: reduceMotion)) {
                    if isExpanded { expandedDayIDs.remove(day.id) } else { expandedDayIDs.insert(day.id) }
                }
            } label: {
                HStack(alignment: .center, spacing: LioTheme.Spacing.sm) {
                    VStack(spacing: 0) {
                        Rectangle()
                            .fill(isFirst ? Color.clear : LioTripsGlassPalette.plumSoft)
                            .frame(width: 2, height: 14)
                        Circle()
                            .fill(isToday ? LioTripsGlassPalette.plumFill : LioTripsGlassPalette.plumSoft)
                            .frame(width: isToday ? 10 : 8, height: isToday ? 10 : 8)
                        Rectangle()
                            .fill(isLast && !isExpanded ? Color.clear : LioTripsGlassPalette.plumSoft)
                            .frame(width: 2, height: 14)
                    }
                    .frame(width: 20)
                    .accessibilityHidden(true)

                    Text(LioTripsMapScopeCopy.dayOption(number, language: language))
                        .font(.subheadline.weight(isToday ? .bold : .semibold))
                        .foregroundStyle(isToday ? LioGlassPalette.selected : LioGlassPalette.muted)
                        .fixedSize(horizontal: true, vertical: false)

                    Text(themeText)
                        .font(.subheadline.weight(isToday ? .semibold : .regular))
                        .foregroundStyle(LioTheme.ink)
                        .lineLimit(1)
                        .truncationMode(.tail)
                        .frame(maxWidth: .infinity, alignment: .leading)

                    if dayTouched && !isExpanded {
                        Circle()
                            .fill(LioTheme.vermilion)
                            .frame(width: 8, height: 8)
                            .accessibilityHidden(true)
                    }

                    Image(systemName: isExpanded ? "chevron.down" : "chevron.right")
                        .font(.caption.weight(.semibold))
                        .foregroundStyle(LioGlassPalette.muted)
                        .accessibilityHidden(true)
                }
                .padding(.horizontal, LioTheme.Spacing.xs)
                .frame(maxWidth: .infinity, minHeight: 44, alignment: .leading)
                .background {
                    if isToday {
                        rowShape.fill(LioTripsGlassPalette.plumSoft)
                    }
                }
                .contentShape(rowShape)
            }
            .buttonStyle(.plain)
            .accessibilityValue(LioTripsPhase2Copy.dayRowHint(expanded: isExpanded, language))
            .accessibilityIdentifier("lio.trip-canvas.day.\(day.id)")

            if isExpanded {
                VStack(alignment: .leading, spacing: LioTheme.Spacing.xs) {
                    if model.canAddStop {
                        HStack {
                            if let date = day.date, !date.isEmpty {
                                Text(date).font(.caption).foregroundStyle(LioGlassPalette.muted)
                            }
                            Spacer(minLength: 0)
                            Button { adding = model.stopDraft(for: day) } label: {
                                Label(LioTripsPhase2Copy.addStop(language), systemImage: "plus")
                                    .font(.subheadline.weight(.semibold))
                                    .frame(minHeight: 44)
                                    .contentShape(Rectangle())
                            }
                            .buttonStyle(.plain)
                            .foregroundStyle(LioTheme.vermilion)
                            .accessibilityLabel(LioTripsPhase2Copy.addStopToDay(number, language))
                            .accessibilityIdentifier("lio.trip-canvas.add-stop.\(day.id)")
                        }
                    }
                    let travelOpen = hasRedesignRows && day.points.count > 1
                        && zip(day.points, day.points.dropFirst()).allSatisfy { canvas.leg(from: $0.id, to: $1.id) == nil }
                    if travelOpen {
                        Label(LioTripCanvasDayCopy.allTravelOpen(language), systemImage: "arrow.triangle.swap")
                            .lioTypeface(.meta).foregroundStyle(LioTheme.inkSecondary)
                            .accessibilityIdentifier("lio.trip-canvas.travel-open")
                    }
                    if day.points.isEmpty {
                        Text(LioTripsPhase2Copy.emptyDayDropHint(language))
                            .font(.footnote).foregroundStyle(LioTheme.inkSecondary)
                            .frame(maxWidth: .infinity, minHeight: 44, alignment: .leading)
                    }
                    ForEach(Array(day.points.enumerated()), id: \.element.id) { idx, point in
                        pointRow(point, position: .day(day, idx))
                            .id(point.id)
                        if idx + 1 < day.points.count, !travelOpen { legRow(from: point, to: day.points[idx + 1]) }
                    }
                }
                .padding(.leading, 28)
                .padding(.bottom, LioTheme.Spacing.xs)
            }
        }
        .outlined(targeted == day.id, radius: LioTheme.Radius.small)
        .dropDestination(for: LioCanvasDragItem.self) { items, _ in
            model.acceptDrop(items, on: .day(day), generation: generation, page: page)
        } isTargeted: { over in setTargeted(day.id, over) }
    }

    private func dayThemeSummary(_ day: LioTripCanvas.Day) -> String {
        let theme = day.theme.trimmingCharacters(in: .whitespacesAndNewlines)
        if !theme.isEmpty { return theme }
        if !day.points.isEmpty {
            return day.points.prefix(2).map { $0.name(language) }.joined(separator: " & ")
        }
        return LioTripsPhase2Copy.openDay(language)
    }

    private var emptyTrip: some View {
        VStack(alignment: .leading, spacing: LioTheme.Spacing.xs) {
            Text(language.pick(
                en: "No days planned yet",
                zh: "还没有按天的安排",
                fr: "Aucun jour planifié pour l’instant",
                ja: "日別の予定はまだありません",
                ru: "Дни пока не запланированы",
                es: "Todavía no hay días planificados",
                ko: "아직 일별 일정이 없습니다",
                de: "Noch keine Tage geplant"
            ))
                .font(.headline).foregroundStyle(LioTheme.ink)
            Text(language.pick(
                en: "Plan a trip with Lio and save it, and its days appear here. You can also add days and places yourself.",
                zh: "和 Lio 聊一段行程并保存，每一天就会出现在这里。也可以自己加天数和地点。",
                fr: "Planifiez un voyage avec Lio et enregistrez-le pour voir les jours ici. Vous pouvez aussi ajouter vos propres jours et lieux.",
                ja: "Lio と旅行を計画して保存すると、日ごとの予定がここに表示されます。自分で日程や場所を追加することもできます。",
                ru: "Составьте поездку с Lio и сохраните её — дни появятся здесь. Вы также можете добавлять дни и места вручную.",
                es: "Planifica un viaje con Lio y guárdalo para ver sus días aquí. También puedes añadir días y lugares por tu cuenta.",
                ko: "Lio와 여행을 계획해 저장하면 일별 일정이 여기에 표시됩니다. 직접 날짜와 장소를 추가할 수도 있습니다.",
                de: "Plane eine Reise mit Lio und speichere sie, damit die Tage hier erscheinen. Du kannst auch selbst Tage und Orte hinzufügen."
            ))
                .font(.subheadline).foregroundStyle(LioTheme.inkSecondary)
                .fixedSize(horizontal: false, vertical: true)
            if let openChat {
                Button(action: openChat) {
                    Text(language.pick(
                        en: "Plan with Lio",
                        zh: "和 Lio 规划",
                        fr: "Planifier avec Lio",
                        ja: "Lio と計画する",
                        ru: "Спланировать с Lio",
                        es: "Planificar con Lio",
                        ko: "Lio와 계획하기",
                        de: "Mit Lio planen"
                    ))
                }
                    .buttonStyle(LioPrimaryButtonStyle())
                    .accessibilityIdentifier("lio.trip-canvas.plan-with-lio")
            }
        }
        .padding(LioTheme.Spacing.md)
        .frame(maxWidth: .infinity, alignment: .leading)
        .lioCard(RoundedRectangle(cornerRadius: LioTheme.Radius.card))
        .accessibilityIdentifier("lio.trip-canvas.empty")
    }

    private func dayHeader(_ day: LioTripCanvas.Day, number: Int) -> some View {
        let layout = typeSize.isAccessibilitySize
            ? AnyLayout(VStackLayout(alignment: .leading, spacing: LioTheme.Spacing.xs))
            : AnyLayout(HStackLayout(spacing: LioTheme.Spacing.sm))
        return layout {
            Group {
                let sub = [day.theme, day.area].filter { !$0.isEmpty }.joined(separator: " · ")
                if hasRedesignRows {
                    LioTripCanvasDayHeading(number: number, date: day.date, subtitle: sub, language: language)
                } else {
                    VStack(alignment: .leading, spacing: 2) {
                        Text([language.pick(
                            en: "Day \(number)",
                            zh: "第 \(number) 天",
                            fr: "Jour \(number)",
                            ja: "\(number)日目",
                            ru: "День \(number)",
                            es: "Día \(number)",
                            ko: "\(number)일차",
                            de: "Tag \(number)"
                        ), day.date].compactMap { $0 }.joined(separator: " · "))
                            .font(.headline).foregroundStyle(LioTheme.ink)
                            .accessibilityAddTraits(.isHeader)
                        if !sub.isEmpty { Text(sub).font(.footnote).foregroundStyle(LioTheme.inkSecondary) }
                    }
                }
            }
            .frame(maxWidth: .infinity, alignment: .leading)
            if model.canAddStop {
                Button { adding = model.stopDraft(for: day) } label: {
                    Label(language.pick(
                        en: "Add a stop",
                        zh: "添加地点",
                        fr: "Ajouter une étape",
                        ja: "スポットを追加",
                        ru: "Добавить остановку",
                        es: "Añadir parada",
                        ko: "장소 추가",
                        de: "Stopp hinzufügen"
                    ), systemImage: "plus")
                        .font(.subheadline.weight(.semibold))
                        .fixedSize(horizontal: false, vertical: true)
                        .frame(minHeight: 44)
                }
                .buttonStyle(.plain)
                .layoutPriority(1)
                .foregroundStyle(LioTheme.vermilion)
                .accessibilityLabel(language.pick(
                    en: "Add a stop to day \(number)",
                    zh: "为第 \(number) 天添加地点",
                    fr: "Ajouter une étape au jour \(number)",
                    ja: "\(number)日目にスポットを追加",
                    ru: "Добавить остановку в день \(number)",
                    es: "Añadir parada al día \(number)",
                    ko: "\(number)일차에 장소 추가",
                    de: "Stopp zu Tag \(number) hinzufügen"
                ))
                .accessibilityIdentifier("lio.trip-canvas.add-stop.\(day.id)")
            }
        }
    }

    private func dayCard(_ day: LioTripCanvas.Day) -> some View {
        let generation = model.templateGeneration
        let page = dragPage
        let number = canvas.dayNumber(day.id) ?? 0
        return VStack(alignment: .leading, spacing: LioTheme.Spacing.xs) {
            dayHeader(day, number: number)
            // #2694: a day with no way between any of its stops says so once instead of between each pair.
            let travelOpen = hasRedesignRows && day.points.count > 1
                && zip(day.points, day.points.dropFirst()).allSatisfy { canvas.leg(from: $0.id, to: $1.id) == nil }
            if travelOpen {
                Label(LioTripCanvasDayCopy.allTravelOpen(language), systemImage: "arrow.triangle.swap")
                    .lioTypeface(.meta).foregroundStyle(LioTheme.inkSecondary)
                    .accessibilityIdentifier("lio.trip-canvas.travel-open")
            }
            if day.points.isEmpty {
                Text(language.pick(
                    en: "Nothing planned yet. Drag a place here.",
                    zh: "这一天还没有安排，把地点拖到这里。",
                    fr: "Rien de prévu pour l’instant. Glissez un lieu ici.",
                    ja: "予定はまだありません。場所をここにドラッグできます。",
                    ru: "Пока ничего не запланировано. Перетащите место сюда.",
                    es: "Todavía no hay planes. Arrastra un lugar aquí.",
                    ko: "아직 일정이 없습니다. 장소를 여기로 끌어다 놓으세요.",
                    de: "Noch nichts geplant. Ziehe einen Ort hierher."
                ))
                    .font(.footnote).foregroundStyle(LioTheme.inkSecondary)
                    .frame(maxWidth: .infinity, minHeight: 44, alignment: .leading)
            }
            ForEach(Array(day.points.enumerated()), id: \.element.id) { index, point in
                pointRow(point, position: .day(day, index))
                    .id(point.id)
                if index + 1 < day.points.count, !travelOpen { legRow(from: point, to: day.points[index + 1]) }
            }
        }
        .padding(LioTheme.Spacing.sm)
        .frame(maxWidth: .infinity, alignment: .leading)
        .lioCard(RoundedRectangle(cornerRadius: LioTheme.Radius.card))
        .outlined(targeted == day.id)
        .dropDestination(for: LioCanvasDragItem.self) { items, _ in
            model.acceptDrop(items, on: .day(day), generation: generation, page: page)
        } isTargeted: { over in setTargeted(day.id, over) }
        .accessibilityIdentifier("lio.trip-canvas.day.\(day.id)")
    }

    private var wishlistCard: some View {
        let generation = model.templateGeneration
        let page = dragPage
        return VStack(alignment: .leading, spacing: LioTheme.Spacing.xs) {
            HStack(alignment: .firstTextBaseline) {
                Label(language.pick(
                    en: "Want to go",
                    zh: "想去",
                    fr: "Envie d’y aller",
                    ja: "行きたい",
                    ru: "Хочу посетить",
                    es: "Quiero ir",
                    ko: "가고 싶은 곳",
                    de: "Möchte ich hin"
                ), systemImage: "heart")
                    .font(.headline).foregroundStyle(LioTheme.ink)
                    .accessibilityAddTraits(.isHeader)
                Spacer(minLength: LioTheme.Spacing.xs)
                Text("\(canvas.wishlist.count)").font(.footnote).foregroundStyle(LioTheme.inkSecondary)
            }
            Text(language.pick(
                en: "Keep places here first. Drag one to a day when you know when.",
                zh: "先存在这里，想好哪天去再拖到那一天。",
                fr: "Gardez vos idées ici. Glissez-en une vers un jour dès que vous savez quand.",
                ja: "気になる場所をここに保管し、日程が決まったら各日にドラッグしましょう。",
                ru: "Сохраняйте места здесь, а затем перетащите на нужный день.",
                es: "Guarda aquí lugares primero y arrástralos a un día cuando lo decidas.",
                ko: "먼저 이곳에 담아 두었다가 날짜가 정해지면 원하는 날로 끌어다 놓으세요.",
                de: "Sammle Orte erst hier und ziehe sie auf einen Tag, sobald du weißt, wann."
            ))
                .font(.footnote).foregroundStyle(LioTheme.inkSecondary)
                .fixedSize(horizontal: false, vertical: true)
            ForEach(Array(canvas.wishlist.enumerated()), id: \.element.id) { index, point in
                pointRow(point, position: .wishlist(index))
            }
            HStack(spacing: LioTheme.Spacing.xs) {
                TextField(language.pick(
                    en: "A place you want to go",
                    zh: "想去的地方",
                    fr: "Un lieu où vous voulez aller",
                    ja: "行きたい場所",
                    ru: "Место, куда хотите сходить",
                    es: "Un lugar al que quieres ir",
                    ko: "가고 싶은 장소",
                    de: "Ein Ort, den du besuchen möchtest"
                ), text: $wish)
                    .textFieldStyle(.roundedBorder)
                    .submitLabel(.done)
                    .onSubmit(addWish)
                    .frame(minHeight: 44)
                    .accessibilityIdentifier("lio.trip-canvas.wish-field")
                Button(action: addWish) {
                    Text(language.pick(
                        en: "Add",
                        zh: "加入",
                        fr: "Ajouter",
                        ja: "追加",
                        ru: "Добавить",
                        es: "Añadir",
                        ko: "추가",
                        de: "Hinzufügen"
                    ))
                }
                    .buttonStyle(LioSecondaryButtonStyle(fullWidth: false))
                    .disabled(wish.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty)
                    .accessibilityIdentifier("lio.trip-canvas.wish-add")
            }
        }
        .padding(LioTheme.Spacing.sm)
        .frame(maxWidth: .infinity, alignment: .leading)
        .lioCard(RoundedRectangle(cornerRadius: LioTheme.Radius.card))
        .outlined(targeted == "wishlist")
        .dropDestination(for: LioCanvasDragItem.self) { items, _ in
            model.acceptDrop(items, on: .wishlist, generation: generation, page: page)
        } isTargeted: { over in setTargeted("wishlist", over) }
        .accessibilityIdentifier("lio.trip-canvas.wishlist")
        .id("lio.trip-canvas.wishlist")
    }

    private func addWish() {
        guard !wish.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty else { return }
        model.addWish(wish)
        wish = ""
    }

    private func setTargeted(_ id: String, _ over: Bool) {
        if over { targeted = id } else if targeted == id { targeted = nil }
    }

    // MARK: - Rows

    private enum Position {
        case day(LioTripCanvas.Day, Int)
        case wishlist(Int)
    }

    /// The existing time stays readable on its own. The adjacent pencil also gives VoiceOver a named action.
    private func timeControl(_ point: LioTripCanvas.Point) -> some View {
        let title = point.time ?? language.pick(
            en: "Add time",
            zh: "添加时段",
            fr: "Ajouter un horaire",
            ja: "時間を追加",
            ru: "Добавить время",
            es: "Añadir hora",
            ko: "시간 추가",
            de: "Zeit hinzufügen"
        )
        let name = point.name(language)
        let generation = model.templateGeneration
        func open() {
            performPresented(point, generation: generation) { editingTime = model.timeDraft(for: $0) }
        }
        return HStack(spacing: 0) {
            Text(title)
                .font(.subheadline.weight(.medium).monospacedDigit())
                .fixedSize(horizontal: false, vertical: true)
                .frame(minHeight: 44)
            Button(action: open) {
                Image(systemName: point.time == nil ? "plus.circle" : "pencil")
                    .frame(minWidth: 44, minHeight: 44)
            }
            .buttonStyle(.plain)
            .accessibilityLabel(language.pick(
                en: "Edit time for \(name)",
                zh: "修改\(name)的时段",
                fr: "Modifier l’horaire de \(name)",
                ja: "\(name)の時間を編集",
                ru: "Изменить время для «\(name)»",
                es: "Editar hora de \(name)",
                ko: "\(name) 시간 편집",
                de: "Zeit für \(name) bearbeiten"
            ))
            .accessibilityValue(title)
            .accessibilityIdentifier("lio.trip-canvas.time.\(point.id)")
        }
        .foregroundStyle(LioTheme.vermilion)
        .contentShape(Rectangle())
        .onTapGesture(perform: open)
        .accessibilityElement(children: .contain)
    }

    private func redesignedPoint(_ point: LioTripCanvas.Point, editable: Bool, arrived: Bool) -> some View {
        // The shared presentation draws its own clock. Omit that copy only while this row has a time control.
        var display = point
        if editable { display.time = nil }
        return LioTripCanvasPointPresentation(point: display, language: language,
                                              thumbnail: LioTripCanvasPointPresentation.image(for: point), stamped: arrived)
    }

    private func pointRow(_ point: LioTripCanvas.Point, position: Position) -> some View {
        let generation = model.templateGeneration
        let page = dragPage
        let stamp = activePassport.flatMap { _ -> LioTripCanvasStamp? in
            guard case .day(let day, _) = position else { return nil }
            return LioTripCanvasStamp(point: point, in: canvas, dayID: day.id, templateCity: templateCity)
        }
        let hasArrived = stamp.map { passport.arrivals.contains($0) } ?? false
        let editable = if case .day = position { model.canEditStops } else { false }
        let inPlacePasses: [LioTripStopPass] = {
            guard embedded, onSelectStopPass != nil, case .day(let day, _) = position else { return [] }
            let dayIndex = canvas.dayNumber(day.id)
            let totalDays = canvas.days.count
            let stopDate = day.date.flatMap(LioTripDay.init)
            let inferredArrival = tripArrivalDate ?? canvas.days.first?.date.flatMap(LioTripDay.init)
            let inferredDeparture = tripDepartureDate ?? canvas.days.last?.date.flatMap(LioTripDay.init)
            let enclosingSegmentName = canvas.segments.first(where: { seg in seg.days.contains(where: { $0.id == day.id }) })?.name
            let stopCityKey = LioTripsCityResolver.cityID(from: day.area)
                ?? LioTripsCityResolver.cityID(from: enclosingSegmentName)
                ?? LioTripsCityResolver.cityID(fromAddress: point.address)
            return LioTripStopPassResolver.passes(
                stopID: point.id,
                placeID: point.placeID,
                kind: point.kind,
                nameZH: point.nameZH,
                nameEN: point.nameEN,
                addressZH: point.address,
                time: point.time,
                savedHotel: savedHotel,
                fixedItems: fixedItems,
                arrivalNumber: arrivalNumber,
                stopCityKey: stopCityKey,
                stopDate: stopDate,
                tripArrivalDate: inferredArrival,
                tripDepartureDate: inferredDeparture,
                dayNumber: dayIndex,
                totalDays: totalDays > 0 ? totalDays : nil,
                language: language
            )
        }()
        // #2694: the redesigned row centres against its menu button, so a one-line row leaves no gap under the name.
        return VStack(alignment: .leading, spacing: LioTheme.Spacing.xs) {
            HStack(alignment: hasRedesignRows ? .center : .top, spacing: LioTheme.Spacing.sm) {
                if hasRedesignRows {
                    VStack(alignment: .leading, spacing: 0) {
                        if editable { timeControl(point) }
                        redesignedPoint(point, editable: editable, arrived: hasArrived)
                    }
                } else {
                    if !typeSize.isAccessibilitySize { thumbnail(point) }
                    VStack(alignment: .leading, spacing: LioTheme.Spacing.xxs) {
                        if editable {
                            timeControl(point)
                        } else if let time = point.time {
                            Text(time).font(.footnote.monospacedDigit()).foregroundStyle(LioTheme.inkSecondary)
                        }
                        if hasArrived {
                            HStack(spacing: LioTheme.Spacing.xs) {
                                legacyPointName(point)
                                LioTripCanvasArrivalSeal(language: language)
                            }
                        } else {
                            legacyPointName(point)
                        }
                        if language != .chinese, point.nameZH != point.nameEN, !point.nameZH.isEmpty {
                            Text(point.nameZH).font(.footnote).foregroundStyle(LioTheme.inkSecondary)
                        }
                        let kind = point.kind.title(language)
                        if !kind.isEmpty { Text(kind).font(.caption).foregroundStyle(LioTheme.inkSecondary) }
                    }
                }
                Spacer(minLength: 0)
                actionsMenu(point, position: position, stamp: stamp, hasArrived: hasArrived)
            }
            if !inPlacePasses.isEmpty, let onSelectStopPass {
                LioTripStopPassChipBar(passes: inPlacePasses, language: language, onSelectPass: onSelectStopPass)
            }
        }
        .padding(LioTheme.Spacing.xs)
        .frame(maxWidth: .infinity, alignment: .leading)
        .background(LioTheme.surfaceSunken.opacity(0.4), in: RoundedRectangle(cornerRadius: LioTheme.Radius.small))
        .outlined(targeted == point.id || touched(point), radius: LioTheme.Radius.small)
        .overlay(alignment: .topTrailing) {
            if touched(point) {
                Text(language.pick(
                    en: "Suggested change",
                    zh: "建议修改",
                    fr: "Modification suggérée",
                    ja: "変更案",
                    ru: "Предложенная правка",
                    es: "Cambio sugerido",
                    ko: "변경 제안",
                    de: "Änderungsvorschlag"
                ))
                    .font(.caption2.weight(.semibold)).foregroundStyle(LioTheme.onVermilion)
                    .padding(.horizontal, LioTheme.Spacing.xs).padding(.vertical, 2)
                    .background(LioTheme.vermilion, in: Capsule())
                    .offset(x: -LioTheme.Spacing.xs, y: -LioTheme.Spacing.xs)
                    .accessibilityIdentifier("lio.trip-canvas.point.\(point.id).changed")
            }
        }
        .contentShape(RoundedRectangle(cornerRadius: LioTheme.Radius.small))
        .draggable(model.beginDrag(point, generation: generation, page: page)) {
            Text(point.name(language))
                .font(.headline).foregroundStyle(LioTheme.ink)
                .padding(LioTheme.Spacing.xs)
                .background(LioTheme.surface, in: RoundedRectangle(cornerRadius: LioTheme.Radius.small))
        }
        .dropDestination(for: LioCanvasDragItem.self) { items, _ in
            model.acceptDrop(items, on: .point(point), generation: generation, page: page)
        } isTargeted: { over in setTargeted(point.id, over) }
        .accessibilityElement(children: .contain)
        .accessibilityIdentifier("lio.trip-canvas.point.\(point.id)")
    }

    /// U-4 (#2839): a stop a change card on this page touches (point ids are the Trip's item ids).
    private func touched(_ point: LioTripCanvas.Point) -> Bool { changes?.touchedStops.contains(point.id) ?? false }

    private func legacyPointName(_ point: LioTripCanvas.Point) -> some View {
        Text(point.name(language))
            .font(.headline).foregroundStyle(LioTheme.ink)
            .fixedSize(horizontal: false, vertical: true)
    }

    /// The legacy type symbol when the redesigned rows are off.
    private func thumbnail(_ point: LioTripCanvas.Point) -> some View {
        RoundedRectangle(cornerRadius: LioTheme.Radius.small)
            .fill(LioTheme.surfaceSunken)
            .frame(width: thumbnailSize, height: thumbnailSize)
            .overlay {
                Image(systemName: point.kind.symbol).font(.title3).foregroundStyle(LioTheme.inkSecondary)
            }
            .accessibilityHidden(true)
    }

    private func legRow(from: LioTripCanvas.Point, to: LioTripCanvas.Point) -> some View {
        let leg = canvas.leg(from: from.id, to: to.id)
        return HStack(spacing: LioTheme.Spacing.sm) {
            Image(systemName: leg?.symbol ?? "arrow.down")
                .font(.footnote).foregroundStyle(hasRedesignRows ? LioTheme.porcelain : LioTheme.inkSecondary)
                .frame(width: thumbnailSize)
                .accessibilityHidden(true)
            let description = leg?.description(language) ?? language.pick(
                en: "Travel to be set",
                zh: "交通待定",
                fr: "Trajet à définir",
                ja: "移動手段は未定",
                ru: "Способ проезда уточняется",
                es: "Traslado por definir",
                ko: "이동 방법 미정",
                de: "Anfahrt noch offen"
            )
            Group {
                if hasRedesignRows {
                    Text(description).lioTypeface(.meta)
                } else {
                    Text(description).font(.footnote)
                }
            }
            .foregroundStyle(LioTheme.inkSecondary)
            .fixedSize(horizontal: false, vertical: true)
            Spacer(minLength: 0)
        }
        .padding(.horizontal, LioTheme.Spacing.xs)
        .accessibilityElement(children: .combine)
        .accessibilityIdentifier("lio.trip-canvas.leg.\(from.id)")
    }

    private func showArrivalCard(_ stamp: LioTripCanvasStamp, point: LioTripCanvas.Point, store: LioPassportStamps) {
        arrivalCard = passport.card(for: stamp, nameZH: point.nameZH, nameEN: point.nameEN, in: store)
    }

    private var changedStopMessage: String {
        language.pick(
            en: "This stop changed. Open its menu again.",
            zh: "地点已变化，请重新打开菜单。",
            fr: "Cette étape a changé. Rouvrez son menu.",
            ja: "このスポットは変更されました。メニューをもう一度開いてください。",
            ru: "Эта остановка изменилась. Откройте её меню снова.",
            es: "Esta parada cambió. Vuelve a abrir su menú.",
            ko: "이 장소가 변경되었습니다. 메뉴를 다시 열어 주세요.",
            de: "Dieser Stopp hat sich geändert. Öffne das Menü erneut."
        )
    }

    private func performPresented(_ point: LioTripCanvas.Point, generation: UUID, _ action: (String) -> Void) {
        if !model.performPresented(point, generation: generation, action) {
            replacementProblem = changedStopMessage
        }
    }

    /// The same moves as dragging, for those who cannot drag, plus edit and delete.
    private func actionsMenu(_ point: LioTripCanvas.Point, position: Position, stamp: LioTripCanvasStamp?,
                             hasArrived: Bool) -> some View {
        let generation = model.templateGeneration
        func perform(_ action: (String) -> Void) {
            performPresented(point, generation: generation, action)
        }
        return Menu {
            if LioRedesignFlags.current[.tripHome], (attachComposerChip != nil && currentAccountID != nil) || prefillChat != nil {
                Button {
                    perform { _ in
                        if let attachComposerChip, let accountID = currentAccountID,
                           let chip = LioComposerContextChip(
                               kind: point.kind == .hotel ? .hotel : .tripStop,
                               id: point.placeID ?? point.id,
                               labelZH: point.nameZH.isEmpty ? point.nameEN : point.nameZH,
                               labelEN: point.nameEN.isEmpty ? point.nameZH : point.nameEN,
                               ownerAccountID: accountID
                           ) {
                            attachComposerChip(chip)
                        } else if let prefillChat {
                            let prefix = LioTripCanvasCopy.changePrefix(day: dayNumber(position), name: point.name(language), language: language)
                            prefillChat(prefix)
                        }
                    }
                } label: {
                    Label(LioTripCanvasCopy.askLio(language), systemImage: "bubble.left")
                }
                .accessibilityIdentifier("lio.trip-canvas.ask-lio")
            }
            if let stamp, !hasArrived {
                Button {
                    perform { _ in
                        guard let activePassport, passport.mark(stamp, in: activePassport) else { return }
                        if LioShareLion.enabled { showArrivalCard(stamp, point: point, store: activePassport) }
                    }
                } label: {
                    Label(LioTripCanvasCopy.markArrival(language), systemImage: "checkmark.seal")
                }
                .accessibilityIdentifier("lio.trip-canvas.mark-arrival")
            }
            if let stamp, hasArrived, LioShareLion.enabled, let activePassport {
                Button {
                    perform { _ in
                        showArrivalCard(stamp, point: point, store: activePassport)
                    }
                } label: {
                    Label(LioArrivalCardCopy.share.text(language), systemImage: "square.and.arrow.up")
                }
                .accessibilityIdentifier("lio.trip-canvas.share-arrival")
            }
            Button { perform { model.shift($0, by: -1) } } label: {
                Label(language.pick(
                    en: "Move up",
                    zh: "上移",
                    fr: "Monter",
                    ja: "上へ移動",
                    ru: "Поднять выше",
                    es: "Subir",
                    ko: "위로 이동",
                    de: "Nach oben"
                ), systemImage: "arrow.up")
            }
            Button { perform { model.shift($0, by: 1) } } label: {
                Label(language.pick(
                    en: "Move down",
                    zh: "下移",
                    fr: "Descendre",
                    ja: "下へ移動",
                    ru: "Опустить ниже",
                    es: "Bajar",
                    ko: "아래로 이동",
                    de: "Nach unten"
                ), systemImage: "arrow.down")
            }
            Menu {
                ForEach(canvas.days) { day in
                    if !isOn(day, point) {
                        let dayNum = canvas.dayNumber(day.id) ?? 0
                        Button(language.pick(
                            en: "Day \(dayNum)",
                            zh: "第 \(dayNum) 天",
                            fr: "Jour \(dayNum)",
                            ja: "\(dayNum)日目",
                            ru: "День \(dayNum)",
                            es: "Día \(dayNum)",
                            ko: "\(dayNum)일차",
                            de: "Tag \(dayNum)"
                        )) {
                            perform { model.moveToEnd($0, ofDay: day.id) }
                        }
                    }
                }
            } label: {
                Label(language.pick(
                    en: "Move to day",
                    zh: "移到某一天",
                    fr: "Déplacer vers un jour",
                    ja: "別の日へ移動",
                    ru: "Перенести на день",
                    es: "Mover a un día",
                    ko: "다른 날로 이동",
                    de: "Auf anderen Tag verschieben"
                ), systemImage: "calendar")
            }
            if case .day = position {
                Button { perform { model.moveToWishlist($0) } } label: {
                    Label(language.pick(
                        en: "Move to Want to go",
                        zh: "移到想去",
                        fr: "Déplacer vers Envie d’y aller",
                        ja: "「行きたい」へ移動",
                        ru: "В «Хочу посетить»",
                        es: "Mover a Quiero ir",
                        ko: "가고 싶은 곳으로 이동",
                        de: "Zu „Möchte ich hin“ verschieben"
                    ), systemImage: "heart")
                }
            }
            if case .day = position, let source = replacementSource, model.canReplace(point, using: source) {
                Button {
                    perform { _ in replacing = model.placeForm(for: point, using: source) }
                } label: {
                    Label(language.pick(
                        en: "Replace place",
                        zh: "更换地点",
                        fr: "Remplacer le lieu",
                        ja: "スポットを変更",
                        ru: "Заменить место",
                        es: "Cambiar lugar",
                        ko: "장소 교체",
                        de: "Ort ersetzen"
                    ), systemImage: "arrow.triangle.2.circlepath")
                }
                .accessibilityIdentifier("lio.trip-canvas.replace")
            }
            Button {
                perform { _ in
                    editGeneration = generation
                    editing = point
                }
            } label: {
                Label(canvas.source == .template
                      ? language.pick(
                          en: "Edit display name or time",
                          zh: "改显示名或时段",
                          fr: "Modifier le nom ou l’horaire",
                          ja: "表示名・時間を編集",
                          ru: "Изменить название или время",
                          es: "Editar nombre o tiempo",
                          ko: "표시 이름 또는 시간 수정",
                          de: "Anzeigename oder Zeit bearbeiten"
                      )
                      : language.pick(
                          en: "Edit",
                          zh: "修改",
                          fr: "Modifier",
                          ja: "編集",
                          ru: "Изменить",
                          es: "Editar",
                          ko: "수정",
                          de: "Bearbeiten"
                      ), systemImage: "pencil")
            }
            Button(role: .destructive) {
                if !model.removePresented(point, generation: generation) {
                    replacementProblem = changedStopMessage
                }
            } label: {
                Label(language.pick(
                    en: "Delete",
                    zh: "删除",
                    fr: "Supprimer",
                    ja: "削除",
                    ru: "Удалить",
                    es: "Eliminar",
                    ko: "삭제",
                    de: "Löschen"
                ), systemImage: "trash")
            }
        } label: {
            Image(systemName: "ellipsis.circle")
                .font(.title3)
                .foregroundStyle(LioTheme.inkSecondary)
                .frame(minWidth: 44, minHeight: 44)
                .contentShape(Rectangle())
        }
        .id("\(point.id)-\(generation)")
        .accessibilityLabel(language.pick(
            en: "Actions for \(point.name(language))",
            zh: "\(point.name(language)) 的操作",
            fr: "Actions pour \(point.name(language))",
            ja: "\(point.name(language))の操作",
            ru: "Действия для «\(point.name(language))»",
            es: "Acciones para \(point.name(language))",
            ko: "\(point.name(language)) 작업",
            de: "Aktionen für \(point.name(language))"
        ))
        .accessibilityIdentifier("lio.trip-canvas.menu.\(point.id)")
    }

    private func dayNumber(_ position: Position) -> Int? {
        if case .day(let day, _) = position { return canvas.dayNumber(day.id) }
        return nil
    }

    private func isOn(_ day: LioTripCanvas.Day, _ point: LioTripCanvas.Point) -> Bool {
        day.points.contains { $0.id == point.id }
    }

    // MARK: - Undo

    @ViewBuilder private var undoBar: some View {
        let generation = model.templateGeneration
        if let review = model.placeUndo, let source = replacementSource {
            VStack(alignment: .leading) {
                Text(language.pick(
                    en: "Replaced with ",
                    zh: "已更换为",
                    fr: "Remplacé par ",
                    ja: "変更先：",
                    ru: "Заменено на ",
                    es: "Reemplazado por ",
                    ko: "교체된 장소: ",
                    de: "Ersetzt durch "
                ) + review.change.after.place.displayName(language))
                    .fixedSize(horizontal: false, vertical: true)
                HStack {
                    Button(language.pick(
                        en: "Undo replacement",
                        zh: "撤销换地点",
                        fr: "Annuler le remplacement",
                        ja: "変更を取り消す",
                        ru: "Отменить замену",
                        es: "Deshacer cambio",
                        ko: "장소 교체 취소",
                        de: "Ersetzung rückgängig"
                    )) {
                        guard model.isCurrentPresentation(generation), model.placeUndo != nil else { return }
                        do { try model.undoReplacement(using: source) }
                        catch { replacementProblem = replacementFailure(error, language) }
                    }
                    .frame(minHeight: 44)
                    .accessibilityIdentifier("lio.replace.undo")
                    Spacer()
                    Button(language.pick(
                        en: "Dismiss",
                        zh: "关闭",
                        fr: "Fermer",
                        ja: "閉じる",
                        ru: "Скрыть",
                        es: "Cerrar",
                        ko: "닫기",
                        de: "Schließen"
                    )) {
                        if model.isCurrentPresentation(generation) { model.dismissReplacement() }
                    }
                }
                .frame(minHeight: 44)
            }
            .padding(LioTheme.Spacing.sm)
            .lioCard(RoundedRectangle(cornerRadius: LioTheme.Radius.card))
            .padding(.horizontal, LioTheme.Spacing.md)
            .accessibilityElement(children: .contain)
            .accessibilityIdentifier("lio.replace.undo-bar")
        } else if let notice = model.notice, model.canUndo {
            let layout = typeSize.isAccessibilitySize
                ? AnyLayout(VStackLayout(alignment: .leading, spacing: LioTheme.Spacing.xs))
                : AnyLayout(HStackLayout(spacing: LioTheme.Spacing.sm))
            layout {
                Text(notice.text(language))
                    .font(.subheadline).foregroundStyle(LioTheme.ink)
                    .lineLimit(2)
                    .frame(maxWidth: .infinity, alignment: .leading)
                HStack(spacing: LioTheme.Spacing.sm) {
                    Button {
                        guard model.isCurrentPresentation(generation), model.notice == notice else { return }
                        model.undo()
                    } label: {
                        Text(language.pick(
                            en: "Undo",
                            zh: "撤销",
                            fr: "Annuler",
                            ja: "元に戻す",
                            ru: "Отменить",
                            es: "Deshacer",
                            ko: "실행 취소",
                            de: "Rückgängig"
                        ))
                            .font(.subheadline.weight(.semibold)).foregroundStyle(LioTheme.vermilion)
                            .frame(minWidth: 44, minHeight: 44)
                    }
                    .accessibilityIdentifier("lio.trip-canvas.undo")
                    Button {
                        guard model.isCurrentPresentation(generation), model.notice == notice else { return }
                        model.dismissNotice()
                    } label: {
                        Image(systemName: "xmark").font(.footnote.weight(.semibold)).foregroundStyle(LioTheme.inkSecondary)
                            .frame(minWidth: 44, minHeight: 44)
                    }
                    .accessibilityLabel(language.pick(
                        en: "Dismiss",
                        zh: "关闭",
                        fr: "Fermer",
                        ja: "閉じる",
                        ru: "Скрыть",
                        es: "Cerrar",
                        ko: "닫기",
                        de: "Schließen"
                    ))
                    .accessibilityIdentifier("lio.trip-canvas.undo-dismiss")
                }
            }
            .padding(.horizontal, LioTheme.Spacing.md)
            .lioCard(RoundedRectangle(cornerRadius: LioTheme.Radius.card))
            .padding(.horizontal, LioTheme.Spacing.md)
            .padding(.bottom, LioTheme.Spacing.xs)
            .accessibilityElement(children: .contain)
            .accessibilityIdentifier("lio.trip-canvas.undo-bar")
        }
    }
}

private extension View {
    /// A vermilion outline while a drag is over this view; no layout change.
    func outlined(_ on: Bool, radius: CGFloat = LioTheme.Radius.card) -> some View {
        overlay {
            if on {
                RoundedRectangle(cornerRadius: radius).stroke(LioTheme.vermilion, lineWidth: 2)
                    .allowsHitTesting(false)
                    .accessibilityHidden(true)
            }
        }
    }
}

/// Only an explicit selection carries a checked place. Typed text never grants navigation.
private struct LioTemplatePlaceSheet: View {
    let language: LioLanguage
    let model: LioTripCanvasModel
    let form: LioTripCanvasModel.PlaceForm
    @Environment(\.lioSavedPlans) private var source
    @Environment(\.dismiss) private var dismiss
    @State private var query = ""
    @State private var review: LioTripCanvasModel.PlaceReview?
    @State private var problem: String?

    var body: some View {
        NavigationStack {
            Form {
                if let problem {
                    Text(problem).accessibilityIdentifier("lio.replace.problem")
                }
                if let review {
                    comparison(review)
                } else {
                    choices
                }
            }
            .navigationTitle(language.pick(
                en: "Replace place",
                zh: "更换地点",
                fr: "Remplacer le lieu",
                ja: "スポットを変更",
                ru: "Заменить место",
                es: "Cambiar lugar",
                ko: "장소 교체",
                de: "Ort ersetzen"
            ))
            .navigationBarTitleDisplayMode(.inline)
            .toolbar {
                ToolbarItem(placement: .cancellationAction) {
                    Button(language.pick(
                        en: "Cancel",
                        zh: "取消",
                        fr: "Annuler",
                        ja: "キャンセル",
                        ru: "Отмена",
                        es: "Cancelar",
                        ko: "취소",
                        de: "Abbrechen"
                    )) { dismiss() }
                        .accessibilityIdentifier("lio.replace.cancel")
                }
            }
        }
        .onDisappear {
            review?.cancel()
            model.closePlaceForm(form)
        }
    }

    @ViewBuilder private var choices: some View {
        Section(language.pick(
            en: "Replace",
            zh: "当前地点",
            fr: "Lieu actuel",
            ja: "現在のスポット",
            ru: "Заменить",
            es: "Lugar actual",
            ko: "현재 장소",
            de: "Ersetzen"
        )) {
            Text(form.point.name(language))
            TextField(language.pick(
                en: "Search or type a place",
                zh: "搜索或输入地点",
                fr: "Rechercher ou saisir un lieu",
                ja: "場所を検索または入力",
                ru: "Найдите или введите место",
                es: "Busca o escribe un lugar",
                ko: "장소 검색 또는 입력",
                de: "Ort suchen oder eingeben"
            ), text: $query)
                .accessibilityIdentifier("lio.replace.search")
            if !query.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty {
                Button(language.pick(
                    en: "Use text only · no navigation",
                    zh: "仅使用文字 · 不可导航",
                    fr: "Texte uniquement · sans navigation",
                    ja: "テキストのみ使用 · ナビ不可",
                    ru: "Только текст · без навигации",
                    es: "Solo texto · sin navegación",
                    ko: "텍스트만 사용 · 길찾기 불가",
                    de: "Nur Text verwenden · keine Navigation"
                )) {
                    prepare(.name(query))
                }
                .accessibilityIdentifier("lio.replace.typed")
            }
        }
        ForEach(LioRoadbookTemplates.all(language), id: \.id) { route in
            Section(route.coverTitle(language)) {
                ForEach(route.itinerary.days.flatMap(\.stops).filter(matches), id: \.id) { stop in
                    Button { prepare(.templateStop(stop.id)) } label: {
                        VStack(alignment: .leading) {
                            Text(stop.place.displayName(language))
                            if let address = stop.place.driverAddress {
                                Text(address).font(.footnote).foregroundStyle(.secondary)
                            }
                        }
                    }
                    .accessibilityIdentifier("lio.replace.choice.\(stop.id)")
                }
            }
        }
    }

    private func matches(_ stop: LioRichItinerary.Stop) -> Bool {
        let text = query.trimmingCharacters(in: .whitespacesAndNewlines)
        return stop.place.mapPoint != nil && (text.isEmpty || stop.place.nameZH.localizedCaseInsensitiveContains(text)
            || stop.place.nameEN.localizedCaseInsensitiveContains(text))
    }

    private func prepare(_ destination: LioSavedPlansModel.Destination) {
        guard let source, let proposal = model.preview(form, destination: destination, using: source) else {
            problem = language.pick(
                en: "Check the saved trip or choose a different place.",
                zh: "请核对已保存行程，或选择其他地点。",
                fr: "Vérifiez le voyage enregistré ou choisissez un autre lieu.",
                ja: "保存済みの旅行を確認するか、別の場所を選んでください。",
                ru: "Проверьте сохранённую поездку или выберите другое место.",
                es: "Comprueba el viaje guardado o elige otro lugar.",
                ko: "저장된 여행을 확인하거나 다른 장소를 선택하세요.",
                de: "Prüfe die gespeicherte Reise oder wähle einen anderen Ort."
            )
            return
        }
        problem = nil
        review = proposal
    }

    @ViewBuilder private func comparison(_ proposal: LioTripCanvasModel.PlaceReview) -> some View {
        place(proposal.change.before.place, title: language.pick(
            en: "Before",
            zh: "更换前",
            fr: "Avant",
            ja: "変更前",
            ru: "До",
            es: "Antes",
            ko: "변경 전",
            de: "Vorher"
        ), id: "before")
        place(proposal.change.after.place, title: language.pick(
            en: "After",
            zh: "更换后",
            fr: "Après",
            ja: "変更後",
            ru: "После",
            es: "Después",
            ko: "변경 후",
            de: "Nachher"
        ), id: "after")
        Section {
            if let time = form.point.time {
                Text(language.pick(
                    en: "Time on your timeline: \(time)",
                    zh: "画布时段：\(time)",
                    fr: "Horaire sur votre chronologie : \(time)",
                    ja: "タイムラインの時間：\(time)",
                    ru: "Время в плане: \(time)",
                    es: "Hora en tu cronología: \(time)",
                    ko: "일정 시간: \(time)",
                    de: "Zeit im Zeitplan: \(time)"
                ))
            }
            Text(language.pick(
                en: "Your saved trip, map, roadbook and taxi choices will use this place. Old directions and tips for this stop will be removed. No rides or bookings will change.",
                zh: "本机行程、地图、路书和打车列表将改用新地点。旧地点的相邻路线和提示会移除。不会叫车或改订单。",
                fr: "Votre voyage enregistré, la carte, le carnet et la liste taxi utiliseront ce lieu. Les anciens trajets et conseils de cette étape seront supprimés. Aucune course ni réservation ne sera modifiée.",
                ja: "保存済み旅行・地図・ロードブック・配車リストがこの場所へ更新されます。以前の経路案内やメモは削除されます。配車や予約は変更されません。",
                ru: "Сохранённая поездка, карта, путеводитель и список такси будут использовать это место. Прежние маршруты и подсказки для остановки удалятся. Поездки и бронирования не изменятся.",
                es: "Tu viaje guardado, mapa, guía y lista de taxi usarán este lugar. Se quitarán los trayectos y consejos anteriores de esta parada. No cambiará ningún viaje ni reserva.",
                ko: "저장된 여행, 지도, 로드북, 택시 목록에 이 장소가 적용됩니다. 이전 장소의 이동 경로와 팁은 삭제되며 호출이나 예약은 바뀌지 않습니다.",
                de: "Gespeicherte Reise, Karte, Reisehandbuch und Taxiliste nutzen diesen Ort. Frühere Wegbeschreibungen und Hinweise für diesen Stopp werden entfernt. Fahrten und Buchungen bleiben unverändert."
            ))
            Button(language.pick(
                en: "Confirm replacement",
                zh: "确认更换",
                fr: "Confirmer le remplacement",
                ja: "変更を確定",
                ru: "Подтвердить замену",
                es: "Confirmar cambio",
                ko: "교체 확인",
                de: "Ersetzung bestätigen"
            )) {
                guard let source else { return }
                do {
                    try model.confirm(proposal, using: source)
                    review = nil
                    dismiss()
                } catch {
                    review = nil
                    problem = replacementFailure(error, language)
                }
            }
            .disabled(source?.writable != true)
            .accessibilityIdentifier("lio.replace.confirm")
            Button(language.pick(
                en: "Choose again",
                zh: "重新选择",
                fr: "Choisir à nouveau",
                ja: "選び直す",
                ru: "Выбрать снова",
                es: "Elegir de nuevo",
                ko: "다시 선택",
                de: "Neu wählen"
            )) {
                proposal.cancel()
                review = nil
            }
        }
    }

    private func place(_ place: LioRichItinerary.Place, title: String, id: String) -> some View {
        Section(title) {
            Text(place.displayName(language)).accessibilityIdentifier("lio.replace.\(id)")
            if let address = place.driverAddress, place.mapPoint != nil {
                Text(address)
            } else {
                Text(language.pick(
                    en: "Unverified · no navigation or taxi destination",
                    zh: "位置未经确认 · 不可导航或用作打车目的地",
                    fr: "Non vérifié · pas de navigation ni de destination taxi",
                    ja: "位置未確認 · ナビ・配車先には使えません",
                    ru: "Не подтверждено · без навигации и выбора в такси",
                    es: "Sin verificar · sin navegación ni destino de taxi",
                    ko: "위치 미확인 · 길찾기 및 택시 목적지 불가",
                    de: "Unbestätigt · keine Navigation oder Taxiziel"
                ))
                    .accessibilityIdentifier("lio.replace.unverified")
            }
        }
    }
}

private func replacementFailure(_ error: Error, _ language: LioLanguage) -> String {
    switch error {
    case LioSavedPlansModel.PlaceChangeError.readBackRequired:
        language.pick(
            en: "Save unconfirmed. Reopen the saved trip to check before editing again.",
            zh: "保存结果未确认。请重新打开已保存行程核对后再操作。",
            fr: "Enregistrement non confirmé. Rouvrez le voyage enregistré pour vérifier avant de modifier à nouveau.",
            ja: "保存状態を確認できませんでした。保存済みの旅行を開き直してから再度編集してください。",
            ru: "Сохранение не подтверждено. Откройте сохранённую поездку снова и проверьте перед правкой.",
            es: "Guardado sin confirmar. Vuelve a abrir el viaje guardado para comprobarlo antes de editar.",
            ko: "저장 여부를 확인하지 못했습니다. 저장된 여행을 다시 열어 확인한 뒤 편집하세요.",
            de: "Speicherung unbestätigt. Öffne die gespeicherte Reise erneut und prüfe sie vor weiteren Änderungen."
        )
    case LioSavedPlansModel.PlaceChangeError.changed, is CancellationError:
        language.pick(
            en: "Trip changed. Reopen the saved trip to review it.",
            zh: "行程已变化，请重新打开已保存行程核对。",
            fr: "Le voyage a changé. Rouvrez le voyage enregistré pour le consulter.",
            ja: "旅行が変更されました。保存済みの旅行を開き直して確認してください。",
            ru: "Поездка изменилась. Откройте сохранённую поездку снова для проверки.",
            es: "El viaje ha cambiado. Vuelve a abrir el viaje guardado para revisarlo.",
            ko: "여행이 변경되었습니다. 저장된 여행을 다시 열어 확인해 주세요.",
            de: "Die Reise hat sich geändert. Öffne die gespeicherte Reise erneut zur Prüfung."
        )
    default:
        language.pick(
            en: "Could not update this trip. Check the saved trip.",
            zh: "未能更新，请核对已保存行程。",
            fr: "Impossible de mettre à jour ce voyage. Vérifiez le voyage enregistré.",
            ja: "この旅行を更新できませんでした。保存済みの旅行を確認してください。",
            ru: "Не удалось обновить поездку. Проверьте сохранённую поездку.",
            es: "No se pudo actualizar este viaje. Comprueba el viaje guardado.",
            ko: "이 여행을 업데이트하지 못했습니다. 저장된 여행을 확인해 주세요.",
            de: "Diese Reise konnte nicht aktualisiert werden. Prüfe die gespeicherte Reise."
        )
    }
}


private struct LioTripCanvasTimeSheet: View {
    let language: LioLanguage
    let draft: LioTripCanvasModel.TimeDraft
    let save: (String) -> LioTripCanvasModel.TimeResult
    @Environment(\.dismiss) private var dismiss
    @FocusState private var enteringTime: Bool
    @AccessibilityFocusState private var readingProblem: Bool
    @State private var time: String
    @State private var problem: String?
    @State private var saved = false

    init(language: LioLanguage, draft: LioTripCanvasModel.TimeDraft,
         save: @escaping (String) -> LioTripCanvasModel.TimeResult) {
        self.language = language
        self.draft = draft
        self.save = save
        _time = State(initialValue: draft.point.time ?? "")
    }

    var body: some View {
        NavigationStack {
            Form {
                Section {
                    TextField(language.pick(
                        en: "Time or part of day",
                        zh: "时间或时段",
                        fr: "Heure ou moment de la journée",
                        ja: "時刻または時間帯",
                        ru: "Время или часть дня",
                        es: "Hora o momento del día",
                        ko: "시간 또는 시간대",
                        de: "Uhrzeit oder Tageszeit"
                    ), text: $time, axis: .vertical)
                        .focused($enteringTime)
                        .lineLimit(1...3)
                        .accessibilityIdentifier("lio.trip-canvas.time.field")
                    if let problem {
                        HStack(alignment: .firstTextBaseline) {
                            Image(systemName: "exclamationmark.triangle").accessibilityHidden(true)
                            Text(problem)
                                .fixedSize(horizontal: false, vertical: true)
                                .accessibilityIdentifier("lio.trip-canvas.time.problem")
                                .accessibilityFocused($readingProblem)
                        }
                    }
                    Button(language.pick(
                        en: "Clear time",
                        zh: "清空时段",
                        fr: "Effacer l’horaire",
                        ja: "時間をクリア",
                        ru: "Очистить время",
                        es: "Borrar hora",
                        ko: "시간 지우기",
                        de: "Zeit löschen"
                    )) {
                        time = ""
                        problem = nil
                        enteringTime = true
                    }
                    .disabled(time.isEmpty)
                    .accessibilityIdentifier("lio.trip-canvas.time.clear")
                } header: {
                    Text(draft.point.name(language)).textCase(nil)
                } footer: {
                    Text(language.pick(
                        en: "For example, 09:30 or afternoon.",
                        zh: "例如 09:30 或下午。",
                        fr: "Par exemple : 09:30 ou après-midi.",
                        ja: "例：09:30 や午後。",
                        ru: "Например, 09:30 или днём.",
                        es: "Por ejemplo, 09:30 o por la tarde.",
                        ko: "예: 09:30 또는 오후.",
                        de: "Zum Beispiel 09:30 oder Nachmittag."
                    ))
                }
                .lioRow()
            }
            .lioPage()
            .navigationTitle(language.pick(
                en: "Edit time",
                zh: "修改时段",
                fr: "Modifier l’horaire",
                ja: "時間を編集",
                ru: "Изменить время",
                es: "Editar hora",
                ko: "시간 수정",
                de: "Zeit bearbeiten"
            ))
            .navigationBarTitleDisplayMode(.inline)
            .toolbar {
                ToolbarItem(placement: .cancellationAction) {
                    Button(language.pick(
                        en: "Cancel",
                        zh: "取消",
                        fr: "Annuler",
                        ja: "キャンセル",
                        ru: "Отмена",
                        es: "Cancelar",
                        ko: "취소",
                        de: "Abbrechen"
                    )) { dismiss() }
                }
                ToolbarItem(placement: .confirmationAction) {
                    Button(language.pick(
                        en: "Save",
                        zh: "保存",
                        fr: "Enregistrer",
                        ja: "保存",
                        ru: "Сохранить",
                        es: "Guardar",
                        ko: "저장",
                        de: "Speichern"
                    ), action: submit)
                        .disabled(saved)
                        .accessibilityIdentifier("lio.trip-canvas.time.save")
                }
            }
            .onAppear { enteringTime = true }
            .onChange(of: time) { problem = nil }
        }
        .interactiveDismissDisabled(time != (draft.point.time ?? ""))
    }

    private func submit() {
        guard !saved else { return }
        switch save(time) {
        case .saved, .unchanged:
            saved = true
            dismiss()
            return
        case .tooLong:
            let limit = LioTripCanvas.maximumTimeLength
            problem = language.pick(
                en: "Use up to \(limit) characters.",
                zh: "时段最多 \(limit) 个字符。",
                fr: "Utilisez au maximum \(limit) caractères.",
                ja: "\(limit)文字以内で入力してください。",
                ru: "Не более \(limit) символов.",
                es: "Usa como máximo \(limit) caracteres.",
                ko: "최대 \(limit)자까지 입력할 수 있습니다.",
                de: "Maximal \(limit) Zeichen verwenden."
            )
        case .unavailable:
            problem = language.pick(
                en: "This trip is no longer available.",
                zh: "这趟行程暂时无法使用。",
                fr: "Ce voyage n’est plus disponible.",
                ja: "この旅行は利用できなくなりました。",
                ru: "Эта поездка больше недоступна.",
                es: "Este viaje ya no está disponible.",
                ko: "이 여행은 더 이상 이용할 수 없습니다.",
                de: "Diese Reise ist nicht mehr verfügbar."
            )
        case .changed:
            problem = language.pick(
                en: "The trip changed. Check the stop before editing again.",
                zh: "行程有变化，请核对地点后重新修改。",
                fr: "Le voyage a changé. Vérifiez l’étape avant de la modifier.",
                ja: "旅行が変更されました。編集前にスポットを確認してください。",
                ru: "Поездка изменилась. Проверьте остановку перед повторной правкой.",
                es: "El viaje ha cambiado. Comprueba la parada antes de volver a editar.",
                ko: "여행이 변경되었습니다. 다시 수정하기 전에 장소를 확인하세요.",
                de: "Die Reise hat sich geändert. Prüfe den Stopp, bevor du erneut bearbeitest."
            )
        case .notSaved:
            problem = language.pick(
                en: "Could not save on this phone. Your text is still here.",
                zh: "未能保存到本机，已保留输入内容。",
                fr: "Impossible d’enregistrer sur ce téléphone. Votre texte est conservé.",
                ja: "この端末に保存できませんでした。入力内容は残っています。",
                ru: "Не удалось сохранить на телефоне. Введённый текст сохранён.",
                es: "No se pudo guardar en este teléfono. Tu texto sigue aquí.",
                ko: "이 기기에 저장하지 못했습니다. 입력한 내용은 그대로 남아 있습니다.",
                de: "Konnte auf diesem iPhone nicht gespeichert werden. Dein Text bleibt erhalten."
            )
        }
        enteringTime = false
        readingProblem = true
    }
}

private struct LioTripCanvasAddStopSheet: View {
    let language: LioLanguage
    let draft: LioTripCanvasModel.StopDraft
    let save: (String, String) -> LioTripCanvasModel.AddStopResult
    @Environment(\.dismiss) private var dismiss
    @FocusState private var enteringName: Bool
    @State private var name = ""
    @State private var time = ""
    @State private var problem: String?
    @State private var saved = false

    var body: some View {
        NavigationStack {
            Form {
                Section {
                    if let problem {
                        Label(problem, systemImage: "exclamationmark.triangle")
                            .fixedSize(horizontal: false, vertical: true)
                            .accessibilityIdentifier("lio.trip-canvas.add.problem")
                    }
                    TextField(language.pick(
                        en: "Place name",
                        zh: "地点名称",
                        fr: "Nom du lieu",
                        ja: "場所名",
                        ru: "Название места",
                        es: "Nombre del lugar",
                        ko: "장소 이름",
                        de: "Ortsname"
                    ), text: $name)
                        .focused($enteringName)
                        .accessibilityIdentifier("lio.trip-canvas.add.name")
                    TextField(language.pick(
                        en: "Time (optional)",
                        zh: "时段（选填）",
                        fr: "Horaire (facultatif)",
                        ja: "時間（任意）",
                        ru: "Время (необязательно)",
                        es: "Hora (opcional)",
                        ko: "시간 (선택)",
                        de: "Zeit (optional)"
                    ), text: $time)
                        .accessibilityIdentifier("lio.trip-canvas.add.time")
                } header: {
                    Text(LioTripCanvasDayCopy.title(number: draft.number, date: draft.date, language))
                } footer: {
                    Text(language.pick(
                        en: "This stop will go last on this day, on this phone only.",
                        zh: "将加在当天最后，保存在这台手机上。",
                        fr: "Cette étape sera ajoutée en fin de journée, sur ce téléphone uniquement.",
                        ja: "このスポットはその日の最後に追加され、この端末のみに保存されます。",
                        ru: "Эта остановка добавится в конец дня и сохранится только на этом телефоне.",
                        es: "Esta parada se añadirá al final del día, solo en este teléfono.",
                        ko: "이 장소는 해당 날짜의 마지막에 추가되며 이 기기에만 저장됩니다.",
                        de: "Dieser Stopp wird am Ende dieses Tages nur auf diesem iPhone hinzugefügt."
                    ))
                }
                .lioRow()
            }
            .lioPage()
            .navigationTitle(language.pick(
                en: "Add a stop",
                zh: "添加地点",
                fr: "Ajouter une étape",
                ja: "スポットを追加",
                ru: "Добавить остановку",
                es: "Añadir parada",
                ko: "장소 추가",
                de: "Stopp hinzufügen"
            ))
            .navigationBarTitleDisplayMode(.inline)
            .toolbar {
                ToolbarItem(placement: .cancellationAction) {
                    Button(language.pick(
                        en: "Cancel",
                        zh: "取消",
                        fr: "Annuler",
                        ja: "キャンセル",
                        ru: "Отмена",
                        es: "Cancelar",
                        ko: "취소",
                        de: "Abbrechen"
                    )) { dismiss() }
                }
                ToolbarItem(placement: .confirmationAction) {
                    Button(language.pick(
                        en: "Add",
                        zh: "添加",
                        fr: "Ajouter",
                        ja: "追加",
                        ru: "Добавить",
                        es: "Añadir",
                        ko: "추가",
                        de: "Hinzufügen"
                    ), action: submit)
                        .disabled(saved || name.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty)
                        .accessibilityIdentifier("lio.trip-canvas.add.save")
                }
            }
            .onAppear { enteringName = true }
        }
        .interactiveDismissDisabled(!name.isEmpty || !time.isEmpty)
    }

    private func submit() {
        guard !saved else { return }
        switch save(name, time) {
        case .added:
            saved = true
            dismiss()
        case .changed:
            problem = language.pick(
                en: "This trip changed. Check the day before adding your stop.",
                zh: "行程有变化，请先核对日期再添加。",
                fr: "Ce voyage a changé. Vérifiez le jour avant d’ajouter votre étape.",
                ja: "旅行が変更されました。スポットを追加する前に日付を確認してください。",
                ru: "Поездка изменилась. Проверьте день перед добавлением остановки.",
                es: "Este viaje ha cambiado. Comprueba el día antes de añadir tu parada.",
                ko: "여행이 변경되었습니다. 장소를 추가하기 전에 날짜를 확인하세요.",
                de: "Diese Reise hat sich geändert. Prüfe den Tag, bevor du deinen Stopp hinzufügst."
            )
        case .unavailable:
            problem = language.pick(
                en: "This trip is no longer available.",
                zh: "这趟行程暂时无法使用。",
                fr: "Ce voyage n’est plus disponible.",
                ja: "この旅行は利用できなくなりました。",
                ru: "Эта поездка больше недоступна.",
                es: "Este viaje ya no está disponible.",
                ko: "이 여행은 더 이상 이용할 수 없습니다.",
                de: "Diese Reise ist nicht mehr verfügbar."
            )
        case .invalid:
            let maxName = LioTripCanvas.maximumNameLength
            let maxTime = LioTripCanvas.maximumTimeLength
            problem = language.pick(
                en: "Use up to \(maxName) characters for the name and \(maxTime) for the time. Check that the trip has space.",
                zh: "名称最多 \(maxName) 个字符，时段最多 \(maxTime) 个字符。请确认行程还有空位。",
                fr: "Utilisez au plus \(maxName) caractères pour le nom et \(maxTime) pour l’horaire. Vérifiez qu’il reste de la place dans le voyage.",
                ja: "名前は\(maxName)文字以内、時間は\(maxTime)文字以内で入力し、行程の空きもご確認ください。",
                ru: "До \(maxName) символов для названия и до \(maxTime) для времени. Убедитесь, что в поездке есть место.",
                es: "Usa como máximo \(maxName) caracteres para el nombre y \(maxTime) para la hora. Comprueba que haya espacio en el viaje.",
                ko: "이름은 최대 \(maxName)자, 시간은 최대 \(maxTime)자까지 가능합니다. 일정에 여유가 있는지 확인하세요.",
                de: "Maximal \(maxName) Zeichen für den Namen und \(maxTime) für die Zeit. Prüfe, ob noch Platz in der Reise ist."
            )
        case .notSaved:
            problem = language.pick(
                en: "Could not save on this phone. Your text is still here.",
                zh: "未能保存到本机，已保留输入内容。",
                fr: "Impossible d’enregistrer sur ce téléphone. Votre texte est conservé.",
                ja: "この端末に保存できませんでした。入力内容は残っています。",
                ru: "Не удалось сохранить на телефоне. Введённый текст сохранён.",
                es: "No se pudo guardar en este teléfono. Tu texto sigue aquí.",
                ko: "이 기기에 저장하지 못했습니다. 입력한 내용은 그대로 남아 있습니다.",
                de: "Konnte auf diesem iPhone nicht gespeichert werden. Dein Text bleibt erhalten."
            )
        }
    }
}

/// Edits a point's name and time. Saving a point changed at all makes it the traveller's.
private struct LioTripCanvasEditSheet: View {
    let language: LioLanguage
    let point: LioTripCanvas.Point
    let template: Bool
    /// What the traveller changed: the name, and the time (a time cleared is `.some(nil)`); nil for what they left alone.
    let save: (String?, String??) -> Void
    @State private var name: String
    @State private var time: String
    @Environment(\.dismiss) private var dismiss

    init(language: LioLanguage, point: LioTripCanvas.Point, template: Bool, save: @escaping (String?, String??) -> Void) {
        self.language = language
        self.point = point
        self.template = template
        self.save = save
        _name = State(initialValue: point.name(language))
        _time = State(initialValue: point.time ?? "")
    }

    var body: some View {
        NavigationStack {
            Form {
                Section(language.pick(
                    en: "Name",
                    zh: "名称",
                    fr: "Nom",
                    ja: "名前",
                    ru: "Название",
                    es: "Nombre",
                    ko: "이름",
                    de: "Name"
                )) {
                    if template, point.kind == .unspecified, point.coordinate == nil,
                       LioRoadbookTemplates.checked[point.id] != nil {
                        Text(language.pick(
                            en: "This label is temporary. Use Replace place to change the saved destination.",
                            zh: "此显示名仅供本次查看。要更改已保存的地点，请使用“更换地点”。",
                            fr: "Ce libellé est temporaire. Utilisez Remplacer le lieu pour changer la destination enregistrée.",
                            ja: "この表示名は一時的なものです。保存済みの目的地を変えるには「スポットを変更」を使ってください。",
                            ru: "Эта подпись временная. Чтобы изменить сохранённое место, используйте «Заменить место».",
                            es: "Esta etiqueta es temporal. Usa Cambiar lugar para cambiar el destino guardado.",
                            ko: "이 표시 이름은 임시입니다. 저장된 목적지를 변경하려면 ‘장소 교체’를 사용하세요.",
                            de: "Diese Beschriftung ist vorübergehend. Nutze „Ort ersetzen“, um das gespeicherte Ziel zu ändern."
                        ))
                    }
                    TextField(language.pick(
                        en: "Name",
                        zh: "名称",
                        fr: "Nom",
                        ja: "名前",
                        ru: "Название",
                        es: "Nombre",
                        ko: "이름",
                        de: "Name"
                    ), text: $name)
                        .accessibilityIdentifier("lio.trip-canvas.edit.name")
                }
                .lioRow()
                Section(language.pick(
                    en: "Time",
                    zh: "时段",
                    fr: "Horaire",
                    ja: "時間",
                    ru: "Время",
                    es: "Hora",
                    ko: "시간",
                    de: "Zeit"
                )) {
                    TextField(language.pick(
                        en: "For example 09:30",
                        zh: "例如 09:30",
                        fr: "Par exemple 09:30",
                        ja: "例：09:30",
                        ru: "Например 09:30",
                        es: "Por ejemplo 09:30",
                        ko: "예: 09:30",
                        de: "Zum Beispiel 09:30"
                    ), text: $time)
                        .accessibilityIdentifier("lio.trip-canvas.edit.time")
                }
                .lioRow()
            }
            .lioPage()
            .navigationTitle(template
                             ? language.pick(
                                 en: "Display name and time",
                                 zh: "显示名和时段",
                                 fr: "Nom affiché et horaire",
                                 ja: "表示名と時間",
                                 ru: "Название и время",
                                 es: "Nombre y horario",
                                 ko: "표시 이름과 시간",
                                 de: "Anzeigename und Zeit"
                             )
                             : language.pick(
                                 en: "Edit place",
                                 zh: "修改地点",
                                 fr: "Modifier le lieu",
                                 ja: "スポットを編集",
                                 ru: "Изменить место",
                                 es: "Editar lugar",
                                 ko: "장소 수정",
                                 de: "Ort bearbeiten"
                             ))
            .navigationBarTitleDisplayMode(.inline)
            .toolbar {
                ToolbarItem(placement: .cancellationAction) {
                    Button(language.pick(
                        en: "Cancel",
                        zh: "取消",
                        fr: "Annuler",
                        ja: "キャンセル",
                        ru: "Отмена",
                        es: "Cancelar",
                        ko: "취소",
                        de: "Abbrechen"
                    )) { dismiss() }
                }
                ToolbarItem(placement: .confirmationAction) {
                    Button(language.pick(
                        en: "Save",
                        zh: "保存",
                        fr: "Enregistrer",
                        ja: "保存",
                        ru: "Сохранить",
                        es: "Guardar",
                        ko: "저장",
                        de: "Speichern"
                    )) {
                        // Only what the traveller changed is passed on, so an untouched field never marks the point.
                        let cleanTime = time.trimmingCharacters(in: .whitespacesAndNewlines)
                        save(name == point.name(language) ? nil : name,
                             cleanTime == (point.time ?? "") ? nil : .some(cleanTime.isEmpty ? nil : cleanTime))
                        dismiss()
                    }
                    .disabled(name.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty)
                    .accessibilityIdentifier("lio.trip-canvas.edit.save")
                }
            }
        }
        .presentationDetents([.medium])
    }
}
#endif
