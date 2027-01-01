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
    public private(set) var connectionState: LioCallLioConnectionState = .idle
    public private(set) var avatarState: LioCallLioAvatarState = .listening
    public private(set) var track: LioCallLioTrack = .qwenAudio4Live
    public private(set) var billingState: LioCallLioBillingState = .active
    public private(set) var language: LioLanguage = .english
    public private(set) var sessionID: String = ""
    /// True ONLY once an explicit server media-ready ACK has confirmed the voice media session (RT-06).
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
    /// Mandatory safety notices surfaced from Harness v4 tool results (RT-07).
    public private(set) var activeSafetyNotices: [String] = []
    /// Confirmed itinerary updates collected ONLY via explicit user confirmation tap.
    public private(set) var confirmedTripChanges: [String] = []
    /// Context when invoked via 15-city GPS Audio Guide "Ask Lio".
    public private(set) var audioGuideContext: LioCallLioAudioGuideContext?
    /// Latest finished call summary records shown as single collapsible cards in the chat stream.
    public private(set) var recentSummaries: [LioCallLioSummaryRecord] = []
    /// Bidirectional media telemetry (strictly in-memory counters for verification & UI diagnostics).
    public private(set) var uplinkChunksSentCount: Int = 0
    public private(set) var downlinkChunksReceivedCount: Int = 0
    public private(set) var lastInterruptClearLatencyMs: Double = 0

    /// Optional callbacks wired by host UI / Audio Guide / Trip Canvas.
    public var onCallEnded: (@MainActor (LioCallLioSummaryRecord) -> Void)?
    public var onTripDraftConfirmed: (@MainActor (String, [String]) -> Void)?
    public var onOpenSOS: (@MainActor () -> Void)?

    // MARK: - Internal Dependencies & Concurrency Guards

    private enum UplinkOutboundCommand: Sendable {
        case audioChunk(Data)
        case commit
        case interrupt
    }

    /// High-confidence near-field barge-in thresholds (P1-2): avoids residual echo or street noise cutting Lio every 200ms.
    public static let handsFreeBargeInMinDBSPL: Double = 68.0
    public static let handsFreeBargeInMinSNRDB: Double = 12.0
    public static let handsFreeBargeInRequiredFrames: Int = 3

    private let transport: any LioCallLioTransportClient
    private let audioHardware: any LioCallLioAudioHardwareControlling
    private let liveActivity: LioCallLioLiveActivityController
    private let clock: @Sendable () -> Date
    private var acousticMonitor = LioCallLioAcousticMonitor()
    private var onResumeAudioGuide: (@MainActor () -> Void)?
    /// Monotonic generation token fencing async `startCall()` handshakes against concurrent `endCall()` (P1-2).
    private var sessionGeneration: UInt64 = 0
    /// Preserves whether the current call was started with an explicit test `walletOverride` (P1-1).
    private var hasExplicitWalletOverrideForCurrentCall: Bool = false
    /// Latest live microphone speech/SPL metrics fed into hands-free duplex 1s timer (P1-4).
    private var latestLiveSpeechDetected: Bool = false
    private var latestLiveSpeechTimestamp: Date = .distantPast
    private var latestLiveAmbientDBSPL: Double = 42.0
    private var ambientNoiseFloorDBSPL: Double = 45.0
    private var consecutiveBargeInFrames: Int = 0
    @ObservationIgnored nonisolated(unsafe) private weak var observedVoicePackStore: LioTripPassStore?
    @ObservationIgnored nonisolated(unsafe) private var voicePackObserverToken: UUID?
    private var creditedTopUpTransactionIDs: Set<String> = []
    private var configuredEndpoint: URL?
    private var configuredBearerProvider: (@Sendable () async -> String?)?
    @ObservationIgnored nonisolated(unsafe) private var streamTask: Task<Void, Never>?
    @ObservationIgnored nonisolated(unsafe) private var timerTask: Task<Void, Never>?
    @ObservationIgnored nonisolated(unsafe) private var uplinkSendTask: Task<Void, Never>?
    @ObservationIgnored nonisolated(unsafe) private var uplinkContinuation: AsyncStream<UplinkOutboundCommand>.Continuation?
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
        self.audioHardware.onUplinkPCM16Chunk = { [weak self] pcm16Chunk in
            self?.handleCapturedUplinkPCM16(pcm16Chunk)
        }

        if registerWithCoordinator {
            LioCallLioLifecycleCoordinator.shared.register(self)
        }
    }

    deinit {
        streamTask?.cancel()
        timerTask?.cancel()
        uplinkContinuation?.finish()
        uplinkSendTask?.cancel()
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

            // P1-2: Immediately exit half-rate standby when hands-free user speaks (zero 1s timer lag).
            if pickupMode == .handsFreeDuplex && isCallActive && hasConnectedMediaSession {
                acousticMonitor.resetSpeechActivity()
                if billingState == .halfRateStandby {
                    billingState = isBillingPausedForToolOrReconnect ? .pausedForToolOrReconnect : .active
                    showsStandbyBanner = false
                    syncUplinkCaptureGate()
                    Task { await transport.sendControl(.resumeFromStandby) }
                }
            }

            // P1-2: Debounced high-confidence near-field barge-in (prevents residual echo / ambient spikes cutting Lio).
            if pickupMode == .handsFreeDuplex && avatarState == .speaking && connectionState.isConnected {
                let bargeInFloor = max(Self.handsFreeBargeInMinDBSPL, ambientNoiseFloorDBSPL + Self.handsFreeBargeInMinSNRDB)
                if clampedSPL >= bargeInFloor {
                    consecutiveBargeInFrames += 1
                    if consecutiveBargeInFrames >= Self.handsFreeBargeInRequiredFrames {
                        consecutiveBargeInFrames = 0
                        interruptAssistantPlayback()
                    }
                } else {
                    consecutiveBargeInFrames = 0
                }
            } else {
                consecutiveBargeInFrames = 0
            }
        } else {
            latestLiveSpeechDetected = false
            consecutiveBargeInFrames = 0
            if avatarState != .speaking {
                ambientNoiseFloorDBSPL = ambientNoiseFloorDBSPL * 0.85 + clampedSPL * 0.15
            }
        }
    }

    /// True ONLY when cloud full-duplex uplink audio frames (`audio.append`) are legally allowed to stream.
    public var canTransmitCloudUplinkAudio: Bool {
        guard isCallActive,
              connectionState.isConnected,
              hasConnectedMediaSession,
              !track.isZeroCostOnDevice,
              !isMuted,
              billingState != .halfRateStandby,
              billingState != .exhausted else {
            return false
        }
        if pickupMode == .holdToTalk {
            return isHoldToTalkPressed
        }
        return true
    }

    private func syncUplinkCaptureGate() {
        audioHardware.setUplinkCaptureEnabled(canTransmitCloudUplinkAudio)
    }

    private func startSerialUplinkSender() {
        stopSerialUplinkSender()
        let (stream, continuation) = AsyncStream<UplinkOutboundCommand>.makeStream()
        self.uplinkContinuation = continuation
        let transportRef = transport
        self.uplinkSendTask = Task {
            for await command in stream {
                guard !Task.isCancelled else { return }
                switch command {
                case .audioChunk(let pcm16Data):
                    await transportRef.sendAudioPCM16(pcm16Data)
                case .commit:
                    await transportRef.commitAudio()
                case .interrupt:
                    await transportRef.interruptAudio()
                }
            }
        }
    }

    private func stopSerialUplinkSender() {
        uplinkContinuation?.finish()
        uplinkContinuation = nil
        uplinkSendTask?.cancel()
        uplinkSendTask = nil
    }

    /// Enqueues a captured `16kHz mono PCM16 (Int16 LE)` chunk onto the single serial FIFO sender (P0-2).
    public func handleCapturedUplinkPCM16(_ pcm16Data: Data) {
        guard !pcm16Data.isEmpty, canTransmitCloudUplinkAudio else { return }
        uplinkChunksSentCount += 1
        uplinkContinuation?.yield(.audioChunk(pcm16Data))
    }

    /// Local barge-in: immediately flushes `AVAudioPlayerNode` (`< 50ms`, suppressing stale anonymous frames)
    /// and enqueues `{"type": "audio.interrupt"}` in order on the serial uplink queue.
    public func interruptAssistantPlayback() {
        consecutiveBargeInFrames = 0
        let clearSeconds = audioHardware.interruptDownlinkPlayback(responseID: nil, suppressAnonymous: true)
        lastInterruptClearLatencyMs = clearSeconds * 1000.0
        if avatarState == .speaking {
            avatarState = hasPendingTripDraft ? .awaitingConfirmation : .listening
        }
        guard isCallActive, connectionState.isConnected, hasConnectedMediaSession, !track.isZeroCostOnDevice else {
            return
        }
        uplinkContinuation?.yield(.interrupt)
    }

    /// True when hardware Voice Processing AEC is currently enabled on the active audio engine.
    public var isHardwareAECEnabled: Bool {
        audioHardware.isVoiceProcessingAECEnabled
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
        self.hasExplicitWalletOverrideForCurrentCall = (walletOverride != nil)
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
        self.activeSafetyNotices = []
        self.confirmedTripChanges = []
        self.uplinkChunksSentCount = 0
        self.downlinkChunksReceivedCount = 0
        self.lastInterruptClearLatencyMs = 0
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
        self.ambientNoiseFloorDBSPL = 45.0
        self.consecutiveBargeInFrames = 0
        self.acousticMonitor.resetAll()
        audioHardware.setUplinkCaptureEnabled(false)

        if wallet.isExhausted {
            self.connectionState = .failed(.insufficientBalance)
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
            hasExplicitWalletOverride: hasExplicitWalletOverrideForCurrentCall
        )
    }

    /// Retries cloud ticket & media-ready connection after a previous connection failure.
    public func retryConnection() async {
        guard isCallActive, !hasConnectedMediaSession else { return }
        if wallet.isExhausted && hasExplicitWalletOverrideForCurrentCall {
            connectionState = .failed(.insufficientBalance)
            billingState = .exhausted
            statusBannerMessage = LioCallLioCopy.balanceExhaustedNotice.text(language)
            return
        }
        sessionGeneration &+= 1
        let gen = sessionGeneration
        cancelBackgroundTasks()
        await establishActiveMediaSession(
            generation: gen,
            hasExplicitWalletOverride: hasExplicitWalletOverrideForCurrentCall
        )
    }

    private func establishActiveMediaSession(
        generation myGeneration: UInt64,
        hasExplicitWalletOverride: Bool
    ) async {
        // RT-06 IRON LAW: Stay strictly in `.connecting` with `hasConnectedMediaSession == false`
        // until microphone permission is granted AND an explicit server media-ready ACK is received.
        self.connectionState = .connecting
        self.hasConnectedMediaSession = false
        self.stage = .fullStage
        self.avatarState = .listening
        self.billingState = .pausedForToolOrReconnect
        self.statusBannerMessage = LioCallLioMediaCopy.connectingMediaStatus.text(language)
        audioHardware.setUplinkCaptureEnabled(false)
        audioHardware.setProximityMonitoringEnabled(false)

        // P0-1: Check/request microphone permission BEFORE requesting a billable cloud ticket!
        let micGranted = await audioHardware.ensureMicrophonePermission()
        guard sessionGeneration == myGeneration, isCallActive else {
            return
        }
        guard micGranted else {
            applyConnectionFailure(.microphonePermissionDenied)
            return
        }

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
                applyConnectionFailure(.nonCompliantTicket)
                return
            }

            self.sessionID = ticket.sessionID
            self.track = ticket.track
            if !hasExplicitWalletOverride {
                self.wallet.syncServerTotalRemainingSeconds(ticket.remainingSeconds)
                if !ticket.track.isZeroCostOnDevice && self.wallet.isExhausted {
                    applyConnectionFailure(.insufficientBalance)
                    return
                }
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
            // Allow any already-buffered initial stream event (Track 3 or deterministic test mocks) to deliver
            // without blocking live WebSocket connections that await an asynchronous server `media.ready` ACK.
            for _ in 0..<12 {
                if hasConnectedMediaSession || connectionState.failureReason != nil || sessionGeneration != myGeneration || !isCallActive {
                    break
                }
                await Task.yield()
            }
            if !hasConnectedMediaSession && connectionState.failureReason == nil && sessionGeneration == myGeneration && isCallActive {
                try? await Task.sleep(for: .milliseconds(2))
            }
        } catch let transportError as LioCallLioTransportError {
            guard sessionGeneration == myGeneration, isCallActive else {
                return
            }
            applyConnectionFailure(transportError.failureReason)
        } catch {
            guard sessionGeneration == myGeneration, isCallActive else {
                return
            }
            applyConnectionFailure(.networkFailed)
        }
    }

    private func applyConnectionFailure(_ reason: LioCallLioConnectionFailureReason) {
        hasConnectedMediaSession = false
        connectionState = .failed(reason)
        if reason == .insufficientBalance {
            // P1-1: Never retain stale default 300s balance after server 402 / insufficient_balance!
            wallet.syncServerTotalRemainingSeconds(0)
            billingState = .exhausted
        } else {
            billingState = .pausedForToolOrReconnect
        }
        statusBannerMessage = LioCallLioMediaCopy.failureMessage(reason, language: language)
        audioLevel = 0.0
        consecutiveBargeInFrames = 0
        cancelBackgroundTasks()
        audioHardware.setUplinkCaptureEnabled(false)
        audioHardware.deactivateVoiceSession()
        // P1-4: Close underlying WebSocket & end any active Live Activity so nothing leaks on failure!
        let transportRef = transport
        let liveActivityRef = liveActivity
        let disconnectReason: LioCallLioEndReason = (reason == .insufficientBalance) ? .balanceExhausted : .error
        Task {
            await transportRef.disconnect(reason: disconnectReason)
            await liveActivityRef.end()
        }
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
        connectionState = .idle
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
        // P1-3: Never drop a fake 00:00 summary card when user simply closed the 0-balance or failed gate before connecting!
        if didConnect {
            let officialLinks: [LioCallLioOfficialCardLink] = activeCards.compactMap { card in
                switch card {
                case .officialKnowledge(let id, let title, _, _, let url):
                    return LioCallLioOfficialCardLink(id: id, title: title, url: url)
                case .attractionTicket(let id, let venue, _, _, let url):
                    return LioCallLioOfficialCardLink(id: id, title: venue, url: url)
                case .placeInfo(let id, _, let title, _, _, _, _, _, _, _, let url, _):
                    return url == nil ? nil : LioCallLioOfficialCardLink(id: id, title: title, url: url)
                case .showCard, .tripDraft, .safetyNotice:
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
        connectionState = .idle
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
            consecutiveBargeInFrames = 0
        }
        syncUplinkCaptureGate()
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
        syncUplinkCaptureGate()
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
            syncUplinkCaptureGate()
            return
        }
        let wasPressed = isHoldToTalkPressed
        if pressed {
            isHoldToTalkPressed = true
            acousticMonitor.resetSpeechActivity()
            if billingState == .halfRateStandby {
                billingState = .active
                showsStandbyBanner = false
                Task { await transport.sendControl(.resumeFromStandby) }
            }
            if avatarState == .speaking {
                interruptAssistantPlayback()
            }
            syncUplinkCaptureGate()
            avatarState = .listening
            audioLevel = 0.72
        } else {
            // P0-2: Drain remainder BEFORE closing hardware gate (which resets chunker), then enqueue both
            // remainder + audio.commit strictly in FIFO order onto the single serial uplink queue!
            let shouldCommit = wasPressed && connectionState.isConnected && hasConnectedMediaSession && !track.isZeroCostOnDevice
            let remainder = shouldCommit ? audioHardware.drainUplinkChunkRemainder() : nil
            isHoldToTalkPressed = false
            syncUplinkCaptureGate()
            audioLevel = 0.15
            if shouldCommit {
                if let remainder, !remainder.isEmpty {
                    uplinkChunksSentCount += 1
                    uplinkContinuation?.yield(.audioChunk(remainder))
                }
                uplinkContinuation?.yield(.commit)
            }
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
            syncUplinkCaptureGate()
            await transport.sendControl(.resumeFromStandby)
        } else if acoustic.enteredHalfRateStandby30s {
            showsStandbyBanner = true
            billingState = .halfRateStandby
            syncUplinkCaptureGate()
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
            let wasAlreadyConnected = hasConnectedMediaSession
            if !wasAlreadyConnected {
                // P0-1: Audio hardware / AVAudioEngine MUST start successfully before transitioning to `.connected`!
                let started = audioHardware.activateVoiceSessionResult(initialRoute: audioRoute)
                guard started else {
                    applyConnectionFailure(.networkFailed)
                    return
                }
                startSerialUplinkSender()
            }
            track = connectedTrack
            sessionID = sid
            isReconnecting = false
            connectionState = .connected
            hasConnectedMediaSession = true
            statusBannerMessage = nil
            if !isWaitingOnTool {
                billingState = acousticMonitor.inHalfRateStandby ? .halfRateStandby : .active
            }
            syncUplinkCaptureGate()
            if !wasAlreadyConnected {
                syncProximitySensorState()
                startLiveSecondTimerIfEnabled()
            }
        case .audioDelta(let pcm16Data, let sampleRate, let responseID):
            guard connectionState.isConnected, hasConnectedMediaSession, !track.isZeroCostOnDevice else { return }
            downlinkChunksReceivedCount += 1
            audioHardware.enqueueDownlinkPCM16(pcm16Data, sampleRate: sampleRate, responseID: responseID)
            avatarState = hasPendingTripDraft ? .awaitingConfirmation : .speaking
            audioLevel = 0.68
            return
        case .audioClear(let responseID):
            let clearSeconds = audioHardware.interruptDownlinkPlayback(responseID: responseID, suppressAnonymous: false)
            lastInterruptClearLatencyMs = clearSeconds * 1000.0
            if avatarState == .speaking {
                avatarState = hasPendingTripDraft ? .awaitingConfirmation : .listening
            }
            audioLevel = 0.15
            return
        case .safetyNotices(let notices):
            for notice in notices {
                let cleaned = notice.trimmingCharacters(in: .whitespacesAndNewlines)
                if !cleaned.isEmpty && !activeSafetyNotices.contains(cleaned) {
                    activeSafetyNotices.append(cleaned)
                }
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
                    syncUplinkCaptureGate()
                }
            } else {
                audioHardware.allowAnonymousDownlinkPlayback()
                avatarState = hasPendingTripDraft ? .awaitingConfirmation : .speaking
                // Zero double-speaking: AVSpeechSynthesizer is strictly restricted to Track 3 offline fallback.
                if isFinal && track.isZeroCostOnDevice {
                    audioHardware.speakOfflineTrack3Caption(
                        cleaned,
                        language: language,
                        isCloudTrackActive: !track.isZeroCostOnDevice
                    )
                }
            }
        case .avatarStateChanged(let next):
            if next == .speaking {
                audioHardware.allowAnonymousDownlinkPlayback()
            }
            avatarState = next
        case .toolCallStarted:
            isWaitingOnTool = true
            billingState = .pausedForToolOrReconnect
            avatarState = .thinking
        case .toolCallCompleted(let spokenSummary, let cards):
            isWaitingOnTool = false
            billingState = isReconnecting ? .pausedForToolOrReconnect : (acousticMonitor.inHalfRateStandby ? .halfRateStandby : .active)
            syncUplinkCaptureGate()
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
            syncUplinkCaptureGate()
        case .standbyResumed:
            showsStandbyBanner = false
            billingState = isBillingPausedForToolOrReconnect ? .pausedForToolOrReconnect : .active
            syncUplinkCaptureGate()
        case .networkQualityChanged(let isWeak):
            isWeakNetwork = isWeak
        case .reconnecting:
            isReconnecting = true
            connectionState = .reconnecting
            billingState = .pausedForToolOrReconnect
            syncUplinkCaptureGate()
        case .reconnected:
            isReconnecting = false
            connectionState = hasConnectedMediaSession ? .connected : .connecting
            if !isWaitingOnTool {
                billingState = acousticMonitor.inHalfRateStandby ? .halfRateStandby : .active
            }
            syncUplinkCaptureGate()
        case .balanceUpdated(let remainingSeconds):
            wallet.syncServerTotalRemainingSeconds(remainingSeconds)
            if wallet.isExhausted {
                billingState = .exhausted
                syncUplinkCaptureGate()
                _ = await endCall(reason: .balanceExhausted)
            }
        case .connectionFailed(let reason):
            applyConnectionFailure(reason)
            return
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
        stopSerialUplinkSender()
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
