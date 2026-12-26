import CJMessageClient
import CJMessageHTTP
import Foundation
import Observation
import Testing
@testable import CJLioUser

/// PR-A performance regression and correctness suite (including R1 review regressions):
/// 1. `LioComposerDraftState` typing isolation & `LioComposerTripSyncKey` tab independence.
/// 2. `LioTurn` `Equatable` + `LioConversation` differential timeline updates + `LioTurnRowCoreProps`
///    unconditional `sessionRevision` & `LioSavePhraseActionCache` fresh UUID on cache miss.
/// 3. `LioQuoteCopy` deferred rendering + `LioPublicDisplay` filtering & presentation-scoped `LioReplyMarkdownBlockCache`.
/// 4. `LioTaxiEntryCacheKey` full dependency invalidation (server plans, withdrawn IDs, store liveness, session).
/// 5. `LioScrollToBottomThrottle` <= 12Hz coalescing, `deinit` cancellation & `LioScrollFollowState` 0–64pt interaction pause.
/// 6. `LioChatContinuity` 1.5s debounce, `invalidate()`, `leaveBlank` vs in-flight async writes, & background sync fallback.
/// 7. Source-level guards preserving PR-A architecture & PR #3682's `LioStatusBarSoftener`.
@Suite @MainActor struct LioPerfPrATests {
    private static var sourcesURL: URL {
        URL(fileURLWithPath: #filePath)
            .deletingLastPathComponent()
            .deletingLastPathComponent()
            .deletingLastPathComponent()
            .appendingPathComponent("Sources/CJLioUser")
    }

    private nonisolated static func isRunningOffMainThread() -> Bool {
        !Thread.isMainThread
    }

    private func loadSource(_ relativePath: String) throws -> String {
        try String(contentsOf: Self.sourcesURL.appendingPathComponent(relativePath), encoding: .utf8)
    }

    // MARK: - 1. Composer Typing Isolation & Trip Sync Key

    @Test func composerDraftStateIsolatesInteractiveTypingFromParentObservation() {
        let state = LioComposerDraftState(initialText: "initial")
        #expect(state.currentText == "initial")
        #expect(state.externalTextRevision == 0)

        final class Flag: @unchecked Sendable { var fired = false }
        let observed = Flag()
        withObservationTracking {
            _ = state.externalTextRevision
            _ = state.focusRequest
            _ = state.dismissFocusRequest
            _ = state.focusesAskedDraft
            _ = state.showsAttachments
            _ = state.sendBounceCount
        } onChange: {
            observed.fired = true
        }

        // Keystroke syncing must never fire any Observation invalidation on parent views.
        state.syncFromComposer("h")
        state.syncFromComposer("he")
        state.syncFromComposer("hello Beijing")
        #expect(state.currentText == "hello Beijing")
        #expect(state.externalTextRevision == 0)
        #expect(!observed.fired)

        // Programmatic updates (prefill/restore/clear) bump externalTextRevision so LioComposerView syncs.
        state.setProgrammaticDraft("Prefilled trip prompt")
        #expect(state.currentText == "Prefilled trip prompt")
        #expect(state.externalTextRevision == 1)
        #expect(observed.fired)

        let beforeFocus = state.focusRequest
        state.requestFocus()
        #expect(state.focusRequest == beforeFocus + 1)

        // Build 109 `.listening` edge-only focus flag: fires ONCE on edge, NEVER during sustained 120Hz typing.
        #expect(!state.isComposerFocused)
        let focusEdgeFired = Flag()
        withObservationTracking {
            _ = state.isComposerFocused
        } onChange: {
            focusEdgeFired.fired = true
        }
        state.setFocused(true)
        #expect(state.isComposerFocused)
        #expect(focusEdgeFired.fired)

        let typingWhileFocusedFired = Flag()
        withObservationTracking {
            _ = state.isComposerFocused
            _ = state.externalTextRevision
            _ = state.focusRequest
            _ = state.dismissFocusRequest
            _ = state.focusesAskedDraft
            _ = state.showsAttachments
            _ = state.sendBounceCount
        } onChange: {
            typingWhileFocusedFired.fired = true
        }
        // Repeated keystrokes and redundant focus assignments emit ZERO Observation invalidations.
        state.setFocused(true)
        for text in ["P", "Pl", "Pla", "Plan", "Plan 3 days in Beijing", "Plan 3 days in Beijing with hutongs"] {
            state.syncFromComposer(text)
        }
        #expect(state.currentText == "Plan 3 days in Beijing with hutongs")
        #expect(state.isComposerFocused)
        #expect(!typingWhileFocusedFired.fired)

        let beforeDismiss = state.dismissFocusRequest
        state.dismissKeyboard()
        #expect(state.dismissFocusRequest == beforeDismiss + 1)
        #expect(!state.isComposerFocused)

        state.requestFocusOnChatAppear()
        #expect(state.focusesAskedDraft)

        state.showsAttachments = true
        state.dismissAttachments()
        #expect(!state.showsAttachments)

        state.bumpSendBounce()
        #expect(state.sendBounceCount == 1)
    }

    @Test func composerTripSyncKeyDependsOnTripAndAccountStateNotSelectedTab() {
        let storeID = UUID()
        let a = LioComposerTripSyncKey(
            accountID: "acct-1",
            storeID: storeID,
            active: true,
            hasProfile: true,
            endedPlanIDs: ["old-trip"],
            planIDs: ["trip-1"],
            journeyID: "j-1",
            journeyTripID: "t-1"
        )
        let same = LioComposerTripSyncKey(
            accountID: "acct-1",
            storeID: storeID,
            active: true,
            hasProfile: true,
            endedPlanIDs: ["old-trip"],
            planIDs: ["trip-1"],
            journeyID: "j-1",
            journeyTripID: "t-1"
        )
        let endedChanged = LioComposerTripSyncKey(
            accountID: "acct-1",
            storeID: storeID,
            active: true,
            hasProfile: true,
            endedPlanIDs: ["old-trip", "trip-1"],
            planIDs: ["trip-1"],
            journeyID: "j-1",
            journeyTripID: "t-1"
        )
        #expect(a == same)
        #expect(a != endedChanged)
    }

    // MARK: - 2. LioTurn Equatable, Differential Timeline Updates, LioTurnRowCoreProps & SavePhrase Cache

    @Test func identicalTimelinePollSkipsObservableTurnsMutationWhileChangedTurnUpdates() async throws {
        let conversationID = "lio-dialogue-0123456789abcdef0123456789abcdef"
        func makePage(m2Status: String, m2Answer: String) throws -> LioTimelinePage {
            let json: [String: Any] = [
                "version": "LIO-timeline.2",
                "conversation_id": conversationID,
                "messages": [
                    ["message_id": "m-1", "text": "Hi", "answer": "Hello from Beijing!", "status": "completed", "sources": []],
                    ["message_id": "m-2", "text": "Metro?", "answer": m2Answer, "status": m2Status, "sources": []]
                ],
                "next_before": "m-1"
            ]
            let data = try JSONSerialization.data(withJSONObject: json)
            let wire = try LioTimelineWire.decodePage(data, for: conversationID, version: .v2)
            return LioTimelinePage(
                turns: wire.messages.map { LioTimelineTurn($0) },
                nextBefore: wire.nextBefore,
                conversationID: wire.conversationID
            )
        }

        let stream = AsyncStream<LioTimelineUpdate>.makeStream()
        let service = LioService(
            updates: { _ in stream.stream },
            events: { _ in AsyncStream { $0.finish() } }
        )
        let conversation = LioConversation(service: service)
        let page1 = try makePage(m2Status: "answering", m2Answer: "Take Line 2")
        let task = Task { await conversation.refreshTimeline() }
        stream.continuation.yield(.snapshot(page1))
        for _ in 0..<200 where conversation.turns.count < 2 {
            try await Task.sleep(for: .milliseconds(5))
        }
        #expect(conversation.turns.count == 2)

        final class MutationBox: @unchecked Sendable { var changed = false }
        let box = MutationBox()
        withObservationTracking {
            _ = conversation.turns
            _ = conversation.nextBefore
            _ = conversation.conversationID
            _ = conversation.hasLoadedTimeline
        } onChange: {
            box.changed = true
        }

        // Identical snapshot must NOT trigger any @Observable invalidation.
        stream.continuation.yield(.snapshot(page1))
        for _ in 0..<10 { await Task.yield() }
        try await Task.sleep(for: .milliseconds(30))
        #expect(!box.changed)

        // Mutating the latest turn's answer DOES trigger observation and preserves historical turn equality.
        let beforeTurn0 = conversation.turns[0]
        let page2 = try makePage(m2Status: "completed", m2Answer: "Take Line 2 to Qianmen.")
        stream.continuation.yield(.snapshot(page2))
        for _ in 0..<200 where conversation.turns.last?.status != .finished {
            try await Task.sleep(for: .milliseconds(5))
        }
        #expect(box.changed)
        #expect(conversation.turns[0] == beforeTurn0)
        #expect(conversation.turns[1].answer == "Take Line 2 to Qianmen.")

        stream.continuation.finish()
        await task.value
    }

    @Test func turnRowCorePropsStayEqualForUnchangedTurnsAndPropagateSessionRevisionUnconditionally() {
        let turn1 = LioTurn(
            question: LioQuestion(messageID: "q-1", text: "Where to eat in Beijing?", language: .english),
            status: .thinking,
            answer: "",
            fromTimeline: true
        )
        let saveAction = LioSavePhraseAction(id: UUID()) { _ in true }
        let sessionA = UUID()
        let sessionB = UUID()
        let convA = NSObject()
        let convB = NSObject()
        let convToken = ObjectIdentifier(convA)
        func makeProps(
            turn: LioTurn,
            entering: LioTurnEntranceMask = [],
            paused: Bool = false,
            sessionRevision: UUID? = sessionA,
            conversationToken: ObjectIdentifier? = convToken
        ) -> LioTurnRowCoreProps {
            LioTurnRowCoreProps(
                turn: turn,
                language: .english,
                selectedBlank: false,
                allowsAIProcessing: true,
                hasPending: true,
                isLatest: false,
                canRespond: false,
                showsEarlier: false,
                loadingEarlier: false,
                earlierUnavailable: false,
                showsOpeningBefore: false,
                entering: entering,
                bodyCompleted: false,
                isPaused: paused,
                presentationActive: true,
                isSceneActive: true,
                sessionRevision: sessionRevision,
                conversationToken: conversationToken,
                showsAIDisclosure: true,
                answerLayoutOn: true,
                answerRichOn: true,
                placeImagesEnabled: true,
                hasPlaceAdder: false,
                hasSavedMemory: false,
                hasMemoryActions: false,
                hasTripLibrary: false,
                canReconnect: false,
                hasFeedbackHost: false,
                feedbackPhase: nil,
                feedbackBusy: false,
                feedbackRetryText: nil,
                hasPendingFeedback: false,
                memoryGate: .hide,
                isMemoryAskTurn: false,
                visibleMemoryTags: [],
                seenMemoryTags: [],
                memoryDisabled: false,
                activeMemoryTag: nil,
                isLatestTripCard: false,
                latestTripCurrent: nil,
                latestTripCanUndo: false,
                latestTripBusy: false,
                latestTripPending: false,
                latestTripNotice: nil,
                questionDraft: nil,
                savePhraseHandler: saveAction,
                routableTools: [],
                tripUnrollEnabled: false
            )
        }

        let baseline = makeProps(turn: turn1)
        let sameAfterOtherTurnStreamed = makeProps(turn: turn1)
        #expect(baseline == sameAfterOtherTurnStreamed)

        // Even when answerShown == false (.thinking), a new sessionRevision breaks equality so rows refresh.
        #expect(baseline != makeProps(turn: turn1, sessionRevision: sessionB))
        #expect(baseline != makeProps(turn: turn1, conversationToken: ObjectIdentifier(convB)))
        withExtendedLifetime((convA, convB)) {}
        #expect(baseline != makeProps(turn: turn1, entering: [.answer]))
        #expect(baseline != makeProps(turn: turn1, paused: true))
        var editedTurn = turn1
        editedTurn.answer = "Updated answer."
        #expect(baseline != makeProps(turn: editedTurn))
    }

    @Test func savePhraseActionCacheReusesUUIDOnHitAndGeneratesFreshUUIDOnCacheMiss() throws {
        let cache = LioSavePhraseActionCache()
        let dirA = FileManager.default.temporaryDirectory.appendingPathComponent("save-phrase-a-\(UUID().uuidString)")
        let dirB = FileManager.default.temporaryDirectory.appendingPathComponent("save-phrase-b-\(UUID().uuidString)")
        let valid: @MainActor () -> Bool = { true }

        let firstValue = cache.action(featureEnabled: true, messageDirectory: dirA, hostHandler: nil, isSessionValid: valid)
        let first = try #require(firstValue)
        let hitValue = cache.action(featureEnabled: true, messageDirectory: dirA, hostHandler: nil, isSessionValid: valid)
        let hit = try #require(hitValue)
        #expect(first == hit)

        // Directory change (cache miss) MUST produce a distinct UUID so Equatable views do not keep the stale directory.
        let missValue = cache.action(featureEnabled: true, messageDirectory: dirB, hostHandler: nil, isSessionValid: valid)
        let miss = try #require(missValue)
        #expect(first != miss)

        // Feature disabled returns nil, and re-enabling generates a fresh UUID.
        let disabledValue = cache.action(featureEnabled: false, messageDirectory: dirB, hostHandler: nil, isSessionValid: valid)
        #expect(disabledValue == nil)
        let reenabledValue = cache.action(featureEnabled: true, messageDirectory: dirB, hostHandler: nil, isSessionValid: valid)
        let reenabled = try #require(reenabledValue)
        #expect(reenabled != miss)
    }

    // MARK: - 3. Deferred Quote Rendering (P2-2) & Presentation-Scoped Block Cache (P0-3)

    @Test func quoteCopyDefersRenderingAndRejectsUnpermittedRepliesBeforeMenuAttachment() {
        #expect(!LioQuoteCopy.hasMenuCandidate(nil))
        #expect(!LioQuoteCopy.hasMenuCandidate("   \n\t "))
        #expect(LioQuoteCopy.hasMenuCandidate("**Morning:** Walk by the lake."))

        // P2-2: LioPublicDisplay-rejected text must hide Copy / Make a card menu items upfront.
        #expect(!LioQuoteCopy.hasMenuCandidate("Checking https://restapi.amap.com/v3/weather"))
        #expect(!LioQuoteCopy.hasMenuCandidate("Calling Amap now."))
        #expect(!LioQuoteCopy.hasMenuCandidate("Debug run_id: 12345"))

        #expect(LioQuoteCopy.renderableText("**Morning:** Walk by the lake.") == "Morning: Walk by the lake.")
        #expect(LioQuoteCopy.renderableText("Checking https://restapi.amap.com/v3/weather") == nil)
    }

    @Test func explorationMarkdownBlockCacheIsolatesPresentationsAndClearsOnReset() {
        let accountACache = LioReplyMarkdownBlockCache(capacity: 2)
        let accountBCache = LioReplyMarkdownBlockCache(capacity: 2)

        let secretReply = "# Day 1\n\nPrivate Beijing itinerary for account A."
        let first = accountACache.blocks(for: secretReply)
        #expect(first != nil && !(first?.isEmpty ?? true))
        #expect(accountACache.parseCount == 1 && accountACache.hitCount == 0 && accountACache.entryCount == 1)

        // Same presentation hits cache.
        let second = accountACache.blocks(for: secretReply)
        #expect(second == first)
        #expect(accountACache.parseCount == 1 && accountACache.hitCount == 1)

        // Separate presentation / switched account has zero cached plaintext from account A.
        #expect(accountBCache.entryCount == 0 && accountBCache.parseCount == 0 && accountBCache.hitCount == 0)

        // Rejected replies are also cached inside the presentation and evicted at capacity.
        #expect(accountACache.blocks(for: "Calling Amap now.") == nil)
        #expect(accountACache.parseCount == 2 && accountACache.entryCount == 2)
        #expect(accountACache.blocks(for: "Take Metro Line 1.") != nil)
        #expect(accountACache.parseCount == 3 && accountACache.entryCount == 2)

        // Sign-out / disappear reset completely purges all cached plaintext entries.
        accountACache.reset()
        #expect(accountACache.entryCount == 0 && accountACache.parseCount == 0 && accountACache.hitCount == 0)
        #expect(accountACache.blocks(for: secretReply) == first)
        #expect(accountACache.parseCount == 1)
    }

    // MARK: - 4. Taxi Cache Key Full Dependency Invalidation (P1-2)

    @Test func taxiEntryCacheKeyInvalidatesOnServerPlansWithdrawnIDsStoreLivenessAndSessionState() {
        let sessionRev = UUID()
        let storeID = UUID()
        let samplePlan = LioPlanSummary(
            tripID: "trip-beijing-1",
            tripVersion: 1,
            title: "Beijing",
            startDate: "2026-12-26",
            undated: false,
            days: [.init(number: 1, date: "2026-12-26", items: [.init(id: "s1", label: "Temple of Heaven", startTime: nil, endTime: nil, fixed: nil)])]
        )
        let samplePlanV2 = LioPlanSummary(
            tripID: "trip-beijing-1",
            tripVersion: 2,
            title: "Beijing v2",
            startDate: "2026-12-26",
            undated: false,
            days: [.init(number: 1, date: "2026-12-26", items: [.init(id: "s1", label: "Summer Palace", startTime: nil, endTime: nil, fixed: nil)])]
        )

        func makeKey(
            toolsSessionCurrent: Bool = true,
            savedAvailable: Bool = true,
            liveStoreID: UUID? = storeID,
            liveStoreCurrent: Bool? = true,
            journeyAdoptedFromTripID: String? = nil,
            journeyWithdrawnTripIDs: Set<String> = [],
            journeyAccessRefused: Bool = false,
            selectedScopePlans: [LioPlanSummary]? = [samplePlan],
            serverPlans: [LioPlanSummary] = [samplePlan],
            serverMissingDetails: Set<String> = [],
            serverSelectedRead: LioServerTripPlans.SelectedRead? = .current(samplePlan)
        ) -> LioTaxiEntryCacheKey {
            LioTaxiEntryCacheKey(
                hasRelay: true,
                recentDirectory: URL(fileURLWithPath: "/tmp/taxi-recents"),
                consentID: nil,
                toolsSessionCurrent: toolsSessionCurrent,
                savedStoreID: storeID,
                savedAvailable: savedAvailable,
                savedUnreadable: false,
                savedPlans: [],
                liveStoreID: liveStoreID,
                liveStoreCurrent: liveStoreCurrent,
                hasJourneyClient: false,
                journeyOwner: nil,
                journeyStoreID: nil,
                journeyIdentity: nil,
                journeyAdoptedFromTripID: journeyAdoptedFromTripID,
                journeyWithdrawnTripIDs: journeyWithdrawnTripIDs,
                journeyAccessRefused: journeyAccessRefused,
                sessionRevision: sessionRev,
                sessionAvailable: true,
                selectedScope: nil,
                selectedScopePlans: selectedScopePlans,
                serverPlans: serverPlans,
                serverMissingDetails: serverMissingDetails,
                serverSelectedRead: serverSelectedRead
            )
        }

        let base = makeKey()
        #expect(base == makeKey())
        #expect(base != makeKey(toolsSessionCurrent: false))
        #expect(base != makeKey(savedAvailable: false))
        #expect(base != makeKey(liveStoreID: UUID()))
        #expect(base != makeKey(liveStoreCurrent: false))
        #expect(base != makeKey(journeyAdoptedFromTripID: "trip-adopted"))
        #expect(base != makeKey(journeyWithdrawnTripIDs: ["trip-beijing-1"]))
        #expect(base != makeKey(journeyAccessRefused: true))
        #expect(base != makeKey(selectedScopePlans: [samplePlanV2]))
        #expect(base != makeKey(serverPlans: [samplePlanV2]))
        #expect(base != makeKey(serverMissingDetails: ["trip-beijing-1"]))
        #expect(base != makeKey(serverSelectedRead: .withdrawn))
    }

    // MARK: - 5. Streaming Scroll Throttle (<= 12Hz, deinit cancel) & 0–64pt User Interaction Pause (P1-3, P2-3)

    @Test func scrollFollowStatePausesAutoScrollDuringUserInteractionInsideBottomBand() {
        var state = LioScrollFollowState()
        #expect(state.isFollowing && state.isNearBottom && state.shouldAutoScroll)

        // Finger touches down inside 0–64pt band: immediately pauses auto-scroll without waiting to cross 64pt.
        state.setUserInteracting(true)
        #expect(state.isFollowing)
        #expect(state.isUserInteracting)
        #expect(!state.shouldAutoScroll)

        // If user dragged up even slightly inside 0–64pt and lifted finger, userScrolledUp detaches cleanly.
        state.userScrolledUp()
        state.setUserInteracting(false)
        #expect(!state.isFollowing && !state.shouldAutoScroll)

        // Scrolling back to bottom re-engages auto-follow cleanly.
        state.updateScrollGeometry(distanceFromBottom: 0, allowDetach: false)
        #expect(state.isFollowing && state.shouldAutoScroll)

        // jumpToBottom() and reset() clear any interaction pause too.
        state.setUserInteracting(true)
        #expect(!state.shouldAutoScroll)
        state.jumpToBottom()
        #expect(state.shouldAutoScroll)
    }

    @Test func scrollToBottomThrottleCapsRateAt12HzCoalescesTrailingCancelsOnDetachAndDeinit() async throws {
        #expect(LioScrollToBottomThrottle.defaultMinimumInterval >= .milliseconds(84))
        #expect(LioStreamingMarkdown.streamingMarkdownReparseInterval >= .milliseconds(100))

        var clock = ContinuousClock.now
        let throttle = LioScrollToBottomThrottle(
            minimumInterval: .milliseconds(85),
            autoSchedule: false,
            now: { clock }
        )

        var labels: [String] = []
        throttle.request { labels.append("chunk-1") }
        #expect(labels == ["chunk-1"])
        #expect(!throttle.hasPendingScroll)

        for i in 2...5 {
            clock = clock.advanced(by: .milliseconds(20))
            throttle.request { labels.append("chunk-\(i)") }
        }
        #expect(labels == ["chunk-1"])
        #expect(throttle.hasPendingScroll)
        #expect(!throttle.flushIfDue())

        clock = clock.advanced(by: .milliseconds(5))
        #expect(throttle.flushIfDue())
        #expect(labels == ["chunk-1", "chunk-5"])
        #expect(!throttle.hasPendingScroll)

        clock = clock.advanced(by: .milliseconds(10))
        throttle.request { labels.append("should-be-cancelled") }
        #expect(throttle.hasPendingScroll)
        throttle.cancel()
        #expect(!throttle.hasPendingScroll)
        clock = clock.advanced(by: .milliseconds(100))
        #expect(!throttle.flushIfDue())
        #expect(labels == ["chunk-1", "chunk-5"])

        throttle.request { labels.append("burst") }
        clock = clock.advanced(by: .milliseconds(10))
        throttle.request { labels.append("queued") }
        throttle.request(immediate: true) { labels.append("final") }
        #expect(labels == ["chunk-1", "chunk-5", "burst", "final"])
        #expect(!throttle.hasPendingScroll)

        // P2-3: deinit cancels any scheduled trailing-edge task so a released throttle never fires late.
        var firedAfterDeinit = false
        do {
            let ephemeral = LioScrollToBottomThrottle(minimumInterval: .milliseconds(40), autoSchedule: true)
            ephemeral.request {}
            ephemeral.request { firedAfterDeinit = true }
            #expect(ephemeral.hasPendingScroll)
        }
        try await Task.sleep(for: .milliseconds(80))
        #expect(!firedAfterDeinit)
    }

    // MARK: - 6. Continuity 1.5s Debounce, Invalidate, LeaveBlank Fence & Background Sync Fallback (P0-1)

    @Test func continuityUses1500msDefaultDebounceAndCoalescesAsyncWritesWithoutDroppingFinalDraft() async throws {
        #expect(LioChatContinuity.draftDebounceDuration == .milliseconds(1500))

        actor Recorder {
            var payloads: [Data] = []
            var offMainThreadCount = 0
            var shouldFail = false
            func setFail(_ value: Bool) { shouldFail = value }
            func record(_ data: Data) async throws {
                if LioPerfPrATests.isRunningOffMainThread() { offMainThreadCount += 1 }
                try await Task.sleep(for: .milliseconds(15))
                if shouldFail { throw RecoveryError.persistenceUnknown }
                payloads.append(data)
            }
        }

        let recorder = Recorder()
        let chatID = Data("async-chat".utf8)
        let continuity = LioChatContinuity(draftDebounce: .milliseconds(40))
        continuity.selectedID = chatID
        continuity.bindAsyncPositionWriter { bytes in
            try await recorder.record(bytes)
        }

        continuity.updateDraft("a", for: chatID)
        continuity.updateDraft("ab", for: chatID)
        continuity.updateDraft("abc final", for: chatID)
        await continuity.awaitPendingPositionWrites()

        let writes = await recorder.payloads
        #expect(writes.count == 1)
        let restored = LioChatContinuity()
        try restored.restorePosition(try #require(writes.last))
        #expect(restored.draft == "abc final")
        #expect(await recorder.offMainThreadCount >= 1)

        continuity.updateDraft("flush before background", for: chatID)
        continuity.flushPosition()
        await continuity.awaitPendingPositionWrites()
        let afterFlush = LioChatContinuity()
        try afterFlush.restorePosition(try #require(await recorder.payloads.last))
        #expect(afterFlush.draft == "flush before background")

        await recorder.setFail(true)
        continuity.updateDraft("retry me", for: chatID)
        continuity.flushPosition()
        await continuity.awaitPendingPositionWrites()
        #expect(continuity.positionIssue != nil)

        await recorder.setFail(false)
        continuity.retryKeepingPosition()
        await continuity.awaitPendingPositionWrites()
        #expect(continuity.positionIssue == nil)
        let afterRetry = LioChatContinuity()
        try afterRetry.restorePosition(try #require(await recorder.payloads.last))
        #expect(afterRetry.draft == "retry me")
    }

    @Test func continuityInvalidateCancelsPendingAndInFlightWritesAndLeaveBlankSupersedesAsyncSaves() async throws {
        actor WriteGate {
            private var entered: CheckedContinuation<Void, Never>?
            private var release: CheckedContinuation<Void, Never>?
            private var didEnter = false
            private var didRelease = false
            var completedAsyncPayloads: [Data] = []

            func waitForEntry() async {
                if didEnter { return }
                await withCheckedContinuation { entered = $0 }
            }

            func pauseAndRecord(_ data: Data) async throws {
                didEnter = true
                entered?.resume()
                entered = nil
                if !didRelease {
                    await withCheckedContinuation { release = $0 }
                }
                try Task.checkCancellation()
                completedAsyncPayloads.append(data)
            }

            func resume() {
                didRelease = true
                release?.resume()
                release = nil
            }
        }

        // 1. invalidate() cancels pending debounce + in-flight async write and detaches writer.
        let gate1 = WriteGate()
        let chatID = Data("inv-chat".utf8)
        let c1 = LioChatContinuity(draftDebounce: .milliseconds(30))
        c1.selectedID = chatID
        c1.bindAsyncPositionWriter { bytes in
            try await gate1.pauseAndRecord(bytes)
        }
        c1.updateDraft("unsent before signout", for: chatID)
        c1.flushPosition()
        await gate1.waitForEntry()
        c1.invalidate()
        #expect(!c1.hasPendingPositionWork)
        await gate1.resume()
        await c1.awaitPendingPositionWrites()
        #expect(await gate1.completedAsyncPayloads.isEmpty)

        // 2. leaveBlank cancels pending debounce + in-flight async write and commits synchronously.
        let gate2 = WriteGate()
        let blankID = Data("blank-chat".utf8)
        let targetID = Data("target-chat".utf8)
        let c2 = LioChatContinuity(draftDebounce: .milliseconds(30))
        c2.blankIDs = [blankID]
        c2.selectedID = blankID
        var syncWrites: [Data] = []
        c2.bindAsyncPositionWriter(
            { bytes in try await gate2.pauseAndRecord(bytes) },
            synchronousFallback: { bytes in syncWrites.append(bytes) }
        )
        c2.updateDraft("draft before leaving blank", for: blankID)
        c2.flushPosition()
        await gate2.waitForEntry()

        try c2.leaveBlank(blankID, for: targetID)
        #expect(syncWrites.count == 1)
        #expect(c2.selectedID == targetID)
        #expect(c2.positionIssue == nil)

        await gate2.resume()
        await c2.awaitPendingPositionWrites()
        #expect(await gate2.completedAsyncPayloads.isEmpty)

        // 3. flushPositionSynchronouslyIfNeeded commits pending debounced draft immediately via fallback.
        c2.updateDraft("background expiration draft", for: targetID)
        #expect(c2.hasPendingPositionWork)
        c2.flushPositionSynchronouslyIfNeeded()
        #expect(!c2.hasPendingPositionWork)
        #expect(syncWrites.count == 2)
        let afterFallback = LioChatContinuity()
        try afterFallback.restorePosition(try #require(syncWrites.last))
        #expect(afterFallback.draft == "background expiration draft")
    }

    // MARK: - 7. Source-Level PR-A + R1 Architectural Guards

    @Test func prAArchitecturalGuardsHoldWithoutRegressingPR3682() throws {
        let home = try loadSource("LioHome.swift")
        let quoteMenu = try loadSource("Redesign/LioQuoteCardMenu.swift")
        let replyBlocks = try loadSource("LioReplyTextBlocks.swift")
        let explorationReply = try loadSource("LioExplorationReplyView.swift")

        // Typing state lives in LioComposerView, not on LioHome.
        #expect(home.contains("struct LioComposerView: View"))
        #expect(home.contains("private struct LioTurnRow<"))
        #expect(!home.contains("simultaneousGesture(DragGesture"))
        #expect(home.contains("onScrollGeometryChange(for: Bool.self)"))
        #expect(!home.contains("onScrollGeometryChange(for: CGFloat.self)"))
        #expect(!home.contains("AnyView($0.environment(\\.lioMemorySuggestions"))
        #expect(home.contains("LioStatusBarSoftener()"))

        // P0-1: background transition uses beginBackgroundTask + synchronous expiration fallback.
        #expect(home.contains("beginBackgroundTask(withName: \"LioChatPositionFlush\")"))
        #expect(home.contains("flushPositionSynchronouslyIfNeeded()"))

        // P0-3: no process-wide singleton cache; presentation-scoped via Environment and reset on disappear.
        #expect(!replyBlocks.contains("static let shared"))
        #expect(!explorationReply.contains("LioReplyMarkdownBlockCache.shared"))
        #expect(home.contains("replyMarkdownBlockCache = LioReplyMarkdownBlockCache()"))
        #expect(home.contains(".environment(\\.lioReplyMarkdownBlockCache, replyMarkdownBlockCache)"))
        #expect(home.contains("replyMarkdownBlockCache.reset()"))

        // P1-1: unconditional sessionRevision, dynamic router, no savePhraseBuiltinID collision.
        #expect(home.contains("sessionRevision: session?.revision,"))
        #expect(!home.contains("savePhraseBuiltinID"))
        #expect(home.contains("LioTurnActionRouter"))

        // P1-3: immediate pause on .interacting + iOS 17 native scroll detach fallback.
        #expect(home.contains("newPhase == .interacting"))
        #expect(home.contains("LioLegacyScrollDetachObserver"))

        // P2-1: relay cache bypassed when sessionRevision == nil.
        #expect(home.contains("let canCache = relay == nil || sessionRevision != nil"))

        // P2-3: LioComposerView reconciles externalTextRevision on initial mount and onAppear.
        #expect(home.contains(".onChange(of: state.externalTextRevision, initial: true)"))

        // Build 109 `.listening` isolation: LioHome.body / floatingControls / motionPortraitState
        // must NEVER observe `composerState.isComposerFocused` directly; only LioMotionPortraitView reads it.
        #expect(!home.contains("composerState.isComposerFocused"))
        #expect(home.contains("composerState: composerState"))
        #expect(home.contains("state.setFocused("))

        // LioQuoteCardMenu.body must never invoke LioReplyMarkdown.render directly.
        let bodyStart = try #require(quoteMenu.range(of: "func body(content: Content) -> some View {"))
        let bodySlice = String(quoteMenu[bodyStart.lowerBound...])
        #expect(!bodySlice.contains("LioReplyMarkdown.render"))
    }
}
