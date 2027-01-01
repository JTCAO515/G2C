import CJMessageHTTP
import Foundation
import Observation

/// Isolated typing & focus store shared between `LioHome` (imperative commands only) and
/// `LioComposerView` / `LioComposerInputRow` (which owns `@State draft` and `@FocusState typing`).
/// `LioHome.body` never reads any property of this object, so every keystroke causes
/// zero `LioHome.body`, history-list, or navigation invalidations.
@MainActor @Observable
final class LioComposerDraftState {
    /// Latest composer text readable imperatively by `LioHome` without registering Observation dependencies.
    @ObservationIgnored var currentText: String
    /// Timestamp of the most recent interactive keystroke (non-observed; sampled lazily by
    /// `LioListeningMicroMotionController` to trigger a discrete blink only after 2.5s of stillness).
    @ObservationIgnored private(set) var lastKeystrokeInstant: ContinuousClock.Instant?
    /// Incremented only when `LioHome` programmatically replaces the draft (restore, prefill, send clear, ask-again).
    private(set) var externalTextRevision: Int = 0
    /// Monotonic focus/blur requests observed exclusively by `LioComposerInputRow`.
    private(set) var focusRequest: Int = 0
    private(set) var dismissFocusRequest: Int = 0
    /// Edge-only composer focus state observed solely by `LioMotionPortraitView` so Lio enters
    /// `.listening` (static 2-frame mode, zero `AVPlayer`) without invalidating `LioHome.body`.
    private(set) var isComposerFocused: Bool = false
    var focusesAskedDraft: Bool = false
    var showsAttachments: Bool = false
    var sendBounceCount: Int = 0

    init(initialText: String = "") {
        self.currentText = initialText
    }

    /// Mirrors interactive typing from `LioComposerInputRow` without emitting any Observation change.
    func syncFromComposer(_ value: String) {
        currentText = value
        lastKeystrokeInstant = ContinuousClock.now
    }

    /// Updates composer focus strictly on boolean edges (no-op when unchanged) so interactive
    /// keystrokes while focused emit zero Observation invalidations.
    func setFocused(_ focused: Bool) {
        guard isComposerFocused != focused else { return }
        isComposerFocused = focused
        if !focused {
            lastKeystrokeInstant = nil
        }
    }

    /// Applies an external/programmatic draft change so `LioComposerView` syncs its `@State draft`.
    func setProgrammaticDraft(_ value: String) {
        currentText = value
        externalTextRevision &+= 1
    }

    func requestFocus() {
        focusRequest &+= 1
    }

    func dismissKeyboard() {
        dismissFocusRequest &+= 1
        setFocused(false)
    }

    func requestFocusOnChatAppear() {
        focusesAskedDraft = true
    }

    func bumpSendBounce() {
        sendBounceCount &+= 1
    }

    func dismissAttachments() {
        if showsAttachments { showsAttachments = false }
    }
}

/// Explicit WS-5 alias matching the isolated composer store terminology in the Build 109 spec.
typealias LioComposerStore = LioComposerDraftState

/// Equatable sync key for composer trip-state context chips (deliberately independent of `tab`
/// so tab switches never re-trigger chip sync or disk reloads).
struct LioComposerTripSyncKey: Equatable, Sendable {
    let accountID: String?
    let storeID: UUID?
    let active: Bool
    let hasProfile: Bool
    let endedPlanIDs: Set<String>
    let planIDs: [String]
    let journeyID: String?
    let journeyTripID: String?
}

/// Per-turn bitmask mirroring `LioEntranceKey.Part` so entrance mutations on one turn
/// never invalidate `Equatable` historical `LioTurnRow` siblings.
struct LioTurnEntranceMask: OptionSet, Equatable, Sendable {
    let rawValue: UInt8
    static let question = Self(rawValue: 1 << 0)
    static let answer = Self(rawValue: 1 << 1)
    static let answerTail = Self(rawValue: 1 << 2)
    static let card = Self(rawValue: 1 << 3)
    static let memory = Self(rawValue: 1 << 4)
}

/// Cross-platform Equatable snapshot of one chat turn's display inputs for `LioTurnRow`.
struct LioTurnRowCoreProps: Equatable {
    let turn: LioTurn
    let language: LioLanguage
    let selectedBlank: Bool
    let allowsAIProcessing: Bool
    var allowsLocation: Bool = true
    let hasPending: Bool
    let isLatest: Bool
    let canRespond: Bool
    let showsEarlier: Bool
    let loadingEarlier: Bool
    let earlierUnavailable: Bool
    let showsOpeningBefore: Bool
    let entering: LioTurnEntranceMask
    let bodyCompleted: Bool
    let isPaused: Bool
    let presentationActive: Bool
    let isSceneActive: Bool
    let sessionRevision: UUID?
    let conversationToken: ObjectIdentifier?
    let showsAIDisclosure: Bool
    let answerLayoutOn: Bool
    let answerRichOn: Bool
    let placeImagesEnabled: Bool
    let hasPlaceAdder: Bool
    let hasSavedMemory: Bool
    let hasMemoryActions: Bool
    let hasTripLibrary: Bool
    let canReconnect: Bool
    let hasFeedbackHost: Bool
    let feedbackPhase: LioAnswerFeedbackPhase?
    let feedbackBusy: Bool
    let feedbackRetryText: String?
    let hasPendingFeedback: Bool
    let memoryGate: LioMemoryCandidateGate
    let isMemoryAskTurn: Bool
    let visibleMemoryTags: [LioMemoryWire.Tag]
    let seenMemoryTags: Set<LioMemoryWire.Tag>
    let memoryDisabled: Bool
    let activeMemoryTag: LioMemoryWire.Tag?
    let isLatestTripCard: Bool
    let latestTripCurrent: LioItinerary?
    let latestTripCanUndo: Bool
    let latestTripBusy: Bool
    let latestTripPending: Bool
    let latestTripNotice: LioTripPlan.Notice?
    let questionDraft: LioQuestionDraft?
    let savePhraseHandler: LioSavePhraseAction?
    let routableTools: Set<LioTool>
    let tripUnrollEnabled: Bool
}

/// Complete dependency fingerprint for `LioHomeStableEnv.taxiEntry`, covering every input read
/// by `LioTaxiTripPlaces.forTools` / `plansForTools` (server trips, withdrawn IDs, saved-plan
/// availability/liveness, journey state, and session validity).
struct LioTaxiEntryCacheKey: Equatable {
    let hasRelay: Bool
    let recentDirectory: URL?
    let consentID: ObjectIdentifier?
    let toolsSessionCurrent: Bool
    let savedStoreID: UUID?
    let savedAvailable: Bool
    let savedUnreadable: Bool
    let savedPlans: [LioPlanSummary]
    let liveStoreID: UUID?
    let liveStoreCurrent: Bool?
    let hasJourneyClient: Bool
    let journeyOwner: LioJourneyClient.Owner?
    let journeyStoreID: ObjectIdentifier?
    let journeyIdentity: LioJourneyStore.DisplayIdentity?
    let journeyAdoptedFromTripID: String?
    let journeyWithdrawnTripIDs: Set<String>
    let journeyAccessRefused: Bool
    let sessionRevision: UUID?
    let sessionAvailable: Bool?
    let selectedScope: LioTaxiTripPlaces.SelectedScope?
    let selectedScopePlans: [LioPlanSummary]?
    let serverPlans: [LioPlanSummary]
    let serverMissingDetails: Set<String>
    let serverSelectedRead: LioServerTripPlans.SelectedRead?
}

/// Caches `LioSavePhraseAction` by `(featureEnabled, messageDirectory, hostHandler)` so cache hits
/// reuse the exact same instance/UUID while every cache miss generates a fresh `UUID()` (preventing
/// stale identity collisions across account/directory switches).
@MainActor
final class LioSavePhraseActionCache {
    private struct Key: Equatable {
        let featureEnabled: Bool
        let messageDirectory: URL?
        let hostHandler: LioSavePhraseAction?
    }

    private var cachedKey: Key?
    private var cachedAction: LioSavePhraseAction?

    func action(
        featureEnabled: Bool,
        messageDirectory: URL?,
        hostHandler: LioSavePhraseAction?,
        isSessionValid: @escaping @MainActor () -> Bool
    ) -> LioSavePhraseAction? {
        let key = Key(featureEnabled: featureEnabled, messageDirectory: messageDirectory, hostHandler: hostHandler)
        if cachedKey == key { return cachedAction }
        let resolved = LioMyCardsPhraseSaver.action(
            featureEnabled: featureEnabled,
            messageDirectory: messageDirectory,
            hostHandler: hostHandler,
            id: UUID(),
            isSessionValid: isSessionValid
        )
        cachedKey = key
        cachedAction = resolved
        return resolved
    }

    func reset() {
        cachedKey = nil
        cachedAction = nil
    }
}

/// Weak reference box decoupling `LioHome` (owner of `@State retainedHolders`) from `LioHomeBody`
/// so closures installed on `LioHomeStableEnv` / `LioTurnActionRouter` NEVER strongly retain
/// `LioHomeStableEnv` or `LioMotionPortraitController` (eliminating all 36+ retain cycles).
final class LioWeakRef<T: AnyObject> {
    weak var value: T?

    init(_ value: T) {
        self.value = value
    }
}

/// Request payload for presenting an R12-sanitized `LioDriverSign` from `AnswerBlock.v2` actions.
struct LioDriverSignRequest: Identifiable, Equatable, Sendable {
    let id = UUID()
    let nameZH: String
    let nameEN: String?
    let addressZH: String?
    let requestZH: String?
}

/// Dynamic main-actor turn action router owned by `LioHomeStableEnv` and refreshed on every
/// `LioHomeBody.body` pass. Ensures skipped `Equatable` `LioTurnRow` instances always invoke live
/// `LioHomeBody` state (`tripHomePlans`, `tripPlan`, `memoryActions`, `session`, etc.) instead of
/// frozen struct copies or expired clients.
@MainActor
final class LioTurnActionRouter {
    #if os(iOS)
    var scrollProxy: ScrollViewProxy?
    var onRemoveEntrance: ((Data, LioEntranceKey.Part) -> Void)?
    var onFeedbackControl: ((LioTurn) -> LioAnswerFooter.Feedback?)?
    #endif
    var onResend: ((Data) -> Void)?
    var onOpenPlan: ((LioPlanSummary, Data?) -> Void)?
    var onFirstText: ((Data, ObjectIdentifier) -> Void)?
    var onBodyComplete: ((Data, ObjectIdentifier) -> Void)?
    var onStreamingLayout: ((Data, ObjectIdentifier) -> Void)?
    var onOpenCard: ((LioRoute) -> Void)?
    var onOpenMemoryNotePage: (() -> Void)?
    var onOpenFollowup: ((LioTimelineWire.Followup) -> Void)?
    var onAskChip: ((LioTimelineWire.Chip) -> Void)?
    var onResumePausedReads: (() -> Void)?
    var onFooterAppear: ((LioTurn) -> Void)?
    var onAnswerMemoryQuestion: ((Bool) -> Void)?
    var onChooseMemory: ((LioMemoryWire.Choice, LioMemoryWire.Tag, Data) -> Void)?
    var onMarkMemoryTagSeen: ((LioMemoryWire.Tag, ObjectIdentifier) -> Void)?
    var onDismissMemoryFeedback: ((LioMemoryWire.Tag) -> Void)?
    var onCardShown: ((Data, ObjectIdentifier) -> Void)?
    var onOpenItinerary: ((LioItinerary) -> Void)?
    var onOpenTripsTab: (() -> Void)?
    var onUndoItinerary: ((LioTripCard) -> Void)?
    var onUpdateQuestionDraft: ((Data, ObjectIdentifier, LioQuestionDraft) -> Void)?
    var onEditExplorationProfile: ((Data, ObjectIdentifier, LioExplorationPresentation.ProfileEntry) -> Void)?
    var onSendExplorationText: ((Data, ObjectIdentifier, String) -> Void)?
    var onExplorationDisplayChange: ((LioTurn, ObjectIdentifier, LioExplorationDisplay) -> Void)?
    var onExplorationStatusChange: ((LioTurn, ObjectIdentifier, LioExplorationPresentation) -> Void)?
    var onIndicatorStart: ((Data) -> Date)?
    var onMarkIndicatorVisible: ((Data) -> Void)?
    var onRetryReadFailure: ((Bool) -> Void)?
    var onShowProblemNotes: (() -> Void)?
    var onAskAgainDraft: ((String) -> Void)?
    var onAskAgainUnfinished: ((Data) -> Void)?
    // AnswerBlock.v2 7-route interactive actions (WS3-P1-1)
    var onOpenDriverSign: ((LioDriverSignRequest) -> Void)?
    var onOpenPlacePage: ((String) -> Void)?
    var onOpenESIMStore: (() -> Void)?
    var onOpenVerifiedSource: ((URL, String) -> Void)?
    var onPrefillDraft: ((String) -> Void)?
    var onWishlistPlaceAdded: ((LioPlace, LioPlaceTripAdd) -> Void)?
    var onFeatureUnavailable: (() -> Void)?

    func tearDown() {
        #if os(iOS)
        scrollProxy = nil
        onRemoveEntrance = nil
        onFeedbackControl = nil
        #endif
        onResend = nil
        onOpenPlan = nil
        onFirstText = nil
        onBodyComplete = nil
        onStreamingLayout = nil
        onOpenCard = nil
        onOpenMemoryNotePage = nil
        onOpenFollowup = nil
        onAskChip = nil
        onResumePausedReads = nil
        onFooterAppear = nil
        onAnswerMemoryQuestion = nil
        onChooseMemory = nil
        onMarkMemoryTagSeen = nil
        onDismissMemoryFeedback = nil
        onCardShown = nil
        onOpenItinerary = nil
        onOpenTripsTab = nil
        onUndoItinerary = nil
        onUpdateQuestionDraft = nil
        onEditExplorationProfile = nil
        onSendExplorationText = nil
        onExplorationDisplayChange = nil
        onExplorationStatusChange = nil
        onIndicatorStart = nil
        onMarkIndicatorVisible = nil
        onRetryReadFailure = nil
        onShowProblemNotes = nil
        onAskAgainDraft = nil
        onAskAgainUnfinished = nil
        onOpenDriverSign = nil
        onOpenPlacePage = nil
        onOpenESIMStore = nil
        onOpenVerifiedSource = nil
        onPrefillDraft = nil
        onWishlistPlaceAdded = nil
        onFeatureUnavailable = nil
    }
}

/// Session-stable environment/action bridge owned by `LioHome` via `LioHomeRetainedHolders`
/// (deliberately NOT `@Observable`). Preserves stable `UUID` identities and closure/service references
/// across renders while holding ZERO strong back-reference cycle to `LioHomeBody`.
@MainActor
final class LioHomeStableEnv {
    let attachComposerChipID = UUID()
    let turnRouter = LioTurnActionRouter()
    private let savePhraseCache = LioSavePhraseActionCache()

    var onAttachChip: (@MainActor (LioComposerContextChip) -> Void)?
    var onAskDraft: (@MainActor (String) -> Void)?
    var onPrefillTripDraft: (@MainActor (String) -> Void)?
    var onCheckToolsSession: @MainActor () -> Bool = { false }
    var onCheckSessionValid: @MainActor () -> Bool = { false }
    var onAddPlaceFromTools: (@MainActor (LioPlace) -> Bool)?
    var onAddPlaceFromChat: (@MainActor @Sendable (LioPlace) -> LioPlaceTripAdd)?
    var onTripSuggestionTools: (@MainActor () -> Set<LioTool>)?
    var onAdjustTravelProfilePlans: (@MainActor @Sendable ([LioPlanSummary]) -> [LioPlanSummary])?

    #if os(iOS)
    private(set) lazy var attachComposerChip: LioAttachContextChipAction = LioAttachContextChipAction(id: attachComposerChipID) { [weak self] chip in
        self?.onAttachChip?(chip)
    }
    #endif
    private(set) lazy var askDraft: @MainActor (String) -> Void = { [weak self] prefix in
        self?.onAskDraft?(prefix)
    }
    private(set) lazy var prefillTripDraft: @MainActor (String) -> Void = { [weak self] prefix in
        self?.onPrefillTripDraft?(prefix)
    }
    private(set) lazy var isToolsSessionCurrent: @MainActor () -> Bool = { [weak self] in
        self?.onCheckToolsSession() ?? false
    }
    private(set) lazy var toolsPlaceAdder: @MainActor (LioPlace) -> Bool = { [weak self] place in
        self?.onAddPlaceFromTools?(place) ?? false
    }
    private(set) lazy var chatPlaceAdder: @MainActor @Sendable (LioPlace) -> LioPlaceTripAdd = { [weak self] place in
        self?.onAddPlaceFromChat?(place) ?? .failed
    }
    private(set) lazy var tripSuggestionTools: @MainActor () -> Set<LioTool> = { [weak self] in
        self?.onTripSuggestionTools?() ?? []
    }
    private(set) lazy var travelProfilePlanAdjustment: LioTravelProfileSource.PlanAdjustment = { [weak self] local in
        self?.onAdjustTravelProfilePlans?(local) ?? local
    }

    func savePhrase(
        featureEnabled: Bool,
        messageDirectory: URL?,
        hostHandler: LioSavePhraseAction?
    ) -> LioSavePhraseAction? {
        savePhraseCache.action(
            featureEnabled: featureEnabled,
            messageDirectory: messageDirectory,
            hostHandler: hostHandler,
            isSessionValid: { [weak self] in self?.onCheckSessionValid() ?? false }
        )
    }

    #if os(iOS)
    private struct MyCardsKey: Equatable {
        let available: Bool
        let ownerKey: String?
        let roadbookDirectory: URL?
        let currentCity: String?
    }
    private var cachedMyCardsKey: MyCardsKey?
    private var cachedMyCards: LioMyCardsSources?

    private struct NearbyKey: Equatable {
        let hasRelay: Bool
        let sessionRevision: UUID?
        let consentID: ObjectIdentifier?
    }
    private var cachedNearbyKey: NearbyKey?
    private var cachedNearby: LioNearbyService?

    private struct MetroKey: Equatable {
        let hasRelay: Bool
        let sessionRevision: UUID?
    }
    private var cachedMetroKey: MetroKey?
    private var cachedMetro: LioMetroNearbyService?

    private struct HotelKey: Equatable {
        let hasRelay: Bool
        let sessionRevision: UUID?
    }
    private var cachedHotelKey: HotelKey?
    private var cachedHotelFinder: LioHotelFinder?

    private struct RoadbookKey: Equatable {
        let allowsAI: Bool
        let hasRelay: Bool
        let sessionRevision: UUID?
    }
    private var cachedRoadbookKey: RoadbookKey?
    private var cachedRoadbook: LioRoadbookEnricherBox?

    private var cachedTaxiKey: LioTaxiEntryCacheKey?
    private var cachedTaxi: LioTaxiEntry?
    #endif

    /// Releases every callback, service cache, and turn-router closure on view teardown/sign-out.
    func tearDown() {
        onAttachChip = nil
        onAskDraft = nil
        onPrefillTripDraft = nil
        onCheckToolsSession = { false }
        onCheckSessionValid = { false }
        onAddPlaceFromTools = nil
        onAddPlaceFromChat = nil
        onTripSuggestionTools = nil
        onAdjustTravelProfilePlans = nil
        savePhraseCache.reset()
        turnRouter.tearDown()
        #if os(iOS)
        cachedMyCardsKey = nil
        cachedMyCards = nil
        cachedNearbyKey = nil
        cachedNearby = nil
        cachedMetroKey = nil
        cachedMetro = nil
        cachedHotelKey = nil
        cachedHotelFinder = nil
        cachedRoadbookKey = nil
        cachedRoadbook = nil
        cachedTaxiKey = nil
        cachedTaxi = nil
        #endif
    }
}

/// Top-level lifetime owner held exclusively by outer `LioHome` via `@State`.
/// Hands ONLY weak references (`stableEnvRef`, `motionPortraitRef`) to `LioHomeBody` so no closure
/// inside `LioHomeStableEnv` or `LioTurnActionRouter` can form a retain cycle back to itself or to
/// `LioMotionPortraitController` / `LioConversation`.
@MainActor
final class LioHomeRetainedHolders {
    nonisolated let stableEnv: LioHomeStableEnv
    nonisolated let motionPortraitController: LioMotionPortraitController
    let stableEnvRef: LioWeakRef<LioHomeStableEnv>
    let motionPortraitRef: LioWeakRef<LioMotionPortraitController>

    init(
        stableEnv: LioHomeStableEnv = LioHomeStableEnv(),
        motionPortraitController: LioMotionPortraitController = LioMotionPortraitController()
    ) {
        self.stableEnv = stableEnv
        self.motionPortraitController = motionPortraitController
        self.stableEnvRef = LioWeakRef(stableEnv)
        self.motionPortraitRef = LioWeakRef(motionPortraitController)
    }

    func tearDown() {
        stableEnv.tearDown()
        motionPortraitController.release()
    }

    deinit {
        nonisolated(unsafe) let env = stableEnv
        nonisolated(unsafe) let portrait = motionPortraitController
        if Thread.isMainThread {
            MainActor.assumeIsolated {
                env.tearDown()
                portrait.release()
            }
        } else {
            Task { @MainActor in
                env.tearDown()
                portrait.release()
            }
        }
    }
}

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
        scope = .init(generation: generation, session: revision, storeID: store.id, ready: ready, conversationID: cid) { [weak saved, weak conversation, weak server] model in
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
        id: UUID = UUID(),
        isSessionValid: @escaping @MainActor () -> Bool
    ) -> LioSavePhraseAction? {
        if let hostHandler {
            return LioSavePhraseAction.guarded(id: id, isSessionValid: isSessionValid, handler: hostHandler)
        }
        guard featureEnabled, let messageDirectory else { return nil }
        let store = LioMyCardsStore(
            directory: LioMyCardsStore.storageDirectory(inMessageDirectory: messageDirectory),
            isCurrent: isSessionValid
        )
        return LioSavePhraseAction.guarded(id: id, isSessionValid: isSessionValid, handler: LioSavePhraseAction(id: id) { request in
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
import CJRunClient
import CJTripClient

/// File-scoped guard managing one `UIBackgroundTaskIdentifier` for background position flushes
/// (kept at file scope because `LioHome<MenuContent>` is generic).
@MainActor
private final class LioBackgroundPositionFlushGuard {
    private var id: UIBackgroundTaskIdentifier = .invalid
    private var ended = false

    func assign(_ identifier: UIBackgroundTaskIdentifier) {
        id = identifier
    }

    func endIfNeeded() {
        guard !ended, id != .invalid else { return }
        ended = true
        let current = id
        id = .invalid
        UIApplication.shared.endBackgroundTask(current)
    }
}

/// Session-stable iOS relay & service caches on `LioHomeStableEnv`.
extension LioHomeStableEnv {
    func myCardsSources(
        available: Bool,
        ownerKey: String?,
        roadbookDirectory: URL?,
        currentCity: String?
    ) -> LioMyCardsSources? {
        let key = MyCardsKey(available: available, ownerKey: ownerKey, roadbookDirectory: roadbookDirectory, currentCity: currentCity)
        if cachedMyCardsKey == key { return cachedMyCards }
        let resolved: LioMyCardsSources?
        if available, let ownerKey {
            resolved = LioMyCardsSources.resolve(
                explicit: nil,
                roadbookDirectory: roadbookDirectory,
                ownerKey: ownerKey,
                currentCity: currentCity,
                isCurrent: isToolsSessionCurrent
            )
        } else {
            resolved = nil
        }
        cachedMyCardsKey = key
        cachedMyCards = resolved
        return resolved
    }

    func nearbyService(
        relay: LioNearbyRelayClient?,
        sessionRevision: UUID?,
        locationConsent: LioLocationConsent?
    ) -> LioNearbyService? {
        // Only cache relay-backed services when bound to an explicit session revision so
        // un-sessioned preview/test hosts swapping relays never hit stale cached clients.
        let canCache = relay == nil || sessionRevision != nil
        let key = NearbyKey(
            hasRelay: relay != nil,
            sessionRevision: sessionRevision,
            consentID: locationConsent.map(ObjectIdentifier.init)
        )
        if canCache, cachedNearbyKey == key { return cachedNearby }
        let value: LioNearbyService?
        if let relay {
            value = LioNearbyService.internalBeta(relay: relay).requiringLocationConsent(locationConsent)
        } else {
            #if DEBUG
            value = LioNearbyService.previewFromArguments?.requiringLocationConsent(locationConsent)
            #else
            value = nil
            #endif
        }
        if canCache {
            cachedNearbyKey = key
            cachedNearby = value
        } else {
            cachedNearbyKey = nil
            cachedNearby = nil
        }
        return value
    }

    func metroNearby(relay: LioNearbyRelayClient?, sessionRevision: UUID?) -> LioMetroNearbyService? {
        let canCache = relay == nil || sessionRevision != nil
        let key = MetroKey(hasRelay: relay != nil, sessionRevision: sessionRevision)
        if canCache, cachedMetroKey == key { return cachedMetro }
        let value: LioMetroNearbyService?
        if let relay {
            value = .internalBeta(relay: relay)
        } else {
            #if DEBUG
            value = LioMetroNearbyService.previewFromArguments
            #else
            value = nil
            #endif
        }
        if canCache {
            cachedMetroKey = key
            cachedMetro = value
        } else {
            cachedMetroKey = nil
            cachedMetro = nil
        }
        return value
    }

    func hotelFinder(relay: LioHotelRelayClient?, sessionRevision: UUID?) -> LioHotelFinder? {
        let canCache = relay == nil || sessionRevision != nil
        let key = HotelKey(hasRelay: relay != nil, sessionRevision: sessionRevision)
        if canCache, cachedHotelKey == key { return cachedHotelFinder }
        let value = relay.map { LioHotelFinder.internalBeta(relay: $0) }
        if canCache {
            cachedHotelKey = key
            cachedHotelFinder = value
        } else {
            cachedHotelKey = nil
            cachedHotelFinder = nil
        }
        return value
    }

    func roadbookEnricher(allowsAI: Bool, relay: LioRoadbookRelayClient?, sessionRevision: UUID?) -> LioRoadbookEnricherBox? {
        let activeRelay = allowsAI ? relay : nil
        let canCache = activeRelay == nil || sessionRevision != nil
        let key = RoadbookKey(allowsAI: allowsAI, hasRelay: relay != nil, sessionRevision: sessionRevision)
        if canCache, cachedRoadbookKey == key { return cachedRoadbook }
        let value = activeRelay.map { LioRoadbookEnricher.internalBeta(relay: $0) }
        if canCache {
            cachedRoadbookKey = key
            cachedRoadbook = value
        } else {
            cachedRoadbookKey = nil
            cachedRoadbook = nil
        }
        return value
    }

    func taxiEntry(
        relay: LioTaxiRelayClient?,
        recentDirectory: URL?,
        locationConsent: LioLocationConsent?,
        savedPlans: LioSavedPlansModel,
        savedPlansStore: LioSavedPlans?,
        serverTripPlans: LioServerTripPlans,
        journeySource: LioJourneySource,
        journeyClient: LioJourneyClient?,
        session: LioSessionAvailability?,
        selectedScope: LioTaxiTripPlaces.SelectedScope?
    ) -> LioTaxiEntry? {
        let canCache = relay == nil || session?.revision != nil
        let toolsCurrent = isToolsSessionCurrent()
        let journeyStore = journeySource.displayStore(client: journeyClient, session: session?.revision)
        let journeyWithdrawn = journeyClient.map { journeySource.withdrawnTripIDs(for: $0) } ?? []
        let journeyRefused = journeySource.accessRefused(for: journeyClient)
        let selectedScopePlans: [LioPlanSummary]? = if journeyClient == nil, let selectedScope {
            if toolsCurrent, session?.available == true, session?.revision == selectedScope.session,
               savedPlansStore?.id == selectedScope.storeID, savedPlansStore?.current == true {
                selectedScope.plans(savedPlans)
            } else {
                []
            }
        } else {
            nil
        }
        let serverPlans = journeyClient == nil ? serverTripPlans.plans : []
        let serverMissing = journeyClient == nil ? serverTripPlans.missingDetails(for: session?.revision) : []
        let serverRead = journeyClient == nil
            ? selectedScope.map { serverTripPlans.selectedRead(session: session?.revision, conversationID: $0.conversationID) }
            : nil

        let key = LioTaxiEntryCacheKey(
            hasRelay: relay != nil,
            recentDirectory: recentDirectory,
            consentID: locationConsent.map(ObjectIdentifier.init),
            toolsSessionCurrent: toolsCurrent,
            savedStoreID: savedPlans.storeID,
            savedAvailable: savedPlans.available,
            savedUnreadable: savedPlans.unreadable,
            savedPlans: savedPlans.plans,
            liveStoreID: savedPlansStore?.id,
            liveStoreCurrent: savedPlansStore?.current,
            hasJourneyClient: journeyClient != nil,
            journeyOwner: journeyClient?.owner,
            journeyStoreID: journeyStore.map(ObjectIdentifier.init),
            journeyIdentity: journeyStore?.displayIdentity,
            journeyAdoptedFromTripID: journeyStore?.visibleSnapshot?.journey?.adoptedFrom?.tripID,
            journeyWithdrawnTripIDs: journeyWithdrawn,
            journeyAccessRefused: journeyRefused,
            sessionRevision: session?.revision,
            sessionAvailable: session?.available,
            selectedScope: selectedScope,
            selectedScopePlans: selectedScopePlans,
            serverPlans: serverPlans,
            serverMissingDetails: serverMissing,
            serverSelectedRead: serverRead
        )
        if canCache, cachedTaxiKey == key { return cachedTaxi }
        let value: LioTaxiEntry?
        if let relay, let recentDirectory {
            let places = LioTaxiTripPlaces.forTools(
                saved: savedPlans,
                store: savedPlansStore,
                source: journeySource,
                client: journeyClient,
                session: session,
                selectedScope: selectedScope,
                isCurrent: isToolsSessionCurrent
            )
            value = LioTaxiEntry.internalBeta(
                relay: relay,
                recentDirectory: recentDirectory,
                tripPlaces: places
            ).requiringLocationConsent(locationConsent)
        } else {
            #if DEBUG
            value = LioTaxiEntry.previewFromArguments?.requiringLocationConsent(locationConsent)
            #else
            value = nil
            #endif
        }
        if canCache {
            cachedTaxiKey = key
            cachedTaxi = value
        } else {
            cachedTaxiKey = nil
            cachedTaxi = nil
        }
        return value
    }
}

private struct LioHomeConfiguration<MenuContent: View> {
    let language: LioLanguage
    let isDemo: Bool
    let showsTools: Bool
    let toolsHistory: LioTranslationHistory?
    let toolsDraftStorage: LocalSupportDraftStorage?
    let toolsRelay: LioRelayTranslationClient?
    let currencyRelay: LioCurrencyRelayClient?
    let transportRelay: LioTransportRelayClient?
    let taxiRelay: LioTaxiRelayClient?
    let nearbyRelay: LioNearbyRelayClient?
    let hotelRelay: LioHotelRelayClient?
    let taxiRecentDirectory: URL?
    let savedPlansStore: LioSavedPlans?
    let roadbookDirectory: URL?
    let roadbookRelay: LioRoadbookRelayClient?
    let menuService: LioMenuService?
    let tripHomeStore: LioTripHomeStore?
    let messageDirectory: URL?
    let toolsSessionIsCurrent: @MainActor () -> Bool
    let reconnect: (@MainActor () -> Void)?
    let session: LioSessionAvailability?
    let runtimeService: LioService
    let runtimeTripHistory: LioTripHistoryClient?
    let menu: MenuContent
    let chatLibrary: LioChatLibrary?
    let tripLibrary: LioTripLibrary?
    let memoryActions: LioMemoryActionsClient?
    let memoryConsent: LioMemoryConsentClient?
    let chatReviewClient: LioChatReviewConsentClient?
    let journeyClient: LioJourneyClient?
    let reminderClient: LioTripReminderClient?
    let savedMemory: AnyView?
    let recordedMap: (@MainActor (StructuredTripDocument) -> AnyView)?
    let answerFeedback: (any LioAnswerFeedbackSending)?
    let leaveToSignIn: (@MainActor () -> Void)?
    let chatTripPlaces: LioChatTripPlaces?
}

/// Thin outer owner for `LioHomeRetainedHolders` (`LioHomeStableEnv` + `LioMotionPortraitController`).
/// Passes ONLY weak references (`LioWeakRef`) into `LioHomeBody` so none of the 36+ closures installed on
/// `stableEnv` or `stableEnv.turnRouter` can form a retain cycle back to `stableEnv`, `conversation`,
/// or `motionPortraitController` across sign-out / account switches.
public struct LioHome<MenuContent: View>: View {
    private let config: LioHomeConfiguration<MenuContent>
    @State private var retainedHolders = LioHomeRetainedHolders()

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
        self.config = LioHomeConfiguration(
            language: language,
            isDemo: isDemo,
            showsTools: showsTools,
            toolsHistory: toolsHistory,
            toolsDraftStorage: toolsDraftStorage,
            toolsRelay: toolsRelay,
            currencyRelay: currencyRelay,
            transportRelay: transportRelay,
            taxiRelay: taxiRelay,
            nearbyRelay: nearbyRelay,
            hotelRelay: hotelRelay,
            taxiRecentDirectory: taxiRecentDirectory,
            savedPlansStore: plans,
            roadbookDirectory: roadbookDirectory,
            roadbookRelay: roadbookRelay,
            menuService: LioMenuService.fromBuild(relay: menuRelay.map(LioMenuService.relay)),
            tripHomeStore: tripHomeStore,
            messageDirectory: messageDirectory,
            toolsSessionIsCurrent: toolsSessionIsCurrent,
            reconnect: reconnect,
            session: session,
            runtimeService: service,
            runtimeTripHistory: tripHistory,
            menu: menu(),
            chatLibrary: chatLibrary,
            tripLibrary: tripLibrary,
            memoryActions: memoryActions,
            memoryConsent: memoryConsent,
            chatReviewClient: chatReviewConsent,
            journeyClient: journeyClient,
            reminderClient: reminderClient,
            savedMemory: savedMemory,
            recordedMap: recordedMap,
            answerFeedback: LioAnswerFeedbackFeature.enabledInBuild ? answerFeedback : nil,
            leaveToSignIn: leaveToSignIn,
            chatTripPlaces: chatTripPlaces?.enabled == true ? chatTripPlaces : nil
        )
    }

    public var body: some View {
        LioHomeBody(
            config: config,
            stableEnvRef: retainedHolders.stableEnvRef,
            motionPortraitRef: retainedHolders.motionPortraitRef
        )
    }
}

private struct LioHomeBody<MenuContent: View>: View {
    private let stableEnvRef: LioWeakRef<LioHomeStableEnv>
    private let motionPortraitRef: LioWeakRef<LioMotionPortraitController>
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
    @State private var callLioEngine = LioCallLioEngine()
    @State private var showsCallLioStage = false
    @State private var showsCallLioSOS = false
    @State private var callLioLauncherID = UUID()
    @State private var composerState: LioComposerDraftState
    @State private var replyMarkdownBlockCache = LioReplyMarkdownBlockCache()
    @State private var contextChipStore = LioComposerContextChipStore()
    @State private var focusController = LioV4FocusController()
    @Environment(\.lioSavePhraseToMyCards) private var hostSavePhrase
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
    @State private var scrollThrottle = LioScrollToBottomThrottle()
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
    // AnswerBlock.v2 7-route interactive sheet states (WS3-P1-1)
    private struct AnswerV2PlacePageItem: Identifiable { let id: String }
    private struct AnswerV2PendingSource: Identifiable {
        let id = UUID()
        let url: URL
        let title: String
        let host: String
    }
    @State private var answerV2DriverSign: LioDriverSignRequest?
    @State private var answerV2PlacePage: AnswerV2PlacePageItem?
    @State private var showsAnswerV2ESIMStore = false
    @State private var pendingAnswerV2Source: AnswerV2PendingSource?
    @State private var answerV2SafariDestination: LioSafariDestination?

    private struct FeedbackRefresh: Equatable {
        let host: ObjectIdentifier?
        let revision: UUID?
        let active: Bool
        let busy: Bool
    }
    /// #1748: the account's in-app location choice, when the build asks for it (`G2CLocationConsentEnabled`).
    @State private var locationConsent: LioLocationConsent?
    /// #1747 / RT-01 / EX-02: the account's explicit AI processing choice (Singapore International) and memory choice.
    @State private var consent: LioConsent?
    /// RT-01 / EX-02: explicit Opt-In / region-update AI consent sheet state.
    @State private var showsAIOptInConsent = false
    @State private var aiOptInPromptDismissedThisRun = false
    @State private var aiOptInSaveFailed = false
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
    @State private var timing = LioTimingLog(persistAsynchronously: true)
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
    @Environment(\.scenePhase) private var scenePhase
    @Environment(\.accessibilityReduceMotion) private var reduceMotion
    @Environment(\.dynamicTypeSize) private var dynamicTypeSize
    @Environment(\.colorScheme) private var colorScheme

    init(
        config: LioHomeConfiguration<MenuContent>,
        stableEnvRef: LioWeakRef<LioHomeStableEnv>,
        motionPortraitRef: LioWeakRef<LioMotionPortraitController>
    ) {
        self.stableEnvRef = stableEnvRef
        self.motionPortraitRef = motionPortraitRef
        self.language = config.language
        self.leaveToSignIn = config.leaveToSignIn
        self.isDemo = config.isDemo
        self.showsTools = config.showsTools
        self.toolsHistory = config.toolsHistory
        self.toolsDraftStorage = config.toolsDraftStorage
        self.toolsRelay = config.toolsRelay
        self.currencyRelay = config.currencyRelay
        self.taxiRelay = config.taxiRelay
        self.nearbyRelay = config.nearbyRelay
        self.hotelRelay = config.hotelRelay
        self.transportRelay = config.transportRelay
        self.taxiRecentDirectory = config.taxiRecentDirectory
        self.savedPlansStore = config.savedPlansStore
        self.roadbookDirectory = config.roadbookDirectory
        self.roadbookRelay = config.roadbookRelay
        self.menuService = config.menuService
        self.tripHomeStore = config.tripHomeStore
        self.messageDirectory = config.messageDirectory
        self.journeyClient = config.journeyClient
        self.reminderClient = config.reminderClient
        let messageDirectory = config.messageDirectory
        let toolsSessionIsCurrent = config.toolsSessionIsCurrent
        _locationConsent = State(initialValue: LioLocationConsentFeature.enabledInBuild ? LioLocationConsent(
            store: messageDirectory.map {
                LioLocationConsentStore(directory: LioLocationConsentStore.storageDirectory(inMessageDirectory: $0),
                                        isCurrent: toolsSessionIsCurrent)
            }, isCurrent: toolsSessionIsCurrent) : nil)
        chatReviewClient = config.chatReviewClient
        _chatReview = State(initialValue: LioChatReviewConsentFeature.enabledInBuild ? LioChatReviewConsent(
            store: messageDirectory.map {
                LioChatReviewConsentStore(directory: LioChatReviewConsentStore.storageDirectory(inMessageDirectory: $0))
            }, hasServer: config.chatReviewClient != nil) : nil)
        _consent = State(initialValue: LioConsent.forSignedIn(
            store: messageDirectory.map { LioConsentStore(directory: LioConsentStore.storageDirectory(inMessageDirectory: $0)) }))
        let savedPlansModel = LioSavedPlansModel(store: config.savedPlansStore)
        _savedPlans = State(initialValue: savedPlansModel)
        let sharedTripModel = LioTripHomeModel(store: config.tripHomeStore)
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
            trip: LioLandingTab.trip(store: config.tripHomeStore, plans: savedPlansModel.plans),
            policy: .preferChat
        )
        _router = State(initialValue: LioRouter(tab: initialTab, toolsShown: config.showsTools))
        self.toolsSessionIsCurrent = toolsSessionIsCurrent
        self.answerFeedback = config.answerFeedback
        self.chatTripPlaces = config.chatTripPlaces
        self.reconnect = config.reconnect
        self.session = config.session
        self.runtimeService = config.runtimeService
        self.runtimeTripHistory = config.runtimeTripHistory
        _boundRuntime = State(initialValue: config.session?.revision)
        self.menu = config.menu
        self.chatLibrary = config.chatLibrary
        self.tripLibrary = config.tripLibrary
        self.memoryActions = config.memoryActions
        self.memoryConsent = config.memoryConsent
        self.savedMemory = config.savedMemory
        self.recordedMap = config.recordedMap
        _conversation = State(initialValue: LioConversation(service: config.runtimeService))
        _defaultTripPlan = State(initialValue: config.runtimeTripHistory.map { LioTripPlan(client: $0) })
        _composerState = State(initialValue: LioComposerDraftState(initialText: config.chatLibrary?.continuity?.draft ?? ""))
        _restoringChat = State(initialValue: config.chatLibrary?.continuity?.selectedID != nil)
        _opening = State(initialValue: config.chatLibrary?.continuity?.selectedID == nil ? .beforeNext : .hidden)
    }

    private var chatID: Data? { selectedChat?.id ?? chatLibrary?.currentID }

    private var tripPlan: LioTripPlan? {
        if chatID == chatLibrary?.currentID { return defaultTripPlan }
        return selectedChat?.trips?.plan
    }

    private var latestTripCard: LioTripCard? {
        conversation.latestTripCard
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
    /// Reads edge-cached `memoryCandidateTurns` so streaming text tokens never invalidate `LioHome.body`.
    private var memoryAskTurnID: Data? {
        conversation.memoryCandidateTurns.last(where: { turn in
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
        return conversation.memoryCandidateTurns.reversed().flatMap { turn in
            turn.memoryTags.filter { !handledTags.contains($0) }.map(\.text)
        }
    }

    private var nearbyService: LioNearbyService? {
        stableEnvRef.value?.nearbyService(relay: nearbyRelay, sessionRevision: session?.revision, locationConsent: locationConsent)
    }

    /// Metro station surroundings (#1450): the signed-in Nearby relay, when the build enables them.
    private var metroNearby: LioMetroNearbyService? {
        stableEnvRef.value?.metroNearby(relay: nearbyRelay, sessionRevision: session?.revision)
    }

    private var selectedTrip: LioSelectedTripRead? {
        let isCurrent = stableEnvRef.value?.isToolsSessionCurrent ?? toolsSessionIsCurrent
        return LioSelectedTripRead(server: serverTripPlans, places: chatTripPlaces, session: session,
                                   store: savedPlansStore, saved: savedPlans, conversation: conversation,
                                   boundRuntime: boundRuntime, restoring: restoringChat, journey: journeyClient != nil,
                                   serverEnabled: LioTripHomeServerTripsFeature.enabledInBuild, isCurrent: isCurrent)
    }

    private var taxiEntry: LioTaxiEntry? {
        stableEnvRef.value?.taxiEntry(
            relay: taxiRelay,
            recentDirectory: taxiRecentDirectory,
            locationConsent: locationConsent,
            savedPlans: savedPlans,
            savedPlansStore: savedPlansStore,
            serverTripPlans: serverTripPlans,
            journeySource: journeySource,
            journeyClient: journeyClient,
            session: session,
            selectedScope: selectedTrip?.scope
        )
    }

    private func refreshStableEnv(selected: LioSelectedTripRead?, hasProfilePlans: Bool) {
        guard let stableEnv = stableEnvRef.value else { return }
        let weakEnv = stableEnvRef
        stableEnv.onCheckToolsSession = toolsSessionIsCurrent
        stableEnv.onCheckSessionValid = { session?.available != false && toolsSessionIsCurrent() }
        stableEnv.onAttachChip = { chip in
            guard contextChipStore.attach(chip, currentAccountID: currentComposerAccountID) else { return }
            composerState.requestFocusOnChatAppear()
            tab = .chat
        }
        stableEnv.onAskDraft = { prefix in askLioDraft(prefix) }
        stableEnv.onPrefillTripDraft = { prefix in
            setDraft(LioTripCanvasCopy.prefill(prefix, keeping: composerState.currentText))
        }
        stableEnv.onAddPlaceFromTools = { place in
            LioPlaceTripAdd.toolAdder(
                canvasOn: LioTripCanvasFeature.enabledInBuild,
                store: LioTripCanvasStore(tripHome: tripHomeStore),
                plans: tripHomePlans
            )?(place) ?? false
        }
        stableEnv.onAddPlaceFromChat = { place in
            LioPlaceTripAdd.adder(
                canvasOn: LioTripCanvasFeature.enabledInBuild,
                store: LioTripCanvasStore(tripHome: tripHomeStore),
                plans: tripHomePlans
            )?(place) ?? .failed
        }
        stableEnv.onTripSuggestionTools = { chatRoutableTools }
        if hasProfilePlans {
            let capturedAdjustment = travelProfilePlans
            stableEnv.onAdjustTravelProfilePlans = capturedAdjustment
        } else {
            stableEnv.onAdjustTravelProfilePlans = nil
        }

        let turnRouter = stableEnv.turnRouter
        turnRouter.onResend = { turnID in
            if turnID == conversation.turns.last?.id { scrollFollowState.jumpToBottom() }
            conversation.resend(turnID)
            timing.start(turnID, language: timingLanguage)
            preparePendingQuestion()
        }
        turnRouter.onRemoveEntrance = { turnID, part in
            entering.remove(LioEntranceKey(turn: turnID, part: part))
        }
        turnRouter.onOpenPlan = { plan, zoomID in
            planZoomSource = zoomID
            planSheet = plan
        }
        turnRouter.onFirstText = { turnID, expectedConversation in
            guard ObjectIdentifier(conversation) == expectedConversation, !settingsOpen else { return }
            timing.mark(.firstText, turnID)
        }
        turnRouter.onBodyComplete = { turnID, expectedConversation in
            guard ObjectIdentifier(conversation) == expectedConversation, !settingsOpen else { return }
            timing.mark(.finished, turnID)
            completedBodies.insert(turnID)
        }
        turnRouter.onStreamingLayout = { turnID, expectedConversation in
            guard ObjectIdentifier(conversation) == expectedConversation, scenePhase == .active, tab == .chat,
                  scrollFollowState.shouldAutoScroll, conversation.turns.last?.id == turnID else { return }
            scrollThrottle.request(immediate: false) {
                guard ObjectIdentifier(conversation) == expectedConversation, scenePhase == .active, tab == .chat,
                      scrollFollowState.shouldAutoScroll, conversation.turns.last?.id == turnID else { return }
                weakEnv.value?.turnRouter.scrollProxy?.scrollTo("lio.bottom", anchor: .bottom)
            }
        }
        turnRouter.onOpenCard = { openCard($0) }
        turnRouter.onOpenMemoryNotePage = { showsMemoryNotePage = true }
        turnRouter.onOpenFollowup = { openFollowup($0) }
        turnRouter.onAskChip = { chip in _ = sendQuestion(chip.label, chipTicket: chip.ticket) }
        turnRouter.onResumePausedReads = {
            conversation.resumePausedReads()
            refreshRequest += 1
        }
        turnRouter.onFeedbackControl = { turn in feedbackControl(turn) }
        turnRouter.onFooterAppear = { turn in
            guard LioAnswerFooterFollow.shouldFollow(follows: scrollFollowState.shouldAutoScroll,
                                                     isLatest: conversation.turns.last?.id == turn.id,
                                                     exploration: turn.exploration != nil, onChat: tab == .chat,
                                                     active: scenePhase == .active) else { return }
            scrollThrottle.request(immediate: true) {
                guard scrollFollowState.shouldAutoScroll else { return }
                weakEnv.value?.turnRouter.scrollProxy?.scrollTo("lio.bottom", anchor: .bottom)
            }
        }
        turnRouter.onAnswerMemoryQuestion = { answerMemoryQuestion($0) }
        turnRouter.onChooseMemory = { choice, tag, turnID in
            guard let memoryActions else { return }
            Task { await chooseMemory(choice, tag: tag, turnID: turnID, client: memoryActions) }
        }
        turnRouter.onMarkMemoryTagSeen = { tag, expectedConversation in
            if ObjectIdentifier(conversation) == expectedConversation { seenMemoryTags.insert(tag) }
        }
        turnRouter.onDismissMemoryFeedback = { tag in
            memoryFeedback.removeValue(forKey: tag)
        }
        turnRouter.onCardShown = { turnID, expectedConversation in
            guard ObjectIdentifier(conversation) == expectedConversation else { return }
            entering.remove(LioEntranceKey(turn: turnID, part: .card))
            if scenePhase == .active, !settingsOpen, tab == .chat {
                savedCelebrations += 1
                if scrollFollowState.shouldAutoScroll, conversation.turns.last?.id == turnID {
                    scrollThrottle.request(immediate: true) {
                        guard scrollFollowState.shouldAutoScroll else { return }
                        weakEnv.value?.turnRouter.scrollProxy?.scrollTo("lio.bottom", anchor: .bottom)
                    }
                }
            }
        }
        turnRouter.onOpenItinerary = { itinerary in
            if tripLibrary != nil { tripPath = [LioTripRoute(id: itinerary.id, visit: UUID())] }
            showsAllTrips = true
            tab = .trips
        }
        turnRouter.onOpenTripsTab = {
            showsAllTrips = false
            tab = .trips
        }
        turnRouter.onUndoItinerary = { card in
            guard let tripPlan, let target = tripPlan.target else { return }
            Task {
                guard latestTripCard == card, conversation.pending == nil else { return }
                await tripPlan.undo(target)
            }
        }
        turnRouter.onUpdateQuestionDraft = { turnID, expectedConversation, value in
            if ObjectIdentifier(conversation) == expectedConversation { questionDrafts[turnID] = value }
        }
        turnRouter.onEditExplorationProfile = { turnID, expectedConversation, entry in
            guard ObjectIdentifier(conversation) == expectedConversation,
                  canRespond(to: turnID, in: conversation) else { return }
            profileEdit = ProfileEdit(owner: conversation, turnID: turnID, entry: entry)
        }
        turnRouter.onSendExplorationText = { turnID, expectedConversation, text in
            guard ObjectIdentifier(conversation) == expectedConversation,
                  canRespond(to: turnID, in: conversation) else { return }
            _ = sendQuestion(text)
        }
        turnRouter.onExplorationDisplayChange = { turn, expectedConversation, value in
            guard ObjectIdentifier(conversation) == expectedConversation else { return }
            var selection = questionDrafts[turn.id] ?? value.draft()
            selection.apply(messageID: value.messageID, questions: value.questions)
            questionDrafts[turn.id] = selection
            if !value.presentation.segments.isEmpty || !value.presentation.answer.isEmpty {
                recordExplorationBody(turn, presentation: value.presentation)
                if scrollFollowState.shouldAutoScroll, conversation.turns.last?.id == turn.id,
                   let scroll = weakEnv.value?.turnRouter.scrollProxy {
                    followReply(turn, scroll: scroll, immediate: true)
                }
            }
        }
        turnRouter.onExplorationStatusChange = { turn, expectedConversation, presentation in
            guard ObjectIdentifier(conversation) == expectedConversation else { return }
            recordExplorationBody(turn, presentation: presentation)
        }
        turnRouter.onIndicatorStart = { turnID in timing.indicatorStart(turnID) }
        turnRouter.onMarkIndicatorVisible = { turnID in timing.mark(.indicator, turnID) }
        turnRouter.onRetryReadFailure = { canReconnect in
            if canReconnect { reconnect?() }
            else { refreshRequest += 1 }
        }
        turnRouter.onShowProblemNotes = { showsProblemNotes = true }
        turnRouter.onAskAgainDraft = { questionText in
            if let text = LioAskAgainDraft.draft(question: questionText, current: composerState.currentText) { setDraft(text) }
            scrollFollowState.jumpToBottom()
            composerState.requestFocus()
        }
        turnRouter.onAskAgainUnfinished = { turnID in
            scrollFollowState.jumpToBottom()
            conversation.askAgain(turnID)
            if let pending = conversation.pending {
                timing.start(pending.id, language: timingLanguage)
            }
            preparePendingQuestion()
        }
        // AnswerBlock.v2 7-route interactive callbacks (WS3-P1-1)
        turnRouter.onOpenDriverSign = { request in
            composerState.dismissKeyboard()
            answerV2DriverSign = request
        }
        turnRouter.onOpenPlacePage = { placeID in
            composerState.dismissKeyboard()
            answerV2PlacePage = AnswerV2PlacePageItem(id: placeID)
        }
        turnRouter.onOpenESIMStore = {
            composerState.dismissKeyboard()
            showsAnswerV2ESIMStore = true
        }
        turnRouter.onOpenVerifiedSource = { url, title in
            composerState.dismissKeyboard()
            switch LioExternalLinkGate.openDecision(for: url, allowedSourceURLs: [url]) {
            case .blocked:
                followupUnavailable = true
            case .confirmInApp(let safeURL, let host):
                pendingAnswerV2Source = AnswerV2PendingSource(url: safeURL, title: title, host: host)
            }
        }
        turnRouter.onPrefillDraft = { text in
            setDraft(text)
            scrollFollowState.jumpToBottom()
            composerState.requestFocus()
        }
        turnRouter.onWishlistPlaceAdded = { _, result in
            if result == .added || result == .alreadyThere {
                haptics.play(.selection)
            }
            AccessibilityNotification.Announcement(LioWishlistReceipt(result).text(language)).post()
        }
        turnRouter.onFeatureUnavailable = {
            followupUnavailable = true
        }
    }

    var body: some View {
        // The latest session check, not the one from when this screen was made (see `rebind`).
        let _ = locationConsent?.rebind(isCurrent: toolsSessionIsCurrent)
        let currentConversation = conversation
        let pending = conversation.pending
        let canObserve = scenePhase == .active && pending == nil && !restoringChat && session?.available != false
        let tripCard = latestTripCard
        let tripPlan = tripPlan
        let selected = selectedTrip
        let hasProfilePlans = journeyClient != nil || LioTripHomeServerTripsFeature.enabledInBuild
        let _ = refreshStableEnv(selected: selected, hasProfilePlans: hasProfilePlans)
        let currentIsToolsSession = stableEnvRef.value?.isToolsSessionCurrent ?? toolsSessionIsCurrent
        let currentProfileAdjustment = stableEnvRef.value?.travelProfilePlanAdjustment
        let currentHotelFinder = stableEnvRef.value?.hotelFinder(relay: hotelRelay, sessionRevision: session?.revision)
        let currentRoadbookEnricher = stableEnvRef.value?.roadbookEnricher(allowsAI: consent.allowsAIProcessing, relay: roadbookRelay, sessionRevision: session?.revision)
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
                         sessionIsCurrent: currentIsToolsSession)
                .environment(\.lioLocalSupportDraft, activeSupportDraft)
                // Roadbooks (Tools) read the account's saved plans and keep copies in its folder.
                .environment(\.lioSavedPlans, savedPlans.available ? savedPlans : nil)
                .environment(\.lioRoadbookDirectory, roadbookDirectory)
                .environment(\.lioAddPlaceToTrip, toolsPlaceAdder)
        } me: {
            LioMeView(language: language,
                      memory: savedMemory,
                      pages: hostPages)
                .environment(\.lioMemorySuggestions, memorySuggestions)
                .environment(\.lioRoadbookDirectory, roadbookDirectory)
                .environment(\.lioMyCardsSources, currentMyCardsSources)
        }
        .environment(meProfile)
        .environment(\.lioMeSession, session)
        .environment(\.lioMessageDirectory, messageDirectory ?? LioReturnHotelTools.messageDirectory(roadbookDirectory: roadbookDirectory))
        .environment(\.lioAskLioDraft, askDraftHandler)
        .environment(\.lioAttachComposerChip, attachComposerChipHandler)
        .environment(
            \.lioCallLioLauncher,
            LioCallLioLauncherAction(id: callLioLauncherID) { guideContext, resumeGuide in
                launchCallLio(audioGuideContext: guideContext, onResumeAudioGuide: resumeGuide)
            }
        )
        .environment(\.lioReturnHotelModel, returnHotelModel)
        .environment(\.lioReplyMarkdownBlockCache, replyMarkdownBlockCache)
        // A-8 (#2852): the server's reminder records, read at launch, in the foreground and when the trip changes.
        // Inside the services transform below, so it reads the same current trip as the trip home (server trips and
        // the journey included).
        .background { if let reminderClient { LioReminderRefresher(board: reminderBoard, client: reminderClient, language: language) } }
        // #2305: the tools pick the current trip from the same list as the trip home (server trips included).
        .transformEnvironment(\.lioToolServices) { services in
            guard hasProfilePlans, let currentProfileAdjustment,
                  let source = services.get(LioTravelProfileSource.self) else { return }
            services = services.with(source.adjustingPlans(currentProfileAdjustment))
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
        .environment(\.lioConsentSessionIsCurrent, currentIsToolsSession)
        .environment(\.lioTripSuggestionTools, tripSuggestionTools)
        .environment(\.lioNearbyService, nearbyService)
        .environment(\.lioMetroNearby, metroNearby)
        .environment(\.lioHotelFinder, currentHotelFinder)
        .environment(\.lioTransportRelay, transportRelay)
        // #1747: with AI processing off nothing is sent to the model, so the roadbook's extra place details are not asked for.
        .lioRoadbookEnricher(currentRoadbookEnricher)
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
                            Text(language.pick(
                                en: "Try again",
                                zh: "重试",
                                fr: "Réessayer",
                                ja: "再試行",
                                ru: "Повторить",
                                es: "Reintentar",
                                ko: "다시 시도",
                                de: "Erneut versuchen"
                            )).frame(minHeight: 44)
                        }
                        .buttonStyle(.borderedProminent)
                        .foregroundStyle(LioTheme.onVermilion)
                        Button { showsProblemNotes = true } label: {
                            Text(language.pick(
                                en: "View problem notes",
                                zh: "查看问题记录",
                                fr: "Voir les notes d’incident",
                                ja: "問題メモを見る",
                                ru: "Посмотреть заметки о проблеме",
                                es: "Ver notas de incidencias",
                                ko: "문제 기록 보기",
                                de: "Problemhinweise ansehen"
                            ))
                                .foregroundStyle(LioTheme.inkSecondary)
                                .fixedSize(horizontal: false, vertical: true)
                                .frame(minHeight: 44)
                        }
                        .buttonStyle(.plain)
                    } else {
                        ProgressView(language.pick(
                            en: "Opening your conversation…",
                            zh: "正在打开你的对话…",
                            fr: "Ouverture de votre conversation…",
                            ja: "会話を開いています…",
                            ru: "Открываем ваш диалог…",
                            es: "Abriendo tu conversación…",
                            ko: "대화를 여는 중…",
                            de: "Unterhaltung wird geöffnet…"
                        ))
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
        .overlay(alignment: .top) {
            if callLioEngine.stage == .floatingCapsule && !showsCallLioStage {
                LioCallLioFloatingCapsuleView(engine: callLioEngine, language: language) {
                    showsCallLioStage = true
                }
                .padding(.horizontal, LioGlassMetrics.edge)
                .padding(.top, LioTheme.Spacing.xs)
                .transition(.move(edge: .top).combined(with: .opacity))
            }
        }
        .fullScreenCover(isPresented: $showsCallLioStage, onDismiss: {
            showsCallLioSOS = false
            if callLioEngine.stage == .fullStage || callLioEngine.stage == .cardDrawer {
                callLioEngine.minimizeToCapsule()
            }
        }) {
            LioCallLioStageView(
                engine: callLioEngine,
                language: language,
                onOpenSOS: {
                    showsCallLioSOS = true
                },
                onCloseView: {
                    showsCallLioSOS = false
                    showsCallLioStage = false
                }
            )
            .sheet(isPresented: $showsCallLioSOS) {
                LioEmergencySupportSheet(language: language, draftStorage: activeSupportDraft)
                    .environment(\.lioNearbyService, LioLocalAddressFeature.enabledInBuild ? nearbyService : nil)
                    .environment(\.lioLocationConsent, LioLocalAddressFeature.enabledInBuild ? locationConsent : nil)
            }
        }
        .onChange(of: callLioEngine.stage) { _, next in
            if next == .ended && showsCallLioStage {
                showsCallLioSOS = false
                showsCallLioStage = false
            }
        }
        .overlay(alignment: .topTrailing) {
            if chatControlsSuspended {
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
                    scrollThrottle.cancel()
                    scrollFollowState.reset()
                    composerState.dismissAttachments()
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
        // Isolate `router.tab` observation into a zero-UI leaf view so switching tabs via the
        // floating capsule causes zero `LioHome.body` recomputation.
        .background {
            LioRouterSideEffectsBridge(
                router: router,
                redesignLaunch: redesignLaunch,
                sessionRevision: session?.revision,
                journeyClient: journeyClient,
                journeySource: journeySource,
                onLeaveChat: {
                    chatLibrary?.continuity?.flushPosition()
                    composerState.focusesAskedDraft = false
                    composerState.dismissAttachments()
                    settingsOpen = false
                    cancelBlankRecovery()
                },
                onTabChanged: {
                    if !composerState.focusesAskedDraft { composerState.dismissKeyboard() }
                }
            )
        }
        .onChange(of: scenePhase) { _, phase in
            callLioEngine.handleScenePhaseChange(isActive: phase == .active)
            if phase != .active {
                if phase == .background {
                    chatLibrary?.continuity?.flushPositionSynchronouslyIfNeeded()
                } else {
                    flushPositionForBackground()
                }
                composerState.dismissKeyboard()
                cancelBlankRecovery()
            }
        }
        .onReceive(NotificationCenter.default.publisher(for: UIApplication.willResignActiveNotification)) { _ in
            chatLibrary?.continuity?.flushPositionSynchronouslyIfNeeded()
        }
        .onAppear {
            refreshStableEnv(selected: selected, hasProfilePlans: hasProfilePlans)
            callLioEngine.bindVoicePackCredits(store: .shared)
            callLioEngine.handleScenePhaseChange(isActive: scenePhase == .active)
        }
        .onDisappear {
            flushPositionForBackground()
            scrollThrottle.cancel()
            replyMarkdownBlockCache.reset()
            focusController.cancelAllInFlightStreams()
            motionPortraitRef.value?.pause()
            if callLioEngine.isCallActive {
                let activeEngine = callLioEngine
                Task { _ = await activeEngine.endCall(reason: .userHangup) }
            }
        }
        .task(id: Observation(active: canObserve, request: refreshRequest)) {
            if canObserve { await currentConversation.refreshTimeline() }
        }
        .task(id: selected?.key) {
            await selected?.refresh()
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
            focusController.syncAccount(to: currentComposerAccountID)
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
            Button(language.pick(en: "OK", zh: "好", fr: "OK", ja: "OK", ru: "ОК", es: "Aceptar", ko: "확인", de: "OK")) {}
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
        .fullScreenCover(item: $answerV2DriverSign) { request in
            LioDriverSign(
                language: language,
                nameZH: request.nameZH,
                nameEN: request.nameEN,
                addressZH: request.addressZH,
                requestZH: request.requestZH,
                identifierPrefix: "lio.answer.v2.driver"
            )
        }
        .sheet(item: $answerV2PlacePage) { item in
            NavigationStack {
                LioPlacePage(
                    placeID: item.id,
                    language: language,
                    onAddToTrip: placeAdder.map { add -> @MainActor (LioPlace) -> LioWishlistReceipt in
                        { place in LioWishlistReceipt(add(place)) }
                    },
                    onOpenPlace: { other in
                        answerV2PlacePage = AnswerV2PlacePageItem(id: other)
                    }
                )
                .navigationBarTitleDisplayMode(.inline)
                .toolbar {
                    ToolbarItem(placement: .topBarTrailing) {
                        Button(LioPlaceBubbleCopy.close.text(language)) {
                            answerV2PlacePage = nil
                        }
                        .accessibilityIdentifier("lio.answer.v2.place.close")
                    }
                }
            }
        }
        .sheet(isPresented: $showsAnswerV2ESIMStore) {
            NavigationStack {
                LioESIMStoreView(language: language)
                    .toolbar {
                        ToolbarItem(placement: .topBarTrailing) {
                            Button(LioTripPlanEPassCopy.closeButton(language)) {
                                showsAnswerV2ESIMStore = false
                            }
                            .accessibilityIdentifier("lio.answer.v2.esim.close")
                        }
                    }
            }
        }
        .alert(
            LioTripLocaleCopy.pick(
                language,
                en: "Open external site?",
                zh: "打开外部网站？",
                fr: "Ouvrir un site externe ?",
                ja: "外部サイトを開きますか？",
                ru: "Открыть внешний сайт?",
                es: "¿Abrir sitio externo?",
                ko: "외부 사이트를 여시겠습니까?",
                de: "Externe Website öffnen?"
            ),
            isPresented: Binding(
                get: { pendingAnswerV2Source != nil },
                set: { if !$0 { pendingAnswerV2Source = nil } }
            ),
            presenting: pendingAnswerV2Source
        ) { pending in
            Button(LioTripLocaleCopy.pick(
                language,
                en: "Open in app",
                zh: "在应用内打开",
                fr: "Ouvrir dans l'app",
                ja: "アプリ内で開く",
                ru: "Открыть в приложении",
                es: "Abrir en la app",
                ko: "앱 내에서 열기",
                de: "In der App öffnen"
            )) {
                let target = pending
                pendingAnswerV2Source = nil
                answerV2SafariDestination = LioSafariDestination.official(
                    url: target.url,
                    name: target.title,
                    language: language
                )
            }
            Button(LioTripPlanEPassCopy.closeButton(language), role: .cancel) {
                pendingAnswerV2Source = nil
            }
        } message: { pending in
            Text(LioTripLocaleCopy.pick(
                language,
                en: "This link opens \(pending.host) outside Go2China.",
                zh: "此链接将在应用内打开外部站点 \(pending.host)。",
                fr: "Ce lien ouvrira \(pending.host) en dehors de Go2China.",
                ja: "このリンクは Go2China 外部の \(pending.host) を開きます。",
                ru: "Эта ссылка откроет внешний сайт \(pending.host).",
                es: "Este enlace abrirá \(pending.host) fuera de Go2China.",
                ko: "이 링크는 Go2China 외부 사이트(\(pending.host))를 엽니다.",
                de: "Dieser Link öffnet \(pending.host) außerhalb von Go2China."
            ))
        }
        .lioInAppSafari(item: $answerV2SafariDestination, language: language)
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
                .background {
                    LioServerTripsReadBridge(
                        router: router,
                        enabled: journeyClient == nil && LioTripHomeServerTripsFeature.enabledInBuild,
                        sessionRevision: session?.revision,
                        revision: tripListRevision,
                        localIDs: savedPlans.plans.map(\.tripID),
                        chatTripIDs: conversation.itineraries.map(\.id),
                        library: tripLibrary,
                        serverTripPlans: serverTripPlans
                    )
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

    /// A 「去办」 chip (#1979): the chat opens and the sentence is sent as a question; if the chat will not take it, the
    /// sentence waits in the message box.
    private func askFromTrips(_ sentence: String) {
        tab = .chat
        if case .draft(let text) = LioTodoChipAsk.run(sentence, currentDraft: composerState.currentText, send: { sendQuestion($0) }) { setDraft(text) }
    }

    private var askDraftHandler: ((String) -> Void)? {
        guard LioAskLioBar.enabled else { return nil }
        return stableEnvRef.value?.askDraft
    }

    private func askLioDraft(_ prefix: String) {
        if case .draft(let text) = LioTodoChipAsk.run(prefix, currentDraft: composerState.currentText, send: { _ in false }) {
            setDraft(text)
        }
        composerState.requestFocusOnChatAppear()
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
            planFollowUp = language.pick(
                en: "Change day \(day) of “\(plan.title)”: ",
                zh: "调整「\(plan.title)」第 \(day) 天：",
                fr: "Modifier le jour \(day) de « \(plan.title) » : ",
                ja: "「\(plan.title)」の\(day)日目を変更：",
                ru: "Изменить день \(day) в «\(plan.title)»: ",
                es: "Cambiar el día \(day) de «\(plan.title)»: ",
                ko: "'\(plan.title)' \(day)일차 변경: ",
                de: "Tag \(day) von „\(plan.title)“ ändern: "
            )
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
        if composerState.currentText.isEmpty { setDraft(followUp) }
        // From the chat the composer is focused; from Trips the chat opens with the text ready (switching tabs
        // ends typing, and focusing during that transition is not reliable).
        if tab == .chat { composerState.requestFocus() } else { tab = .chat }
    }

    private var showsRedesignedChatHome: Bool {
        redesignChatHome && opening == .beforeNext && !conversation.hasTurns
            && conversation.timelineFailure == nil && conversation.hasLoadedTimeline
    }

    @ViewBuilder
    private func chatMessages(_ scroll: ScrollViewProxy) -> some View {
        LioV4ArchivedHistoryCapsule(controller: focusController, language: language).equatable()
        let pending = conversation.pending
        let earlierID = conversation.nextBefore.map { Data($0.utf8) }
        if let chatID, let retained = chatLibrary?.continuity?.retainedUnsent[chatID] {
            ForEach(Array(retained.enumerated()), id: \.offset) { _, question in
                VStack(alignment: .leading, spacing: 8) {
                    Text(language.pick(
                        en: "Unsent message",
                        zh: "未发送的内容",
                        fr: "Message non envoyé",
                        ja: "未送信のメッセージ",
                        ru: "Неотправленное сообщение",
                        es: "Mensaje sin enviar",
                        ko: "전송되지 않은 메시지",
                        de: "Nicht gesendete Nachricht"
                    ))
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
            Text(language.pick(
                en: "This draft has no confirmed conversation. Sending is paused. You can read past chats in Settings.",
                zh: "这份草稿没有已确认的对话，暂时无法发送。可在设置里只读查看旧对话。",
                fr: "Ce brouillon n’a pas de conversation confirmée. L’envoi est en pause. Vous pouvez lire vos anciens échanges dans Réglages.",
                ja: "この下書きには確定した会話がないため送信を一時停止しています。過去の会話は設定から閲覧できます。",
                ru: "У этого черновика нет подтверждённого диалога. Отправка приостановлена. Прошлые чаты можно прочитать в Настройках.",
                es: "Este borrador no tiene una conversación confirmada. El envío está en pausa. Puedes leer chats anteriores en Ajustes.",
                ko: "이 초안에는 확인된 대화가 없어 전송이 일시 중지되었습니다. 이전 대화는 설정에서 볼 수 있습니다.",
                de: "Dieser Entwurf hat noch keine bestätigte Unterhaltung. Das Senden ist pausiert. Frühere Chats findest du in den Einstellungen."
            ))
                .accessibilityIdentifier("lio.chat.unconfirmed-draft")
            if canRecoverBlank {
                Button(language.pick(
                    en: "Continue an existing chat",
                    zh: "继续已有对话",
                    fr: "Continuer un échange existant",
                    ja: "既存の会話を続ける",
                    ru: "Продолжить существующий чат",
                    es: "Continuar un chat existente",
                    ko: "기존 대화 이어가기",
                    de: "Bestehenden Chat fortsetzen"
                )) {
                    composerState.dismissKeyboard()
                    blankRecovery = chatLibrary?.blankRecovery(session: session, bound: boundRuntime, active: chatID,
                                                              isCurrent: toolsSessionIsCurrent)
                }
                .buttonStyle(.bordered)
                .accessibilityIdentifier("lio.chat.resume")
            }
        } else if !conversation.hasTurns && conversation.timelineFailure == nil {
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
                                        composerState.requestFocus()
                                    },
                                    hasRestoredHistory: selectedChat != nil || conversation.nextBefore != nil || opening != .beforeNext,
                                    urgentActive: showsEmergencySupport,
                                    dismissScope: LioStageBannerDismissals.scope(for: messageDirectory))
                        .id(tripHomeStore?.id)
                } else {
                    if opening == .beforeNext { openingMessage }
                }
            } else if conversation.timelineUnavailable {
                Text(language.pick(
                    en: "Couldn’t show earlier messages. Try again.",
                    zh: "暂时看不到更早的消息，请再试一次。",
                    fr: "Impossible d’afficher les messages précédents. Réessayez.",
                    ja: "以前のメッセージを表示できませんでした。もう一度お試しください。",
                    ru: "Не удалось показать ранние сообщения. Попробуйте ещё раз.",
                    es: "No se pudieron mostrar los mensajes anteriores. Inténtalo de nuevo.",
                    ko: "이전 메시지를 불러오지 못했습니다. 다시 시도해 주세요.",
                    de: "Frühere Nachrichten konnten nicht geladen werden. Bitte erneut versuchen."
                ))
                Button { refreshRequest += 1 } label: {
                    Text(language.pick(
                        en: "Try reading again",
                        zh: "再次查看",
                        fr: "Réessayer",
                        ja: "もう一度読み込む",
                        ru: "Попробовать снова",
                        es: "Intentar de nuevo",
                        ko: "다시 불러오기",
                        de: "Erneut laden"
                    ))
                        .frame(maxWidth: .infinity, minHeight: 44, alignment: .leading)
                        .contentShape(Rectangle())
                }
                .accessibilityIdentifier("lio.read.retry")
            } else {
                ProgressView().accessibilityLabel(language.pick(
                    en: "Opening your conversation…",
                    zh: "正在打开你的对话…",
                    fr: "Ouverture de votre conversation…",
                    ja: "会話を開いています…",
                    ru: "Открываем ваш диалог…",
                    es: "Abriendo tu conversación…",
                    ko: "대화를 여는 중…",
                    de: "Unterhaltung wird geöffnet…"
                ))
            }
        }
        let lastTurnID = conversation.latestTurnID
        let latestCard = latestTripCard
        let askTurnID = memoryGate == .ask ? memoryAskTurnID : nil
        let currentSavePhrase = savePhraseHandler
        let currentHasPlaceAdder = placeAdder != nil
        let placeImagesOn = LioRedesignFlags.current[.placeImages]
        let hasPendingTurn = pending != nil
        let canRespondNow = canRespondToChat
        let feedbackBusyNow = feedbackBusy
        let hasPendingFeedbackNow = pendingFeedback?.isEmpty != true
        let memoryDisabledNow = memoryBusy || memoryPending
        let tripUnrollOn = redesignTripFlags[.unroll]
        let _ = (stableEnvRef.value?.turnRouter.scrollProxy = scroll)
        let rowBuilder: (LioTurn) -> LioTurnRowProps = { turn in
            makeTurnRowProps(
                turn: turn,
                earlierID: earlierID,
                lastTurnID: lastTurnID,
                latestCard: latestCard,
                memoryAskTurnID: askTurnID,
                hasPending: hasPendingTurn,
                canRespondToChat: canRespondNow,
                feedbackBusy: feedbackBusyNow,
                hasPendingFeedback: hasPendingFeedbackNow,
                memoryDisabled: memoryDisabledNow,
                savePhraseHandler: currentSavePhrase,
                hasPlaceAdder: currentHasPlaceAdder,
                placeImagesEnabled: placeImagesOn,
                tripUnrollEnabled: tripUnrollOn
            )
        }
        // Historical stable list and active streaming bubble are isolated into separate leaf views so
        // batched streaming updates only invalidate the single live bubble while historical rows and
        // `LioHome.body` perform zero recomputation.
        if let activeEnv = stableEnvRef.value {
            LioChatHistoryListView(
                conversation: conversation,
                tripZoomNamespace: tripZoomNamespace,
                router: activeEnv.turnRouter,
                chatPlaceAdder: activeEnv.chatPlaceAdder,
                makeRowProps: rowBuilder,
                openingContent: { openingMessage },
                earlierContent: { earlierMessages(scroll) }
            )
            LioLiveStreamingBubbleView(
                conversation: conversation,
                liveTurnStore: conversation.liveTurnStore,
                tripZoomNamespace: tripZoomNamespace,
                router: activeEnv.turnRouter,
                chatPlaceAdder: activeEnv.chatPlaceAdder,
                scrollFollowState: $scrollFollowState,
                makeRowProps: rowBuilder,
                openingContent: { openingMessage },
                earlierContent: { earlierMessages(scroll) },
                onFollowStreaming: { turn in
                    followReply(turn, scroll: scroll, immediate: false)
                }
            )
        }
        // Build 115 Call Lio: strictly ONE collapsible call summary card settled into the chat stream per call.
        if !callLioEngine.recentSummaries.isEmpty {
            ForEach(callLioEngine.recentSummaries) { summary in
                LioCallLioSummaryCardView(summary: summary, language: language)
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
            Text(language.pick(
                en: "Waiting to save your choice…",
                zh: "正在等待保存你的选择…",
                fr: "Enregistrement de votre choix…",
                ja: "選択を保存しています…",
                ru: "Сохраняем ваш выбор…",
                es: "Guardando tu elección…",
                ko: "선택을 저장하는 중…",
                de: "Auswahl wird gespeichert…"
            ))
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
    private var motionPortraitSheetOccluded: Bool {
        showsEmergencySupport
            || showsCallLioStage
            || showsProblemNotes
            || showsMemoryNotePage
            || blankRecovery != nil
            || profileEdit != nil
            || showsPendingFeedback
            || feedbackDetails != nil
            || planSheet != nil
            || chatReviewAsking
            || answerV2DriverSign != nil
            || answerV2PlacePage != nil
            || showsAnswerV2ESIMStore
            || answerV2SafariDestination != nil
    }
    private var motionPortraitCanListen: Bool {
        !motionPortraitSuspended
            && conversation.timelineFailure == nil
            && !conversation.timelineUnavailable
            && !selectedBlank
            && consent.allowsAIProcessing
    }

    private var chat: some View {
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
                            .lioLegacyBottomScrollDetach(
                                onInteractionChange: { interacting in
                                    if interacting { scrollThrottle.cancel() }
                                    scrollFollowState.setUserInteracting(interacting)
                                },
                                onUserScrolledUp: {
                                    scrollThrottle.cancel()
                                    scrollFollowState.userScrolledUp()
                                },
                                onNearBottomChange: { isNearBottom, isUserDriven in
                                    if isNearBottom {
                                        scrollFollowState.updateScrollGeometry(distanceFromBottom: 0, allowDetach: false)
                                    } else if isUserDriven {
                                        scrollThrottle.cancel()
                                        scrollFollowState.userScrolledUp()
                                    }
                                }
                            )
                    }
                    .contentMargins(.top, headerTopMargin, for: .scrollContent)
                    .contentMargins(.top, headerTopMargin, for: .scrollIndicators)
                    .scrollContentBackground(.hidden)
                    .contentShape(Rectangle())
                    .scrollDismissesKeyboard(.interactively)
                    .lioBottomScrollTracking(
                        onInteractionChange: { interacting in
                            if interacting { scrollThrottle.cancel() }
                            scrollFollowState.setUserInteracting(interacting)
                        },
                        onUserScrolledUp: {
                            scrollThrottle.cancel()
                            scrollFollowState.userScrolledUp()
                        },
                        onNearBottomChange: { isNearBottom, isUserDriven in
                            if isNearBottom {
                                scrollFollowState.updateScrollGeometry(
                                    distanceFromBottom: 0,
                                    allowDetach: false
                                )
                            } else if isUserDriven {
                                scrollThrottle.cancel()
                                scrollFollowState.userScrolledUp()
                            } else {
                                scrollFollowState.updateScrollGeometry(
                                    distanceFromBottom: LioScrollFollowState.defaultBottomThreshold + 1,
                                    allowDetach: false
                                )
                            }
                        }
                    )
                    .onChange(of: conversation.latestTurnID) { _, nextID in
                        guard nextID != nil else { return }
                        if scrollFollowState.shouldAutoScroll {
                            scrollThrottle.request(immediate: true) {
                                guard scrollFollowState.shouldAutoScroll else { return }
                                if reduceMotion { scroll.scrollTo("lio.bottom", anchor: .bottom) }
                                else { withAnimation(LioTheme.Motion.change) { scroll.scrollTo("lio.bottom", anchor: .bottom) } }
                            }
                        } else if !scrollFollowState.isFollowing {
                            scrollFollowState.receiveNewTurn()
                        }
                    }
                    .onChange(of: conversation.latestTurnStatus) { _, status in
                        if status == .finished, let latest = conversation.turns.last, latest.answer.isEmpty {
                            timing.mark(.finished, latest.id)
                        }
                        if scrollFollowState.isFollowing, status == .finished, let latest = conversation.turns.last {
                            followReply(latest, scroll: scroll, immediate: true)
                        }
                    }
                    .onChange(of: jumpRequest) { _, _ in
                        scrollFollowState.jumpToBottom()
                        scrollThrottle.request(immediate: true) {
                            withAnimation(LioScrollToBottomMetrics.presentationAnimation(reduceMotion: reduceMotion)) {
                                scroll.scrollTo("lio.bottom", anchor: .bottom)
                            }
                        }
                    }
                    .lioRedesignLaunchBlock(1, enabled: redesignLaunch)
                    LioStatusBarSoftener()
                    LioAttachmentsDismissScrim(composerState: composerState, reduceMotion: reduceMotion)
                    floatingControls
                        .lioRedesignLaunchBlock(0, enabled: redesignLaunch)
                }
                if let continuity = chatLibrary?.continuity, continuity.positionIssue != nil {
                    positionSaveNotice(continuity).lioRedesignLaunchBlock(2, enabled: redesignLaunch)
                }
                if !consent.allowsAIProcessing {
                    // Keep the composer above the keyboard when large type makes the notice taller than the space left.
                    ViewThatFits(in: .vertical) {
                        aiOffPromptBanner
                        ScrollView { aiOffPromptBanner }
                    }
                }
                composer.lioHandoffEntrance(.composer)
            }
        }
        .lioRedesignLaunch(enabled: redesignLaunch, language: language, tripHome: tripHomeStore)
        .background {
            LioV4PureShowCardHost(controller: focusController, language: language).equatable()
        }
        .onAppear {
            if consent?.needsAIOptInPrompt == true && !aiOptInPromptDismissedThisRun && !settingsOpen {
                showsAIOptInConsent = true
            }
        }
        .onChange(of: consent?.needsAIOptInPrompt) { _, shouldAsk in
            if shouldAsk == true && !aiOptInPromptDismissedThisRun && !settingsOpen {
                showsAIOptInConsent = true
            }
        }
        .sheet(isPresented: $showsAIOptInConsent, onDismiss: {
            aiOptInPromptDismissedThisRun = true
        }) {
            LioAIOptInConsentSheet(
                language: language,
                isReconfirmation: consent?.needsAIReconfirmation == true,
                region: consent?.activeRegion ?? .defaultRegion
            ) { allow in
                if consent?.setAIProcessing(allow, isCurrent: toolsSessionIsCurrent) == true {
                    aiOptInPromptDismissedThisRun = true
                    showsAIOptInConsent = false
                } else {
                    aiOptInSaveFailed = true
                }
            }
        }
        .alert(language.pick(
            en: "Could not save your choice. Try again.",
            zh: "没能保存你的选择，请再试一次。",
            fr: "Impossible d’enregistrer votre choix. Réessayez.",
            ja: "選択を保存できませんでした。もう一度お試しください。",
            ru: "Не удалось сохранить выбор. Попробуйте ещё раз.",
            es: "No se pudo guardar tu elección. Inténtalo de nuevo.",
            ko: "선택을 저장하지 못했습니다. 다시 시도해 주세요.",
            de: "Deine Auswahl konnte nicht gespeichert werden. Bitte versuche es erneut."
        ), isPresented: $aiOptInSaveFailed) {
            Button(language.pick(en: "OK", zh: "好", fr: "OK", ja: "OK", ru: "ОК", es: "Aceptar", ko: "확인", de: "OK")) {}
        }
        // #2790: asked once, only once the server has said
        // whether this account already chose.
        .sheet(isPresented: Binding(get: { chatReviewAsking }, set: { _ in })) {
            LioChatReviewConsentSheet(language: language) { granted in
                if chatReview?.set(granted, isCurrent: toolsSessionIsCurrent) != true { chatReviewFailed = true }
            }
        }
        .alert(LioChatReviewConsentCopy.failed(language), isPresented: $chatReviewFailed) {
            Button(language.pick(en: "OK", zh: "好", fr: "OK", ja: "OK", ru: "ОК", es: "Aceptar", ko: "확인", de: "OK")) {}
        }
    }

    private var aiOffPromptBanner: some View {
        VStack(alignment: .leading, spacing: LioTheme.Spacing.xs) {
            LioAIOffNotice(language: language)
            if consent != nil {
                Button {
                    showsAIOptInConsent = true
                } label: {
                    Text(LioConsentCopy.allowAI(language))
                        .font(.subheadline.weight(.semibold))
                        .foregroundStyle(LioTheme.vermilion)
                        .frame(minHeight: 44, alignment: .leading)
                        .contentShape(Rectangle())
                }
                .buttonStyle(.plain)
                .padding(.horizontal, LioTheme.Spacing.md)
                .padding(.bottom, LioTheme.Spacing.xs)
                .accessibilityIdentifier("lio.consent.ai-off.turn-on")
            }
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
        return canRespondToChat && !conversation.hasTurns
            && chatLibrary?.continuity?.positionIssue == nil && toolsSessionIsCurrent()
    }

    private func cancelBlankRecovery() {
        blankRecovery?.cancel()
        blankRecovery = nil
    }

    private func continueChat(_ recovery: LioBlankRecovery, review: LioBlankRecovery.Review) throws {
        guard blankRecovery === recovery, router.tab == .chat, canRecoverBlank, let position = chatLibrary?.continuity else {
            throw SessionRefreshFailure.changedConversation
        }
        let chat = try recovery.confirm(review, session: session, currentDraft: composerState.currentText)
        conversation.suspendForSessionRefresh()
        selectedChat = chat
        conversation = LioConversation(service: chat.service)
        composerState.setProgrammaticDraft(position.draft)
        questionDrafts = [:]
        profileEdit = nil
        opening = .hidden
        tripPath = []
        memoryNotice = nil
        scrollThrottle.cancel()
        scrollFollowState.reset()
        composerState.dismissAttachments()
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
                        Text(language.pick(
                            en: "Sample replies only",
                            zh: "仅提供演示回答",
                            fr: "Réponses d’exemple uniquement",
                            ja: "サンプル回答のみ",
                            ru: "Только демонстрационные ответы",
                            es: "Solo respuestas de ejemplo",
                            ko: "예시 답변만 제공",
                            de: "Nur Beispielantworten"
                        ))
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
            .navigationTitle(language.pick(
                en: "Settings",
                zh: "设置",
                fr: "Réglages",
                ja: "設定",
                ru: "Настройки",
                es: "Ajustes",
                ko: "설정",
                de: "Einstellungen"
            ))
            .navigationBarTitleDisplayMode(.inline)
        }
    }

    private var sessionRecoveryBanner: some View {
        HStack(alignment: .center, spacing: 12) {
            if let failure = restoreChatFailure {
                RunReadableText(text: failure.message(language), color: LioTheme.ink)
                    .accessibilityIdentifier("lio.session.notice")
                Button(language.pick(en: "Try again", zh: "重试", fr: "Réessayer", ja: "再試行", ru: "Повторить", es: "Reintentar", ko: "다시 시도", de: "Erneut versuchen")) { restoreChatRequest += 1 }
                    .frame(minHeight: 44)
                    .accessibilityIdentifier("lio.session.retry")
            } else if session?.showsRetry == true {
                RunReadableText(text: session?.problem?.message(language)
                    ?? language.pick(
                        en: "Couldn’t connect. Your sign-in is still saved.",
                        zh: "暂时连接不上，登录信息仍已保留。",
                        fr: "Connexion impossible. Votre session reste enregistrée.",
                        ja: "接続できませんでした。サインイン状態は保持されています。",
                        ru: "Не удалось подключиться. Ваш вход сохранён.",
                        es: "No se pudo conectar. Tu sesión sigue guardada.",
                        ko: "연결하지 못했습니다. 로그인 정보는 그대로 유지됩니다.",
                        de: "Verbindung fehlgeschlagen. Deine Anmeldung bleibt gespeichert."
                    ), color: LioTheme.ink)
                    .accessibilityIdentifier("lio.session.notice")
                if let reconnect {
                    Button(language.pick(en: "Try again", zh: "重试", fr: "Réessayer", ja: "再試行", ru: "Повторить", es: "Reintentar", ko: "다시 시도", de: "Erneut versuchen"), action: reconnect)
                        .frame(minHeight: 44)
                        .accessibilityIdentifier("lio.session.retry")
                }
            } else {
                ProgressView()
                RunReadableText(text: language.pick(
                    en: "Restoring your chat…",
                    zh: "正在恢复对话…",
                    fr: "Restauration de votre discussion…",
                    ja: "会話を復元しています…",
                    ru: "Восстанавливаем чат…",
                    es: "Restaurando tu chat…",
                    ko: "대화를 복원하는 중…",
                    de: "Chat wird wiederhergestellt…"
                ), color: LioTheme.ink)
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
            Button(language.pick(
                en: "Earlier messages",
                zh: "更早的消息",
                fr: "Messages précédents",
                ja: "以前のメッセージ",
                ru: "Ранние сообщения",
                es: "Mensajes anteriores",
                ko: "이전 메시지",
                de: "Frühere Nachrichten"
            )) {
                scrollThrottle.cancel()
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
                Text(language.pick(
                    en: "Couldn’t show earlier messages. Try again.",
                    zh: "暂时看不到更早的消息，请再试一次。",
                    fr: "Impossible d’afficher les messages précédents. Réessayez.",
                    ja: "以前のメッセージを表示できませんでした。もう一度お試しください。",
                    ru: "Не удалось показать ранние сообщения. Попробуйте ещё раз.",
                    es: "No se pudieron mostrar los mensajes anteriores. Inténtalo de nuevo.",
                    ko: "이전 메시지를 불러오지 못했습니다. 다시 시도해 주세요.",
                    de: "Frühere Nachrichten konnten nicht geladen werden. Bitte erneut versuchen."
                ))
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
                if motionPortraitEnabled, let motionPortraitController = motionPortraitRef.value {
                    LioChatHeaderPortraitSlot(
                        conversation: conversation,
                        router: router,
                        controller: motionPortraitController,
                        composerState: composerState,
                        isSceneActive: scenePhase == .active,
                        settingsOpen: settingsOpen,
                        sessionSuspended: motionPortraitSuspended,
                        enabled: motionPortraitEnabled,
                        isOccluded: motionPortraitSheetOccluded,
                        canListen: motionPortraitCanListen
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
                    composerState.dismissKeyboard()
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
                .accessibilityLabel(language.pick(
                    en: "Settings",
                    zh: "设置",
                    fr: "Réglages",
                    ja: "設定",
                    ru: "Настройки",
                    es: "Ajustes",
                    ko: "설정",
                    de: "Einstellungen"
                ))
                // Settings replaced the old menu, which said "busy" while the chat could not respond. Keep that
                // value: a pending memory choice or trip update can show only a waiting line, with no spinner.
                .accessibilityValue(canRespondToChat ? "" : language.pick(
                    en: "Busy",
                    zh: "处理中",
                    fr: "Occupé",
                    ja: "処理中",
                    ru: "Занято",
                    es: "Ocupado",
                    ko: "처리 중",
                    de: "Beschäftigt"
                ))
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

    /// SOS keeps its rule: always 1-tap reachable (even when `showsTools == false`) to open the zero-I/O
    /// `LioV4OfflineEmergencyCardView`; while suspended, the undisabled root overlay draws it instead.
    @ViewBuilder private var chatRightControls: some View {
        if !chatControlsSuspended {
            LioEmergencySupportButton(language: language, headerCircle: true) {
                composerState.dismissKeyboard()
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
        language.pick(
            en: "Hi, I'm Lio. Tell me the city, how many days you have and what you enjoy, and I'll plan where to go and how to get around each day. Where are you headed?",
            zh: "你好，我是 Lio。告诉我城市、天数和喜好，我帮你排好每天去哪、怎么走。这次想去哪儿？",
            fr: "Bonjour, je suis Lio. Indiquez-moi la ville, le nombre de jours et ce que vous aimez : je préparerai vos étapes et trajets chaque jour. Où allez-vous ?",
            ja: "こんにちは、Lio です。行きたい都市、日数、好みを教えていただければ、毎日のスポットと移動ルートをご提案します。どちらへ行かれますか？",
            ru: "Привет, я Lio. Назовите город, количество дней и ваши интересы — я составлю маршрут по дням и подскажу дорогу. Куда вы направляетесь?",
            es: "Hola, soy Lio. Dime la ciudad, cuántos días tienes y qué te gusta, y planificaré adónde ir y cómo moverte cada día. ¿Adónde vas?",
            ko: "안녕하세요, Lio예요. 여행할 도시, 일정 기간, 취향을 알려주시면 매일 갈 곳과 이동 방법을 짜드릴게요. 어디로 가시나요?",
            de: "Hi, ich bin Lio. Nenn mir die Stadt, wie viele Tage du hast und was dir gefällt — ich plane für jeden Tag Orte und Wege. Wohin geht es?"
        )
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
                        Label(language.pick(
                            en: "Copy",
                            zh: "复制",
                            fr: "Copier",
                            ja: "コピー",
                            ru: "Копировать",
                            es: "Copiar",
                            ko: "복사",
                            de: "Kopieren"
                        ), systemImage: "doc.on.doc")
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
        if !reduceMotion { composerState.bumpSendBounce() }
        haptics.play(.sent)
        composerState.dismissAttachments()
        if let id = conversation.pending?.id {
            timing.start(id, language: timingLanguage)
            entering.formUnion([LioEntranceKey(turn: id, part: .question), LioEntranceKey(turn: id, part: .answer),
                                LioEntranceKey(turn: id, part: .answerTail)])
        }
        preparePendingQuestion()
        chatLibrary?.continuity?.flushPosition()
        if showedWelcome, let id = conversation.pending?.id { opening = .before(id) }
        else if opening == .beforeNext { opening = .hidden }
        composerState.dismissKeyboard()
        return true
    }

    private var prefillTripDraft: @MainActor (String) -> Void {
        stableEnvRef.value?.prefillTripDraft ?? { @MainActor _ in }
    }

    private func setDraft(_ value: String) {
        composerState.setProgrammaticDraft(value)
        chatLibrary?.continuity?.updateDraft(value, for: chatID)
    }

    private func launchCallLio(
        audioGuideContext: LioCallLioAudioGuideContext? = nil,
        onResumeAudioGuide: (@MainActor () -> Void)? = nil
    ) {
        composerState.dismissKeyboard()
        showsCallLioStage = true
        Task {
            await callLioEngine.startCall(
                language: language,
                audioGuideContext: audioGuideContext,
                onResumeAudioGuide: onResumeAudioGuide
            )
        }
    }

    private func submitComposerMessage(_ outgoing: String) -> Bool {
        if let continuity = chatLibrary?.continuity {
            var sent = false
            continuity.withPositionChange {
                if sendQuestion(outgoing) {
                    setDraft("")
                    contextChipStore.remove()
                    sent = true
                }
            }
            return sent
        } else if sendQuestion(outgoing) {
            setDraft("")
            contextChipStore.remove()
            return true
        }
        return false
    }

    private func positionSaveNotice(_ position: LioChatContinuity) -> some View {
        HStack(alignment: .center, spacing: 12) {
            RunReadableText(text: language.pick(
                en: "Draft isn’t saved on this device yet.",
                zh: "草稿暂未保留在本机。",
                fr: "Le brouillon n’est pas encore enregistré sur cet appareil.",
                ja: "下書きはまだこの端末に保存されていません。",
                ru: "Черновик ещё не сохранён на этом устройстве.",
                es: "El borrador aún no está guardado en este dispositivo.",
                ko: "초안이 아직 이 기기에 저장되지 않았습니다.",
                de: "Der Entwurf ist noch nicht auf diesem Gerät gespeichert."
            ), color: LioTheme.ink)
                .frame(maxWidth: .infinity, alignment: .leading)
                .accessibilityIdentifier("lio.position.notice")
            Button { position.retryKeepingPosition() } label: {
                Text(language.pick(en: "Retry", zh: "重试", fr: "Réessayer", ja: "再試行", ru: "Повторить", es: "Reintentar", ko: "다시 시도", de: "Wiederholen"))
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
        stableEnvRef.value?.attachComposerChip ?? LioAttachContextChipAction(id: UUID()) { _ in }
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
        let available = session?.available != false && toolsSessionIsCurrent()
        let ownerKey = hostPages?.profile?.owner.map { "\($0.environment.uuidString)/\($0.account.uuidString)" }
        let resolvedRoadbook = roadbookDirectory ?? messageDirectory.map {
            LioAccountFolders.roadbooks(inMessageDirectory: $0)
        }
        return stableEnvRef.value?.myCardsSources(
            available: available,
            ownerKey: ownerKey,
            roadbookDirectory: resolvedRoadbook,
            currentCity: available && ownerKey != nil ? currentTripCity : nil
        )
    }

    private var savePhraseHandler: LioSavePhraseAction? {
        stableEnvRef.value?.savePhrase(
            featureEnabled: LioMyCardsFeature.enabledInBuild,
            messageDirectory: messageDirectory ?? LioReturnHotelTools.messageDirectory(roadbookDirectory: roadbookDirectory),
            hostHandler: hostSavePhrase
        )
    }

    private func syncComposerTripState() async {
        contextChipStore.syncAccount(to: currentComposerAccountID)
        let journeyHasTrip = currentJourneyStore?.visibleSnapshot?.journey != nil
        guard let tripHomeStore else {
            contextChipStore.syncTripState(hasActiveTrip: journeyHasTrip || !savedPlans.plans.isEmpty, endedPlanIDs: [])
            return
        }
        guard tripHomeStore.current, tripHomeModel.storeID == tripHomeStore.id else { return }
        await tripHomeModel.reloadAsync()
        let ended = tripHomeModel.endedPlanIDs
        let activePlans = tripHomePlans.filter { !ended.contains($0.tripID) }
        contextChipStore.syncTripState(
            hasActiveTrip: journeyHasTrip || tripHomeModel.profile != nil || !activePlans.isEmpty,
            endedPlanIDs: ended
        )
    }

    /// The Ask Lio composer (2026-12-07): hosted in an independent `LioComposerView` + `LioComposerInputRow`
    /// so `@State draft` and `@FocusState typing` never invalidate `LioHome.body`, history rows, or navigation.
    private var composer: some View {
        let owner = conversation
        let activeAccountID = currentComposerAccountID
        let tripSyncKey = LioComposerTripSyncKey(
            accountID: activeAccountID,
            storeID: tripHomeStore?.id,
            active: scenePhase == .active,
            hasProfile: tripHomeModel.profile != nil,
            endedPlanIDs: tripHomeModel.endedPlanIDs,
            planIDs: tripHomePlans.map(\.tripID),
            journeyID: currentJourneyStore?.visibleSnapshot?.journey?.journeyID,
            journeyTripID: currentJourneyStore?.visibleSnapshot?.trip?.tripID
        )
        let startCallLioAction: (@MainActor () -> Void)? = LioCallLioFeature.isEnabledInBuild ? { @MainActor in
            launchCallLio()
        } : nil
        return LioComposerView(
            state: composerState,
            contextChipStore: contextChipStore,
            focusController: focusController,
            scrollFollowState: scrollFollowState,
            router: router,
            language: language,
            activeAccountID: activeAccountID,
            selectedBlank: selectedBlank,
            hasPending: conversation.pending != nil,
            hasMessages: conversation.hasTurns,
            settingsOpen: settingsOpen,
            allowsAIProcessing: consent.allowsAIProcessing,
            tripSyncKey: tripSyncKey,
            routableTools: { chatRoutableTools },
            onDraftChange: { value in
                if conversation === owner {
                    chatLibrary?.continuity?.updateDraft(value, for: chatID)
                }
            },
            onSend: { outgoing in
                submitComposerMessage(outgoing)
            },
            onStartCallLio: startCallLioAction,
            onOpenTool: { tool in
                if let route = LioRoute(tool: tool) {
                    _ = router.open(route)
                }
            },
            onJumpToLatest: { jumpRequest += 1 },
            onSyncTripState: { await syncComposerTripState() }
        )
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

    private func entranceMask(for turnID: Data) -> LioTurnEntranceMask {
        var mask: LioTurnEntranceMask = []
        if entering.contains(LioEntranceKey(turn: turnID, part: .question)) { mask.insert(.question) }
        if entering.contains(LioEntranceKey(turn: turnID, part: .answer)) { mask.insert(.answer) }
        if entering.contains(LioEntranceKey(turn: turnID, part: .answerTail)) { mask.insert(.answerTail) }
        if entering.contains(LioEntranceKey(turn: turnID, part: .card)) { mask.insert(.card) }
        if entering.contains(LioEntranceKey(turn: turnID, part: .memory)) { mask.insert(.memory) }
        return mask
    }

    private func makeTurnRowProps(
        turn: LioTurn,
        earlierID: Data?,
        lastTurnID: Data?,
        latestCard: LioTripCard?,
        memoryAskTurnID: Data?,
        hasPending: Bool,
        canRespondToChat: Bool,
        feedbackBusy: Bool,
        hasPendingFeedback: Bool,
        memoryDisabled: Bool,
        savePhraseHandler: LioSavePhraseAction?,
        hasPlaceAdder: Bool,
        placeImagesEnabled: Bool,
        tripUnrollEnabled: Bool
    ) -> LioTurnRowProps {
        let isLatest = lastTurnID == turn.id
        let shown = answerShown(turn)
        let showsEarlier = turn.id == earlierID
        let turnMemoryTags = (memoryActions != nil && memoryGate == .show) ? visibleMemoryTags(turn) : []
        let turnSeenTags: Set<LioMemoryWire.Tag> = turnMemoryTags.isEmpty ? [] : seenMemoryTags.intersection(turnMemoryTags)
        let allTurnMemoryFeedback: [LioMemoryFeedback] = memoryActions == nil ? [] : memoryFeedback.values
            .filter { $0.turnID == turn.id }
            .sorted { $0.tag.id < $1.tag.id }
        let standaloneMemoryFeedback = allTurnMemoryFeedback.filter {
            $0.kind.replacesPrompt || !turn.memoryTags.contains($0.tag)
        }
        let inlineTagNotices: [LioMemoryWire.Tag: LioMemoryFeedbackKind] = turnMemoryTags.isEmpty ? [:] : Dictionary(
            uniqueKeysWithValues: turnMemoryTags.compactMap { tag in
                memoryFeedback[tag].map { (tag, $0.kind) }
            }
        )
        let card = turn.itinerary.map { LioTripCard(turnID: turn.id, itinerary: $0) }
        let isLatestCard = card != nil && card == latestCard
        let latestCurrent = isLatestCard ? tripPlan?.current(in: card!) : nil
        let latestCanUndo = isLatestCard && latestCurrent != nil && tripPlan?.target != nil
        let latestBusy = isLatestCard && tripPlan?.busy == true
        let latestPending = isLatestCard && tripPlan?.pending == true
        let latestNotice = isLatestCard ? tripPlan?.notice : nil
        let hasFeedback = answerFeedback != nil && shown
        let turnRoutableTools: Set<LioTool> = ((answerRichOn && turn.status == .finished && !turn.cards.isEmpty) || turn.answerBlockV2 != nil) ? chatRoutableTools : []
        let turnSavePhrase: LioSavePhraseAction? = (answerRichOn && turn.status == .finished && !turn.showCards.isEmpty) ? savePhraseHandler : nil
        let core = LioTurnRowCoreProps(
            turn: turn,
            language: language,
            selectedBlank: selectedBlank,
            allowsAIProcessing: consent.allowsAIProcessing,
            allowsLocation: locationConsent?.allowed ?? true,
            hasPending: hasPending,
            isLatest: isLatest,
            canRespond: isLatest && canRespondToChat,
            showsEarlier: showsEarlier,
            loadingEarlier: showsEarlier && conversation.loadingEarlier,
            earlierUnavailable: showsEarlier && conversation.earlierUnavailable,
            showsOpeningBefore: opening == .before(turn.id),
            entering: entranceMask(for: turn.id),
            bodyCompleted: completedBodies.contains(turn.id),
            isPaused: conversation.pausedIDs.contains(turn.id),
            presentationActive: !settingsOpen,
            isSceneActive: scenePhase == .active,
            sessionRevision: session?.revision,
            conversationToken: ObjectIdentifier(conversation),
            showsAIDisclosure: showsAIDisclosure,
            answerLayoutOn: answerLayoutOn,
            answerRichOn: answerRichOn,
            placeImagesEnabled: placeImagesEnabled,
            hasPlaceAdder: hasPlaceAdder,
            hasSavedMemory: savedMemory != nil,
            hasMemoryActions: memoryActions != nil,
            hasTripLibrary: tripLibrary != nil,
            canReconnect: turn.readFailure?.needsReconnect == true && reconnect != nil,
            hasFeedbackHost: hasFeedback,
            feedbackPhase: hasFeedback ? (feedbackPhases[turn.id] ?? .ready) : nil,
            feedbackBusy: hasFeedback && feedbackBusy,
            feedbackRetryText: hasFeedback ? feedbackRetryText(turn.id) : nil,
            hasPendingFeedback: hasFeedback && hasPendingFeedback,
            memoryGate: memoryActions != nil ? memoryGate : .hide,
            isMemoryAskTurn: memoryActions != nil && memoryGate == .ask && turn.id == memoryAskTurnID,
            visibleMemoryTags: turnMemoryTags,
            seenMemoryTags: turnSeenTags,
            memoryDisabled: !turnMemoryTags.isEmpty && memoryDisabled,
            activeMemoryTag: activeMemoryTurn == turn.id ? activeMemory : nil,
            isLatestTripCard: isLatestCard,
            latestTripCurrent: latestCurrent,
            latestTripCanUndo: latestCanUndo,
            latestTripBusy: latestBusy,
            latestTripPending: latestPending,
            latestTripNotice: latestNotice,
            questionDraft: turn.exploration != nil ? questionDrafts[turn.id] : nil,
            savePhraseHandler: turnSavePhrase,
            routableTools: turnRoutableTools,
            tripUnrollEnabled: tripUnrollEnabled
        )
        return LioTurnRowProps(core: core, memoryFeedback: standaloneMemoryFeedback, inlineTagNotices: inlineTagNotices)
    }

    private func flushPositionForBackground() {
        guard let continuity = chatLibrary?.continuity else { return }
        // Persist synchronously when a fallback writer is attached so rapid suspension/jetsam
        // never loses a draft typed within the 400ms debounce window.
        continuity.flushPositionSynchronouslyIfNeeded()
        guard continuity.hasPendingPositionWork else { return }
        continuity.flushPosition()
        guard continuity.hasPendingPositionWork else { return }
        let taskGuard = LioBackgroundPositionFlushGuard()
        let taskID = UIApplication.shared.beginBackgroundTask(withName: "LioChatPositionFlush") {
            MainActor.assumeIsolated {
                continuity.flushPositionSynchronouslyIfNeeded()
                taskGuard.endIfNeeded()
            }
        }
        guard taskID != .invalid else {
            continuity.flushPositionSynchronouslyIfNeeded()
            return
        }
        taskGuard.assign(taskID)
        Task { @MainActor in
            await continuity.awaitPendingPositionWrites()
            taskGuard.endIfNeeded()
        }
    }

    private func recordExplorationBody(_ turn: LioTurn, presentation: LioExplorationPresentation) {
        guard !presentation.segments.isEmpty || !presentation.answer.isEmpty else { return }
        timing.mark(.firstText, turn.id)
        // This renderer exposes the admitted body at once. #913's segment pacing will own completion later.
        if turn.status == .finished { timing.mark(.finished, turn.id) }
    }

    private func followReply(_ turn: LioTurn, scroll: ScrollViewProxy, immediate: Bool) {
        guard scrollFollowState.shouldAutoScroll else { return }
        let targetIsExploration = turn.exploration != nil
        let turnID = turn.id
        scrollThrottle.request(immediate: immediate) {
            guard scrollFollowState.shouldAutoScroll else { return }
            if targetIsExploration {
                scroll.scrollTo(LioEntranceKey(turn: turnID, part: .answer), anchor: .top)
            } else {
                scroll.scrollTo("lio.bottom", anchor: .bottom)
            }
        }
    }

    private func canRespond(to turnID: Data, in owner: LioConversation) -> Bool {
        conversation === owner && conversation.turns.last?.id == turnID && canRespondToChat
    }

    /// #1753: a finished answer whose text or AnswerBlock v2 batch has fully appeared (failed and empty turns have none).
    private func answerShown(_ turn: LioTurn) -> Bool {
        guard turn.status == .finished, turn.exploration != nil || turn.answerBlockV2 != nil || !turn.answer.isEmpty else { return false }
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

    /// "Add to trip" on a place card: the trip canvas's "Want to go" list of the current plan, only when the canvas
    /// is on in this build (`G2CTripCanvasEnabled`) and the phone has a trip folder.
    private var placeAdder: (@MainActor @Sendable (LioPlace) -> LioPlaceTripAdd)? {
        LioPlaceTripAdd.adder(canvasOn: LioTripCanvasFeature.enabledInBuild, store: LioTripCanvasStore(tripHome: tripHomeStore),
                              plans: tripHomePlans)
    }

    /// #2004, #2005: "Add to trip" in Stay and Explore, the same add as the place card's.
    private var toolsPlaceAdder: (@MainActor (LioPlace) -> Bool)? {
        guard LioTripCanvasFeature.enabledInBuild, tripHomeStore != nil else { return nil }
        return stableEnvRef.value?.toolsPlaceAdder
    }

    private var tripSuggestionTools: (@MainActor () -> Set<LioTool>)? {
        guard LioRedesignFlags.current[.tripHome] else { return nil }
        return stableEnvRef.value?.tripSuggestionTools
    }

    /// The tools a card or a button can open from the chat: the router must show the Tools tab, and this build must show
    /// the tool with the services the chat has (the same rule as the Tools tab's own cards).
    private var chatRoutableTools: Set<LioTool> {
        guard router.toolsShown else { return [] }
        var context = LioToolContext(language: language)
        context.aiProcessingAllowed = consent.allowsAIProcessing
        context.translationHistory = toolsHistory
        context.translationRelay = toolsRelay
        context.currencyRelay = currencyRelay
        context.taxiEntry = taxiEntry
        context.nearbyService = nearbyService
        context.hotelFinder = hotelRelay.map { .internalBeta(relay: $0) }
        context.roadbookDirectory = roadbookDirectory
        context.savedPlans = savedPlans.available ? savedPlans : nil
        context.menuService = menuService
        var visible = Set(LioToolCatalog.visible(context.availability()))
        if locationConsent?.allowed == false {
            for tool in LioV4AnswerBlockV2Tool.allCases where LioAnswerBlockV2ToolRouter.policy(for: tool).requiresLocationConsent {
                visible.remove(LioAnswerBlockV2ToolRouter.lioTool(for: tool))
            }
        }
        return visible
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
        case .finished: turn.exploration != nil || turn.answerBlockV2 != nil || turn.answer.isEmpty || completedBodies.contains(turn.id)
        case .failed: true
        case .thinking, .working, .answering: false
        }
    }

    private var problemNotesSheet: some View {
        ScrollView {
            VStack(alignment: .leading, spacing: LioTheme.Spacing.md) {
                Button { showsProblemNotes = false } label: {
                    Text(language.pick(en: "Done", zh: "完成", fr: "Terminé", ja: "完了", ru: "Готово", es: "Listo", ko: "완료", de: "Fertig"))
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
                Text(canReconnect
                    ? language.pick(en: "Reconnect", zh: "重新连接", fr: "Reconnecter", ja: "再接続", ru: "Подключиться снова", es: "Reconectar", ko: "다시 연결", de: "Erneut verbinden")
                    : language.pick(en: "Try reading again", zh: "再次查看", fr: "Réessayer", ja: "もう一度読み込む", ru: "Попробовать снова", es: "Intentar de nuevo", ko: "다시 불러오기", de: "Erneut laden"))
                    .foregroundStyle(LioTheme.ink)
                    .frame(minHeight: 44)
            }
            .disabled(scenePhase != .active || (conversation.pending != nil && !canReconnect))
            .accessibilityIdentifier("lio.read.retry")
            Button { showsProblemNotes = true } label: {
                Text(language.pick(
                    en: "View problem notes",
                    zh: "查看问题记录",
                    fr: "Voir les notes d’incident",
                    ja: "問題メモを見る",
                    ru: "Посмотреть заметки о проблеме",
                    es: "Ver notas de incidencias",
                    ko: "문제 기록 보기",
                    de: "Problemhinweise ansehen"
                ))
                    .foregroundStyle(LioTheme.inkSecondary)
                    .frame(minHeight: 44)
            }
            .accessibilityIdentifier("lio.read.problems")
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
    /// Reports user scroll interaction, upward drag detach (including slow upward drags inside
    /// the 0–64pt bottom band), and bottom-proximity threshold crossings (`<= 64pt`) on iOS 18+,
    /// firing only on phase/threshold transitions instead of every 60–120Hz scroll frame.
    @ViewBuilder
    func lioBottomScrollTracking(
        threshold: CGFloat = LioScrollFollowState.defaultBottomThreshold,
        onInteractionChange: @escaping @MainActor (_ isInteracting: Bool) -> Void,
        onUserScrolledUp: @escaping @MainActor () -> Void,
        onNearBottomChange: @escaping @MainActor (_ isNearBottom: Bool, _ isUserDriven: Bool) -> Void
    ) -> some View {
        if #available(iOS 18, *) {
            modifier(LioBottomScrollTrackingModifier(
                threshold: threshold,
                onInteractionChange: onInteractionChange,
                onUserScrolledUp: onUserScrolledUp,
                onNearBottomChange: onNearBottomChange
            ))
        } else {
            self
        }
    }

    /// Lightweight iOS 17 fallback attached inside `ScrollView` content: observes the enclosing
    /// `UIScrollView.panGestureRecognizer` directly without conflicting with SwiftUI gestures so
    /// travelers on iOS 17 retain upward-drag detach during streaming.
    @ViewBuilder
    func lioLegacyBottomScrollDetach(
        threshold: CGFloat = LioScrollFollowState.defaultBottomThreshold,
        onInteractionChange: @escaping @MainActor (_ isInteracting: Bool) -> Void,
        onUserScrolledUp: @escaping @MainActor () -> Void,
        onNearBottomChange: @escaping @MainActor (_ isNearBottom: Bool, _ isUserDriven: Bool) -> Void
    ) -> some View {
        if #available(iOS 18, *) {
            self
        } else {
            background(
                LioLegacyScrollDetachObserver(
                    threshold: threshold,
                    onInteractionChange: onInteractionChange,
                    onUserScrolledUp: onUserScrolledUp,
                    onNearBottomChange: onNearBottomChange
                )
                .allowsHitTesting(false)
                .accessibilityHidden(true)
            )
        }
    }
}

@available(iOS 18, *)
private struct LioBottomScrollTrackingModifier: ViewModifier {
    private final class TrackingState {
        var isUserScrolling = false
        var isNearBottom = true
        var interactionStartOffsetY: CGFloat?
        var lastPhaseOffsetY: CGFloat?
    }

    let threshold: CGFloat
    let onInteractionChange: @MainActor (_ isInteracting: Bool) -> Void
    let onUserScrolledUp: @MainActor () -> Void
    let onNearBottomChange: @MainActor (_ isNearBottom: Bool, _ isUserDriven: Bool) -> Void
    @State private var tracking = TrackingState()

    private static func distanceFromBottom(_ geometry: ScrollGeometry) -> CGFloat {
        max(0, (geometry.contentSize.height + geometry.contentInsets.bottom) - geometry.visibleRect.maxY)
    }

    func body(content: Content) -> some View {
        content
            .onScrollPhaseChange { oldPhase, newPhase, context in
                let distance = Self.distanceFromBottom(context.geometry)
                let offsetY = context.geometry.contentOffset.y
                let userDriven = newPhase == .interacting || newPhase == .decelerating
                tracking.isUserScrolling = userDriven

                if newPhase == .interacting {
                    tracking.interactionStartOffsetY = offsetY
                    tracking.lastPhaseOffsetY = offsetY
                    onInteractionChange(true)
                    if !tracking.isNearBottom || distance > threshold {
                        onUserScrolledUp()
                    }
                    return
                }

                if oldPhase == .interacting {
                    let startY = tracking.interactionStartOffsetY ?? offsetY
                    let draggedUp = offsetY < startY - 8
                    tracking.lastPhaseOffsetY = offsetY
                    if distance > threshold || (draggedUp && distance > 12) {
                        onUserScrolledUp()
                    } else if !draggedUp && distance <= threshold {
                        onNearBottomChange(true, true)
                    }
                    if newPhase != .decelerating {
                        tracking.interactionStartOffsetY = nil
                        onInteractionChange(false)
                    }
                    return
                }

                if oldPhase == .decelerating && !userDriven {
                    let prevY = tracking.lastPhaseOffsetY ?? offsetY
                    let driftedUp = offsetY < prevY - 8
                    tracking.interactionStartOffsetY = nil
                    tracking.lastPhaseOffsetY = nil
                    if distance > threshold || (driftedUp && distance > 12) {
                        onUserScrolledUp()
                    } else if distance <= threshold {
                        onNearBottomChange(true, true)
                    }
                    onInteractionChange(false)
                } else if !userDriven {
                    tracking.interactionStartOffsetY = nil
                    tracking.lastPhaseOffsetY = nil
                    onInteractionChange(false)
                }
            }
            .onScrollGeometryChange(for: Bool.self) { geo in
                Self.distanceFromBottom(geo) <= threshold
            } action: { _, nearBottom in
                tracking.isNearBottom = nearBottom
                onNearBottomChange(nearBottom, tracking.isUserScrolling)
            }
    }
}

private struct LioLegacyScrollDetachObserver: UIViewRepresentable {
    let threshold: CGFloat
    let onInteractionChange: @MainActor (_ isInteracting: Bool) -> Void
    let onUserScrolledUp: @MainActor () -> Void
    let onNearBottomChange: @MainActor (_ isNearBottom: Bool, _ isUserDriven: Bool) -> Void

    final class Coordinator: NSObject {
        var threshold: CGFloat
        var onInteractionChange: @MainActor (_ isInteracting: Bool) -> Void
        var onUserScrolledUp: @MainActor () -> Void
        var onNearBottomChange: @MainActor (_ isNearBottom: Bool, _ isUserDriven: Bool) -> Void
        weak var attachedScrollView: UIScrollView?

        init(
            threshold: CGFloat,
            onInteractionChange: @escaping @MainActor (_ isInteracting: Bool) -> Void,
            onUserScrolledUp: @escaping @MainActor () -> Void,
            onNearBottomChange: @escaping @MainActor (_ isNearBottom: Bool, _ isUserDriven: Bool) -> Void
        ) {
            self.threshold = threshold
            self.onInteractionChange = onInteractionChange
            self.onUserScrolledUp = onUserScrolledUp
            self.onNearBottomChange = onNearBottomChange
        }

        @MainActor func attach(from view: UIView) {
            guard let scrollView = Self.findEnclosingScrollView(from: view) else { return }
            guard attachedScrollView !== scrollView else { return }
            detach()
            scrollView.panGestureRecognizer.addTarget(self, action: #selector(handlePan(_:)))
            attachedScrollView = scrollView
        }

        @MainActor func detach() {
            attachedScrollView?.panGestureRecognizer.removeTarget(self, action: #selector(handlePan(_:)))
            attachedScrollView = nil
        }

        @MainActor @objc private func handlePan(_ pan: UIPanGestureRecognizer) {
            guard let scrollView = pan.view as? UIScrollView else { return }
            let distance = max(
                0,
                (scrollView.contentSize.height + scrollView.adjustedContentInset.bottom)
                    - (scrollView.contentOffset.y + scrollView.bounds.height)
            )
            let translationY = pan.translation(in: scrollView).y
            switch pan.state {
            case .began:
                onInteractionChange(true)
                if distance > threshold { onUserScrolledUp() }
            case .changed:
                if translationY > 8 {
                    onUserScrolledUp()
                }
            case .ended, .cancelled, .failed:
                let draggedUp = translationY > 8
                if distance > threshold || (draggedUp && distance > 12) {
                    onUserScrolledUp()
                } else if !draggedUp && distance <= threshold {
                    onNearBottomChange(true, true)
                }
                onInteractionChange(false)
            default:
                break
            }
        }

        @MainActor private static func findEnclosingScrollView(from view: UIView) -> UIScrollView? {
            var cursor = view.superview
            while let current = cursor {
                if let scroll = current as? UIScrollView { return scroll }
                cursor = current.superview
            }
            return nil
        }
    }

    final class ProbeView: UIView {
        weak var coordinator: Coordinator?
        override func didMoveToWindow() {
            super.didMoveToWindow()
            if window != nil {
                coordinator?.attach(from: self)
            } else {
                coordinator?.detach()
            }
        }
    }

    func makeCoordinator() -> Coordinator {
        Coordinator(
            threshold: threshold,
            onInteractionChange: onInteractionChange,
            onUserScrolledUp: onUserScrolledUp,
            onNearBottomChange: onNearBottomChange
        )
    }

    func makeUIView(context: Context) -> ProbeView {
        let view = ProbeView(frame: .zero)
        view.backgroundColor = .clear
        view.isUserInteractionEnabled = false
        view.coordinator = context.coordinator
        return view
    }

    func updateUIView(_ uiView: ProbeView, context: Context) {
        context.coordinator.threshold = threshold
        context.coordinator.onInteractionChange = onInteractionChange
        context.coordinator.onUserScrolledUp = onUserScrolledUp
        context.coordinator.onNearBottomChange = onNearBottomChange
        uiView.coordinator = context.coordinator
        if uiView.window != nil {
            context.coordinator.attach(from: uiView)
        }
    }

    static func dismantleUIView(_ uiView: ProbeView, coordinator: Coordinator) {
        coordinator.detach()
    }
}

/// Dismiss scrim that observes `composerState.showsAttachments` independently of `LioHome.body`.
private struct LioAttachmentsDismissScrim: View {
    let composerState: LioComposerDraftState
    let reduceMotion: Bool

    var body: some View {
        if composerState.showsAttachments {
            Color.clear
                .frame(maxWidth: .infinity, maxHeight: .infinity)
                .contentShape(Rectangle())
                .onTapGesture {
                    withAnimation(LioTheme.Motion.animation(.spring(response: 0.28, dampingFraction: 0.76), reduceMotion: reduceMotion)) {
                        composerState.showsAttachments = false
                    }
                }
                .accessibilityHidden(true)
        }
    }
}

/// Zero-UI leaf observer isolating `router.tab` side effects (leaving Chat, dismissing keyboard,
/// journey reads, launch-motion skip) so switching tabs via the floating capsule causes zero
/// `LioHome.body` recomputation.
private struct LioRouterSideEffectsBridge: View {
    private struct JourneyReadKey: Equatable {
        let shown: Bool
        let session: UUID?
    }

    let router: LioRouter
    let redesignLaunch: Bool
    let sessionRevision: UUID?
    let journeyClient: LioJourneyClient?
    let journeySource: LioJourneySource
    let onLeaveChat: @MainActor () -> Void
    let onTabChanged: @MainActor () -> Void

    var body: some View {
        let currentTab = router.tab
        let _ = LioLaunchMotion.skipOutsideChat(enabled: redesignLaunch, tab: currentTab)
        let journeyKey = JourneyReadKey(shown: currentTab.readsJourney, session: sessionRevision)
        Color.clear
            .frame(width: 0, height: 0)
            .allowsHitTesting(false)
            .accessibilityHidden(true)
            .onChange(of: currentTab) { _, selection in
                if selection != .chat {
                    onLeaveChat()
                }
                onTabChanged()
            }
            .task(id: journeyKey) {
                guard let journeyClient, journeyKey.shown else { return }
                await journeySource.refresh(client: journeyClient, session: journeyKey.session)
            }
    }
}

/// Zero-UI leaf observer isolating `serverTripsRead` on the Trips tab so `LioHome.body` never observes `router.tab`.
private struct LioServerTripsReadBridge: View {
    private struct ReadKey: Equatable {
        let shown: Bool
        let session: UUID?
        let revision: Int
        let local: [String]
        let chatTrips: [String]
    }

    let router: LioRouter
    let enabled: Bool
    let sessionRevision: UUID?
    let revision: Int
    let localIDs: [String]
    let chatTripIDs: [String]
    let library: LioTripLibrary?
    let serverTripPlans: LioServerTripPlans

    var body: some View {
        let key = ReadKey(
            shown: router.tab == .trips,
            session: sessionRevision,
            revision: revision,
            local: localIDs,
            chatTrips: chatTripIDs
        )
        Color.clear
            .frame(width: 0, height: 0)
            .allowsHitTesting(false)
            .accessibilityHidden(true)
            .task(id: key) {
                guard enabled, key.shown else { return }
                await serverTripPlans.refresh(
                    library: library,
                    localIDs: Set(key.local),
                    recent: key.chatTrips,
                    revision: key.revision,
                    owner: key.session
                )
            }
    }
}

/// Isolated leaf view hosting `LioMotionPortraitView` so `LioHome.body` observes neither
/// `conversation.motionPortraitServerState` nor `router.tab`.
private struct LioChatHeaderPortraitSlot: View {
    let conversation: LioConversation
    let router: LioRouter
    let controller: LioMotionPortraitController
    let composerState: LioComposerDraftState
    let isSceneActive: Bool
    let settingsOpen: Bool
    let sessionSuspended: Bool
    let enabled: Bool
    let isOccluded: Bool
    let canListen: Bool

    var body: some View {
        LioMotionPortraitView(
            state: conversation.motionPortraitServerState,
            size: LioGlassMetrics.portrait,
            controller: controller,
            isSceneActive: isSceneActive,
            settingsOpen: settingsOpen,
            sessionSuspended: sessionSuspended,
            isChatTabVisible: router.tab == .chat,
            enabled: enabled,
            isOccluded: isOccluded,
            canListen: canListen,
            composerState: composerState
        )
    }
}

/// Isolated historical message list observing ONLY `conversation.stableTurns` (zero observation of
/// `LioComposerDraftState`, `conversation.liveTurnStore`, or `router.tab`).
/// Keystrokes and batched streaming updates on the trailing turn emit ZERO invalidations here.
private struct LioChatHistoryListView<OpeningContent: View, EarlierContent: View>: View {
    let conversation: LioConversation
    let tripZoomNamespace: Namespace.ID
    let router: LioTurnActionRouter
    let chatPlaceAdder: @MainActor @Sendable (LioPlace) -> LioPlaceTripAdd
    let makeRowProps: (LioTurn) -> LioTurnRowProps
    let openingContent: () -> OpeningContent
    let earlierContent: () -> EarlierContent

    var body: some View {
        let displayedTurns = conversation.hasMidListLiveTurn ? conversation.turns : conversation.stableTurns
        ForEach(displayedTurns) { turn in
            LioTurnRow(
                props: makeRowProps(turn),
                tripZoomNamespace: tripZoomNamespace,
                router: router,
                chatPlaceAdder: chatPlaceAdder,
                openingContent: openingContent,
                earlierContent: earlierContent
            )
            .equatable()
        }
    }
}

/// Isolated live-streaming tail bubble observing ONLY `conversation.liveTurnStore` so ~40ms batched
/// streaming chunks invalidate ONLY this single bubble without touching historical rows or `LioHome.body`.
private struct LioLiveStreamingBubbleView<OpeningContent: View, EarlierContent: View>: View {
    let conversation: LioConversation
    let liveTurnStore: LioLiveStreamingTurnStore
    let tripZoomNamespace: Namespace.ID
    let router: LioTurnActionRouter
    let chatPlaceAdder: @MainActor @Sendable (LioPlace) -> LioPlaceTripAdd
    @Binding var scrollFollowState: LioScrollFollowState
    let makeRowProps: (LioTurn) -> LioTurnRowProps
    let openingContent: () -> OpeningContent
    let earlierContent: () -> EarlierContent
    let onFollowStreaming: @MainActor (LioTurn) -> Void

    var body: some View {
        let liveTurn = conversation.hasMidListLiveTurn ? nil : liveTurnStore.turn
        let revision = liveTurnStore.revision
        Group {
            if let liveTurn {
                LioTurnRow(
                    props: makeRowProps(liveTurn),
                    tripZoomNamespace: tripZoomNamespace,
                    router: router,
                    chatPlaceAdder: chatPlaceAdder,
                    openingContent: openingContent,
                    earlierContent: earlierContent
                )
                .equatable()
            }
        }
        .onChange(of: revision) { _, _ in
            guard let live = liveTurnStore.turn, !live.answer.isEmpty else { return }
            if scrollFollowState.shouldAutoScroll {
                onFollowStreaming(live)
            } else if !scrollFollowState.isFollowing {
                scrollFollowState.receiveStreamingChunk()
            }
        }
    }
}

/// Independent Ask Lio composer delegating `@State draft` and `@FocusState typing` into the inner
/// `LioComposerInputRow` leaf so every keystroke invalidates ONLY the text field + send button,
/// leaving `LioV4FocusBarView`, `LioScrollToBottomPill`, `LioHome.body`, history rows, and navigation untouched.
struct LioComposerView: View {
    let state: LioComposerDraftState
    let contextChipStore: LioComposerContextChipStore
    let focusController: LioV4FocusController
    let scrollFollowState: LioScrollFollowState
    let router: LioRouter
    let language: LioLanguage
    let activeAccountID: String?
    let selectedBlank: Bool
    let hasPending: Bool
    let hasMessages: Bool
    let settingsOpen: Bool
    let allowsAIProcessing: Bool
    let tripSyncKey: LioComposerTripSyncKey
    let routableTools: @MainActor () -> Set<LioTool>
    let onDraftChange: @MainActor (String) -> Void
    let onSend: @MainActor (String) -> Bool
    let onStartCallLio: (@MainActor () -> Void)?
    let onOpenTool: @MainActor (LioTool) -> Void
    let onJumpToLatest: @MainActor () -> Void
    let onSyncTripState: @MainActor () async -> Void

    @Environment(\.accessibilityReduceMotion) private var reduceMotion
    @Environment(\.accessibilityReduceTransparency) private var reduceTransparency
    @Environment(\.verticalSizeClass) private var verticalSize
    @Environment(\.lioHaptics) private var haptics

    var body: some View {
        let visibleChip = contextChipStore.visibleChip(forAccountID: activeAccountID)
        let showsAttachments = state.showsAttachments
        let showsJump = !showsAttachments && scrollFollowState.showsPill(hasMessages: hasMessages)
        let sendAnimation = LioTheme.Motion.animation(.spring(response: 0.28, dampingFraction: 0.72), reduceMotion: reduceMotion)

        return VStack(alignment: .leading, spacing: LioTheme.Spacing.xs) {
            LioV4FocusBarView(controller: focusController, language: language).equatable()
            if let visibleChip {
                LioComposerContextChipBar(chip: visibleChip, language: language) {
                    contextChipStore.remove()
                }
                .transition(.opacity)
            }
            LioComposerInputRow(
                state: state,
                contextChipStore: contextChipStore,
                router: router,
                language: language,
                activeAccountID: activeAccountID,
                selectedBlank: selectedBlank,
                hasPending: hasPending,
                settingsOpen: settingsOpen,
                allowsAIProcessing: allowsAIProcessing,
                onDraftChange: onDraftChange,
                onSend: onSend,
                onStartCallLio: onStartCallLio
            )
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
        .onChange(of: activeAccountID, initial: true) { _, next in
            contextChipStore.syncAccount(to: next)
            focusController.syncAccount(to: next)
        }
        .task(id: tripSyncKey) {
            await onSyncTripState()
        }
        .overlay(alignment: .topTrailing) {
            if showsJump {
                ZStack {
                    LioScrollToBottomPill(
                        unreadCount: scrollFollowState.unreadCount,
                        language: language,
                        accessibilityIdentifier: "lio.jumpToLatest",
                        action: onJumpToLatest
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
        .frame(maxWidth: .infinity)
    }

    private func setDraftFromMenu(_ text: String) {
        state.setProgrammaticDraft(text)
        onDraftChange(text)
        state.requestFocus()
    }

    private var composerMenuItems: [(id: String, title: String, symbol: String, action: () -> Void)] {
        var items: [(id: String, title: String, symbol: String, action: () -> Void)] = [
            (
                id: "plan",
                title: language.pick(
                    en: "Plan my day",
                    zh: "帮我排一天行程",
                    fr: "Planifier ma journée",
                    ja: "1日の予定を組む",
                    ru: "Спланировать день",
                    es: "Planificar mi día",
                    ko: "하루 일정 짜기",
                    de: "Meinen Tag planen"
                ),
                symbol: "calendar.badge.plus",
                action: {
                    setDraftFromMenu(language.pick(
                        en: "Plan a relaxed day in ",
                        zh: "帮我安排一天轻松的行程：",
                        fr: "Planifie une journée tranquille à ",
                        ja: "ゆったりした1日の予定を組んでください：",
                        ru: "Спланируй спокойный день в ",
                        es: "Planifica un día tranquilo en ",
                        ko: "여유로운 하루 일정을 짜주세요: ",
                        de: "Plane einen entspannten Tag in "
                    ))
                }
            ),
            (
                id: "food",
                title: language.pick(
                    en: "Find food nearby",
                    zh: "找附近美食",
                    fr: "Trouver à manger près d’ici",
                    ja: "近くのグルメを探す",
                    ru: "Найти еду рядом",
                    es: "Buscar comida cerca",
                    ko: "주변 맛집 찾기",
                    de: "Essen in der Nähe finden"
                ),
                symbol: "fork.knife",
                action: {
                    setDraftFromMenu(language.pick(
                        en: "Good food near ",
                        zh: "附近有什么好吃的：",
                        fr: "Bonnes adresses près de ",
                        ja: "近くのおすすめグルメ：",
                        ru: "Вкусная еда рядом с ",
                        es: "Buena comida cerca de ",
                        ko: "근처 맛집 추천해 주세요: ",
                        de: "Gutes Essen in der Nähe von "
                    ))
                }
            ),
            (
                id: "phrase",
                title: language.pick(
                    en: "Phrase for locals",
                    zh: "翻译给当地人看",
                    fr: "Phrase à montrer sur place",
                    ja: "現地の人に見せる表現",
                    ru: "Фраза для местных",
                    es: "Frase para locales",
                    ko: "현지인에게 보여줄 표현",
                    de: "Satz für Einheimische"
                ),
                symbol: "text.bubble",
                action: {
                    setDraftFromMenu(language.pick(
                        en: "How do I ask a local in Chinese: ",
                        zh: "用中文怎么问当地人：",
                        fr: "Comment demander en chinois : ",
                        ja: "中国語で現地の人にどう聞けばいいですか：",
                        ru: "Как спросить по-китайски: ",
                        es: "Cómo preguntar en chino: ",
                        ko: "중국어로 현지인에게 어떻게 물어보나요: ",
                        de: "Wie frage ich auf Chinesisch: "
                    ))
                }
            )
        ]
        let quickTools: [(LioTool, String, String)] = [
            (.translation, language.pick(en: "Translate", zh: "翻译", fr: "Traduire", ja: "翻訳", ru: "Перевод", es: "Traducir", ko: "번역", de: "Übersetzen"), "bubble.left.and.text.bubble.right"),
            (.currency, language.pick(en: "Currency", zh: "汇率", fr: "Devises", ja: "通貨", ru: "Валюта", es: "Divisas", ko: "환율", de: "Währung"), "yensign.circle"),
            (.metro, language.pick(en: "Metro", zh: "地铁", fr: "Métro", ja: "地下鉄", ru: "Метро", es: "Metro", ko: "지하철", de: "U-Bahn"), "tram.fill"),
            (.taxi, language.pick(en: LioRideFeature.english("Ride there"), zh: "打车", fr: "Taxi", ja: "タクシー", ru: "Такси", es: "Taxi", ko: "택시", de: "Taxi"), "car.fill")
        ]
        let routable = routableTools()
        for (tool, title, symbol) in quickTools where routable.contains(tool) {
            items.append((
                id: tool.rawValue,
                title: title,
                symbol: symbol,
                action: {
                    onOpenTool(tool)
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
                    state.showsAttachments = false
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
}

/// Tight leaf view owning `@State draft` and `@FocusState typing` so interactive keystrokes
/// invalidate ONLY the text field and trailing send/keyboard button.
private struct LioComposerInputRow: View {
    private struct FocusAskedKey: Equatable {
        let requested: Bool
        let isChatTab: Bool
        let active: Bool
    }

    let state: LioComposerDraftState
    let contextChipStore: LioComposerContextChipStore
    let router: LioRouter
    let language: LioLanguage
    let activeAccountID: String?
    let selectedBlank: Bool
    let hasPending: Bool
    let settingsOpen: Bool
    let allowsAIProcessing: Bool
    let onDraftChange: @MainActor (String) -> Void
    let onSend: @MainActor (String) -> Bool
    let onStartCallLio: (@MainActor () -> Void)?

    @State private var draft: String
    @FocusState private var typing: Bool
    @Environment(\.scenePhase) private var scenePhase
    @Environment(\.accessibilityReduceMotion) private var reduceMotion
    @Environment(\.dynamicTypeSize) private var dynamicTypeSize
    @Environment(\.verticalSizeClass) private var verticalSize
    @Environment(\.lioHaptics) private var haptics

    init(
        state: LioComposerDraftState,
        contextChipStore: LioComposerContextChipStore,
        router: LioRouter,
        language: LioLanguage,
        activeAccountID: String?,
        selectedBlank: Bool,
        hasPending: Bool,
        settingsOpen: Bool,
        allowsAIProcessing: Bool,
        onDraftChange: @escaping @MainActor (String) -> Void,
        onSend: @escaping @MainActor (String) -> Bool,
        onStartCallLio: (@MainActor () -> Void)? = nil
    ) {
        self.state = state
        self.contextChipStore = contextChipStore
        self.router = router
        self.language = language
        self.activeAccountID = activeAccountID
        self.selectedBlank = selectedBlank
        self.hasPending = hasPending
        self.settingsOpen = settingsOpen
        self.allowsAIProcessing = allowsAIProcessing
        self.onDraftChange = onDraftChange
        self.onSend = onSend
        self.onStartCallLio = onStartCallLio
        _draft = State(initialValue: state.currentText)
    }

    private var isChatTab: Bool { router.tab == .chat }

    var body: some View {
        let placeholder = language.pick(
            en: "Ask Lio…",
            zh: "问 Lio…",
            fr: "Demander à Lio…",
            ja: "Lio に聞く…",
            ru: "Спросить Lio…",
            es: "Pregunta a Lio…",
            ko: "Lio에게 물어보기…",
            de: "Frag Lio…"
        )
        let empty = draft.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty
        let canSend = !selectedBlank && !empty && !hasPending && !settingsOpen && allowsAIProcessing
        let showsAttachments = state.showsAttachments
        let sendAnimation = LioTheme.Motion.animation(.spring(response: 0.28, dampingFraction: 0.72), reduceMotion: reduceMotion)

        HStack(alignment: .bottom, spacing: 0) {
            composerAttachmentButton(showsAttachments: showsAttachments)
            TextField(placeholder, text: Binding(get: { draft }, set: { next in
                draft = next
                state.syncFromComposer(next)
                onDraftChange(next)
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
                .task(id: FocusAskedKey(requested: state.focusesAskedDraft, isChatTab: isChatTab, active: scenePhase == .active)) {
                    guard state.focusesAskedDraft, isChatTab, scenePhase == .active else { return }
                    await Task.yield()
                    guard !Task.isCancelled, isChatTab, scenePhase == .active else { return }
                    typing = true
                    state.focusesAskedDraft = false
                }
                .accessibilityIdentifier("lio.composer")
            if empty {
                if let onStartCallLio, !selectedBlank, !hasPending, !settingsOpen, allowsAIProcessing {
                    callLioButton(onStartCallLio)
                } else {
                    keyboardButton
                }
            } else {
                Button {
                    let outgoing = contextChipStore.composedMessage(
                        draft: draft,
                        language: language,
                        currentAccountID: activeAccountID
                    )
                    if onSend(outgoing) {
                        draft = ""
                        state.syncFromComposer("")
                        typing = false
                        state.setFocused(false)
                    }
                } label: {
                    composerRing(filled: canSend, vermilion: canSend) {
                        composerSendSymbol(canSend: canSend)
                    }
                }
                .disabled(!canSend)
                .buttonStyle(ComposerSendStyle())
                .animation(sendAnimation, value: canSend)
                .accessibilityLabel(language.pick(
                    en: "Send",
                    zh: "发送",
                    fr: "Envoyer",
                    ja: "送信",
                    ru: "Отправить",
                    es: "Enviar",
                    ko: "보내기",
                    de: "Senden"
                ))
                .accessibilityIdentifier("lio.send")
            }
        }
        .padding(.horizontal, LioGlassMetrics.ringInset - 22)
        .padding(.vertical, (LioGlassMetrics.composerHeight - 44) / 2)
        .lioFloatingSurface(RoundedRectangle(cornerRadius: LioGlassMetrics.composerHeight / 2, style: .continuous),
                            style: .clear)
        // The chat is always a tab: the band its tab reserves already ends 12pt above the floating bar.
        .padding(.bottom, typing ? LioTheme.Spacing.xs : 0)
        .onChange(of: state.externalTextRevision, initial: true) { _, _ in
            if !draft.utf8.elementsEqual(state.currentText.utf8) {
                draft = state.currentText
            }
        }
        .onAppear {
            if !draft.utf8.elementsEqual(state.currentText.utf8) {
                draft = state.currentText
            }
        }
        .onChange(of: state.focusRequest) { _, _ in
            typing = true
        }
        .onChange(of: state.dismissFocusRequest) { _, _ in
            typing = false
        }
        .onChange(of: canSend) { wasReady, isReady in
            if !wasReady && isReady && !reduceMotion {
                state.bumpSendBounce()
            }
        }
        .onChange(of: typing) { _, isTyping in
            state.setFocused(isTyping && isChatTab && !settingsOpen && scenePhase == .active)
            if isTyping && state.showsAttachments {
                withAnimation(sendAnimation) { state.showsAttachments = false }
            }
        }
        .onChange(of: settingsOpen) { _, open in
            if open && state.showsAttachments { state.showsAttachments = false }
            state.setFocused(!open && typing && isChatTab && scenePhase == .active)
        }
        .onChange(of: isChatTab) { _, onChat in
            if !onChat && state.showsAttachments { state.showsAttachments = false }
            state.setFocused(onChat && typing && !settingsOpen && scenePhase == .active)
        }
        .onChange(of: scenePhase) { _, phase in
            state.setFocused(phase == .active && typing && isChatTab && !settingsOpen)
        }
        .onDisappear {
            state.setFocused(false)
        }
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
            icon.symbolEffect(.bounce, value: state.sendBounceCount)
        }
    }

    @ViewBuilder
    private func composerAttachmentButton(showsAttachments: Bool) -> some View {
        let toggleAnimation = LioTheme.Motion.animation(.spring(response: 0.28, dampingFraction: 0.76), reduceMotion: reduceMotion)
        Button {
            haptics.play(.selection)
            typing = false
            withAnimation(toggleAnimation) {
                state.showsAttachments.toggle()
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
        .disabled(!allowsAIProcessing || settingsOpen)
        .accessibilityLabel(language.pick(
            en: "Quick actions",
            zh: "快捷操作",
            fr: "Actions rapides",
            ja: "クイック操作",
            ru: "Быстрые действия",
            es: "Acciones rápidas",
            ko: "빠른 작업",
            de: "Schnellaktionen"
        ))
        .accessibilityValue(showsAttachments
            ? language.pick(en: "Expanded", zh: "已展开", fr: "Ouvert", ja: "展開済み", ru: "Развёрнуто", es: "Desplegado", ko: "펼쳐짐", de: "Geöffnet")
            : language.pick(en: "Collapsed", zh: "已收起", fr: "Fermé", ja: "折りたたみ済み", ru: "Свёрнуто", es: "Contraído", ko: "접힘", de: "Geschlossen"))
        .accessibilityIdentifier("lio.chat.attachments")
    }

    private func callLioButton(_ action: @escaping @MainActor () -> Void) -> some View {
        Button {
            haptics.play(.selection)
            typing = false
            action()
        } label: {
            composerRing(filled: true, vermilion: true) {
                Image(systemName: "waveform")
                    .font(.system(size: 15, weight: .semibold))
                    .foregroundStyle(LioTheme.onVermilion)
            }
        }
        .buttonStyle(.plain)
        .disabled(!allowsAIProcessing || settingsOpen)
        .accessibilityLabel(LioCallLioCopy.callLioTitle.text(language))
        .accessibilityIdentifier("lio.call-lio.start")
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
        .disabled(!allowsAIProcessing || settingsOpen)
        .accessibilityLabel(language.pick(
            en: "Open keyboard",
            zh: "打开键盘",
            fr: "Ouvrir le clavier",
            ja: "キーボードを開く",
            ru: "Открыть клавиатуру",
            es: "Abrir teclado",
            ko: "키보드 열기",
            de: "Tastatur öffnen"
        ))
        .accessibilityHint(language.pick(
            en: "To dictate, use the dictation key on your keyboard if available.",
            zh: "如键盘上有听写键，轻点即可听写。",
            fr: "Pour dicter, utilisez la touche dictée de votre clavier si elle est disponible.",
            ja: "音声入力する場合は、キーボードの音声入力キーをお使いください。",
            ru: "Для диктовки используйте клавишу диктовки на клавиатуре, если она доступна.",
            es: "Para dictar, usa la tecla de dictado de tu teclado si está disponible.",
            ko: "받아쓰기를 하려면 키보드의 받아쓰기 키를 사용해 주세요.",
            de: "Nutze zum Diktieren die Diktiertaste auf deiner Tastatur, falls verfügbar."
        ))
        .accessibilityIdentifier("lio.voice")
    }
}

private struct LioTurnRowProps: Equatable {
    let core: LioTurnRowCoreProps
    let memoryFeedback: [LioMemoryFeedback]
    let inlineTagNotices: [LioMemoryWire.Tag: LioMemoryFeedbackKind]
}

/// Equatable wrapper around a single conversation turn so SwiftUI skips diffing unchanged
/// historical bubbles when a newer turn streams or updates. All user actions delegate through
/// `router` / `chatPlaceAdder` (refreshed on every `LioHome.body` pass) so skipped rows never
/// execute against stale `LioHome` state or expired clients.
private struct LioTurnRow<OpeningContent: View, EarlierContent: View>: View, Equatable {
    let props: LioTurnRowProps
    let tripZoomNamespace: Namespace.ID
    let router: LioTurnActionRouter
    let chatPlaceAdder: @MainActor @Sendable (LioPlace) -> LioPlaceTripAdd
    let openingContent: () -> OpeningContent
    let earlierContent: () -> EarlierContent

    @Environment(\.dynamicTypeSize) private var dynamicTypeSize
    @Environment(\.accessibilityReduceMotion) private var reduceMotion

    nonisolated static func == (lhs: Self, rhs: Self) -> Bool {
        lhs.props == rhs.props
    }

    private var core: LioTurnRowCoreProps { props.core }
    private var turn: LioTurn { core.turn }
    private var language: LioLanguage { core.language }
    private var activePlaceAdder: (@MainActor @Sendable (LioPlace) -> LioPlaceTripAdd)? {
        core.hasPlaceAdder ? chatPlaceAdder : nil
    }

    private var cardBodyReady: Bool {
        switch turn.status {
        case .finished: turn.exploration != nil || turn.answerBlockV2 != nil || turn.answer.isEmpty || core.bodyCompleted
        case .failed: true
        case .thinking, .working, .answering: false
        }
    }

    private var answerShown: Bool {
        guard turn.status == .finished, turn.exploration != nil || turn.answerBlockV2 != nil || !turn.answer.isEmpty else { return false }
        return cardBodyReady
    }

    var body: some View {
        VStack(alignment: .leading, spacing: 22) {
            // SPEC §10: earlier messages come in as one block with the greeting bubble (0.17); the greeting
            // carries its own entrance, so it is left out here.
            if core.showsEarlier { earlierContent().lioHandoffEntrance(.greetingBubble) }
            if core.showsOpeningBefore { openingContent() }
            turnContent.lioHandoffEntrance(.greetingBubble)
        }
    }

    private var turnContent: some View {
        VStack(alignment: .leading, spacing: 10) {
            HStack(alignment: .top, spacing: 4) {
                Spacer(minLength: dynamicTypeSize.isAccessibilitySize ? 12 : 64)
                if !core.selectedBlank, turn.status == .failed(.notSent) || turn.status == .failed(.busy), core.allowsAIProcessing {
                    Button { router.onResend?(turn.id) } label: {
                        Image(systemName: "exclamationmark.circle.fill")
                            .foregroundStyle(LioTheme.danger)
                            .frame(width: 44, height: 44)
                    }
                    .buttonStyle(.plain)
                    .disabled(core.hasPending)
                    .accessibilityLabel(language.pick(
                        en: "Send again",
                        zh: "重新发送",
                        fr: "Renvoyer",
                        ja: "再送信",
                        ru: "Отправить снова",
                        es: "Volver a enviar",
                        ko: "다시 보내기",
                        de: "Erneut senden"
                    ))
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
                    .lioEntrance(.rise, active: core.entering.contains(.question)) {
                        router.onRemoveEntrance?(turn.id, .question)
                    }
            }
            if case .failed = turn.status {
                EmptyView()
            } else if let display = turn.exploration {
                explorationReply(display: display)
                if let trip = display.trip {
                    let plan = LioPlanSummary(trip)
                    let zoomID = core.tripUnrollEnabled ? turn.id : nil
                    LioPlanCard(plan: plan, language: language) {
                        router.onOpenPlan?(plan, zoomID)
                    }
                    .lioChatPlanZoomSource(zoomID, in: tripZoomNamespace, reduceMotion: reduceMotion)
                }
            } else if let rawBatch = turn.answerBlockV2 {
                // RT-15: hide/disable source link cards whose exact `targetRef` cannot resolve to a same-turn verified URL.
                let batch = LioAnswerBlockV2ActionResolver.filteringUnresolvedSourceCards(
                    in: rawBatch,
                    turnSources: turn.sources
                )
                let quote = answerShown ? (turn.answer.isEmpty ? batch.proseSummary : turn.answer) : nil
                let authorizedV2Tools = LioAnswerBlockV2ToolRouter.authorizedTools(
                    routable: core.routableTools,
                    allowsAIProcessing: core.allowsAIProcessing,
                    allowsLocation: core.allowsLocation
                )
                lioReply {
                    LioAnswerBlockV2BatchView(
                        batch: batch,
                        language: language,
                        routableTools: core.routableTools,
                        allowsAIProcessing: core.allowsAIProcessing,
                        allowsLocation: core.allowsLocation,
                        onOpenTool: { route in
                            router.onOpenCard?(route)
                        },
                        onPlaceAction: { place, action in
                            switch action {
                            case .showDriver:
                                if let matched = LioPlaceLookupRegistry.bundled.place(forPlaceRef: place.placeRef) {
                                    router.onOpenDriverSign?(LioDriverSignRequest(
                                        nameZH: matched.nameZH,
                                        nameEN: matched.nameEN,
                                        addressZH: matched.addressZH,
                                        requestZH: nil
                                    ))
                                } else {
                                    router.onOpenDriverSign?(LioDriverSignRequest(
                                        nameZH: place.name,
                                        nameEN: nil,
                                        addressZH: nil,
                                        requestZH: nil
                                    ))
                                }
                            case .navigate:
                                if let route = LioAnswerBlockV2ActionResolver.taxiRoute(
                                    for: place,
                                    authorized: authorizedV2Tools
                                ) {
                                    router.onOpenCard?(route)
                                } else {
                                    router.onFeatureUnavailable?()
                                }
                            case .proposeWish:
                                if let matched = LioPlaceLookupRegistry.bundled.place(forPlaceRef: place.placeRef),
                                   let activePlaceAdder {
                                    let result = activePlaceAdder(matched)
                                    router.onWishlistPlaceAdded?(matched, result)
                                } else if let route = LioAnswerBlockV2ActionResolver.picksRoute(
                                    for: place,
                                    authorized: authorizedV2Tools
                                ) {
                                    router.onOpenCard?(route)
                                } else {
                                    router.onPrefillDraft?(LioAnswerBlockV2ActionResolver.proposeStopDraft(for: place, language: language))
                                }
                            case .focus:
                                if let matched = LioPlaceLookupRegistry.bundled.place(forPlaceRef: place.placeRef) {
                                    router.onOpenPlacePage?(matched.id)
                                } else if let route = LioAnswerBlockV2ActionResolver.picksRoute(
                                    for: place,
                                    authorized: authorizedV2Tools
                                ) {
                                    router.onOpenCard?(route)
                                } else {
                                    router.onFeatureUnavailable?()
                                }
                            case .proposeStop:
                                router.onPrefillDraft?(LioAnswerBlockV2ActionResolver.proposeStopDraft(for: place, language: language))
                            }
                        },
                        onEntityTap: { label, slot in
                            if let matched = LioAnswerBlockV2ActionResolver.entityPlace(
                                forLabel: label,
                                slot: slot,
                                in: batch
                            ) {
                                router.onOpenPlacePage?(matched.id)
                            } else if let route = LioAnswerBlockV2ToolRouter.route(
                                for: .init(tool: .picks, parametersRef: nil),
                                authorized: authorizedV2Tools
                            ) {
                                router.onOpenCard?(route)
                            } else {
                                router.onPrefillDraft?(label)
                            }
                        },
                        onReviewDraft: { _ in
                            if let itinerary = turn.itinerary {
                                router.onOpenItinerary?(itinerary)
                            } else {
                                router.onOpenTripsTab?()
                            }
                        },
                        onReviewDiff: { _ in
                            if let itinerary = turn.itinerary {
                                router.onOpenItinerary?(itinerary)
                            } else {
                                router.onOpenTripsTab?()
                            }
                        },
                        onReviewSource: { card in
                            switch card.linkScope {
                            case .officialOnly:
                                if let route = LioAnswerBlockV2ActionResolver.officialBookingRoute(
                                    for: card,
                                    authorized: authorizedV2Tools
                                ) {
                                    router.onOpenCard?(route)
                                } else {
                                    router.onFeatureUnavailable?()
                                }
                            case .source:
                                if let url = LioAnswerBlockV2ActionResolver.verifiedSourceURL(
                                    for: card,
                                    turnSources: turn.sources
                                ) {
                                    router.onOpenVerifiedSource?(url, card.label)
                                } else {
                                    router.onFeatureUnavailable?()
                                }
                            }
                        },
                        onReviewPartner: { card in
                            switch LioAnswerBlockV2ActionResolver.partnerDestination(
                                for: card,
                                authorized: authorizedV2Tools
                            ) {
                            case .openESIMStore:
                                router.onOpenESIMStore?()
                            case .toolRoute(let route):
                                router.onOpenCard?(route)
                            case .unavailable:
                                router.onFeatureUnavailable?()
                            }
                        }
                    )
                }
                .lioQuoteCardMenu(quote, language: language)
                .lioEntrance(.fade, active: core.entering.contains(.answer)) { router.onRemoveEntrance?(turn.id, .answer) }
                .onAppear {
                    if let token = core.conversationToken {
                        router.onFirstText?(turn.id, token)
                        if turn.status == .finished {
                            router.onBodyComplete?(turn.id, token)
                        }
                    }
                }
                // RT-17 / EX-04: coexist-render safety & driver catalog cards not losslessly replaced by answerBlockV2.
                let coexistingShowCards = LioAnswerBlockV2ShowCardCoexistence.coexistingShowCards(
                    from: turn.showCards,
                    with: batch
                )
                if turn.status == .finished, !coexistingShowCards.isEmpty {
                    LioCatalogCards(cards: coexistingShowCards, language: language, onSavePhrase: core.savePhraseHandler)
                }
                if turn.status == .finished, !turn.sources.isEmpty {
                    LioHarnessSourcesBadge(sources: turn.sources, language: language)
                }
                if turn.status == .finished, let note = turn.memoryNote {
                    LioMemoryNoteLine(note: note, language: language,
                                      open: core.hasSavedMemory ? { router.onOpenMemoryNotePage?() } : nil)
                }
            } else if !turn.answer.isEmpty {
                let parts = (core.answerLayoutOn && turn.layout == .split) ? LioAnswerParts(turn.answer) : LioAnswerParts(whole: turn.answer)
                let spans = core.answerRichOn ? parts.places(turn.places) : (head: [], tail: [])
                let allowedSourceURLs = Set(turn.sources.compactMap(\.url))
                let quote = answerShown ? turn.answer : nil
                lioReply {
                    placeHosted(spans.head, allowedSourceURLs: allowedSourceURLs) {
                        LioStreamingText(source: parts.head, places: spans.head, allowedSourceURLs: allowedSourceURLs,
                                         streaming: turn.status == .answering,
                                         animate: core.entering.contains(.answer), language: language,
                                         presentationActive: core.presentationActive,
                                         identifier: "lio.answer",
                                         onFirstVisible: {
                                             if let token = core.conversationToken { router.onFirstText?(turn.id, token) }
                                         },
                                         onComplete: {
                                             if parts.tail == nil, let token = core.conversationToken {
                                                 router.onBodyComplete?(turn.id, token)
                                             }
                                         },
                                         onLayout: {
                                             if let token = core.conversationToken { router.onStreamingLayout?(turn.id, token) }
                                         })
                    }
                }
                .lioQuoteCardMenu(quote, language: language)
                .lioEntrance(.fade, active: core.entering.contains(.answer)) { router.onRemoveEntrance?(turn.id, .answer) }
                if let tail = parts.tail {
                    lioReply(byline: false) {
                        placeHosted(spans.tail, allowedSourceURLs: allowedSourceURLs) {
                            LioStreamingText(source: tail, places: spans.tail, allowedSourceURLs: allowedSourceURLs,
                                             streaming: turn.status == .answering,
                                             animate: core.entering.contains(.answerTail), language: language,
                                             presentationActive: core.presentationActive,
                                             identifier: "lio.answer.2",
                                             onFirstVisible: {
                                                 if let token = core.conversationToken { router.onFirstText?(turn.id, token) }
                                             },
                                             onComplete: {
                                                 if let token = core.conversationToken { router.onBodyComplete?(turn.id, token) }
                                             },
                                             onLayout: {
                                                 if let token = core.conversationToken { router.onStreamingLayout?(turn.id, token) }
                                             })
                        }
                    }
                    .lioQuoteCardMenu(quote, language: language)
                    .lioEntrance(.fade, active: core.entering.contains(.answerTail)) { router.onRemoveEntrance?(turn.id, .answerTail) }
                }
                if core.answerRichOn, core.placeImagesEnabled {
                    LioAnswerPlaceCards(spans: spans.head + spans.tail, language: language, finished: turn.status == .finished,
                                        animateImages: core.entering.contains(.answer), addToTrip: activePlaceAdder)
                }
                if core.answerRichOn, turn.status == .finished, !turn.cards.isEmpty {
                    LioAnswerCards(cards: turn.cards, language: language, routable: core.routableTools,
                                   open: { router.onOpenCard?($0) })
                }
                if core.answerRichOn, turn.status == .finished, !LioCatalogCard.renderableCards(turn.showCards).isEmpty {
                    LioCatalogCards(cards: turn.showCards, language: language, onSavePhrase: core.savePhraseHandler)
                }
                if turn.status == .finished, !turn.sources.isEmpty {
                    LioHarnessSourcesBadge(sources: turn.sources, language: language)
                }
                if turn.status == .finished, let note = turn.memoryNote {
                    LioMemoryNoteLine(note: note, language: language,
                                      open: core.hasSavedMemory ? { router.onOpenMemoryNotePage?() } : nil)
                }
                if core.answerLayoutOn, turn.status == .finished, !(turn.followups.isEmpty && turn.chips.isEmpty) {
                    LioAnswerFollowups(actions: turn.followups, chips: turn.chips,
                                       open: { router.onOpenFollowup?($0) },
                                       ask: { router.onAskChip?($0) })
                }
            }
            messageStatus
            if core.isPaused { pausedReadsRow }
            if answerShown {
                LioAnswerFooter(language: language, showsDisclosure: core.showsAIDisclosure,
                                feedback: router.onFeedbackControl?(turn))
                    .id(core.sessionRevision)
                    .onAppear { router.onFooterAppear?(turn) }
            }
            if core.hasMemoryActions {
                if core.isMemoryAskTurn {
                    LioMemoryConsentCard(language: language,
                                         turnOn: { router.onAnswerMemoryQuestion?(true) },
                                         notNow: { router.onAnswerMemoryQuestion?(false) })
                }
                ForEach(core.visibleMemoryTags) { tag in
                    LioMemoryConfirmation(text: tag.text, language: language, disabled: core.memoryDisabled,
                                          waiting: core.memoryDisabled && core.activeMemoryTag == tag,
                                          notice: props.inlineTagNotices[tag]?.text(language),
                                          remember: { router.onChooseMemory?(.remember, tag, turn.id) },
                                          dismiss: { router.onChooseMemory?(.dismiss, tag, turn.id) })
                        .lioEntrance(.rise, active: core.entering.contains(.memory)
                            && !core.seenMemoryTags.contains(tag) && core.isSceneActive)
                        .onAppear {
                            if let token = core.conversationToken { router.onMarkMemoryTagSeen?(tag, token) }
                        }
                }
                ForEach(props.memoryFeedback) { feedback in
                    LioMemoryFeedbackView(feedback: feedback, language: language) {
                        router.onDismissMemoryFeedback?(feedback.tag)
                    }
                    .transition(.opacity)
                }
                .animation(LioTheme.Motion.animation(LioTheme.Motion.change, reduceMotion: reduceMotion),
                           value: props.memoryFeedback.count)
            }
            if let itinerary = turn.itinerary {
                let fresh = core.entering.contains(.card)
                let card = LioTripCard(turnID: turn.id, itinerary: itinerary)
                if !fresh || cardBodyReady {
                    LioResultEntrance(fresh: fresh, presentationActive: core.presentationActive, onShown: {
                        if let token = core.conversationToken { router.onCardShown?(turn.id, token) }
                    }) { celebrate in
                        let existingCard = LioItineraryCard(itinerary: core.latestTripCurrent ?? itinerary, language: language, celebrate: celebrate) {
                            router.onOpenItinerary?(itinerary)
                        } actions: {
                            if core.isLatestTripCard {
                                if core.latestTripCanUndo {
                                    Button(language.pick(
                                        en: "Undo",
                                        zh: "撤销",
                                        fr: "Annuler",
                                        ja: "元に戻す",
                                        ru: "Отменить",
                                        es: "Deshacer",
                                        ko: "실행 취소",
                                        de: "Rückgängig"
                                    )) {
                                        router.onUndoItinerary?(card)
                                    }
                                    .buttonStyle(.bordered)
                                    .disabled(core.latestTripBusy || core.latestTripPending || core.hasPending || !core.isSceneActive)
                                    .accessibilityIdentifier("lio.chat.trip.undo")
                                }
                                if core.latestTripPending {
                                    Text(language.pick(
                                        en: "Waiting for the trip to update…",
                                        zh: "正在等行程更新…",
                                        fr: "Mise à jour du voyage en cours…",
                                        ja: "旅程の更新を待っています…",
                                        ru: "Ожидаем обновления поездки…",
                                        es: "Esperando a que se actualice el viaje…",
                                        ko: "여행 일정 업데이트를 기다리는 중…",
                                        de: "Reise wird aktualisiert…"
                                    ))
                                        .font(.footnote)
                                }
                                if let notice = core.latestTripNotice {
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
    private func explorationReply(display: LioExplorationDisplay) -> some View {
        let presentation = display.presentation
        if !presentation.segments.isEmpty || !presentation.profile.isEmpty || !presentation.notices.isEmpty
            || !presentation.exits.isEmpty || !presentation.answer.isEmpty || !display.questions.isEmpty {
            let questions = Binding<LioQuestionDraft> {
                var value = core.questionDraft ?? display.draft()
                value.apply(messageID: display.messageID, questions: display.questions)
                return value
            } set: { value in
                if let token = core.conversationToken { router.onUpdateQuestionDraft?(turn.id, token, value) }
            }
            LioExplorationReplyView(presentation: presentation, questions: questions, language: language,
                                    canSend: core.canRespond, offersQuoteCard: answerShown,
                                    editProfile: { entry in
                                        if let token = core.conversationToken {
                                            router.onEditExplorationProfile?(turn.id, token, entry)
                                        }
                                    },
                                    onSend: { text in
                                        if let token = core.conversationToken {
                                            router.onSendExplorationText?(turn.id, token, text)
                                        }
                                    })
            .accessibilityIdentifier("lio.exploration.\(display.messageID)")
            .id(LioEntranceKey(turn: turn.id, part: .answer))
            .onChange(of: display, initial: true) { _, value in
                if let token = core.conversationToken {
                    router.onExplorationDisplayChange?(turn, token, value)
                }
            }
            .onChange(of: turn.status) { _, _ in
                if let token = core.conversationToken {
                    router.onExplorationStatusChange?(turn, token, presentation)
                }
            }
        }
    }

    @ViewBuilder
    private func placeHosted<Content: View>(
        _ spans: [LioPlaceSpan],
        allowedSourceURLs: Set<URL>,
        @ViewBuilder _ content: () -> Content
    ) -> some View {
        // Always wrap in `LioPlaceMentionHost` even when `answerRichOn == false` so Markdown
        // links can NEVER escape to `.systemAction` / Safari without `LioExternalLinkGate`.
        LioPlaceMentionHost(
            spans: core.answerRichOn ? spans : [],
            language: language,
            addToTrip: core.answerRichOn ? activePlaceAdder : nil,
            allowedSourceURLs: allowedSourceURLs,
            content: content
        )
    }

    @ViewBuilder
    private func lioReply<Content: View>(byline: Bool = true, @ViewBuilder _ content: () -> Content) -> some View {
        let replyShape = UnevenRoundedRectangle(
            topLeadingRadius: LioTheme.Radius.tail,
            bottomLeadingRadius: LioTheme.Radius.card,
            bottomTrailingRadius: LioTheme.Radius.card,
            topTrailingRadius: LioTheme.Radius.card
        )
        VStack(alignment: .leading, spacing: LioTheme.Spacing.xs) {
            if byline {
                HStack(spacing: 6) {
                    LioPortrait(size: 22)
                    Text("Lio")
                        .font(.subheadline.weight(.semibold))
                        .foregroundStyle(LioTheme.ink)
                }
                .accessibilityHidden(true)
            }
            content()
                .padding(.horizontal, 14)
                .padding(.vertical, 12)
                .lioElevatedCard(replyShape)
                .padding(.trailing, dynamicTypeSize.isAccessibilitySize ? 0 : LioTheme.Spacing.xl)
        }
        .frame(maxWidth: .infinity, alignment: .leading)
    }

    private var pausedReadsRow: some View {
        VStack(alignment: .leading, spacing: LioTheme.Spacing.xs) {
            Text(language.pick(
                en: "No progress for a while. Auto-refresh paused.",
                zh: "很久没有新进展，已暂停自动刷新。",
                fr: "Aucun changement depuis un moment. Actualisation automatique en pause.",
                ja: "しばらく更新がないため、自動更新を一時停止しました。",
                ru: "Давно нет обновлений. Автообновление приостановлено.",
                es: "Sin cambios desde hace un rato. Actualización automática en pausa.",
                ko: "잠시 진행이 없어 자동 새로고침을 멈췄습니다.",
                de: "Schon länger keine Änderung. Automatische Aktualisierung pausiert."
            ))
                .font(.footnote)
                .foregroundStyle(LioTheme.inkSecondary)
            Button { router.onResumePausedReads?() } label: {
                Text(language.pick(
                    en: "Tap to refresh",
                    zh: "点此刷新",
                    fr: "Touchez pour actualiser",
                    ja: "タップして更新",
                    ru: "Нажмите, чтобы обновить",
                    es: "Toca para actualizar",
                    ko: "탭하여 새로고침",
                    de: "Zum Aktualisieren tippen"
                ))
                    .foregroundStyle(LioTheme.ink)
                    .frame(minHeight: 44, alignment: .leading)
                    .contentShape(Rectangle())
            }
            .buttonStyle(.bordered)
            .disabled(!core.isSceneActive || core.hasPending)
            .accessibilityIdentifier("lio.paused.refresh")
        }
        .accessibilityIdentifier("lio.paused")
    }

    private func readFailureMessage(_ failure: LioRequestProblem) -> some View {
        let canReconnect = core.canReconnect
        return VStack(alignment: .leading, spacing: LioTheme.Spacing.xs) {
            RunReadableText(text: failure.message(language), color: LioTheme.ink)
                .accessibilityIdentifier("lio.read.failure")
            RunReadableText(text: failure.nextStep(language), color: LioTheme.inkSecondary)
            Button {
                router.onRetryReadFailure?(canReconnect)
            } label: {
                Text(canReconnect
                    ? language.pick(en: "Reconnect", zh: "重新连接", fr: "Reconnecter", ja: "再接続", ru: "Подключиться снова", es: "Reconectar", ko: "다시 연결", de: "Erneut verbinden")
                    : language.pick(en: "Try reading again", zh: "再次查看", fr: "Réessayer", ja: "もう一度読み込む", ru: "Попробовать снова", es: "Intentar de nuevo", ko: "다시 불러오기", de: "Erneut laden"))
                    .foregroundStyle(LioTheme.ink)
                    .frame(minHeight: 44)
            }
            .disabled(!core.isSceneActive || (core.hasPending && !canReconnect))
            .accessibilityIdentifier("lio.read.retry")
            Button { router.onShowProblemNotes?() } label: {
                Text(language.pick(
                    en: "View problem notes",
                    zh: "查看问题记录",
                    fr: "Voir les notes d’incident",
                    ja: "問題メモを見る",
                    ru: "Посмотреть заметки о проблеме",
                    es: "Ver notas de incidencias",
                    ko: "문제 기록 보기",
                    de: "Problemhinweise ansehen"
                ))
                    .foregroundStyle(LioTheme.inkSecondary)
                    .frame(minHeight: 44)
            }
            .accessibilityIdentifier("lio.read.problems")
        }
    }

    @ViewBuilder
    private var messageStatus: some View {
        switch turn.status {
        case .working(.queued):
            Text(language.pick(
                en: "It’s busy right now. You’re in the queue.",
                zh: "人有点多，正在排队",
                fr: "Beaucoup de demandes en ce moment. Vous êtes dans la file.",
                ja: "ただいま混み合っています。順番にお答えします。",
                ru: "Сейчас много обращений. Вы в очереди.",
                es: "Hay mucha actividad ahora mismo. Estás en la cola.",
                ko: "지금 이용자가 많아 차례를 기다리고 있어요.",
                de: "Gerade ist viel los. Du bist in der Warteschlange."
            ))
                .font(.footnote)
                .foregroundStyle(LioTheme.inkSecondary)
                .accessibilityIdentifier("lio.queued")
        case .thinking, .working:
            let input = LioThinkingInput(turn.exploration?.progress)
            LioThinkingIndicator(since: router.onIndicatorStart?(turn.id) ?? Date(), progress: input.progress, planningDays: input.planningDays,
                                 language: language, onVisible: { router.onMarkIndicatorVisible?(turn.id) },
                                 redesignCategory: LioThinkingCategory(status: turn.status))
        case .failed(let failure):
            if let readFailure = turn.readFailure {
                readFailureMessage(readFailure)
            } else {
                let message = switch failure {
                case .notSent:
                    language.pick(
                        en: "Message couldn’t be sent. Check your connection and tap to try again.",
                        zh: "消息没发出去。检查网络后，点感叹号重发。",
                        fr: "Le message n’a pas pu être envoyé. Vérifiez votre réseau puis touchez pour réessayer.",
                        ja: "メッセージを送信できませんでした。通信状況を確認してもう一度タップしてください。",
                        ru: "Сообщение не удалось отправить. Проверьте связь и нажмите, чтобы повторить.",
                        es: "No se pudo enviar el mensaje. Comprueba tu conexión y toca para reintentar.",
                        ko: "메시지를 보내지 못했습니다. 연결을 확인한 뒤 탭해서 다시 시도해 주세요.",
                        de: "Nachricht konnte nicht gesendet werden. Prüfe deine Verbindung und tippe zum Wiederholen."
                    )
                case .busy:
                    language.pick(
                        en: "It’s still busy. The message wasn’t sent; tap to try again.",
                        zh: "人还是有点多，消息没发出去。点感叹号再试一次。",
                        fr: "C’est encore très demandé. Le message n’a pas été envoyé ; touchez pour réessayer.",
                        ja: "まだ混み合っているため送信できませんでした。もう一度タップしてお試しください。",
                        ru: "Сервис всё ещё занят. Сообщение не отправлено — нажмите, чтобы повторить.",
                        es: "Sigue habiendo mucha actividad. El mensaje no se envió; toca para reintentar.",
                        ko: "아직 혼잡해서 메시지가 전송되지 않았습니다. 탭해서 다시 시도해 주세요.",
                        de: "Es ist weiterhin viel los. Die Nachricht wurde nicht gesendet — tippe zum Wiederholen."
                    )
                case .invalidInput:
                    language.pick(
                        en: "This message couldn’t be sent. Please try a different message.",
                        zh: "这条消息没发出去，请换个说法再试。",
                        fr: "Ce message n’a pas pu être envoyé. Essayez une autre formulation.",
                        ja: "このメッセージは送信できませんでした。別の表現でお試しください。",
                        ru: "Это сообщение не удалось отправить. Попробуйте написать иначе.",
                        es: "No se pudo enviar este mensaje. Prueba con otro texto.",
                        ko: "이 메시지는 보낼 수 없습니다. 다른 표현으로 다시 시도해 주세요.",
                        de: "Diese Nachricht konnte nicht gesendet werden. Bitte formuliere sie anders."
                    )
                case .dailyLimit:
                    language.pick(
                        en: "You’ve used all your questions for today. Try again tomorrow.",
                        zh: "今天的问题额度已用完，明天再来聊吧。",
                        fr: "Vous avez utilisé toutes vos questions pour aujourd’hui. Réessayez demain.",
                        ja: "本日の質問回数を使い切りました。明日またご利用ください。",
                        ru: "Вы исчерпали лимит вопросов на сегодня. Попробуйте снова завтра.",
                        es: "Has usado todas tus preguntas de hoy. Vuelve a intentarlo mañana.",
                        ko: "오늘 질문 횟수를 모두 사용했습니다. 내일 다시 이용해 주세요.",
                        de: "Du hast dein heutiges Fragenkontingent aufgebraucht. Versuch es morgen erneut."
                    )
                case .serviceLimit:
                    language.pick(
                        en: "Lio couldn’t finish this request within the current limit.",
                        zh: "这次没能在限额内答完。",
                        fr: "Lio n’a pas pu terminer cette réponse dans la limite actuelle.",
                        ja: "現在の上限内でこの回答を完了できませんでした。",
                        ru: "Lio не смог завершить этот ответ в пределах текущего лимита.",
                        es: "Lio no pudo terminar esta respuesta dentro del límite actual.",
                        ko: "현재 한도 내에서 이 답변을 완료하지 못했습니다.",
                        de: "Lio konnte diese Antwort im aktuellen Limit nicht fertigstellen."
                    )
                case .unfinished:
                    language.pick(
                        en: "I couldn’t finish this one.",
                        zh: "这次没答完。",
                        fr: "Je n’ai pas pu terminer cette réponse.",
                        ja: "この回答を最後まで終えられませんでした。",
                        ru: "Не удалось завершить этот ответ.",
                        es: "No pude terminar esta respuesta.",
                        ko: "이 답변을 끝까지 마치지 못했습니다.",
                        de: "Ich konnte diese Antwort nicht abschließen."
                    )
                case .waiting:
                    language.pick(
                        en: "I don’t have an answer for this yet.",
                        zh: "这条消息暂时还没有回答。",
                        fr: "Je n’ai pas encore de réponse pour ceci.",
                        ja: "このメッセージへの回答はまだありません。",
                        ru: "Ответа на это сообщение пока нет.",
                        es: "Todavía no tengo una respuesta para esto.",
                        ko: "이 메시지에 대한 답변이 아직 없습니다.",
                        de: "Hierzu gibt es noch keine Antwort."
                    )
                case .unavailable where turn.fromTimeline: LioAskAgainDraft.message(language)
                case .unavailable:
                    language.pick(
                        en: "Chat isn’t available right now.",
                        zh: "现在暂时不能聊天。",
                        fr: "Le chat n’est pas disponible pour le moment.",
                        ja: "現在チャットは利用できません。",
                        ru: "Чат сейчас недоступен.",
                        es: "El chat no está disponible en este momento.",
                        ko: "지금은 채팅을 이용할 수 없습니다.",
                        de: "Der Chat ist gerade nicht verfügbar."
                    )
                }
                Text(message)
                    .font(.footnote)
                    .foregroundStyle(LioTheme.inkSecondary)
                    .accessibilityIdentifier("lio.failure")
                if failure == .unavailable, turn.fromTimeline, core.allowsAIProcessing {
                    Button {
                        router.onAskAgainDraft?(turn.question.text)
                    } label: {
                        RunReadableText(text: LioAskAgainDraft.button(language), color: LioTheme.ink)
                            .frame(minHeight: 44, alignment: .leading)
                            .contentShape(Rectangle())
                    }
                    .buttonStyle(.bordered)
                    .accessibilityIdentifier("lio.failure.ask-again")
                }
                if failure == .serviceLimit || (failure == .unavailable && turn.fromTimeline) {
                    Text(language.pick(
                        en: "If this keeps happening, view problem notes and email admin@go2china.space.",
                        zh: "如果持续失败，请查看问题记录并发送邮件至 admin@go2china.space。",
                        fr: "Si cela se reproduit, consultez les notes d’incident et écrivez à admin@go2china.space.",
                        ja: "繰り返し発生する場合は、問題メモをご確認のうえ admin@go2china.space までご連絡ください。",
                        ru: "Если ошибка повторяется, откройте заметки о проблеме и напишите на admin@go2china.space.",
                        es: "Si sigue ocurriendo, revisa las notas de incidencias y escribe a admin@go2china.space.",
                        ko: "문제가 계속되면 문제 기록을 확인한 뒤 admin@go2china.space로 문의해 주세요.",
                        de: "Wenn dies weiterhin passiert, öffne die Problemhinweise und schreib an admin@go2china.space."
                    ))
                        .font(.caption)
                        .foregroundStyle(LioTheme.inkSecondary)
                        .accessibilityIdentifier("lio.failure.next-step")
                    Button { router.onShowProblemNotes?() } label: {
                        RunReadableText(text: language.pick(
                            en: "View problem notes",
                            zh: "查看问题记录",
                            fr: "Voir les notes d’incident",
                            ja: "問題メモを見る",
                            ru: "Посмотреть заметки о проблеме",
                            es: "Ver notas de incidencias",
                            ko: "문제 기록 보기",
                            de: "Problemhinweise ansehen"
                        ), color: LioTheme.ink)
                            .frame(minHeight: 44, alignment: .leading)
                            .contentShape(Rectangle())
                    }
                    .buttonStyle(.bordered)
                    .accessibilityIdentifier("lio.failure.problems")
                }
                if !core.selectedBlank, failure == .unfinished, core.allowsAIProcessing {
                    Button(language.pick(
                        en: "Ask again",
                        zh: "重新问",
                        fr: "Redemander",
                        ja: "もう一度聞く",
                        ru: "Спросить снова",
                        es: "Preguntar de nuevo",
                        ko: "다시 물어보기",
                        de: "Erneut fragen"
                    )) {
                        router.onAskAgainUnfinished?(turn.id)
                    }
                    .buttonStyle(.borderedProminent)
                    .tint(LioTheme.vermilion)
                    .foregroundStyle(LioTheme.onVermilion)
                    .controlSize(.large)
                    .disabled(core.hasPending)
                    .accessibilityIdentifier("lio.askAgain")
                }
            }
        case .answering, .finished:
            EmptyView()
        }
    }
}
#endif
