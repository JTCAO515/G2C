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
                Text(language.text("This trip is unavailable in this session.", "当前会话无法查看这趟行程。"))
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
                Label(language.text("Trip details unavailable. Previous trip locations are hidden.",
                                    "无法查看行程详情，已隐藏之前的地点标记。"),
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
                Label(language.text("This change could not be saved on this phone.", "这次改动没能存到手机上。"),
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
        .alert(language.text("Place change", "更换地点"), isPresented: Binding(
            get: { replacementProblem != nil }, set: { if !$0 { replacementProblem = nil } }
        )) {
            Button(language.text("OK", "好")) {}
        } message: {
            if let replacementProblem { Text(replacementProblem) }
        }
        .sheet(item: $editing) { point in
            let generation = editGeneration
            LioTripCanvasEditSheet(language: language, point: point, template: canvas.source == .template) { name, time in
                guard let generation, model.performPresented(point, generation: generation, { id in
                    model.edit(id, name: name, in: language, time: time)
                }) else {
                    replacementProblem = language.text("The trip changed. Check the place before editing.", "行程有变化，请核对地点后重新修改。")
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
            Text(canvas.title.isEmpty ? language.text("Your China trip", "这趟中国之行") : canvas.title)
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
        let line = language.text("\(days) days · \(placed) places", "\(days) 天 · \(placed) 个地点")
        let wishes = canvas.wishlist.count
        return wishes == 0 ? line : line + language.text(" · \(wishes) to go", " · 想去 \(wishes) 个")
    }

    /// Timeline and map. The map is T-3's; until it is wired the tab says so instead of doing nothing.
    private var modePicker: some View {
        Picker(language.text("View", "视图"), selection: $mode) {
            Text(language.text("Timeline", "时间线")).tag(Mode.timeline)
            Text(language.text("Map", "地图")).tag(Mode.map)
        }
        .pickerStyle(.segmented)
        .accessibilityIdentifier("lio.trip-canvas.mode")
    }

    @ViewBuilder private var mapSlot: some View {
        if let map {
            let display = model.mapCanvas
            if !model.sourceUnavailable, display != canvas {
                Label(language.text("Your edits are kept. Map pins that conflict with the current trip are hidden.",
                                    "已保留你的编辑。与当前行程不一致的地图标记已隐藏。"),
                      systemImage: "exclamationmark.triangle")
                    .font(.footnote).foregroundStyle(LioTheme.inkSecondary)
            }
            // Dismiss any old pin or driver sheet when its source disappears.
            map(display).id(model.sourceUnavailable)
        } else {
            VStack(spacing: LioTheme.Spacing.xs) {
                Image(systemName: "map").font(.title).foregroundStyle(LioTheme.inkSecondary).accessibilityHidden(true)
                Text(LioRedesignFlags.current[.tripHome] ? LioTripCanvasCopy.mapPlaceholder(language)
                    : language.text("The map view is coming soon.", "地图视图即将上线。"))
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
            Label(language.text("Add a day", "加一天"), systemImage: "plus")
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
            Text(language.text("No days planned yet", "还没有按天的安排"))
                .font(.headline).foregroundStyle(LioTheme.ink)
            Text(language.text("Plan a trip with Lio and save it, and its days appear here. You can also add days and places yourself.",
                               "和 Lio 聊一段行程并保存，每一天就会出现在这里。也可以自己加天数和地点。"))
                .font(.subheadline).foregroundStyle(LioTheme.inkSecondary)
                .fixedSize(horizontal: false, vertical: true)
            if let openChat {
                Button(action: openChat) { Text(language.text("Plan with Lio", "和 Lio 规划")) }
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
                        Text([language.text("Day \(number)", "第 \(number) 天"), day.date].compactMap { $0 }.joined(separator: " · "))
                            .font(.headline).foregroundStyle(LioTheme.ink)
                            .accessibilityAddTraits(.isHeader)
                        if !sub.isEmpty { Text(sub).font(.footnote).foregroundStyle(LioTheme.inkSecondary) }
                    }
                }
            }
            .frame(maxWidth: .infinity, alignment: .leading)
            if model.canAddStop {
                Button { adding = model.stopDraft(for: day) } label: {
                    Label(language.text("Add a stop", "添加地点"), systemImage: "plus")
                        .font(.subheadline.weight(.semibold))
                        .fixedSize(horizontal: false, vertical: true)
                        .frame(minHeight: 44)
                }
                .buttonStyle(.plain)
                .layoutPriority(1)
                .foregroundStyle(LioTheme.vermilion)
                .accessibilityLabel(language.text("Add a stop to day \(number)", "为第 \(number) 天添加地点"))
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
                Text(language.text("Nothing planned yet. Drag a place here.", "这一天还没有安排，把地点拖到这里。"))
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
                Label(language.text("Want to go", "想去"), systemImage: "heart")
                    .font(.headline).foregroundStyle(LioTheme.ink)
                    .accessibilityAddTraits(.isHeader)
                Spacer(minLength: LioTheme.Spacing.xs)
                Text("\(canvas.wishlist.count)").font(.footnote).foregroundStyle(LioTheme.inkSecondary)
            }
            Text(language.text("Keep places here first. Drag one to a day when you know when.",
                               "先存在这里，想好哪天去再拖到那一天。"))
                .font(.footnote).foregroundStyle(LioTheme.inkSecondary)
                .fixedSize(horizontal: false, vertical: true)
            ForEach(Array(canvas.wishlist.enumerated()), id: \.element.id) { index, point in
                pointRow(point, position: .wishlist(index))
            }
            HStack(spacing: LioTheme.Spacing.xs) {
                TextField(language.text("A place you want to go", "想去的地方"), text: $wish)
                    .textFieldStyle(.roundedBorder)
                    .submitLabel(.done)
                    .onSubmit(addWish)
                    .frame(minHeight: 44)
                    .accessibilityIdentifier("lio.trip-canvas.wish-field")
                Button(action: addWish) { Text(language.text("Add", "加入")) }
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
        let title = point.time ?? language.text("Add time", "添加时段")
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
            .accessibilityLabel(language.text("Edit time for \(name)", "修改\(name)的时段"))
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
                        if language == .english, point.nameZH != point.nameEN, !point.nameZH.isEmpty {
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
                Text(language.text("Suggested change", "建议修改"))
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
            let description = leg?.description(language) ?? language.text("Travel to be set", "交通待定")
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
        language.text("This stop changed. Open its menu again.", "地点已变化，请重新打开菜单。")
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
                Label(language.text("Move up", "上移"), systemImage: "arrow.up")
            }
            Button { perform { model.shift($0, by: 1) } } label: {
                Label(language.text("Move down", "下移"), systemImage: "arrow.down")
            }
            Menu {
                ForEach(canvas.days) { day in
                    if !isOn(day, point) {
                        Button(language.text("Day \(canvas.dayNumber(day.id) ?? 0)", "第 \(canvas.dayNumber(day.id) ?? 0) 天")) {
                            perform { model.moveToEnd($0, ofDay: day.id) }
                        }
                    }
                }
            } label: {
                Label(language.text("Move to day", "移到某一天"), systemImage: "calendar")
            }
            if case .day = position {
                Button { perform { model.moveToWishlist($0) } } label: {
                    Label(language.text("Move to Want to go", "移到想去"), systemImage: "heart")
                }
            }
            if case .day = position, let source = replacementSource, model.canReplace(point, using: source) {
                Button {
                    perform { _ in replacing = model.placeForm(for: point, using: source) }
                } label: {
                    Label(language.text("Replace place", "更换地点"), systemImage: "arrow.triangle.2.circlepath")
                }
                .accessibilityIdentifier("lio.trip-canvas.replace")
            }
            Button {
                perform { _ in
                    editGeneration = generation
                    editing = point
                }
            } label: {
                Label(canvas.source == .template ? language.text("Edit display name or time", "改显示名或时段")
                      : language.text("Edit", "修改"), systemImage: "pencil")
            }
            Button(role: .destructive) {
                if !model.removePresented(point, generation: generation) {
                    replacementProblem = changedStopMessage
                }
            } label: {
                Label(language.text("Delete", "删除"), systemImage: "trash")
            }
        } label: {
            Image(systemName: "ellipsis.circle")
                .font(.title3)
                .foregroundStyle(LioTheme.inkSecondary)
                .frame(minWidth: 44, minHeight: 44)
                .contentShape(Rectangle())
        }
        .id("\(point.id)-\(generation)")
        .accessibilityLabel(language.text("Actions for \(point.name(language))", "\(point.name(language)) 的操作"))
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
                Text(language.text("Replaced with ", "已更换为") + review.change.after.place.displayName(language))
                    .fixedSize(horizontal: false, vertical: true)
                HStack {
                    Button(language.text("Undo replacement", "撤销换地点")) {
                        guard model.isCurrentPresentation(generation), model.placeUndo != nil else { return }
                        do { try model.undoReplacement(using: source) }
                        catch { replacementProblem = replacementFailure(error, language) }
                    }
                    .frame(minHeight: 44)
                    .accessibilityIdentifier("lio.replace.undo")
                    Spacer()
                    Button(language.text("Dismiss", "关闭")) {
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
                        Text(language.text("Undo", "撤销"))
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
                    .accessibilityLabel(language.text("Dismiss", "关闭"))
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
            .navigationTitle(language.text("Replace place", "更换地点"))
            .navigationBarTitleDisplayMode(.inline)
            .toolbar {
                ToolbarItem(placement: .cancellationAction) {
                    Button(language.text("Cancel", "取消")) { dismiss() }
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
        Section(language.text("Replace", "当前地点")) {
            Text(form.point.name(language))
            TextField(language.text("Search or type a place", "搜索或输入地点"), text: $query)
                .accessibilityIdentifier("lio.replace.search")
            if !query.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty {
                Button(language.text("Use text only · no navigation", "仅使用文字 · 不可导航")) {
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
            problem = language.text("Check the saved trip or choose a different place.", "请核对已保存行程，或选择其他地点。")
            return
        }
        problem = nil
        review = proposal
    }

    @ViewBuilder private func comparison(_ proposal: LioTripCanvasModel.PlaceReview) -> some View {
        place(proposal.change.before.place, title: language.text("Before", "更换前"), id: "before")
        place(proposal.change.after.place, title: language.text("After", "更换后"), id: "after")
        Section {
            if let time = form.point.time {
                Text(language.text("Time on your timeline: \(time)", "画布时段：\(time)"))
            }
            Text(language.text("Your saved trip, map, roadbook and taxi choices will use this place. Old directions and tips for this stop will be removed. No rides or bookings will change.",
                               "本机行程、地图、路书和打车列表将改用新地点。旧地点的相邻路线和提示会移除。不会叫车或改订单。"))
            Button(language.text("Confirm replacement", "确认更换")) {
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
            Button(language.text("Choose again", "重新选择")) {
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
                Text(language.text("Unverified · no navigation or taxi destination", "位置未经确认 · 不可导航或用作打车目的地"))
                    .accessibilityIdentifier("lio.replace.unverified")
            }
        }
    }
}

private func replacementFailure(_ error: Error, _ language: LioLanguage) -> String {
    switch error {
    case LioSavedPlansModel.PlaceChangeError.readBackRequired:
        language.text("Save unconfirmed. Reopen the saved trip to check before editing again.",
                      "保存结果未确认。请重新打开已保存行程核对后再操作。")
    case LioSavedPlansModel.PlaceChangeError.changed, is CancellationError:
        language.text("Trip changed. Reopen the saved trip to review it.", "行程已变化，请重新打开已保存行程核对。")
    default:
        language.text("Could not update this trip. Check the saved trip.", "未能更新，请核对已保存行程。")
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
                    TextField(language.text("Time or part of day", "时间或时段"), text: $time, axis: .vertical)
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
                    Button(language.text("Clear time", "清空时段")) {
                        time = ""
                        problem = nil
                        enteringTime = true
                    }
                    .disabled(time.isEmpty)
                    .accessibilityIdentifier("lio.trip-canvas.time.clear")
                } header: {
                    Text(draft.point.name(language)).textCase(nil)
                } footer: {
                    Text(language.text("For example, 09:30 or afternoon.", "例如 09:30 或下午。"))
                }
                .lioRow()
            }
            .lioPage()
            .navigationTitle(language.text("Edit time", "修改时段"))
            .navigationBarTitleDisplayMode(.inline)
            .toolbar {
                ToolbarItem(placement: .cancellationAction) {
                    Button(language.text("Cancel", "取消")) { dismiss() }
                }
                ToolbarItem(placement: .confirmationAction) {
                    Button(language.text("Save", "保存"), action: submit)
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
            problem = language.text("Use up to \(limit) characters.", "时段最多 \(limit) 个字符。")
        case .unavailable:
            problem = language.text("This trip is no longer available.", "这趟行程暂时无法使用。")
        case .changed:
            problem = language.text("The trip changed. Check the stop before editing again.", "行程有变化，请核对地点后重新修改。")
        case .notSaved:
            problem = language.text("Could not save on this phone. Your text is still here.", "未能保存到本机，已保留输入内容。")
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
                    TextField(language.text("Place name", "地点名称"), text: $name)
                        .focused($enteringName)
                        .accessibilityIdentifier("lio.trip-canvas.add.name")
                    TextField(language.text("Time (optional)", "时段（选填）"), text: $time)
                        .accessibilityIdentifier("lio.trip-canvas.add.time")
                } header: {
                    Text(LioTripCanvasDayCopy.title(number: draft.number, date: draft.date, language))
                } footer: {
                    Text(language.text("This stop will go last on this day, on this phone only.", "将加在当天最后，保存在这台手机上。"))
                }
                .lioRow()
            }
            .lioPage()
            .navigationTitle(language.text("Add a stop", "添加地点"))
            .navigationBarTitleDisplayMode(.inline)
            .toolbar {
                ToolbarItem(placement: .cancellationAction) {
                    Button(language.text("Cancel", "取消")) { dismiss() }
                }
                ToolbarItem(placement: .confirmationAction) {
                    Button(language.text("Add", "添加"), action: submit)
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
            problem = language.text("This trip changed. Check the day before adding your stop.", "行程有变化，请先核对日期再添加。")
        case .unavailable:
            problem = language.text("This trip is no longer available.", "这趟行程暂时无法使用。")
        case .invalid:
            let maxName = LioTripCanvas.maximumNameLength
            let maxTime = LioTripCanvas.maximumTimeLength
            problem = language.text("Use up to \(maxName) characters for the name and \(maxTime) for the time. Check that the trip has space.",
                                    "名称最多 \(maxName) 个字符，时段最多 \(maxTime) 个字符。请确认行程还有空位。")
        case .notSaved:
            problem = language.text("Could not save on this phone. Your text is still here.", "未能保存到本机，已保留输入内容。")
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
                Section(language.text("Name", "名称")) {
                    if template, point.kind == .unspecified, point.coordinate == nil,
                       LioRoadbookTemplates.checked[point.id] != nil {
                        Text(language.text("This label is temporary. Use Replace place to change the saved destination.",
                                           "此显示名仅供本次查看。要更改已保存的地点，请使用“更换地点”。"))
                    }
                    TextField(language.text("Name", "名称"), text: $name)
                        .accessibilityIdentifier("lio.trip-canvas.edit.name")
                }
                .lioRow()
                Section(language.text("Time", "时段")) {
                    TextField(language.text("For example 09:30", "例如 09:30"), text: $time)
                        .accessibilityIdentifier("lio.trip-canvas.edit.time")
                }
                .lioRow()
            }
            .lioPage()
            .navigationTitle(template ? language.text("Display name and time", "显示名和时段") : language.text("Edit place", "修改地点"))
            .navigationBarTitleDisplayMode(.inline)
            .toolbar {
                ToolbarItem(placement: .cancellationAction) {
                    Button(language.text("Cancel", "取消")) { dismiss() }
                }
                ToolbarItem(placement: .confirmationAction) {
                    Button(language.text("Save", "保存")) {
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
