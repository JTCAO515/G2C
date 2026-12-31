import Foundation
import Testing
@testable import CJLioUser

/// Comprehensive Build 115 Track C (`#2969`) Call Lio + Audio Guide Interrupt + StoreKit 2 Voice Pack unit tests.
/// Runs 100% deterministically on macOS host (`swift test`) with zero network calls and zero raw audio disk writes.
@Suite struct LioCallLioTests {
    private static let shellRoot = URL(fileURLWithPath: #filePath)
        .deletingLastPathComponent()
        .deletingLastPathComponent()
        .deletingLastPathComponent()
    private static let iosRoot = shellRoot
        .deletingLastPathComponent()
        .deletingLastPathComponent()
    private static let callLioSourcesDir = shellRoot
        .appendingPathComponent("Sources/CJLioUser/CallLio")

    // MARK: - Deterministic Test Doubles

    private actor MockCallLioTransport: LioCallLioTransportClient {
        var ticketToReturn: LioCallLioSessionTicket
        var lastTicketRequest: LioCallLioTicketRequest?
        var sentControls: [LioCallLioControlSignal] = []
        var disconnectReasons: [LioCallLioEndReason] = []
        private var continuation: AsyncStream<LioCallLioTransportEvent>.Continuation?

        init(ticket: LioCallLioSessionTicket) {
            self.ticketToReturn = ticket
        }

        func requestTicket(_ request: LioCallLioTicketRequest) async throws -> LioCallLioSessionTicket {
            lastTicketRequest = request
            return ticketToReturn
        }

        func connect(ticket: LioCallLioSessionTicket) async throws -> AsyncStream<LioCallLioTransportEvent> {
            AsyncStream { cont in
                self.continuation = cont
                cont.yield(.connected(track: ticket.track, sessionID: ticket.sessionID))
            }
        }

        func emit(_ event: LioCallLioTransportEvent) {
            continuation?.yield(event)
        }

        func sendControl(_ signal: LioCallLioControlSignal) async {
            sentControls.append(signal)
        }

        func disconnect(reason: LioCallLioEndReason) async {
            disconnectReasons.append(reason)
            continuation?.finish()
            continuation = nil
        }

        func recordedControls() -> [LioCallLioControlSignal] { sentControls }
        func recordedRequest() -> LioCallLioTicketRequest? { lastTicketRequest }
        func recordedDisconnects() -> [LioCallLioEndReason] { disconnectReasons }
    }

    private actor MockCallLioLiveActivityRuntime: LioCallLioLiveActivityRuntime {
        var started: [LioCallLioLiveActivitySnapshot] = []
        var updated: [LioCallLioLiveActivitySnapshot] = []
        var endCount: Int = 0

        func start(snapshot: LioCallLioLiveActivitySnapshot) async -> Bool {
            started.append(snapshot)
            return true
        }

        func update(snapshot: LioCallLioLiveActivitySnapshot) async {
            updated.append(snapshot)
        }

        func end() async {
            endCount += 1
        }

        func counts() -> (starts: Int, updates: Int, ends: Int) {
            (started.count, updated.count, endCount)
        }
    }

    @MainActor
    private final class MockSpeechDriver: LioAudioGuideSpeechDriver {
        var onDidFinishSpeaking: (@MainActor () -> Void)?
        var onDidCancelSpeaking: (@MainActor () -> Void)?
        var onDidPauseSpeaking: (@MainActor () -> Void)?
        var onDidResumeSpeaking: (@MainActor () -> Void)?
        var speakCount = 0
        var pauseCount = 0
        var resumeCount = 0
        var stopCount = 0

        func speak(text: String, voiceIdentifier: String, rate: LioAudioGuidePlaybackRate) {
            speakCount += 1
        }
        func pause() { pauseCount += 1 }
        func resume() { resumeCount += 1 }
        func stop() { stopCount += 1 }
    }

    private actor FakeVoicePackStoreKitClient: LioStoreKitClient {
        var products: [LioStoreKitProductInfo] = []
        var outcomes: [String: LioStoreKitPurchaseOutcome] = [:]
        var finishedIDs: [String] = []
        private var updateCont: AsyncStream<LioStoreKitTransactionRecord>.Continuation?

        func configure(products: [LioStoreKitProductInfo], outcomes: [String: LioStoreKitPurchaseOutcome]) {
            self.products = products
            self.outcomes = outcomes
        }

        func fetchProducts(ids: [String]) async throws -> [LioStoreKitProductInfo] {
            let set = Set(ids)
            return products.filter { set.contains($0.productID) }
        }

        func purchase(productID: String) async throws -> LioStoreKitPurchaseOutcome {
            outcomes[productID] ?? .productUnavailable
        }

        func currentEntitlements() async -> [LioStoreKitTransactionRecord] { [] }

        nonisolated func observeTransactionUpdates() -> AsyncStream<LioStoreKitTransactionRecord> {
            AsyncStream { cont in
                Task { await self.setUpdateCont(cont) }
            }
        }

        private func setUpdateCont(_ cont: AsyncStream<LioStoreKitTransactionRecord>.Continuation) {
            updateCont = cont
        }

        func emitUpdate(_ record: LioStoreKitTransactionRecord) {
            updateCont?.yield(record)
        }

        func finishTransaction(id: String) async {
            finishedIDs.append(id)
        }

        func restorePurchases() async throws {}
        func recordedFinished() -> [String] { finishedIDs }
    }

    private actor FakeSyncHTTPTransport: LioTripPassEntitlementSyncTransport {
        var statusCode: Int = 200
        var lastRequest: URLRequest?

        func setStatusCode(_ code: Int) { statusCode = code }

        func send(_ request: URLRequest) async throws -> (Data, HTTPURLResponse) {
            lastRequest = request
            let response = HTTPURLResponse(
                url: request.url ?? URL(string: "https://api.go2china.space")!,
                statusCode: statusCode,
                httpVersion: "HTTP/1.1",
                headerFields: nil
            )!
            return (Data("{}".utf8), response)
        }

        func recordedRequest() -> URLRequest? { lastRequest }
    }

    // MARK: - 1. Feature Flags, 8-Lang Copy, Compliance Redlines (Apple 2.5.4/3.1.1/5.1.1/ADR-0018/0020)

    @Test func featureGateReusesExistingDefaultOffVoiceLensFlagsFailClosed() {
        #expect(!LioCallLioFeature.isEnabled(infoValue: nil, realtimeSubFlagValue: nil, envValue: nil, launchArguments: []))
        #expect(!LioCallLioFeature.isEnabled(infoValue: "NO", realtimeSubFlagValue: "YES", envValue: nil, launchArguments: []))
        #expect(!LioCallLioFeature.isEnabled(infoValue: "YES", realtimeSubFlagValue: "NO", envValue: nil, launchArguments: []))
        #expect(LioCallLioFeature.isEnabled(infoValue: "YES", realtimeSubFlagValue: "YES", envValue: nil, launchArguments: []))
        #expect(LioCallLioFeature.isEnabled(infoValue: nil, realtimeSubFlagValue: nil, envValue: "1", launchArguments: []))
    }

    @Test func fullEightLanguageParityAndZeroComplianceViolationsAcrossCallLioSources() throws {
        // 1. All static copy entries cover all 8 languages with zero empty or forbidden strings.
        #expect(LioCallLioCopy.allStaticCopyEntries.count >= 45)
        for entry in LioCallLioCopy.allStaticCopyEntries {
            for lang in LioLanguage.allCases {
                let value = entry.text(lang).trimmingCharacters(in: .whitespacesAndNewlines)
                #expect(!value.isEmpty, "Empty copy for \(lang.wireCode)")
                #expect(!LioCallLioCompliance.containsForbiddenCopy(value), "Forbidden copy in \(lang.wireCode): \(value)")
            }
        }

        // 2. All 4 lio-bust-v2 avatar states resolve bundled LioMotion still assets.
        for state in LioCallLioAvatarState.allCases {
            #expect(state.bustStillURL != nil, "Missing bust still for \(state.rawValue)")
            for lang in LioLanguage.allCases {
                #expect(!state.label(lang).isEmpty)
            }
        }

        // 3. Static scan over CallLio/*.swift: zero forbidden telephony frameworks, zero binary `.text()`,
        //    zero offscreen `.compositingGroup()`, zero disk audio writes, zero Anthropic/VPN/Unlimited copy.
        let files = try FileManager.default.contentsOfDirectory(at: Self.callLioSourcesDir, includingPropertiesForKeys: nil)
            .filter { $0.pathExtension == "swift" }
        #expect(files.count == 7)

        let forbiddenTelephony = [
            "Call" + "Kit",
            "Push" + "Kit",
            "CX" + "Provider",
            "PKPush" + "Registry",
        ]
        let forbiddenVendors = [
            "Anthro" + "pic",
            "Cla" + "ude",
        ]
        let binaryRegex = try NSRegularExpression(pattern: #"\b(?:language|lang|l)\.text\s*\("#)

        for file in files {
            let src = try String(contentsOf: file, encoding: .utf8)
            for token in forbiddenTelephony {
                #expect(!src.contains(token), "Forbidden telephony token \(token) in \(file.lastPathComponent)")
            }
            for vendor in forbiddenVendors {
                #expect(!src.localizedCaseInsensitiveContains(vendor), "Forbidden vendor in \(file.lastPathComponent)")
            }
            #expect(binaryRegex.matches(in: src, range: NSRange(src.startIndex..., in: src)).isEmpty, "Binary .text() in \(file.lastPathComponent)")
            #expect(!src.contains(".compositingGroup()"), "Forbidden offscreen FBO in \(file.lastPathComponent)")
            #expect(!src.contains("AVAudioFile"), "Forbidden raw audio file persistence in \(file.lastPathComponent)")
            #expect(!src.contains(".write(to:"), "Forbidden disk write in \(file.lastPathComponent)")
            #expect(!src.contains("DateFormatter()"), "Inline DateFormatter in \(file.lastPathComponent)")
        }

        // 4. Safe official URL gate rejects HTTP, userinfo, and OTA resellers.
        #expect(LioCallLioCompliance.isSafeOfficialURL(URL(string: "https://ticket.dpm.org.cn/")))
        #expect(!LioCallLioCompliance.isSafeOfficialURL(URL(string: "http://ticket.dpm.org.cn/")))
        #expect(!LioCallLioCompliance.isSafeOfficialURL(URL(string: "https://user:pass@ticket.dpm.org.cn/")))
        #expect(!LioCallLioCompliance.isSafeOfficialURL(URL(string: "https://www.klook.com/activity/123")))
    }

    // MARK: - 2. Three-Stage Morphing, 4-State Bust, Max 2-Line Captions & Explicit Trip Draft Confirmation

    @Test @MainActor func threeStageMorphingCaptionsAndExplicitTripDraftGuard() async throws {
        let ticket = LioCallLioSessionTicket(
            sessionID: "sess-b115-001",
            track: .qwenAudio4Live,
            providerRegion: "dashscope_sg",
            wsURL: URL(string: "wss://api.go2china.space/api-ws/v1/live"),
            ephemeralToken: "ephemeral-secret-token",
            remainingSeconds: 3520 // 58:40
        )
        #expect(ticket.isCompliantAndSafe)

        let transport = MockCallLioTransport(ticket: ticket)
        let hardware = LioCallLioNoopAudioHardwareController()
        let liveRuntime = MockCallLioLiveActivityRuntime()
        let liveController = LioCallLioLiveActivityController(runtime: liveRuntime, isFeatureEnabled: { true })

        var confirmedCallback: (String, [String])?
        var emittedSummaries: [LioCallLioSummaryRecord] = []

        let engine = LioCallLioEngine(
            initialWallet: LioCallLioWalletSnapshot(freeSeconds: 300, passSeconds: 3220),
            transport: transport,
            audioHardware: hardware,
            liveActivity: liveController,
            enableLiveTimer: false
        )
        engine.onTripDraftConfirmed = { draftID, changes in
            confirmedCallback = (draftID, changes)
        }
        engine.onCallEnded = { summary in
            emittedSummaries.append(summary)
        }

        // Enter Stage 1 (Fullscreen half-body bust stage)
        await engine.startCall(language: .english)
        #expect(engine.stage == .fullStage)
        #expect(engine.avatarState == .listening)
        #expect(engine.formattedRemainingMinutes == "58:40")
        #expect(hardware.isSessionActive)

        // Feed 4 captions -> Stage 1 visible caption window strictly caps at 2 lines; full 4 kept for summary card.
        for idx in 1...4 {
            await engine.handleTransportEvent(.caption(speakerIsUser: idx % 2 == 1, text: "Line \(idx)", isFinal: true))
        }
        #expect(engine.visibleTwoLineCaptions.count == 2)
        #expect(engine.visibleTwoLineCaptions.map(\.text) == ["Line 3", "Line 4"])
        #expect(engine.transcriptLines.count == 4)

        // Tool start -> thinking + billing paused!
        await engine.handleTransportEvent(.toolCallStarted(tool: .proposeTripDraft))
        #expect(engine.avatarState == .thinking)
        #expect(engine.isBillingPausedForToolOrReconnect)
        let beforeToolWaitSeconds = engine.wallet.totalRemainingSeconds
        await engine.advanceSecond(isSpeechDetected: false)
        #expect(engine.wallet.totalRemainingSeconds == beforeToolWaitSeconds)

        // Tool returns Official Ticket card + ShowCard + Pending Trip Draft -> auto-morphs to Stage 2 Drawer!
        let officialCard = LioCallLioVisualCard.attractionTicket(
            id: "card-dpm",
            venueName: "Palace Museum",
            releaseWindow: "Releases 7 days ahead at 20:00 Beijing Time",
            officialOnlyNote: "Official-only real-name booking · 0% commission",
            officialURL: URL(string: "https://ticket.dpm.org.cn/")
        )
        let showCard = LioCallLioVisualCard.showCard(
            id: "card-allergy",
            category: .allergy,
            chineseMain: "我对花生严重过敏，请不要放花生或花生油。",
            pinyinOrDetail: "Wǒ duì huāshēng yánzhòng guòmǐn",
            localizedMeaning: "Severe peanut allergy — no peanuts or peanut oil.",
            cautionNote: "Confirm directly with staff."
        )
        let draftCard = LioCallLioVisualCard.tripDraft(
            id: "card-draft-1",
            draftID: "draft_day2_pm",
            summary: "Move Temple of Heaven to Day 2 afternoon",
            changes: ["Day 2 14:30: Temple of Heaven East Gate"],
            status: .pendingConfirmation
        )
        await engine.handleTransportEvent(.toolCallCompleted(
            spokenSummary: "I drafted the afternoon swap — tap Confirm to apply it.",
            cards: [officialCard, showCard, draftCard]
        ))
        #expect(engine.stage == .cardDrawer)
        #expect(engine.avatarState == .awaitingConfirmation)
        // Anti-mishear guard: pending draft is NOT applied until explicit tap!
        #expect(engine.confirmedTripChanges.isEmpty)

        // Mandarin TTS on ShowCard
        engine.speakShowCardMandarin("我对花生严重过敏，请不要放花生或花生油。")
        #expect(hardware.spokenMandarinPhrases.count == 1)

        // Explicit confirmation commits change & sends control signal
        #expect(engine.confirmTripDraft(cardID: "card-draft-1"))
        #expect(engine.confirmedTripChanges == ["Day 2 14:30: Temple of Heaven East Gate"])
        #expect(confirmedCallback?.0 == "draft_day2_pm")
        #expect(!engine.hasPendingTripDraft)
        // Re-confirming an already confirmed draft is an idempotent no-op
        #expect(!engine.confirmTripDraft(cardID: "card-draft-1"))

        // Swipe down to Stage 1, minimize to Stage 3 capsule, expand back to Stage 2
        engine.dismissCardDrawerToStage1()
        #expect(engine.stage == .fullStage)
        engine.minimizeToCapsule()
        #expect(engine.stage == .floatingCapsule)
        engine.expandFromCapsule()
        #expect(engine.stage == .cardDrawer)

        // Hang up -> strictly 1 collapsible Call Summary Card emitted, 0 raw audio stored, Live Activity ended!
        let summary = try #require(await engine.endCall(reason: .userHangup))
        #expect(engine.stage == .ended)
        #expect(!hardware.isSessionActive)
        #expect(emittedSummaries.count == 1)
        #expect(engine.recentSummaries.count == 1)
        #expect(summary.rawAudioStored == false)
        #expect(summary.confirmedChanges == ["Day 2 14:30: Temple of Heaven East Gate"])
        #expect(summary.linkedOfficialCards.count == 1)
        #expect(summary.transcriptLines.count == 5)
        let laCounts = await liveRuntime.counts()
        #expect(laCounts.starts == 1)
        #expect(laCounts.ends == 1)
    }

    // MARK: - 3. Audio Routing, Proximity Near-Ear Auto-Earpiece, >70dB 3s Noise & 30s/60s Anti-Burn

    @Test @MainActor func proximityEarpieceNoise70dB3sAnd30s60sAntiBurnGuardrails() async throws {
        let ticket = LioCallLioSessionTicket(
            sessionID: "sess-antiburn",
            track: .qwenAudio4Live,
            providerRegion: "dashscope_cn",
            wsURL: URL(string: "wss://api.go2china.space/api-ws/v1/live"),
            ephemeralToken: "tok",
            remainingSeconds: 600
        )
        let transport = MockCallLioTransport(ticket: ticket)
        let hardware = LioCallLioNoopAudioHardwareController()
        let engine = LioCallLioEngine(
            initialWallet: LioCallLioWalletSnapshot(freeSeconds: 300, passSeconds: 300),
            transport: transport,
            audioHardware: hardware,
            liveActivity: LioCallLioLiveActivityController(runtime: MockCallLioLiveActivityRuntime(), isFeatureEnabled: { false }),
            enableLiveTimer: false
        )

        await engine.startCall(language: .chinese)
        #expect(engine.audioRoute == .speaker)

        // Proximity near ear automatically switches to earpiece; moving away restores speaker!
        hardware.simulateProximityChange(nearEar: true)
        #expect(engine.isNearEar)
        #expect(engine.audioRoute == .earpiece)
        #expect(hardware.currentRoute == .earpiece)

        hardware.simulateProximityChange(nearEar: false)
        #expect(!engine.isNearEar)
        #expect(engine.audioRoute == .speaker)
        #expect(hardware.currentRoute == .speaker)

        // Manual route cycle: speaker -> earpiece -> bluetooth -> speaker
        engine.cycleAudioRoute()
        #expect(engine.audioRoute == .earpiece)
        engine.cycleAudioRoute()
        #expect(engine.audioRoute == .bluetooth)
        engine.cycleAudioRoute()
        #expect(engine.audioRoute == .speaker)

        // Street noise > 70 dB for 2s does NOT trigger banner; 3rd consecutive second triggers Hold-to-Talk banner!
        await engine.advanceSecond(isSpeechDetected: true, ambientDBSPL: 74.0)
        await engine.advanceSecond(isSpeechDetected: true, ambientDBSPL: 76.0)
        #expect(!engine.showsHighNoiseBanner)
        await engine.advanceSecond(isSpeechDetected: true, ambientDBSPL: 78.0)
        #expect(engine.showsHighNoiseBanner)

        // Accepting banner switches to Hold-to-Talk and clears banner; switching back restores hands-free
        engine.acceptHighNoiseHoldToTalkSuggestion()
        #expect(engine.pickupMode == .holdToTalk)
        #expect(!engine.showsHighNoiseBanner)
        engine.setPickupMode(.handsFreeDuplex)

        // Network reconnect pauses billing & silence timer!
        let beforeReconnect = engine.wallet.totalRemainingSeconds
        await engine.handleTransportEvent(.reconnecting)
        for _ in 0..<5 {
            await engine.advanceSecond(isSpeechDetected: false, ambientDBSPL: 40.0)
        }
        #expect(engine.wallet.totalRemainingSeconds == beforeReconnect)
        await engine.handleTransportEvent(.reconnected)

        // 30 consecutive seconds of silence -> enters half-rate standby (0.5x billing!)
        for _ in 0..<29 {
            await engine.advanceSecond(isSpeechDetected: false, ambientDBSPL: 40.0)
        }
        #expect(engine.billingState == .active)
        #expect(!engine.showsStandbyBanner)

        await engine.advanceSecond(isSpeechDetected: false, ambientDBSPL: 40.0) // 30th silent second
        #expect(engine.billingState == .halfRateStandby)
        #expect(engine.showsStandbyBanner)

        // 10 seconds in half-rate standby deducts ONLY 5 full seconds (10 half-seconds)!
        let halfSecsAtStandbyEntry = engine.wallet.totalHalfSecondsRemaining
        for _ in 0..<10 {
            await engine.advanceSecond(isSpeechDetected: false, ambientDBSPL: 40.0)
        }
        #expect(engine.wallet.totalHalfSecondsRemaining == halfSecsAtStandbyEntry - 10)
        #expect(engine.stage == .fullStage)

        // Reaching 60 consecutive seconds of silence -> automatic hangup to prevent pocket minute burn!
        for _ in 0..<20 {
            await engine.advanceSecond(isSpeechDetected: false, ambientDBSPL: 40.0)
        }
        #expect(engine.stage == .ended)
        #expect(engine.recentSummaries.last?.endReason == .silence60sAutoHangup)
    }

    // MARK: - 4. Wallet Priority Deduction (Free -> Pass -> Top-Up) & Permanently Free SOS at 00:00

    @Test @MainActor func walletPriorityDeductionAndZeroBalanceNeverBlocksSOS() async {
        var wallet = LioCallLioWalletSnapshot(freeSeconds: 2, passSeconds: 2, topupSeconds: 2)
        #expect(wallet.totalRemainingSeconds == 6)
        #expect(wallet.formattedRemainingClock == "00:06")

        // Deduct 3 full seconds (6 half-seconds): exhausts free (2s) + takes 1s from pass, topup untouched!
        wallet.deduct(halfSeconds: 6)
        #expect(wallet.freeSecondsRemaining == 0)
        #expect(wallet.passSecondsRemaining == 1)
        #expect(wallet.topupSecondsRemaining == 2)

        // Deduct 2 more full seconds (4 half-seconds): exhausts pass + takes 1s from topup!
        wallet.deduct(halfSeconds: 4)
        #expect(wallet.passSecondsRemaining == 0)
        #expect(wallet.topupSecondsRemaining == 1)

        // Zero-balance Call Lio engine STILL keeps SOS 100% open & clickable!
        var sosTriggeredCount = 0
        let exhaustedEngine = LioCallLioEngine(
            initialWallet: LioCallLioWalletSnapshot(freeSeconds: 0, passSeconds: 0, topupSeconds: 0),
            audioHardware: LioCallLioNoopAudioHardwareController(),
            enableLiveTimer: false
        )
        exhaustedEngine.onOpenSOS = { sosTriggeredCount += 1 }
        await exhaustedEngine.startCall(language: .english)
        #expect(exhaustedEngine.billingState == .exhausted)
        #expect(exhaustedEngine.isSOSAvailable)
        exhaustedEngine.openPermanentlyFreeSOS()
        #expect(sosTriggeredCount == 1)

        // Top-up credits restore active status immediately
        exhaustedEngine.applyTopUpVoicePack(seconds: 1800)
        #expect(exhaustedEngine.wallet.totalRemainingSeconds == 1800)
        #expect(exhaustedEngine.formattedRemainingMinutes == "30:00")
        #expect(exhaustedEngine.billingState == .active)
    }

    // MARK: - 5. 15-City GPS Audio Guide "Ask Lio" Pause -> Context Inject -> Hangup Auto-Resume

    @Test @MainActor func audioGuideAskLioInterruptsPausesInjectsContextAndAutoResumesOnHangup() async throws {
        let speech = MockSpeechDriver()
        let guideEngine = LioAudioGuideEngine(
            loadDeepToursSynchronously: false,
            speechDriver: speech
        )
        #expect(guideEngine.playCurrent(language: .english))
        #expect(guideEngine.playbackState == .playing)

        // Tap "Ask Lio": pauses pre-recorded narration and captures exact tour_id / waypoint_id / place_id!
        let ctx = guideEngine.prepareCallLioInterrupt(language: .english)
        #expect(guideEngine.playbackState == .paused)
        #expect(guideEngine.suspendedPlaybackForCallLio)
        #expect(ctx.tourID == guideEngine.activePack.id)
        #expect(ctx.waypointID == guideEngine.activeStop.id)
        #expect(ctx.placeID == guideEngine.activeStop.placeID)
        #expect(ctx.wasPlayingBeforeCall)

        let ticket = LioCallLioSessionTicket(
            sessionID: "sess-guide",
            track: .qwenAudio4Live,
            providerRegion: "dashscope_sg",
            wsURL: URL(string: "wss://api.go2china.space/api-ws/v1/live"),
            ephemeralToken: "guide-tok",
            remainingSeconds: 600
        )
        let transport = MockCallLioTransport(ticket: ticket)
        let callEngine = LioCallLioEngine(
            initialWallet: LioCallLioWalletSnapshot(freeSeconds: 300),
            transport: transport,
            audioHardware: LioCallLioNoopAudioHardwareController(),
            enableLiveTimer: false
        )

        await callEngine.startCall(
            language: .english,
            audioGuideContext: ctx,
            onResumeAudioGuide: {
                _ = guideEngine.resumeAfterCallLioIfNeeded()
            }
        )

        // Verify ticket JSON carries tour_id, waypoint_id, and place_id!
        let recordedReq = try #require(await transport.recordedRequest())
        let reqJSON = recordedReq.jsonBody()
        let guideDict = try #require(reqJSON["audio_guide"] as? [String: String])
        #expect(guideDict["tour_id"] == ctx.tourID)
        #expect(guideDict["waypoint_id"] == ctx.waypointID)
        #expect(guideDict["place_id"] == ctx.placeID)

        // Hang up Call Lio -> pre-recorded Audio Guide automatically resumes!
        let summary = try #require(await callEngine.endCall(reason: .userHangup))
        #expect(summary.audioGuideContext?.tourID == ctx.tourID)
        #expect(guideEngine.playbackState == .playing)
        #expect(!guideEngine.suspendedPlaybackForCallLio)
        #expect(speech.resumeCount == 1)

        // When Audio Guide was idle before Ask Lio, hanging up must NOT auto-start playback.
        guideEngine.stop()
        let idleCtx = guideEngine.prepareCallLioInterrupt(language: .english)
        #expect(!idleCtx.wasPlayingBeforeCall)
        await callEngine.startCall(
            language: .english,
            audioGuideContext: idleCtx,
            onResumeAudioGuide: { _ = guideEngine.resumeAfterCallLioIfNeeded() }
        )
        _ = await callEngine.endCall(reason: .userHangup)
        #expect(guideEngine.playbackState == .idle)
    }

    // MARK: - 6. StoreKit 2 Consumable Voice Packs (30m $4.99 & 120m $14.99), 8-Lang .storekit & Backend Sync

    @Test func storeKitConfigurationHasTwoConsumableVoicePacksAndFull8LangLocalizations() throws {
        let configURL = Self.iosRoot.appendingPathComponent("App/Go2ChinaTripPasses.storekit")
        let rawText = try String(contentsOf: configURL, encoding: .utf8)
        #expect(!LioCallLioCompliance.containsForbiddenCopy(rawText))

        let root = try #require(try JSONSerialization.jsonObject(with: Data(rawText.utf8)) as? [String: Any])
        let products = try #require(root["products"] as? [[String: Any]])
        #expect(products.count == 2)

        let expectedLocales: Set<String> = ["en_US", "zh_CN", "fr_FR", "ja", "ru", "es_ES", "ko", "de_DE"]
        var pricesByID: [String: String] = [:]

        for item in products {
            let pid = try #require(item["productID"] as? String)
            let price = try #require(item["displayPrice"] as? String)
            let type = try #require(item["type"] as? String)
            #expect(type == "Consumable")
            pricesByID[pid] = price

            let locs = try #require(item["localizations"] as? [[String: Any]])
            let locSet = Set(locs.compactMap { $0["locale"] as? String })
            #expect(locSet == expectedLocales, "Missing 8-lang locales for \(pid)")
            for loc in locs {
                let name = try #require(loc["displayName"] as? String)
                let desc = try #require(loc["description"] as? String)
                #expect(!name.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty)
                #expect(!desc.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty)
                #expect(!LioCallLioCompliance.containsForbiddenCopy(name))
                #expect(!LioCallLioCompliance.containsForbiddenCopy(desc))
            }
        }

        #expect(pricesByID["g2c.voice.pack.30m"] == "4.99")
        #expect(pricesByID["g2c.voice.pack.120m"] == "14.99")

        // Verify 8-language Swift catalog helpers for both voice packs.
        #expect(LioSubscriptionPlans.voicePacks.count == 2)
        for pack in LioSubscriptionPlans.voicePacks {
            for lang in LioLanguage.allCases {
                #expect(!pack.localizedName(lang).isEmpty)
                #expect(!pack.localizedSubtitle(lang).isEmpty)
                #expect(!pack.validityLabel(lang).isEmpty)
            }
        }
    }

    @Test @MainActor func storeKit2ConsumableVoicePackSyncDelayedFinishAndBackendHandlerRouting() async throws {
        let now = Date(timeIntervalSince1970: 1_800_000_000)
        let pack30 = try #require(LioSubscriptionPlans.voicePack(forAppleProductID: "g2c.voice.pack.30m"))
        let pack120 = try #require(LioSubscriptionPlans.voicePack(forAppleProductID: "g2c.voice.pack.120m"))

        let client = FakeVoicePackStoreKitClient()
        let catalog = LioSubscriptionPlans.voicePacks.map {
            LioStoreKitProductInfo(
                productID: $0.appleProductID,
                displayName: $0.localizedName(.english),
                displayPrice: $0.priceText,
                descriptionText: $0.localizedSubtitle(.english)
            )
        }
        let tx30 = LioStoreKitTransactionRecord(
            transactionID: "3000000111",
            productID: pack30.appleProductID,
            purchaseDate: now,
            isVerified: true,
            jwsRepresentation: "eyJhbGciOiJFUzI1NiJ9.payload30.sig"
        )
        let tx120 = LioStoreKitTransactionRecord(
            transactionID: "3000000222",
            productID: pack120.appleProductID,
            purchaseDate: now,
            isVerified: true,
            jwsRepresentation: "eyJhbGciOiJFUzI1NiJ9.payload120.sig"
        )
        await client.configure(
            products: catalog,
            outcomes: [
                pack30.appleProductID: .verified(tx30),
                pack120.appleProductID: .verified(tx120),
            ]
        )

        let httpTransport = FakeSyncHTTPTransport()
        let syncHandler = LioTripPassStore.makeBackendEntitlementSyncHandler(
            endpoint: URL(string: "https://api.go2china.space")!,
            bearer: { "signed-bearer-token" },
            transport: httpTransport
        )
        let store = LioTripPassStore(
            client: client,
            clock: { now },
            entitlementSyncHandler: syncHandler
        )
        store.startObservingTransactions()
        await store.loadCatalogAndEntitlements()
        #expect(store.canPurchaseFromStoreKit)
        #expect(store.displayPrice(for: pack30) == "$4.99")
        #expect(store.displayPrice(for: pack120) == "$14.99")

        // 1. Purchase 30m pack -> posts JWS to `/v1/commerce/voice-wallet/apple-iap/sync`, credits +1800s, finishes tx.
        await store.purchaseVoicePack(pack30)
        #expect(store.creditedVoiceSecondsFromPacks == 1800)
        #expect(store.notice == .voicePackCredited(packID: pack30.id, minutes: 30, synced: true))
        #expect(await client.recordedFinished() == ["3000000111"])

        let req30 = try #require(await httpTransport.recordedRequest())
        #expect(req30.url?.path == "/v1/commerce/voice-wallet/apple-iap/sync")
        #expect(req30.value(forHTTPHeaderField: "Authorization") == "Bearer signed-bearer-token")
        #expect(req30.value(forHTTPHeaderField: "Cache-Control") == "no-store")
        for lang in LioLanguage.allCases {
            #expect(store.noticeMessage(lang) != nil)
        }

        // 2. Backend HTTP 500 during 120m purchase -> MUST NOT finish StoreKit tx & sets .voicePackSyncPending!
        await httpTransport.setStatusCode(500)
        await store.purchaseVoicePack(pack120)
        #expect(store.creditedVoiceSecondsFromPacks == 1800)
        #expect(store.notice == .voicePackSyncPending(packID: pack120.id, minutes: 120))
        #expect(await client.recordedFinished() == ["3000000111"])

        // 3. Recovery via Transaction.updates once backend returns 200 -> credits +7200s & finishes tx120!
        await httpTransport.setStatusCode(200)
        await client.emitUpdate(tx120)
        try await Task.sleep(for: .milliseconds(40))
        #expect(store.creditedVoiceSecondsFromPacks == 9000)
        #expect(await client.recordedFinished() == ["3000000111", "3000000222"])

        // 4. Duplicate replay of tx120 is strictly idempotent (never double-credits).
        await client.emitUpdate(tx120)
        try await Task.sleep(for: .milliseconds(40))
        #expect(store.creditedVoiceSecondsFromPacks == 9000)

        // 5. Trip Pass sync routes to `/v1/commerce/trip-pass/apple-iap/sync`, and missing JWS fails closed!
        let tripPassTx = LioStoreKitTransactionRecord(
            transactionID: "4000000111",
            productID: "space.go2china.app.pass.explorer14d",
            purchaseDate: now,
            isVerified: true,
            jwsRepresentation: "eyJhbGciOiJFUzI1NiJ9.trip.sig"
        )
        #expect(await syncHandler(tripPassTx) == true)
        let tripReq = try #require(await httpTransport.recordedRequest())
        #expect(tripReq.url?.path == "/v1/commerce/trip-pass/apple-iap/sync")

        let noJwsTx = LioStoreKitTransactionRecord(
            transactionID: "4000000222",
            productID: pack30.appleProductID,
            purchaseDate: now,
            isVerified: true,
            jwsRepresentation: nil
        )
        #expect(await syncHandler(noJwsTx) == false)

        store.stopObservingTransactions()
    }

    // MARK: - 7. Transport Security, Tool Allowlist & Zero-PII Live Activity Snapshot

    @Test func transportSecurityToolAllowlistAndLiveActivityZeroPIIGuard() {
        // Query-string credentials MUST fail closed!
        let leakyTicket = LioCallLioSessionTicket(
            sessionID: "bad",
            track: .qwenAudio4Live,
            providerRegion: "dashscope_sg",
            wsURL: URL(string: "wss://api.go2china.space/api-ws/v1/live?ticket=leak"),
            ephemeralToken: "tok",
            remainingSeconds: 100
        )
        #expect(!leakyTicket.isCompliantAndSafe)

        // Unlisted provider MUST fail closed!
        let rogueProviderTicket = LioCallLioSessionTicket(
            sessionID: "bad2",
            track: .qwenAudio4Live,
            providerRegion: "unlisted_vendor",
            wsURL: URL(string: "wss://api.go2china.space/api-ws/v1/live"),
            ephemeralToken: "tok",
            remainingSeconds: 100
        )
        #expect(!rogueProviderTicket.isCompliantAndSafe)

        // Harness v4 allowlisted tools vs blocked direct write tools
        #expect(LioCallLioAllowedTool.allCases.count == 5)
        #expect(LioCallLioAllowedTool.validated("search_kb_4676") == .searchKB4676)
        #expect(LioCallLioAllowedTool.validated("propose_trip_draft") == .proposeTripDraft)
        #expect(LioCallLioAllowedTool.validated("mutate_trip_direct") == nil)

        // Zero-PII Live Activity snapshot passes privacy guard across all 8 languages
        for lang in LioLanguage.allCases {
            let snap = LioCallLioLiveActivitySnapshot(
                avatarState: .speaking,
                elapsedSeconds: 95,
                remainingSeconds: 3425,
                isMuted: false,
                isHalfRateStandby: false,
                track: .qwenAudio4Live,
                language: lang
            )
            #expect(snap.passesZeroPIIGuard)
            #expect(snap.formattedElapsed == "01:35")
            #expect(snap.formattedRemaining == "57:05")
        }
    }
}
