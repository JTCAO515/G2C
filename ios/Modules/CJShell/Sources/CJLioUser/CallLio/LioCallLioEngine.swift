import Foundation
import Observation

// MARK: - App-Wide Host Session & Sign-Out Lifecycle Coordinator (P0-2 & P1-4)

/// Weak-reference coordinator bridging host sign-in credentials and sign-out teardown to all live `LioCallLioEngine`
/// instances (both `LioHome` and standalone `LioAudioGuideView`) without forming retain cycles.
@MainActor
public final class LioCallLioLifecycleCoordinator {
    public static let shared = LioCallLioLifecycleCoordinator()

    private struct WeakEngineBox {
        weak var engine: LioCallLioEngine?
    }

    private var engines: [ObjectIdentifier: WeakEngineBox] = [:]
    public private(set) var hostEndpoint: URL?
    public private(set) var hostBearerProvider: (@Sendable () async -> String?)?

    public init() {}

    public func register(_ engine: LioCallLioEngine) {
        pruneDead()
        engines[ObjectIdentifier(engine)] = WeakEngineBox(engine: engine)
        if let hostEndpoint, let hostBearerProvider {
            engine.configureLiveTransportSession(baseEndpoint: hostEndpoint, bearerProvider: hostBearerProvider)
        }
    }

    public func unregister(_ engine: LioCallLioEngine) {
        engines.removeValue(forKey: ObjectIdentifier(engine))
    }

    /// Binds signed-in host endpoint & bearer provider to all registered Call Lio engines (P1-4).
    public func configureHostSession(
        endpoint: URL?,
        bearerProvider: (@Sendable () async -> String?)?
    ) {
        pruneDead()
        self.hostEndpoint = endpoint
        self.hostBearerProvider = bearerProvider
        for box in engines.values {
            box.engine?.configureLiveTransportSession(baseEndpoint: endpoint, bearerProvider: bearerProvider)
        }
    }

    /// Immediately clears host credentials, disables proximity monitoring, ends active calls, and wipes summaries (P0-2).
    public func terminateForSignOut() {
        pruneDead()
        self.hostEndpoint = nil
        self.hostBearerProvider = nil
        let activeEngines = engines.values.compactMap(\.engine)
        for engine in activeEngines {
            engine.terminateImmediatelyForSignOut()
        }
    }

    private func pruneDead() {
        engines = engines.filter { $0.value.engine != nil }
    }
}

// MARK: - Central Call Lio State Machine

/// Central Swift 6 `@MainActor @Observable` state machine for Build 115 Call Lio.
///
/// Orchestrates:
/// 1. Three-stage smooth morphing (`fullStage` <-> `cardDrawer` <-> `floatingCapsule` -> `ended`).
/// 2. `lio-bust-v2` 4-state avatar (`listening` / `thinking` / `speaking` / `awaitingConfirmation`).
/// 3. Rolling 2-line caption window + full in-memory transcript for the single collapsible post-call card.
/// 4. Acoustic guardrails: `> 70 dB` for 3s -> Hold-to-Talk suggestion; `30s` silence -> half-rate standby;
///    `60s` silence -> automatic hangup; tool-wait & reconnect -> billing pause.
/// 5. Audio routing (Speaker / Earpiece / Bluetooth) + proximity sensor auto-earpiece near ear
///    (strictly disabled on minimize / background / sign-out / teardown — P0-2).
/// 6. Explicit trip-draft confirmation guard (voice alone never commits itinerary mutations).
/// 7. 15-city GPS Audio Guide interrupt & automatic resume after hangup.
/// 8. Dynamic Island / Live Activity state bridge + zero raw audio persistence + permanently free SOS.
@MainActor
@Observable
public final class LioCallLioEngine {
    public static let maxVisibleCaptionLines = 2
    public static let maxRetainedSummaries = 20
    public static let liveSpeechFreshnessSeconds: TimeInterval = 1.5

    // MARK: - Observable Presentation State

    public private(set) var stage: LioCallLioPresentationStage = .ended
    public private(set) var avatarState: LioCallLioAvatarState = .listening
    public private(set) var track: LioCallLioTrack = .qwenAudio4Live
    public private(set) var billingState: LioCallLioBillingState = .active
    public private(set) var language: LioLanguage = .english
    public private(set) var sessionID: String = ""
    /// True ONLY once an actual voice media session connected (false while parked on 0-balance top-up gate — P1-3).
    public private(set) var hasConnectedMediaSession: Bool = false

    public private(set) var audioRoute: LioCallLioAudioRoute = .speaker
    private var routeBeforeProximityEar: LioCallLioAudioRoute?
    public private(set) var isNearEar: Bool = false
    public private(set) var isSceneActive: Bool = true

    public private(set) var pickupMode: LioCallLioPickupMode = .handsFreeDuplex
    public private(set) var isMuted: Bool = false
    public private(set) var isHoldToTalkPressed: Bool = false
    public private(set) var isWeakNetwork: Bool = false
    public private(set) var isReconnecting: Bool = false
    public private(set) var isWaitingOnTool: Bool = false
    public private(set) var showsHighNoiseBanner: Bool = false
    public private(set) var showsStandbyBanner: Bool = false
    public private(set) var statusBannerMessage: String?

    /// Live audio envelope `[0.0, 1.0]` driving subtle pink-purple wallpaper breathing (ignored under Reduce Motion).
    public private(set) var audioLevel: Double = 0.0
    public private(set) var ambientDBSPL: Double = 42.0

    public private(set) var wallet: LioCallLioWalletSnapshot
    public private(set) var elapsedSeconds: Int = 0
    public private(set) var activeBilledSeconds: Int = 0
    public private(set) var standbyBilledSeconds: Int = 0

    /// Full in-memory transcript for the single collapsible post-call summary card (0 raw audio files).
    public private(set) var transcriptLines: [LioCallLioCaptionLine] = []
    /// Interactive cards currently presented in Stage 2 card drawer.
    public private(set) var activeCards: [LioCallLioVisualCard] = []
    /// Confirmed itinerary updates collected ONLY via explicit user confirmation tap.
    public private(set) var confirmedTripChanges: [String] = []
    /// Context when invoked via 15-city GPS Audio Guide "Ask Lio".
    public private(set) var audioGuideContext: LioCallLioAudioGuideContext?
    /// Latest finished call summary records shown as single collapsible cards in the chat stream.
    public private(set) var recentSummaries: [LioCallLioSummaryRecord] = []

    /// Optional callbacks wired by host UI / Audio Guide / Trip Canvas.
    public var onCallEnded: (@MainActor (LioCallLioSummaryRecord) -> Void)?
    public var onTripDraftConfirmed: (@MainActor (String, [String]) -> Void)?
    public var onOpenSOS: (@MainActor () -> Void)?

    // MARK: - Internal Dependencies & Concurrency Guards

    private let transport: any LioCallLioTransportClient
    private let audioHardware: any LioCallLioAudioHardwareControlling
    private let liveActivity: LioCallLioLiveActivityController
    private let clock: @Sendable () -> Date
    private var acousticMonitor = LioCallLioAcousticMonitor()
    private var onResumeAudioGuide: (@MainActor () -> Void)?
    /// Monotonic generation token fencing async `startCall()` handshakes against concurrent `endCall()` (P1-2).
    private var sessionGeneration: UInt64 = 0
    /// Latest live microphone speech/SPL metrics fed into hands-free duplex 1s timer (P1-4).
    private var latestLiveSpeechDetected: Bool = false
    private var latestLiveSpeechTimestamp: Date = .distantPast
    private var latestLiveAmbientDBSPL: Double = 42.0
    @ObservationIgnored nonisolated(unsafe) private weak var observedVoicePackStore: LioTripPassStore?
    @ObservationIgnored nonisolated(unsafe) private var voicePackObserverToken: UUID?
    private var creditedTopUpTransactionIDs: Set<String> = []
    private var configuredEndpoint: URL?
    private var configuredBearerProvider: (@Sendable () async -> String?)?
    @ObservationIgnored nonisolated(unsafe) private var streamTask: Task<Void, Never>?
    @ObservationIgnored nonisolated(unsafe) private var timerTask: Task<Void, Never>?
    private let enableLiveTimer: Bool
    private let registerWithCoordinator: Bool

    public init(
        initialWallet: LioCallLioWalletSnapshot = LioCallLioWalletSnapshot(freeSeconds: 300),
        transport: any LioCallLioTransportClient = LioCallLioLiveTransportClient(),
        audioHardware: (any LioCallLioAudioHardwareControlling)? = nil,
        liveActivity: LioCallLioLiveActivityController = LioCallLioLiveActivityController(),
        clock: @escaping @Sendable () -> Date = { Date() },
        enableLiveTimer: Bool = true,
        registerWithCoordinator: Bool = true
    ) {
        self.wallet = initialWallet
        self.transport = transport
        #if os(iOS)
        self.audioHardware = audioHardware ?? LioCallLioIOSAudioHardwareController()
        #else
        self.audioHardware = audioHardware ?? LioCallLioNoopAudioHardwareController()
        #endif
        self.liveActivity = liveActivity
        self.clock = clock
        self.enableLiveTimer = enableLiveTimer
        self.registerWithCoordinator = registerWithCoordinator

        self.audioHardware.onProximityNearEarChanged = { [weak self] nearEar in
            self?.handleProximityNearEarChanged(nearEar)
        }
        self.audioHardware.onLiveAudioMetrics = { [weak self] isSpeech, spl in
            self?.reportLiveAudioInput(isSpeechDetected: isSpeech, ambientDBSPL: spl)
        }

        if registerWithCoordinator {
            LioCallLioLifecycleCoordinator.shared.register(self)
        }
    }

    deinit {
        streamTask?.cancel()
        timerTask?.cancel()
        if let token = voicePackObserverToken, let store = observedVoicePackStore {
            Task { @MainActor in
                store.removeVoicePackCreditedObserver(token)
            }
        }
    }

    // MARK: - Host Session & Voice Pack Store Wiring (P1-4)

    public var hasConfiguredHostSession: Bool {
        configuredEndpoint != nil && configuredBearerProvider != nil
    }

    public func isObservingVoicePackStore(_ store: LioTripPassStore) -> Bool {
        observedVoicePackStore === store
    }

    public func configureLiveTransportSession(
        baseEndpoint: URL?,
        bearerProvider: (@Sendable () async -> String?)?
    ) {
        self.configuredEndpoint = baseEndpoint
        self.configuredBearerProvider = bearerProvider
        guard let live = transport as? LioCallLioLiveTransportClient else { return }
        Task {
            await live.configureSession(baseEndpoint: baseEndpoint, bearerProvider: bearerProvider)
        }
    }

    /// Binds `LioTripPassStore` consumable voice-pack credits so purchases from either Me or Call Lio
    /// immediately credit `wallet` (and seamlessly activate a waiting 0-balance stage — P1-3 / P1-4).
    public func bindVoicePackCredits(store: LioTripPassStore = .shared) {
        if observedVoicePackStore === store, voicePackObserverToken != nil {
            return
        }
        if let existingToken = voicePackObserverToken, let existingStore = observedVoicePackStore {
            existingStore.removeVoicePackCreditedObserver(existingToken)
        }
        observedVoicePackStore = store
        voicePackObserverToken = store.addVoicePackCreditedObserver { [weak self] pack, txID in
            self?.applyTopUpVoicePack(seconds: pack.seconds, transactionID: txID)
        }
    }

    /// Feeds live microphone VAD & ambient SPL from `AVAudioEngine` (or deterministic tests) into hands-free mode.
    public func reportLiveAudioInput(isSpeechDetected: Bool, ambientDBSPL: Double) {
        let clampedSPL = ambientDBSPL.isFinite ? min(max(ambientDBSPL, 25.0), 120.0) : 42.0
        latestLiveAmbientDBSPL = clampedSPL
        self.ambientDBSPL = clampedSPL
        if isSpeechDetected && !isMuted {
            latestLiveSpeechDetected = true
            latestLiveSpeechTimestamp = clock()
            audioLevel = min(1.0, max(0.30, (clampedSPL - 35.0) / 55.0))
        } else {
            latestLiveSpeechDetected = false
        }
    }

    // MARK: - Derived Readouts

    public var isCallActive: Bool { stage.isCallActive }

    /// Strictly capped to at most 2 latest caption lines for Stage 1 soft rolling captions.
    public var visibleTwoLineCaptions: [LioCallLioCaptionLine] {
        Array(transcriptLines.suffix(Self.maxVisibleCaptionLines))
    }

    public var hasPendingTripDraft: Bool {
        activeCards.contains(where: \.isPendingTripDraft)
    }

    public var isBillingPausedForToolOrReconnect: Bool {
        isWaitingOnTool || isReconnecting
    }

    public var formattedRemainingMinutes: String {
        wallet.formattedRemainingClock
    }

    public var formattedElapsedDuration: String {
        LioCallLioWalletSnapshot.formatClock(seconds: elapsedSeconds)
    }

    /// SOS (110/120/Consulate) is permanently free and NEVER gated by remaining balance.
    public var isSOSAvailable: Bool { true }

    private var shouldEnableProximityMonitoring: Bool {
        isCallActive && hasConnectedMediaSession && isSceneActive && (stage == .fullStage || stage == .cardDrawer)
    }

    // MARK: - Lifecycle: Start & End Call

    /// Starts a new Call Lio session, optionally interrupting a 15-city GPS Audio Guide with auto-resume on hangup.
    public func startCall(
        language: LioLanguage,
        walletOverride: LioCallLioWalletSnapshot? = nil,
        audioGuideContext: LioCallLioAudioGuideContext? = nil,
        onResumeAudioGuide: (@MainActor () -> Void)? = nil
    ) async {
        // Bump generation immediately to fence any in-flight older startCall() handshake (P1-2).
        sessionGeneration &+= 1
        let myGeneration = sessionGeneration
        cancelBackgroundTasks()

        self.language = language
        if let walletOverride {
            self.wallet = walletOverride
        }
        self.audioGuideContext = audioGuideContext
        self.onResumeAudioGuide = onResumeAudioGuide
        self.elapsedSeconds = 0
        self.activeBilledSeconds = 0
        self.standbyBilledSeconds = 0
        self.transcriptLines = []
        self.activeCards = []
        self.confirmedTripChanges = []
        self.isMuted = false
        self.isHoldToTalkPressed = false
        self.pickupMode = .handsFreeDuplex
        self.isWeakNetwork = false
        self.isReconnecting = false
        self.isWaitingOnTool = false
        self.showsHighNoiseBanner = false
        self.showsStandbyBanner = false
        self.statusBannerMessage = nil
        self.routeBeforeProximityEar = nil
        self.isNearEar = false
        self.audioRoute = .speaker
        self.audioLevel = 0.15
        self.latestLiveSpeechDetected = false
        self.latestLiveSpeechTimestamp = .distantPast
        self.acousticMonitor.resetAll()

        if wallet.isExhausted {
            self.hasConnectedMediaSession = false
            self.billingState = .exhausted
            self.stage = .fullStage
            self.avatarState = .listening
            self.statusBannerMessage = LioCallLioCopy.balanceExhaustedNotice.text(language)
            audioHardware.setProximityMonitoringEnabled(false)
            return
        }

        await establishActiveMediaSession(
            generation: myGeneration,
            hasExplicitWalletOverride: walletOverride != nil
        )
    }

    private func establishActiveMediaSession(
        generation myGeneration: UInt64,
        hasExplicitWalletOverride: Bool
    ) async {
        self.hasConnectedMediaSession = true
        self.stage = .fullStage
        self.avatarState = .listening
        self.billingState = .active
        self.statusBannerMessage = nil
        audioHardware.activateVoiceSession(initialRoute: audioRoute)
        syncProximitySensorState()

        let req = LioCallLioTicketRequest(
            language: language,
            pickupMode: pickupMode,
            audioGuideContext: audioGuideContext
        )

        if let live = transport as? LioCallLioLiveTransportClient,
           configuredEndpoint != nil || configuredBearerProvider != nil {
            await live.configureSession(
                baseEndpoint: configuredEndpoint,
                bearerProvider: configuredBearerProvider
            )
            guard sessionGeneration == myGeneration, isCallActive else {
                return
            }
        }

        do {
            let ticket = try await transport.requestTicket(req)
            // Fence P1-2: if endCall() or another startCall() occurred while requesting ticket, abort cleanly!
            guard sessionGeneration == myGeneration, isCallActive else {
                return
            }

            guard ticket.isCompliantAndSafe else {
                applyOfflineFallbackMetadata()
                startLiveSecondTimerIfEnabled()
                await syncLiveActivity()
                return
            }

            self.sessionID = ticket.sessionID
            self.track = ticket.track
            if ticket.remainingSeconds > 0 && !hasExplicitWalletOverride {
                self.wallet.syncServerTotalRemainingSeconds(ticket.remainingSeconds)
            }

            let stream = try await transport.connect(ticket: ticket)
            // Fence P1-2: if endCall() happened while connecting WebSocket, immediately close the late socket!
            guard sessionGeneration == myGeneration, isCallActive else {
                await transport.disconnect(reason: .userHangup)
                return
            }

            streamTask = Task { [weak self] in
                for await event in stream {
                    guard let self, !Task.isCancelled else { return }
                    guard self.sessionGeneration == myGeneration, self.isCallActive else { return }
                    await self.handleTransportEvent(event)
                }
            }
        } catch {
            guard sessionGeneration == myGeneration, isCallActive else {
                return
            }
            applyOfflineFallbackMetadata()
        }

        // Single timer start + single Live Activity sync (eliminates duplicate timers in catch/fallback paths — P1-2).
        guard sessionGeneration == myGeneration, isCallActive else { return }
        startLiveSecondTimerIfEnabled()
        await syncLiveActivity()
    }

    private func applyOfflineFallbackMetadata() {
        sessionID = "local-\(UUID().uuidString)"
        track = .onDeviceOffline
        billingState = .active
    }

    /// Ends the call cleanly, emits strictly 1 collapsible summary card (ONLY if a media session actually connected — P1-3),
    /// releases hardware/proximity/Live Activity, and automatically resumes any paused 15-city GPS Audio Guide.
    @discardableResult
    public func endCall(reason: LioCallLioEndReason = .userHangup) async -> LioCallLioSummaryRecord? {
        guard stage != .ended else { return nil }

        // Increment generation and transition local state synchronously first (P1-2 / P0-2)
        // so UI, proximity monitoring, and hardware release immediately without waiting on network close.
        sessionGeneration &+= 1
        let didConnect = hasConnectedMediaSession
        hasConnectedMediaSession = false
        stage = .ended
        isNearEar = false
        routeBeforeProximityEar = nil
        audioLevel = 0.0
        latestLiveSpeechDetected = false

        cancelBackgroundTasks()
        audioHardware.deactivateVoiceSession()

        if reason == .silence60sAutoHangup {
            statusBannerMessage = LioCallLioCopy.autoHangup60sNotice.text(language)
        } else if reason == .balanceExhausted {
            statusBannerMessage = LioCallLioCopy.balanceExhaustedNotice.text(language)
        }

        await transport.disconnect(reason: reason)
        await liveActivity.end()

        var emittedSummary: LioCallLioSummaryRecord?
        // P1-3: Never drop a fake 00:00 summary card when user simply closed the 0-balance gate before connecting!
        if didConnect {
            let officialLinks: [LioCallLioOfficialCardLink] = activeCards.compactMap { card in
                switch card {
                case .officialKnowledge(let id, let title, _, _, let url):
                    return LioCallLioOfficialCardLink(id: id, title: title, url: url)
                case .attractionTicket(let id, let venue, _, _, let url):
                    return LioCallLioOfficialCardLink(id: id, title: venue, url: url)
                case .showCard, .tripDraft:
                    return nil
                }
            }

            let summary = LioCallLioSummaryRecord(
                sessionID: sessionID.isEmpty ? UUID().uuidString : sessionID,
                durationSeconds: elapsedSeconds,
                activeSeconds: activeBilledSeconds,
                standbySeconds: standbyBilledSeconds,
                endedAt: clock(),
                endReason: reason,
                track: track,
                confirmedChanges: confirmedTripChanges,
                linkedOfficialCards: officialLinks,
                transcriptLines: transcriptLines,
                audioGuideContext: audioGuideContext
            )
            recentSummaries.append(summary)
            if recentSummaries.count > Self.maxRetainedSummaries {
                recentSummaries.removeFirst(recentSummaries.count - Self.maxRetainedSummaries)
            }
            onCallEnded?(summary)
            emittedSummary = summary
        }

        // Automatically resume paused 15-city GPS Audio Guide after Call Lio hangup!
        let resumeCallback = onResumeAudioGuide
        let shouldResumeGuide = audioGuideContext?.wasPlayingBeforeCall == true
        onResumeAudioGuide = nil
        audioGuideContext = nil
        if shouldResumeGuide {
            resumeCallback?()
        }

        return emittedSummary
    }

    /// Synchronous fail-closed sign-out teardown: immediately clears host credentials, disables proximity monitoring,
    /// marks any active call `.ended`, wipes summaries, and disconnects transport/Live Activity cleanly (P0-2).
    public func terminateImmediatelyForSignOut() {
        let wasActive = stage != .ended
        sessionGeneration &+= 1
        hasConnectedMediaSession = false
        stage = .ended
        isSceneActive = false
        isNearEar = false
        routeBeforeProximityEar = nil
        audioLevel = 0.0
        latestLiveSpeechDetected = false
        onResumeAudioGuide = nil
        audioGuideContext = nil
        cancelBackgroundTasks()
        audioHardware.deactivateVoiceSession()
        configureLiveTransportSession(baseEndpoint: nil, bearerProvider: nil)
        clearSummariesForSignOut()
        if wasActive {
            let transportRef = transport
            let liveActivityRef = liveActivity
            Task {
                await transportRef.disconnect(reason: .userHangup)
                await liveActivityRef.end()
            }
        }
    }

    public func clearSummariesForSignOut() {
        recentSummaries.removeAll()
        creditedTopUpTransactionIDs.removeAll()
    }

    // MARK: - Three-Stage Morphing & Scene Phase / Proximity Lifecycle (P0-2)

    public func handleScenePhaseChange(isActive: Bool) {
        isSceneActive = isActive
        syncProximitySensorState()
    }

    public func minimizeToCapsule() {
        guard isCallActive else { return }
        stage = .floatingCapsule
        syncProximitySensorState()
    }

    public func expandFromCapsule() {
        guard isCallActive else { return }
        stage = activeCards.isEmpty ? .fullStage : .cardDrawer
        syncProximitySensorState()
    }

    private func syncProximitySensorState() {
        let shouldEnable = shouldEnableProximityMonitoring
        audioHardware.setProximityMonitoringEnabled(shouldEnable)
        if !shouldEnable && isNearEar {
            isNearEar = false
            if let prior = routeBeforeProximityEar {
                audioRoute = prior
                routeBeforeProximityEar = nil
                audioHardware.applyAudioRoute(prior)
            }
        }
    }

    public func presentCardDrawer(with cards: [LioCallLioVisualCard]) {
        guard isCallActive, !cards.isEmpty else { return }
        for card in cards {
            if let idx = activeCards.firstIndex(where: { $0.id == card.id }) {
                activeCards[idx] = card
            } else {
                activeCards.append(card)
            }
        }
        if hasPendingTripDraft {
            avatarState = .awaitingConfirmation
        }
        if stage != .floatingCapsule {
            stage = .cardDrawer
        }
    }

    public func dismissCardDrawerToStage1() {
        guard stage == .cardDrawer else { return }
        stage = .fullStage
    }

    public func reopenCardDrawer() {
        guard isCallActive, !activeCards.isEmpty else { return }
        stage = .cardDrawer
    }

    // MARK: - Audio Route, Proximity Sensor, Mute & Hold-to-Talk

    public func toggleMute() {
        isMuted.toggle()
        if isMuted {
            isHoldToTalkPressed = false
            latestLiveSpeechDetected = false
        }
        let muted = isMuted
        Task { await transport.sendControl(.setMuted(muted)) }
        Task { await syncLiveActivity() }
    }

    public func cycleAudioRoute() {
        selectAudioRoute(audioRoute.nextCycle)
    }

    public func selectAudioRoute(_ route: LioCallLioAudioRoute) {
        audioRoute = route
        routeBeforeProximityEar = nil
        audioHardware.applyAudioRoute(route)
    }

    /// Proximity sensor handler: raising the iPhone to the ear switches cleanly to `.earpiece`;
    /// moving away restores the traveler's prior output route (e.g. `.speaker`).
    public func handleProximityNearEarChanged(_ nearEar: Bool) {
        guard shouldEnableProximityMonitoring else { return }
        isNearEar = nearEar
        if nearEar {
            if audioRoute != .earpiece {
                routeBeforeProximityEar = audioRoute
                audioRoute = .earpiece
                audioHardware.applyAudioRoute(.earpiece)
            }
        } else if let prior = routeBeforeProximityEar {
            audioRoute = prior
            routeBeforeProximityEar = nil
            audioHardware.applyAudioRoute(prior)
        }
    }

    public func setPickupMode(_ mode: LioCallLioPickupMode) {
        pickupMode = mode
        if mode == .holdToTalk {
            showsHighNoiseBanner = false
            acousticMonitor.dismissHighNoiseSuggestion()
        } else {
            isHoldToTalkPressed = false
        }
        Task { await transport.sendControl(.setPickupMode(mode)) }
    }

    public func acceptHighNoiseHoldToTalkSuggestion() {
        setPickupMode(.holdToTalk)
    }

    public func dismissHighNoiseSuggestion() {
        showsHighNoiseBanner = false
        acousticMonitor.dismissHighNoiseSuggestion()
    }

    public func setHoldToTalkPressed(_ pressed: Bool) {
        guard pickupMode == .holdToTalk, !isMuted else {
            isHoldToTalkPressed = false
            return
        }
        isHoldToTalkPressed = pressed
        if pressed {
            acousticMonitor.resetSpeechActivity()
            if billingState == .halfRateStandby {
                billingState = .active
                showsStandbyBanner = false
                Task { await transport.sendControl(.resumeFromStandby) }
            }
            avatarState = .listening
            audioLevel = 0.72
        } else {
            audioLevel = 0.15
        }
    }

    // MARK: - Stage 2 Card Actions (Explicit Trip Draft Confirmation + Mandarin TTS)

    /// Explicitly confirms a pending trip draft card (ONLY path allowed to commit voice-proposed trip updates).
    @discardableResult
    public func confirmTripDraft(cardID: String) -> Bool {
        guard let idx = activeCards.firstIndex(where: { $0.id == cardID }),
              case let .tripDraft(_, draftID, _, changes, status) = activeCards[idx],
              status == .pendingConfirmation else {
            return false
        }
        activeCards[idx] = activeCards[idx].updatingTripDraftStatus(.confirmed)
        confirmedTripChanges.append(contentsOf: changes)
        if !hasPendingTripDraft && avatarState == .awaitingConfirmation {
            avatarState = .listening
        }
        onTripDraftConfirmed?(draftID, changes)
        Task { await transport.sendControl(.confirmTripDraft(draftID: draftID)) }
        return true
    }

    @discardableResult
    public func discardTripDraft(cardID: String) -> Bool {
        guard let idx = activeCards.firstIndex(where: { $0.id == cardID }),
              case let .tripDraft(_, draftID, _, _, status) = activeCards[idx],
              status == .pendingConfirmation else {
            return false
        }
        activeCards[idx] = activeCards[idx].updatingTripDraftStatus(.discarded)
        if !hasPendingTripDraft && avatarState == .awaitingConfirmation {
            avatarState = .listening
        }
        Task { await transport.sendControl(.discardTripDraft(draftID: draftID)) }
        return true
    }

    public func speakShowCardMandarin(_ chineseText: String) {
        audioHardware.speakMandarinPhrase(chineseText)
    }

    /// Triggers SOS (110/120/Consulate) unconditionally, even when voice balance is 00:00.
    public func openPermanentlyFreeSOS() {
        onOpenSOS?()
    }

    // MARK: - Top-Up Wallet Credit (StoreKit 2 Consumable Voice Pack — P1-3)

    /// Credits top-up seconds (idempotent per StoreKit `transactionID`) and, if currently waiting
    /// on the 0-balance stage, seamlessly activates the voice session!
    public func applyTopUpVoicePack(seconds: Int, transactionID: String? = nil) {
        if let txID = transactionID, !creditedTopUpTransactionIDs.insert(txID).inserted {
            return
        }
        wallet.creditTopUp(seconds: seconds)
        guard !wallet.isExhausted else { return }
        if billingState == .exhausted {
            billingState = .active
            statusBannerMessage = nil
            if isCallActive && !hasConnectedMediaSession {
                sessionGeneration &+= 1
                let gen = sessionGeneration
                Task { @MainActor [weak self] in
                    await self?.establishActiveMediaSession(generation: gen, hasExplicitWalletOverride: true)
                }
            }
        }
    }

    // MARK: - Deterministic 1-Second Tick (Anti-Burn Silence Guard, Noise Detection & Billing)

    /// Advances the session by 1 second (called by live timer or directly in deterministic unit tests).
    public func advanceSecond(
        isSpeechDetected: Bool,
        ambientDBSPL: Double = 45.0
    ) async {
        guard isCallActive, hasConnectedMediaSession else { return }

        self.ambientDBSPL = ambientDBSPL
        let effectiveSpeech = (!isMuted && (pickupMode == .handsFreeDuplex ? isSpeechDetected : isHoldToTalkPressed))
        self.audioLevel = effectiveSpeech ? min(1.0, max(0.35, (ambientDBSPL - 35.0) / 55.0)) : 0.12

        let acoustic = acousticMonitor.ingest(
            deltaSeconds: 1.0,
            isSpeechDetected: effectiveSpeech,
            ambientDBSPL: ambientDBSPL,
            pickupMode: pickupMode,
            isPausedForToolOrReconnect: isBillingPausedForToolOrReconnect
        )

        if acoustic.shouldSuggestHoldToTalk {
            showsHighNoiseBanner = true
        }

        if acoustic.exitedStandby {
            showsStandbyBanner = false
            billingState = isBillingPausedForToolOrReconnect ? .pausedForToolOrReconnect : .active
            await transport.sendControl(.resumeFromStandby)
        } else if acoustic.enteredHalfRateStandby30s {
            showsStandbyBanner = true
            billingState = .halfRateStandby
            await transport.sendControl(.enterStandby(reason: "silence_30s"))
        }

        if acoustic.shouldAutoHangup60s {
            _ = await endCall(reason: .silence60sAutoHangup)
            return
        }

        elapsedSeconds += 1

        // Tool wait, network reconnect, or zero-cost Track 3 offline mode pause paid minute deduction.
        if isBillingPausedForToolOrReconnect {
            billingState = .pausedForToolOrReconnect
            await syncLiveActivity()
            return
        }

        if track.isZeroCostOnDevice {
            await syncLiveActivity()
            return
        }

        let halfSecondsToCharge = (billingState == .halfRateStandby) ? 1 : 2
        if billingState == .halfRateStandby {
            standbyBilledSeconds += 1
        } else {
            activeBilledSeconds += 1
        }

        let deducted = wallet.deduct(halfSeconds: halfSecondsToCharge)
        if deducted == 0 || wallet.isExhausted {
            billingState = .exhausted
            _ = await endCall(reason: .balanceExhausted)
            return
        }

        await syncLiveActivity()
    }

    // MARK: - Transport Event Ingestion

    public func handleTransportEvent(_ event: LioCallLioTransportEvent) async {
        guard isCallActive else { return }
        switch event {
        case .connected(let connectedTrack, let sid):
            track = connectedTrack
            sessionID = sid
            isReconnecting = false
            if !isWaitingOnTool && billingState == .pausedForToolOrReconnect {
                billingState = acousticMonitor.inHalfRateStandby ? .halfRateStandby : .active
            }
        case .caption(let speakerIsUser, let text, let isFinal):
            let cleaned = text.trimmingCharacters(in: .whitespacesAndNewlines)
            guard !cleaned.isEmpty else { return }
            if !isFinal, let last = transcriptLines.last, !last.isFinal, last.speakerIsUser == speakerIsUser {
                transcriptLines[transcriptLines.count - 1] = LioCallLioCaptionLine(
                    id: last.id,
                    speakerIsUser: speakerIsUser,
                    text: cleaned,
                    isFinal: false,
                    timestamp: clock()
                )
            } else {
                transcriptLines.append(
                    LioCallLioCaptionLine(
                        speakerIsUser: speakerIsUser,
                        text: cleaned,
                        isFinal: isFinal,
                        timestamp: clock()
                    )
                )
            }
            if speakerIsUser {
                latestLiveSpeechDetected = true
                latestLiveSpeechTimestamp = clock()
                acousticMonitor.resetSpeechActivity()
                showsStandbyBanner = false
                if billingState == .halfRateStandby {
                    billingState = .active
                }
            } else {
                avatarState = hasPendingTripDraft ? .awaitingConfirmation : .speaking
            }
        case .avatarStateChanged(let next):
            avatarState = next
        case .toolCallStarted:
            isWaitingOnTool = true
            billingState = .pausedForToolOrReconnect
            avatarState = .thinking
        case .toolCallCompleted(let spokenSummary, let cards):
            isWaitingOnTool = false
            billingState = isReconnecting ? .pausedForToolOrReconnect : (acousticMonitor.inHalfRateStandby ? .halfRateStandby : .active)
            if !spokenSummary.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty {
                transcriptLines.append(
                    LioCallLioCaptionLine(
                        speakerIsUser: false,
                        text: spokenSummary,
                        isFinal: true,
                        timestamp: clock()
                    )
                )
            }
            if !cards.isEmpty {
                presentCardDrawer(with: cards)
            }
            avatarState = hasPendingTripDraft ? .awaitingConfirmation : .speaking
        case .standbyEntered:
            showsStandbyBanner = true
            billingState = .halfRateStandby
        case .standbyResumed:
            showsStandbyBanner = false
            billingState = isBillingPausedForToolOrReconnect ? .pausedForToolOrReconnect : .active
        case .networkQualityChanged(let isWeak):
            isWeakNetwork = isWeak
        case .reconnecting:
            isReconnecting = true
            billingState = .pausedForToolOrReconnect
        case .reconnected:
            isReconnecting = false
            if !isWaitingOnTool {
                billingState = acousticMonitor.inHalfRateStandby ? .halfRateStandby : .active
            }
        case .balanceUpdated(let remainingSeconds):
            wallet.syncServerTotalRemainingSeconds(remainingSeconds)
            if wallet.isExhausted {
                billingState = .exhausted
                _ = await endCall(reason: .balanceExhausted)
            }
        case .disconnected(let reason):
            _ = await endCall(reason: reason)
        }
        await syncLiveActivity()
    }

    // MARK: - Helpers

    /// Resolves whether live hands-free duplex or Hold-to-Talk currently carries active speech (P1-4).
    public func currentLiveSpeechSignal() -> Bool {
        guard !isMuted else { return false }
        switch pickupMode {
        case .holdToTalk:
            return isHoldToTalkPressed
        case .handsFreeDuplex:
            let age = clock().timeIntervalSince(latestLiveSpeechTimestamp)
            return latestLiveSpeechDetected || (age >= 0 && age <= Self.liveSpeechFreshnessSeconds)
        }
    }

    private func startLiveSecondTimerIfEnabled() {
        guard enableLiveTimer else { return }
        timerTask?.cancel()
        let myGen = sessionGeneration
        timerTask = Task { [weak self] in
            while !Task.isCancelled {
                do {
                    try await Task.sleep(for: .seconds(1))
                } catch {
                    return
                }
                guard let self, !Task.isCancelled, self.sessionGeneration == myGen, self.isCallActive else { return }
                let liveSpeech = self.currentLiveSpeechSignal()
                let spl = self.latestLiveAmbientDBSPL
                await self.advanceSecond(isSpeechDetected: liveSpeech, ambientDBSPL: spl)
            }
        }
    }

    private func cancelBackgroundTasks() {
        streamTask?.cancel()
        streamTask = nil
        timerTask?.cancel()
        timerTask = nil
    }

    private func syncLiveActivity() async {
        guard isCallActive, hasConnectedMediaSession else { return }
        let snapshot = LioCallLioLiveActivitySnapshot(
            avatarState: avatarState,
            elapsedSeconds: elapsedSeconds,
            remainingSeconds: wallet.totalRemainingSeconds,
            isMuted: isMuted,
            isHalfRateStandby: billingState == .halfRateStandby,
            track: track,
            language: language,
            updatedAt: clock()
        )
        await liveActivity.sync(snapshot: snapshot)
    }
}
