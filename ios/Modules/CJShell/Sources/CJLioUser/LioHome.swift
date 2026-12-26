import Foundation

/// One selection feeds the trip home, canvas, roadbooks and Tools. The account lease
/// outlives a chat selection, but a captured page must never follow a later selection.
@MainActor
struct LioSelectedTripRead {
    struct Key: Equatable {
        let session: UUID
        let store: UUID
        let generation: UUID
        let conversationID: String
    }

    let key: Key?
    let scope: LioTaxiTripPlaces.SelectedScope
    private let server: LioServerTripPlans
    private let session: LioSessionAvailability
    private let places: LioChatTripPlaces
    private let reader: LioChatTripPlaces.Selection
    private let accountCurrent: @MainActor () -> Bool
    private let selected: @MainActor @Sendable () -> Bool

    init?(server: LioServerTripPlans, places: LioChatTripPlaces?, session: LioSessionAvailability?,
          store: LioSavedPlans?, saved: LioSavedPlansModel, conversation: LioConversation,
          boundRuntime: UUID?, restoring: Bool, journey: Bool, serverEnabled: Bool,
          isCurrent: @escaping @MainActor () -> Bool) {
        guard !journey, serverEnabled, let places, places.enabled, let reader = places.selection,
              let session, let store else { return nil }
        self.server = server
        self.session = session
        self.places = places
        self.reader = reader
        let revision = session.revision, generation = conversation.tripSelection
        let account: @MainActor () -> Bool = {
            session.available && isCurrent() && reader.isCurrent() && store.current
        }
        accountCurrent = account
        let cid = conversation.conversationID
        let ready = !restoring && boundRuntime == revision && saved.storeID == store.id
        let matches: @MainActor @Sendable () -> Bool = { [weak conversation, weak saved] in
            guard ready, let conversation, let saved, saved.available, !saved.unreadable else { return false }
            return conversation.tripSelection == generation && !conversation.sessionSuspended
                && conversation.conversationID == cid && !conversation.timelineUnavailable
        }
        selected = matches
        if let cid, matches(), account() {
            key = Key(session: revision, store: store.id, generation: generation, conversationID: cid)
        } else {
            key = nil
        }
        scope = .init(generation: generation, session: revision, storeID: store.id) { [weak saved, weak conversation, weak server] model in
            guard account(), let saved, saved === model, let conversation, let server else { return nil }
            guard conversation.tripSelection == generation else { return nil }
            // A trusted CID can arrive one render before the root task binds the model.
            guard matches(), let cid, server.isBound(to: revision) else {
                return saved.plans.filter { $0.source == .template }
            }
            return server.displayPlans(local: saved.plans, recent: conversation.itineraries.map(\.id),
                                       session: revision, conversationID: cid, generation: generation)
        }
    }

    func refresh() async {
        guard let key, selected(), accountCurrent() else { return }
        await server.refreshSelected(session: session, conversationID: key.conversationID, places: places,
                                     isCurrent: accountCurrent, generation: key.generation,
                                     whileSelected: selected, history: reader.history)
    }
}

/// Shared phrase-save action wiring for `save_phrase_hint` cards.
/// Saves strictly to the account's on-device `LioMyCardsStore` (never long-term memory),
/// stays disabled while `G2CMyCardsEnabled` is off, re-checks session validity before and during writes,
/// and refuses to overwrite corrupt, unreadable, or newer-version archives.
@MainActor enum LioMyCardsPhraseSaver {
    static func action(
        featureEnabled: Bool,
        messageDirectory: URL?,
        hostHandler: LioSavePhraseAction?,
        isSessionValid: @escaping @MainActor () -> Bool
    ) -> LioSavePhraseAction? {
        if let hostHandler {
            return LioSavePhraseAction.guarded(isSessionValid: isSessionValid, handler: hostHandler)
        }
        guard featureEnabled, let messageDirectory else { return nil }
        let store = LioMyCardsStore(
            directory: LioMyCardsStore.storageDirectory(inMessageDirectory: messageDirectory),
            isCurrent: isSessionValid
        )
        return LioSavePhraseAction.guarded(isSessionValid: isSessionValid, handler: LioSavePhraseAction { request in
            guard isSessionValid() else { return false }
            // Refuse to overwrite unreadable, corrupt, or higher-version archives.
            guard (try? store.load(requiresReadableArchive: true)) != nil else { return false }
            guard let card = LioMyPhraseCard(
                titleEN: request.phraseKind == .inquiry ? "Question to ask" : "Useful phrase",
                titleZH: request.phraseKind == .inquiry ? "询问短句" : "常用短句",
                chinese: request.zh,
                english: request.gloss
            ) else { return false }
            do {
                guard isSessionValid() else { return false }
                _ = try store.upsertPhrase(card)
                return true
            } catch {
                return false
            }
        })
    }
}

#if os(iOS)
import SwiftUI
import UIKit
import CJMessageHTTP
import CJRunClient
import CJTripClient

public struct LioHome<MenuContent: View>: View {
    private let language: LioLanguage
    private let isDemo: Bool
    private let showsTools: Bool
    private let toolsHistory: LioTranslationHistory?
    private let toolsDraftStorage: LocalSupportDraftStorage?
    private let toolsRelay: LioRelayTranslationClient?
    private let currencyRelay: LioCurrencyRelayClient?
    private let transportRelay: LioTransportRelayClient?
    private let taxiRelay: LioTaxiRelayClient?
    private let nearbyRelay: LioNearbyRelayClient?
    private let hotelRelay: LioHotelRelayClient?
    private let taxiRecentDirectory: URL?
    private let savedPlansStore: LioSavedPlans?
    private let roadbookDirectory: URL?
    private let roadbookRelay: LioRoadbookRelayClient?
    /// Built once: a new closure on every render would make SwiftUI treat the environment value as changed.
    private let menuService: LioMenuService?
    /// #1647: the trip home (behind `G2CTripHomeEnabled`) and the account's message folder its tools read.
    private let tripHomeStore: LioTripHomeStore?
    private let messageDirectory: URL?
    private let toolsSessionIsCurrent: @MainActor () -> Bool
    private let reconnect: (@MainActor () -> Void)?
    private let session: LioSessionAvailability?
    private let runtimeService: LioService
    private let runtimeTripHistory: LioTripHistoryClient?
    @State private var boundRuntime: UUID?
    @State private var warmRestoration = false
    private let menu: MenuContent
    private let chatLibrary: LioChatLibrary?
    private let tripLibrary: LioTripLibrary?
    private let memoryActions: LioMemoryActionsClient?
    /// #1999: carries the traveller's memory choice to the server. Nil where the host has no signed Lio client.
    private let memoryConsent: LioMemoryConsentClient?
    /// #2790: the account's separate consent to having its chats read to improve Lio (`G2CChatReviewConsentEnabled`).
    private let chatReviewClient: LioChatReviewConsentClient?
    @State private var chatReview: LioChatReviewConsent?
    /// Bumped to have the trip list read again.
    @State private var tripListRevision = 0
    /// #2297: the server's trips the trip home shows beside the phone's saved plans (`G2CTripHomeServerTripsEnabled`).
    @State private var serverTripPlans = LioServerTripPlans()
    /// #2644 P4-g2: the account's journey (`G2CJourneyEnabled`); `journeyClient` is nil while the build has it off or
    /// the host has no signed client. When present the journey replaces the server's trip listing as the trip home's
    /// source. The client is the host's current one (a resumed session brings a new one); the source follows it.
    private let journeyClient: LioJourneyClient?
    @State private var journeySource = LioJourneySource()
    /// A-8 (#2852): the server's reminder records (`/v1/trip-reminders`). nil while `G2CRemindersEnabled` is off: no
    /// refresh is mounted and nothing is asked.
    private let reminderClient: LioTripReminderClient?
    @State private var reminderBoard = LioReminderBoard()
    /// Audit P1-10 / P1-11: single account-scoped shared models eliminating 4+5 divergent caches across tabs.
    @State private var tripHomeModel: LioTripHomeModel
    @State private var returnHotelModel: LioReturnHotelModel
    /// #1999: whether this build asks before showing memory suggestions (`G2CMemoryConsentEnabled`); off means as before.
    private let memoryConsentOn = LioMemoryConsentFeature.enabledInBuild
    private let savedMemory: AnyView?
    private let recordedMap: (@MainActor (StructuredTripDocument) -> AnyView)?
    @State private var conversation: LioConversation
    @State private var defaultTripPlan: LioTripPlan?
    @State private var selectedChat: LioChatSession?
    @State private var blankRecovery: LioBlankRecovery?
    @State private var restoringChat: Bool
    @State private var restoreChatFailure: LioFailureDiagnosis?
    @State private var restoreChatRequest = 0
    @State private var showsProblemNotes = false
    @State private var showsEmergencySupport = false
    @State private var draft = ""
    @State private var contextChipStore = LioComposerContextChipStore()
    @Environment(\.lioSavePhraseToMyCards) private var hostSavePhrase
    @State private var focusesAskedDraft = false
    @State private var questionDrafts: [Data: LioQuestionDraft] = [:]
    @State private var profileEdit: ProfileEdit?
    /// #1453: the open day-by-day plan, plans saved on this device, and what the composer gets after the plan closes.
    @Environment(\.lioChatTripFlags) private var redesignTripFlags
    @State private var planSheet: LioPlanSummary?
    @State private var planZoomSource: Data?
    @State private var savedPlans: LioSavedPlansModel
    @State private var planFollowUp: String?
    @State private var settingsOpen = false
    @Environment(\.lioMePages) private var hostPages
    @State private var meProfile = LioMeProfileModel()
    @Environment(\.verticalSizeClass) private var verticalSize
    @State private var scrollFollowState = LioScrollFollowState()
    @State private var showsAttachments = false
    @State private var sendBounceCount = 0
    @Environment(\.lioHaptics) private var haptics
    @Environment(\.accessibilityReduceTransparency) private var reduceTransparency
    @State private var opening = Opening.beforeNext
    @Environment(\.lioChatHomeEnabled) private var redesignChatHome
    /// The selected tab and the Tools tab's open pages (#1724); the tab container shows them.
    @State private var router: LioRouter
    /// #1753: the AI line under finished answers (`G2CAIDisclosureEnabled`, off unless the build says YES).
    private let showsAIDisclosure = LioAIDisclosureFeature.enabledInBuild
    /// #1753: "Not helpful" under finished answers (`G2CAnswerFeedbackEnabled`, off unless the build says YES).
    /// Nil whenever the build hides it; the host handles one answer at a time.
    private let answerFeedback: (any LioAnswerFeedbackSending)?
    /// #1723 PR-2: reads a chat plan's places before saving it (`G2CChatTripPlacesEnabled`, off unless the build
    /// says YES). Nil whenever the build has it off: saving is then the summary save it always was.
    private let chatTripPlaces: LioChatTripPlaces?
    /// Each answer's feedback, by turn, so it survives scrolling and re-rendering.
    @State private var feedbackPhases: [Data: LioAnswerFeedbackPhase] = [:]
    /// The text first sent for each answer's step, so a retry repeats it exactly (also after the host is rebuilt).
    @State private var feedbackTexts: [Data: [LioAnswerFeedbackStep: String]] = [:]
    /// Lines the server confirmed, kept while this screen lives (the device's copy is removed once confirmed).
    @State private var feedbackLedger = LioFeedbackLedger()
    /// #1727: shown when a button's tool is not in this build.
    @State private var followupUnavailable = false
    private let answerLayoutOn = LioAnswerLayoutFeature.enabledInBuild
    /// #1991: places the server named in an answer are tappable words (`G2CAnswerRichEnabled`).
    private let answerRichOn = LioAnswerRichFeature.enabledInBuild
    @State private var feedbackDetails: FeedbackDetails?
    @State private var pendingFeedback: [LioPendingFeedback]? = []
    @State private var showsPendingFeedback = false
    @State private var recoveringFeedback = false
    @State private var feedbackRecoveryResult: LioAnswerFeedbackOutcome?

    private struct FeedbackRefresh: Equatable {
        let host: ObjectIdentifier?
        let revision: UUID?
        let active: Bool
        let busy: Bool
    }
    /// #1748: the account's in-app location choice, when the build asks for it (`G2CLocationConsentEnabled`).
    @State private var locationConsent: LioLocationConsent?
    /// #1747: the account's AI processing choice (Me → Privacy) and its memory choice. Signing in is the agreement to the
    /// terms and the privacy policy; no consent page stands in front of the app (JT 12-15).
    @State private var consent: LioConsent?
    /// Leaves for the sign-in page.
    private let leaveToSignIn: (@MainActor () -> Void)?
    private var tab: LioTab {
        get { router.tab }
        nonmutating set { router.tab = newValue }
    }
    @State private var tripPath: [LioTripRoute] = []
    /// With the trip home on, the Trips tab shows "All trips" (the trip list) instead of the home.
    @State private var showsAllTrips = false
    @Namespace private var tripZoomNamespace
    @State private var memoryBusy = false
    @State private var memoryPending = false
    @State private var memoryNotice: String?
    /// #2001: "My memory" opened from the line under an answer.
    @State private var showsMemoryNotePage = false
    @State private var activeMemory: LioMemoryWire.Tag?
    @State private var activeMemoryTurn: Data?
    @State private var memoryFeedback: [LioMemoryWire.Tag: LioMemoryFeedback] = [:]
    @State private var handledTags: Set<LioMemoryWire.Tag> = []
    @State private var refreshRequest = 0
    @State private var jumpRequest = 0
    @State private var sendCount = 0
    @State private var entering: Set<LioEntranceKey> = []
    @State private var completedBodies: Set<Data> = []
    @State private var seenMemoryTags: Set<LioMemoryWire.Tag> = []
    @State private var savedCelebrations = 0
    @State private var timing = LioTimingLog()
    @State private var motionPortraitController = LioMotionPortraitController()
    private struct Observation: Equatable {
        let active: Bool
        let request: Int
    }
    private struct Restoration: Equatable {
        let request: Int
        let revision: UUID?
        let available: Bool
    }
    private enum SessionRefreshFailure: Error { case changedConversation }
    private struct MemoryResume: Equatable {
        let active: Bool
        let session: UUID?
        let ready: Bool
    }
    /// What starts (or restarts) the server check and the write of the chat review choice (#2790).
    private struct ChatReviewWork: Equatable {
        let active: Bool
        let session: UUID?
        let ready: Bool
        let request: String?
    }
    /// What starts (or restarts) the write of the memory choice to the server (#1999).
    private struct MemoryConsentWrite: Equatable {
        let active: Bool
        let session: UUID?
        let ready: Bool
        let request: String?
    }
    private struct TripObservation: Equatable {
        let active: Bool
        let card: LioTripCard?
        let plan: ObjectIdentifier?
    }
    private enum Opening: Equatable { case beforeNext, before(Data), hidden }
    private struct FeedbackDetails: Identifiable {
        let id: Data
        let messageID: String
    }
    private struct ProfileEdit: Identifiable {
        let id = UUID()
        let owner: LioConversation
        let turnID: Data
        let entry: LioExplorationPresentation.ProfileEntry
    }
    @FocusState private var typing: Bool
    @Environment(\.scenePhase) private var scenePhase
    @Environment(\.accessibilityReduceMotion) private var reduceMotion
    @Environment(\.dynamicTypeSize) private var dynamicTypeSize
    @Environment(\.colorScheme) private var colorScheme

    public init(language: LioLanguage, service: LioService, isDemo: Bool, chatLibrary: LioChatLibrary? = nil,
                tripLibrary: LioTripLibrary? = nil,
                tripHistory: LioTripHistoryClient? = nil,
                memoryActions: LioMemoryActionsClient? = nil,
                memoryConsent: LioMemoryConsentClient? = nil,
                chatReviewConsent: LioChatReviewConsentClient? = nil,
                savedMemory: AnyView? = nil,
                recordedMap: (@MainActor (StructuredTripDocument) -> AnyView)? = nil,
                session: LioSessionAvailability? = nil,
                reconnect: (@MainActor () -> Void)? = nil, showsTools: Bool = false,
                toolsHistory: LioTranslationHistory? = nil, toolsRelay: LioRelayTranslationClient? = nil,
                currencyRelay: LioCurrencyRelayClient? = nil, taxiRelay: LioTaxiRelayClient? = nil,
                nearbyRelay: LioNearbyRelayClient? = nil,
                hotelRelay: LioHotelRelayClient? = nil,
                transportRelay: LioTransportRelayClient? = nil,
                taxiRecentDirectory: URL? = nil,
                savedPlans: LioSavedPlans? = nil,
                roadbookDirectory: URL? = nil,
                roadbookRelay: LioRoadbookRelayClient? = nil,
                menuRelay: LioMenuRelayClient? = nil,
                journeyClient: LioJourneyClient? = nil,
                reminderClient: LioTripReminderClient? = nil,
                tripHomeStore: LioTripHomeStore? = nil,
                messageDirectory: URL? = nil,
                toolsDraftStorage: LocalSupportDraftStorage? = nil,
                toolsSessionIsCurrent: @escaping @MainActor () -> Bool = { true },
                answerFeedback: (any LioAnswerFeedbackSending)? = nil,
                leaveToSignIn: (@MainActor () -> Void)? = nil,
                chatTripPlaces: LioChatTripPlaces? = nil,
                @ViewBuilder menu: () -> MenuContent) {
        self.language = language
        self.leaveToSignIn = leaveToSignIn
        self.isDemo = isDemo
        self.showsTools = showsTools
        self.toolsHistory = toolsHistory
        self.toolsDraftStorage = toolsDraftStorage
        self.toolsRelay = toolsRelay
        self.currencyRelay = currencyRelay
        self.taxiRelay = taxiRelay
        self.nearbyRelay = nearbyRelay
        self.hotelRelay = hotelRelay
        self.transportRelay = transportRelay
        self.taxiRecentDirectory = taxiRecentDirectory
        var plans = savedPlans
        #if DEBUG
        // Acceptance and previews keep saved plans in their own folder; a signed-in build uses the account's.
        if plans == nil, ProcessInfo.processInfo.arguments.contains("--lio-home-plan-acceptance") {
            // One folder per launch, so a run that stopped early never starts the next one as saved.
            plans = LioSavedPlans(directory: FileManager.default.temporaryDirectory
                .appendingPathComponent("LioSavedPlansPreview-\(ProcessInfo.processInfo.processIdentifier)", isDirectory: true),
                                  isCurrent: { true })
        }
        #endif
        savedPlansStore = plans
        self.roadbookDirectory = roadbookDirectory
        self.roadbookRelay = roadbookRelay
        self.menuService = LioMenuService.fromBuild(relay: menuRelay.map(LioMenuService.relay))
        self.tripHomeStore = tripHomeStore
        self.messageDirectory = messageDirectory
        self.journeyClient = journeyClient
        self.reminderClient = reminderClient
        _locationConsent = State(initialValue: LioLocationConsentFeature.enabledInBuild ? LioLocationConsent(
            store: messageDirectory.map {
                LioLocationConsentStore(directory: LioLocationConsentStore.storageDirectory(inMessageDirectory: $0),
                                        isCurrent: toolsSessionIsCurrent)
            }, isCurrent: toolsSessionIsCurrent) : nil)
        chatReviewClient = chatReviewConsent
        _chatReview = State(initialValue: LioChatReviewConsentFeature.enabledInBuild ? LioChatReviewConsent(
            store: messageDirectory.map {
                LioChatReviewConsentStore(directory: LioChatReviewConsentStore.storageDirectory(inMessageDirectory: $0))
            }, hasServer: chatReviewConsent != nil) : nil)
        _consent = State(initialValue: LioConsent.forSignedIn(
            store: messageDirectory.map { LioConsentStore(directory: LioConsentStore.storageDirectory(inMessageDirectory: $0)) }))
        let savedPlansModel = LioSavedPlansModel(store: plans)
        _savedPlans = State(initialValue: savedPlansModel)
        let sharedTripModel = LioTripHomeModel(store: tripHomeStore)
        _tripHomeModel = State(initialValue: sharedTripModel)
        let hotelStore: LioReturnHotelStore? = LioReturnHotelTools.storageAccessEnabled
            ? messageDirectory.map {
                LioReturnHotelStore(
                    directory: LioReturnHotelStore.storageDirectory(inMessageDirectory: $0),
                    isCurrent: toolsSessionIsCurrent
                )
            }
            : nil
        _returnHotelModel = State(initialValue: LioReturnHotelModel(store: hotelStore))
        let initialTab = LioLandingTab.initial(
            trip: LioLandingTab.trip(store: tripHomeStore, plans: savedPlansModel.plans),
            policy: .preferChat
        )
        _router = State(initialValue: LioRouter(tab: initialTab, toolsShown: showsTools))
        self.toolsSessionIsCurrent = toolsSessionIsCurrent
        self.answerFeedback = LioAnswerFeedbackFeature.enabledInBuild ? answerFeedback : nil
        self.chatTripPlaces = chatTripPlaces?.enabled == true ? chatTripPlaces : nil
        self.reconnect = reconnect
        self.session = session
        self.runtimeService = service
        self.runtimeTripHistory = tripHistory
        _boundRuntime = State(initialValue: session?.revision)
        self.menu = menu()
        self.chatLibrary = chatLibrary
        self.tripLibrary = tripLibrary
        self.memoryActions = memoryActions
        self.memoryConsent = memoryConsent
        self.savedMemory = savedMemory
        self.recordedMap = recordedMap
        _conversation = State(initialValue: LioConversation(service: service))
        _defaultTripPlan = State(initialValue: tripHistory.map { LioTripPlan(client: $0) })
        _draft = State(initialValue: chatLibrary?.continuity?.draft ?? "")
        _restoringChat = State(initialValue: chatLibrary?.continuity?.selectedID != nil)
        _opening = State(initialValue: chatLibrary?.continuity?.selectedID == nil ? .beforeNext : .hidden)
    }

    private var chatID: Data? { selectedChat?.id ?? chatLibrary?.currentID }

    private var tripPlan: LioTripPlan? {
        if chatID == chatLibrary?.currentID { return defaultTripPlan }
        return selectedChat?.trips?.plan
    }

    private var latestTripCard: LioTripCard? {
        guard let turn = conversation.turns.last(where: { $0.itinerary != nil }),
              let itinerary = turn.itinerary else { return nil }
        return LioTripCard(turnID: turn.id, itinerary: itinerary)
    }

    /// #1999: shown as buttons, asked about first, or not shown (withdrawn). Always `.show` with the flag off.
    /// #2790: the question is up while the account still has to answer it.
    private var chatReviewAsking: Bool {
        guard let chatReview, chatReview.needsAsking, scenePhase == .active, !chatReviewFailed else { return false }
        return consent.map(\.storageAgreed) ?? true
    }
    @State private var chatReviewFailed = false

    private var memoryGate: LioMemoryCandidateGate { consent.memoryCandidateGate(featureOn: memoryConsentOn) }

    /// The turn that gets the one-time question: the newest answer that has a suggestion waiting, or that the server
    /// marked `memory.prompt = consent` (a preference was said and the account has never chosen).
    private var memoryAskTurnID: Data? {
        conversation.turns.last(where: { turn in
            turn.memoryPrompt || turn.memoryTags.contains { !handledTags.contains($0) }
        })?.id
    }

    /// At most two suggestions under an answer (LIO-answer-rich.1); the cap only applies with the flag on.
    private func visibleMemoryTags(_ turn: LioTurn) -> [LioMemoryWire.Tag] {
        let waiting = turn.memoryTags.filter { !handledTags.contains($0) }
        return memoryConsentOn ? Array(waiting.prefix(2)) : waiting
    }

    private var memorySuggestions: [String] {
        guard memoryActions != nil, session?.available != false, !restoringChat,
              conversation.timelineFailure == nil, memoryGate == .show else { return [] }
        return conversation.turns.reversed().flatMap { turn in
            turn.memoryTags.filter { !handledTags.contains($0) }.map(\.text)
        }
    }

    private var nearbyService: LioNearbyService? {
        if let nearbyRelay { return LioNearbyService.internalBeta(relay: nearbyRelay).requiringLocationConsent(locationConsent) }
        #if DEBUG
        return LioNearbyService.previewFromArguments?.requiringLocationConsent(locationConsent)
        #else
        return nil
        #endif
    }

    /// Metro station surroundings (#1450): the signed-in Nearby relay, when the build enables them.
    private var metroNearby: LioMetroNearbyService? {
        if let nearbyRelay { return .internalBeta(relay: nearbyRelay) }
        #if DEBUG
        return LioMetroNearbyService.previewFromArguments
        #else
        return nil
        #endif
    }

    private var selectedTrip: LioSelectedTripRead? {
        LioSelectedTripRead(server: serverTripPlans, places: chatTripPlaces, session: session,
                            store: savedPlansStore, saved: savedPlans, conversation: conversation,
                            boundRuntime: boundRuntime, restoring: restoringChat, journey: journeyClient != nil,
                            serverEnabled: LioTripHomeServerTripsFeature.enabledInBuild, isCurrent: toolsSessionIsCurrent)
    }

    private var taxiEntry: LioTaxiEntry? {
        if let taxiRelay, let taxiRecentDirectory {
            // #1741: the formal saved trip's confirmed places, not the chat's draft itineraries.
            let places = LioTaxiTripPlaces.forTools(saved: savedPlans, store: savedPlansStore,
                                                   source: journeySource, client: journeyClient,
                                                   session: session, selectedScope: selectedTrip?.scope, isCurrent: toolsSessionIsCurrent)
            return LioTaxiEntry.internalBeta(relay: taxiRelay, recentDirectory: taxiRecentDirectory,
                                             tripPlaces: places).requiringLocationConsent(locationConsent)
        }
        #if DEBUG
        return LioTaxiEntry.previewFromArguments?.requiringLocationConsent(locationConsent)
        #else
        return nil
        #endif
    }

    public var body: some View {
        // The latest session check, not the one from when this screen was made (see `rebind`).
        let _ = locationConsent?.rebind(isCurrent: toolsSessionIsCurrent)
        let currentConversation = conversation
        let pending = conversation.pending
        let canObserve = scenePhase == .active && pending == nil && !restoringChat && session?.available != false
        let tripCard = latestTripCard
        let tripPlan = tripPlan
        let _ = LioLaunchMotion.skipOutsideChat(enabled: redesignLaunch, tab: tab)
        let selected = selectedTrip
        let profilePlans = travelProfilePlans
        let rebuiltPages = LioMePages.rebuilt(hostPages, language: language)
        let canDeleteMemory = rebuiltPages == nil ? savedMemory != nil : hostPages?.memoryDeletion != nil
        let privacyPaths = LioPrivacyPaths(
            rebuilt: rebuiltPages != nil, hasAIConsent: consent != nil,
            memoryConsentEnabled: LioMemoryConsentFeature.enabledInBuild,
            canDeleteMemory: canDeleteMemory, canDeleteAccount: hostPages?.deletion != nil)
        let tabs = LioTabContainer(language: language, router: router, prefillTripDraft: prefillTripDraft) {
            NavigationStack {
                chat
                    .lioPageCanvas()
                    .toolbar(.hidden, for: .navigationBar)
                    .navigationDestination(isPresented: $settingsOpen) {
                        settings(rebuiltPages: rebuiltPages)
                            .toolbar(.visible, for: .navigationBar)
                            .lioNavigationBarBackground()
                    }
            }
        } trips: {
            tripsTab(tripCard: tripCard, tripPlan: tripPlan, canObserve: canObserve)
        } tools: {
            LioToolsView(language: language, history: toolsHistory, relay: toolsRelay,
                         currencyRelay: currencyRelay,
                         enabled: !restoringChat && session?.available != false && scenePhase != .background,
                         sessionIsCurrent: toolsSessionIsCurrent)
                .environment(\.lioLocalSupportDraft, activeSupportDraft)
                // Roadbooks (Tools) read the account's saved plans and keep copies in its folder.
                .environment(\.lioSavedPlans, savedPlans.available ? savedPlans : nil)
                .environment(\.lioRoadbookDirectory, roadbookDirectory)
                .environment(\.lioAddPlaceToTrip, toolsPlaceAdder)
        } me: {
            LioMeView(language: language,
                      memory: savedMemory.map { AnyView($0.environment(\.lioMemorySuggestions, memorySuggestions)) },
                      pages: hostPages)
                .environment(\.lioRoadbookDirectory, roadbookDirectory)
                .environment(\.lioMyCardsSources, currentMyCardsSources)
        }
        .environment(meProfile)
        .environment(\.lioMeSession, session)
        .environment(\.lioAskLioDraft, askDraftHandler)
        .environment(\.lioAttachComposerChip, attachComposerChipHandler)
        .environment(\.lioReturnHotelModel, returnHotelModel)
        // A-8 (#2852): the server's reminder records, read at launch, in the foreground and when the trip changes.
        // Inside the services transform below, so it reads the same current trip as the trip home (server trips and
        // the journey included).
        .background { if let reminderClient { LioReminderRefresher(board: reminderBoard, client: reminderClient, language: language) } }
        // #2305: the tools pick the current trip from the same list as the trip home (server trips included).
        .transformEnvironment(\.lioToolServices) { services in
            guard let profilePlans, let source = services.get(LioTravelProfileSource.self) else { return }
            services = services.with(source.adjustingPlans(profilePlans))
        }
        // A-8 (#2852): a reminder notification opened brings the trip home forward (the home shows its card).
        .onChange(of: LioReminderRoute.shared.pending, initial: true) { _, opened in
            guard opened != nil, reminderClient != nil else { return }
            tab = .trips
            showsAllTrips = false
        }
        // Wave U4 (#3644): an allowlisted Live Activity deep link brings Trips → Today forward for handling.
        .onChange(of: LioLiveActivityRoute.shared.pending, initial: true) { _, opened in
            guard opened != nil else { return }
            tab = .trips
            showsAllTrips = false
        }
        .environment(\.lioMissingTripDetails, missingTripDetails)
        .environment(\.lioJourneyAccessRefused, journeySource.accessRefused(for: journeyClient))
        .environment(\.lioTaxiSelectedScope, selected?.scope)
        .environment(\.lioTaxiEntry, taxiEntry)
        .environment(\.lioLocationConsent, locationConsent)
        .environment(\.lioConsent, consent)
        .environment(\.lioChatReviewConsent, chatReview)
        // The latest check, not the one from when this screen was first made: the app going to the background and
        // coming back builds a new session for the same account without rebuilding this screen.
        .environment(\.lioConsentSessionIsCurrent, toolsSessionIsCurrent)
        .environment(\.lioTripSuggestionTools, tripSuggestionTools)
        .environment(\.lioNearbyService, nearbyService)
        .environment(\.lioMetroNearby, metroNearby)
        .environment(\.lioHotelFinder, hotelRelay.map { .internalBeta(relay: $0) })
        .environment(\.lioTransportRelay, transportRelay)
        // #1747: with AI processing off nothing is sent to the model, so the roadbook's extra place details are not asked for.
        .lioRoadbookEnricher((consent.allowsAIProcessing ? roadbookRelay : nil).map { LioRoadbookEnricher.internalBeta(relay: $0) })
        // Menu ordering (#1606): the signed-in relay when the build enables it, or Debug's `--lio-menu-preview`.
        .environment(\.lioMenuService, menuService)
        .tint(LioTheme.vermilion)

        return tabs
        .sensoryFeedback(.success, trigger: savedCelebrations)
        .disabled(chatControlsSuspended)
        .opacity(chatMasked ? 0 : 1)
        .overlay {
            if restoringChat && !warmRestoration {
                VStack(spacing: 20) {
                    if let failure = restoreChatFailure {
                        Text(failure.message(language))
                            .foregroundStyle(LioTheme.ink)
                            .fixedSize(horizontal: false, vertical: true)
                        Text(failure.nextStep(language))
                            .foregroundStyle(LioTheme.inkSecondary)
                            .fixedSize(horizontal: false, vertical: true)
                        // Same accessible actions as the saved sign-in recovery page.
                        Button { restoreChatRequest += 1 } label: {
                            Text(language.text("Try again", "重试")).frame(minHeight: 44)
                        }
                        .buttonStyle(.borderedProminent)
                        .foregroundStyle(LioTheme.onVermilion)
                        Button { showsProblemNotes = true } label: {
                            Text(language.text("View problem notes", "查看问题记录"))
                                .foregroundStyle(LioTheme.inkSecondary)
                                .fixedSize(horizontal: false, vertical: true)
                                .frame(minHeight: 44)
                        }
                        .buttonStyle(.plain)
                    } else {
                        ProgressView(language.text("Opening your conversation…", "正在打开你的对话…"))
                    }
                }
                .multilineTextAlignment(.center)
                .frame(maxWidth: 420)
                .padding(28)
                .frame(maxWidth: .infinity, maxHeight: .infinity)
                .background(LioTheme.paper)
                .tint(LioTheme.vermilion)
                .accessibilityIdentifier("lio.chat.recovery")
            }
        }
        .overlay(alignment: .topTrailing) {
            if showsTools && tab == .chat && chatControlsSuspended {
                LioEmergencySupportButton(language: language, headerCircle: true) {
                    showsEmergencySupport = true
                }
                .frame(height: LioGlassMetrics.portrait)
                .padding(.trailing, LioGlassMetrics.edge)
            }
        }
        .sheet(isPresented: $showsEmergencySupport) {
            LioEmergencySupportSheet(language: language, draftStorage: activeSupportDraft)
                // #1260: "Where am I?" in SOS. Nil, as before, unless the build turns it on.
                .environment(\.lioNearbyService, LioLocalAddressFeature.enabledInBuild ? nearbyService : nil)
                .environment(\.lioLocationConsent, LioLocalAddressFeature.enabledInBuild ? locationConsent : nil)
        }
        .sheet(isPresented: $showsProblemNotes) { problemNotesSheet }
        .sheet(isPresented: $showsMemoryNotePage) {
            if let savedMemory {
                savedMemory.environment(\.lioMemorySuggestions, memorySuggestions)
                    .environment(\.lioCloseMemory) { showsMemoryNotePage = false }
            }
        }
        .safeAreaInset(edge: .top, spacing: 0) {
            if restoringChat && warmRestoration { sessionRecoveryBanner }
        }
        // JT 12-15: signing in is the agreement; the record made for this account is written once, if this session is current.
        .task { consent?.persistImpliedAgreement(isCurrent: toolsSessionIsCurrent) }
        .task(id: Restoration(request: restoreChatRequest, revision: session?.revision, available: session?.available != false)) {
            if session?.available == false {
                warmRestoration = true
                restoringChat = true
                restoreChatFailure = nil
                conversation.suspendForSessionRefresh()
                return
            }
            let rebind = session?.revision != boundRuntime
            guard restoringChat || rebind else { return }
            if rebind {
                warmRestoration = true
                restoringChat = true
                conversation.suspendForSessionRefresh()
            }
            restoreChatFailure = nil
            let expected = chatID
            do {
                let chat = try await chatLibrary?.restoreForHome()
                try Task.checkCancellation()
                if warmRestoration {
                    guard (chat?.id ?? chatLibrary?.currentID) == expected else {
                        throw SessionRefreshFailure.changedConversation
                    }
                    selectedChat = chat
                    defaultTripPlan = runtimeTripHistory.map { LioTripPlan(client: $0) }
                    conversation.resumeAfterSessionRefresh(service: chat?.service ?? runtimeService,
                                                           restoredUnsentFirst: chat?.restoredUnsentFirst)
                    if chat?.restoredUnsentFirst != nil, let continuity = chatLibrary?.continuity {
                        setDraft(continuity.draft)
                    }
                } else if let chat {
                    selectedChat = chat
                    conversation = LioConversation(service: chat.service)
                    opening = .hidden
                    scrollFollowState.reset()
                    showsAttachments = false
                }
                if !warmRestoration, let continuity = chatLibrary?.continuity { setDraft(continuity.draft) }
                boundRuntime = session?.revision
                restoringChat = false
                warmRestoration = false
                refreshRequest += 1
            } catch is CancellationError {
                return
            } catch {
                restoreChatFailure = chatLibrary?.diagnose?(error)
                    ?? .classify(error, stage: .selectedChat, observation: nil)
            }
        }
        .onChange(of: chatLibrary?.continuity?.positionIssue, initial: true) { _, issue in
            guard let issue, scenePhase == .active else { return }
            LioDiagnosticLog.shared.record(error: issue.problem, stage: .localRecord, at: issue.at)
        }
        .onChange(of: tab) { _, selection in
            if selection != .chat {
                chatLibrary?.continuity?.flushPosition()
                focusesAskedDraft = false
                settingsOpen = false
                cancelBlankRecovery()
            }
            if !focusesAskedDraft { typing = false }
        }
        .onChange(of: scenePhase) { _, phase in
            if phase != .active {
                chatLibrary?.continuity?.flushPosition()
                typing = false
                cancelBlankRecovery()
            }
        }
        .onDisappear {
            chatLibrary?.continuity?.flushPosition()
        }
        .task(id: Observation(active: canObserve, request: refreshRequest)) {
            if canObserve { await currentConversation.refreshTimeline() }
        }
        .task(id: selected?.key) {
            await selected?.refresh()
        }
        .task(id: journeyRead) {
            // #2644: the journey is read (and earlier writes settled) when Trips or Tools shows or the session
            // changes; the phone's own list or the chat's trips changing reads nothing.
            guard let journeyClient, journeyRead.shown else { return }
            await journeySource.refresh(client: journeyClient, session: journeyRead.session)
        }
        .task(id: TripObservation(active: canObserve, card: tripCard, plan: tripPlan.map(ObjectIdentifier.init))) {
            if canObserve { await tripPlan?.reload(for: tripCard) }
        }
        .task(id: tripPlan?.pending == true && scenePhase == .active) {
            if scenePhase == .active, tripPlan?.pending == true { await tripPlan?.awaitUndo() }
        }
        .task(id: MemoryResume(active: scenePhase == .active, session: session?.revision,
                               ready: session?.available != false)) {
            guard scenePhase == .active, let memoryActions else { return }
            let pending = LioMemoryResumeCheck.pendingChoice(sessionReady: session?.available != false,
                                                             check: memoryActions.hasPendingChoice) { error in
                LioDiagnosticLog.shared.record(error: error, stage: .localRecord)
            }
            if let pending { memoryPending = pending }
        }
        .task(id: ChatReviewWork(active: scenePhase == .active, session: session?.revision,
                                 ready: session?.available != false, request: chatReview?.unsynced?.requestID)) {
            guard scenePhase == .active, session?.available != false, let chatReview else { return }
            await LioChatReviewConsentSync.check(consent: chatReview, client: chatReviewClient, isCurrent: toolsSessionIsCurrent)
            guard chatReview.unsynced != nil else { return }
            _ = await LioChatReviewConsentSync.run(consent: chatReview, client: chatReviewClient, isCurrent: toolsSessionIsCurrent)
        }
        .task(id: MemoryConsentWrite(active: scenePhase == .active, session: session?.revision,
                                     ready: session?.available != false, request: consent?.memoryUnsynced?.requestID)) {
            guard memoryConsentOn, scenePhase == .active, session?.available != false, let consent,
                  consent.memoryUnsynced != nil else { return }
            _ = await LioMemoryConsentSync.run(consent: consent, client: memoryConsent, isCurrent: toolsSessionIsCurrent)
        }
        .task(id: memoryPending && scenePhase == .active && session?.available != false) {
            // Wait for the session after returning from the background, like the resume check above (#1450).
            guard memoryPending, scenePhase == .active, session?.available != false, let memoryActions else { return }
            await awaitMemoryChoice(memoryActions)
        }
        .task(id: pending?.id) {
            if let pending { await conversation.receive(pending) }
        }
        .sheet(item: $blankRecovery) { recovery in
            LioBlankRecoverySheet(recovery: recovery, language: language) { review in
                try continueChat(recovery, review: review)
            }
        }
        .onChange(of: session?.revision) { _, _ in
            cancelBlankRecovery()
            showsPendingFeedback = false
            pendingFeedback = []
            feedbackDetails = nil
        }
        .onChange(of: chatControlsSuspended) { _, suspended in
            if suspended {
                cancelBlankRecovery()
                feedbackDetails = nil
            }
        }
        .sheet(item: $profileEdit) { edit in
            LioProfileChangeSheet(entry: edit.entry, language: language,
                                  canSend: canRespond(to: edit.turnID, in: edit.owner)) { text in
                guard canRespond(to: edit.turnID, in: edit.owner) else { return }
                _ = sendQuestion(text)
            }
        }
        .alert(LioAnswerLayoutFeature.unavailableText(language), isPresented: $followupUnavailable) {
            Button(language.text("OK", "好")) {}
        }
        .task(id: feedbackRefresh) { await refreshPendingFeedback() }
        .sheet(isPresented: $showsPendingFeedback) {
            LioPendingFeedbackSheet(language: language, lines: pendingFeedback, busy: recoveringFeedback,
                                    result: feedbackRecoveryResult, question: { messageID in
                feedbackTurn(messageID)?.question.text
            }, confirm: recoverFeedback)
        }
        .sheet(item: $feedbackDetails) { details in
            LioAnswerFeedbackDetailsSheet(language: language) { text in
                sendFeedback(.details, turnID: details.id, messageID: details.messageID, details: text)
            }
        }
        .sheet(item: $planSheet, onDismiss: {
            planZoomSource = nil
            continuePlanInChat()
        }) { plan in
            LioPlanSheet(plan: plan, language: language, actions: planActions(plan))
                .lioChatPlanZoomDestination(planZoomSource, in: tripZoomNamespace, reduceMotion: reduceMotion)
        }
        .task(id: savedPlansStore?.id) {
            // Each host session (another account, or the same account after returning) brings its own store.
            if savedPlans.storeID != savedPlansStore?.id { savedPlans = LioSavedPlansModel(store: savedPlansStore) }
        }
        .task(id: tripHomeStore?.id) {
            if tripHomeModel.storeID != tripHomeStore?.id {
                tripHomeModel = LioTripHomeModel(store: tripHomeStore)
            }
        }
        .task(id: messageDirectory) {
            let expectedDir = LioReturnHotelTools.storageAccessEnabled
                ? messageDirectory.map { LioReturnHotelStore.storageDirectory(inMessageDirectory: $0).standardizedFileURL }
                : nil
            if returnHotelModel.directory != expectedDir || returnHotelModel.store?.current == false {
                let hotelStore: LioReturnHotelStore? = LioReturnHotelTools.storageAccessEnabled
                    ? messageDirectory.map {
                        LioReturnHotelStore(
                            directory: LioReturnHotelStore.storageDirectory(inMessageDirectory: $0),
                            isCurrent: toolsSessionIsCurrent
                        )
                    }
                    : nil
                returnHotelModel = LioReturnHotelModel(store: hotelStore)
            }
        }
        .environment(\.lioPrivacyPaths, privacyPaths)
    }

    /// The Trips tab: the trip home when the build has it, else the trip list (also "All trips" from the home).
    @ViewBuilder
    private func tripsTab(tripCard: LioTripCard?, tripPlan: LioTripPlan?, canObserve: Bool) -> some View {
        if LioTripHomePreview.requested {
            // #1647 screenshots only (Debug launch argument; always false in Release): the trip home with sample data.
            LioTripHomePreview.home(language: language) { tab = .chat }
        } else if LioTripMapPreview.requested {
            // #1996 screenshots only (Debug launch argument; always false in Release): the trip map on sample data.
            LioTripMapPreview.page(language: language)
        } else if LioItineraryTimelineView.previewRequested {
            // #1453 proposal screenshots only (Debug launch argument).
            NavigationStack {
                LioItineraryTimelineView(itinerary: LioItineraryTimelineView.beijingPreview(language), language: language)
            }
        } else if LioTripHomeFeature.enabledInBuild && !showsAllTrips {
            LioTripHomeTab(language: language, store: tripHomeStore, sharedModel: tripHomeModel, plans: tripHomePlans,
                           plansUnreadable: savedPlans.unreadable, savedPlans: savedPlans,
                           messageDirectory: messageDirectory, isCurrent: toolsSessionIsCurrent,
                           currentAccountID: currentComposerAccountID,
                           showAllTrips: { showsAllTrips = true }, openChat: { tab = .chat },
                           askLio: { sentence in askFromTrips(sentence) })
                .id(tripHomeStore?.id)
                .task(id: serverTripsRead) {
                    // With the journey on, the server's listing is not read: the journey replaces it.
                    guard journeyClient == nil, LioTripHomeServerTripsFeature.enabledInBuild, serverTripsRead.shown else { return }
                    await serverTripPlans.refresh(library: tripLibrary, localIDs: Set(serverTripsRead.local),
                                                  recent: serverTripsRead.chatTrips, revision: serverTripsRead.revision,
                                                  owner: serverTripsRead.session)
                }
                .environment(\.lioJourneyStore, currentJourneyStore)
                .environment(\.lioReminderBoard, LioReminderBoard.shown(reminderBoard, client: reminderClient))
        } else {
            LioTripsView(itineraries: conversation.itineraries, language: language, library: tripLibrary,
                         tripPlan: tripPlan, currentPlan: tripPlan?.current(for: tripCard),
                         canUndo: canObserve && tripPlan?.requestedCard == tripCard,
                         recordedMap: recordedMap, sessionRevision: session?.revision,
                         zoomNamespace: tripZoomNamespace, path: $tripPath,
                         plans: savedPlans.plans, openPlan: { planSheet = $0 },
                         removePlan: { savedPlans.remove($0) },
                         backToTripHome: LioTripHomeFeature.enabledInBuild ? { showsAllTrips = false; tripPath = [] } : nil,
                         listRevision: tripListRevision) { tab = .chat }
        }
    }

    private var currentJourneyStore: LioJourneyStore? {
        guard toolsSessionIsCurrent() else { return nil }
        return journeySource.displayStore(client: journeyClient, session: session?.revision)
    }

    /// #1723: Journey exclusions belong to the account, legacy detail responses to the session.
    private var missingTripDetails: Set<String> {
        if let journeyClient { return journeySource.withdrawnTripIDs(for: journeyClient) }
        guard LioTripHomeServerTripsFeature.enabledInBuild else { return [] }
        return serverTripPlans.missingDetails(for: session?.revision)
    }

    /// #2297: what the trip home lists. With the build's switch off this is the phone's saved plans, as before.
    private var tripHomePlans: [LioPlanSummary] {
        if journeyClient != nil {
            guard let store = currentJourneyStore else { return [] }
            return store.displayPlans(savedPlans.plans)
        }
        guard LioTripHomeServerTripsFeature.enabledInBuild else { return savedPlans.plans }
        if let selectedTrip { return selectedTrip.scope.plans(savedPlans) }
        return LioServerTripPlans.merged(local: savedPlans.plans, server: serverTripPlans.plans,
                                         recent: conversation.itineraries.map(\.id))
    }

    /// #2305: how the tools' travel profile turns the phone's saved plans into the trip home's list; nil (switch off)
    /// leaves the tools reading the phone's plans alone. The server's trips and the chat's are read here, in the body,
    /// so the tools follow them as they change.
    private var travelProfilePlans: LioTravelProfileSource.PlanAdjustment? {
        if journeyClient != nil {
            guard let store = currentJourneyStore else { return { _ in [] } }
            return { local in store.displayPlans(local) }
        }
        guard LioTripHomeServerTripsFeature.enabledInBuild else { return nil }
        if let scope = selectedTrip?.scope {
            let saved = savedPlans
            return { _ in scope.plans(saved) }
        }
        let server = serverTripPlans.plans, recent = conversation.itineraries.map(\.id)
        return { local in LioServerTripPlans.merged(local: local, server: server, recent: recent) }
    }

    /// #2297: when the server's trips are read again: the Trips tab comes forward, the account's session changes, the
    /// chat shows another trip, an undo changes the listing, or the phone's own list changes.
    private struct ServerTripsRead: Equatable {
        let shown: Bool
        let session: UUID?
        let revision: Int
        let local: [String]
        let chatTrips: [String]
    }

    private struct JourneyRead: Equatable {
        let shown: Bool
        let session: UUID?
    }

    /// #1723: Tools can open first, and its candidates come from the same read, so the root owns it.
    private var journeyRead: JourneyRead { JourneyRead(shown: tab.readsJourney, session: session?.revision) }

    private var serverTripsRead: ServerTripsRead {
        ServerTripsRead(shown: tab == .trips, session: session?.revision, revision: tripListRevision,
                        local: savedPlans.plans.map(\.tripID), chatTrips: conversation.itineraries.map(\.id))
    }

    /// A 「去办」 chip (#1979): the chat opens and the sentence is sent as a question; if the chat will not take it, the
    /// sentence waits in the message box.
    private func askFromTrips(_ sentence: String) {
        tab = .chat
        if case .draft(let text) = LioTodoChipAsk.run(sentence, currentDraft: draft, send: { sendQuestion($0) }) { setDraft(text) }
    }

    private var askDraftHandler: ((String) -> Void)? {
        guard LioAskLioBar.enabled else { return nil }
        return { prefix in askLioDraft(prefix) }
    }

    private func askLioDraft(_ prefix: String) {
        if case .draft(let text) = LioTodoChipAsk.run(prefix, currentDraft: draft, send: { _ in false }) {
            setDraft(text)
        }
        focusesAskedDraft = true
        tab = .chat
    }

    private func planActions(_ plan: LioPlanSummary) -> LioItineraryTimelineView.Actions {
        // #2010: a plan saved from here keeps the memories its answer was based on (unchanged with the label switch off).
        let plan = conversation.carryingMemoryUsed(plan)
        var actions = LioItineraryTimelineView.Actions()
        if savedPlans.writable {
            if let places = chatTripPlaces, let reference = chatTripReference(for: plan) {
                // #1723 PR-2: the card's trip is read for its places first; the summary is saved on any doubt.
                actions.saved = savedPlans.hasSavedCopy(of: plan)
                actions.saving = savedPlans.isSaving(plan)
                actions.save = { Task { await savedPlans.save(plan, reference: reference, places: places) } }
            } else {
                actions.saved = savedPlans.isSaved(plan)
                actions.save = { savedPlans.save(plan) }
            }
        }
        actions.saveFailed = savedPlans.saveFailed(plan)
        // #1976: once saved, one tap goes to the Trips tab (the trip home, or the list when it is showing).
        if actions.saved {
            actions.openTrips = {
                planSheet = nil
                tab = .trips
            }
        }
        // Changing a day goes back to the chat as an ordinary message the user finishes and sends. That is only
        // offered in the chat that made the plan; a plan opened from Trips in another chat can be saved and shared.
        guard conversation.turns.contains(where: { turn in
            turn.exploration?.trip.map { LioPlanSummary($0).tripID } == plan.tripID
        }) else { return actions }
        actions.adjustDay = { day in
            planFollowUp = language.text("Change day \(day) of “\(plan.title)”: ", "调整「\(plan.title)」第 \(day) 天：")
            planSheet = nil
        }
        actions.askLio = {
            planFollowUp = ""
            planSheet = nil
        }
        return actions
    }

    /// The id, version and content hash of the chat card this plan came from (LIO-trip-card.3 only).
    private func chatTripReference(for plan: LioPlanSummary) -> LioChatTripReference? {
        guard plan.source == .chat else { return nil }
        return conversation.turns.lazy.compactMap { $0.exploration?.trip.flatMap { LioChatTripReference($0) } }
            .first { $0.tripID == plan.tripID && $0.tripVersion == plan.tripVersion }
    }

    private func continuePlanInChat() {
        guard let followUp = planFollowUp else { return }
        planFollowUp = nil
        if draft.isEmpty { draft = followUp }
        // From the chat the composer is focused; from Trips the chat opens with the text ready (switching tabs
        // ends typing, and focusing during that transition is not reliable).
        if tab == .chat { typing = true } else { tab = .chat }
    }

    private var showsRedesignedChatHome: Bool {
        redesignChatHome && opening == .beforeNext && conversation.turns.isEmpty
            && conversation.timelineFailure == nil && conversation.hasLoadedTimeline
    }

    @ViewBuilder
    private func chatMessages(_ scroll: ScrollViewProxy) -> some View {
        let pending = conversation.pending
        let earlierID = conversation.nextBefore.map { Data($0.utf8) }
        if let chatID, let retained = chatLibrary?.continuity?.retainedUnsent[chatID] {
            ForEach(Array(retained.enumerated()), id: \.offset) { _, question in
                VStack(alignment: .leading, spacing: 8) {
                    Text(language.text("Unsent message", "未发送的内容"))
                        .font(.headline)
                    RunSelectableText(text: question.text, color: LioTheme.ink)
                }
                .padding(16)
                .frame(maxWidth: .infinity, alignment: .leading)
                .background(LioTheme.surfaceSunken, in: RoundedRectangle(cornerRadius: LioTheme.Radius.card))
                .accessibilityIdentifier("lio.unsent.message")
            }
        }
        if let failure = conversation.timelineFailure {
            readFailureMessage(failure)
        }
        if selectedBlank {
            Text(language.text("This draft has no confirmed conversation. Sending is paused. You can read past chats in Settings.",
                               "这份草稿没有已确认的对话，暂时无法发送。可在设置里只读查看旧对话。"))
                .accessibilityIdentifier("lio.chat.unconfirmed-draft")
            if canRecoverBlank {
                Button(language.text("Continue an existing chat", "继续已有对话")) {
                    typing = false
                    blankRecovery = chatLibrary?.blankRecovery(session: session, bound: boundRuntime, active: chatID,
                                                              isCurrent: toolsSessionIsCurrent)
                }
                .buttonStyle(.bordered)
                .accessibilityIdentifier("lio.chat.resume")
            }
        } else if conversation.turns.isEmpty && conversation.timelineFailure == nil {
            if conversation.hasLoadedTimeline {
                if showsRedesignedChatHome {
                    LioChatHomeView(language: language, tripStore: tripHomeStore, sharedTripModel: tripHomeModel,
                                    plans: tripHomePlans,
                                    messageDirectory: messageDirectory, sessionIsCurrent: toolsSessionIsCurrent,
                                    openTrip: {
                                        showsAllTrips = false
                                        tab = .trips
                                    },
                                    useDraft: {
                                        setDraft($0)
                                        typing = true
                                    },
                                    hasRestoredHistory: selectedChat != nil || conversation.nextBefore != nil || opening != .beforeNext,
                                    urgentActive: showsEmergencySupport,
                                    dismissScope: LioStageBannerDismissals.scope(for: messageDirectory))
                        .id(tripHomeStore?.id)
                } else {
                    if opening == .beforeNext { openingMessage }
                }
            } else if conversation.timelineUnavailable {
                Text(language.text("Couldn’t show earlier messages. Try again.", "暂时看不到更早的消息，请再试一次。"))
                Button { refreshRequest += 1 } label: {
                    Text(language.text("Try reading again", "再次查看"))
                        .frame(maxWidth: .infinity, minHeight: 44, alignment: .leading)
                        .contentShape(Rectangle())
                }
                .accessibilityIdentifier("lio.read.retry")
            } else {
                ProgressView().accessibilityLabel(language.text("Opening your conversation…", "正在打开你的对话…"))
            }
        }
        ForEach(conversation.turns) { turn in
            VStack(alignment: .leading, spacing: 22) {
                // SPEC §10: earlier messages come in as one block with the greeting bubble (0.17); the greeting
                // carries its own entrance, so it is left out here.
                if turn.id == earlierID { earlierMessages(scroll).lioHandoffEntrance(.greetingBubble) }
                if opening == .before(turn.id) { openingMessage }
                turnView(turn, scroll: scroll).lioHandoffEntrance(.greetingBubble)
            }
        }
        // A-8 (#2852): the reminder proposals, off unless the build turns them on.
        if LioReminderChatCards.shows(enabled: LioReminderChatCards.enabledInBuild, hasClient: reminderClient != nil,
                                      timelineLoaded: conversation.hasLoadedTimeline, waitingForReply: pending != nil) {
            LioReminderCards(language: language, limit: LioReminderChatCards.limit)
                .environment(\.lioReminderBoard, LioReminderBoard.shown(reminderBoard, client: reminderClient))
        }
        if let memoryNotice { Text(memoryNotice).font(.footnote) }
        if memoryPending, activeMemoryTurn == nil {
            Text(language.text("Waiting to save your choice…", "正在等待保存你的选择…"))
                .font(.footnote)
                .accessibilityIdentifier("lio.memory.waiting")
        }
        Color.clear.frame(height: 1).id("lio.bottom")
    }

    private var redesignLaunch: Bool { LioRedesignFlags.current[.launch] }
    private var motionPortraitEnabled: Bool { LioRedesignFlags.current[.motionPortrait] }
    private var motionPortraitSuspended: Bool {
        conversation.sessionSuspended || session?.available == false || restoringChat
    }
    private var motionPortraitState: LioMotionPortraitState {
        LioMotionPortraitState.resolveState(
            pendingID: conversation.pending?.id,
            turns: conversation.turns,
            pausedIDs: conversation.pausedIDs,
            timelineFailure: conversation.timelineFailure,
            timelineUnavailable: conversation.timelineUnavailable,
            sessionSuspended: motionPortraitSuspended
        )
    }

    private var chat: some View {
        let pending = conversation.pending
        let latest = conversation.turns.last
        let headerTopMargin = LioGlassMetrics.portrait + LioGlassMetrics.headerBottomSpacing
        return ScrollViewReader { scroll in
            VStack(spacing: 0) {
                ZStack(alignment: .top) {
                    ScrollView {
                        // Eager stack: a lazy stack kept re-laying out without end when the text size changed once
                        // the chat was taller than the screen (#1501). It also keeps a tall card's bottom reachable
                        // at accessibility sizes, and reply views keep their state across text sizes.
                        VStack(alignment: .leading, spacing: 22) { chatMessages(scroll) }
                            .frame(maxWidth: 680)
                            .padding(.horizontal, 18)
                            .padding(.top, showsRedesignedChatHome ? LioTheme.Spacing.xs : 12)
                            .padding(.bottom, 12)
                            .frame(maxWidth: .infinity)
                    }
                    .contentMargins(.top, headerTopMargin, for: .scrollContent)
                    .contentMargins(.top, headerTopMargin, for: .scrollIndicators)
                    .scrollContentBackground(.hidden)
                    .contentShape(Rectangle())
                    .scrollDismissesKeyboard(.interactively)
                    .simultaneousGesture(DragGesture(minimumDistance: 12).onChanged { value in
                        if value.translation.height > 8 {
                            scrollFollowState.userScrolledUp()
                        }
                    })
                    .lioBottomScrollTracking { distanceFromBottom in
                        scrollFollowState.updateScrollGeometry(
                            distanceFromBottom: distanceFromBottom,
                            allowDetach: false
                        )
                    }
                    .onChange(of: latest?.id) { _, nextID in
                        guard nextID != nil else { return }
                        if scrollFollowState.isFollowing {
                            if reduceMotion { scroll.scrollTo("lio.bottom", anchor: .bottom) }
                            else { withAnimation(LioTheme.Motion.change) { scroll.scrollTo("lio.bottom", anchor: .bottom) } }
                        } else {
                            scrollFollowState.receiveNewTurn()
                        }
                    }
                    .onChange(of: latest?.answer) { _, nextAnswer in
                        if scrollFollowState.isFollowing,
                           let pending, let latest, latest.id == pending.id {
                            followReply(latest, scroll: scroll)
                        } else if let nextAnswer, !nextAnswer.isEmpty, !scrollFollowState.isFollowing {
                            scrollFollowState.receiveStreamingChunk()
                        }
                    }
                    .onChange(of: latest?.status) { _, status in
                        if status == .finished, let latest, latest.answer.isEmpty { timing.mark(.finished, latest.id) }
                        if scrollFollowState.isFollowing, status == .finished, let latest { followReply(latest, scroll: scroll) }
                    }
                    .onChange(of: jumpRequest) { _, _ in
                        scrollFollowState.jumpToBottom()
                        withAnimation(LioScrollToBottomMetrics.presentationAnimation(reduceMotion: reduceMotion)) {
                            scroll.scrollTo("lio.bottom", anchor: .bottom)
                        }
                    }
                    .lioRedesignLaunchBlock(1, enabled: redesignLaunch)
                    LioStatusBarSoftener()
                    if showsAttachments {
                        Color.clear
                            .frame(maxWidth: .infinity, maxHeight: .infinity)
                            .contentShape(Rectangle())
                            .onTapGesture {
                                withAnimation(LioTheme.Motion.animation(.spring(response: 0.28, dampingFraction: 0.76), reduceMotion: reduceMotion)) {
                                    showsAttachments = false
                                }
                            }
                            .accessibilityHidden(true)
                    }
                    floatingControls
                        .lioRedesignLaunchBlock(0, enabled: redesignLaunch)
                }
                if let continuity = chatLibrary?.continuity, continuity.positionIssue != nil {
                    positionSaveNotice(continuity).lioRedesignLaunchBlock(2, enabled: redesignLaunch)
                }
                if !consent.allowsAIProcessing {
                    // Keep the composer above the keyboard when large type makes the notice taller than the space left.
                    ViewThatFits(in: .vertical) {
                        LioAIOffNotice(language: language)
                        ScrollView { LioAIOffNotice(language: language) }
                    }
                }
                composer.lioHandoffEntrance(.composer)
            }
        }
        .lioRedesignLaunch(enabled: redesignLaunch, language: language, tripHome: tripHomeStore)
        // #2790: asked once, only once the server has said
        // whether this account already chose.
        .sheet(isPresented: Binding(get: { chatReviewAsking }, set: { _ in })) {
            LioChatReviewConsentSheet(language: language) { granted in
                if chatReview?.set(granted, isCurrent: toolsSessionIsCurrent) != true { chatReviewFailed = true }
            }
        }
        .alert(LioChatReviewConsentCopy.failed(language), isPresented: $chatReviewFailed) {
            Button(language.text("OK", "好")) {}
        }
    }

    private var archive: LioChatArchive? {
        guard !chatControlsSuspended, !conversation.sessionSuspended else { return nil }
        return chatLibrary?.archive(session: session, bound: boundRuntime, active: chatID) { [router, toolsSessionIsCurrent] in
            router.tab == .chat && toolsSessionIsCurrent()
        }
    }

    private var canRecoverBlank: Bool {
        guard let chatID, let session, session.available, boundRuntime == session.revision,
              chatLibrary?.continuity?.isUnsentBlank(chatID) == true else { return false }
        return canRespondToChat && conversation.turns.isEmpty && tab == .chat
            && chatLibrary?.continuity?.positionIssue == nil && toolsSessionIsCurrent()
    }

    private func cancelBlankRecovery() {
        blankRecovery?.cancel()
        blankRecovery = nil
    }

    private func continueChat(_ recovery: LioBlankRecovery, review: LioBlankRecovery.Review) throws {
        guard blankRecovery === recovery, canRecoverBlank, let position = chatLibrary?.continuity else {
            throw SessionRefreshFailure.changedConversation
        }
        let chat = try recovery.confirm(review, session: session, currentDraft: draft)
        conversation.suspendForSessionRefresh()
        selectedChat = chat
        conversation = LioConversation(service: chat.service)
        draft = position.draft
        questionDrafts = [:]
        profileEdit = nil
        opening = .hidden
        tripPath = []
        memoryNotice = nil
        scrollFollowState.reset()
        showsAttachments = false
        entering = []
        completedBodies = []
        seenMemoryTags = []
        refreshRequest += 1
    }

    private var selectedBlank: Bool { chatLibrary?.selectedBlank == true }

    // Push inside Chat so the app-level information sheet can still present from Settings.
    @ViewBuilder private func settings(rebuiltPages: LioMePages?) -> some View {
        if let pages = rebuiltPages {
            LioMeSettingsPage(language: language, pages: pages, isDemo: isDemo, archive: archive)
        } else {
            // Keep the legacy privacy and location controls in Me while its redesign is disabled.
            // Eager ScrollView + VStack avoids lazy List unmounting lower rows during AX5 Dynamic Type audits (#3441).
            LioSettingsScrollPage {
                if isDemo {
                    LioSettingsGroupCard {
                        Text(language.text("Sample replies only", "仅提供演示回答"))
                            .foregroundStyle(LioTheme.ink)
                            .multilineTextAlignment(.leading)
                            .fixedSize(horizontal: false, vertical: true)
                            .frame(maxWidth: .infinity, alignment: .leading)
                    }
                }
                LioSettingsGroupCard {
                    if let hostPages {
                        if hostPages.deletion != nil || hostPages.signOut != nil {
                            LioMeAccountLink(language: language, pages: hostPages)
                            LioSettingsRowDivider()
                        }
                        hostPages.general
                        LioSettingsRowDivider()
                        hostPages.about
                        LioSettingsRowDivider()
                        // #3433: a filing number is a legal display, so it does not depend on the rebuilt Me page's switch.
                        LioIcpFilingRow(language: language)
                    } else {
                        menu
                    }
                }
                if let archive {
                    LioSettingsGroupCard {
                        LioChatArchiveLink(archive: archive, language: language)
                            .labelStyle(LioSettingsArchiveLabelStyle())
                            .buttonStyle(.plain)
                            .frame(maxWidth: .infinity, alignment: .leading)
                    }
                }
            }
            .navigationTitle(language.text("Settings", "设置"))
            .navigationBarTitleDisplayMode(.inline)
        }
    }

    private var sessionRecoveryBanner: some View {
        HStack(alignment: .center, spacing: 12) {
            if let failure = restoreChatFailure {
                RunReadableText(text: failure.message(language), color: LioTheme.ink)
                    .accessibilityIdentifier("lio.session.notice")
                Button(language.text("Try again", "重试")) { restoreChatRequest += 1 }
                    .frame(minHeight: 44)
                    .accessibilityIdentifier("lio.session.retry")
            } else if session?.showsRetry == true {
                RunReadableText(text: session?.problem?.message(language)
                    ?? language.text("Couldn’t connect. Your sign-in is still saved.", "暂时连接不上，登录信息仍已保留。"), color: LioTheme.ink)
                    .accessibilityIdentifier("lio.session.notice")
                if let reconnect {
                    Button(language.text("Try again", "重试"), action: reconnect)
                        .frame(minHeight: 44)
                        .accessibilityIdentifier("lio.session.retry")
                }
            } else {
                ProgressView()
                RunReadableText(text: language.text("Restoring your chat…", "正在恢复对话…"), color: LioTheme.ink)
                    .accessibilityIdentifier("lio.session.progress")
            }
        }
        .font(.body)
        .tint(LioTheme.vermilion)
        .padding(.horizontal, 16)
        .padding(.vertical, 8)
        .frame(maxWidth: .infinity)
        .background(LioTheme.surfaceSunken)
        .accessibilityElement(children: .contain)
        .accessibilityIdentifier("lio.session.recovery.banner")
    }

    private var timingLanguage: String { language == .english ? "en" : "zh-Hans" }

    private var canRespondToChat: Bool {
        scenePhase == .active && conversation.pending == nil && !memoryBusy && !memoryPending
            && tripPlan?.busy != true && tripPlan?.pending != true && !settingsOpen
            && !restoringChat && !conversation.sessionSuspended && session?.available != false
    }

    private func earlierMessages(_ scroll: ScrollViewProxy) -> some View {
        VStack(alignment: .leading, spacing: 6) {
            Button(language.text("Earlier messages", "更早的消息")) {
                scrollFollowState.userScrolledUp()
                Task {
                    if let id = await conversation.loadEarlier() {
                        scroll.scrollTo(id, anchor: .top)
                    }
                }
            }
            .disabled(conversation.loadingEarlier)
            .accessibilityIdentifier("lio.earlier")
            if conversation.loadingEarlier { ProgressView() }
            if conversation.earlierUnavailable {
                Text(language.text("Couldn’t show earlier messages. Try again.", "暂时看不到更早的消息，请再试一次。"))
                    .font(.footnote)
            }
        }
    }

    private var chatControlsSuspended: Bool { restoringChat || session?.available == false }
    private var activeSupportDraft: LocalSupportDraftStorage? {
        guard !chatControlsSuspended, scenePhase == .active, toolsSessionIsCurrent() else { return nil }
        return toolsDraftStorage
    }

    private var chatMasked: Bool { restoringChat && !warmRestoration }
    private var floatingControls: some View {
        ZStack(alignment: .top) {
            ZStack {
                if motionPortraitEnabled {
                    LioMotionPortraitView(
                        state: motionPortraitState,
                        size: LioGlassMetrics.portrait,
                        controller: motionPortraitController,
                        isSceneActive: scenePhase == .active,
                        settingsOpen: settingsOpen,
                        sessionSuspended: motionPortraitSuspended,
                        isChatTabVisible: tab == .chat,
                        enabled: motionPortraitEnabled
                    )
                } else {
                    lioLaunchPortrait(redesigned: redesignLaunch)
                }
            }
            // SPEC §10: where the sign-in avatar lands after signing in.
            .lioHandoffTarget()
            // Option A (#3608): omit the visual "Lio" label so scrolling text never collides with it;
            // keep "lio.name" on the avatar container for VoiceOver, UI tests, and smoke viewport checks.
            .accessibilityElement(children: .ignore)
            .accessibilityLabel("Lio")
            .accessibilityIdentifier("lio.name")
            HStack(spacing: 0) {
                Button {
                    typing = false
                    settingsOpen = true
                } label: {
                    Image(systemName: "gearshape")
                        .font(.system(size: 19, weight: .medium))
                        .foregroundStyle(LioGlassPalette.ink)
                        .frame(width: LioGlassMetrics.headerCircle, height: LioGlassMetrics.headerCircle)
                        .contentShape(Circle())
                }
                .buttonStyle(.plain)
                .lioFloatingSurface(Circle(), interactive: true, style: .clear)
                .accessibilityLabel(language.text("Settings", "设置"))
                // Settings replaced the old menu, which said "busy" while the chat could not respond. Keep that
                // value: a pending memory choice or trip update can show only a waiting line, with no spinner.
                .accessibilityValue(canRespondToChat ? "" : language.text("Busy", "处理中"))
                .accessibilityIdentifier("lio.chat.settings")
                .lioHandoffEntrance(.controls)
                Spacer(minLength: 0)
                chatRightControls
                    .lioHandoffEntrance(.controls)
            }
            .frame(height: LioGlassMetrics.portrait)
        }
        .padding(.horizontal, LioGlassMetrics.edge)
        .padding(.bottom, LioGlassMetrics.headerBottomSpacing)
        .lioFloatingGroup()
    }

    /// SOS keeps its rule: shown when the build has tools, and while the chat is suspended it is drawn above the page
    /// instead (see `body`), so the header keeps an empty place of the same size.
    @ViewBuilder private var chatRightControls: some View {
        if showsTools && !chatControlsSuspended {
            LioEmergencySupportButton(language: language, headerCircle: true) {
                typing = false
                showsEmergencySupport = true
            }
        } else {
            Color.clear
                .frame(width: LioGlassMetrics.headerCircle, height: LioGlassMetrics.headerCircle)
                .accessibilityHidden(true)
        }
    }

    /// A 44pt round control. The symbol stops growing at xxxLarge so it stays inside the circle;
    /// the controls carry accessibility labels for larger text needs.
    private func controlIcon(_ symbol: String) -> some View {
        Image(systemName: symbol)
            .font(.body.weight(.semibold))
            .dynamicTypeSize(...DynamicTypeSize.xxxLarge)
            .frame(width: 44, height: 44)
            .foregroundStyle(LioTheme.ink)
            .contentShape(Circle())
    }

    private var openingText: String {
        language.text("Hi, I'm Lio. Tell me the city, how many days you have and what you enjoy, and I'll plan where to go and how to get around each day. Where are you headed?",
                      "你好，我是 Lio。告诉我城市、天数和喜好，我帮你排好每天去哪、怎么走。这次想去哪儿？")
    }

    private var openingMessage: some View {
        lioReply(handoff: true) {
            RunReadableText(text: openingText, color: LioTheme.ink, lineSpacing: 4)
                .fixedSize(horizontal: false, vertical: true)
                .accessibilityIdentifier("lio.opening")
                .lioHandoffFocus()
                // #1893: the text is a UILabel, which takes no touches, so a long press never reached the menu.
                // A clear SwiftUI layer over it receives the press; VoiceOver still reads the label underneath.
                .overlay { Color.clear.contentShape(Rectangle()).accessibilityHidden(true) }
                .contextMenu {
                    Button {
                        UIPasteboard.general.string = openingText
                    } label: {
                        Label(language.text("Copy", "复制"), systemImage: "doc.on.doc")
                    }
                    .accessibilityIdentifier("lio.copy.opening")
                }
        }
    }

    /// A Lio turn: a small avatar and name, then the reply in a `surface` bubble whose corner nearest the
    /// avatar is tucked in. JT 2026-11-11 kept bubbles for Lio's replies instead of plain page text (D2).
    /// `handoff`: the opening greeting, which comes in row by row after signing in (SPEC §10).
    @ViewBuilder
    private func lioReply<Content: View>(byline: Bool = true, handoff: Bool = false,
                                         @ViewBuilder _ content: () -> Content) -> some View {
        let replyShape = UnevenRoundedRectangle(
            topLeadingRadius: LioTheme.Radius.tail,
            bottomLeadingRadius: LioTheme.Radius.card,
            bottomTrailingRadius: LioTheme.Radius.card,
            topTrailingRadius: LioTheme.Radius.card
        )
        VStack(alignment: .leading, spacing: LioTheme.Spacing.xs) {
            if byline { lioByline.lioHandoffEntrance(handoff ? .greetingRow : nil) }
            content()
                .padding(.horizontal, 14)
                .padding(.vertical, 12)
                .lioElevatedCard(replyShape)
                .padding(.trailing, dynamicTypeSize.isAccessibilitySize ? 0 : LioTheme.Spacing.xl)
                .lioHandoffEntrance(handoff ? .greetingBubble : nil)
        }
        .frame(maxWidth: .infinity, alignment: .leading)
    }

    private var lioByline: some View {
        HStack(spacing: 6) {
            LioPortrait(size: 22)
            Text("Lio")
                .font(.subheadline.weight(.semibold))
                .foregroundStyle(LioTheme.ink)
        }
        .accessibilityHidden(true)
    }

    private func replyText(_ content: Text) -> some View {
        content
            .font(.body)
            .foregroundStyle(LioTheme.ink)
            .lineSpacing(4)
            .fixedSize(horizontal: false, vertical: true)
    }

    private func preparePendingQuestion() {
        guard let question = conversation.pending else { return }
        entering.formUnion([LioEntranceKey(turn: question.id, part: .answer),
                            LioEntranceKey(turn: question.id, part: .answerTail),
                            LioEntranceKey(turn: question.id, part: .card),
                            LioEntranceKey(turn: question.id, part: .memory)])
        if !question.isResend { entering.insert(LioEntranceKey(turn: question.id, part: .question)) }
        if let chatID, chatLibrary?.continuity?.blankIDs.contains(chatID) == true {
            chatLibrary?.continuity?.firstQuestions[chatID] = question
        }
    }

    private func sendQuestion(_ text: String, chipTicket: String? = nil) -> Bool {
        guard !selectedBlank, !settingsOpen, scenePhase == .active, consent.allowsAIProcessing else { return false }
        let showedWelcome = opening == .beforeNext && conversation.turns.isEmpty && conversation.hasLoadedTimeline
        guard conversation.send(text, language: language, chipTicket: chipTicket) else { return false }
        scrollFollowState.jumpToBottom()
        sendCount += 1
        if !reduceMotion { sendBounceCount += 1 }
        haptics.play(.sent)
        showsAttachments = false
        if let id = conversation.pending?.id {
            timing.start(id, language: timingLanguage)
            entering.formUnion([LioEntranceKey(turn: id, part: .question), LioEntranceKey(turn: id, part: .answer),
                                LioEntranceKey(turn: id, part: .answerTail)])
        }
        preparePendingQuestion()
        chatLibrary?.continuity?.flushPosition()
        if showedWelcome, let id = conversation.pending?.id { opening = .before(id) }
        else if opening == .beforeNext { opening = .hidden }
        typing = false
        return true
    }

    private func prefillTripDraft(_ prefix: String) {
        setDraft(LioTripCanvasCopy.prefill(prefix, keeping: draft))
    }

    private func setDraft(_ value: String) {
        draft = value
        chatLibrary?.continuity?.updateDraft(value, for: chatID)
    }

    private func positionSaveNotice(_ position: LioChatContinuity) -> some View {
        HStack(alignment: .center, spacing: 12) {
            RunReadableText(text: language.text("Draft isn’t saved on this device yet.", "草稿暂未保留在本机。"), color: LioTheme.ink)
                .frame(maxWidth: .infinity, alignment: .leading)
                .accessibilityIdentifier("lio.position.notice")
            Button { position.retryKeepingPosition() } label: {
                Text(language.text("Retry", "重试"))
                    .foregroundStyle(LioTheme.ink)
                    .frame(minWidth: 60, minHeight: 44)
                    .contentShape(Rectangle())
            }
            .buttonStyle(.plain)
            .accessibilityIdentifier("lio.position.retry")
        }
        .padding(.horizontal, 24)
        .padding(.vertical, 4)
        .frame(maxWidth: .infinity, alignment: .leading)
        .background(LioTheme.surfaceSunken)
        // A gap above the glass composer: flush against it, Retry's 44pt target touched the glass and the contrast
        // audit measured it there (it is 14:1 on screen).
        .padding(.bottom, 8)
    }

    private var currentComposerAccountID: String? {
        guard session?.available != false, toolsSessionIsCurrent() else { return nil }
        if let messageDirectory {
            return LioStageBannerDismissals.scope(for: messageDirectory)
        }
        if let tripHomeStore {
            return tripHomeStore.id.uuidString
        }
        return session?.revision.uuidString
    }

    private var attachComposerChipHandler: LioAttachContextChipAction {
        LioAttachContextChipAction { chip in
            guard contextChipStore.attach(chip, currentAccountID: currentComposerAccountID) else { return }
            focusesAskedDraft = true
            tab = .chat
        }
    }

    private var currentTripCity: String? {
        if let journeySnapshot = currentJourneyStore?.visibleSnapshot {
            let resolved = LioTripsTodayProjection.resolveCity(
                journeySnapshot: journeySnapshot,
                plan: tripHomePlans.first,
                profileCityID: tripHomeModel.profile?.cityID,
                todayDayNumber: nil,
                language: .english
            )
            if let id = resolved.id { return id }
        }
        let snapshot = tripHomeModel.storeID == tripHomeStore?.id ? LioTripHomeStore.Snapshot(
            profile: tripHomeModel.profile,
            ticks: tripHomeModel.ticks,
            endedPlanIDs: Array(tripHomeModel.endedPlanIDs)
        ) : nil
        let profile = LioTravelProfile.aggregate(
            tripHome: snapshot,
            plans: tripHomePlans,
            nationality: nil,
            hotel: returnHotelModel.hotel,
            showCard: nil,
            today: LioTripDay(date: .now)
        )
        return profile.city?.nameEN ?? profile.city?.id
    }

    private var currentMyCardsSources: LioMyCardsSources? {
        guard session?.available != false, toolsSessionIsCurrent() else { return nil }
        guard let owner = hostPages?.profile?.owner else { return nil }
        let ownerKey = "\(owner.environment.uuidString)/\(owner.account.uuidString)"
        let resolvedRoadbook = roadbookDirectory ?? messageDirectory.map {
            LioAccountFolders.roadbooks(inMessageDirectory: $0)
        }
        return LioMyCardsSources.resolve(
            explicit: nil,
            roadbookDirectory: resolvedRoadbook,
            ownerKey: ownerKey,
            currentCity: currentTripCity,
            isCurrent: toolsSessionIsCurrent
        )
    }

    private var savePhraseHandler: LioSavePhraseAction? {
        LioMyCardsPhraseSaver.action(
            featureEnabled: LioMyCardsFeature.enabledInBuild,
            messageDirectory: messageDirectory ?? LioReturnHotelTools.messageDirectory(roadbookDirectory: roadbookDirectory),
            hostHandler: hostSavePhrase,
            isSessionValid: { session?.available != false && toolsSessionIsCurrent() }
        )
    }

    private struct ComposerTripSyncKey: Equatable {
        let accountID: String?
        let storeID: UUID?
        let tab: LioTab
        let active: Bool
        let planIDs: [String]
        let journeyID: String?
        let journeyTripID: String?
    }

    private func syncComposerTripState() {
        contextChipStore.syncAccount(to: currentComposerAccountID)
        let journeyHasTrip = currentJourneyStore?.visibleSnapshot?.journey != nil
        guard let tripHomeStore else {
            contextChipStore.syncTripState(hasActiveTrip: journeyHasTrip || !savedPlans.plans.isEmpty, endedPlanIDs: [])
            return
        }
        guard tripHomeStore.current, tripHomeModel.storeID == tripHomeStore.id else { return }
        tripHomeModel.reload()
        let ended = tripHomeModel.endedPlanIDs
        let activePlans = tripHomePlans.filter { !ended.contains($0.tripID) }
        contextChipStore.syncTripState(
            hasActiveTrip: journeyHasTrip || tripHomeModel.profile != nil || !activePlans.isEmpty,
            endedPlanIDs: ended
        )
    }

    /// The Ask Lio composer (2026-12-07): one flat clear-glass capsule above the tab bar, with the same outer edges.
    private var composer: some View {
        let owner = conversation
        let activeAccountID = currentComposerAccountID
        let visibleChip = contextChipStore.visibleChip(forAccountID: activeAccountID)
        let placeholder = language.text("Ask Lio…", "问 Lio…")
        let empty = draft.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty
        let canSend = !selectedBlank && !empty && conversation.pending == nil && !settingsOpen && consent.allowsAIProcessing
        let showsJump = !showsAttachments && scrollFollowState.showsPill(hasMessages: !conversation.turns.isEmpty)
        let sendAnimation = LioTheme.Motion.animation(.spring(response: 0.28, dampingFraction: 0.72), reduceMotion: reduceMotion)
        let tripSyncKey = ComposerTripSyncKey(
            accountID: activeAccountID,
            storeID: tripHomeStore?.id,
            tab: tab,
            active: scenePhase == .active,
            planIDs: tripHomePlans.map(\.tripID),
            journeyID: currentJourneyStore?.visibleSnapshot?.journey?.journeyID,
            journeyTripID: currentJourneyStore?.visibleSnapshot?.trip?.tripID
        )
        return VStack(alignment: .leading, spacing: LioTheme.Spacing.xs) {
            if let visibleChip {
                LioComposerContextChipBar(chip: visibleChip, language: language) {
                    contextChipStore.remove()
                }
                .transition(.opacity)
            }
            HStack(alignment: .bottom, spacing: 0) {
                composerAttachmentButton
                TextField(placeholder, text: Binding(get: { draft }, set: {
                    if conversation === owner { setDraft($0) }
                }),
                          prompt: Text(placeholder).foregroundStyle(LioGlassPalette.muted), axis: .vertical)
                    .font(.body)
                    .foregroundStyle(LioTheme.ink)
                    .tint(LioGlassPalette.selected)
                    // Scroll longer drafts inside the field when the keyboard leaves little vertical space.
                    .lineLimit(1...(typing && (dynamicTypeSize.isAccessibilitySize || verticalSize == .compact) ? 2 : 5))
                    .padding(.vertical, 8)
                    .frame(minHeight: 44)
                    .padding(.leading, 4)
                    .padding(.trailing, 4)
                    .contentShape(Rectangle())
                    .focused($typing)
                    .task(id: focusesAskedDraft) {
                        guard focusesAskedDraft, tab == .chat, scenePhase == .active else { return }
                        await Task.yield()
                        guard !Task.isCancelled, tab == .chat, scenePhase == .active else { return }
                        typing = true
                        focusesAskedDraft = false
                    }
                    .accessibilityIdentifier("lio.composer")
                if empty {
                    keyboardButton
                } else {
                    Button {
                        let outgoing = contextChipStore.composedMessage(
                            draft: draft,
                            language: language,
                            currentAccountID: currentComposerAccountID
                        )
                        if let continuity = chatLibrary?.continuity {
                            continuity.withPositionChange {
                                if sendQuestion(outgoing) {
                                    setDraft("")
                                    contextChipStore.remove()
                                }
                            }
                        } else if sendQuestion(outgoing) {
                            setDraft("")
                            contextChipStore.remove()
                        }
                    } label: {
                        composerRing(filled: canSend, vermilion: canSend) {
                            composerSendSymbol(canSend: canSend)
                        }
                    }
                    .disabled(!canSend)
                    .buttonStyle(ComposerSendStyle())
                    .animation(sendAnimation, value: canSend)
                    .accessibilityLabel(language.text("Send", "发送"))
                    .accessibilityIdentifier("lio.send")
                }
            }
            .padding(.horizontal, LioGlassMetrics.ringInset - 22)
            .padding(.vertical, (LioGlassMetrics.composerHeight - 44) / 2)
            .lioFloatingSurface(RoundedRectangle(cornerRadius: LioGlassMetrics.composerHeight / 2, style: .continuous),
                                style: .clear)
        }
        .overlay(alignment: .topLeading) {
            if showsAttachments {
                Color.clear
                    .frame(height: 0)
                    .overlay(alignment: .bottomLeading) {
                        Color.clear
                            .frame(width: 248, height: composerMenuMaxHeight)
                            .overlay(alignment: .bottomLeading) {
                                composerAttachmentMenu
                            }
                            .padding(.bottom, LioTheme.Spacing.sm)
                    }
                    .transition(reduceMotion
                        ? .opacity
                        : .scale(scale: 0.90, anchor: .bottomLeading).combined(with: .opacity))
            }
        }
        .lioFloatingGroup()
        .onChange(of: canSend) { wasReady, isReady in
            if !wasReady && isReady && !reduceMotion {
                sendBounceCount += 1
            }
        }
        .onChange(of: activeAccountID, initial: true) { _, next in
            contextChipStore.syncAccount(to: next)
        }
        .onChange(of: typing) { _, isTyping in
            if isTyping && showsAttachments {
                withAnimation(sendAnimation) { showsAttachments = false }
            }
        }
        .onChange(of: settingsOpen) { _, open in
            if open && showsAttachments { showsAttachments = false }
        }
        .onChange(of: tab) { _, next in
            if next != .chat && showsAttachments { showsAttachments = false }
        }
        .task(id: tripSyncKey) {
            syncComposerTripState()
        }
        .overlay(alignment: .topTrailing) {
            if showsJump {
                ZStack {
                    LioScrollToBottomPill(
                        unreadCount: scrollFollowState.unreadCount,
                        language: language,
                        accessibilityIdentifier: "lio.jumpToLatest",
                        action: { jumpRequest += 1 }
                    )
                }
                .accessibilityElement(children: .contain)
                .accessibilityIdentifier(LioScrollToBottomMetrics.defaultIdentifier)
                .offset(y: -(LioScrollToBottomMetrics.diameter + LioTheme.Spacing.sm))
                .transition(reduceMotion
                    ? .opacity
                    : .scale(scale: 0.85, anchor: .bottomTrailing).combined(with: .opacity))
            }
        }
        .animation(LioScrollToBottomMetrics.presentationAnimation(reduceMotion: reduceMotion), value: showsJump)
        .animation(sendAnimation, value: showsAttachments)
        .frame(maxWidth: LioGlassMetrics.maxBarWidth)
        .padding(.horizontal, LioGlassMetrics.edge)
        .padding(.top, LioTheme.Spacing.xs)
        // The chat is always a tab: the band its tab reserves already ends 12pt above the floating bar.
        .padding(.bottom, typing ? LioTheme.Spacing.xs : 0)
        .frame(maxWidth: .infinity)
    }

    // The unfilled ring denotes disabled. PlainButtonStyle also dims the arrow against the glass.
    private struct ComposerSendStyle: ButtonStyle {
        func makeBody(configuration: Configuration) -> some View {
            configuration.label.opacity(configuration.isPressed ? 0.8 : 1)
        }
    }

    /// A 31pt thin ring (or a filled vermilion circle for Send) inside a 44pt touch target.
    private func composerRing<Content: View>(filled: Bool = false,
                                            vermilion: Bool = false,
                                            activeTint: Bool = false,
                                            @ViewBuilder content: () -> Content) -> some View {
        let fill: Color = if filled {
            vermilion ? LioTheme.vermilion : LioGlassPalette.selected
        } else if activeTint {
            LioGlassPalette.ringActive
        } else {
            .clear
        }
        return content()
            .frame(width: LioGlassMetrics.ring, height: LioGlassMetrics.ring)
            .background {
                Circle().fill(fill)
            }
            .overlay {
                Circle().stroke(LioGlassPalette.ring, lineWidth: LioGlassMetrics.ringLine)
                    .opacity(filled || activeTint ? 0 : 1)
            }
            .frame(width: 44, height: 44)
            .contentShape(Rectangle())
    }

    @ViewBuilder
    private func composerSendSymbol(canSend: Bool) -> some View {
        let icon = Image(systemName: "arrow.up")
            .font(.system(size: 15, weight: .semibold))
            .foregroundStyle(canSend ? LioTheme.onVermilion : LioGlassPalette.muted)
        if reduceMotion {
            icon
        } else {
            icon.symbolEffect(.bounce, value: sendBounceCount)
        }
    }

    @ViewBuilder
    private var composerAttachmentButton: some View {
        let toggleAnimation = LioTheme.Motion.animation(.spring(response: 0.28, dampingFraction: 0.76), reduceMotion: reduceMotion)
        Button {
            haptics.play(.selection)
            typing = false
            withAnimation(toggleAnimation) {
                showsAttachments.toggle()
            }
        } label: {
            composerRing(activeTint: showsAttachments) {
                Image(systemName: "plus")
                    .font(.system(size: 15, weight: .medium))
                    .foregroundStyle(LioGlassPalette.ink)
                    .rotationEffect(.degrees(showsAttachments && !reduceMotion ? 45 : 0))
            }
        }
        .buttonStyle(.plain)
        .disabled(!consent.allowsAIProcessing || settingsOpen)
        .accessibilityLabel(language.text("Quick actions", "快捷操作"))
        .accessibilityValue(showsAttachments ? language.text("Expanded", "已展开") : language.text("Collapsed", "已收起"))
        .accessibilityIdentifier("lio.chat.attachments")
    }

    private var composerMenuItems: [(id: String, title: String, symbol: String, action: () -> Void)] {
        var items: [(id: String, title: String, symbol: String, action: () -> Void)] = [
            (
                id: "plan",
                title: language.text("Plan my day", "帮我排一天行程"),
                symbol: "calendar.badge.plus",
                action: {
                    setDraft(language.text("Plan a relaxed day in ", "帮我安排一天轻松的行程："))
                    typing = true
                }
            ),
            (
                id: "food",
                title: language.text("Find food nearby", "找附近美食"),
                symbol: "fork.knife",
                action: {
                    setDraft(language.text("Good food near ", "附近有什么好吃的："))
                    typing = true
                }
            ),
            (
                id: "phrase",
                title: language.text("Phrase for locals", "翻译给当地人看"),
                symbol: "text.bubble",
                action: {
                    setDraft(language.text("How do I ask a local in Chinese: ", "用中文怎么问当地人："))
                    typing = true
                }
            )
        ]
        let quickTools: [(LioTool, String, String)] = [
            (.translation, language.text("Translate", "翻译"), "bubble.left.and.text.bubble.right"),
            (.currency, language.text("Currency", "汇率"), "yensign.circle"),
            (.metro, language.text("Metro", "地铁"), "tram.fill"),
            (.taxi, language.ride("Ride there", "打车"), "car.fill")
        ]
        let routable = chatRoutableTools
        for (tool, title, symbol) in quickTools where routable.contains(tool) {
            items.append((
                id: tool.rawValue,
                title: title,
                symbol: symbol,
                action: {
                    if let route = LioRoute(tool: tool) {
                        _ = router.open(route)
                    }
                }
            ))
        }
        return items
    }

    private var composerMenuMaxHeight: CGFloat {
        verticalSize == .compact ? 220 : 340
    }

    @ViewBuilder
    private var composerAttachmentMenu: some View {
        let shape = RoundedRectangle(cornerRadius: LioGlassMetrics.menuCorner, style: .continuous)
        let menuList = VStack(alignment: .leading, spacing: 2) {
            ForEach(composerMenuItems, id: \.id) { item in
                Button {
                    haptics.play(.lightTap)
                    showsAttachments = false
                    item.action()
                } label: {
                    HStack(spacing: LioTheme.Spacing.sm) {
                        Image(systemName: item.symbol)
                            .font(.subheadline.weight(.medium))
                            .foregroundStyle(LioTheme.vermilion)
                            .frame(width: 22)
                            .accessibilityHidden(true)
                        Text(verbatim: item.title)
                            .font(.subheadline.weight(.medium))
                            .foregroundStyle(LioTheme.ink)
                            .fixedSize(horizontal: false, vertical: true)
                        Spacer(minLength: LioTheme.Spacing.xs)
                    }
                    .padding(.horizontal, LioTheme.Spacing.md)
                    .frame(minHeight: 44, alignment: .leading)
                    .contentShape(Rectangle())
                }
                .buttonStyle(.plain)
                .accessibilityIdentifier("lio.chat.attachments.\(item.id)")
            }
        }
        .padding(.vertical, LioTheme.Spacing.xs)

        let menu = ViewThatFits(in: .vertical) {
            menuList
            ScrollView {
                menuList
            }
            .scrollIndicators(.visible)
        }
        .frame(width: 248, alignment: .leading)
        .clipShape(shape)
        .accessibilityElement(children: .contain)
        .accessibilityIdentifier("lio.chat.attachments.menu")

        if reduceTransparency {
            menu
                .background(LioGlassPalette.solid, in: shape)
                .overlay {
                    shape.strokeBorder(LioGlassPalette.ring, lineWidth: 0.75)
                        .allowsHitTesting(false)
                        .accessibilityHidden(true)
                }
        } else if #available(iOS 26, *) {
            menu
                .glassEffect(.regular.tint(LioGlassPalette.tint).interactive(), in: shape)
        } else {
            menu
                .background(.ultraThinMaterial, in: shape)
                .overlay {
                    shape.strokeBorder(LioGlassPalette.rimTop, lineWidth: 0.75)
                        .allowsHitTesting(false)
                        .accessibilityHidden(true)
                }
        }
    }

    private var keyboardButton: some View {
        Button {
            typing = true
        } label: {
            composerRing {
                Image(systemName: "keyboard")
                    .font(.system(size: 16, weight: .regular))
                    .foregroundStyle(LioGlassPalette.ink)
            }
        }
        .buttonStyle(.plain)
        .disabled(!consent.allowsAIProcessing || settingsOpen)
        .accessibilityLabel(language.text("Open keyboard", "打开键盘"))
        .accessibilityHint(language.text("To dictate, use the dictation key on your keyboard if available.",
                                         "如键盘上有听写键，轻点即可听写。"))
        .accessibilityIdentifier("lio.voice")
    }

    private func chooseMemory(_ choice: LioMemoryWire.Choice, tag: LioMemoryWire.Tag, turnID: Data,
                              client: LioMemoryActionsClient) async {
        guard !memoryBusy, !memoryPending, !handledTags.contains(tag), memoryGate == .show else { return }
        memoryBusy = true
        defer { memoryBusy = false }
        memoryNotice = nil
        memoryFeedback.removeValue(forKey: tag)
        do {
            if try client.hasPendingChoice() {
                memoryPending = true
                return
            }
            activeMemory = tag
            activeMemoryTurn = turnID
            finishMemoryChoice(try await client.choose(choice, tag: tag))
        } catch is CancellationError {
            return
        } catch {
            showMemoryFeedback(.saveUnavailable)
        }
    }

    /// The answer to the one-time question (#1999). It is saved on this device before it takes effect; the server is told
    /// by the write task. "Not now" is an answer too: the account has chosen, and nothing is asked again.
    private func answerMemoryQuestion(_ granted: Bool) {
        guard let consent, consent.setMemory(granted, isCurrent: toolsSessionIsCurrent) else {
            memoryNotice = LioMemoryConsentCopy.settingFailed(language)
            return
        }
        memoryNotice = nil
    }

    private func awaitMemoryChoice(_ client: LioMemoryActionsClient) async {
        while !Task.isCancelled {
            do {
                guard let state = try await client.reconcileChoice() else {
                    memoryPending = false
                    return
                }
                if state != .pending {
                    finishMemoryChoice(state)
                    return
                }
            } catch is CancellationError {
                return
            } catch {
                showMemoryFeedback(.readUnavailable)
            }
            do {
                try await Task.sleep(for: .seconds(5))
            } catch {
                return
            }
        }
    }

    private func finishMemoryChoice(_ state: LioMemoryActionsClient.State) {
        switch state {
        case .pending:
            memoryPending = true
            return
        case .remembered:
            showMemoryFeedback(.remembered)
        case .dismissed:
            memoryNotice = nil
        case .changed:
            showMemoryFeedback(.changed)
        }
        if let activeMemory { handledTags.insert(activeMemory) }
        activeMemory = nil
        activeMemoryTurn = nil
        memoryPending = false
        refreshRequest += 1
    }

    private func showMemoryFeedback(_ kind: LioMemoryFeedbackKind) {
        if let activeMemory, let activeMemoryTurn {
            memoryFeedback[activeMemory] = LioMemoryFeedback(tag: activeMemory, turnID: activeMemoryTurn, kind: kind)
            memoryNotice = nil
        } else {
            memoryNotice = kind.text(language)
        }
    }

    private func turnView(_ turn: LioTurn, scroll: ScrollViewProxy) -> some View {
        let owner = conversation
        return VStack(alignment: .leading, spacing: 10) {
            HStack(alignment: .top, spacing: 4) {
                Spacer(minLength: dynamicTypeSize.isAccessibilitySize ? 12 : 64)
                if !selectedBlank, turn.status == .failed(.notSent) || turn.status == .failed(.busy), consent.allowsAIProcessing {
                    Button {
                        if turn.id == conversation.turns.last?.id { scrollFollowState.jumpToBottom() }
                        conversation.resend(turn.id)
                        timing.start(turn.id, language: timingLanguage)
                        preparePendingQuestion()
                    } label: {
                        Image(systemName: "exclamationmark.circle.fill")
                            .foregroundStyle(LioTheme.danger)
                            .frame(width: 44, height: 44)
                    }
                    .buttonStyle(.plain)
                    .disabled(conversation.pending != nil)
                    .accessibilityLabel(language.text("Send again", "重新发送"))
                    .accessibilityIdentifier("lio.resend")
                }
                RunSelectableText(text: turn.question.text, color: LioTheme.ink, fitsContentWidth: true)
                    .fixedSize(horizontal: false, vertical: true)
                    .padding(.horizontal, 14)
                    .padding(.vertical, 10)
                    .background(LioTheme.surfaceSunken,
                                in: UnevenRoundedRectangle(topLeadingRadius: LioTheme.Radius.card, bottomLeadingRadius: LioTheme.Radius.card,
                                                           bottomTrailingRadius: LioTheme.Radius.tail, topTrailingRadius: LioTheme.Radius.card))
                    .accessibilityIdentifier("lio.question")
                    .lioEntrance(.rise, active: entering.contains(LioEntranceKey(turn: turn.id, part: .question))) {
                        entering.remove(LioEntranceKey(turn: turn.id, part: .question))
                    }
            }
            if case .failed = turn.status {
                EmptyView()
            } else if let display = turn.exploration {
                explorationReply(turn, display: display, scroll: scroll)
                if let trip = display.trip {
                    let plan = LioPlanSummary(trip)
                    let zoomID = redesignTripFlags[.unroll] ? turn.id : nil
                    LioPlanCard(plan: plan, language: language) {
                        planZoomSource = zoomID
                        planSheet = plan
                    }
                    .lioChatPlanZoomSource(zoomID, in: tripZoomNamespace, reduceMotion: reduceMotion)
                }
            } else if !turn.answer.isEmpty {
                let answerKey = LioEntranceKey(turn: turn.id, part: .answer)
                // #1727: with the build's flag on and the server's `split`, two bubbles cut at the first blank line.
                let parts = (answerLayoutOn && turn.layout == .split) ? LioAnswerParts(turn.answer) : LioAnswerParts(whole: turn.answer)
                let tailKey = LioEntranceKey(turn: turn.id, part: .answerTail)
                // #1991: the server's place ranges count the whole answer; each bubble gets its own.
                let spans = answerRichOn ? parts.places(turn.places) : (head: [], tail: [])
                let answerText: (String, [LioPlaceSpan], String, Bool, LioEntranceKey) -> LioStreamingText = { source, places, identifier, completes, key in
                    LioStreamingText(source: source, places: places, streaming: turn.status == .answering,
                                     animate: entering.contains(key), language: language,
                                     presentationActive: !settingsOpen && tab == .chat,
                                     identifier: identifier,
                                     onFirstVisible: {
                        guard conversation === owner, !settingsOpen else { return }
                        timing.mark(.firstText, turn.id)
                    }, onComplete: {
                        guard completes, conversation === owner, !settingsOpen else { return }
                        timing.mark(.finished, turn.id)
                        completedBodies.insert(turn.id)
                    }, onLayout: {
                        guard conversation === owner, scenePhase == .active, tab == .chat,
                              scrollFollowState.isFollowing, conversation.turns.last?.id == turn.id else { return }
                        scroll.scrollTo("lio.bottom", anchor: .bottom)
                    })
                }
                let quote = answerShown(turn) ? turn.answer : nil
                lioReply { placeHosted(spans.head) { answerText(parts.head, spans.head, "lio.answer", parts.tail == nil, answerKey) } }
                    .lioQuoteCardMenu(quote, language: language)
                    .lioEntrance(.fade, active: entering.contains(answerKey)) { entering.remove(answerKey) }
                if let tail = parts.tail {
                    lioReply(byline: false) { placeHosted(spans.tail) { answerText(tail, spans.tail, "lio.answer.2", true, tailKey) } }
                        .lioQuoteCardMenu(quote, language: language)
                        .lioEntrance(.fade, active: entering.contains(tailKey)) { entering.remove(tailKey) }
                }
                if answerRichOn, LioRedesignFlags.current[.placeImages] {
                    LioAnswerPlaceCards(spans: spans.head + spans.tail, language: language, finished: turn.status == .finished,
                                        animateImages: entering.contains(answerKey), addToTrip: placeAdder)
                }
                // #1993: the server's tool cards; a tap opens the card's tool with the card's parameters.
                if answerRichOn, turn.status == .finished, !turn.cards.isEmpty {
                    LioAnswerCards(cards: turn.cards, language: language, routable: chatRoutableTools,
                                   open: { openCard($0) })
                }
                // #2836: the new chain's catalogue cards.
                if answerRichOn, turn.status == .finished, !LioCatalogCard.renderableCards(turn.showCards).isEmpty {
                    LioCatalogCards(cards: turn.showCards, language: language, onSavePhrase: savePhraseHandler)
                }
                if turn.status == .finished, !turn.sources.isEmpty {
                    LioHarnessSourcesBadge(sources: turn.sources, language: language)
                }
                if turn.status == .finished, let note = turn.memoryNote {
                    LioMemoryNoteLine(note: note, language: language,
                                      open: savedMemory == nil ? nil : { showsMemoryNotePage = true })
                }
                if answerLayoutOn, turn.status == .finished, !(turn.followups.isEmpty && turn.chips.isEmpty) {
                    LioAnswerFollowups(actions: turn.followups, chips: turn.chips, open: { openFollowup($0) },
                                       ask: { chip in _ = sendQuestion(chip.label, chipTicket: chip.ticket) })
                }
            }
            messageStatus(turn)
            if conversation.pausedIDs.contains(turn.id) { pausedReadsRow }
            if answerShown(turn) {
                LioAnswerFooter(language: language, showsDisclosure: showsAIDisclosure, feedback: feedbackControl(turn))
                    .id(session?.revision)
                    .onAppear {
                        // Build 60 feedback (#2323): the footer appears after the answer has already been followed to
                        // the bottom, so its own height stayed under the message box. Follow once more for it.
                        guard LioAnswerFooterFollow.shouldFollow(follows: scrollFollowState.isFollowing, isLatest: conversation.turns.last?.id == turn.id,
                                                                 exploration: turn.exploration != nil, onChat: tab == .chat,
                                                                 active: scenePhase == .active) else { return }
                        scroll.scrollTo("lio.bottom", anchor: .bottom)
                    }
            }
            if let memoryActions {
                if memoryGate == .ask, turn.id == memoryAskTurnID {
                    LioMemoryConsentCard(language: language,
                                         turnOn: { answerMemoryQuestion(true) },
                                         notNow: { answerMemoryQuestion(false) })
                }
                ForEach(memoryGate == .show ? visibleMemoryTags(turn) : []) { tag in
                    memorySuggestion(tag, turnID: turn.id, client: memoryActions)
                        .lioEntrance(.rise, active: entering.contains(LioEntranceKey(turn: turn.id, part: .memory))
                            && !seenMemoryTags.contains(tag) && scenePhase == .active)
                        .onAppear { if conversation === owner { seenMemoryTags.insert(tag) } }
                }
                ForEach(memoryFeedback.values.filter {
                    $0.turnID == turn.id && ($0.kind.replacesPrompt || !turn.memoryTags.contains($0.tag))
                }.sorted { $0.tag.id < $1.tag.id }) { feedback in
                    LioMemoryFeedbackView(feedback: feedback, language: language) {
                        memoryFeedback.removeValue(forKey: feedback.tag)
                    }
                    .transition(.opacity)
                }
                .animation(LioTheme.Motion.animation(LioTheme.Motion.change, reduceMotion: reduceMotion),
                           value: memoryFeedback.count)
            }
            if let itinerary = turn.itinerary {
                let entrance = LioEntranceKey(turn: turn.id, part: .card)
                let fresh = entering.contains(entrance)
                let card = LioTripCard(turnID: turn.id, itinerary: itinerary)
                let isLatest = card == latestTripCard
                let current = isLatest ? tripPlan?.current(in: card) : nil
                if !fresh || cardBodyReady(turn) {
                    LioResultEntrance(fresh: fresh, presentationActive: !settingsOpen && tab == .chat, onShown: {
                        guard conversation === owner else { return }
                        entering.remove(entrance)
                        if scenePhase == .active, !settingsOpen, tab == .chat {
                            savedCelebrations += 1
                            if scrollFollowState.isFollowing, conversation.turns.last?.id == turn.id { scroll.scrollTo("lio.bottom", anchor: .bottom) }
                        }
                    }) { celebrate in
                        let existingCard = LioItineraryCard(itinerary: current ?? itinerary, language: language, celebrate: celebrate) {
                            if tripLibrary != nil { tripPath = [LioTripRoute(id: itinerary.id, visit: UUID())] }
                            showsAllTrips = true
                            tab = .trips
                        } actions: {
                            if isLatest, let tripPlan {
                                if current != nil, let target = tripPlan.target {
                                    Button(language.text("Undo", "撤销")) {
                                        Task {
                                            guard latestTripCard == card, conversation.pending == nil else { return }
                                            await tripPlan.undo(target)
                                        }
                                    }
                                    .buttonStyle(.bordered)
                                    .disabled(tripPlan.busy || tripPlan.pending || conversation.pending != nil || scenePhase != .active)
                                    .accessibilityIdentifier("lio.chat.trip.undo")
                                }
                                if tripPlan.pending {
                                    Text(language.text("Waiting for the trip to update…", "正在等行程更新…"))
                                        .font(.footnote)
                                }
                                if let notice = tripPlan.notice {
                                    Text(notice.text(language)).font(.footnote)
                                }
                            }
                        }
                        LioChatTripCard(title: itinerary.title, days: itinerary.days.count,
                                        dates: itinerary.days.compactMap(\.date), language: language,
                                        animateSeal: fresh && celebrate) {
                            existingCard
                        }
                    }
                }
            }
        }
    }

    @ViewBuilder
    private func explorationReply(_ turn: LioTurn, display: LioExplorationDisplay, scroll: ScrollViewProxy) -> some View {
        let presentation = display.presentation
        if !presentation.segments.isEmpty || !presentation.profile.isEmpty || !presentation.notices.isEmpty
            || !presentation.exits.isEmpty || !presentation.answer.isEmpty || !display.questions.isEmpty {
            let owner = conversation
            let questions = Binding<LioQuestionDraft> {
                var value = questionDrafts[turn.id] ?? display.draft()
                value.apply(messageID: display.messageID, questions: display.questions)
                return value
            } set: { value in
                if conversation === owner { questionDrafts[turn.id] = value }
            }
            LioExplorationReplyView(presentation: presentation, questions: questions, language: language,
                                    canSend: canRespond(to: turn.id, in: owner), offersQuoteCard: answerShown(turn),
                                    editProfile: { entry in
                guard canRespond(to: turn.id, in: owner) else { return }
                profileEdit = ProfileEdit(owner: owner, turnID: turn.id, entry: entry)
            }) { text in
                guard canRespond(to: turn.id, in: owner) else { return }
                _ = sendQuestion(text)
            }
            .accessibilityIdentifier("lio.exploration.\(display.messageID)")
            .id(LioEntranceKey(turn: turn.id, part: .answer))
            .onChange(of: display, initial: true) { _, value in
                guard conversation === owner else { return }
                var selection = questionDrafts[turn.id] ?? value.draft()
                selection.apply(messageID: value.messageID, questions: value.questions)
                questionDrafts[turn.id] = selection
                if !value.presentation.segments.isEmpty || !value.presentation.answer.isEmpty {
                    recordExplorationBody(turn, presentation: value.presentation)
                    if scrollFollowState.isFollowing, owner.turns.last?.id == turn.id { followReply(turn, scroll: scroll) }
                }
            }
            .onChange(of: turn.status) { _, _ in
                guard conversation === owner else { return }
                recordExplorationBody(turn, presentation: presentation)
            }
        }
    }

    private func recordExplorationBody(_ turn: LioTurn, presentation: LioExplorationPresentation) {
        guard !presentation.segments.isEmpty || !presentation.answer.isEmpty else { return }
        timing.mark(.firstText, turn.id)
        // This renderer exposes the admitted body at once. #913's segment pacing will own completion later.
        if turn.status == .finished { timing.mark(.finished, turn.id) }
    }

    private func followReply(_ turn: LioTurn, scroll: ScrollViewProxy) {
        if turn.exploration != nil {
            scroll.scrollTo(LioEntranceKey(turn: turn.id, part: .answer), anchor: .top)
        } else {
            scroll.scrollTo("lio.bottom", anchor: .bottom)
        }
    }

    private func canRespond(to turnID: Data, in owner: LioConversation) -> Bool {
        conversation === owner && conversation.turns.last?.id == turnID && canRespondToChat
    }

    /// #1753: a finished answer whose text has fully appeared (failed and empty turns have none).
    private func answerShown(_ turn: LioTurn) -> Bool {
        guard turn.status == .finished, turn.exploration != nil || !turn.answer.isEmpty else { return false }
        return cardBodyReady(turn)
    }

    /// #1753: the feedback control for a shown answer, when the build has it.
    private func feedbackControl(_ turn: LioTurn) -> LioAnswerFooter.Feedback? {
        guard answerFeedback != nil else { return nil }
        let id = turn.id, messageID = turn.question.messageID
        return LioAnswerFooter.Feedback(phase: feedbackPhases[id] ?? .ready, enabled: !feedbackBusy, notHelpful: {
            sendFeedback(.notHelpful, turnID: id, messageID: messageID)
        }, addDetails: {
            guard !feedbackBusy, feedbackPhases[id] == .sent else { return }
            feedbackDetails = FeedbackDetails(id: id, messageID: messageID)
        }, retry: {
            guard case .notSent(let step) = feedbackPhases[id] else { return }
            sendFeedback(step, turnID: id, messageID: messageID, retry: true)
        }, retryText: feedbackRetryText(id), review: pendingFeedback?.isEmpty == true ? nil : {
            guard !feedbackBusy, toolsSessionIsCurrent(), !chatControlsSuspended else { return }
            feedbackRecoveryResult = nil
            showsPendingFeedback = true
        })
    }

    /// #1991: the bubble's words are tappable places when the build asks for them; otherwise the text as it was.
    @ViewBuilder
    private func placeHosted<Content: View>(_ spans: [LioPlaceSpan], @ViewBuilder _ content: () -> Content) -> some View {
        if answerRichOn {
            LioPlaceMentionHost(spans: spans, language: language, addToTrip: placeAdder, content: content)
        } else {
            content()
        }
    }

    /// "Add to trip" on a place card: the trip canvas's "Want to go" list of the current plan, only when the canvas
    /// is on in this build (`G2CTripCanvasEnabled`) and the phone has a trip folder.
    private var placeAdder: (@MainActor @Sendable (LioPlace) -> LioPlaceTripAdd)? {
        LioPlaceTripAdd.adder(canvasOn: LioTripCanvasFeature.enabledInBuild, store: LioTripCanvasStore(tripHome: tripHomeStore),
                              plans: tripHomePlans)
    }

    /// #2004, #2005: "Add to trip" in Stay and Explore, the same add as the place card's.
    private var toolsPlaceAdder: (@MainActor (LioPlace) -> Bool)? {
        LioPlaceTripAdd.toolAdder(canvasOn: LioTripCanvasFeature.enabledInBuild, store: LioTripCanvasStore(tripHome: tripHomeStore),
                                  plans: tripHomePlans)
    }

    private var tripSuggestionTools: (@MainActor () -> Set<LioTool>)? {
        guard LioRedesignFlags.current[.tripHome] else { return nil }
        return { chatRoutableTools }
    }

    /// The tools a card or a button can open from the chat: the router must show the Tools tab, and this build must show
    /// the tool with the services the chat has (the same rule as the Tools tab's own cards).
    private var chatRoutableTools: Set<LioTool> {
        guard router.toolsShown else { return [] }
        var context = LioToolContext(language: language)
        context.currencyRelay = currencyRelay
        context.taxiEntry = taxiEntry
        context.nearbyService = nearbyService
        context.hotelFinder = hotelRelay.map { .internalBeta(relay: $0) }
        context.menuService = menuService
        return Set(LioToolCatalog.visible(context.availability()))
    }

    /// #1993: a card opens its tool through the router; if the router will not, the same "not in this version" notice.
    private func openCard(_ route: LioRoute) {
        if !router.open(route) { followupUnavailable = true }
    }

    /// #1727: a server button opens its tool through the router; a tool this build does not have says so.
    private func openFollowup(_ action: LioTimelineWire.Followup) {
        guard let route = LioRoute(tool: LioTool(action.tool), parameters: action.parameters), router.open(route) else {
            followupUnavailable = true
            return
        }
    }

    private var feedbackBusy: Bool { recoveringFeedback || feedbackPhases.values.contains { $0.isSending } }

    private func feedbackRetryText(_ id: Data) -> String? {
        guard case .notSent(let step) = feedbackPhases[id] else { return nil }
        return feedbackTexts[id]?[step]
    }

    private var feedbackRefresh: FeedbackRefresh {
        FeedbackRefresh(host: answerFeedback.map(ObjectIdentifier.init), revision: session?.revision,
                        active: scenePhase == .active && !chatControlsSuspended, busy: feedbackBusy)
    }

    private func refreshPendingFeedback() async {
        guard let answerFeedback, feedbackRefresh.active, toolsSessionIsCurrent() else {
            pendingFeedback = []
            showsPendingFeedback = false
            return
        }
        guard !feedbackBusy else { return }
        let lines = await answerFeedback.pendingFeedback()
        guard !Task.isCancelled, toolsSessionIsCurrent(), !feedbackBusy else { return }
        pendingFeedback = lines
    }

    private func feedbackTurn(_ messageID: String) -> LioTurn? {
        conversation.turns.first { $0.question.messageID.utf8.elementsEqual(messageID.utf8) }
    }

    private func recoverFeedback(_ line: LioPendingFeedback) {
        guard feedbackRefresh.active, !feedbackBusy, toolsSessionIsCurrent(), showsPendingFeedback,
              pendingFeedback?.contains(where: { $0 === line }) == true else { return }
        recoveringFeedback = true
        Task { @MainActor in
            defer { recoveringFeedback = false }
            guard toolsSessionIsCurrent() else { return }
            let outcome = await line.confirm()
            guard toolsSessionIsCurrent() else { return }
            feedbackRecoveryResult = outcome
            guard outcome == .sent else { return }
            feedbackLedger.record(messageID: line.messageID, text: line.text)
            guard let turn = feedbackTurn(line.messageID) else { return }
            let report = line.text == LioAnswerFeedbackFeature.problem(.english)
                || line.text == LioAnswerFeedbackFeature.problem(.chinese)
            feedbackPhases[turn.id] = report ? .sent : .detailsSent
        }
    }

    private func sendFeedback(_ step: LioAnswerFeedbackStep, turnID: Data, messageID: String,
                              details: String? = nil, retry: Bool = false) {
        guard let answerFeedback, !feedbackBusy, !chatControlsSuspended, toolsSessionIsCurrent(),
              conversation.turns.contains(where: { $0.id == turnID && $0.question.messageID.utf8.elementsEqual(messageID.utf8) }) else { return }
        let ledger = feedbackLedger
        answerFeedback.onLineConfirmed = { messageID, text in ledger.record(messageID: messageID, text: text) }
        let text: String
        if retry {
            guard let first = feedbackTexts[turnID]?[step] else { return }
            text = first
        } else {
            text = step == .notHelpful ? LioAnswerFeedbackFeature.problem(language) : (details ?? "")
            feedbackTexts[turnID, default: [:]][step] = text
        }
        if ledger.contains(messageID: messageID, text: text) {
            feedbackPhases[turnID] = LioAnswerFeedbackPhase(.sent, after: step)
            return
        }
        feedbackPhases[turnID] = .sending(step)
        Task { @MainActor in
            let outcome: LioAnswerFeedbackOutcome
            if retry {
                outcome = await answerFeedback.retry(step, messageID: messageID, text: text)
            } else if step == .notHelpful {
                outcome = await answerFeedback.notHelpful(messageID: messageID, problem: text)
            } else {
                outcome = await answerFeedback.addDetails(messageID: messageID, text: text)
            }
            if outcome == .sent { ledger.record(messageID: messageID, text: text) }
            feedbackPhases[turnID] = LioAnswerFeedbackPhase(outcome, after: step)
        }
    }

    private func cardBodyReady(_ turn: LioTurn) -> Bool {
        switch turn.status {
        // Native4's separate segment renderer does not use this pacing callback yet.
        // Keep its saved cards visible until #933 wires that renderer's completion.
        case .finished: turn.exploration != nil || turn.answer.isEmpty || completedBodies.contains(turn.id)
        case .failed: true
        case .thinking, .working, .answering: false
        }
    }

    private func memorySuggestion(_ tag: LioMemoryWire.Tag, turnID: Data,
                                  client: LioMemoryActionsClient) -> some View {
        LioMemoryConfirmation(text: tag.text, language: language, disabled: memoryBusy || memoryPending,
                              waiting: memoryPending && activeMemory == tag,
                              notice: memoryFeedback[tag]?.kind.text(language),
                              remember: { Task { await chooseMemory(.remember, tag: tag, turnID: turnID, client: client) } },
                              dismiss: { Task { await chooseMemory(.dismiss, tag: tag, turnID: turnID, client: client) } })
    }

    private var problemNotesSheet: some View {
        ScrollView {
            VStack(alignment: .leading, spacing: LioTheme.Spacing.md) {
                Button { showsProblemNotes = false } label: {
                    Text(language.text("Done", "完成"))
                        .foregroundStyle(LioTheme.ink)
                        .frame(minWidth: 44, minHeight: 44)
                }
                .buttonStyle(.plain)
                .frame(maxWidth: .infinity, alignment: .trailing)
                .accessibilityIdentifier("lio.problems.done")
                LioProblemNotesSection(language: language, notes: .shared)
            }
            .frame(maxWidth: 480, alignment: .leading)
            .padding(24)
            .frame(maxWidth: .infinity)
        }
        .background(LioTheme.paper)
    }

    private func readFailureMessage(_ failure: LioRequestProblem) -> some View {
        let canReconnect = failure.needsReconnect && reconnect != nil
        return VStack(alignment: .leading, spacing: LioTheme.Spacing.xs) {
            RunReadableText(text: failure.message(language), color: LioTheme.ink)
                .accessibilityIdentifier("lio.read.failure")
            RunReadableText(text: failure.nextStep(language), color: LioTheme.inkSecondary)
            Button {
                if canReconnect { reconnect?() }
                else { refreshRequest += 1 }
            } label: {
                Text(canReconnect ? language.text("Reconnect", "重新连接") : language.text("Try reading again", "再次查看"))
                    .foregroundStyle(LioTheme.ink)
                    .frame(minHeight: 44)
            }
            .disabled(scenePhase != .active || (conversation.pending != nil && !canReconnect))
            .accessibilityIdentifier("lio.read.retry")
            Button { showsProblemNotes = true } label: {
                Text(language.text("View problem notes", "查看问题记录"))
                    .foregroundStyle(LioTheme.inkSecondary)
                    .frame(minHeight: 44)
            }
            .accessibilityIdentifier("lio.read.problems")
        }
    }

    /// #2632: automatic reads of this answer stopped after a long time without any progress (or a message that never showed);
    /// reading again is the person's call.
    private var pausedReadsRow: some View {
        VStack(alignment: .leading, spacing: LioTheme.Spacing.xs) {
            Text(language.text("No progress for a while. Auto-refresh paused.", "很久没有新进展，已暂停自动刷新。"))
                .font(.footnote)
                .foregroundStyle(LioTheme.inkSecondary)
            Button {
                conversation.resumePausedReads()
                refreshRequest += 1
            } label: {
                Text(language.text("Tap to refresh", "点此刷新"))
                    .foregroundStyle(LioTheme.ink)
                    .frame(minHeight: 44, alignment: .leading)
                    .contentShape(Rectangle())
            }
            .buttonStyle(.bordered)
            .disabled(scenePhase != .active || conversation.pending != nil)
            .accessibilityIdentifier("lio.paused.refresh")
        }
        .accessibilityIdentifier("lio.paused")
    }

    @ViewBuilder
    private func messageStatus(_ turn: LioTurn) -> some View {
        switch turn.status {
        case .working(.queued):
            Text(language.text("It’s busy right now. You’re in the queue.", "人有点多，正在排队"))
                .font(.footnote)
                .foregroundStyle(LioTheme.inkSecondary)
                .accessibilityIdentifier("lio.queued")
        case .thinking, .working:
            let input = LioThinkingInput(turn.exploration?.progress)
            LioThinkingIndicator(since: timing.indicatorStart(turn.id), progress: input.progress, planningDays: input.planningDays,
                                 language: language, onVisible: { timing.mark(.indicator, turn.id) },
                                 redesignCategory: LioThinkingCategory(status: turn.status))
        case .failed(let failure):
            if let readFailure = turn.readFailure {
                readFailureMessage(readFailure)
            } else {
            let message = switch failure {
            case .notSent: language.text("Message couldn’t be sent. Check your connection and tap to try again.",
                                         "消息没发出去。检查网络后，点感叹号重发。")
            case .busy: language.text("It’s still busy. The message wasn’t sent; tap to try again.",
                                      "人还是有点多，消息没发出去。点感叹号再试一次。")
            case .invalidInput: language.text("This message couldn’t be sent. Please try a different message.",
                                              "这条消息没发出去，请换个说法再试。")
            case .dailyLimit: language.text("You’ve used all your questions for today. Try again tomorrow.",
                                            "今天的问题额度已用完，明天再来聊吧。")
            case .serviceLimit: language.text("Lio couldn’t finish this request within the current limit.",
                                              "这次没能在限额内答完。")
            case .unfinished: language.text("I couldn’t finish this one.", "这次没答完。")
            case .waiting: language.text("I don’t have an answer for this yet.", "这条消息暂时还没有回答。")
            // #2317: the server's failed row (a run that ended unknown with nothing shown reads the same).
            case .unavailable where turn.fromTimeline: LioAskAgainDraft.message(language)
            case .unavailable: language.text("Chat isn’t available right now.", "现在暂时不能聊天。")
            }
            Text(message)
                .font(.footnote)
                .foregroundStyle(LioTheme.inkSecondary)
                .accessibilityIdentifier("lio.failure")
            if failure == .unavailable, turn.fromTimeline, consent.allowsAIProcessing {
                // #2317: puts the question back in the box only; the traveller sends it as a new question.
                Button {
                    if let text = LioAskAgainDraft.draft(question: turn.question.text, current: draft) { setDraft(text) }
                    scrollFollowState.jumpToBottom()
                    typing = true
                } label: {
                    RunReadableText(text: LioAskAgainDraft.button(language), color: LioTheme.ink)
                        .frame(minHeight: 44, alignment: .leading)
                        .contentShape(Rectangle())
                }
                .buttonStyle(.bordered)
                .accessibilityIdentifier("lio.failure.ask-again")
            }
            if failure == .serviceLimit || (failure == .unavailable && turn.fromTimeline) {
                Text(language.text(
                    "If this keeps happening, view problem notes and contact the demo organiser.",
                    "如果持续失败，请查看问题记录并联系内测负责人。"))
                    .font(.caption)
                    .foregroundStyle(LioTheme.inkSecondary)
                    .accessibilityIdentifier("lio.failure.next-step")
                Button { showsProblemNotes = true } label: {
                    RunReadableText(text: language.text("View problem notes", "查看问题记录"), color: LioTheme.ink)
                        .frame(minHeight: 44, alignment: .leading)
                        .contentShape(Rectangle())
                }
                .buttonStyle(.bordered)
                .accessibilityIdentifier("lio.failure.problems")
            }
            if !selectedBlank, failure == .unfinished, consent.allowsAIProcessing {
                Button(language.text("Ask again", "重新问")) {
                    scrollFollowState.jumpToBottom()
                    conversation.askAgain(turn.id)
                    if let pending = conversation.pending {
                        timing.start(pending.id, language: timingLanguage)
                    }
                    preparePendingQuestion()
                }
                    .buttonStyle(.borderedProminent)
                    .tint(LioTheme.vermilion)
                    .foregroundStyle(LioTheme.onVermilion)
                    .controlSize(.large)
                    .disabled(conversation.pending != nil)
                    .accessibilityIdentifier("lio.askAgain")
            }
            }
        case .answering, .finished:
            EmptyView()
        }
    }
}

/// The trip home in the Trips tab. `LioHome` re-renders on every streamed answer, so the saved profile, the tools
/// and the Arrival Mode rules are read once here (and again only when the language changes), not on each render.
/// After a language change the home stays on screen, keeping its navigation, until the new tools are ready.
private struct LioTripHomeTab: View {
    let language: LioLanguage
    let store: LioTripHomeStore?
    let sharedModel: LioTripHomeModel?
    let plans: [LioPlanSummary]
    let plansUnreadable: Bool
    let savedPlans: LioSavedPlansModel
    let messageDirectory: URL?
    let isCurrent: @MainActor () -> Bool
    let currentAccountID: String?
    let showAllTrips: () -> Void
    let openChat: () -> Void
    var askLio: ((String) -> Void)?
    @State private var loaded: Loaded?
    @Environment(\.lioReminderScope) private var reminderScope

    private struct ReloadKey: Equatable {
        let language: LioLanguage
        let storeID: UUID?
        let messageDirectory: URL?
        let reminderSegment: String?
    }

    private struct Loaded {
        let key: ReloadKey
        let model: LioTripHomeModel
        let tools: LioTripHomeTools
    }

    var body: some View {
        let key = ReloadKey(
            language: language,
            storeID: store?.id,
            messageDirectory: messageDirectory,
            reminderSegment: reminderScope?.segment
        )
        Group {
            if let loaded {
                LioTripHome(language: language, store: store, plans: plans, plansUnreadable: plansUnreadable,
                            savedPlans: savedPlans, tools: loaded.tools, showAllTrips: showAllTrips, openChat: openChat,
                            model: loaded.model, askLio: askLio, currentAccountID: currentAccountID)
            } else {
                LioTheme.paper.ignoresSafeArea()
            }
        }
        .task(id: key) {
            guard loaded?.key != key else { return }
            let model: LioTripHomeModel
            if let sharedModel, sharedModel.storeID == store?.id {
                model = sharedModel
            } else if let existing = loaded?.model, existing.storeID == store?.id {
                model = existing
            } else {
                model = LioTripHomeModel(store: store)
            }
            loaded = Loaded(key: key, model: model,
                            tools: .fromBuild(messageDirectory: messageDirectory, isCurrent: isCurrent,
                                              arrival: LioTripHomeArrival.fromBuild(language: language),
                                              reminderScope: reminderScope ?? LioAttractionReminderScope(account: nil)))
        }
    }
}

/// Frameless top header veil covering the status bar and floating header controls so scrolled
/// chat footers and text dissolve cleanly behind the settings button and Lio avatar without
/// overlapping text or adding a hard strip/border (Light/Dark + Reduce Transparency aware).
private struct LioStatusBarSoftener: View {
    @Environment(\.accessibilityReduceTransparency) private var reduceTransparency
    @Environment(\.lioAskLioCanvas) private var askLioCanvas

    var body: some View {
        let veil = askLioCanvas ? LioGlassPalette.headerVeil : LioTheme.paper
        let topOpacity: Double = reduceTransparency ? 1.0 : 0.96
        let controlBottomOpacity: Double = reduceTransparency ? 0.95 : 0.86
        let portraitBottomOpacity: Double = reduceTransparency ? 0.68 : 0.52
        let marginTailOpacity: Double = reduceTransparency ? 0.22 : 0.14

        VStack(spacing: 0) {
            // Single-layer veil from the top edge of the screen through the upper header controls
            // (no double-compositing seam at the safe-area boundary).
            Color.clear
                .frame(height: LioGlassMetrics.headerVeilSolidBand)
                .background(veil.opacity(topOpacity), ignoresSafeAreaEdges: .top)
            LinearGradient(
                stops: [
                    .init(color: veil.opacity(topOpacity), location: 0.0),
                    .init(color: veil.opacity(controlBottomOpacity), location: 0.30),
                    .init(color: veil.opacity(portraitBottomOpacity), location: 0.55),
                    .init(color: veil.opacity(marginTailOpacity), location: 0.80),
                    .init(color: .clear, location: 1.0)
                ],
                startPoint: .top,
                endPoint: .bottom
            )
            .frame(height: LioGlassMetrics.headerVeilFadeBand)
        }
        .frame(maxWidth: .infinity)
        .allowsHitTesting(false)
        .accessibilityHidden(true)
    }
}

private extension View {
    /// Reports distance from the bottom edge of the scroll content on iOS 18+.
    @ViewBuilder
    func lioBottomScrollTracking(_ onDistanceChange: @escaping (CGFloat) -> Void) -> some View {
        if #available(iOS 18, *) {
            onScrollGeometryChange(for: CGFloat.self) { geo in
                max(0, (geo.contentSize.height + geo.contentInsets.bottom) - geo.visibleRect.maxY)
            } action: { _, distance in
                onDistanceChange(distance)
            }
        } else {
            self
        }
    }
}
#endif
