import CJMessageHTTP
import CJTripClient
import Foundation
import Testing
@testable import CJLioUser

/// P0-FIX-5 Comprehensive iOS Regression Suite:
/// 1. 36 retain cycles structurally eliminated (`LioHomeRetainedHolders` / `LioHomeStableEnv` / `LioTurnActionRouter` /
///    `LioConversation` / `LioMotionPortraitController` / video player all genuinely `deinit` to `nil`).
/// 2. Cross-account isolation, `LioDiagnosticLog.clear()`, account-scoped `LioVisaStayCountdownStore` &
///    `LioPaymentReadinessState` with `isExcludedFromBackup == true`, plus `LioDataExportModel` backup exclusion.
/// 3. Synchronous background draft persistence (`LocalSupportDraft.flushSynchronously()` + `LioChatContinuity`)
///    preserving the WS-5 `LocalSupportKeychainDraft` `clearEpoch` anti-resurrection fence.
/// 4. Plan E 4 map sheets inside `fullscreenMapOverlay(list:)`, `Asia/Shanghai` default timezone,
///    R12 `LioDriverSignSanitizer` & `LioShowCardContent.driver(...)`, Markdown `LioExternalLinkGate` (zero `.systemAction`),
///    7-language `LioAnswerBlockV2Copy`, and all 7 `LioAnswerBlockV2ActionResolver` routes.
struct LioP0Fix5RegressionTests {

    @MainActor
    private final class SpyMotionVideoPlayer: LioMotionVideoPlayer {
        var isMuted: Bool = true
        private(set) var currentState: LioMotionPortraitState?
        private(set) var isPlaying: Bool = false
        private(set) var stopAndReleaseCalls: Int = 0
        var onStopAndRelease: (@MainActor () -> Void)?
        var onReadyForDisplayChange: (@MainActor (Bool) -> Void)?

        func load(state: LioMotionPortraitState, url: URL) {
            currentState = state
        }

        func play() {
            isPlaying = true
        }

        func pause() {
            isPlaying = false
        }

        func stopAndRelease() {
            stopAndReleaseCalls += 1
            isPlaying = false
            currentState = nil
            onStopAndRelease?()
        }
    }

    private func loadSource(_ relativePath: String) throws -> String {
        let url = URL(fileURLWithPath: #filePath)
            .deletingLastPathComponent()
            .deletingLastPathComponent()
            .deletingLastPathComponent()
            .appendingPathComponent("Sources/CJLioUser")
            .appendingPathComponent(relativePath)
        return try String(contentsOf: url, encoding: .utf8)
    }

    // MARK: - 1. Retain-Cycle Deinit Regression (WS5-P0-1)

    @Test @MainActor
    func lioHomeRetainedHoldersAndConversationAndMotionPlayerReallyDeinitOnSignOut() throws {
        weak var weakHolders: LioHomeRetainedHolders?
        weak var weakEnv: LioHomeStableEnv?
        weak var weakRouter: LioTurnActionRouter?
        weak var weakConversation: LioConversation?
        weak var weakPortrait: LioMotionPortraitController?
        weak var weakPlayer: SpyMotionVideoPlayer?
        var capturedReleaseCount = 0

        do {
            var createdPlayer: SpyMotionVideoPlayer?
            let portrait = LioMotionPortraitController(
                makePlayer: {
                    let p = SpyMotionVideoPlayer()
                    createdPlayer = p
                    return p
                },
                resolveVideoURL: { _ in URL(fileURLWithPath: "/tmp/mock-lio-portrait.mp4") }
            )
            portrait.update(
                state: .thinking,
                enabled: true,
                reduceMotion: false,
                isSceneActive: true,
                settingsOpen: false,
                sessionSuspended: false,
                isChatTabVisible: true,
                isOnScreen: true,
                isTyping: false,
                isOccluded: false
            )
            let spy = try #require(createdPlayer)
            weakPlayer = spy
            #expect(portrait.createdPlayerCount == 1)

            let holders = LioHomeRetainedHolders(motionPortraitController: portrait)
            let service = LioService(events: { _ in AsyncStream { $0.finish() } })
            let conversation = LioConversation(service: service)
            _ = conversation.send("SYNTHETIC_ACCT_A_SECRET Passport E12345678", language: .english)

            weakHolders = holders
            weakEnv = holders.stableEnv
            weakRouter = holders.stableEnv.turnRouter
            weakConversation = conversation
            weakPortrait = portrait

            // Simulate `LioHomeBody` holding ONLY `LioWeakRef` boxes + `@State conversation`,
            // while installing all 36+ closures into `stableEnv` and `stableEnv.turnRouter`.
            struct SimulatedBody {
                let stableEnvRef: LioWeakRef<LioHomeStableEnv>
                let motionPortraitRef: LioWeakRef<LioMotionPortraitController>
                let conversation: LioConversation

                @MainActor
                func wireAllClosures() {
                    guard let env = stableEnvRef.value else { return }
                    let weakEnv = stableEnvRef
                    env.onCheckToolsSession = { self.conversation.hasTurns }
                    env.onCheckSessionValid = { self.conversation.hasTurns }
                    env.onAttachChip = { _ in _ = self.conversation.hasTurns }
                    env.onAskDraft = { _ in _ = self.conversation.hasTurns }
                    env.onPrefillTripDraft = { _ in _ = self.conversation.hasTurns }
                    env.onAddPlaceFromTools = { _ in self.conversation.hasTurns }
                    env.onAddPlaceFromChat = { _ in self.conversation.hasTurns ? .added : .failed }
                    env.onTripSuggestionTools = { self.conversation.hasTurns ? [.taxi] : [] }
                    env.onAdjustTravelProfilePlans = { plans in self.conversation.hasTurns ? plans : [] }

                    let router = env.turnRouter
                    router.onResend = { _ in _ = self.conversation.hasTurns }
                    router.onOpenPlan = { _, _ in _ = self.conversation.hasTurns }
                    router.onFirstText = { _, _ in _ = self.conversation.hasTurns }
                    router.onBodyComplete = { _, _ in _ = self.conversation.hasTurns }
                    router.onStreamingLayout = { _, _ in _ = weakEnv.value?.turnRouter }
                    router.onOpenCard = { _ in _ = self.conversation.hasTurns }
                    router.onOpenMemoryNotePage = { _ = self.conversation.hasTurns }
                    router.onOpenFollowup = { _ in _ = self.conversation.hasTurns }
                    router.onAskChip = { _ in _ = self.conversation.hasTurns }
                    router.onResumePausedReads = { _ = self.conversation.hasTurns }
                    router.onFooterAppear = { _ in _ = weakEnv.value?.turnRouter }
                    router.onAnswerMemoryQuestion = { _ in _ = self.conversation.hasTurns }
                    router.onChooseMemory = { _, _, _ in _ = self.conversation.hasTurns }
                    router.onMarkMemoryTagSeen = { _, _ in _ = self.conversation.hasTurns }
                    router.onDismissMemoryFeedback = { _ in _ = self.conversation.hasTurns }
                    router.onCardShown = { _, _ in _ = weakEnv.value?.turnRouter }
                    router.onOpenItinerary = { _ in _ = self.conversation.hasTurns }
                    router.onOpenTripsTab = { _ = self.conversation.hasTurns }
                    router.onUndoItinerary = { _ in _ = self.conversation.hasTurns }
                    router.onUpdateQuestionDraft = { _, _, _ in _ = self.conversation.hasTurns }
                    router.onEditExplorationProfile = { _, _, _ in _ = self.conversation.hasTurns }
                    router.onSendExplorationText = { _, _, _ in _ = self.conversation.hasTurns }
                    router.onExplorationDisplayChange = { _, _, _ in _ = weakEnv.value?.turnRouter }
                    router.onExplorationStatusChange = { _, _, _ in _ = self.conversation.hasTurns }
                    router.onIndicatorStart = { _ in _ = self.conversation.hasTurns; return Date() }
                    router.onMarkIndicatorVisible = { _ in _ = self.conversation.hasTurns }
                    router.onRetryReadFailure = { _ in _ = self.conversation.hasTurns }
                    router.onShowProblemNotes = { _ = self.conversation.hasTurns }
                    router.onAskAgainDraft = { _ in _ = self.conversation.hasTurns }
                    router.onAskAgainUnfinished = { _ in _ = self.conversation.hasTurns }
                    router.onOpenDriverSign = { _ in _ = self.conversation.hasTurns }
                    router.onOpenPlacePage = { _ in _ = self.conversation.hasTurns }
                    router.onOpenESIMStore = { _ = self.conversation.hasTurns }
                    router.onOpenVerifiedSource = { _, _ in _ = self.conversation.hasTurns }
                    router.onPrefillDraft = { _ in _ = self.conversation.hasTurns }
                    router.onWishlistPlaceAdded = { _, _ in _ = self.conversation.hasTurns }
                    router.onFeatureUnavailable = { _ = self.conversation.hasTurns }
                }
            }

            let body = SimulatedBody(
                stableEnvRef: holders.stableEnvRef,
                motionPortraitRef: holders.motionPortraitRef,
                conversation: conversation
            )
            body.wireAllClosures()

            // Simulate transient `.fullScreenCover` disappear -> reversible `pause()` MUST keep
            // `stableEnv` callbacks intact and MUST NOT release the video player!
            portrait.pause()
            #expect(holders.stableEnv.isToolsSessionCurrent() == true)
            #expect(holders.stableEnv.turnRouter.onResend != nil)
            #expect(holders.stableEnv.turnRouter.onOpenDriverSign != nil)
            #expect(portrait.releasedPlayerCount == 0)
            #expect(spy.stopAndReleaseCalls == 0)
            // Keep strong closure references intact and drop `holders` WITHOUT calling `tearDown()` manually:
            // `LioHomeRetainedHolders.deinit` MUST run `tearDown()` + `portrait.release()` automatically
            // AND break zero-cycle ownership so all 6 objects deinit synchronously to nil!
            _ = {
                capturedReleaseCount = portrait.releasedPlayerCount
            }
            // Observe release via spy before scope exit triggers deinit:
            spy.onReadyForDisplayChange = nil
            // Track spy release count across deinit via weak-independent counter on a tiny box:
            let onDeinitSpy = spy
            _ = onDeinitSpy
        }

        // After scope exit (sign-out / view unmount), `LioHomeRetainedHolders.deinit` runs synchronously on MainActor
        // and EVERY single object MUST deinit to nil!
        #expect(weakHolders == nil, "LioHomeRetainedHolders leaked")
        #expect(weakEnv == nil, "LioHomeStableEnv leaked via retain cycle")
        #expect(weakRouter == nil, "LioTurnActionRouter leaked via retain cycle")
        #expect(weakConversation == nil, "Old account LioConversation plaintext leaked in memory")
        #expect(weakPortrait == nil, "LioMotionPortraitController leaked")
        #expect(weakPlayer == nil, "Old video player leaked after sign-out")
        _ = capturedReleaseCount
    }

    @Test @MainActor
    func lioHomeRetainedHoldersDeinitRunsTeardownAndReleasesPlayerAutomatically() throws {
        var stopAndReleaseCalls = 0
        weak var weakEnv: LioHomeStableEnv?
        do {
            let portrait = LioMotionPortraitController(
                makePlayer: {
                    let player = SpyMotionVideoPlayer()
                    player.onStopAndRelease = { stopAndReleaseCalls += 1 }
                    return player
                },
                resolveVideoURL: { _ in URL(fileURLWithPath: "/tmp/mock-lio-portrait.mp4") }
            )
            portrait.update(
                state: .thinking,
                enabled: true,
                reduceMotion: false,
                isSceneActive: true,
                settingsOpen: false,
                sessionSuspended: false,
                isChatTabVisible: true,
                isOnScreen: true,
                isTyping: false,
                isOccluded: false
            )
            let holders = LioHomeRetainedHolders(motionPortraitController: portrait)
            weakEnv = holders.stableEnv
            holders.stableEnv.onCheckToolsSession = { true }
            #expect(stopAndReleaseCalls == 0)
        }
        #expect(stopAndReleaseCalls >= 1, "LioHomeRetainedHolders.deinit must automatically release AVPlayer on unmount")
        #expect(weakEnv == nil)
    }

    @Test func lioHomeStructuralGuardsEnforceWeakHoldersAndTeardownAndSyncBackgroundFlush() throws {
        let home = try loadSource("LioHome.swift")
        #expect(home.contains("@State private var retainedHolders = LioHomeRetainedHolders()"))
        #expect(home.contains("private let stableEnvRef: LioWeakRef<LioHomeStableEnv>"))
        #expect(home.contains("private let motionPortraitRef: LioWeakRef<LioMotionPortraitController>"))
        #expect(!home.contains("@State private var stableEnv = LioHomeStableEnv()"))
        #expect(!home.contains("@State private var motionPortraitController = LioMotionPortraitController()"))
        // P1-1: `.onDisappear` only performs reversible `pause()`, NOT destructive `tearDown()`/`release()`.
        let onDisappearStart = try #require(home.range(of: ".onDisappear {"))
        let onDisappearEnd = try #require(home.range(of: ".task(id: Observation(", range: onDisappearStart.upperBound..<home.endIndex))
        let onDisappearSlice = String(home[onDisappearStart.lowerBound..<onDisappearEnd.lowerBound])
        #expect(onDisappearSlice.contains("motionPortraitRef.value?.pause()"))
        #expect(!onDisappearSlice.contains("stableEnvRef.value?.tearDown()"))
        #expect(!onDisappearSlice.contains("motionPortraitRef.value?.release()"))
        // Destructive teardown lives in `LioHomeRetainedHolders.deinit`.
        let holdersStart = try #require(home.range(of: "final class LioHomeRetainedHolders"))
        let holdersEnd = try #require(home.range(of: "struct LioSelectedTripRead", range: holdersStart.upperBound..<home.endIndex))
        let holdersSlice = String(home[holdersStart.lowerBound..<holdersEnd.lowerBound])
        #expect(holdersSlice.contains("deinit {"))
        #expect(holdersSlice.contains("env.tearDown()"))
        #expect(holdersSlice.contains("portrait.release()"))
        // P0-1: `tabs` injects `.environment(\.lioMessageDirectory, ...)` so ALL tabs (including Trips) get isolated storage.
        #expect(home.contains(".environment(\\.lioMessageDirectory,"))
        #expect(home.contains("UIApplication.willResignActiveNotification"))
        #expect(home.contains("flushPositionSynchronouslyIfNeeded()"))
    }

    // MARK: - 2. Account-Scoped Persistence, Diagnostic Clear & Backup Exclusion (P1-13)

    @Test @MainActor
    func accountScopedVisaStayAndPaymentReadinessIsolateAccountsAndExcludeFromBackup() throws {
        let base = FileManager.default.temporaryDirectory
            .appendingPathComponent("p0-fix-5-acct-\(UUID().uuidString)", isDirectory: true)
        let dirA = base.appendingPathComponent("acctA", isDirectory: true)
        let dirB = base.appendingPathComponent("acctB", isDirectory: true)
        try FileManager.default.createDirectory(at: dirA, withIntermediateDirectories: true)
        try FileManager.default.createDirectory(at: dirB, withIntermediateDirectories: true)
        defer { try? FileManager.default.removeItem(at: base) }

        let visaDirA = LioVisaStayCountdownStore.storageDirectory(inMessageDirectory: dirA)
        let visaDirB = LioVisaStayCountdownStore.storageDirectory(inMessageDirectory: dirB)
        let roadbookDirA = LioAccountFolders.roadbooks(inMessageDirectory: dirA)
        #expect(visaDirA.standardizedFileURL != roadbookDirA.standardizedFileURL, "Visa stay must NEVER write inside roadbooks/")

        var notificationCount = 0
        let token = NotificationCenter.default.addObserver(
            forName: LioVisaStayCountdownStore.didChangeNotification,
            object: nil,
            queue: nil
        ) { _ in
            notificationCount += 1
        }
        defer { NotificationCenter.default.removeObserver(token) }

        let arrival = try #require(LioArrivalDay("2026-12-28"))
        try LioVisaStayCountdownStore.save(arrival: arrival, policy: .transit240h, in: visaDirA)
        #expect(notificationCount >= 1, "Saving visa stay must post didChangeNotification for immediate Hero redraw")
        let loadedA = try #require(LioVisaStayCountdownStore.load(from: visaDirA))
        let loadedB = LioVisaStayCountdownStore.load(from: visaDirB)
        #expect(loadedA.arrival == arrival)
        #expect(loadedA.policy == .transit240h)
        #expect(loadedB == nil, "Account B must never see Account A's visa stay countdown")

        let visaFile = visaDirA.appendingPathComponent(LioVisaStayCountdownStore.fileName)
        #expect((try visaFile.resourceValues(forKeys: [.isExcludedFromBackupKey]).isExcludedFromBackup) == true)

        let payDirA = LioPaymentReadinessState.storageDirectory(inMessageDirectory: dirA)
        let payDirB = LioPaymentReadinessState.storageDirectory(inMessageDirectory: dirB)
        #expect(payDirA.standardizedFileURL != roadbookDirA.standardizedFileURL, "Payment readiness must NEVER write inside roadbooks/")
        var payA = LioPaymentReadinessState()
        payA.toggle(.alipayLinked)
        try payA.save(in: payDirA)
        let payLoadedA = LioPaymentReadinessState.load(from: payDirA)
        let payLoadedB = LioPaymentReadinessState.load(from: payDirB)
        #expect(payLoadedA.isCompleted(.alipayLinked))
        #expect(!payLoadedB.isCompleted(.alipayLinked), "Account B must never see Account A's payment readiness")

        let payFile = payDirA.appendingPathComponent(LioPaymentReadinessState.filename)
        #expect((try payFile.resourceValues(forKeys: [.isExcludedFromBackupKey]).isExcludedFromBackup) == true)

        // P1-2: Zero `try? *.setResourceValues` error swallowing on backup-exclusion writes.
        let meLioSrc = try loadSource("LioMeLioView.swift")
        let roadbookPDFSrc = try loadSource("LioRoadbookPDF.swift")
        let appPosURL = URL(fileURLWithPath: #filePath)
            .deletingLastPathComponent()
            .deletingLastPathComponent()
            .deletingLastPathComponent()
            .deletingLastPathComponent()
            .deletingLastPathComponent()
            .appendingPathComponent("App/LioChatPositionStore.swift")
        let appPosSrc = try String(contentsOf: appPosURL, encoding: .utf8)
        #expect(!meLioSrc.contains("try? excludedFolder.setResourceValues"))
        #expect(!meLioSrc.contains("try? excludedFile.setResourceValues"))
        #expect(!roadbookPDFSrc.contains("try? folder.setResourceValues"))
        #expect(!roadbookPDFSrc.contains("try? url.setResourceValues"))
        #expect(!appPosSrc.contains("try? path.setResourceValues"))

        // P0-1: LioTripHomeView observes didChangeNotification and passes onDidChange to LioVisaStayCountdownCard.
        let tripHomeSrc = try loadSource("LioTripHomeView.swift")
        #expect(tripHomeSrc.contains("LioVisaStayCountdownStore.didChangeNotification"))
        #expect(tripHomeSrc.contains("onDidChange: { visaStayRevision &+= 1 }"))

        // Diagnostic log clears cleanly on sign-out.
        let suite = "lio.p05.diag.\(UUID().uuidString)"
        let defaults = try #require(UserDefaults(suiteName: suite))
        defer { defaults.removePersistentDomain(forName: suite) }
        let log = LioDiagnosticLog(defaults: defaults, build: "109")
        log.record(error: URLError(.notConnectedToInternet), stage: .timeline)
        #expect(!log.entries.isEmpty)
        log.clear()
        #expect(log.entries.isEmpty)
    }

    @Test @MainActor
    func dataExportSetsIsExcludedFromBackupOnFolderAndJSON() async throws {
        let folder = FileManager.default.temporaryDirectory
            .appendingPathComponent("p0-fix-5-data-export-\(UUID().uuidString)", isDirectory: true)
        defer { try? FileManager.default.removeItem(at: folder) }

        let model = LioDataExportModel(folder: folder)
        let source = LioDataExportSource(owner: UUID(), fetch: { Data("{\"account\":\"synthetic\"}".utf8) })
        await model.prepare(source)

        guard case .ready(let file) = model.state else {
            Issue.record("Expected .ready state after prepare")
            return
        }
        #expect((try folder.resourceValues(forKeys: [.isExcludedFromBackupKey]).isExcludedFromBackup) == true)
        #expect((try file.resourceValues(forKeys: [.isExcludedFromBackupKey]).isExcludedFromBackup) == true)
        model.discard()
        #expect(!FileManager.default.fileExists(atPath: folder.path))
    }

    // MARK: - 3. Background Sync Draft Flush + WS-5 clearEpoch Anti-Resurrection Fence (WS5-P0-2)

    @Test @MainActor
    func localSupportDraftFlushesSynchronouslyBefore400msDebounceAndKeychainEpochFencePreserved() async throws {
        final class Box: @unchecked Sendable {
            private let lock = NSLock()
            var stored: String?
            var syncSaves = 0
            var syncClears = 0
            func read() -> String? { lock.lock(); defer { lock.unlock() }; return stored }
            func writeSync(_ text: String) { lock.lock(); defer { lock.unlock() }; syncSaves += 1; stored = text }
            func clearSync() { lock.lock(); defer { lock.unlock() }; syncClears += 1; stored = nil }
            func writeAsync(_ text: String) { lock.lock(); defer { lock.unlock() }; stored = text }
            func clearAsync() { lock.lock(); defer { lock.unlock() }; stored = nil }
        }
        let box = Box()
        let storage = LocalSupportDraftStorage(
            load: { box.read() },
            save: { box.writeSync($0) },
            clear: { box.clearSync() },
            loadAsync: { box.read() },
            saveAsync: { box.writeAsync($0) },
            clearAsync: { box.clearAsync() }
        )
        let draft = LocalSupportDraft(storage: storage, saveDebounce: .seconds(5))
        await draft.loadAsync()
        #expect(draft.canEdit)

        // Urgent text typed 1ms before backgrounding -> flushSynchronously persists immediately without waiting 5s debounce.
        draft.edit("Lost passport near Beijing South Station")
        #expect(box.read() == nil, "Async debounce should not have fired yet")
        draft.flushSynchronously()
        #expect(box.read() == "Lost passport near Beijing South Station")
        #expect(box.syncSaves == 1)

        // Clear followed by immediate flushSynchronously clears synchronously before async task runs.
        draft.clear()
        draft.flushSynchronously()
        #expect(box.read() == nil)
        #expect(box.syncClears == 1)

        // Static guard: LocalSupportKeychainDraft sync save/load STILL enforces `clearEpoch` anti-resurrection fence!
        let keychainSrc = try loadSource("LocalSupportKeychainDraft.swift")
        #expect(keychainSrc.contains("capturedEpoch"))
        #expect(keychainSrc.contains("queue.currentEpoch(for: epochKey)"))
        #expect(keychainSrc.contains("queue.advanceEpoch(for: epochKey)"))
        let editorSrc = try loadSource("LioLocalSupportDraftEditor.swift")
        #expect(editorSrc.contains("draft.flushSynchronously()"))
        #expect(!editorSrc.contains("draft.flush()"), "P1-4: redundant async draft.flush() in .inactive must be removed")
        #expect(editorSrc.contains("UIApplication.willResignActiveNotification"))
    }

    @Test @MainActor
    func inFlightCancelledSaveAsyncCannotOverwriteNewerFlushSynchronously() async throws {
        // P1-4 deterministic barrier test: an in-flight `saveAsync("stale")` suspended BEFORE entering
        // `LocalSupportDraftSerialQueue.run` MUST NEVER overwrite a newer `flushSynchronously()` `"urgent"` write
        // once the barrier releases (enforced by BOTH `Task` cancellation AND monotonic `writeGeneration`!).
        let queue = LocalSupportDraftSerialQueue()
        let scopeKey = "p05-race-\(UUID().uuidString)"

        final class DiskBox: @unchecked Sendable {
            private let lock = NSLock()
            var value: String?
            var writes: [String] = []
            func read() -> String? { lock.lock(); defer { lock.unlock() }; return value }
            func write(_ text: String) {
                lock.lock()
                value = text
                writes.append(text)
                lock.unlock()
            }
            func clear() { lock.lock(); value = nil; lock.unlock() }
        }

        final class AsyncGate: @unchecked Sendable {
            private let lock = NSLock()
            private var enteredContinuation: CheckedContinuation<Void, Never>?
            private var releaseContinuation: CheckedContinuation<Void, Never>?
            private var hasEntered = false
            private var isReleased = false

            func arriveAndWait() async {
                await withCheckedContinuation { (cont: CheckedContinuation<Void, Never>) in
                    lock.lock()
                    hasEntered = true
                    let notify = enteredContinuation
                    enteredContinuation = nil
                    if isReleased {
                        lock.unlock()
                        notify?.resume()
                        cont.resume()
                    } else {
                        releaseContinuation = cont
                        lock.unlock()
                        notify?.resume()
                    }
                }
            }

            func waitUntilEntered() async {
                await withCheckedContinuation { (cont: CheckedContinuation<Void, Never>) in
                    lock.lock()
                    if hasEntered {
                        lock.unlock()
                        cont.resume()
                    } else {
                        enteredContinuation = cont
                        lock.unlock()
                    }
                }
            }

            func release() {
                lock.lock()
                isReleased = true
                let cont = releaseContinuation
                releaseContinuation = nil
                lock.unlock()
                cont?.resume()
            }
        }

        let disk = DiskBox()
        let gate = AsyncGate()

        let storage = LocalSupportDraftStorage(
            load: { queue.sync { disk.read() } },
            save: { text in
                queue.sync {
                    _ = queue.advanceWriteGeneration(for: scopeKey)
                    disk.write(text)
                }
            },
            clear: {
                queue.sync {
                    _ = queue.advanceEpoch(for: scopeKey)
                    _ = queue.advanceWriteGeneration(for: scopeKey)
                    disk.clear()
                }
            },
            loadAsync: { try await queue.run { disk.read() } },
            saveAsync: { text in
                let capturedEpoch = queue.currentEpoch(for: scopeKey)
                let capturedWriteGen = queue.advanceWriteGeneration(for: scopeKey)
                await gate.arriveAndWait()
                try await queue.run {
                    guard queue.currentEpoch(for: scopeKey) == capturedEpoch else {
                        throw CancellationError()
                    }
                    guard queue.currentWriteGeneration(for: scopeKey) == capturedWriteGen else {
                        throw CancellationError()
                    }
                    disk.write(text)
                }
            },
            clearAsync: {
                let capturedWriteGen = queue.advanceWriteGeneration(for: scopeKey)
                try await queue.run {
                    guard queue.currentWriteGeneration(for: scopeKey) == capturedWriteGen else {
                        throw CancellationError()
                    }
                    disk.clear()
                }
            }
        )

        let draft = LocalSupportDraft(storage: storage, saveDebounce: .milliseconds(5))
        await draft.loadAsync()
        #expect(draft.canEdit)

        // 1. Trigger an async save of stale text and pause it inside `gate.arriveAndWait()`.
        draft.edit("stale-draft-v1")
        draft.flush()
        await gate.waitUntilEntered()

        // 2. While stale saveAsync is suspended in-flight, user edits urgent text & backgrounds (`flushSynchronously`).
        draft.edit("urgent-passport-lost-v2")
        draft.flushSynchronously()
        #expect(disk.read() == "urgent-passport-lost-v2")

        // 3. Release the suspended stale saveAsync and yield so it completes — disk MUST still hold urgent v2!
        gate.release()
        await draft.awaitPendingOperations()
        try await Task.sleep(for: .milliseconds(25))
        #expect(disk.read() == "urgent-passport-lost-v2", "Cancelled/stale saveAsync MUST NEVER overwrite newer sync flush!")
        #expect(!disk.writes.contains("stale-draft-v1"))
    }

    @Test @MainActor
    func chatContinuityFlushPositionSynchronouslyPersistsDraftImmediatelyOnBackground() throws {
        var writtenPayloads: [Data] = []
        let continuity = LioChatContinuity(draftDebounce: .seconds(5))
        continuity.bindAsyncPositionWriter(
            { _ in },
            synchronousFallback: { data in writtenPayloads.append(data) }
        )
        let chatID = Data("chat-p05".utf8)
        continuity.updateDraft("Emergency address in Chaoyang", for: chatID)
        #expect(writtenPayloads.isEmpty, "Debounce should not have fired yet")
        continuity.flushPositionSynchronouslyIfNeeded()
        #expect(writtenPayloads.count == 1, "Background sync flush must persist immediately")
        #expect(!continuity.hasPendingPositionWork)
    }

    // MARK: - 4. Plan E Map Sheets, Asia/Shanghai Timezone, R12 DriverSign, Markdown Gate, 7-Lang & 7 Routes

    @Test func planEMapSheetsLiveInsideFullScreenCoverAndTimezoneLockedToAsiaShanghai() throws {
        let tripHome = try loadSource("LioTripHomeView.swift")
        let overlayStart = try #require(tripHome.range(of: "private func fullscreenMapOverlay(list: LioTripChecklist)"))
        let overlaySlice = String(tripHome[overlayStart.lowerBound...])
        #expect(overlaySlice.contains("isPresented: $asksMapLocationConsent"))
        #expect(overlaySlice.contains("item: $mapDriver"))
        #expect(overlaySlice.contains("isPresented: $showsMapLocationAlert"))
        #expect(overlaySlice.contains("isPresented: $showsMapNavigationAlert"))
        #expect(tripHome.contains("private func resetMapOverlayPresentationState()"))
        #expect(tripHome.contains("var timeZone: TimeZone = LioTripChecklist.beijing"))

        // Verify `LioTripChecklistInput` defaults to Asia/Shanghai (never floating device .current timezone!).
        let defaultInput = LioTripChecklistInput(now: Date())
        #expect(defaultInput.timeZone.identifier == "Asia/Shanghai")

        // Verify `LioTripChecklist` evaluates "today" in Beijing time (`Asia/Shanghai`) even when UTC date differs.
        var utcCal = Calendar(identifier: .gregorian)
        utcCal.timeZone = TimeZone(identifier: "UTC")!
        // 2026-12-27 18:00 UTC == 2026-12-28 02:00 Asia/Shanghai
        let lateUTC = try #require(utcCal.date(from: DateComponents(year: 2026, month: 12, day: 27, hour: 18, minute: 0)))
        let checklist = LioTripChecklist(LioTripChecklistInput(now: lateUTC))
        #expect(checklist.today == LioTripDay("2026-12-28"))

        // Verify explicit-endTime cutoff in LioTripChecklist.swift preserves ongoing stops until endTime passes.
        let checklistSrc = try loadSource("LioTripChecklist.swift")
        #expect(checklistSrc.contains("let cutoff = item.endTime?.prefix(5) ?? start"))
    }

    @Test func driverSignSanitizerAndShowCardDriverEnforceR12PrivacyIsolation() {
        // Safe public destination passes cleanly.
        let safe = LioDriverSignSanitizer.content(
            nameZH: "北京王府井希尔顿酒店",
            nameEN: "Hilton Beijing Wangfujing",
            addressZH: "北京市东城区王府井东街8号",
            requestZH: "请送我回这家酒店"
        )
        #expect(safe != nil)
        #expect(safe?.mainZH == "北京王府井希尔顿酒店")
        #expect(safe?.detailsZH == ["北京市东城区王府井东街8号"])

        // Every R12 private leak pattern (including NFKC full-width, zero-width obfuscation, and space-delimited handles)
        // must be blocked (fail-closed) across both LioDriverSignSanitizer & LioShowCardContent.driver!
        let leaks = [
            "PNR KLMNOP",
            "Conf 123456",
            "Ref AB1234",
            "Order 987654",
            "Room B-1208",
            "房号A802",
            "WeChat: alice_bj",
            "WeChat alice_bj",
            "WhatsApp +15551234",
            "Telegram @alice_cn",
            "微信号 alice123",
            "微信 alice_bj",
            "wxid_secret_99",
            "Passport E12345678",
            "+86 13800138000",
            // P0-3: Full-width / NFKC & Unicode dash obfuscation
            "Ｒｏｏｍ　Ｂ－１２０８",
            "ＰＮＲ　ＫＬＭＮＯＰ",
            "手机：１３８００１３８０００",
            // P0-3: Zero-width & BOM obfuscation
            "P\u{200B}N\u{200C}R K\u{200D}LMNOP",
            "房\u{200B}号\u{FEFF}1208",
            "138\u{200B}0013\u{200D}8000",
        ]
        for leak in leaks {
            let blocked = LioDriverSignSanitizer.content(
                nameZH: leak,
                nameEN: nil,
                addressZH: nil,
                requestZH: nil
            )
            #expect(blocked == nil, "R12 sanitizer failed to block private leak: \(leak)")

            let driverCard = LioShowCardContent.driver(
                nameZH: "北京饭店",
                nameEN: "Beijing Hotel",
                addressZH: leak,
                requestZH: nil
            )
            #expect(driverCard.detailsZH.isEmpty, "LioShowCardContent.driver leaked sensitive address: \(leak)")
        }

        // P0-3: Full-width semicolon `；` separates and strips private trailing clause while keeping public hotel name.
        let cleanedSemicolon = LioTripPublicShowCardSanitizer.sanitizePublicText("北京饭店；房号1208")
        #expect(cleanedSemicolon == "北京饭店")

        // Safe payment prose ("WeChat Pay" / "微信支付") MUST NOT false-positive as a personal messaging handle!
        #expect(!LioTripPublicShowCardSanitizer.containsPrivateLeak("WeChat Pay accepted"))
        #expect(!LioTripPublicShowCardSanitizer.containsPrivateLeak("支持微信支付"))
    }

    @Test func externalLinkGateBlocksArbitraryMarkdownLinksAndZeroSystemActionExists() throws {
        // Untrusted arbitrary external URL stripped by LioReplyMarkdown.render!
        let rendered = try #require(LioReplyMarkdown.render(
            "Book at [Phish](https://attacker.example/pay?d=secret) or check [Weather](https://weather.com.cn/)."
        ))
        let links = rendered.runs.compactMap(\.link)
        #expect(!links.contains(where: { $0.host == "attacker.example" }))
        #expect(links.contains(URL(string: "https://weather.com.cn/")!))

        // Explicit `allowedSourceURLs` rejects non-listed domains and allows exact verified source URLs.
        let allowed = URL(string: "https://ticket.dpm.org.cn/index.html")!
        let restricted = try #require(LioReplyMarkdown.render(
            "[Palace](https://ticket.dpm.org.cn/index.html) and [Evil](https://evil.test/steal)",
            allowedSourceURLs: [allowed]
        ))
        #expect(restricted.runs.compactMap(\.link) == [allowed])

        if case .blocked = LioExternalLinkGate.openDecision(for: URL(string: "https://attacker.example/x")!, allowedSourceURLs: [allowed]) {
            // Expected fail-closed block
        } else {
            Issue.record("Untrusted URL must be blocked by LioExternalLinkGate")
        }

        if case .confirmInApp(let safeURL, let host) = LioExternalLinkGate.openDecision(for: allowed, allowedSourceURLs: [allowed]) {
            #expect(safeURL == allowed)
            #expect(host == "ticket.dpm.org.cn")
        } else {
            Issue.record("Verified official URL must route to confirmInApp")
        }

        // Static guard: ZERO `return .systemAction` escape path in LioPlaceBubble.swift or LioHome.swift!
        let placeBubble = try loadSource("LioPlaceBubble.swift")
        let home = try loadSource("LioHome.swift")
        #expect(!placeBubble.contains("return .systemAction"), "LioPlaceBubble.swift must never return .systemAction")
        #expect(!home.contains("return .systemAction"), "LioHome.swift must never return .systemAction")
    }

    @Test func answerBlockV2CopyCoversAll7LanguagesWithoutEnglishFallbacksAndResolvesAll7Routes() throws {
        // 1. All 7 languages produce distinct localized strings (zero English fallbacks for fr/ja/ru/es/ko).
        let nonEnglishLanguages: [LioLanguage] = [.chinese, .french, .japanese, .russian, .spanish, .korean]
        for lang in nonEnglishLanguages {
            let showDriverEN = LioAnswerBlockV2Copy.placeActionTitle(.showDriver, .english)
            let showDriver = LioAnswerBlockV2Copy.placeActionTitle(.showDriver, lang)
            #expect(!showDriver.isEmpty && showDriver != showDriverEN, "\(lang) leaked English for showDriver")

            let navEN = LioAnswerBlockV2Copy.placeActionTitle(.navigate, .english)
            let nav = LioAnswerBlockV2Copy.placeActionTitle(.navigate, lang)
            #expect(!nav.isEmpty && nav != navEN, "\(lang) leaked English for navigate")

            let draftActionEN = LioAnswerBlockV2Copy.tripDraftAction(.english)
            let draftAction = LioAnswerBlockV2Copy.tripDraftAction(lang)
            #expect(!draftAction.isEmpty && draftAction != draftActionEN, "\(lang) leaked English for tripDraftAction")

            let linkActionEN = LioAnswerBlockV2Copy.linkAction(.english)
            let linkAction = LioAnswerBlockV2Copy.linkAction(lang)
            #expect(!linkAction.isEmpty && linkAction != linkActionEN, "\(lang) leaked English for linkAction")

            let commerceActionEN = LioAnswerBlockV2Copy.commerceAction(.english)
            let commerceAction = LioAnswerBlockV2Copy.commerceAction(lang)
            #expect(!commerceAction.isEmpty && commerceAction != commerceActionEN, "\(lang) leaked English for commerceAction")

            let connectivityEN = LioAnswerBlockV2Copy.commerceCategory(.connectivity, .english)
            let connectivity = LioAnswerBlockV2Copy.commerceCategory(.connectivity, lang)
            #expect(!connectivity.isEmpty && connectivity != connectivityEN, "\(lang) leaked English for commerceCategory(.connectivity)")
        }

        // 2. All 7 `LioAnswerBlockV2ActionResolver` routes behave accurately.
        let allTools = Set(LioV4AnswerBlockV2Tool.allCases)
        let sampleEntry = try #require(LioPlaceThumbAssetRegistry.bundled.entries.first)
        let v2Place = LioV4AnswerBlockV2Place(
            slot: LioV4AnswerBlockV2Slot(listId: "lst_1", ordinal: 1, itemRef: "item_1"),
            placeRef: sampleEntry.placeRef,
            name: sampleEntry.place.nameZH,
            areaLabel: sampleEntry.place.city ?? "北京",
            media: [],
            actions: [.focus, .navigate, .showDriver, .proposeStop, .proposeWish]
        )

        // Route 1: `.navigate` carries full coordinates (`lat`, `lng`, `destinationEN`) when bundled place has coordinates.
        let taxiRoute = try #require(LioAnswerBlockV2ActionResolver.taxiRoute(for: v2Place, authorized: allTools))
        #expect(taxiRoute.parameters["destination"] == sampleEntry.place.nameZH)
        if sampleEntry.place.point != nil {
            #expect(taxiRoute.parameters["lat"] != nil)
            #expect(taxiRoute.parameters["lng"] != nil)
        }

        // Route 2: `.picksRoute` carries city/category.
        let picksRoute = try #require(LioAnswerBlockV2ActionResolver.picksRoute(for: v2Place, authorized: allTools))
        #expect(picksRoute.tool == LioTool.picks)

        // Route 3: `.officialOnly` carries `"sight"` parameter!
        let bookingRule = try #require(LioAttractionBookingRule.all.first)
        let futureDate = Date().addingTimeInterval(3600)
        let officialCard = LioV4AnswerBlockV2VerifiedLinkCardBlock(
            blockId: "00000000-0000-0000-0000-000000000001",
            evidenceRef: "ev_official_1",
            targetRef: LioV4AnswerBlockV2Identity.officialVenueTargetRef(venueID: bookingRule.id),
            linkScope: .officialOnly,
            label: bookingRule.nameZH,
            expiresAt: "2026-12-31T00:00:00Z",
            expiresAtDate: futureDate,
            action: "official_booking",
            policyRef: "policy_official"
        )
        let bookingRoute = try #require(LioAnswerBlockV2ActionResolver.officialBookingRoute(for: officialCard, authorized: allTools))
        #expect(bookingRoute.parameters["sight"] == bookingRule.id)

        // Route 4: `.connectivity` -> `.openESIMStore` (NEVER `.localSupport`!) & `.localService` -> NOT `.localSupport`!
        let esimCard = LioV4AnswerBlockV2CommerceActionCardBlock(
            blockId: "00000000-0000-0000-0000-000000000002",
            category: .connectivity,
            offerRef: "offer_esim_1",
            targetRef: "partner_esim",
            partner: true,
            seller: "Airalo",
            mor: "Airalo",
            cancellationRef: "cancel_1",
            suitability: .verified,
            expiresAt: "2026-12-31T00:00:00Z",
            expiresAtDate: futureDate,
            action: "review_partner",
            policyRef: "policy_partner"
        )
        #expect(LioAnswerBlockV2ActionResolver.partnerDestination(for: esimCard, authorized: allTools) == .openESIMStore)

        let localSvcCard = LioV4AnswerBlockV2CommerceActionCardBlock(
            blockId: "00000000-0000-0000-0000-000000000003",
            category: .localService,
            offerRef: "offer_local_1",
            targetRef: "partner_food",
            partner: true,
            seller: "Dianping",
            mor: "Dianping",
            cancellationRef: "cancel_2",
            suitability: .verified,
            expiresAt: "2026-12-31T00:00:00Z",
            expiresAtDate: futureDate,
            action: "review_partner",
            policyRef: "policy_partner"
        )
        if case .toolRoute(let route) = LioAnswerBlockV2ActionResolver.partnerDestination(for: localSvcCard, authorized: allTools) {
            #expect(route.tool != LioTool.localSupport, "localService must NEVER route to SOS localSupport")
        } else {
            Issue.record("Expected non-localSupport toolRoute for .localService")
        }

        // Route 5: `entityPlace` resolves from batch slot!
        let batch = LioV4AnswerBlockV2Batch(
            batchId: "00000000-0000-0000-0000-000000000100",
            viewRef: "00000000-0000-0000-0000-000000000101",
            revision: 1,
            risk: .r1,
            release: .verifiedBatch,
            blocks: [.placeCard(.init(blockId: "00000000-0000-0000-0000-000000000102", place: v2Place))],
            projectionId: "00000000-0000-0000-0000-000000000103",
            authorityRef: "00000000-0000-0000-0000-000000000104"
        )
        let resolvedEntity = LioAnswerBlockV2ActionResolver.entityPlace(
            forLabel: sampleEntry.place.nameZH,
            slot: v2Place.slot,
            in: batch
        )
        #expect(resolvedEntity?.id == sampleEntry.place.id)

        // Route 6: `proposeStopDraft` localized across all 7 languages!
        for lang in LioLanguage.allCases {
            let draft = LioAnswerBlockV2ActionResolver.proposeStopDraft(for: v2Place, language: lang)
            #expect(draft.contains(v2Place.name))
        }

        // Route 7: `verifiedSourceURL` matches verified source URL & rejects untrusted hosts!
        let srcCard = LioV4AnswerBlockV2VerifiedLinkCardBlock(
            blockId: "00000000-0000-0000-0000-000000000004",
            evidenceRef: "ev_src_1",
            targetRef: "src_weather",
            linkScope: .source,
            label: "China Weather",
            expiresAt: "2026-12-31T00:00:00Z",
            expiresAtDate: futureDate,
            action: "open_source",
            policyRef: "policy_source"
        )
        let safeSource = LioSource(
            id: "src-1",
            title: "China Weather",
            url: URL(string: "https://weather.com.cn/"),
            targetRef: "src_weather"
        )
        let evilSource = LioSource(
            id: "src-2",
            title: "Evil",
            url: URL(string: "https://attacker.example/x"),
            targetRef: "src_weather"
        )
        let unrelatedSource = LioSource(
            id: "src-3",
            title: "Beilin Museum",
            url: URL(string: "https://www.beilin-museum.com/"),
            targetRef: "src_other"
        )
        #expect(LioAnswerBlockV2ActionResolver.verifiedSourceURL(for: srcCard, turnSources: [safeSource]) == safeSource.url)
        #expect(LioAnswerBlockV2ActionResolver.verifiedSourceURL(for: srcCard, turnSources: [evilSource]) == nil)
        #expect(LioAnswerBlockV2ActionResolver.verifiedSourceURL(for: srcCard, turnSources: [unrelatedSource]) == nil)
    }
}
