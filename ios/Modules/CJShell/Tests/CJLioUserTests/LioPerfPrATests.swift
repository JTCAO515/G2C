import CJMessageClient
import CJMessageHTTP
import Foundation
import Observation
import Testing
@testable import CJLioUser

/// PR-A performance regression and correctness suite:
/// 1. `LioComposerDraftState` typing isolation (zero Observation invalidations on keystrokes) & `LioComposerTripSyncKey` tab independence.
/// 2. `LioTurn` `Equatable` + `LioConversation` differential timeline updates + `LioTurnRowCoreProps` historical-turn skip invariant.
/// 3. `LioQuoteCopy` deferred rendering & `LioReplyMarkdownBlockCache` hit/eviction correctness.
/// 4. `LioScrollToBottomThrottle` <= 12Hz coalescing & cancel-on-detach anti-hijack.
/// 5. `LioChatContinuity` 1.5s debounce & async background-actor write serialization/coalescing/recovery.
/// 6. Source-level guards ensuring `LioHome` stays decoupled from typing state, `simultaneousGesture(DragGesture)`,
///    `CGFloat.self` scroll geometry, per-render `AnyView`, and `LioQuoteCardMenu.body` Markdown parsing,
///    while preserving PR #3682's `LioStatusBarSoftener`.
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

        // Focus/dismiss/attachments/bounce helpers remain deterministic.
        let beforeFocus = state.focusRequest
        state.requestFocus()
        #expect(state.focusRequest == beforeFocus + 1)

        let beforeDismiss = state.dismissFocusRequest
        state.dismissKeyboard()
        #expect(state.dismissFocusRequest == beforeDismiss + 1)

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

    // MARK: - 2. LioTurn Equatable, Differential Timeline Updates & LioTurnRowCoreProps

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

    @Test func turnRowCorePropsStayEqualForUnchangedHistoricalTurns() {
        let turn1 = LioTurn(
            question: LioQuestion(messageID: "q-1", text: "Where to eat in Beijing?", language: .english),
            status: .finished,
            answer: "Try roast duck near Qianmen.",
            fromTimeline: true
        )
        let saveAction = LioSavePhraseAction(id: UUID()) { _ in true }
        func makeProps(turn: LioTurn, entering: LioTurnEntranceMask = [], paused: Bool = false) -> LioTurnRowCoreProps {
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
                bodyCompleted: true,
                isPaused: paused,
                presentationActive: true,
                isSceneActive: true,
                sessionRevision: nil,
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

        // Mutating any turn-specific state breaks equality so SwiftUI refreshes that row.
        #expect(baseline != makeProps(turn: turn1, entering: [.answer]))
        #expect(baseline != makeProps(turn: turn1, paused: true))
        var editedTurn = turn1
        editedTurn.answer = "Updated answer."
        #expect(baseline != makeProps(turn: editedTurn))
    }

    // MARK: - 3. Deferred Quote Rendering & Exploration Markdown Block Cache

    @Test func quoteCopyDefersRenderingAndFiltersUnpermittedText() {
        #expect(!LioQuoteCopy.hasMenuCandidate(nil))
        #expect(!LioQuoteCopy.hasMenuCandidate("   \n\t "))
        #expect(LioQuoteCopy.hasMenuCandidate("**Morning:** Walk by the lake."))

        #expect(LioQuoteCopy.renderableText("**Morning:** Walk by the lake.") == "Morning: Walk by the lake.")
        #expect(LioQuoteCopy.renderableText("Checking https://restapi.amap.com/v3/weather") == nil)
    }

    @Test func explorationMarkdownBlockCacheCachesRenderedAndRejectedResultsWithBoundedCapacity() {
        let cache = LioReplyMarkdownBlockCache(capacity: 2)
        let first = cache.blocks(for: "# Day 1\n\nVisit the Temple of Heaven.")
        #expect(first != nil && !(first?.isEmpty ?? true))
        #expect(cache.parseCount == 1 && cache.hitCount == 0)

        let second = cache.blocks(for: "# Day 1\n\nVisit the Temple of Heaven.")
        #expect(second == first)
        #expect(cache.parseCount == 1 && cache.hitCount == 1)

        // Rejected replies are also cached so display-guard failures do not re-parse repeatedly.
        #expect(cache.blocks(for: "Calling Amap now.") == nil)
        #expect(cache.parseCount == 2 && cache.hitCount == 1)
        #expect(cache.blocks(for: "Calling Amap now.") == nil)
        #expect(cache.parseCount == 2 && cache.hitCount == 2)

        // Inserting a third entry evicts the oldest entry cleanly.
        #expect(cache.blocks(for: "Take Metro Line 1.") != nil)
        #expect(cache.parseCount == 3)
        #expect(cache.blocks(for: "# Day 1\n\nVisit the Temple of Heaven.") == first)
        #expect(cache.parseCount == 4)
    }

    // MARK: - 4. Streaming Scroll Throttle (<= 12Hz) & Markdown Reparse Interval

    @Test func scrollToBottomThrottleCapsRateAt12HzCoalescesTrailingAndCancelsOnDetach() {
        #expect(LioScrollToBottomThrottle.defaultMinimumInterval >= .milliseconds(84))
        #expect(LioStreamingMarkdown.streamingMarkdownReparseInterval >= .milliseconds(100))

        var clock = ContinuousClock.now
        let throttle = LioScrollToBottomThrottle(
            minimumInterval: .milliseconds(85),
            autoSchedule: false,
            now: { clock }
        )

        var labels: [String] = []
        // First streaming request executes immediately (leading edge).
        throttle.request { labels.append("chunk-1") }
        #expect(labels == ["chunk-1"])
        #expect(!throttle.hasPendingScroll)

        // Burst of 50Hz updates inside 85ms coalesces into a single pending trailing action.
        for i in 2...5 {
            clock = clock.advanced(by: .milliseconds(20))
            throttle.request { labels.append("chunk-\(i)") }
        }
        #expect(labels == ["chunk-1"])
        #expect(throttle.hasPendingScroll)
        #expect(!throttle.flushIfDue())

        // Once 85ms elapsed, trailing edge fires once with the latest action.
        clock = clock.advanced(by: .milliseconds(5))
        #expect(throttle.flushIfDue())
        #expect(labels == ["chunk-1", "chunk-5"])
        #expect(!throttle.hasPendingScroll)

        // Detach cancels any pending trailing scroll so scroll hijack cannot occur.
        clock = clock.advanced(by: .milliseconds(10))
        throttle.request { labels.append("should-be-cancelled") }
        #expect(throttle.hasPendingScroll)
        throttle.cancel()
        #expect(!throttle.hasPendingScroll)
        clock = clock.advanced(by: .milliseconds(100))
        #expect(!throttle.flushIfDue())
        #expect(labels == ["chunk-1", "chunk-5"])

        // Immediate mode (e.g., finished/jump-to-bottom) bypasses the window and runs right away.
        throttle.request { labels.append("burst") }
        clock = clock.advanced(by: .milliseconds(10))
        throttle.request { labels.append("queued") }
        throttle.request(immediate: true) { labels.append("final") }
        #expect(labels == ["chunk-1", "chunk-5", "burst", "final"])
        #expect(!throttle.hasPendingScroll)
    }

    // MARK: - 5. Continuity 1.5s Debounce & Async Serial Background Writer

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

        // Rapid typing debounces and writes the final draft on background executor.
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

        // Immediate flush (e.g., backgrounding or tab switch) persists pending draft right away.
        continuity.updateDraft("flush before background", for: chatID)
        continuity.flushPosition()
        await continuity.awaitPendingPositionWrites()
        let afterFlush = LioChatContinuity()
        try afterFlush.restorePosition(try #require(await recorder.payloads.last))
        #expect(afterFlush.draft == "flush before background")

        // Async failure surfaces positionIssue and retry recovers cleanly.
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

    // MARK: - 6. Source-Level PR-A Architectural Guards

    @Test func prAArchitecturalGuardsHoldWithoutRegressingPR3682() throws {
        let home = try loadSource("LioHome.swift")
        let quoteMenu = try loadSource("Redesign/LioQuoteCardMenu.swift")

        // Typing state lives in LioComposerView, not on LioHome.
        #expect(home.contains("struct LioComposerView: View"))
        #expect(home.contains("private struct LioTurnRow<"))
        #expect(!home.contains("simultaneousGesture(DragGesture"))
        #expect(home.contains("onScrollGeometryChange(for: Bool.self)"))
        #expect(!home.contains("onScrollGeometryChange(for: CGFloat.self)"))
        #expect(!home.contains("AnyView($0.environment(\\.lioMemorySuggestions"))
        #expect(home.contains("LioStatusBarSoftener()"))

        // LioQuoteCardMenu.body must never invoke LioReplyMarkdown.render directly.
        let bodyStart = try #require(quoteMenu.range(of: "func body(content: Content) -> some View {"))
        let bodySlice = String(quoteMenu[bodyStart.lowerBound...])
        #expect(!bodySlice.contains("LioReplyMarkdown.render"))
    }
}
