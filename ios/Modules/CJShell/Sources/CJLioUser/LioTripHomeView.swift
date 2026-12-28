#if os(iOS)
import CJTripClient
import MapKit
import SwiftUI

/// The Trips tab as this trip's home (行程首页 · 办事清单, phase 1), behind `G2CTripHomeEnabled`.
/// Tasks come from `LioTripChecklist`; "Go" opens the tool that does each one, and coming back re-reads the
/// tools' state on this phone. Saved trips and earlier plans stay one tap away in "All trips".
/// #1979: there is no start page. The page opens on "Your China trip" with the six steps in order; a step that
/// needs an answer (passport, arrival day, hotel level) asks for it when "Go" is tapped.
struct LioTripHome: View {
    let language: LioLanguage
    /// Plans saved on this device (#1453), newest first.
    let plans: [LioPlanSummary]
    /// Saved trips are on this phone but were written by a newer app; they are kept, not shown as none.
    var plansUnreadable = false
    /// The saved-trips store, so a template opened from this Roadbook entry can be used as my trip (#1725).
    var savedPlans: LioSavedPlansModel? = nil
    let tools: LioTripHomeTools
    let showAllTrips: () -> Void
    let openChat: () -> Void
    /// Debug previews pin the clock and the zone; nil follows the phone clock anchored to China time (`Asia/Shanghai`).
    var fixedNow: Date?
    var timeZone: TimeZone = LioTripChecklist.beijing
    @State private var model: LioTripHomeModel
    @LioNationalityBinding private var sharedNationality
    /// Debug previews keep the passport in memory instead of the shared setting (#1665 review P3-3).
    @State private var previewNationality = ""
    /// Set by Debug previews only.
    private let keepsSettingsInMemory: Bool
    /// #1979: G4's words under the six steps (items, tips, status lines). Nil when the bundled file fails its checks;
    /// the rows then show as they did before.
    private let todoContent: LioTodoContent?
    /// Sends a chip's sentence to Lio and opens the chat. Chips are left out while the host does not give one.
    private let askLio: ((String) -> Void)?
    /// #1995: `G2CTripCanvasEnabled`. Off, nothing on this page changes.
    private let canvasEnabled: Bool
    private let canvasStore: LioTripCanvasStore?
    /// Active account identifier for attaching minimal, removable `LioComposerContextChip` tags.
    private let currentAccountID: String?
    private var nationality: Binding<String> { keepsSettingsInMemory ? $previewNationality : $sharedNationality }
    @Environment(\.lioTaxiEntry) private var taxiEntry
    @Environment(\.lioMedicalCard) private var medicalCard
    @Environment(\.lioHotelFinder) private var hotelFinder
    @Environment(\.lioReturnHotelModel) private var returnHotelModel
    @Environment(\.lioAttachComposerChip) private var attachComposerChip
    @Environment(\.scenePhase) private var scenePhase
    @Environment(\.dynamicTypeSize) private var typeSize
    @Environment(\.colorScheme) private var colorScheme
    @Environment(\.accessibilityReduceMotion) private var reduceMotion
    @Environment(\.accessibilityReduceTransparency) private var reduceTransparency
    @Environment(LioRouter.self) private var router: LioRouter?
    @AppStorage(LioVisaStayCountdownStore.arrivalKey) private var savedStayArrivalRaw = ""
    @AppStorage(LioVisaStayCountdownStore.policyKey) private var savedStayPolicyRaw = ""
    @State private var sealTrigger = 0
    @Environment(\.openURL) private var openURL
    /// A-8 (#2852): the server's reminder records; nil while the build's reminders are off.
    @Environment(\.lioReminderBoard) private var reminderBoard
    @Environment(\.lioReminderScope) private var reminderScope
    @Environment(\.lioJourneyStore) private var journey
    @Environment(\.lioMissingTripDetails) private var missingDetails
    @Environment(\.lioLocalSupportDraft) private var localSupportDraft
    @Environment(\.lioLocationConsent) private var locationConsent
    @Environment(\.lioConsentSessionIsCurrent) private var sessionIsCurrent
    @Environment(\.lioJourneyLiveActivityController) private var liveActivityController
    @Environment(\.lioMessageDirectory) private var messageDirectory
    @Environment(\.lioRoadbookDirectory) private var roadbookDirectory
    /// The reminder card a notification opened (its `dedupe_key`).
    @State private var openedReminder: String?
    @State private var visaStayExpandTrigger = 0
    @State private var visaStayRevision = 0
    @State private var liveActivityScrollTarget: String?
    /// Plan E two-view state (`Now / Full Plan`) + expandable map overlay, locked in-session so refreshes never auto-jump.
    @State private var tabSession = LioTripsTabSession()
    /// Journey proposal change cards surfaced at the top level of `Full Plan`.
    @State private var changeBoard: LioTripChangeBoard?
    @State private var changeBoardScope: LioTripsBoardScope?
    /// Live canvas snapshot reported by the embedded `Full Plan` canvas so the Map overlay stays in sync.
    @State private var embeddedCanvas: LioTripsEmbeddedCanvasGate.CachedCanvas?
    @State private var selectedMapPointID: String?
    @State private var mapLocateRequest = 0
    @State private var asksMapLocationConsent = false
    @State private var showsMapLocationAlert = false
    @State private var showsMapNavigationAlert = false
    @State private var showsMapStopList = false
    @State private var mapDriver: LioTripMapDriver?
    @State private var mapDriverTemplateID: String?
    @State private var hotelCardDriver: LioTripsHotelMatch?
    @State private var nextStopDriver: LioTripsTodayProjection.NextStop?
    /// In-place stop voucher sheet (personal view) and R12-sanitized public ShowCard sheet.
    @State private var presentedStopPass: LioTripStopPass?
    /// Queued public ShowCard presented inside `presentedStopPass`'s `onDismiss` to avoid UIKit dual-sheet drops.
    @State private var pendingPublicShowCard: LioTripPublicShowCard?
    @State private var presentedPublicShowCard: LioTripPublicShowCard?
    /// Read-only historical journey sheet (`GET /v1/journey/history/{journey_id}`, P11/R09).
    @State private var presentedHistoricalJourneyID: String?
    /// P06: Persistent list of ended cloud trips (survives app restarts).
    @State private var showsEndedJourneyList = false
    /// P06: Concrete reason surfaced when ending a cloud trip fails (state is preserved).
    @State private var endTripErrorMessage: String?
    /// Idempotent `end()` tracking (P11/R09): binds action ID to the exact target journey ID so late settlement never wipes J2.
    @State private var pendingEndActionID: String?
    @State private var pendingEndJourneyID: String?
    @State private var pendingEndTripTitle: String?
    @State private var endJourneyBusy = false
    @State private var deviceImportStatus: LioJourneyDeviceImportCopy.Status = .idle
    @State private var deviceImportBusy = false
    @State private var deviceImportActionID: String?
    @State private var journeyDeleteCoordinator = LioJourneyDeleteCoordinator()
    @State private var journeyDeleteBusy = false
    @State private var journeyDeleteStatus: String?
    @State private var showsEmergencySupport = false
    @Environment(\.lioOpenOfflineEmergencyCard) private var openOfflineEmergencyCard
    @State private var showsLaterStages = false
    @State private var path: [Page] = []
    @State private var refresh = 0
    @State private var hotel: LioStayHotel?
    @State private var reminders: Set<String> = []
    @State private var sheet: Sheet?
    @State private var showsMedicalCard = false
    @State private var confirmsEnd = false
    @State private var shownDone: Set<LioTripStage> = []
    @State private var showsPast = false
    /// The step rows whose words are open (#1979).
    @State private var expandedSteps: Set<String> = []
    /// What to do once the sheet that asked a question has closed (#1979).
    @State private var after: After?

    private struct TabIdentity: Equatable {
        let tripID: String?
        let accountKey: String?
    }

    private struct JourneySyncKey: Equatable {
        let journeyID: String?
        let tripID: String?
        let tripVersion: Int?
        let needsVersion: Int?
        let wishIDs: [String]
        let proposalIDs: [String]
    }

    private var journeySyncKey: JourneySyncKey {
        let snap = journey?.visibleSnapshot
        return JourneySyncKey(
            journeyID: snap?.journey?.journeyID,
            tripID: snap?.trip?.tripID,
            tripVersion: snap?.trip?.version,
            needsVersion: snap?.facts?.needsVersion,
            wishIDs: snap?.wishes.map(\.wishID) ?? [],
            proposalIDs: snap?.proposals.map(\.proposalRef) ?? []
        )
    }

    private var effectiveHotel: LioStayHotel? {
        if let returnHotelModel, returnHotelModel.store != nil {
            return returnHotelModel.hotel
        }
        return hotel
    }

    private var currentBoardScope: LioTripsBoardScope? {
        LioTripsBoardScope.current(journey: journey, storeID: model.storeID)
    }

    enum Page: Hashable { case task(String), schedule, arrival, hotel, roadbook, canvas, templateCanvas(String) }
    private enum Sheet: String, Identifiable {
        case edit, taxi, driver, arrivalDriver, passport, arrival, stay
        var id: Self { self }
    }
    private enum After { case entryPage, hotelSearch }

    init(language: LioLanguage, store: LioTripHomeStore?, plans: [LioPlanSummary], plansUnreadable: Bool = false,
         savedPlans: LioSavedPlansModel? = nil, tools: LioTripHomeTools,
         showAllTrips: @escaping () -> Void, openChat: @escaping () -> Void,
         fixedNow: Date? = nil, timeZone: TimeZone = LioTripChecklist.beijing, model: LioTripHomeModel? = nil,
         keepsSettingsInMemory: Bool = false, canvasEnabled: Bool = LioTripCanvasFeature.enabledInBuild,
         todoContent: LioTodoContent? = LioTodoContent.bundled(), askLio: ((String) -> Void)? = nil,
         currentAccountID: String? = nil) {
        self.language = language
        self.todoContent = todoContent
        self.askLio = askLio
        self.currentAccountID = currentAccountID
        self.keepsSettingsInMemory = keepsSettingsInMemory
        self.canvasEnabled = canvasEnabled
        canvasStore = canvasEnabled ? LioTripCanvasStore(tripHome: store) : nil
        self.plans = plans
        self.plansUnreadable = plansUnreadable
        self.savedPlans = savedPlans
        self.tools = tools
        self.showAllTrips = showAllTrips
        self.openChat = openChat
        self.fixedNow = fixedNow
        self.timeZone = timeZone
        _model = State(initialValue: model ?? LioTripHomeModel(store: store))
    }

    var body: some View {
        applyDialogs(to: applySheets(to: applyLifecycle(to: navigationRoot)))
    }

    private var navigationRoot: some View {
        NavigationStack(path: $path) {
            tripTimeline
                .lioPageCanvas()
                .navigationTitle(LioTabCopy.title(.trips, language: language))
                .navigationBarTitleDisplayMode(.inline)
                .toolbar(.hidden, for: .navigationBar)
                .navigationDestination(for: Page.self) { page in
                    destination(page)
                        .toolbar(.visible, for: .navigationBar)
                        .lioNavigationBarBackground()
                        .toolbarColorScheme(colorScheme, for: .navigationBar)
                }
        }
        .tint(LioTheme.vermilion)
    }

    private var tripTimeline: some View {
        TimelineView(.everyMinute) { context in
            tripTimelineContent(at: fixedNow ?? context.date)
        }
    }

    private func tripTimelineContent(at nowDate: Date) -> some View {
        let list = checklist(at: nowDate)
        let identity = tabIdentity(for: list)
        let activeSegment = tabSession.activeSegment(phase: list.phase, hasTrip: list.hasTrip)
        let segmentBinding = Binding<LioTripsSegment>(
            get: { activeSegment },
            set: { tabSession.select($0) }
        )
        let journeyActive = isJourneyTrip(list)
        let fixedItems = journeyActive ? LioTripsFactsProjection.fixedItems(from: journey?.visibleSnapshot) : []
        let activeResolution = hotelResolution(for: list)
        let projection = LioTripsTodayProjection.make(
            checklist: list,
            journeySnapshot: journeyActive ? journey?.visibleSnapshot : nil,
            profileCityID: model.profile?.cityID,
            hotel: activeResolution.confirmedHotel,
            language: language
        )
        let defaultArrivalDay = list.arrival.flatMap {
            LioArrivalDay(String(format: "%04d-%02d-%02d", $0.year, $0.month, $0.day))
        }
        let stayCountdown = liveStayCountdown(defaultArrival: defaultArrivalDay, nowDate: nowDate)
        let nextMinutes = LioLiveJourneyHeroModel.minutesUntil(time: projection.nextStop?.time, now: nowDate, timeZone: timeZone)
        let liveTransit = LioTripTransitResolver.resolveLiveActivityNumbers(
            phase: list.phase,
            today: list.today,
            arrivalDay: list.arrival,
            departureDay: list.lastDay,
            arrivalNumber: model.profile?.arrivalNumber,
            fixedItems: fixedItems
        )
        let liveSnapshot = LioLiveActivitySnapshotBuilder.build(
            phase: list.phase,
            cityName: projection.activeCityName ?? currentCityName(),
            nextStopNameZH: projection.nextStop?.nameZH,
            nextStopNameEN: projection.nextStop?.nameEN,
            nextStopTime: projection.nextStop?.time,
            minutesUntilNextStop: nextMinutes,
            arrivalTransitNumber: liveTransit.arrival,
            departureTransitNumber: liveTransit.departure,
            intercityTransitNumber: liveTransit.intercity,
            stayCountdown: stayCountdown,
            language: language,
            now: nowDate
        )
        return VStack(spacing: 0) {
            tripsHeader(list: list)
            planETopModeBar(selection: segmentBinding)
                .padding(.horizontal, LioTheme.Spacing.md)
                .padding(.top, LioTheme.Spacing.xxs)
                .padding(.bottom, LioTheme.Spacing.sm)
            nonMapScrollContent(list: list, activeSegment: activeSegment, nowDate: nowDate)
        }
        .onAppear { syncTabSession(identity, phase: list.phase, hasTrip: list.hasTrip) }
        .onChange(of: identity) { _, next in syncTabSession(next, phase: list.phase, hasTrip: list.hasTrip) }
        .task(id: liveActivitySyncKey(for: liveSnapshot)) {
            await syncLiveActivity(liveSnapshot, now: nowDate)
        }
        .onChange(of: LioLiveActivityRoute.shared.pending, initial: true) { _, destination in
            guard let destination else { return }
            routeLiveActivityDestination(destination, list: list, projection: projection)
        }
        .onReceive(NotificationCenter.default.publisher(for: LioVisaStayCountdownStore.didChangeNotification).receive(on: RunLoop.main)) { _ in
            visaStayRevision &+= 1
        }
        .fullScreenCover(isPresented: isMapOverlayPresented, onDismiss: {
            resetMapOverlayPresentationState()
        }) {
            fullscreenMapOverlay(list: list)
        }
    }

    private func resetMapOverlayPresentationState() {
        asksMapLocationConsent = false
        showsMapLocationAlert = false
        showsMapNavigationAlert = false
        mapDriver = nil
        mapDriverTemplateID = nil
        showsMapStopList = false
    }

    private var isMapOverlayPresented: Binding<Bool> {
        Binding(
            get: { tabSession.isMapOverlayPresented },
            set: { presented in
                var transaction = Transaction()
                transaction.disablesAnimations = reduceMotion
                withTransaction(transaction) {
                    if presented {
                        tabSession.openMapOverlay()
                    } else {
                        resetMapOverlayPresentationState()
                        tabSession.closeMapOverlay()
                    }
                }
            }
        )
    }

    private func presentMapOverlay(day: Int? = nil) {
        var transaction = Transaction()
        transaction.disablesAnimations = reduceMotion
        withTransaction(transaction) {
            if let day {
                tabSession.openMap(day: day)
            } else {
                tabSession.openMapOverlay()
            }
        }
    }

    private func dismissMapOverlay() {
        var transaction = Transaction()
        transaction.disablesAnimations = reduceMotion
        withTransaction(transaction) {
            resetMapOverlayPresentationState()
            tabSession.closeMapOverlay()
        }
    }

    @ViewBuilder
    private func planETopModeBar(selection: Binding<LioTripsSegment>) -> some View {
        let mapButton = Button {
            presentMapOverlay()
        } label: {
            HStack(spacing: 6) {
                Image(systemName: "map")
                    .font(.subheadline.weight(.semibold))
                    .accessibilityHidden(true)
                if typeSize.isAccessibilitySize {
                    Text(LioTripsMapScopeCopy.openRouteMap(language))
                        .font(.subheadline.weight(.semibold))
                        .fixedSize(horizontal: false, vertical: true)
                }
            }
            .foregroundStyle(LioGlassPalette.selected)
            .padding(.horizontal, typeSize.isAccessibilitySize ? LioTheme.Spacing.md : 0)
            .frame(minWidth: 44, minHeight: 44)
            .lioFloatingSurface(Capsule(), interactive: true, style: .clear)
            .contentShape(Capsule())
        }
        .buttonStyle(.plain)
        .accessibilityLabel(LioTripsMapScopeCopy.openRouteMap(language))
        .accessibilityHint(LioTripsMapScopeCopy.openRouteMapHint(language))
        .accessibilityIdentifier("lio.trips.map.expand")

        if typeSize.isAccessibilitySize {
            VStack(alignment: .leading, spacing: LioTheme.Spacing.xs) {
                LioTripsSegmentPicker(language: language, selection: selection)
                mapButton
            }
        } else {
            HStack(spacing: LioTheme.Spacing.xs) {
                LioTripsSegmentPicker(language: language, selection: selection)
                mapButton
            }
        }
    }

    private func fullscreenMapOverlay(list: LioTripChecklist) -> some View {
        mapContent(list: list)
            .frame(maxWidth: .infinity, maxHeight: .infinity)
            .ignoresSafeArea(edges: .bottom)
            .tint(LioTheme.vermilion)
            .sheet(isPresented: $asksMapLocationConsent) { locationConsentSheet }
            .sheet(item: $mapDriver) { item in mapDriverSheet(item) }
            .alert(LioTripsMapScopeCopy.locationUnavailableTitle(language), isPresented: $showsMapLocationAlert) {
                Button(language.text("OK", "好"), role: .cancel) {}
            } message: {
                Text(LioTripsMapScopeCopy.locationUnavailableMessage(language))
            }
            .alert(language.text("Maps could not be opened", "无法打开地图"), isPresented: $showsMapNavigationAlert) {
                Button(language.text("OK", "好"), role: .cancel) {}
            }
    }

    private func nonMapScrollContent(list: LioTripChecklist, activeSegment: LioTripsSegment, nowDate: Date) -> some View {
        ScrollViewReader { proxy in
            ScrollView {
                VStack(alignment: .leading, spacing: LioTheme.Spacing.lg) {
                    if plansUnreadable { newerPlansNotice }
                    if pendingEndActionID != nil {
                        pendingEndNotice
                    }
                    switch activeSegment {
                    case .now:
                        todayContent(list: list, nowDate: nowDate)
                    case .fullPlan:
                        itineraryContent(list: list, nowDate: nowDate)
                    }
                    if model.saveFailed {
                        Label(language.text("This change could not be saved on this phone.", "这次改动没能存到手机上。"),
                              systemImage: "exclamationmark.triangle")
                            .font(.footnote).foregroundStyle(LioTheme.inkSecondary)
                            .accessibilityIdentifier("lio.trip-home.save-failed")
                    }
                }
                .padding(LioTheme.Spacing.md)
                .padding(.bottom, activeSegment == .fullPlan ? 16 : 0)
                .frame(maxWidth: .infinity, alignment: .leading)
            }
            .safeAreaInset(edge: .bottom, spacing: 0) {
                if activeSegment == .fullPlan {
                    adjustWithLioBar(list: list)
                }
            }
            .lioSealCelebration(
                trigger: sealTrigger,
                text: language.text("已办", "已办"),
                sub: "DONE",
                accessibilityLabel: language.text("Done", "已完成")
            )
            .accessibilityIdentifier("lio.trip-home")
            .task(id: ReminderOpening(pending: LioReminderRoute.shared.pending, settled: reminderBoard?.settled ?? true,
                                      records: reminderBoard?.records.count ?? 0)) {
                openReminder(proxy)
            }
            .onChange(of: liveActivityScrollTarget, initial: true) { _, target in
                guard let target else { return }
                liveActivityScrollTarget = nil
                Task { @MainActor in
                    await Task.yield()
                    withAnimation(reduceMotion ? nil : .easeOut(duration: 0.25)) {
                        proxy.scrollTo(target, anchor: .top)
                    }
                }
            }
        }
    }

    private var isHotelCardDriverPresented: Binding<Bool> {
        Binding(
            get: { hotelCardDriver != nil },
            set: { if !$0 { hotelCardDriver = nil } }
        )
    }

    private var isNextStopDriverPresented: Binding<Bool> {
        Binding(
            get: { nextStopDriver != nil },
            set: { if !$0 { nextStopDriver = nil } }
        )
    }

    private func applyLifecycle(to content: some View) -> some View {
        content
            .task(id: refresh) {
                // Back from a page or a sheet, or in the foreground: the trip may have changed; the board's gate asks
                // the server only when it did or the half hour is up (#2949 review).
                reminderBoard?.wake()
                await readTools()
            }
            .task(id: currentBoardScope) {
                syncChangeBoard()
            }
            .onChange(of: language) { changeBoard?.use(language) }
            .onChange(of: journeySyncKey) {
                // Confirming a `LioTripChangeSection` proposal or any journey edit updates Now, Full Plan, Map,
                // Roadbook, and Reminders together without double-invoking `readTools()`.
                syncChangeBoard()
                syncDeviceImportReconciliation()
                syncPendingEndReconciliation()
                journeyDeleteCoordinator.reconcileSnapshot(journey?.visibleSnapshot, language: language)
                if let journey {
                    journeyDeleteCoordinator.syncSettled(on: journey)
                }
                reminderBoard?.wake()
                Task { @MainActor in
                    await returnHotelModel?.reloadAsync()
                }
            }
            .onChange(of: journey?.unresolved ?? []) {
                syncDeviceImportReconciliation()
                syncPendingEndReconciliation()
                if let journey {
                    journeyDeleteCoordinator.syncSettled(on: journey)
                }
            }
            .onChange(of: returnHotelModel?.revision) {
                hotel = effectiveHotel
            }
            .onChange(of: path) { _, pages in if pages.isEmpty { refresh += 1 } }
            .onChange(of: scenePhase) { _, phase in if phase == .active { refresh += 1 } }
            .onChange(of: tabSession.mapScope) {
                selectedMapPointID = nil
                showsMapStopList = false
                mapDriver = nil
            }
            .onChange(of: mapDriverIsStale) { _, stale in
                guard stale else { return }
                var transaction = Transaction()
                transaction.disablesAnimations = true
                withTransaction(transaction) { mapDriver = nil }
            }
            .onChange(of: router?.tripsWishlistRequest, initial: true) { _, request in
                guard request != nil else { return }
                router?.tripsWishlistRequest = nil
                path = []
                tabSession.select(.fullPlan)
                liveActivityScrollTarget = canvasEnabled ? "lio.trip-canvas.wishlist" : "lio.trips.itinerary.wishes"
            }
    }

    private func applySheets(to content: some View) -> some View {
        content
            .sheet(item: $sheet, onDismiss: { refresh += 1; continueAfterSheet() }) { sheet in sheetContent(sheet) }
            .sheet(isPresented: $showsEmergencySupport) {
                LioEmergencySupportSheet(language: language, draftStorage: localSupportDraft)
            }
            .sheet(isPresented: isHotelCardDriverPresented) { hotelCardDriverSheet }
            .sheet(isPresented: isNextStopDriverPresented) { nextStopDriverSheet }
            .sheet(item: $presentedStopPass, onDismiss: {
                if let nextCard = pendingPublicShowCard {
                    pendingPublicShowCard = nil
                    presentedPublicShowCard = nextCard
                }
            }) { pass in
                LioTripStopPassSheet(pass: pass, language: language) { publicCard in
                    pendingPublicShowCard = publicCard
                }
            }
            .sheet(item: $presentedPublicShowCard) { publicCard in
                LioShowCardSheet(
                    language: language,
                    content: publicCard.showCardContent,
                    title: LioTripsMapScopeCopy.showCard(language),
                    identifierPrefix: "lio.trip-home.public-showcard"
                )
            }
            .sheet(item: historicalSheetBinding) { item in
                if let journey {
                    LioHistoricalJourneySheet(
                        journeyID: item.id,
                        journeyStore: journey,
                        language: language
                    )
                } else {
                    LioTripSafeShowCardFallbackSheet(language: language)
                }
            }
            .sheet(isPresented: $showsEndedJourneyList) {
                if let journey {
                    LioEndedJourneyListSheet(
                        records: visibleEndedJourneys(),
                        journeyStore: journey,
                        language: language
                    )
                } else {
                    LioTripSafeShowCardFallbackSheet(language: language)
                }
            }
            .fullScreenCover(isPresented: $showsMedicalCard, onDismiss: { refresh += 1 }) { medicalCardCover }
    }

    private struct HistoricalJourneySheetItem: Identifiable {
        let id: String
    }

    private var historicalSheetBinding: Binding<HistoricalJourneySheetItem?> {
        Binding(
            get: { presentedHistoricalJourneyID.map(HistoricalJourneySheetItem.init(id:)) },
            set: { presentedHistoricalJourneyID = $0?.id }
        )
    }

    private var pendingEndNotice: some View {
        Button {
            guard !endJourneyBusy, let journey else { return }
            Task { @MainActor in
                endJourneyBusy = true
                defer { endJourneyBusy = false }
                await journey.reconcile()
                syncPendingEndReconciliation()
            }
        } label: {
            HStack(spacing: LioTheme.Spacing.sm) {
                Image(systemName: "clock.arrow.circlepath")
                    .foregroundStyle(LioTheme.vermilion)
                    .accessibilityHidden(true)
                Text(LioTripPlanEPassCopy.endingInProgress(language))
                    .font(.footnote)
                    .foregroundStyle(LioTheme.ink)
                    .multilineTextAlignment(.leading)
                    .fixedSize(horizontal: false, vertical: true)
                Spacer(minLength: 0)
            }
            .padding(LioTheme.Spacing.sm)
            .frame(maxWidth: .infinity, minHeight: 44, alignment: .leading)
            .lioCard(RoundedRectangle(cornerRadius: LioTheme.Radius.card))
        }
        .buttonStyle(.plain)
        .accessibilityIdentifier("lio.trip-home.end-pending")
    }

    private var locationConsentSheet: some View {
        LioLocationConsentSheet(
            language: language,
            allow: {
                asksMapLocationConsent = false
                if locationConsent?.allow() == true {
                    mapLocateRequest += 1
                }
            },
            decline: { asksMapLocationConsent = false }
        )
    }

    @ViewBuilder private func mapDriverSheet(_ item: LioTripMapDriver) -> some View {
        let livePlaces = liveMapPlaces()
        if item.belongs(to: savedPlans, templateID: mapDriverTemplateID),
           let place = item.visible(in: livePlaces, selected: selectedMapPointID ?? item.opened.id),
           let safe = LioTripPublicShowCardSanitizer.makePublicShowCard(
               id: "map-driver-\(place.id)",
               requestZH: nil,
               placeNameZH: place.nameZH,
               placeNameEN: place.secondName,
               addressZH: place.address
           ) {
            LioDriverSign(
                language: language,
                nameZH: safe.placeNameZH,
                nameEN: safe.placeNameEN,
                addressZH: safe.addressZH,
                identifierPrefix: "lio.tripmap.driver"
            )
        } else {
            LioTripSafeShowCardFallbackSheet(language: language)
        }
    }

    @ViewBuilder private var hotelCardDriverSheet: some View {
        if let match = hotelCardDriver,
           let safe = LioTripPublicShowCardSanitizer.makePublicShowCard(
               id: "hotel-driver-\(match.id)",
               requestZH: LioStayHotel.driverRequestZH,
               placeNameZH: match.nameZH,
               placeNameEN: match.nameEN,
               addressZH: match.addressZH
           ) {
            LioDriverSign(
                language: language,
                nameZH: safe.placeNameZH,
                nameEN: safe.placeNameEN,
                addressZH: safe.addressZH,
                requestZH: safe.requestZH,
                identifierPrefix: "lio.trip-home.hotel-driver"
            )
        } else {
            LioTripSafeShowCardFallbackSheet(language: language)
        }
    }

    @ViewBuilder private var nextStopDriverSheet: some View {
        if let stop = nextStopDriver,
           let safe = LioTripPublicShowCardSanitizer.makePublicShowCard(
               id: "next-driver-\(stop.id ?? "next")",
               requestZH: stop.driverRequestZH,
               placeNameZH: stop.nameZH,
               placeNameEN: stop.nameEN,
               addressZH: stop.address
           ) {
            LioDriverSign(
                language: language,
                nameZH: safe.placeNameZH,
                nameEN: safe.placeNameEN,
                addressZH: safe.addressZH,
                requestZH: safe.requestZH,
                identifierPrefix: "lio.trip-home.next-driver"
            )
        } else {
            LioTripSafeShowCardFallbackSheet(language: language)
        }
    }

    @ViewBuilder private var medicalCardCover: some View {
        if let medicalCard {
            NavigationStack { LioMedicalCardView(language: language, storage: medicalCard, opensDisplay: false) }
        }
    }

    private func applyDialogs(to content: some View) -> some View {
        let currentList = checklist(at: fixedNow ?? .now)
        let hasCloudJourney = isJourneyTrip(currentList) && journey?.visibleSnapshot?.journey != nil
        return content
            .alert(
                LioTripEndCopy.failureTitle(language),
                isPresented: Binding(
                    get: { endTripErrorMessage != nil },
                    set: { if !$0 { endTripErrorMessage = nil } }
                )
            ) {
                Button(language.text("OK", "好"), role: .cancel) {}
            } message: {
                if let message = endTripErrorMessage {
                    Text(message)
                }
            }
            .confirmationDialog(LioTripEndCopy.dialogTitle(language), isPresented: $confirmsEnd, titleVisibility: .visible) {
                if hasCloudJourney {
                    Button(LioTripEndCopy.endCloudTripAction(language), role: .destructive) {
                        endCurrentTrip(scope: .cloudJourneyAndLocal)
                    }
                    Button(LioTripEndCopy.clearLocalOnlyAction(language)) {
                        endCurrentTrip(scope: .localProgressOnly)
                    }
                } else {
                    Button(LioTripEndCopy.clearLocalOnlyAction(language), role: .destructive) {
                        endCurrentTrip(scope: .localProgressOnly)
                    }
                }
                Button(LioTripEndCopy.cancelAction(language), role: .cancel) {}
            } message: {
                Text(LioTripEndCopy.dialogMessage(hasCloudJourney: hasCloudJourney, language))
            }
    }

    private func visibleEndedJourneys() -> [LioEndedJourneyRecord] {
        LioEndedJourneyHistory.visible(
            persisted: model.endedJourneys,
            sessionArchivedIDs: journey?.visibleArchivedEndedJourneyIDs ?? [],
            journeyAccessRefused: journey?.accessRefused ?? false,
            hasJourneyStore: journey != nil
        )
    }

    private func endCurrentTrip(scope: LioTripEndScope) {
        let list = checklist(at: fixedNow ?? .now)
        let activePlanID = list.plan?.tripID
        if scope == .localProgressOnly {
            // P2-1: when clearing only local phone progress for an active cloud journey, pass `planID: nil`
            // so the active cloud trip is NOT added to `endedPlanIDs` and masked locally.
            clearLocalTripAfterEnd(planID: isJourneyTrip(list) ? nil : activePlanID)
            return
        }
        if isJourneyTrip(list), let journey, let activeJourney = journey.visibleSnapshot?.journey {
            guard !endJourneyBusy else { return }
            let targetJourneyID = activeJourney.journeyID
            let targetTitle = list.plan?.title ?? currentCityName()
            let actionID = (pendingEndJourneyID == targetJourneyID ? pendingEndActionID : nil) ?? JourneyV1.newActionID()
            pendingEndActionID = actionID
            pendingEndJourneyID = targetJourneyID
            pendingEndTripTitle = targetTitle
            Task { @MainActor in
                endJourneyBusy = true
                defer { endJourneyBusy = false }
                let outcome = await journey.end(actionID: actionID)
                switch outcome {
                case .saved:
                    pendingEndActionID = nil
                    pendingEndJourneyID = nil
                    pendingEndTripTitle = nil
                    model.recordEndedJourney(id: targetJourneyID, title: targetTitle)
                    // P11/R09: clear local trip state ONLY if no newer active journey J2 replaced targetJourneyID.
                    let currentID = journey.visibleSnapshot?.journey?.journeyID
                    if currentID == nil || currentID == targetJourneyID {
                        clearLocalTripAfterEnd(planID: activePlanID)
                    }
                case .unknown:
                    // Keep the exact action ID and target journey ID for later reconciliation; never invent a new ID.
                    break
                case .notSaved, .failed:
                    pendingEndActionID = nil
                    pendingEndJourneyID = nil
                    pendingEndTripTitle = nil
                    endTripErrorMessage = LioTripEndCopy.failureMessage(for: outcome, language)
                }
            }
            return
        }
        clearLocalTripAfterEnd(planID: activePlanID)
    }

    private func syncPendingEndReconciliation() {
        guard let actionID = pendingEndActionID, let targetJourneyID = pendingEndJourneyID, let journey else { return }
        guard let settled = journey.takeSettled(actionID) else { return }
        let recordedTitle = pendingEndTripTitle
        pendingEndActionID = nil
        pendingEndJourneyID = nil
        pendingEndTripTitle = nil
        if case .result(let result) = settled, result.state == .saved {
            model.recordEndedJourney(id: targetJourneyID, title: recordedTitle)
            // P11/R09: if a newer active journey J2 is already active, leave J2 completely intact.
            let currentID = journey.visibleSnapshot?.journey?.journeyID
            if currentID == nil || currentID == targetJourneyID {
                clearLocalTripAfterEnd(planID: checklist(at: fixedNow ?? .now).plan?.tripID)
            }
        }
    }

    private func clearLocalTripAfterEnd(planID: String?) {
        model.end(plan: planID)
        // #1741: a new trip starts with Arrival Mode's checklist unticked.
        tools.arrival?.clearProgress()
        tabSession.reset()
        embeddedCanvas = nil
        selectedMapPointID = nil
        showsMapStopList = false
        mapDriver = nil
        hotelCardDriver = nil
        nextStopDriver = nil
        presentedStopPass = nil
        pendingPublicShowCard = nil
        presentedPublicShowCard = nil
        if deviceImportStatus != .waiting {
            deviceImportStatus = .idle
            deviceImportActionID = nil
        }
        journeyDeleteCoordinator.cancel()
        journeyDeleteStatus = nil
    }

    // MARK: - Segment helpers

    private func tabIdentity(for list: LioTripChecklist) -> TabIdentity {
        let tripID = list.plan?.tripID ?? journey?.visibleSnapshot?.journey?.journeyID
        return TabIdentity(tripID: tripID, accountKey: model.storeID?.uuidString)
    }

    private func syncTabSession(_ identity: TabIdentity, phase: LioTripPhase, hasTrip: Bool) {
        let previousAccount = tabSession.accountKey
        if tabSession.sync(tripID: identity.tripID, accountKey: identity.accountKey, phase: phase, hasTrip: hasTrip) {
            embeddedCanvas = nil
            selectedMapPointID = nil
            showsMapStopList = false
            mapDriver = nil
            hotelCardDriver = nil
            nextStopDriver = nil
            presentedStopPass = nil
            pendingPublicShowCard = nil
            presentedPublicShowCard = nil
            // Keep an unresolved device-import action ID across same-account trip refreshes so it can reconcile.
            if previousAccount != identity.accountKey || deviceImportStatus != .waiting {
                deviceImportStatus = .idle
                deviceImportActionID = nil
            }
            if previousAccount != identity.accountKey {
                pendingEndActionID = nil
                pendingEndJourneyID = nil
                pendingEndTripTitle = nil
                presentedHistoricalJourneyID = nil
                showsEndedJourneyList = false
                endTripErrorMessage = nil
                journeyDeleteCoordinator.resetForAccountChange()
            } else {
                journeyDeleteCoordinator.reconcileSnapshot(journey?.visibleSnapshot, language: language)
            }
            journeyDeleteStatus = nil
        }
    }

    private func liveMapPlaces() -> [LioTripMapPlace] {
        let list = checklist(at: fixedNow ?? .now)
        let projection = mapProjection(for: list)
        return projection.places(for: projection.resolvedScope(tabSession.mapScope))
    }

    private var mapDriverIsStale: Bool {
        guard let mapDriver else { return false }
        return !mapDriver.belongs(to: savedPlans, templateID: mapDriverTemplateID)
            || mapDriver.visible(in: liveMapPlaces(), selected: selectedMapPointID ?? mapDriver.opened.id) == nil
    }

    /// In-page Trips header floating on the soft glow canvas: large title, subtitle dropdown menu
    /// carrying trip switching and low-frequency actions, and standalone circular SOS on the right.
    private func tripsHeader(list: LioTripChecklist) -> some View {
        let subtitle = LioTripsHeaderCopy.subtitle(
            city: currentCityName(),
            planTitle: list.plan?.title,
            phase: list.phase,
            stayDays: model.profile?.stayDays,
            arrival: list.arrival,
            lastDay: list.lastDay,
            planDayCount: list.plan?.days.count,
            language: language
        )
        return HStack(alignment: .center, spacing: LioTheme.Spacing.sm) {
            VStack(alignment: .leading, spacing: 0) {
                Text(LioTabCopy.title(.trips, language: language))
                    .font(LioTheme.display(.largeTitle).bold())
                    .foregroundStyle(LioTheme.ink)
                    .lineLimit(1)
                    .minimumScaleFactor(0.75)
                    .accessibilityAddTraits(.isHeader)
                Menu {
                    Button(action: showAllTrips) {
                        Label(LioTripsHeaderCopy.allTrips(language), systemImage: "list.bullet")
                    }
                    .accessibilityIdentifier("lio.trip-home.all-trips")
                    let endedRecords = visibleEndedJourneys()
                    if !endedRecords.isEmpty {
                        Button {
                            showsEndedJourneyList = true
                        } label: {
                            Label(LioTripEndCopy.pastTripsListEntry(count: endedRecords.count, language),
                                  systemImage: "archivebox")
                        }
                        .accessibilityIdentifier("lio.trip-home.past-history")
                    }
                    if model.profile != nil || journey?.visibleSnapshot?.journey != nil {
                        if model.profile != nil {
                            Button { sheet = .edit } label: {
                                Label(LioTripsHeaderCopy.editDatesAndCity(language), systemImage: "calendar")
                            }
                        }
                        Divider()
                        Button(role: .destructive) { confirmsEnd = true } label: {
                            Label(LioTripsHeaderCopy.endTrip(language), systemImage: "flag.checkered")
                        }
                    }
                } label: {
                    HStack(spacing: 4) {
                        Text(subtitle)
                            .font(.subheadline.weight(.medium))
                            .foregroundStyle(LioGlassPalette.selected)
                            .lineLimit(1)
                            .truncationMode(.tail)
                        Image(systemName: "chevron.down")
                            .font(.caption.weight(.semibold))
                            .foregroundStyle(LioGlassPalette.selected)
                            .accessibilityHidden(true)
                    }
                    .frame(minHeight: 44, alignment: .leading)
                    .contentShape(Rectangle())
                }
                .accessibilityLabel(LioTripsHeaderCopy.menuLabel(language))
                .accessibilityValue(subtitle)
                .accessibilityIdentifier("lio.trip-home.menu")
            }
            .frame(maxWidth: .infinity, alignment: .leading)
            LioEmergencySupportButton(language: language, headerCircle: true) {
                if let openOfflineEmergencyCard {
                    openOfflineEmergencyCard()
                } else {
                    showsEmergencySupport = true
                }
            }
        }
        .padding(.horizontal, LioTheme.Spacing.md)
        .padding(.top, LioTheme.Spacing.xs)
        .accessibilityElement(children: .contain)
        .accessibilityIdentifier("lio.trips.header")
    }

    private func syncChangeBoard() {
        let result = LioTripChangeBoardGate.sync(
            existing: changeBoard,
            existingScope: changeBoardScope,
            journey: journey,
            storeID: model.storeID,
            language: language
        )
        changeBoard = result.board
        changeBoardScope = result.scope
    }

    private func isJourneyTrip(_ list: LioTripChecklist) -> Bool {
        guard LioTripChangeBoardGate.allowsJourney(journey) else { return false }
        let journeyTripID = journey?.visibleSnapshot?.trip?.tripID
        let planTripID = list.plan?.tripID
        return planTripID == nil || planTripID == journeyTripID
    }

    private func currentCityName() -> String? {
        let journeyActive = LioTripChangeBoardGate.allowsJourney(journey)
        let resolved = LioTripsTodayProjection.resolveCity(
            journeySnapshot: journeyActive ? journey?.visibleSnapshot : nil,
            plan: checklist(at: fixedNow ?? .now).plan,
            profileCityID: model.profile?.cityID,
            todayDayNumber: nil,
            language: language
        )
        return resolved.name
    }

    private func activeEmbeddedCanvas(for list: LioTripChecklist) -> LioTripCanvas? {
        LioTripsEmbeddedCanvasGate.activeCanvas(
            embeddedCanvas,
            canvasEnabled: canvasEnabled,
            plan: list.plan,
            journeyIdentity: journey?.displayIdentity,
            storeCurrent: canvasStore?.current
        )
    }

    private func mapProjection(for list: LioTripChecklist) -> LioTripsMapProjection {
        if let activeTripID = list.plan?.tripID ?? journey?.visibleSnapshot?.trip?.tripID,
           missingDetails.contains(activeTripID) {
            return LioTripsMapProjection(plan: nil, language: language)
        }
        let city = currentCityName()
        if let canvas = activeEmbeddedCanvas(for: list) {
            return LioTripsMapProjection(canvas: canvas, defaultCity: city, language: language)
        }
        return LioTripsMapProjection(checklist: list, journeySnapshot: journey?.visibleSnapshot,
                                     defaultCity: city, language: language)
    }

    private var visaStayDirectory: URL? {
        let root = messageDirectory ?? LioReturnHotelTools.messageDirectory(roadbookDirectory: roadbookDirectory)
        return root.map(LioVisaStayCountdownStore.storageDirectory(inMessageDirectory:))
    }

    private func todayDayNumber(for list: LioTripChecklist) -> Int? {
        switch list.phase {
        case .arrivalDay: return 1
        case .inChina(let day), .departureDay(let day): return day
        case .beforeTrip, .ended: return nil
        }
    }

    private func activeCityKey(for list: LioTripChecklist) -> String? {
        let journeyActive = isJourneyTrip(list)
        return LioTripsTodayProjection.resolveCity(
            journeySnapshot: journeyActive ? journey?.visibleSnapshot : nil,
            plan: list.plan,
            profileCityID: model.profile?.cityID,
            todayDayNumber: todayDayNumber(for: list),
            language: language
        ).id
    }

    private func isMultiCityTrip(for list: LioTripChecklist) -> Bool {
        if let canvas = activeEmbeddedCanvas(for: list) {
            return canvas.isMultiCity
        }
        if let plan = list.plan {
            return LioTripCanvas(plan: plan).isMultiCity
        }
        return false
    }

    private func hotelContext(for list: LioTripChecklist, activeCityID: String? = nil) -> LioStayHotelContext {
        let journeyActive = isJourneyTrip(list)
        let journeyID = (journeyActive ? journey?.visibleSnapshot?.journey?.journeyID : nil) ?? list.plan?.tripID
        return LioStayHotelContext(
            journeyID: journeyID,
            activeCityKey: activeCityID ?? activeCityKey(for: list),
            today: list.today,
            tripArrival: list.arrival,
            tripLastDay: list.lastDay,
            phase: list.phase,
            isMultiCityTrip: isMultiCityTrip(for: list)
        )
    }

    private func hotelResolution(for list: LioTripChecklist, activeCityID: String? = nil) -> LioStayHotelResolution {
        LioStayHotelMatcher.resolve(
            hotel: effectiveHotel,
            context: hotelContext(for: list, activeCityID: activeCityID)
        )
    }

    private func confirmHotelForCurrentStay(_ saved: LioStayHotel, list: LioTripChecklist, activeCityID: String? = nil) {
        let context = hotelContext(for: list, activeCityID: activeCityID)
        let updated = saved.with(stayBinding: context.binding(for: saved.place))
        if let store = tools.hotelStore ?? returnHotelModel?.store {
            try? store.save(updated)
        }
        returnHotelModel?.reload()
        hotel = updated
        refresh += 1
    }

    private func liveStayCountdown(defaultArrival: LioArrivalDay?, nowDate: Date) -> LioVisaStayCountdownState? {
        _ = visaStayRevision
        let savedArrival: LioArrivalDay?
        let policy: LioVisaStayPolicy
        if let visaStayDirectory, let scoped = LioVisaStayCountdownStore.load(from: visaStayDirectory) {
            savedArrival = scoped.arrival
            policy = scoped.policy
        } else if visaStayDirectory != nil {
            savedArrival = nil
            policy = .visaFree30
        } else {
            savedArrival = LioArrivalDay(savedStayArrivalRaw)
            policy = LioVisaStayPolicy(rawValue: savedStayPolicyRaw) ?? .visaFree30
        }
        guard let arrival = savedArrival ?? defaultArrival else { return nil }
        return LioVisaStayCountdownState.compute(arrivalDay: arrival, policy: policy, today: LioArrivalDay(date: nowDate))
    }

    @ViewBuilder
    private func liveJourneyHero(
        list: LioTripChecklist,
        projection: LioTripsTodayProjection,
        defaultArrivalDay: LioArrivalDay?,
        nowDate: Date
    ) -> some View {
        let countdown = liveStayCountdown(defaultArrival: defaultArrivalDay, nowDate: nowDate)
        let nextTitle = projection.nextStop.map { nextDisplayName($0).primary }
        let nextMinutes = LioLiveJourneyHeroModel.minutesUntil(time: projection.nextStop?.time, now: nowDate, timeZone: timeZone)
        let dateLabel = LioTripHomeCopy.dates(arrival: list.arrival, lastDay: list.lastDay, language)
        let nextHasSafeDriver = projection.nextStop.flatMap { next in
            LioTripPublicShowCardSanitizer.makePublicShowCard(
                id: "hero-next-\(next.id ?? "next")",
                requestZH: next.driverRequestZH,
                placeNameZH: next.nameZH,
                placeNameEN: next.nameEN,
                addressZH: next.address
            )
        } != nil
        let confirmedHotel = hotelResolution(for: list, activeCityID: projection.activeCityID).confirmedHotel
        let hotelHasSafeDriver = confirmedHotel.flatMap { saved in
            LioTripPublicShowCardSanitizer.makePublicShowCard(
                id: "hero-hotel",
                requestZH: LioStayHotel.driverRequestZH,
                placeNameZH: saved.place.nameZH,
                placeNameEN: saved.place.nameEN,
                addressZH: saved.place.addressZH
            )
        } != nil
        let canShowDriver = tools.showCards && (nextHasSafeDriver || hotelHasSafeDriver)
        let canNavigate = projection.nextStop?.hasCoordinate == true
        let heroModel = LioLiveJourneyHeroModel.make(
            cityName: projection.activeCityName ?? currentCityName(),
            dateLabel: dateLabel,
            phase: list.phase,
            stayCountdown: countdown,
            nextStopTitle: nextTitle,
            nextStopTime: projection.nextStop?.time,
            nextStopMinutesAway: nextMinutes,
            hasDriverAction: canShowDriver,
            hasNavigateAction: canNavigate,
            language: language
        )
        LioLiveJourneyHeroCard(
            model: heroModel,
            language: language,
            onShowDriver: canShowDriver ? {
                if nextHasSafeDriver, let next = projection.nextStop {
                    nextStopDriver = next
                } else if hotelHasSafeDriver {
                    sheet = .driver
                }
            } : nil,
            onNavigate: canNavigate ? {
                if let next = projection.nextStop, let day = projection.todayDayNumber {
                    presentMapOverlay(day: day)
                    selectedMapPointID = next.id
                }
            } : nil
        )
    }

    @ViewBuilder
    private func transitBar(for list: LioTripChecklist, fixedItems: [LioTripsFixedItemStatus]) -> some View {
        let resolved = LioTripTransitResolver.resolveTodayTransit(
            phase: list.phase,
            today: list.today,
            arrivalDay: list.arrival,
            departureDay: list.lastDay,
            arrivalNumber: model.profile?.arrivalNumber,
            fixedItems: fixedItems
        )
        switch resolved {
        case .confirmed(let transit, let direction):
            VStack(alignment: .leading, spacing: LioTheme.Spacing.xxs) {
                Text(LioTripTransitSafetyCopy.directionBadge(direction, language))
                    .font(.caption.weight(.semibold))
                    .foregroundStyle(LioTheme.inkSecondary)
                    .padding(.horizontal, LioTheme.Spacing.xs)
                    .padding(.vertical, 3)
                    .background(LioTheme.surfaceSunken, in: Capsule())
                    .accessibilityIdentifier("lio.trip-home.transit.direction.\(direction.rawValue)")
                LioFlightyTransitBar(model: transit, language: language)
            }
            .id("lio.trip-home.arrival-transit")
        case .departurePendingConfirmation:
            VStack(alignment: .leading, spacing: LioTheme.Spacing.xs) {
                Label(
                    LioTripTransitSafetyCopy.departureTransitPendingTitle(language),
                    systemImage: "airplane.departure"
                )
                .font(.headline)
                .foregroundStyle(LioTheme.ink)
                Text(LioTripTransitSafetyCopy.departureTransitPendingDetail(language))
                    .font(.footnote)
                    .foregroundStyle(LioTheme.inkSecondary)
                    .fixedSize(horizontal: false, vertical: true)
            }
            .padding(LioTheme.Spacing.md)
            .frame(maxWidth: .infinity, alignment: .leading)
            .lioCard(RoundedRectangle(cornerRadius: LioTheme.Radius.card))
            .accessibilityElement(children: .combine)
            .accessibilityIdentifier("lio.trip-home.departure-transit-pending")
            .id("lio.trip-home.arrival-transit")
        case nil:
            EmptyView()
        }
    }

    // MARK: - Today (aligned to trips-today.jpg)

    @ViewBuilder private func todayContent(list: LioTripChecklist, nowDate: Date) -> some View {
        let journeyActive = isJourneyTrip(list)
        let fixedItems = journeyActive ? LioTripsFactsProjection.fixedItems(from: journey?.visibleSnapshot) : []
        let resolution = hotelResolution(for: list)
        let projection = LioTripsTodayProjection.make(
            checklist: list,
            journeySnapshot: journeyActive ? journey?.visibleSnapshot : nil,
            profileCityID: model.profile?.cityID,
            hotel: resolution.confirmedHotel,
            language: language
        )
        let quickTools = LioTripsQuickToolItem.resolve(available: routableTools, language: language)
        let defaultArrivalDay = list.arrival.flatMap {
            LioArrivalDay(String(format: "%04d-%02d-%02d", $0.year, $0.month, $0.day))
        }

        switch list.phase {
        case .arrivalDay:
            liveJourneyHero(list: list, projection: projection, defaultArrivalDay: defaultArrivalDay, nowDate: nowDate)
            transitBar(for: list, fixedItems: fixedItems)
            LioVisaStayCountdownCard(
                language: language,
                fixedNow: fixedNow,
                defaultArrival: defaultArrivalDay,
                expandTrigger: visaStayExpandTrigger,
                onDidChange: { visaStayRevision &+= 1 }
            )
                .id("lio.visa-stay.card")
            LioTripReadinessKitCard(
                language: language,
                snapshot: LioTripReadinessDeriver.derive(
                    plan: list.plan,
                    profile: model.profile,
                    scheduledReminders: reminders,
                    now: nowDate
                )
            )
            if tools.hotelStore != nil {
                LioArrivalHotelCard(
                    language: language,
                    hotel: resolution.confirmedHotel.map(LioArrivalHotel.init(myHotel:)),
                    lastSavedHotel: resolution.lastSavedHotel,
                    mismatchReason: resolution.mismatchReason,
                    confirmLastSaved: resolution.canConfirmInPlace ? {
                        if let saved = resolution.lastSavedHotel {
                            confirmHotelForCurrentStay(saved, list: list, activeCityID: projection.activeCityID)
                        }
                    } : nil,
                    showDriver: { sheet = .arrivalDriver },
                    chooseHotel: { path.append(.hotel) }
                )
            }
            if let now = list.now {
                nowCard(now, list, nowDate: nowDate)
            }
            LioReminderCards(language: language, highlighted: openedReminder)
            if !quickTools.isEmpty { usefulRightNowSection(quickTools) }
            if !projection.laterStops.isEmpty { laterTodaySection(projection.laterStops) }
            picksBannerRow(cityID: projection.picksCityID, cityName: projection.activeCityName)
            taskGroup(list.phase.stage, list)
            laterStages(list)
            shortcuts
            pastStages(list)

        case .inChina, .departureDay:
            liveJourneyHero(list: list, projection: projection, defaultArrivalDay: defaultArrivalDay, nowDate: nowDate)
            transitBar(for: list, fixedItems: fixedItems)
            LioVisaStayCountdownCard(
                language: language,
                fixedNow: fixedNow,
                defaultArrival: defaultArrivalDay,
                expandTrigger: visaStayExpandTrigger,
                onDidChange: { visaStayRevision &+= 1 }
            )
                .id("lio.visa-stay.card")
            if let next = projection.nextStop {
                todayUpNextCard(
                    next,
                    list: list,
                    dayNumber: projection.todayDayNumber ?? 1,
                    activeCityID: projection.activeCityID,
                    confirmedHotel: resolution.confirmedHotel,
                    fixedItems: fixedItems
                )
            } else if let now = list.now {
                nowCard(now, list, nowDate: nowDate)
            }
            LioReminderCards(language: language, highlighted: openedReminder)
            if !quickTools.isEmpty { usefulRightNowSection(quickTools) }
            laterTodaySection(projection.laterStops)
            picksBannerRow(cityID: projection.picksCityID, cityName: projection.activeCityName)
            if LioRedesignFlags.current[.share] {
                LioTodaysPageEntry(language: language, checklist: list, now: nowDate, timeZone: timeZone)
            }
            taskGroup(list.phase.stage, list)
            laterStages(list)
            shortcuts
            pastStages(list)

        case .beforeTrip(let daysToGo):
            if list.hasTrip {
                liveJourneyHero(list: list, projection: projection, defaultArrivalDay: defaultArrivalDay, nowDate: nowDate)
                transitBar(for: list, fixedItems: fixedItems)
            }
            LioVisaStayCountdownCard(
                language: language,
                fixedNow: fixedNow,
                defaultArrival: defaultArrivalDay,
                expandTrigger: visaStayExpandTrigger,
                onDidChange: { visaStayRevision &+= 1 }
            )
                .id("lio.visa-stay.card")
            if list.hasTrip {
                preTripCountdownHeader(list, daysToGo: daysToGo, cityName: projection.activeCityName)
                LioTripReadinessKitCard(
                    language: language,
                    snapshot: LioTripReadinessDeriver.derive(
                        plan: list.plan,
                        profile: model.profile,
                        scheduledReminders: reminders,
                        now: nowDate
                    )
                )
                if let now = list.now {
                    preTripPriorityCard(now, list)
                }
            } else {
                noTripCalmHeader(list)
            }
            LioReminderCards(language: language, highlighted: openedReminder)
            if !quickTools.isEmpty { usefulRightNowSection(quickTools) }
            picksBannerRow(cityID: projection.picksCityID, cityName: projection.activeCityName)
            taskGroup(.beforeTrip, list)
            laterStages(list)
            shortcuts
            pastStages(list)

        case .ended:
            header(list)
            if let now = list.now {
                nowCard(now, list, nowDate: nowDate)
            }
            LioReminderCards(language: language, highlighted: openedReminder)
            picksBannerRow(cityID: projection.picksCityID, cityName: projection.activeCityName)
            pastStages(list)
        }
    }

    private func nextDisplayName(_ next: LioTripsTodayProjection.NextStop) -> (primary: String, secondary: String?) {
        let zh = next.nameZH.trimmingCharacters(in: .whitespacesAndNewlines)
        let en = next.nameEN.trimmingCharacters(in: .whitespacesAndNewlines)
        if language == .chinese {
            if !zh.isEmpty { return (zh, en.isEmpty || en == zh ? nil : en) }
            return (en, nil)
        }
        if !en.isEmpty { return (en, zh.isEmpty || zh == en ? nil : zh) }
        return (zh, nil)
    }

    private func todayUpNextCard(
        _ next: LioTripsTodayProjection.NextStop,
        list: LioTripChecklist,
        dayNumber: Int,
        activeCityID: String?,
        confirmedHotel: LioStayHotel?,
        fixedItems: [LioTripsFixedItemStatus] = []
    ) -> some View {
        let names = nextDisplayName(next)
        let syntheticPoint = LioTripCanvas.Point(
            id: next.id ?? "next",
            placeID: nil,
            nameZH: next.nameZH,
            nameEN: next.nameEN,
            address: next.address,
            coordinate: nil,
            time: next.time,
            kind: .sight,
            origin: .user
        )
        let thumb = LioTripCanvasPointPresentation.image(for: syntheticPoint)
        let detailText = next.legDescription ?? next.distanceFromHotel ?? next.address
        let detailSymbol = next.legModeSymbol ?? (next.distanceFromHotel != nil ? "car" : "mappin.and.ellipse")
        let inPlacePasses = LioTripStopPassResolver.passes(
            stopID: next.id ?? "next",
            kind: next.driverRequestZH == LioStayHotel.driverRequestZH ? .hotel : .sight,
            nameZH: next.nameZH,
            nameEN: next.nameEN,
            addressZH: next.address,
            time: next.time,
            savedHotel: confirmedHotel,
            fixedItems: fixedItems,
            arrivalNumber: model.profile?.arrivalNumber,
            stopCityKey: activeCityID,
            stopDate: list.today,
            tripArrivalDate: list.arrival,
            tripDepartureDate: list.lastDay,
            dayNumber: dayNumber,
            totalDays: list.plan?.days.count,
            language: language
        )
        let card = LioTripStopCardPresentation.bounded(
            id: next.id ?? "next",
            time: next.time,
            title: names.primary,
            secondaryTitle: names.secondary,
            subtitle: detailText,
            passes: inPlacePasses
        )
        return VStack(alignment: .leading, spacing: LioTheme.Spacing.md) {
            HStack(alignment: .center, spacing: LioTheme.Spacing.md) {
                upNextThumbnail(image: thumb, title: card.title)
                VStack(alignment: .leading, spacing: 4) {
                    Text(LioTripsPhase2Copy.upNext(language, time: card.time))
                        .font(.caption.weight(.semibold))
                        .tracking(0.6)
                        .foregroundStyle(LioGlassPalette.selected)
                        .lineLimit(1)
                    if typeSize.isAccessibilitySize {
                        VStack(alignment: .leading, spacing: 2) {
                            Text(card.title)
                                .font(LioTheme.display(.title3).weight(.bold))
                                .foregroundStyle(LioTheme.ink)
                                .fixedSize(horizontal: false, vertical: true)
                            if let secondary = card.secondaryTitle {
                                Text(secondary)
                                    .font(.subheadline.weight(.medium))
                                    .foregroundStyle(LioGlassPalette.selected)
                                    .fixedSize(horizontal: false, vertical: true)
                            }
                        }
                    } else {
                        HStack(alignment: .firstTextBaseline, spacing: LioTheme.Spacing.xs) {
                            Text(card.title)
                                .font(LioTheme.display(.title3).weight(.bold))
                                .foregroundStyle(LioTheme.ink)
                                .lineLimit(card.titleLineLimit)
                            if let secondary = card.secondaryTitle {
                                Text(secondary)
                                    .font(.subheadline.weight(.medium))
                                    .foregroundStyle(LioGlassPalette.selected)
                                    .lineLimit(card.detailLineLimit)
                            }
                        }
                    }
                    if let detail = card.subtitle {
                        Label {
                            Text(detail)
                                .font(.footnote)
                                .foregroundStyle(LioGlassPalette.selected)
                                .lineLimit(typeSize.isAccessibilitySize ? nil : card.detailLineLimit)
                                .fixedSize(horizontal: false, vertical: true)
                        } icon: {
                            Image(systemName: detailSymbol)
                                .font(.caption)
                                .foregroundStyle(LioGlassPalette.selected)
                        }
                    }
                }
                .frame(maxWidth: .infinity, alignment: .leading)
            }
            .accessibilityElement(children: .combine)
            .accessibilityIdentifier("lio.trip-home.header")
            .id("lio.trip-home.header")

            if !card.visiblePasses.isEmpty {
                LioTripStopPassChipBar(passes: card.visiblePasses, language: language) { pass in
                    openStopPass(pass)
                }
            }

            Button {
                performLetsGo(next: next, dayNumber: dayNumber)
            } label: {
                Label(LioTripsPhase2Copy.letsGo(language), systemImage: "location.fill")
                    .font(.headline.weight(.semibold))
                    .foregroundStyle(LioTripsGlassPalette.onPlum)
                    .multilineTextAlignment(.center)
                    .fixedSize(horizontal: false, vertical: true)
                    .padding(.horizontal, LioTheme.Spacing.md)
                    .padding(.vertical, 10)
                    .frame(maxWidth: .infinity, minHeight: 50)
                    .background(LioTripsGlassPalette.plumFill, in: Capsule())
                    .contentShape(Capsule())
            }
            .buttonStyle(LioPressableCardStyle(haptic: .lightTap))
            .accessibilityIdentifier("lio.trip-home.now.lets-go")
        }
        .accessibilityElement(children: .contain)
        .accessibilityIdentifier("lio.trip-home.now")
        .id("lio.trip-home.now")
    }

    private func openStopPass(_ pass: LioTripStopPass) {
        pendingPublicShowCard = nil
        if pass.kind == .taxiShowCard, let publicCard = pass.publicShowCard {
            presentedPublicShowCard = publicCard
        } else {
            presentedStopPass = pass
        }
    }

    @ViewBuilder
    private func upNextThumbnail(image: Image?, title: String) -> some View {
        let shape = RoundedRectangle(cornerRadius: LioTheme.Radius.card, style: .continuous)
        if let image {
            image
                .resizable()
                .scaledToFill()
                .frame(width: 84, height: 84)
                .clipShape(shape)
                .contentShape(shape)
                .allowsHitTesting(false)
                .accessibilityHidden(true)
        } else {
            ZStack {
                shape.fill(LioTripsGlassPalette.plumSoft)
                Text(String(title.prefix(1)))
                    .font(LioTheme.display(.title).weight(.bold))
                    .foregroundStyle(LioGlassPalette.selected)
            }
            .frame(width: 84, height: 84)
            .allowsHitTesting(false)
            .accessibilityHidden(true)
        }
    }

    private func performLetsGo(next: LioTripsTodayProjection.NextStop, dayNumber: Int) {
        if next.hasCoordinate, let id = next.id {
            presentMapOverlay(day: dayNumber)
            selectedMapPointID = id
            return
        }
        if tools.showCards,
           LioTripPublicShowCardSanitizer.makePublicShowCard(
               id: "letsgo-next-\(next.id ?? "next")",
               requestZH: next.driverRequestZH,
               placeNameZH: next.nameZH,
               placeNameEN: next.nameEN,
               addressZH: next.address
           ) != nil {
            nextStopDriver = next
            return
        }
        tabSession.select(.fullPlan)
    }

    private func usefulRightNowSection(_ items: [LioTripsQuickToolItem]) -> some View {
        VStack(alignment: .leading, spacing: LioTheme.Spacing.sm) {
            HStack(alignment: .firstTextBaseline) {
                Text(LioTripsPhase2Copy.usefulRightNow(language))
                    .font(LioTheme.display(.title3).weight(.bold))
                    .foregroundStyle(LioTheme.ink)
                    .accessibilityAddTraits(.isHeader)
                Spacer(minLength: LioTheme.Spacing.xs)
                if router?.toolsShown == true {
                    Button {
                        router?.tab = .tools
                    } label: {
                        HStack(spacing: 3) {
                            Text(LioTripsPhase2Copy.allTools(language))
                                .font(.subheadline.weight(.medium))
                            Image(systemName: "chevron.right")
                                .font(.caption2.weight(.semibold))
                                .accessibilityHidden(true)
                        }
                        .foregroundStyle(LioGlassPalette.selected)
                        .frame(minHeight: 44)
                        .contentShape(Rectangle())
                    }
                    .buttonStyle(.plain)
                    .accessibilityIdentifier("lio.trip-home.all-tools")
                }
            }
            let columnCount = typeSize.isAccessibilitySize ? 2 : max(items.count, 1)
            LazyVGrid(
                columns: Array(repeating: GridItem(.flexible(), spacing: LioTheme.Spacing.xs, alignment: .top), count: columnCount),
                spacing: LioTheme.Spacing.sm
            ) {
                ForEach(items) { item in
                    Button {
                        router?.open(item.route)
                    } label: {
                        VStack(spacing: 6) {
                            Image(systemName: item.symbol)
                                .font(.title2)
                                .dynamicTypeSize(...DynamicTypeSize.xxLarge)
                                .foregroundStyle(LioTheme.ink)
                                .frame(height: 28)
                                .accessibilityHidden(true)
                            Text(item.title)
                                .font(.caption.weight(.medium))
                                .foregroundStyle(LioGlassPalette.selected)
                                .multilineTextAlignment(.center)
                                .lineLimit(typeSize.isAccessibilitySize ? nil : 1)
                                .minimumScaleFactor(typeSize.isAccessibilitySize ? 1 : 0.85)
                                .fixedSize(horizontal: false, vertical: true)
                        }
                        .frame(maxWidth: .infinity, minHeight: 56)
                        .contentShape(Rectangle())
                    }
                    .buttonStyle(.plain)
                    .accessibilityIdentifier("lio.trip-home.quick.\(item.id)")
                }
            }
        }
        .accessibilityElement(children: .contain)
        .accessibilityIdentifier("lio.trip-home.moment-tools")
    }

    @ViewBuilder
    private func laterTodaySection(_ stops: [LioTripsTodayProjection.LaterStop]) -> some View {
        VStack(alignment: .leading, spacing: LioTheme.Spacing.xs) {
            Text(LioTripsPhase2Copy.laterToday(language))
                .font(LioTheme.display(.title3).weight(.bold))
                .foregroundStyle(LioTheme.ink)
                .accessibilityAddTraits(.isHeader)
            if stops.isEmpty {
                Text(LioTripsPhase2Copy.nothingLaterToday(language))
                    .font(.subheadline)
                    .foregroundStyle(LioGlassPalette.selected)
                    .padding(.vertical, 4)
            } else {
                let cappedStops = Array(stops.prefix(LioTripCardDensityPolicy.maxLaterTodayStops))
                VStack(spacing: 0) {
                    ForEach(Array(cappedStops.enumerated()), id: \.element.id) { index, stop in
                        let isFirst = index == 0
                        let isLast = index == cappedStops.count - 1
                        HStack(spacing: LioTheme.Spacing.xs) {
                            Button {
                                if stop.hasCoordinate {
                                    presentMapOverlay(day: stop.dayNumber)
                                    selectedMapPointID = stop.id
                                } else {
                                    tabSession.select(.fullPlan)
                                }
                            } label: {
                                HStack(spacing: LioTheme.Spacing.sm) {
                                    VStack(spacing: 0) {
                                        Rectangle()
                                            .fill(isFirst ? Color.clear : LioTripsGlassPalette.plumSoft)
                                            .frame(width: 2, height: 14)
                                        Circle()
                                            .fill(LioTripsGlassPalette.plumSoft)
                                            .frame(width: 9, height: 9)
                                        Rectangle()
                                            .fill(isLast ? Color.clear : LioTripsGlassPalette.plumSoft)
                                            .frame(width: 2, height: 14)
                                    }
                                    .frame(width: 14)
                                    .accessibilityHidden(true)

                                    Text(stop.time ?? "—")
                                        .font(.subheadline.weight(.semibold).monospacedDigit())
                                        .foregroundStyle(LioTheme.ink)
                                        .frame(minWidth: 56, alignment: .leading)

                                    Text(stop.name)
                                        .font(.subheadline)
                                        .foregroundStyle(LioTheme.ink)
                                        .lineLimit(typeSize.isAccessibilitySize ? nil : 1)
                                        .fixedSize(horizontal: false, vertical: true)
                                        .truncationMode(.tail)
                                        .frame(maxWidth: .infinity, alignment: .leading)

                                    Image(systemName: "chevron.right")
                                        .font(.caption.weight(.semibold))
                                        .foregroundStyle(LioGlassPalette.selected)
                                        .accessibilityHidden(true)
                                }
                                .frame(maxWidth: .infinity, minHeight: 44, alignment: .leading)
                                .contentShape(Rectangle())
                            }
                            .buttonStyle(.plain)
                            .accessibilityIdentifier("lio.trip-home.later-stop.\(stop.id)")

                            if tools.showCards,
                               let publicCard = LioTripPublicShowCardSanitizer.makePublicShowCard(
                                   id: "later-driver-\(stop.id)",
                                   requestZH: "请送我到这里",
                                   placeNameZH: stop.nameZH,
                                   placeNameEN: stop.nameEN,
                                   addressZH: nil
                               ) {
                                Button {
                                    presentedPublicShowCard = publicCard
                                } label: {
                                    Image(systemName: "person.text.rectangle")
                                        .font(.subheadline.weight(.semibold))
                                        .foregroundStyle(LioGlassPalette.selected)
                                        .frame(width: 44, height: 44)
                                        .contentShape(Rectangle())
                                }
                                .buttonStyle(.plain)
                                .accessibilityLabel(LioTripPlanEPassCopy.taxiCardChip(language) + " · " + stop.name)
                                .accessibilityIdentifier("lio.trip-home.later-stop.showcard.\(stop.id)")
                            }
                        }
                    }
                }
                if stops.count > cappedStops.count {
                    Button {
                        tabSession.select(.fullPlan)
                    } label: {
                        Text(LioTripPlanEPassCopy.viewFullPlan(language))
                            .font(.subheadline.weight(.semibold))
                            .foregroundStyle(LioGlassPalette.selected)
                            .frame(minHeight: 44, alignment: .leading)
                    }
                    .buttonStyle(.plain)
                    .accessibilityIdentifier("lio.trip-home.later-today.see-full")
                }
            }
        }
        .accessibilityElement(children: .contain)
        .accessibilityIdentifier("lio.trip-home.later-today")
    }

    @ViewBuilder
    private func picksBannerRow(cityID: String?, cityName: String?) -> some View {
        if router?.toolsShown == true,
           let route = LioPicksNavigation.seeAllRoute(city: cityID) {
            Button {
                router?.open(route)
            } label: {
                HStack(spacing: LioTheme.Spacing.sm) {
                    LioHeadImage(size: 32)
                        .accessibilityHidden(true)
                    Text(LioTripsPhase2Copy.picksInCity(cityName, language))
                        .font(.subheadline.weight(.semibold))
                        .foregroundStyle(LioTheme.ink)
                        .lineLimit(1)
                        .truncationMode(.tail)
                        .frame(maxWidth: .infinity, alignment: .leading)
                    Image(systemName: "chevron.right")
                        .font(.caption.weight(.semibold))
                        .foregroundStyle(LioGlassPalette.selected)
                        .accessibilityHidden(true)
                }
                .padding(.vertical, 6)
                .frame(maxWidth: .infinity, minHeight: 48, alignment: .leading)
                .contentShape(Rectangle())
            }
            .buttonStyle(LioPressableCardStyle(haptic: .lightTap))
            .accessibilityIdentifier("lio.trip-home.picks")
        }
    }

    private func preTripCountdownHeader(_ list: LioTripChecklist, daysToGo: Int?, cityName: String?) -> some View {
        VStack(alignment: .leading, spacing: LioTheme.Spacing.xs) {
            if let daysToGo {
                Text(LioTripLocaleCopy.daysToGo(daysToGo, language))
                    .font(LioTheme.display(.largeTitle).bold())
                    .foregroundStyle(LioTheme.ink)
                    .fixedSize(horizontal: false, vertical: true)
                    .accessibilityAddTraits(.isHeader)
            } else {
                Text(cityName ?? title(list))
                    .font(LioTheme.display(.largeTitle).bold())
                    .foregroundStyle(LioTheme.ink)
                    .fixedSize(horizontal: false, vertical: true)
                    .accessibilityAddTraits(.isHeader)
            }
            Text(LioTripHomeCopy.dates(arrival: list.arrival, lastDay: list.lastDay, language))
                .font(.subheadline)
                .foregroundStyle(LioGlassPalette.selected)
        }
        .accessibilityElement(children: .combine)
        .accessibilityIdentifier("lio.trip-home.header")
        .id("lio.trip-home.header")
    }

    private func preTripPriorityCard(_ now: LioTripNow, _ list: LioTripChecklist) -> some View {
        VStack(alignment: .leading, spacing: LioTheme.Spacing.sm) {
            Text(LioTripsPhase2Copy.topPriority(language))
                .font(.caption.weight(.semibold))
                .tracking(0.6)
                .foregroundStyle(LioGlassPalette.muted)
                .accessibilityAddTraits(.isHeader)
            switch now {
            case .prepare(let done, let total, let next):
                if let next {
                    Text(LioTripHomeCopy.title(next, language))
                        .font(LioTheme.display(.title3).weight(.bold))
                        .foregroundStyle(LioTheme.ink)
                        .fixedSize(horizontal: false, vertical: true)
                    let detail = LioTripHomeCopy.detail(next, language)
                    if !detail.isEmpty {
                        Text(detail)
                            .font(.subheadline)
                            .foregroundStyle(LioGlassPalette.muted)
                            .fixedSize(horizontal: false, vertical: true)
                    }
                    progress(done, total)
                    Text(LioTripsPhase2Copy.honestChecklistNote(language))
                        .font(.caption)
                        .foregroundStyle(LioGlassPalette.muted)
                        .fixedSize(horizontal: false, vertical: true)
                    if next.hasGo {
                        Button { open(next) } label: {
                            Text(LioTripHomeCopy.go(language))
                                .font(.headline.weight(.semibold))
                                .foregroundStyle(LioTripsGlassPalette.onPlum)
                                .frame(maxWidth: .infinity, minHeight: 48)
                                .background(LioTripsGlassPalette.plumFill, in: Capsule())
                                .contentShape(Capsule())
                        }
                        .buttonStyle(.plain)
                        .accessibilityIdentifier("lio.trip-home.now.go")
                    }
                }
            case .ready:
                Text(LioTripsPhase2Copy.readyChecklistTitle(language))
                    .font(LioTheme.display(.title3).weight(.bold))
                    .foregroundStyle(LioTheme.ink)
                Text(LioTripsPhase2Copy.honestChecklistNote(language))
                    .font(.caption)
                    .foregroundStyle(LioGlassPalette.muted)
                    .fixedSize(horizontal: false, vertical: true)
                if list.plan != nil {
                    secondary(LioNaming.seePlan.text(language), "lio.trip-home.now.plan") {
                        tabSession.select(.fullPlan)
                    }
                }
            default:
                EmptyView()
            }
        }
        .padding(LioTheme.Spacing.md)
        .frame(maxWidth: .infinity, alignment: .leading)
        .lioElevatedCard(cornerRadius: LioTheme.Radius.card)
        .accessibilityElement(children: .contain)
        .accessibilityIdentifier("lio.trip-home.now")
        .id("lio.trip-home.now")
    }

    private func noTripCalmHeader(_ list: LioTripChecklist) -> some View {
        let endedRecords = visibleEndedJourneys()
        return VStack(alignment: .leading, spacing: LioTheme.Spacing.xs) {
            Text(title(list))
                .font(LioTheme.display(.title2).bold())
                .foregroundStyle(LioTheme.ink)
                .fixedSize(horizontal: false, vertical: true)
                .accessibilityAddTraits(.isHeader)
            Text(LioTripsPhase2Copy.noFullPlanYet(language))
                .font(.subheadline)
                .foregroundStyle(LioGlassPalette.selected)
                .fixedSize(horizontal: false, vertical: true)
            if !endedRecords.isEmpty {
                secondary(
                    LioTripEndCopy.pastTripsListEntry(count: endedRecords.count, language),
                    "lio.trip-home.no-trip.past-history"
                ) {
                    showsEndedJourneyList = true
                }
            }
        }
        .accessibilityElement(children: endedRecords.isEmpty ? .combine : .contain)
        .accessibilityIdentifier("lio.trip-home.header")
        .id("lio.trip-home.header")
    }

    @ViewBuilder private func laterStages(_ list: LioTripChecklist) -> some View {
        let later = LioTripStage.allCases.filter { $0 > list.phase.stage && !list.tasks(in: $0).isEmpty }
        if !later.isEmpty {
            VStack(alignment: .leading, spacing: LioTheme.Spacing.sm) {
                Button { showsLaterStages.toggle() } label: {
                    HStack(alignment: .firstTextBaseline, spacing: LioTheme.Spacing.xs) {
                        Text(language.text("Later stages", "后续阶段"))
                            .font(.headline).foregroundStyle(LioTheme.ink)
                        Spacer(minLength: LioTheme.Spacing.xs)
                        Image(systemName: showsLaterStages ? "chevron.up" : "chevron.down")
                            .font(.footnote.weight(.semibold))
                            .foregroundStyle(LioTheme.inkSecondary)
                            .accessibilityHidden(true)
                    }
                    .padding(LioTheme.Spacing.sm)
                    .frame(maxWidth: .infinity, minHeight: 44, alignment: .leading)
                    .lioCard(RoundedRectangle(cornerRadius: LioTheme.Radius.card))
                    .contentShape(RoundedRectangle(cornerRadius: LioTheme.Radius.card))
                }
                .buttonStyle(.plain)
                .accessibilityValue(showsLaterStages ? language.text("Expanded", "已展开") : language.text("Collapsed", "已收起"))
                .accessibilityIdentifier("lio.trip-home.later")
                if showsLaterStages {
                    ForEach(later, id: \.self) { stage in
                        taskGroup(stage, list)
                    }
                }
            }
        }
    }

    // MARK: - Itinerary (aligned to trips-itinerary.jpg, absorbs Overview)

    @ViewBuilder private func itineraryContent(list: LioTripChecklist, nowDate: Date) -> some View {
        let journeyActive = isJourneyTrip(list)
        let snapshot = journeyActive ? journey?.visibleSnapshot : nil
        let activeBoard = LioTripChangeBoardGate.activeBoard(
            changeBoard,
            boardScope: changeBoardScope,
            journey: journey,
            storeID: model.storeID,
            journeyActive: journeyActive
        )
        let localWishes = LioUnifiedWishlist.localWishes(
            in: canvasStore,
            tripID: list.plan?.tripID ?? snapshot?.trip?.tripID
        )
        let overview = LioTripsOverviewSummary.make(
            plan: list.plan,
            canvas: activeEmbeddedCanvas(for: list),
            journeySnapshot: snapshot,
            localWishes: localWishes,
            defaultCity: currentCityName(),
            language: language
        )
        let fixedItems = journeyActive ? LioTripsFactsProjection.fixedItems(from: snapshot) : []
        let todayDayNumber: Int? = {
            switch list.phase {
            case .arrivalDay: return 1
            case .inChina(let day), .departureDay(let day): return day
            case .beforeTrip, .ended: return nil
            }
        }()
        let currentJourneyID = (journeyActive ? snapshot?.journey?.journeyID : nil) ?? list.plan?.tripID
        let tripScopedHotel = LioStayHotelMatcher.tripScopedHotel(
            effectiveHotel,
            journeyID: currentJourneyID,
            tripArrival: list.arrival,
            tripLastDay: list.lastDay,
            today: list.today,
            phase: list.phase
        )
        let importPlan = journeyActive
            ? LioJourneyDeviceImportBuilder.plan(profile: model.profile, hotel: effectiveHotel, snapshot: snapshot)
            : LioJourneyDeviceImportPlan(
                journeyID: nil,
                shownVersion: nil,
                summary: LioJourneyDeviceImportSummary(),
                ops: [],
                preservedArrivalSubfields: []
            )
        let deletableEntries = journeyActive ? LioJourneyDeletableEntry.entries(from: snapshot) : []

        itineraryOverviewCard(list: list, overview: overview)

        if let activeBoard {
            LioTripChangeSection(board: activeBoard, tripTitle: title(list), language: language)
                .id(ObjectIdentifier(activeBoard))
        }

        if journeyActive, let journey, !importPlan.summary.isEmpty || deviceImportStatus != .idle {
            LioJourneyDeviceImportCard(
                language: language,
                summary: importPlan.summary,
                status: deviceImportStatus,
                isBusy: deviceImportBusy,
                onAgree: { await performDeviceImport(on: journey, plan: importPlan) },
                onDecline: {
                    // Never allow marking an unresolved upload as declined/not uploaded (ADR-0014 §6/§8).
                    guard deviceImportStatus != .waiting else { return }
                    deviceImportStatus = .declined
                },
                onRecheck: { await recheckDeviceImport(on: journey) }
            )
        }

        if canvasEnabled {
            let canvasKey = list.plan?.tripID ?? snapshot?.journey?.journeyID ?? "local"
            LioTripCanvasScreen(
                language: language,
                plan: list.plan,
                store: canvasStore,
                openChat: openChat,
                map: canvasMap,
                embedded: true,
                externalChanges: activeBoard,
                showsChangeSection: false,
                showsModePicker: false,
                todayDayNumber: todayDayNumber,
                savedHotel: tripScopedHotel,
                fixedItems: fixedItems,
                itineraryHotels: list.plan?.itinerary.hotels ?? [],
                arrivalNumber: model.profile?.arrivalNumber,
                tripArrivalDate: list.arrival,
                tripDepartureDate: list.lastDay,
                currentAccountID: currentAccountID,
                onBrowseHotels: { cityID in
                    if let route = LioPicksNavigation.route(category: .hotels, city: cityID) {
                        router?.open(route)
                    }
                },
                onShowHotelDriver: { match in
                    hotelCardDriver = match
                },
                onSelectStopPass: { pass in
                    openStopPass(pass)
                },
                onAskCity: { cityName, cityID in
                    askAboutCity(cityName: cityName, cityID: cityID)
                },
                onCanvasChange: { next in
                    let cached = next.map {
                        LioTripsEmbeddedCanvasGate.CachedCanvas(
                            canvas: $0,
                            plan: list.plan,
                            journeyIdentity: journey?.displayIdentity
                        )
                    }
                    if embeddedCanvas != cached { embeddedCanvas = cached }
                }
            )
            .id(canvasKey)
            .environment(\.lioSavedPlans, savedPlans)
        } else {
            legacyItinerarySection(list: list, journeyActive: journeyActive, localWishes: localWishes)
        }

        if !fixedItems.isEmpty {
            fixedItemsSection(fixedItems)
        }

        if journeyActive, let journey, !deletableEntries.isEmpty {
            LioJourneyFieldDeleteSection(
                language: language,
                entries: deletableEntries,
                snapshot: snapshot,
                coordinator: journeyDeleteCoordinator,
                isBusy: journeyDeleteBusy,
                statusMessage: journeyDeleteStatus,
                onDelete: { target in
                    await performJourneyDelete(target, on: journey)
                },
                onConfirmBound: { confirmation in
                    await performBoundJourneyDelete(confirmation, on: journey)
                }
            )
        }
    }

    private func itineraryOverviewCard(list: LioTripChecklist, overview: LioTripsOverviewSummary) -> some View {
        let heading = overview.dayCount > 0 ? (list.plan?.title ?? LioTripsPhase2Copy.yourTrip(language)) : title(list)
        let primaryLine = overview.dayCount > 0
            ? LioTripsPhase2Copy.daysAndCities(days: overview.dayCount, cities: overview.cities.count, language)
            : LioTripHomeCopy.dates(arrival: list.arrival, lastDay: list.lastDay, language)
        var extras: [String] = []
        if overview.wishCount > 0 {
            extras.append(LioTripsPhase2Copy.wantToGoCount(overview.wishCount, language))
        }
        if overview.bookedCount > 0 {
            extras.append(LioTripsPhase2Copy.bookedCount(overview.bookedCount, language))
        }
        return VStack(alignment: .leading, spacing: 4) {
            Text(heading)
                .font(LioTheme.display(.title2).weight(.bold))
                .foregroundStyle(LioTheme.ink)
                .fixedSize(horizontal: false, vertical: true)
                .accessibilityAddTraits(.isHeader)
            Text(([primaryLine] + extras).joined(separator: " · "))
                .font(.subheadline)
                .foregroundStyle(LioGlassPalette.selected)
                .fixedSize(horizontal: false, vertical: true)
        }
        .padding(.horizontal, 2)
        .frame(maxWidth: .infinity, alignment: .leading)
        .accessibilityElement(children: .combine)
        .accessibilityIdentifier("lio.trips.itinerary.overview")
    }

    private func adjustWithLioBar(list: LioTripChecklist) -> some View {
        Button {
            adjustWithLio(list: list)
        } label: {
            HStack(spacing: LioTheme.Spacing.sm) {
                LioHeadImage(size: 30)
                    .accessibilityHidden(true)
                Text(LioTripsPhase2Copy.adjustWithLio(language))
                    .font(.headline.weight(.semibold))
                    .foregroundStyle(LioGlassPalette.selected)
                    .lineLimit(1)
            }
            .padding(.horizontal, LioTheme.Spacing.lg)
            .frame(maxWidth: .infinity, minHeight: 54)
            .background(LioTripsGlassPalette.plumSoft, in: Capsule())
            .overlay {
                Capsule().stroke(LioTheme.hairline.opacity(0.6), lineWidth: 0.75)
                    .allowsHitTesting(false)
            }
            .contentShape(Capsule())
        }
        .buttonStyle(.plain)
        .padding(.horizontal, LioTheme.Spacing.md)
        .padding(.top, LioTheme.Spacing.xs)
        .padding(.bottom, LioTheme.Spacing.sm)
        .accessibilityIdentifier("lio.trips.itinerary.adjust")
    }

    private func adjustWithLio(list: LioTripChecklist) {
        let tripID = list.plan?.tripID ?? journey?.visibleSnapshot?.journey?.journeyID ?? "current-trip"
        let titleZH = list.plan?.title ?? LioTripsPhase2Copy.yourTrip(.chinese)
        let titleEN = list.plan?.title ?? LioTripsPhase2Copy.yourTrip(.english)
        if let attachComposerChip, let accountID = currentAccountID,
           let chip = LioComposerContextChip.trip(
               id: tripID,
               titleZH: titleZH,
               titleEN: titleEN,
               ownerAccountID: accountID
           ) {
            attachComposerChip(chip)
            return
        }
        if let askLio {
            askLio(LioTripsPhase2Copy.adjustDraftPrompt(city: currentCityName(), language))
            return
        }
        openChat()
    }

    private func askAboutCity(cityName: String, cityID: String?) {
        let resolvedID = cityID ?? LioTripsCityResolver.cityID(from: cityName)
        let stableID = resolvedID ?? cityName.lowercased().replacingOccurrences(of: " ", with: "-")
        let metro = resolvedID.flatMap(LioMetroCity.named)
        let labelZH = metro?.nameZH ?? cityName
        let labelEN = metro?.nameEN ?? cityName
        if let attachComposerChip, let accountID = currentAccountID,
           let chip = LioComposerContextChip.city(
               id: stableID,
               nameZH: labelZH,
               nameEN: labelEN,
               ownerAccountID: accountID
           ) {
            attachComposerChip(chip)
            return
        }
        if let askLio {
            askLio(LioTripsPhase2Copy.adjustDraftPrompt(city: cityName, language))
            return
        }
        openChat()
    }

    private func syncDeviceImportReconciliation() {
        guard deviceImportStatus == .waiting, let id = deviceImportActionID, let journey else { return }
        guard let settled = journey.takeSettled(id) else { return }
        switch settled {
        case .result(let result) where result.state == .saved:
            deviceImportStatus = .saved
            deviceImportActionID = nil
        case .result:
            deviceImportStatus = .failed
            deviceImportActionID = nil
        case .missing:
            deviceImportStatus = .failed
            deviceImportActionID = nil
        }
    }

    private func recheckDeviceImport(on journey: LioJourneyStore) async {
        guard deviceImportStatus == .waiting, !deviceImportBusy else { return }
        deviceImportBusy = true
        defer { deviceImportBusy = false }
        await journey.reconcile()
        syncDeviceImportReconciliation()
    }

    private func performDeviceImport(on journey: LioJourneyStore, plan: LioJourneyDeviceImportPlan) async {
        guard !deviceImportBusy, deviceImportStatus != .waiting else { return }
        deviceImportBusy = true
        defer { deviceImportBusy = false }
        let actionID = deviceImportActionID ?? JourneyV1.newActionID()
        deviceImportActionID = actionID
        let outcome = await journey.deviceImport(
            consent: true,
            ops: plan.ops,
            expectedJourneyID: plan.journeyID,
            expectedNeedsVersion: plan.shownVersion?.needsVersion,
            actionID: actionID
        )
        switch outcome {
        case .saved:
            deviceImportStatus = .saved
            deviceImportActionID = nil
        case .unknown(let id):
            deviceImportActionID = id
            deviceImportStatus = .waiting
        case .failed(.alreadyImported):
            deviceImportStatus = .alreadyImported
            deviceImportActionID = nil
        case .notSaved, .failed:
            deviceImportStatus = .failed
            deviceImportActionID = nil
        }
    }

    private func performBoundJourneyDelete(
        _ confirmation: LioJourneyDeleteConfirmation,
        on journey: LioJourneyStore
    ) async {
        guard !journeyDeleteBusy else { return }
        journeyDeleteBusy = true
        defer { journeyDeleteBusy = false }
        guard let outcome = await journeyDeleteCoordinator.confirm(confirmation, on: journey, language: language) else {
            return
        }
        switch outcome {
        case .saved:
            journeyDeleteStatus = LioTripsPhase2Copy.removedFromTrip(language)
        case .unknown:
            journeyDeleteStatus = LioTripsPhase2Copy.stillUpdating(language)
        case .notSaved(let result) where result.reason == .version || result.reason == .journey:
            journeyDeleteStatus = nil
        case .notSaved, .failed:
            journeyDeleteStatus = LioTripsPhase2Copy.removeFailed(language)
        }
    }

    private func performJourneyDelete(_ target: LioJourneyDeletableEntry.Target, on journey: LioJourneyStore) async {
        guard !journeyDeleteBusy else { return }
        journeyDeleteBusy = true
        defer { journeyDeleteBusy = false }
        let outcome = await LioJourneyDeletableEntry.performDelete(target, on: journey)
        switch outcome {
        case .saved:
            journeyDeleteStatus = LioTripsPhase2Copy.removedFromTrip(language)
        case .unknown:
            journeyDeleteStatus = LioTripsPhase2Copy.stillUpdating(language)
        case .notSaved, .failed:
            journeyDeleteStatus = LioTripsPhase2Copy.removeFailed(language)
        }
    }

    private func fixedItemsSection(_ items: [LioTripsFixedItemStatus]) -> some View {
        VStack(alignment: .leading, spacing: LioTheme.Spacing.xs) {
            Text(language.text("Bookings you noted", "你标记的预订"))
                .font(.headline).foregroundStyle(LioTheme.ink)
                .accessibilityAddTraits(.isHeader)
            Text(LioStatusCopy.detail(.ticketPending, language))
                .font(.footnote).foregroundStyle(LioTheme.inkSecondary)
                .fixedSize(horizontal: false, vertical: true)
            ForEach(items) { item in
                if let transit = LioFlightyTransitModel.infer(from: item) {
                    LioFlightyTransitBar(
                        model: transit,
                        language: language,
                        bookingIdentifier: "lio.trips.itinerary.booking.\(item.id)"
                    )
                } else {
                    HStack(alignment: .top, spacing: LioTheme.Spacing.sm) {
                        Text(item.description)
                            .font(.subheadline).foregroundStyle(LioTheme.ink)
                            .fixedSize(horizontal: false, vertical: true)
                        Spacer(minLength: LioTheme.Spacing.xs)
                        Text(item.bookingStatus.label(language))
                            .font(.caption.weight(.semibold))
                            .foregroundStyle(item.bookingStatus == .booked ? LioTheme.jade : LioTheme.inkSecondary)
                            .padding(.horizontal, LioTheme.Spacing.xs)
                            .padding(.vertical, 4)
                            .background(LioTheme.surfaceSunken, in: Capsule())
                            .accessibilityIdentifier("lio.trips.itinerary.booking.\(item.id)")
                    }
                    .padding(.vertical, LioTheme.Spacing.xxs)
                }
            }
        }
        .padding(LioTheme.Spacing.md)
        .frame(maxWidth: .infinity, alignment: .leading)
        .lioElevatedCard(cornerRadius: LioTheme.Radius.card)
        .accessibilityElement(children: .contain)
        .accessibilityIdentifier("lio.trips.itinerary.booked")
        .id("lio.trips.itinerary.booked")
    }

    @ViewBuilder private func legacyItinerarySection(
        list: LioTripChecklist,
        journeyActive: Bool,
        localWishes: [LioTripCanvas.Point] = []
    ) -> some View {
        if let plan = list.plan {
            let isReduceMotion = reduceMotion
            VStack(alignment: .leading, spacing: LioTheme.Spacing.md) {
                ForEach(plan.itinerary.days) { day in
                    VStack(alignment: .leading, spacing: LioTheme.Spacing.xs) {
                        let headingParts = [
                            language.text("Day \(day.number)", "第 \(day.number) 天"),
                            day.date.flatMap(LioTripDay.init).map { LioTripHomeCopy.dayText($0, language) },
                            day.area.isEmpty ? nil : day.area,
                        ].compactMap { $0 }
                        Text(headingParts.joined(separator: " · "))
                            .font(.headline).foregroundStyle(LioTheme.ink)
                            .accessibilityAddTraits(.isHeader)
                        if !day.theme.isEmpty {
                            Text(day.theme).font(.footnote).foregroundStyle(LioTheme.inkSecondary)
                        }
                        if day.stops.isEmpty {
                            Text(language.text("Nothing planned yet.", "这一天还没有安排。"))
                                .font(.footnote).foregroundStyle(LioTheme.inkSecondary)
                        } else {
                            ForEach(day.stops) { stop in
                                HStack(alignment: .firstTextBaseline, spacing: LioTheme.Spacing.sm) {
                                    Text(stop.time ?? "—")
                                        .font(.footnote.monospacedDigit())
                                        .foregroundStyle(LioTheme.inkSecondary)
                                        .frame(minWidth: 44, alignment: .leading)
                                    Text(stop.place.displayName(language))
                                        .font(.body).foregroundStyle(LioTheme.ink)
                                        .fixedSize(horizontal: false, vertical: true)
                                    Spacer(minLength: 0)
                                }
                                .accessibilityElement(children: .combine)
                            }
                        }
                    }
                    .padding(LioTheme.Spacing.sm)
                    .frame(maxWidth: .infinity, alignment: .leading)
                    .lioElevatedCard(cornerRadius: LioTheme.Radius.card)
                    .scrollTransition(.interactive, axis: .vertical) { content, phase in
                        content
                            .scaleEffect(LioScrollCardMotion.scale(isIdentity: phase.isIdentity, reduceMotion: isReduceMotion))
                    }
                }
                secondary(LioNaming.showAllDays(plan.days.count, language), "lio.trip-home.schedule.all") {
                    path.append(.schedule)
                }
            }
            .accessibilityIdentifier("lio.trips.itinerary.timeline")
        } else {
            VStack(alignment: .leading, spacing: LioTheme.Spacing.xs) {
                Text(language.text("No itinerary yet", "还没有行程安排"))
                    .font(.headline).foregroundStyle(LioTheme.ink)
                Text(language.text("Plan a trip with Lio and save it to see your days here.",
                                   "和 Lio 规划行程并保存后，每一天都会显示在这里。"))
                    .font(.subheadline).foregroundStyle(LioTheme.inkSecondary)
                    .fixedSize(horizontal: false, vertical: true)
                primary(language.text("Plan with Lio", "和 Lio 规划"), "lio.trips.itinerary.chat") { openChat() }
            }
            .padding(LioTheme.Spacing.md)
            .frame(maxWidth: .infinity, alignment: .leading)
            .lioCard(RoundedRectangle(cornerRadius: LioTheme.Radius.card))
            .accessibilityIdentifier("lio.trips.itinerary.empty")
        }
        let journeyWishPoints: [LioTripCanvas.Point] = {
            guard journeyActive, let snapshot = journey?.visibleSnapshot else { return [] }
            return snapshot.wishes.compactMap { wish in
                guard LioTripDisplayText.permits(wish.text) else { return nil }
                return LioTripCanvas.Point(
                    id: wish.wishID, placeID: nil, nameZH: wish.text, nameEN: wish.text,
                    address: nil, coordinate: nil, time: nil, kind: .unspecified,
                    origin: wish.origin == .lio ? .lio : .user
                )
            }
        }()
        let unifiedWishes = LioUnifiedWishlist.merged(
            primary: journeyWishPoints,
            local: localWishes,
            excludingScheduled: list.plan.map { LioTripCanvas(plan: $0).days.flatMap(\.points) } ?? []
        )
        if !unifiedWishes.isEmpty {
            VStack(alignment: .leading, spacing: LioTheme.Spacing.xs) {
                Label(language.text("Want to go", "想去"), systemImage: "heart")
                    .font(.headline).foregroundStyle(LioTheme.ink)
                    .accessibilityAddTraits(.isHeader)
                ForEach(unifiedWishes) { wish in
                    Text(wish.name(language))
                        .font(.subheadline).foregroundStyle(LioTheme.ink)
                        .fixedSize(horizontal: false, vertical: true)
                }
            }
            .padding(LioTheme.Spacing.md)
            .frame(maxWidth: .infinity, alignment: .leading)
            .lioCard(RoundedRectangle(cornerRadius: LioTheme.Radius.card))
            .accessibilityIdentifier("lio.trips.itinerary.wishes")
            .id("lio.trips.itinerary.wishes")
        }
    }

    // MARK: - Map (full-viewport, outside the ScrollView)

    @ViewBuilder private func mapContent(list: LioTripChecklist) -> some View {
        let projection = mapProjection(for: list)
        let activeFilter = projection.resolvedScope(tabSession.mapScope)
        let filteredPlaces = projection.places(for: activeFilter)
        let input = projection.displayInput(for: activeFilter, isAccessibilitySize: typeSize.isAccessibilitySize)
        let scene = LioTripMapScene(input, language: language)
        let templateID = list.plan.flatMap { $0.source == .template ? $0.tripID : nil }
        let effectiveSelection = LioTripsMapScopeCopy.preferredSelection(
            current: selectedMapPointID,
            places: filteredPlaces,
            scene: scene
        )
        let selectedPlace = effectiveSelection.flatMap { id in filteredPlaces.first(where: { $0.id == id }) }

        Group {
            if let message = scene.emptyMessage {
                ScrollView {
                    VStack(alignment: .leading, spacing: LioTheme.Spacing.md) {
                        if plansUnreadable { newerPlansNotice }
                        LioTripMapNotice(message: message, language: language)
                        if !scene.unplaced.isEmpty {
                            VStack(spacing: 0) {
                                LioTripMapPlaceRow.rows(
                                    filteredPlaces,
                                    showsDay: !isSingleDayScope(activeFilter),
                                    language: language
                                ) { id in
                                    selectedMapPointID = id
                                }
                            }
                            .padding(.horizontal, LioTheme.Spacing.md)
                            .lioCard(RoundedRectangle(cornerRadius: LioTheme.Radius.card))
                        }
                    }
                    .padding(.horizontal, LioTheme.Spacing.md)
                    .padding(.vertical, LioTheme.Spacing.sm)
                }
                .safeAreaInset(edge: .top, spacing: 0) {
                    mapOverlayControls(projection: projection, selected: activeFilter, showsLocateButton: false)
                }
                .safeAreaInset(edge: .bottom, spacing: 0) {
                    if !filteredPlaces.isEmpty {
                        mapBottomStopCard(
                            selectedPlace: selectedPlace,
                            places: filteredPlaces,
                            unplacedCount: scene.unplaced.count,
                            activeFilter: activeFilter,
                            templateID: templateID
                        )
                    }
                }
            } else {
                ZStack {
                    LioMapKitTripLayer()
                        .fullViewportContent(
                            scene: scene,
                            selectedID: effectiveSelection,
                            locateRequest: mapLocateRequest,
                            locationConsent: locationConsent,
                            onConsentNeeded: { asksMapLocationConsent = true },
                            onLocationDenied: { showsMapLocationAlert = true }
                        ) { pointID in
                            selectedMapPointID = pointID
                            showsMapStopList = false
                        }
                        .frame(maxWidth: .infinity, maxHeight: .infinity)
                        .accessibilityIdentifier("lio.tripmap.map")

                    VStack(spacing: 0) {
                        mapOverlayControls(projection: projection, selected: activeFilter)
                        if plansUnreadable {
                            newerPlansNotice
                                .padding(.horizontal, LioTheme.Spacing.sm)
                                .padding(.vertical, LioTheme.Spacing.xs)
                                .lioCard(RoundedRectangle(cornerRadius: LioTheme.Radius.card))
                                .padding(.horizontal, LioTheme.Spacing.md)
                                .padding(.top, LioTheme.Spacing.xs)
                        }
                        Spacer(minLength: 0)
                        if !filteredPlaces.isEmpty {
                            mapBottomStopCard(
                                selectedPlace: selectedPlace,
                                places: filteredPlaces,
                                unplacedCount: scene.unplaced.count,
                                activeFilter: activeFilter,
                                templateID: templateID
                            )
                        }
                    }
                }
            }
        }
        .accessibilityIdentifier("lio.trips.map")
    }

    private func isSingleDayScope(_ scope: LioTripsMapScope) -> Bool {
        if case .day = scope { return true }
        return false
    }

    private func mapOverlayControls(
        projection: LioTripsMapProjection,
        selected: LioTripsMapScope,
        showsLocateButton: Bool = true
    ) -> some View {
        HStack(alignment: .center, spacing: LioTheme.Spacing.sm) {
            Menu {
                Button {
                    tabSession.selectMapScope(.wholeTrip)
                } label: {
                    if selected == .wholeTrip {
                        Label(LioTripsMapScopeCopy.title(for: .wholeTrip, language: language), systemImage: "checkmark")
                    } else {
                        Text(LioTripsMapScopeCopy.title(for: .wholeTrip, language: language))
                    }
                }
                .accessibilityIdentifier("lio.trips.map.whole")

                if !projection.cities.isEmpty {
                    Section(LioTripsMapScopeCopy.citiesSection(language)) {
                        ForEach(Array(projection.cities.enumerated()), id: \.element) { index, city in
                            Button {
                                tabSession.selectMapScope(.city(city))
                            } label: {
                                if selected == .city(city) {
                                    Label(city, systemImage: "checkmark")
                                } else {
                                    Text(city)
                                }
                            }
                            .accessibilityIdentifier("lio.trips.map.city.\(index)")
                        }
                    }
                }

                if !projection.dayNumbers.isEmpty {
                    Section(LioTripsMapScopeCopy.daysSection(language)) {
                        ForEach(projection.dayNumbers, id: \.self) { day in
                            let label = LioTripsMapScopeCopy.dayOption(day, language: language)
                            Button {
                                tabSession.selectMapScope(.day(day))
                            } label: {
                                if selected == .day(day) {
                                    Label(label, systemImage: "checkmark")
                                } else {
                                    Text(label)
                                }
                            }
                            .accessibilityIdentifier("lio.trips.map.day.\(day)")
                        }
                    }
                }
            } label: {
                HStack(spacing: LioTheme.Spacing.xs) {
                    Image(systemName: "square.3.layers.3d.down.left")
                        .font(.subheadline.weight(.semibold))
                        .foregroundStyle(LioGlassPalette.selected)
                        .accessibilityHidden(true)
                    Text(LioTripsMapScopeCopy.title(for: selected, language: language))
                        .font(.subheadline.weight(.semibold))
                        .foregroundStyle(LioGlassPalette.selected)
                        .lineLimit(1)
                    Image(systemName: "chevron.down")
                        .font(.caption.weight(.semibold))
                        .foregroundStyle(LioGlassPalette.muted)
                        .accessibilityHidden(true)
                }
                .padding(.horizontal, LioTheme.Spacing.md)
                .frame(minHeight: 44)
                .lioFloatingSurface(Capsule(), interactive: true, style: .clear)
                .contentShape(Capsule())
            }
            .accessibilityLabel(LioTripsMapScopeCopy.scopePickerLabel(language))
            .accessibilityValue(LioTripsMapScopeCopy.title(for: selected, language: language))
            .accessibilityIdentifier("lio.trips.map.filters")

            Spacer(minLength: LioTheme.Spacing.xs)

            if showsLocateButton {
                Button {
                    if case .requestConsent = LioTripsMapLocationGate.decide(consent: locationConsent) {
                        asksMapLocationConsent = true
                    } else {
                        mapLocateRequest += 1
                    }
                } label: {
                    Image(systemName: "location.fill")
                        .font(.system(size: 17, weight: .semibold))
                        .foregroundStyle(LioGlassPalette.selected)
                        .frame(width: 44, height: 44)
                        .lioFloatingSurface(Circle(), interactive: true, style: .clear)
                        .contentShape(Circle())
                }
                .buttonStyle(.plain)
                .accessibilityLabel(LioTripsMapScopeCopy.locateLabel(language))
                .accessibilityIdentifier("lio.trips.map.locate")
            }

            Button {
                dismissMapOverlay()
            } label: {
                Image(systemName: "xmark")
                    .font(.system(size: 16, weight: .semibold))
                    .foregroundStyle(LioGlassPalette.selected)
                    .frame(width: 44, height: 44)
                    .lioFloatingSurface(Circle(), interactive: true, style: .clear)
                    .contentShape(Circle())
            }
            .buttonStyle(.plain)
            .accessibilityLabel(LioTripsMapScopeCopy.closeRouteMap(language))
            .accessibilityHint(LioTripsMapScopeCopy.closeRouteMapHint(language))
            .accessibilityIdentifier("lio.trips.map.close")
        }
        .padding(.horizontal, LioTheme.Spacing.md)
        .padding(.top, LioTheme.Spacing.sm)
        .lioFloatingGroup()
    }

    private func mapBottomStopCard(
        selectedPlace: LioTripMapPlace?,
        places: [LioTripMapPlace],
        unplacedCount: Int,
        activeFilter: LioTripsMapScope,
        templateID: String?
    ) -> some View {
        let shape = RoundedRectangle(cornerRadius: LioTheme.Radius.hero, style: .continuous)
        return VStack(alignment: .leading, spacing: LioTheme.Spacing.sm) {
            Button {
                showsMapStopList.toggle()
            } label: {
                Capsule()
                    .fill(LioTheme.hairline)
                    .frame(width: 36, height: 4)
                    .frame(maxWidth: .infinity, minHeight: 44)
                    .contentShape(Rectangle())
            }
            .buttonStyle(.plain)
            .accessibilityLabel(LioTripsMapScopeCopy.toggleStopsList(expanded: showsMapStopList, language: language))
            .accessibilityIdentifier("lio.trips.map.sheet-toggle")

            if showsMapStopList {
                ScrollView {
                    VStack(alignment: .leading, spacing: 0) {
                        LioTripMapPlaceRow.rows(
                            places,
                            showsDay: !isSingleDayScope(activeFilter),
                            language: language
                        ) { id in
                            selectedMapPointID = id
                            showsMapStopList = false
                        }
                    }
                }
                .frame(maxHeight: 210)
            } else if let place = selectedPlace {
                let destination = LioTripMapDestination.resolve(place, saved: savedPlans, templateID: templateID)
                let index = (places.firstIndex(where: { $0.id == place.id }) ?? 0) + 1
                VStack(alignment: .leading, spacing: 4) {
                    Text(LioTripsMapScopeCopy.stopCounter(
                        index: index,
                        total: places.count,
                        time: place.time,
                        language: language
                    ))
                    .font(.caption.weight(.semibold))
                    .tracking(0.6)
                    .foregroundStyle(LioGlassPalette.muted)
                    if destination == .unavailable {
                        Text(language.text("This stop is unavailable.", "这个地点暂时不可用。"))
                            .font(.headline)
                            .foregroundStyle(LioTheme.ink)
                    } else {
                        mapStopTitle(place)
                        if let address = place.address, !address.isEmpty {
                            Text(address)
                                .font(.footnote)
                                .foregroundStyle(LioTheme.inkSecondary)
                                .lineLimit(typeSize.isAccessibilitySize ? nil : 2)
                                .fixedSize(horizontal: false, vertical: true)
                        }
                    }
                }
                .frame(maxWidth: .infinity, alignment: .leading)
                .accessibilityElement(children: .combine)

                if unplacedCount > 0 {
                    Button { showsMapStopList = true } label: {
                        Text(LioTripsMapScopeCopy.unplacedCount(unplacedCount, language: language))
                            .font(.caption.weight(.medium))
                            .foregroundStyle(LioGlassPalette.muted)
                            .frame(maxWidth: .infinity, minHeight: 44, alignment: .leading)
                            .contentShape(Rectangle())
                    }
                    .buttonStyle(.plain)
                    .accessibilityIdentifier("lio.trips.map.unplaced-count")
                }

                if destination.allowsDirections {
                    ViewThatFits(in: .horizontal) {
                        HStack(spacing: LioTheme.Spacing.sm) {
                            mapStopActions(place: place, templateID: templateID, destination: destination, whole: true)
                        }
                        VStack(spacing: LioTheme.Spacing.xs) {
                            mapStopActions(place: place, templateID: templateID, destination: destination, whole: false)
                        }
                    }
                } else if destination != .unavailable {
                    Text(language.text("Unverified location. Directions unavailable.", "位置未经确认，无法导航。"))
                        .font(.footnote)
                        .foregroundStyle(LioTheme.inkSecondary)
                    mapShowCardButton(place: place, templateID: templateID, whole: false)
                }
            }
        }
        .padding(.horizontal, LioTheme.Spacing.md)
        .padding(.top, LioTheme.Spacing.xxs)
        .padding(.bottom, LioTheme.Spacing.md)
        .frame(maxWidth: .infinity, alignment: .leading)
        .background {
            shape
                .fill(reduceTransparency ? LioTheme.surface : LioTheme.surface.opacity(0.96))
                .shadow(
                    color: reduceTransparency ? .clear : LioGlassPalette.shadow,
                    radius: LioTripsGlassPalette.sheetShadowBlur,
                    y: -2
                )
                .overlay {
                    shape.stroke(LioTheme.hairline, lineWidth: LioTheme.outlineWidth)
                        .allowsHitTesting(false)
                }
        }
        .padding(.horizontal, LioTheme.Spacing.sm)
        .padding(.bottom, LioTheme.Spacing.xs)
        .accessibilityElement(children: .contain)
        .accessibilityIdentifier("lio.trips.map.selected")
    }

    @ViewBuilder
    private func mapStopTitle(_ place: LioTripMapPlace) -> some View {
        let primary = language == .chinese ? place.nameZH : (place.secondName ?? place.nameZH)
        let secondary = language == .chinese ? place.secondName : (place.secondName == nil ? nil : place.nameZH)
        if typeSize.isAccessibilitySize {
            VStack(alignment: .leading, spacing: 2) {
                Text(primary)
                    .font(LioTheme.display(.title3).weight(.bold))
                    .foregroundStyle(LioTheme.ink)
                    .fixedSize(horizontal: false, vertical: true)
                if let secondary, !secondary.isEmpty {
                    Text(secondary)
                        .font(.subheadline.weight(.medium))
                        .foregroundStyle(LioGlassPalette.muted)
                        .fixedSize(horizontal: false, vertical: true)
                }
            }
        } else {
            HStack(alignment: .firstTextBaseline, spacing: LioTheme.Spacing.xs) {
                Text(primary)
                    .font(LioTheme.display(.title3).weight(.bold))
                    .foregroundStyle(LioTheme.ink)
                    .lineLimit(2)
                if let secondary, !secondary.isEmpty {
                    Text(secondary)
                        .font(.subheadline.weight(.medium))
                        .foregroundStyle(LioGlassPalette.muted)
                        .lineLimit(1)
                }
            }
        }
    }

    @ViewBuilder
    private func mapStopActions(
        place: LioTripMapPlace,
        templateID: String?,
        destination: LioTripMapDestination,
        whole: Bool
    ) -> some View {
        Button {
            openMapDirections(place: place, templateID: templateID)
        } label: {
            Label(LioTripsMapScopeCopy.directions(language), systemImage: "location.fill")
                .font(.subheadline.weight(.semibold))
                .lineLimit(1)
                .fixedSize(horizontal: whole, vertical: false)
                .foregroundStyle(LioTripsGlassPalette.onPlum)
                .frame(maxWidth: .infinity, minHeight: 48)
                .padding(.horizontal, LioTheme.Spacing.sm)
                .background(LioTripsGlassPalette.plumFill, in: Capsule())
                .contentShape(Capsule())
        }
        .buttonStyle(.plain)
        .accessibilityIdentifier("lio.trips.map.directions")

        mapShowCardButton(place: place, templateID: templateID, whole: whole)
    }

    private func mapShowCardButton(place: LioTripMapPlace, templateID: String?, whole: Bool) -> some View {
        Button {
            mapDriverTemplateID = templateID
            mapDriver = LioTripMapDriver(
                opened: place,
                sessionIsCurrent: sessionIsCurrent,
                saved: savedPlans,
                templateID: templateID
            )
        } label: {
            Label(LioTripsMapScopeCopy.showCard(language), systemImage: "person.text.rectangle")
                .font(.subheadline.weight(.semibold))
                .lineLimit(1)
                .fixedSize(horizontal: whole, vertical: false)
                .foregroundStyle(LioGlassPalette.selected)
                .frame(maxWidth: .infinity, minHeight: 48)
                .padding(.horizontal, LioTheme.Spacing.sm)
                .background(LioTripsGlassPalette.plumSoft, in: Capsule())
                .contentShape(Capsule())
        }
        .buttonStyle(.plain)
        .accessibilityIdentifier("lio.trips.map.show-card")
    }

    private func openMapDirections(place: LioTripMapPlace, templateID: String?) {
        guard LioTripMapDestination.resolve(place, saved: savedPlans, templateID: templateID).allowsDirections else {
            return
        }
        if let coordinate = place.coordinate {
            let item = MKMapItem(placemark: MKPlacemark(coordinate: CLLocationCoordinate2D(
                latitude: coordinate.latitude,
                longitude: coordinate.longitude
            )))
            item.name = place.nameZH
            showsMapNavigationAlert = !item.openInMaps(launchOptions: [
                MKLaunchOptionsDirectionsModeKey: MKLaunchOptionsDirectionsModeDefault
            ])
            return
        }
        guard let url = LioTripMapPlaces.mapsSearchURL(place) else {
            showsMapNavigationAlert = true
            return
        }
        openURL(url) { accepted in showsMapNavigationAlert = !accepted }
    }

    /// The saved trips need a newer app; they stay on this phone untouched.
    private var newerPlansNotice: some View {
        Label(language.text("Your saved trips were saved by a newer version of the app. Update the app to see them; they stay on this phone.",
                            "已保存的行程来自更新版本的 App。请更新 App 后查看；行程仍保存在手机上。"),
              systemImage: "arrow.down.app")
            .font(.subheadline).foregroundStyle(LioTheme.ink)
            .accessibilityIdentifier("lio.trip-home.plans-newer-version")
    }

    // MARK: - Reminders (A-8 #2852)

    private struct ReminderOpening: Equatable {
        let pending: String?
        let settled: Bool
        let records: Int
    }

    /// A notification opened: its card is drawn out and scrolled to, once the records are read. A notification of
    /// another account, or one whose card is gone (or that has none, like "time to leave"), just opens the home.
    private func openReminder(_ proxy: ScrollViewProxy) {
        let route = LioReminderRoute.shared
        guard let id = route.pending else { return }
        // Reminders off in this build: the tap only opened the app; the page is left as it was.
        guard let reminderBoard else { _ = route.take(); return }
        guard let scope = reminderScope, scope.owns(id) else { _ = route.take(); return }
        if let card = reminderBoard.card(for: id, scope: scope) {
            _ = route.take()
            path = []
            tabSession.select(.now)
            openedReminder = card.dedupeKey
            withAnimation { proxy.scrollTo(card.dedupeKey, anchor: .top) }
            let key = card.dedupeKey
            Task {
                try? await Task.sleep(for: .seconds(4))
                if openedReminder == key { withAnimation { openedReminder = nil } }
            }
        } else if reminderBoard.settled {
            _ = route.take()
            path = []
        }
    }

    private struct LiveActivitySyncKey: Equatable {
        let kind: LioJourneyLiveActivityKind?
        let primaryTitle: String?
        let secondarySubtitle: String?
        let transitCode: String?
        let progress: Double?
        let countdownTargetEpoch: TimeInterval?
        let countdownLabel: String?
        let remainingStayDays: Int?
        let isStayOverdue: Bool?
        let overdueDays: Int?
        let languageCode: String?
        let deepLinkPath: String?
        let hasController: Bool
        let sessionCurrent: Bool
    }

    private func liveActivitySyncKey(for snapshot: LioJourneyLiveActivitySnapshot?) -> LiveActivitySyncKey {
        LiveActivitySyncKey(
            kind: snapshot?.kind,
            primaryTitle: snapshot?.primaryTitle,
            secondarySubtitle: snapshot?.secondarySubtitle,
            transitCode: snapshot?.transitCode,
            progress: snapshot?.progress,
            countdownTargetEpoch: snapshot?.countdownTargetEpoch,
            countdownLabel: snapshot?.countdownLabel,
            remainingStayDays: snapshot?.remainingStayDays,
            isStayOverdue: snapshot?.isStayOverdue,
            overdueDays: snapshot?.overdueDays,
            languageCode: snapshot?.language.wireCode,
            deepLinkPath: snapshot?.deepLinkURL.absoluteString,
            hasController: liveActivityController != nil,
            sessionCurrent: sessionIsCurrent()
        )
    }

    private func syncLiveActivity(_ snapshot: LioJourneyLiveActivitySnapshot?, now: Date) async {
        guard let liveActivityController else { return }
        guard sessionIsCurrent() else {
            if liveActivityController.hasActiveActivity {
                _ = await liveActivityController.handleSignOut()
            }
            return
        }
        guard let snapshot else {
            if liveActivityController.hasActiveActivity {
                _ = await liveActivityController.endCurrent(immediate: true)
            }
            return
        }
        _ = await liveActivityController.startOrUpdate(snapshot: snapshot, now: now)
    }

    private func routeLiveActivityDestination(
        _ destination: LioLiveActivityDestination,
        list: LioTripChecklist,
        projection: LioTripsTodayProjection
    ) {
        _ = LioLiveActivityRoute.shared.take()
        path = []
        switch destination {
        case .driverCard:
            tabSession.select(.now)
            if tools.showCards,
               let next = projection.nextStop,
               LioTripPublicShowCardSanitizer.makePublicShowCard(
                   id: "la-next-\(next.id ?? "next")",
                   requestZH: next.driverRequestZH,
                   placeNameZH: next.nameZH,
                   placeNameEN: next.nameEN,
                   addressZH: next.address
               ) != nil {
                nextStopDriver = next
            } else if tools.showCards,
                      let saved = hotelResolution(for: list, activeCityID: projection.activeCityID).confirmedHotel,
                      LioTripPublicShowCardSanitizer.makePublicShowCard(
                          id: "la-hotel",
                          requestZH: LioStayHotel.driverRequestZH,
                          placeNameZH: saved.place.nameZH,
                          placeNameEN: saved.place.nameEN,
                          addressZH: saved.place.addressZH
                      ) != nil {
                sheet = .driver
            } else {
                liveActivityScrollTarget = "lio.trip-home.now"
            }
        case .nextStop:
            tabSession.select(.now)
            liveActivityScrollTarget = projection.nextStop != nil ? "lio.trip-home.now" : "lio.trip-home.header"
        case .transit:
            let journeyActive = isJourneyTrip(list)
            let fixedItems = journeyActive ? LioTripsFactsProjection.fixedItems(from: journey?.visibleSnapshot) : []
            let resolvedTransit = LioTripTransitResolver.resolveTodayTransit(
                phase: list.phase,
                today: list.today,
                arrivalDay: list.arrival,
                departureDay: list.lastDay,
                arrivalNumber: model.profile?.arrivalNumber,
                fixedItems: fixedItems
            )
            if resolvedTransit != nil {
                tabSession.select(.now)
                liveActivityScrollTarget = "lio.trip-home.arrival-transit"
            } else {
                tabSession.select(.fullPlan)
                liveActivityScrollTarget = "lio.trips.itinerary.booked"
            }
        case .visaStay:
            tabSession.select(.now)
            visaStayExpandTrigger &+= 1
            liveActivityScrollTarget = "lio.visa-stay.card"
        }
    }

    // MARK: - State

    private func checklist(at date: Date) -> LioTripChecklist {
        let baseInput = LioTripChecklistInput(
            now: date, timeZone: timeZone, profile: model.profile, plans: plans, endedPlanIDs: model.endedPlanIDs, ticks: model.ticks,
            entry: tools.arrival?.entry(model.profile, nationality.wrappedValue, date),
            arrivalChecklist: tools.arrival?.checklist(),
            hotelSaved: tools.hotelStore == nil ? nil : false,
            showCards: tools.showCards,
            attractionBooking: tools.reminders != nil,
            scheduledReminders: reminders,
            reminderScope: tools.reminders?.scope ?? LioAttractionReminderScope(account: nil),
            business: tools.business,
            routableTools: routableTools
        )
        let base = LioTripChecklist(baseInput)
        guard tools.hotelStore != nil else { return base }
        let resolution = hotelResolution(for: base)
        var resolvedInput = baseInput
        resolvedInput.hotelSaved = resolution.confirmedHotel != nil
        resolvedInput.hotelResolution = resolution
        return LioTripChecklist(resolvedInput)
    }

    /// The tools the router can open here (#1765, #1979), as trip places decide it (#1740): the Tools tab must be
    /// shown and the tool visible in this build.
    private var routableTools: Set<LioTool> {
        guard router?.toolsShown == true else { return [] }
        var context = LioToolContext(language: language)
        context.taxiEntry = taxiEntry
        context.hotelFinder = hotelFinder
        return Set(LioToolCatalog.visible(context.availability()))
    }

    private func readTools() async {
        await model.reloadAsync()
        if let returnHotelModel {
            await returnHotelModel.reloadAsync()
            hotel = effectiveHotel
        } else if let hotelStore = tools.hotelStore, hotelStore.current {
            let directory = hotelStore.directory
            let loaded = await Task.detached(priority: .userInitiated) {
                (try? LioReturnHotelStore.readFromDisk(in: directory)) ?? nil
            }.value
            if !Task.isCancelled, hotelStore.current {
                LioTravelProfileStore.shared.didReadHotel(loaded, directory: directory)
                hotel = loaded
            }
        } else {
            hotel = nil
        }
        if let scheduler = tools.reminders { reminders = Set(await scheduler.scheduled().map(\.id)) }
    }

    private func tick(_ task: LioTripTask) {
        let completing = !task.isDone
        switch task.tick {
        case .manual: model.setTick(task.key, done: completing)
        case .arrivalStep(let step): tools.arrival?.setStep(step, completing)
        case .statusOnly: return
        }
        if completing {
            sealTrigger += 1
        }
        refresh += 1
    }

    private func open(_ task: LioTripTask) {
        switch task.kind {
        case .business(let business):
            switch business.action {
            case .officialPage(let url): openURL(url)
            case .route(let route): router?.open(route)
            case nil: return
            }
        case .medicalCard where medicalCard != nil:
            showsMedicalCard = true
        // #1979: a step that needs an answer asks for it first, once.
        case .entry where nationality.wrappedValue.isEmpty:
            after = .entryPage
            sheet = .passport
        case .arrival:
            sheet = .arrival
        case .hotel:
            sheet = .stay
        case .local:
            if let route = LioRoute(tool: .metro) { router?.open(route) }
        default:
            path.append(.task(task.key))
        }
    }

    /// The step's page once its question has been answered; closing the question without answering goes nowhere.
    private func continueAfterSheet() {
        guard let next = after else { return }
        after = nil
        switch next {
        case .entryPage:
            if !nationality.wrappedValue.isEmpty { path.append(.task("entry")) }
        case .hotelSearch:
            // The hotel search when this build has it; else Back to Hotel's "my hotel" page, as before.
            if routableTools.contains(.hotels), let route = LioRoute(tool: .hotels) {
                router?.open(route)
            } else if tools.hotelStore != nil {
                path.append(.task("hotel"))
            }
        }
    }

    // MARK: - Header

    private func title(_ list: LioTripChecklist) -> String {
        if let city = model.profile?.cityID.flatMap(LioMetroCity.named) { return city.name(in: language) }
        if let plan = list.plan, !plan.title.isEmpty { return plan.title }
        return language.text("Your China trip", "这趟中国之行")
    }

    private func header(_ list: LioTripChecklist) -> some View {
        VStack(alignment: .leading, spacing: LioTheme.Spacing.xs) {
            Text(title(list))
                .font(LioTheme.display(.largeTitle).bold())
                .foregroundStyle(LioTheme.ink)
                .fixedSize(horizontal: false, vertical: true)
                .accessibilityAddTraits(.isHeader)
            Text(LioTripHomeCopy.dates(arrival: list.arrival, lastDay: list.lastDay, language))
                .font(.subheadline)
                .foregroundStyle(LioTheme.inkSecondary)
            // #1979: with no dates there is nothing to say yet, so no "Before your trip" label.
            if list.phase != .beforeTrip(daysToGo: nil) {
                Label(LioTripHomeCopy.phase(list.phase, language), systemImage: phaseSymbol(list.phase))
                    .font(.subheadline.weight(.semibold))
                    .foregroundStyle(LioTheme.ink)
                    .padding(.horizontal, LioTheme.Spacing.sm)
                    .padding(.vertical, LioTheme.Spacing.xs)
                    .background(LioTheme.surfaceSunken, in: Capsule())
                    .accessibilityIdentifier("lio.trip-home.phase")
            }
        }
        .accessibilityElement(children: .combine)
        .accessibilityIdentifier("lio.trip-home.header")
        .id("lio.trip-home.header")
    }

    private func phaseSymbol(_ phase: LioTripPhase) -> String {
        switch phase {
        case .beforeTrip: "calendar"
        case .arrivalDay: "airplane.arrival"
        case .inChina: "sun.max"
        case .departureDay: "airplane.departure"
        case .ended: "checkmark.seal"
        }
    }

    // MARK: - Now

    @ViewBuilder private func nowCard(_ now: LioTripNow, _ list: LioTripChecklist, nowDate: Date) -> some View {
        let redesign = LioRedesignFlags.current[.tripHome]
        VStack(alignment: .leading, spacing: LioTheme.Spacing.sm) {
            if redesign && !now.hasNextStop {
                // #2692: the same kicker as the next-stop state, without the old sparkle.
                Text(language.text("Now", "现在")).lioTypeface(.kicker).foregroundStyle(LioTheme.inkSecondary)
                    .accessibilityAddTraits(.isHeader)
            } else if !redesign {
                Label(language.text("Now", "现在"), systemImage: "sparkle")
                    .font(.caption.weight(.semibold)).foregroundStyle(LioTheme.vermilion).accessibilityAddTraits(.isHeader)
            }
            if list.phase == .arrivalDay, tools.hotelStore != nil {
                let resolution = hotelResolution(for: list)
                LioArrivalHotelCard(
                    language: language,
                    hotel: resolution.confirmedHotel.map(LioArrivalHotel.init(myHotel:)),
                    lastSavedHotel: resolution.lastSavedHotel,
                    mismatchReason: resolution.mismatchReason,
                    confirmLastSaved: resolution.canConfirmInPlace ? {
                        if let saved = resolution.lastSavedHotel {
                            confirmHotelForCurrentStay(saved, list: list)
                        }
                    } : nil,
                    showDriver: { sheet = .arrivalDriver },
                    chooseHotel: { path.append(.hotel) }
                )
            }
            switch now {
            case .prepare(let done, let total, let next):
                nowText(language.text("\(done) of \(total) ready", "准备进度 \(done)/\(total)"),
                        next.map { language.text("Next: \(LioTripHomeCopy.title($0, language))", "下一件：\(LioTripHomeCopy.title($0, language))") })
                progress(done, total)
                if let next, next.hasGo { primary(LioTripHomeCopy.go(language), "lio.trip-home.now.go") { open(next) } }
            case .ready:
                nowText(language.text("All set before you fly", "出发前的事都办好了"),
                        LioTripHomeCopy.phase(list.phase, language))
                if list.plan != nil { secondary(LioNaming.seePlan.text(language), "lio.trip-home.now.plan") { path.append(.schedule) } }
            case .landing(let done, let total):
                nowText(language.text("Arrival checklist: \(done) of \(total)", "落地清单 \(done)/\(total)"),
                        language.text("Passport control, data and the ride to your hotel, step by step.", "过关、上网、去酒店，一步步来。"))
                progress(done, total)
                primary(LioNaming.openArrival.text(language), "lio.trip-home.now.arrival") { path.append(.arrival) }
            case .landingTasks(let done, let total, let next):
                nowText(language.text("Today: \(done) of \(total) done", "今天要办 \(done)/\(total)"),
                        next.map { language.text("Next: \(LioTripHomeCopy.title($0, language))", "下一件：\(LioTripHomeCopy.title($0, language))") })
                progress(done, total)
                if let next, next.hasGo { primary(LioTripHomeCopy.go(language), "lio.trip-home.now.go") { open(next) } }
            case .today(let day, let next, let remaining):
                if redesign, let next {
                    LioTripNextStopCard(next: next, list: list, day: day, now: nowDate, timeZone: timeZone,
                                       showCards: tools.showCards, language: language) { path.append(.schedule) }
                } else {
                    todayCard(day: day, next: next, remaining: remaining, list: list)
                }
            case .backToHotel(let saved):
                backToHotelCard(saved: saved, list: list)
            case .ended(let days):
                nowText(language.text("Your trip has ended", "这趟旅行结束了"),
                        days.map { language.text("\($0) days in China. Start a new trip when you plan the next one.", "在中国的 \($0) 天结束了。下次出发前再开始新的旅行。") })
                let endedRecords = visibleEndedJourneys()
                if !endedRecords.isEmpty {
                    secondary(
                        LioTripEndCopy.pastTripsListEntry(count: endedRecords.count, language),
                        "lio.trip-home.now.past-history"
                    ) {
                        showsEndedJourneyList = true
                    }
                }
                if LioRedesignFlags.current[.recap] {
                    LioTripRecapEntry(language: language, checklist: list, timeZone: timeZone, ticks: model.ticks)
                    secondary(language.text("Start a new trip", "开始新的旅行"), "lio.trip-home.now.new-trip") { confirmsEnd = true }
                } else {
                    primary(language.text("Start a new trip", "开始新的旅行"), "lio.trip-home.now.new-trip") { confirmsEnd = true }
                }
            }
        }
        .padding(LioTheme.Spacing.md)
        .frame(maxWidth: .infinity, alignment: .leading)
        .lioElevatedCard(cornerRadius: LioTheme.Radius.card)
        .accessibilityElement(children: .contain)
        .accessibilityIdentifier("lio.trip-home.now")
        .id("lio.trip-home.now")
    }

    @ViewBuilder private func todayCard(day: Int, next: LioTripStopRef?, remaining: Int, list: LioTripChecklist) -> some View {
        let todayStops = list.schedule.first { $0.isToday }?.stops ?? []
        if let next {
            nowText([next.time, next.name(language)].compactMap { $0 }.joined(separator: " "),
                    language.text("Today · Day \(day) · \(remaining) more \(remaining == 1 ? "place" : "places")",
                                  "今天 · 第 \(day) 天 · 还有 \(remaining) 个地点"))
            primary(language.text("See today", "查看今天"), "lio.trip-home.now.today") { path.append(.schedule) }
        } else if todayStops.isEmpty {
            nowText(language.text("Nothing planned for today", "今天还没有安排"),
                    language.text("Today · Day \(day)", "今天 · 第 \(day) 天"))
            primary(language.text("Ask Lio about today", "和 Lio 聊聊今天去哪"), "lio.trip-home.now.chat") { openChat() }
        } else {
            nowText(language.text("That’s everything for today", "今天的安排都走完了"),
                    language.text("Today · Day \(day)", "今天 · 第 \(day) 天"))
            secondary(language.text("See today", "查看今天"), "lio.trip-home.now.today") { path.append(.schedule) }
        }
    }

    @ViewBuilder private func backToHotelCard(saved: Bool, list: LioTripChecklist) -> some View {
        let resolution = hotelResolution(for: list)
        switch resolution {
        case .confirmed(let confirmedHotel) where saved:
            nowText(language.text("Back to your hotel", "回酒店"),
                    language.text("\(confirmedHotel.place.nameEN) · \(confirmedHotel.place.nameZH)", confirmedHotel.place.nameZH))
            if taxiEntry != nil {
                primary(language.ride("Ride back", "打车回酒店"), "lio.trip-home.now.taxi") { sheet = .taxi }
            }
            secondary(language.text("Show the driver", "给司机看"), "lio.trip-home.now.driver") { sheet = .driver }
        case .lastSavedNeedsConfirmation(let lastSaved, let reason):
            VStack(alignment: .leading, spacing: LioTheme.Spacing.xs) {
                Text(LioStayHotelSafetyCopy.lastSavedBadge(language))
                    .font(.caption.weight(.semibold))
                    .foregroundStyle(LioTheme.vermilion)
                    .padding(.horizontal, LioTheme.Spacing.xs)
                    .padding(.vertical, 3)
                    .background(LioTheme.surfaceSunken, in: Capsule())
                    .accessibilityIdentifier("lio.trip-home.now.hotel.last-saved.badge")
                nowText(
                    language.text("Back to your hotel", "回酒店"),
                    LioStayHotelSafetyCopy.mismatchNotice(
                        reason: reason,
                        hotelName: lastSaved.place.name(in: language),
                        language: language
                    )
                )
            }
            primary(LioStayHotelSafetyCopy.chooseHotelAction(language), "lio.trip-home.now.set-hotel") {
                path.append(.hotel)
            }
            if resolution.canConfirmInPlace {
                secondary(LioStayHotelSafetyCopy.confirmForThisStayAction(language), "lio.trip-home.now.confirm-hotel") {
                    confirmHotelForCurrentStay(lastSaved, list: list)
                }
            }
        default:
            nowText(language.text("Back to your hotel", "回酒店"),
                    language.text("Set your hotel once, then get back with one tap.", "设好住的酒店，以后一键回去。"))
            primary(language.text("Set my hotel", "设置我的酒店"), "lio.trip-home.now.set-hotel") { path.append(.hotel) }
        }
    }

    private func nowText(_ title: String, _ detail: String?) -> some View {
        VStack(alignment: .leading, spacing: LioTheme.Spacing.xxs) {
            Text(title)
                .lioTripNowTypeface(LioTripHomeTypeRoles.nowTitle(title), legacy: LioTheme.display(.title2).weight(.semibold))
                .foregroundStyle(LioTheme.ink)
                .fixedSize(horizontal: false, vertical: true)
            if let detail {
                Text(detail).lioTripNowTypeface(.secondary, legacy: .subheadline).foregroundStyle(LioTheme.inkSecondary)
                    .fixedSize(horizontal: false, vertical: true)
            }
        }
        .accessibilityElement(children: .combine)
    }

    private func progress(_ done: Int, _ total: Int) -> some View {
        ProgressView(value: Double(done), total: Double(max(total, 1)))
            .tint(LioTheme.jade)
            .accessibilityLabel(language.text("Progress", "进度"))
            .accessibilityValue(language.text("\(done) of \(total)", "\(done)/\(total)"))
    }

    private func primary(_ title: String, _ identifier: String, _ action: @escaping () -> Void) -> some View {
        Button(action: action) { Text(title).multilineTextAlignment(.center) }
            .buttonStyle(LioPrimaryButtonStyle())
            .accessibilityIdentifier(identifier)
    }

    private func secondary(_ title: String, _ identifier: String, _ action: @escaping () -> Void) -> some View {
        Button(action: action) { Text(title).multilineTextAlignment(.center) }
            .buttonStyle(LioSecondaryButtonStyle())
            .accessibilityIdentifier(identifier)
    }

    // MARK: - Tasks

    @ViewBuilder private func taskGroup(_ stage: LioTripStage, _ list: LioTripChecklist) -> some View {
        let tasks = list.tasks(in: stage)
        if !tasks.isEmpty {
            let open = tasks.filter { !$0.isDone }
            let done = tasks.filter(\.isDone)
            VStack(alignment: .leading, spacing: LioTheme.Spacing.sm) {
                // #1979: the steps of going to China are one ordered list with ticks, with no heading and no count.
                if stage != .beforeTrip {
                    HStack(alignment: .firstTextBaseline) {
                        Text(LioTripHomeCopy.stage(stage, language))
                            .font(LioTheme.display(.title3).weight(.semibold))
                            .foregroundStyle(LioTheme.ink)
                            .accessibilityAddTraits(.isHeader)
                        Spacer(minLength: LioTheme.Spacing.xs)
                        Text(LioNaming.todoCount(open.count, language))
                            .font(.footnote).foregroundStyle(LioTheme.inkSecondary)
                    }
                }
                if stage == .beforeTrip {
                    ForEach(tasks) { task in taskRow(task) }
                } else {
                    ForEach(open) { task in taskRow(task) }
                }
                if stage != .beforeTrip, !done.isEmpty {
                    if shownDone.contains(stage) {
                        ForEach(done) { task in taskRow(task) }
                        foldButton(language.text("Hide done", "收起已完成"), "lio.trip-home.done.\(stage.rawValue)") {
                            shownDone.remove(stage)
                        }
                    } else {
                        foldButton(LioTripHomeCopy.doneCount(done.count, language), "lio.trip-home.done.\(stage.rawValue)") {
                            shownDone.insert(stage)
                        }
                    }
                }
            }
            .accessibilityIdentifier("lio.trip-home.stage.\(stage.rawValue)")
        }
    }

    /// Stages already behind the traveller, as one line at the end (JT 2026-11-25); it opens to their groups.
    @ViewBuilder private func pastStages(_ list: LioTripChecklist) -> some View {
        let tasks = list.pastTasks
        if !tasks.isEmpty {
            let open = tasks.filter { !$0.isDone }.count
            VStack(alignment: .leading, spacing: LioTheme.Spacing.sm) {
                Button { showsPast.toggle() } label: {
                    HStack(alignment: .firstTextBaseline, spacing: LioTheme.Spacing.xs) {
                        VStack(alignment: .leading, spacing: LioTheme.Spacing.xxs) {
                            Text(language.text("Earlier stages", "之前的阶段"))
                                .font(.headline).foregroundStyle(LioTheme.ink)
                            Text(LioTripHomeCopy.pastSummary(open: open, done: tasks.count - open, language))
                                .font(.footnote).foregroundStyle(LioTheme.inkSecondary)
                        }
                        Spacer(minLength: LioTheme.Spacing.xs)
                        Image(systemName: showsPast ? "chevron.up" : "chevron.down")
                            .font(.footnote.weight(.semibold))
                            .foregroundStyle(LioTheme.inkSecondary)
                            .accessibilityHidden(true)
                    }
                    .padding(LioTheme.Spacing.sm)
                    .frame(maxWidth: .infinity, minHeight: 44, alignment: .leading)
                    .lioCard(RoundedRectangle(cornerRadius: LioTheme.Radius.card))
                    .contentShape(RoundedRectangle(cornerRadius: LioTheme.Radius.card))
                }
                .buttonStyle(.plain)
                .accessibilityElement(children: .combine)
                .accessibilityValue(showsPast ? language.text("Expanded", "已展开") : language.text("Collapsed", "已收起"))
                .accessibilityIdentifier("lio.trip-home.past")
                if showsPast {
                    ForEach(LioTripStage.allCases.filter { $0 < list.phase.stage }, id: \.self) { stage in
                        taskGroup(stage, list)
                    }
                }
            }
        }
    }

    private func foldButton(_ title: String, _ identifier: String, _ action: @escaping () -> Void) -> some View {
        Button(action: action) {
            Label(title, systemImage: "chevron.down")
                .font(.subheadline.weight(.semibold))
                .foregroundStyle(LioTheme.inkSecondary)
                .frame(minHeight: 44, alignment: .leading)
        }
        .buttonStyle(.plain)
        .accessibilityIdentifier(identifier)
    }

    private func taskRow(_ task: LioTripTask) -> some View {
        let layout = typeSize.isAccessibilitySize
            ? AnyLayout(VStackLayout(alignment: .leading, spacing: LioTheme.Spacing.xs))
            : AnyLayout(HStackLayout(alignment: .top, spacing: LioTheme.Spacing.sm))
        return VStack(alignment: .leading, spacing: LioTheme.Spacing.xs) {
            layout {
                HStack(alignment: .top, spacing: LioTheme.Spacing.sm) {
                    tickControl(task)
                    taskText(task)
                }
                if !typeSize.isAccessibilitySize { Spacer(minLength: 0) }
                if task.hasGo {
                    Button { open(task) } label: {
                        Text(task.isDone ? language.text("View", "查看") : LioTripHomeCopy.go(language))
                            .font(.subheadline.weight(.semibold))
                            .foregroundStyle(task.isDone ? LioTheme.inkSecondary : LioTheme.vermilion)
                            .padding(.horizontal, LioTheme.Spacing.sm)
                            .frame(minWidth: 44, minHeight: 44)
                            .background(LioTheme.surfaceSunken, in: Capsule())
                    }
                    .buttonStyle(.plain)
                    .accessibilityLabel((task.isDone ? language.text("View: ", "查看：") : language.text("Go: ", "去办："))
                                        + LioTripHomeCopy.title(task, language))
                    .accessibilityIdentifier("lio.trip-home.go.\(task.key)")
                }
            }
            stepWords(task)
        }
        .padding(LioTheme.Spacing.sm)
        .frame(maxWidth: .infinity, alignment: .leading)
        .lioCard(RoundedRectangle(cornerRadius: LioTheme.Radius.card))
        .accessibilityElement(children: .contain)
        .accessibilityIdentifier("lio.trip-home.task.\(task.key)")
    }

    @ViewBuilder private func tickControl(_ task: LioTripTask) -> some View {
        let symbol = task.isDone ? "checkmark.circle.fill" : (task.tick == .statusOnly ? "circle.dotted" : "circle")
        let image = Image(systemName: symbol)
            .font(.title2)
            .foregroundStyle(task.isDone ? LioTheme.jade : LioTheme.inkSecondary)
            .frame(width: 44, height: 44)
        switch task.tick {
        case .manual, .arrivalStep:
            Button { tick(task) } label: { image.contentShape(Rectangle()) }
                .buttonStyle(.plain)
                .accessibilityLabel(LioTripHomeCopy.title(task, language))
                .accessibilityValue(LioTripHomeCopy.status(task, language))
                .accessibilityHint(language.text("Double-tap to tick or untick.", "轻点两下勾选或取消。"))
                .accessibilityIdentifier("lio.trip-home.tick.\(task.key)")
        case .statusOnly:
            image
                .accessibilityElement()
                .accessibilityLabel(LioTripHomeCopy.title(task, language))
                .accessibilityValue(task.isDone ? LioTripHomeCopy.status(task, language)
                                    : language.text("Done once it is saved in the tool", "在工具里存好后自动完成"))
                .accessibilityIdentifier("lio.trip-home.tick.\(task.key)")
        }
    }

    /// The task's words, read as one element; a sourced business item adds its official links under them (#1765).
    private func taskText(_ task: LioTripTask) -> some View {
        VStack(alignment: .leading, spacing: LioTheme.Spacing.xxs) {
            taskWords(task)
            if case .business(let business) = task.kind, let source = business.source {
                businessSources(source, key: task.key)
            }
        }
    }

    private func taskWords(_ task: LioTripTask) -> some View {
        VStack(alignment: .leading, spacing: LioTheme.Spacing.xxs) {
            Text(LioTripHomeCopy.title(task, language))
                .font(.headline)
                .foregroundStyle(task.isDone ? LioTheme.inkSecondary : LioTheme.ink)
                .strikethrough(task.isDone, color: LioTheme.inkSecondary)
                .fixedSize(horizontal: false, vertical: true)
            let detail = LioTripHomeCopy.detail(task, language)
            if !detail.isEmpty {
                Text(detail)
                    .font(.footnote)
                    .foregroundStyle(LioTheme.inkSecondary)
                    .fixedSize(horizontal: false, vertical: true)
            }
            // U-5 (#2840): a place that takes bookings ahead says so in the status table's words.
            if let status = task.tripStatus {
                Label(LioStatusCopy.detail(status, language), systemImage: LioStatusCopy.symbol(status))
                    .font(.footnote)
                    .foregroundStyle(LioTheme.inkSecondary)
                    .fixedSize(horizontal: false, vertical: true)
                    .accessibilityIdentifier("lio.trip-home.status.\(task.key)")
            }
            if case .booking(let id, _, _, let reminderSet) = task.kind {
                if reminderSet {
                    Label(LioTripHomeCopy.reminderSet(language), systemImage: "bell.fill")
                        .font(.footnote.weight(.semibold))
                        .foregroundStyle(LioTheme.jade)
                }
                if let source = LioTripHomeCopy.bookingSource(id: id, language) {
                    Text(source).font(.caption).foregroundStyle(LioTheme.inkSecondary)
                        .fixedSize(horizontal: false, vertical: true)
                    if !task.isDone,
                       let line = LioTripSourceReview.line(bookingID: id, now: fixedNow ?? .now, language) {
                        sourceReview(line, key: task.key)
                    }
                }
            }
        }
        .accessibilityElement(children: .combine)
    }

    /// The source card's past-review words under a sourced row (#2838).
    private func sourceReview(_ line: String, key: String) -> some View {
        Text(line).font(.caption.weight(.semibold)).foregroundStyle(LioTheme.vermilion)
            .fixedSize(horizontal: false, vertical: true)
            .accessibilityIdentifier("lio.trip-home.source-review.\(key)")
    }

    /// A sourced business item's check day and its official pages (#1765), each opened in the browser.
    private func businessSources(_ source: LioTripBusinessTask.Source, key: String) -> some View {
        VStack(alignment: .leading, spacing: 0) {
            Text(LioTripHomeCopy.businessSource(source, language))
                .font(.caption).foregroundStyle(LioTheme.inkSecondary)
                .fixedSize(horizontal: false, vertical: true)
            ForEach(Array(source.urls.enumerated()), id: \.offset) { index, url in
                Link(destination: url) {
                    Label(url.host ?? url.absoluteString, systemImage: "arrow.up.right.square")
                        .font(.caption)
                        .frame(minHeight: 44, alignment: .leading)
                        .contentShape(Rectangle())
                }
                .lioExternalLink()
                .accessibilityIdentifier("lio.trip-home.source.\(key).\(index)")
            }
        }
    }

    // MARK: - The words under a step (#1979, G4)

    /// "Details" under a step's row opens G4's items for it, today's ones only (`LioTodoContent.visibleItems`), then
    /// the sentences the traveller can send to Lio. The row itself, its tick and its "Go" are unchanged.
    @ViewBuilder private func stepWords(_ task: LioTripTask) -> some View {
        if let step = todoContent?.step(forTaskKey: task.key) {
            let context = todoContext
            let items = LioTodoContent.visibleItems(in: step, context)
            let chips = askLio == nil ? [] : step.chips
            if !items.isEmpty || !chips.isEmpty {
                let open = expandedSteps.contains(task.key)
                Button {
                    if open { expandedSteps.remove(task.key) } else { expandedSteps.insert(task.key) }
                } label: {
                    Label(open ? language.text("Hide details", "收起详情") : language.text("Details", "详情"),
                          systemImage: open ? "chevron.up" : "chevron.down")
                        .font(.subheadline.weight(.semibold))
                        .foregroundStyle(LioTheme.inkSecondary)
                        .frame(maxWidth: .infinity, minHeight: 44, alignment: .leading)
                        .contentShape(Rectangle())
                }
                .buttonStyle(.plain)
                .accessibilityLabel(language.text("Details: ", "详情：") + LioTripHomeCopy.title(task, language))
                .accessibilityValue(open ? language.text("Expanded", "已展开") : language.text("Collapsed", "已收起"))
                .accessibilityIdentifier("lio.trip-home.steps.toggle.\(task.key)")
                if open {
                    VStack(alignment: .leading, spacing: LioTheme.Spacing.sm) {
                        if let line = LioTodoContent.stateLine(in: step, done: task.isDone, context) {
                            Text(line.text(language))
                                .font(.footnote).foregroundStyle(LioTheme.inkSecondary)
                                .fixedSize(horizontal: false, vertical: true)
                        }
                        if let note = LioTodoContent.note(in: step, context) {
                            Text(note.text(language))
                                .font(.footnote).foregroundStyle(LioTheme.inkSecondary)
                                .fixedSize(horizontal: false, vertical: true)
                        }
                        ForEach(items) { item in stepItem(item) }
                        if !chips.isEmpty { stepChips(chips, key: task.key) }
                    }
                    .accessibilityIdentifier("lio.trip-home.steps.content.\(task.key)")
                }
            }
        }
    }

    /// What the filter reads about this traveller and the day. The clock is the page's own, so a pinned preview
    /// and the real phone agree with the rest of the page. No arrival hub is confirmed anywhere yet, so the hub
    /// buttons stay out.
    private var todoContext: LioTodoContext {
        LioTodoContext(now: fixedNow ?? .now, cityID: model.profile?.cityID)
    }

    /// One of the question sentences of a step, in the page's language, or nil to keep the page's own wording.
    private func todoPrompt(_ name: String, step number: Int) -> String? {
        guard let steps = todoContent?.steps, steps.indices.contains(number - 1) else { return nil }
        return LioTodoContent.prompt(name, in: steps[number - 1], todoContext)?.text(language)
    }

    private func stepItem(_ item: LioTodoContent.VisibleItem) -> some View {
        VStack(alignment: .leading, spacing: LioTheme.Spacing.xxs) {
            Rectangle().fill(LioTheme.hairline).frame(height: 1).accessibilityHidden(true)
            VStack(alignment: .leading, spacing: LioTheme.Spacing.xxs) {
                Text(item.title.text(language))
                    .font(.subheadline.weight(.semibold)).foregroundStyle(LioTheme.ink)
                Text(item.body.text(language))
                    .font(.footnote).foregroundStyle(LioTheme.inkSecondary)
                if let tip = item.tip {
                    Text(tip.text(language))
                        .font(.footnote).foregroundStyle(LioTheme.inkSecondary)
                }
            }
            .fixedSize(horizontal: false, vertical: true)
            .frame(maxWidth: .infinity, alignment: .leading)
            .padding(.top, LioTheme.Spacing.xs)
            .accessibilityElement(children: .combine)
            if let button = item.button {
                Link(destination: button.destination) {
                    Label(button.text.text(language), systemImage: "arrow.up.right.square")
                        .font(.subheadline.weight(.semibold))
                        .multilineTextAlignment(.leading)
                        .fixedSize(horizontal: false, vertical: true)
                        .frame(minHeight: 44, alignment: .leading)
                        .contentShape(Rectangle())
                }
                .lioExternalLink()
                .accessibilityIdentifier("lio.trip-home.steps.button.\(item.id)")
            }
        }
        .accessibilityElement(children: .contain)
        .accessibilityIdentifier("lio.trip-home.steps.item.\(item.id)")
    }

    private func stepChips(_ chips: [LioTodoContent.Chip], key: String) -> some View {
        LioChipFlow(spacing: LioTheme.Spacing.xs) {
            ForEach(Array(chips.enumerated()), id: \.offset) { index, chip in
                let sentence = chip.text.text(language)
                Button { askLio?(sentence) } label: {
                    Text(sentence)
                        .font(.subheadline).foregroundStyle(LioTheme.ink)
                        .multilineTextAlignment(.leading)
                        .fixedSize(horizontal: false, vertical: true)
                        .padding(.horizontal, LioTheme.Spacing.sm)
                        .frame(minHeight: 44)
                        .background(LioTheme.surfaceSunken, in: RoundedRectangle(cornerRadius: LioTheme.Radius.small))
                }
                .buttonStyle(.plain)
                .accessibilityIdentifier("lio.trip-home.steps.chip.\(key).\(index)")
            }
        }
    }

    // MARK: - Tools for this trip

    private struct Shortcut: Identifiable {
        let id: String
        let symbol: String
        let title: String
        let page: Page
    }

    private var shortcutItems: [Shortcut] {
        // Phase 1 cleanup: drop duplicate `Edit trip` (`canvas`) and standalone `Back to Hotel` (`hotel`).
        LioTripHomeShortcuts.visibleIDs(hasArrival: tools.arrival != nil, hasRoadbooks: tools.roadbooks).map { id in
            switch id {
            case "arrival":
                Shortcut(id: "arrival", symbol: "airplane.arrival", title: LioNaming.arrivalDay.text(language), page: .arrival)
            default:
                Shortcut(id: "roadbook", symbol: "book.closed", title: language.text("Offline & export", "离线与导出"), page: .roadbook)
            }
        }
    }

    @ViewBuilder private var shortcuts: some View {
        let items = shortcutItems
        if !items.isEmpty {
            VStack(alignment: .leading, spacing: LioTheme.Spacing.sm) {
                Text(language.text("For this trip", "这趟旅行用得上"))
                    .font(LioTheme.display(.title3).weight(.semibold))
                    .foregroundStyle(LioTheme.ink)
                    .accessibilityAddTraits(.isHeader)
                LazyVGrid(columns: Array(repeating: GridItem(.flexible(), spacing: LioTheme.Spacing.sm, alignment: .top),
                                         count: typeSize.isAccessibilitySize ? 1 : 2), spacing: LioTheme.Spacing.sm) {
                    ForEach(items) { item in
                        Button { path.append(item.page) } label: {
                            HStack(spacing: LioTheme.Spacing.sm) {
                                if LioRedesignFlags.current[.tripHome] {
                                    // #2693: the same badge language as "Useful right now".
                                    LioTripShortcutBadge(id: item.id, symbol: item.symbol)
                                } else {
                                    Image(systemName: item.symbol)
                                        .font(.body.weight(.semibold))
                                        .foregroundStyle(LioTheme.vermilion)
                                        .frame(width: 32, height: 32)
                                        .background(LioTheme.surfaceSunken, in: RoundedRectangle(cornerRadius: LioTheme.Radius.small))
                                        .accessibilityHidden(true)
                                }
                                Text(item.title).font(.headline).foregroundStyle(LioTheme.ink)
                                    .multilineTextAlignment(.leading)
                                    .fixedSize(horizontal: false, vertical: true)
                                Spacer(minLength: 0)
                            }
                            .padding(LioTheme.Spacing.sm)
                            .frame(maxWidth: .infinity, minHeight: 56, alignment: .leading)
                            .lioCard(RoundedRectangle(cornerRadius: LioTheme.Radius.card))
                            .contentShape(RoundedRectangle(cornerRadius: LioTheme.Radius.card))
                        }
                        .buttonStyle(.plain)
                        .accessibilityIdentifier("lio.trip-home.tool.\(item.id)")
                    }
                }
            }
        }
    }

    // MARK: - Navigation, sheets

    @ViewBuilder private func destination(_ page: Page) -> some View {
        let now = fixedNow ?? .now
        switch page {
        case .task(let key):
            let activeList = checklist(at: now)
            if let task = activeList.tasks.first(where: { $0.key == key }) {
                LioTripTaskPage(
                    task: task,
                    language: language,
                    profile: model.profile,
                    tools: tools,
                    now: now,
                    hotelContext: hotelContext(for: activeList)
                )
            } else {
                ContentUnavailableView(language.text("This is no longer on your list", "这件事已经不在清单上了"),
                                       systemImage: "checklist")
            }
        case .schedule where canvasEnabled:
            canvasScreen(checklist(at: now).plan)
        case .canvas:
            canvasScreen(checklist(at: now).plan)
        case .schedule:
            if let plan = checklist(at: now).plan {
                LioItineraryTimelineView(itinerary: plan.itinerary, language: language, startDate: plan.startDate)
            }
        case .arrival:
            if let arrival = tools.arrival {
                arrival.checklistPage(model.profile)
                    .environment(\.lioStayHotelContext, hotelContext(for: checklist(at: now)))
            }
        case .hotel:
            LioReturnHotelView(
                language: language,
                store: tools.hotelStore,
                detailsStore: tools.detailsStore,
                taxiEntry: taxiEntry,
                bindingContext: hotelContext(for: checklist(at: now))
            )
        case .templateCanvas(let tripID):
            if let plan = (savedPlans?.plans ?? plans).first(where: { $0.tripID == tripID }) {
                canvasScreen(plan)
            } else {
                ContentUnavailableView(language.text("This is no longer on your list", "这件事已经不在清单上了"),
                                       systemImage: "calendar")
            }
        case .roadbook:
            LioRoadbookLibraryView(language: language, store: tools.roadbookStore,
                                   candidates: plans.map { plan in
                                       LioRoadbook(savedPlan: plan, canvas: try? canvasStore?.canvas(for: plan.tripID))
                                   },
                                   savedPlans: savedPlans, canvasStore: canvasStore,
                                   canvasUse: templateCanvasUse, fromOfflineAndExport: true)
        }
    }

    /// #1997: with the canvas switch on, a popular route used as my trip becomes a canvas and opens in place of this
    /// Roadbook page. Off, nil: the Roadbook pages behave as before.
    private var templateCanvasUse: LioTemplateCanvasUse? {
        guard canvasEnabled, let canvasStore else { return nil }
        return LioTemplateCanvasUse(store: canvasStore) { tripID in path = [.templateCanvas(tripID)] }
    }

    /// #1995: the trip canvas of this trip's plan (or its own, with no plan), from the timeline's own entries. Its "Map"
    /// page is the trip map (#1996): MapKit as a background only, the day colours and numbers from the canvas.
    private func canvasScreen(_ plan: LioPlanSummary?) -> some View {
        LioTripCanvasScreen(language: language, plan: plan, store: canvasStore, openChat: openChat, map: canvasMap)
            .environment(\.lioSavedPlans, savedPlans)
    }

    /// The map layer is MapKit, which only the iOS build has; the host (macOS) test build keeps the placeholder.
    private var canvasMap: ((LioTripCanvas) -> AnyView)? {
        #if os(iOS)
        return { [language] canvas in AnyView(LioTripCanvasMapView(canvas: canvas, language: language)) }
        #else
        return nil
        #endif
    }

    @ViewBuilder private func sheetContent(_ sheet: Sheet) -> some View {
        switch sheet {
        case .edit:
            if let profile = model.profile {
                LioTripHomeStartSheet(language: language, initial: profile, nationality: nationality,
                                      offersBusiness: tools.business != nil) { profile in
                    model.update { $0 = profile }
                }
            }
        case .passport:
            NavigationStack {
                LioTripNationalityPicker(language: language, selection: nationality,
                                         question: language.text("Which passport do you travel on?", "用哪国护照？"))
                    .toolbar {
                        ToolbarItem(placement: .cancellationAction) {
                            Button(language.text("Cancel", "取消")) { self.sheet = nil }
                        }
                    }
            }
        case .arrival:
            LioTripArrivalAsk(language: language, profile: model.profile,
                              dayQuestion: todoPrompt("date", step: 2),
                              numberQuestion: todoPrompt("flight_or_train", step: 2)) { day, number in
                model.updateOrStart { profile in
                    profile.arrival = day
                    profile.arrivalNumber = number
                }
            }
        case .stay:
            LioTripStayAsk(language: language, stars: model.profile?.stayStars) { stars in
                model.updateOrStart { $0.stayStars = stars }
                after = .hotelSearch
            }
        case .taxi:
            if let taxiEntry,
               let confirmedHotel = hotelResolution(for: checklist(at: fixedNow ?? .now)).confirmedHotel {
                NavigationStack {
                    LioTaxiView(language: language, service: taxiEntry.service, tripPlaces: taxiEntry.tripPlaces,
                                recentStore: taxiEntry.recentStore, destination: confirmedHotel.place)
                }
            } else {
                LioReturnHotelView(
                    language: language,
                    store: tools.hotelStore,
                    detailsStore: tools.detailsStore,
                    taxiEntry: taxiEntry,
                    bindingContext: hotelContext(for: checklist(at: fixedNow ?? .now))
                )
            }
        case .arrivalDriver:
            if let confirmedHotel = hotelResolution(for: checklist(at: fixedNow ?? .now)).confirmedHotel,
               let arrivalHotel = Optional(LioArrivalHotel(myHotel: confirmedHotel)),
               let address = arrivalHotel.shortcutAddress,
               let safe = LioTripPublicShowCardSanitizer.makePublicShowCard(
                   id: "arrival-driver",
                   requestZH: arrivalHotel.driverRequestZH,
                   placeNameZH: arrivalHotel.nameZH,
                   placeNameEN: arrivalHotel.nameEN,
                   addressZH: address
               ) {
                LioDriverSign(language: language, nameZH: safe.placeNameZH, nameEN: safe.placeNameEN,
                              addressZH: safe.addressZH, requestZH: safe.requestZH,
                              identifierPrefix: "lio.trip-home.driver")
            } else {
                LioTripSafeShowCardFallbackSheet(language: language)
            }
        case .driver:
            if let confirmedHotel = hotelResolution(for: checklist(at: fixedNow ?? .now)).confirmedHotel,
               let safe = LioTripPublicShowCardSanitizer.makePublicShowCard(
                   id: "stay-driver",
                   requestZH: LioStayHotel.driverRequestZH,
                   placeNameZH: confirmedHotel.place.nameZH,
                   placeNameEN: confirmedHotel.place.nameEN,
                   addressZH: confirmedHotel.place.addressZH
               ) {
                LioDriverSign(language: language, nameZH: safe.placeNameZH, nameEN: safe.placeNameEN,
                              addressZH: safe.addressZH, requestZH: safe.requestZH,
                              identifierPrefix: "lio.trip-home.driver")
            } else {
                LioTripSafeShowCardFallbackSheet(language: language)
            }
        }
    }
}
#endif
