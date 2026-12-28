import CJMessageHTTP
import CoreGraphics
import CryptoKit
import Foundation
import Observation
import Testing
@testable import CJLioUser
#if os(iOS)
import SwiftUI
import UIKit
#endif

/// Build 109 Option A — WS-5 Automated Performance Gate Suite:
/// 1. 【P0】PR #3694 typing regression fix: zero `AVPlayer` decoding & zero `repeatForever` breathing ring
///    in `.listening` or `isTyping == true`; 2 pre-decoded static `.listening` frames with discrete one-shot
///    140ms focus nod + single blink after 2.5s stillness; smooth resume when leaving input mode.
/// 2. `LioHome` monolith decomposition: keystrokes invalidate zero historical turns / navigation / parent
///    state; streaming chunks (~40ms batcher) converge into minimal live-bubble updates without invalidating
///    `stableTurns` or `motionPortraitServerState`.
/// 3. Zero main-thread synchronous disk I/O / JSON encoding on hot typing, send, draft, and tab-switch paths
///    (`LioChatContinuity`, `LocalSupportDraft`, `LioTripHomeModel`, `LioReturnHotelModel`, `LioMyCardsModel`, `LioTimingLog`).
/// 4. Glass / shadow slimming & zero-redraw floating 3-tab capsule + independent Lio bubble preservation.
@Suite(.serialized) @MainActor
struct LioWS5TypingTabPerfGateTests {
    private nonisolated static var shellRoot: URL {
        URL(fileURLWithPath: #filePath)
            .deletingLastPathComponent()
            .deletingLastPathComponent()
            .deletingLastPathComponent()
    }

    private nonisolated static var sourcesRoot: URL {
        shellRoot.appendingPathComponent("Sources/CJLioUser")
    }

    private nonisolated func loadSource(_ relativePath: String) throws -> String {
        try String(contentsOf: Self.sourcesRoot.appendingPathComponent(relativePath), encoding: .utf8)
    }

    private nonisolated static func isRunningOffMainThread() -> Bool {
        !Thread.isMainThread
    }

    // MARK: - 1. P0 Typing Video & repeatForever Regression Gate + 2 Pre-Decoded Static .listening Frames

    @Test func typingAndListeningStrictlyForbidVideoPlaybackAndRepeatForeverBreathing() {
        #expect(!LioMotionPortraitState.listening.playsVideo)
        #expect(!LioMotionPortraitState.idle.playsVideo)
        #expect(LioMotionPortraitState.thinking.playsVideo)
        #expect(LioMotionPortraitState.searching.playsVideo)
        #expect(LioMotionPortraitState.speaking.playsVideo)

        for state in LioMotionPortraitState.allCases {
            // Input mode (`isTyping: true`) ALWAYS forbids AVPlayer video & repeatForever breathing across all 5 states.
            #expect(!LioMotionPortraitState.shouldPlayVideo(
                state: state,
                enabled: true,
                reduceMotion: false,
                isSceneActive: true,
                settingsOpen: false,
                sessionSuspended: false,
                isChatTabVisible: true,
                isOnScreen: true,
                isTyping: true,
                isOccluded: false
            ), "AVPlayer must never run while isTyping == true for state .\(state.rawValue)")

            #expect(!LioMotionPortraitMetrics.shouldAnimateBreathingRing(
                state: state,
                reduceMotion: false,
                isSceneActive: true,
                settingsOpen: false,
                sessionSuspended: false,
                isChatTabVisible: true,
                isOnScreen: true,
                isOccluded: false,
                isTyping: true
            ), "repeatForever breathing ring must never animate while isTyping == true for .\(state.rawValue)")
        }

        // Even when software keyboard notification is absent (e.g. hardware keyboard, `isTyping: false`),
        // `.listening` still runs ZERO video and ZERO repeatForever breathing animation.
        #expect(!LioMotionPortraitState.shouldPlayVideo(
            state: .listening,
            enabled: true,
            reduceMotion: false,
            isSceneActive: true,
            settingsOpen: false,
            sessionSuspended: false,
            isTyping: false
        ))
        #expect(!LioMotionPortraitMetrics.shouldAnimateBreathingRing(
            state: .listening,
            reduceMotion: false,
            isSceneActive: true,
            settingsOpen: false,
            sessionSuspended: false,
            isChatTabVisible: true,
            isOnScreen: true,
            isOccluded: false,
            isTyping: false
        ))

        // Leaving input mode smoothly resumes normal state loop for server active states.
        for active in [LioMotionPortraitState.thinking, .searching, .speaking] {
            #expect(LioMotionPortraitState.shouldPlayVideo(
                state: active,
                enabled: true,
                reduceMotion: false,
                isSceneActive: true,
                settingsOpen: false,
                sessionSuspended: false,
                isTyping: false
            ))
            #expect(LioMotionPortraitMetrics.shouldAnimateBreathingRing(
                state: active,
                reduceMotion: false,
                isSceneActive: true,
                settingsOpen: false,
                sessionSuspended: false,
                isChatTabVisible: true,
                isOnScreen: true,
                isOccluded: false,
                isTyping: false
            ))
        }
    }

    @Test func listeningMicroMotionPerformsOneShot140msNodAndSingleDiscreteBlinkAfter2500msStillness() async throws {
        #expect(LioListeningMicroMotionMetrics.nodDuration == .milliseconds(140))
        #expect(LioListeningMicroMotionMetrics.idleBeforeBlinkDelay == .milliseconds(2500))
        #expect(LioListeningMicroMotionMetrics.blinkDuration == .milliseconds(130))

        // Deterministic fake clock + sleep recorder.
        @MainActor
        final class FakeScheduler {
            var now = ContinuousClock.now
            var requestedSleeps: [Duration] = []
            var pendingSleeps: [(Duration, CheckedContinuation<Void, any Error>)] = []

            func sleep(_ duration: Duration) async throws {
                requestedSleeps.append(duration)
                try await withTaskCancellationHandler {
                    try await withCheckedThrowingContinuation { continuation in
                        pendingSleeps.append((duration, continuation))
                    }
                } onCancel: {
                    Task { @MainActor in
                        let waiting = self.pendingSleeps
                        self.pendingSleeps.removeAll()
                        for (_, cont) in waiting {
                            cont.resume(throwing: CancellationError())
                        }
                    }
                }
            }

            func advanceNextSleep() async {
                for _ in 0..<20 where pendingSleeps.isEmpty {
                    await Task.yield()
                }
                guard !pendingSleeps.isEmpty else { return }
                let (duration, cont) = pendingSleeps.removeFirst()
                now = now.advanced(by: duration)
                cont.resume()
                for _ in 0..<5 { await Task.yield() }
            }
        }

        let scheduler = FakeScheduler()
        var lastKeystroke: ContinuousClock.Instant? = nil
        let controller = LioListeningMicroMotionController(
            now: { scheduler.now },
            sleep: { try await scheduler.sleep($0) }
        )

        // 1. Focus enter triggers ONE 140ms nod (70ms down + 70ms return).
        controller.updateListening(active: true, reduceMotion: false, lastKeystrokeAt: { lastKeystroke })
        for _ in 0..<10 where !controller.isNodding { await Task.yield() }
        #expect(controller.isActive)
        #expect(controller.isNodding)
        #expect(controller.nodCount == 1)
        #expect(controller.activeFrame == .resting)
        #expect(controller.blinkCount == 0)

        await scheduler.advanceNextSleep() // 70ms half nod completes
        #expect(!controller.isNodding)
        await scheduler.advanceNextSleep() // second 70ms half nod completes

        // 2. User types at t=1.5s: lazy stillness check extends blink wait by 1.5s without task churn per keystroke.
        lastKeystroke = scheduler.now.advanced(by: .milliseconds(1500))
        await scheduler.advanceNextSleep() // initial 2.5s sleep wakes, sees keystroke at 1.5s -> sleeps remaining 1.5s
        #expect(controller.activeFrame == .resting)
        #expect(controller.blinkCount == 0)

        // 3. After full 2.5s of stillness since last keystroke, fires ONE discrete single blink.
        await scheduler.advanceNextSleep() // remaining 1.5s sleep completes -> blink!
        #expect(controller.activeFrame == .blink)
        #expect(controller.blinkCount == 1)

        // 4. Blink ends after 130ms, returns to `.resting`, and TERMINATES (zero infinite loop!).
        await scheduler.advanceNextSleep()
        #expect(controller.activeFrame == .resting)
        #expect(controller.blinkCount == 1)
        #expect(controller.nodCount == 1)
        #expect(scheduler.pendingSleeps.isEmpty, "Discrete blink must terminate without looping")

        // 5. Reduce Motion suppresses nod and blink entirely.
        controller.updateListening(active: false, reduceMotion: false)
        controller.updateListening(active: true, reduceMotion: true)
        for _ in 0..<5 { await Task.yield() }
        #expect(!controller.isNodding)
        #expect(controller.activeFrame == .resting)
        #expect(controller.nodCount == 1)
        #expect(controller.blinkCount == 1)
        #expect(scheduler.pendingSleeps.isEmpty)
    }

    @Test nonisolated func twoPreDecodedStaticListeningFramesDecodeOffMainThreadAndMatchTargetResolution() async throws {
        let stillURL = try #require(LioMotionPortraitState.listening.stillURL)
        let videoURL = try #require(LioMotionPortraitState.listening.videoURL)
        let targetSide = LioPortraitDownsampler.targetPixelSide(pointSize: LioMotionPortraitMetrics.diameter, displayScale: 3)
        #expect(targetSide == 216)

        let decodedOffMain: (LioListeningStaticFrameDecoder.DecodedPair?, Bool) = await Task.detached(priority: .utility) {
            let offMain = Self.isRunningOffMainThread()
            let pair = await LioListeningStaticFrameDecoder.decodeListeningPair(
                stillURL: stillURL,
                videoURL: videoURL,
                targetPixelSide: targetSide
            )
            return (pair, offMain)
        }.value

        #expect(decodedOffMain.1, "Static listening frame pre-decoding must run off @MainActor")
        let pair = try #require(decodedOffMain.0)
        #expect(pair.resting.width == targetSide && pair.resting.height == targetSide)
        #expect(pair.blink.width == targetSide && pair.blink.height == targetSide)

        // Verify Frame 0 (resting eyes open) and Frame 1 (blink eyes closed) are genuinely distinct bitmaps.
        func digest(_ image: CGImage) -> Data? {
            guard let data = image.dataProvider?.data as Data? else { return nil }
            return Data(SHA256.hash(data: data))
        }
        let restingDigest = try #require(digest(pair.resting))
        let blinkDigest = try #require(digest(pair.blink))
        #expect(restingDigest != blinkDigest, "Pre-decoded blink frame must differ from resting still frame")
    }

    // MARK: - 2. Composer Keystroke Isolation & Monolith Breakdown + Streaming Chunk Batching

    @Test func composerStoreKeystrokesEmitZeroObservationInvalidationsAcrossHistoryLiveBubbleAndRouter() {
        let store = LioComposerStore(initialText: "")
        let conversation = LioConversation(service: .unavailable)
        let router = LioRouter(tab: .chat, toolsShown: true)

        store.setFocused(true)
        #expect(store.isComposerFocused)

        final class Invalidated: @unchecked Sendable { var fired = false }
        let hit = Invalidated()

        withObservationTracking {
            _ = store.isComposerFocused
            _ = store.externalTextRevision
            _ = store.focusRequest
            _ = store.dismissFocusRequest
            _ = store.showsAttachments
            _ = conversation.stableTurns
            _ = conversation.liveTurnStore.turn
            _ = conversation.liveTurnStore.revision
            _ = conversation.motionPortraitServerState
            _ = conversation.hasTurns
            _ = router.tab
        } onChange: {
            hit.fired = true
        }

        // Simulate 100 rapid keystrokes while focused.
        var typed = ""
        for i in 0..<100 {
            typed.append(i.isMultiple(of: 2) ? "a" : "京")
            store.syncFromComposer(typed)
        }
        #expect(store.currentText == typed)
        #expect(store.lastKeystrokeInstant != nil)
        #expect(!hit.fired, "Keystrokes must emit ZERO Observation invalidations on history, live bubble, portrait, or router")
    }

    @Test func streamingChunkBatcherFlushesFirstTokenImmediatelyCoalescesBurstsAndFlushesLosslessly() {
        #expect(LioStreamingChunkBatcher.defaultBatchInterval >= .milliseconds(33))
        #expect(LioStreamingChunkBatcher.defaultBatchInterval <= .milliseconds(50))

        var clock = ContinuousClock.now
        var emitted: [String] = []
        let batcher = LioStreamingChunkBatcher(
            batchInterval: .milliseconds(40),
            autoSchedule: false,
            now: { clock },
            onFlush: { emitted.append($0) }
        )

        // First token renders immediately (0ms TTFB).
        batcher.append("Hello")
        #expect(emitted == ["Hello"])
        #expect(batcher.flushCount == 1)

        // 40 rapid 2ms token bursts over 80ms coalesce into only 2 batched flushes instead of 40.
        var expected = "Hello"
        for i in 1...40 {
            clock = clock.advanced(by: .milliseconds(2))
            let token = " t\(i)"
            expected += token
            batcher.append(token)
        }
        batcher.flushImmediately()

        #expect(emitted.joined() == expected, "Batching must be 100% lossless")
        #expect(batcher.flushCount <= 4, "40 rapid chunks over 80ms must coalesce into <= 4 flushes (actual: \(batcher.flushCount))")
        #expect(!batcher.hasPendingChunks)
    }

    @Test func conversationIsolatesLiveStreamingTurnFromHistoricalStableTurnsAndCoalescesBursts() async throws {
        // Seed 2 historical settled turns via timeline snapshot, then stream 40 tokens on a 3rd turn.
        let conversationID = "lio-dialogue-55555555555555555555555555555555"
        let seedJSON: [String: Any] = [
            "version": "LIO-timeline.2",
            "conversation_id": conversationID,
            "messages": [
                ["message_id": "hist-1", "text": "Day 1?", "answer": "Forbidden City.", "status": "completed", "sources": []],
                ["message_id": "hist-2", "text": "Day 2?", "answer": "Temple of Heaven.", "status": "completed", "sources": []],
            ]
        ]
        let seedData = try JSONSerialization.data(withJSONObject: seedJSON)
        let wire = try LioTimelineWire.decodePage(seedData, for: conversationID, version: .v2)
        let seedPage = LioTimelinePage(
            turns: wire.messages.map { LioTimelineTurn($0) },
            nextBefore: wire.nextBefore,
            conversationID: wire.conversationID
        )

        let streamControl = AsyncStream<LioEvent>.makeStream()
        let service = LioService(
            updates: { _ in
                AsyncStream { continuation in
                    continuation.yield(.snapshot(seedPage))
                    continuation.finish()
                }
            },
            events: { _ in streamControl.stream }
        )

        let conversation = LioConversation(service: service, streamingBatchInterval: .milliseconds(40))
        await conversation.refreshTimeline()
        #expect(conversation.stableTurns.count == 2)
        #expect(conversation.liveTurnStore.turn == nil)

        // Send a 3rd question: goes directly into `liveTurnStore`, leaving `stableTurns` untouched!
        final class Counter: @unchecked Sendable { var count = 0 }
        let historyInvalidations = Counter()
        withObservationTracking {
            _ = conversation.stableTurns
        } onChange: {
            historyInvalidations.count += 1
        }

        #expect(conversation.send("Day 3?", language: .english))
        let pending = try #require(conversation.pending)
        #expect(conversation.stableTurns.count == 2)
        #expect(conversation.liveTurnStore.turn?.id == pending.id)
        #expect(historyInvalidations.count == 0, "Sending a new trailing turn must not invalidate historical stableTurns")

        let receiveTask = Task { await conversation.receive(pending) }

        // Yield 40 small 1-token chunks back-to-back inside a single burst.
        let beforeRevisions = conversation.liveTurnStore.revision
        for i in 1...40 {
            streamControl.continuation.yield(.text("tok\(i) "))
        }
        // Wait deterministically (under parallel test load) for the 40ms batcher to flush the burst.
        for _ in 0..<200 where conversation.liveTurnStore.turn?.answer.contains("tok40 ") != true {
            try await Task.sleep(for: .milliseconds(10))
        }

        // Live turn received all 40 tokens in far fewer than 40 Observation bumps,
        // and historical `stableTurns` received ZERO invalidations throughout the stream!
        let liveRevisionsDuringStream = conversation.liveTurnStore.revision - beforeRevisions
        #expect(liveRevisionsDuringStream >= 1)
        #expect(liveRevisionsDuringStream < 10, "40 burst tokens must coalesce into < 10 live revisions (actual: \(liveRevisionsDuringStream))")
        #expect(historyInvalidations.count == 0, "Streaming chunks must cause ZERO historical stableTurns invalidations")
        #expect(conversation.liveTurnStore.turn?.answer.contains("tok40 ") == true)

        // Finishing promotes the completed turn cleanly into `stableTurns` and clears `liveTurnStore`.
        streamControl.continuation.yield(.finished)
        streamControl.continuation.finish()
        await receiveTask.value

        #expect(conversation.liveTurnStore.turn == nil)
        #expect(conversation.stableTurns.count == 3)
        #expect(conversation.turns.count == 3)
        #expect(conversation.turns.last?.status == .finished)
        #expect(conversation.turns.last?.answer == (1...40).map { "tok\($0) " }.joined())
    }

    // MARK: - 3. Off-Main-Thread Debounced Disk I/O & JSON Encoding Gates

    @Test func chatContinuityCoalescesRapidKeystrokesIntoSingleTaskAndEncodesOffMainThread() async throws {
        actor WriteLog {
            var count = 0
            var offMainCount = 0
            var lastBytes: Data?
            func record(_ bytes: Data) {
                count += 1
                if LioWS5TypingTabPerfGateTests.isRunningOffMainThread() { offMainCount += 1 }
                lastBytes = bytes
            }
        }
        let log = WriteLog()
        let chatID = Data("ws5-chat".utf8)
        let continuity = LioChatContinuity(draftDebounce: .milliseconds(50))
        continuity.selectedID = chatID
        continuity.bindAsyncPositionWriter { bytes in
            await log.record(bytes)
        }

        // Rapid burst of 30 keystrokes reuses 1 single deadline-driven debounce task (not 30 Tasks!).
        for i in 1...30 {
            continuity.updateDraft("Beijing draft \(i)", for: chatID)
        }
        #expect(continuity.scheduledDebounceTaskCount == 1, "Rapid typing must reuse 1 debounce task instead of spawning 30")

        await continuity.awaitPendingPositionWrites()
        #expect(await log.count == 1)
        #expect(await log.offMainCount == 1)

        let restored = LioChatContinuity()
        try restored.restorePosition(try #require(await log.lastBytes))
        #expect(restored.draft == "Beijing draft 30")
    }

    @Test func localSupportDraftDebouncesRapidEditsOffMainThreadAndClearCancelsPendingSave() async throws {
        actor AsyncMockStore {
            var stored: String? = "Initial"
            var saveCount = 0
            var clearCount = 0
            var offMainOps = 0

            func load() -> String? {
                if LioWS5TypingTabPerfGateTests.isRunningOffMainThread() { offMainOps += 1 }
                return stored
            }

            func save(_ text: String) {
                saveCount += 1
                if LioWS5TypingTabPerfGateTests.isRunningOffMainThread() { offMainOps += 1 }
                stored = text
            }

            func clear() {
                clearCount += 1
                if LioWS5TypingTabPerfGateTests.isRunningOffMainThread() { offMainOps += 1 }
                stored = nil
            }
        }

        let mock = AsyncMockStore()
        let storage = LocalSupportDraftStorage(
            load: { nil },
            save: { _ in },
            clear: {},
            loadAsync: { await Task.detached { await mock.load() }.value },
            saveAsync: { value in await Task.detached { await mock.save(value) }.value },
            clearAsync: { await Task.detached { await mock.clear() }.value }
        )

        let draft = LocalSupportDraft(storage: storage, saveDebounce: .milliseconds(400))
        await draft.loadAsync()
        #expect(draft.canEdit)
        #expect(draft.text == "Initial")

        // 25 rapid keystrokes coalesce into 1 single off-main-thread write!
        for i in 1...25 {
            draft.edit("Need help at Gate \(i)")
        }
        #expect(draft.text == "Need help at Gate 25")
        await draft.awaitPendingOperations()
        #expect(await mock.saveCount == 1)
        #expect(await mock.stored == "Need help at Gate 25")

        // Edit followed immediately by `clear()` cancels debounced save and never resurrects stale text.
        draft.edit("Pending unsaved edit")
        draft.clear()
        await draft.awaitPendingOperations()
        #expect(draft.text.isEmpty)
        #expect(await mock.stored == nil)
        #expect(await mock.clearCount == 1)
        #expect(await mock.saveCount == 1)

        // Edit + `flush()` persists immediately before screen dismissal.
        draft.edit("Flushed on exit")
        draft.flush()
        await draft.awaitPendingOperations()
        #expect(await mock.stored == "Flushed on exit")
        #expect(await mock.saveCount == 2)
        #expect(await mock.offMainOps >= 4)
    }

    @Test func tabSwitchModelsReloadOffMainThreadWithoutBlockingAndKeepRaceSafety() async throws {
        let root = FileManager.default.temporaryDirectory
            .appendingPathComponent("ws5-async-reload-\(UUID().uuidString)", isDirectory: true)
        try FileManager.default.createDirectory(at: root, withIntermediateDirectories: true)
        defer {
            try? FileManager.default.removeItem(at: root)
        }

        // 1. LioTripHomeModel.reloadAsync()
        let tripDir = LioTripHomeStore.storageDirectory(inMessageDirectory: root)
        let tripStore = LioTripHomeStore(directory: tripDir, isCurrent: { true })
        let tripModel = LioTripHomeModel(store: tripStore)
        #expect(tripModel.profile == nil)
        try tripStore.save(.init(
            profile: LioTripProfile(arrival: LioTripDay("2026-12-28"), stayDays: 4, cityID: "beijing", startedAt: .distantPast)
        ))
        await tripModel.reloadAsync()
        #expect(tripModel.profile?.cityID == "beijing")
        #expect(tripModel.profile?.stayDays == 4)

        // 2. LioReturnHotelModel.reloadAsync()
        let hotelDir = LioReturnHotelStore.storageDirectory(inMessageDirectory: root)
        let hotelStore = LioReturnHotelStore(directory: hotelDir, isCurrent: { true })
        let hotelModel = LioReturnHotelModel(store: hotelStore)
        #expect(hotelModel.hotel == nil)
        let sampleHotel = LioStayHotel(
            place: LioTaxiPlace(
                nameZH: "北京瑰丽酒店",
                nameEN: "Rosewood Beijing",
                addressZH: "北京市朝阳区呼家楼京广中心",
                addressEN: "Jing Guang Centre, Chaoyang",
                coordinate: .init(latitude: 39.9144, longitude: 116.4619, referenceSystem: .gcj02)
            ),
            roomNumber: "1502",
            source: .manual
        )
        try hotelStore.save(sampleHotel)
        await hotelModel.reloadAsync()
        #expect(hotelModel.hotel == sampleHotel)

        // 3. LioMyCardsModel.reloadAsync()
        let cardsDir = LioMyCardsStore.storageDirectory(inMessageDirectory: root)
        let cardsStore = LioMyCardsStore(directory: cardsDir, isCurrent: { true })
        let phrase = try #require(LioMyPhraseCard(titleEN: "Tea", titleZH: "茶", chinese: "请给我一杯热茶。", english: "Hot tea please."))
        _ = try cardsStore.upsertPhrase(phrase)
        let cardsModel = LioMyCardsModel()
        cardsModel.bind(sources: LioMyCardsSources(store: cardsStore, hotelStore: hotelStore, ownerKey: "acct-ws5", currentCity: "beijing"))
        await cardsModel.reloadAsync()
        #expect(cardsModel.loaded)
        #expect(cardsModel.archive.phrases.count == 1)
        #expect(cardsModel.visibleHotel?.nameZH == "北京瑰丽酒店")

        // 4. LioTimingLog async background persistence keeps immediate RAM consistency & persists off main thread.
        let suite = try #require(UserDefaults(suiteName: "ws5.timing.\(UUID().uuidString)"))
        let timing = LioTimingLog(defaults: suite, persistAsynchronously: true)
        let turnID = Data("ws5-turn".utf8)
        let t0 = Date(timeIntervalSince1970: 5_000)
        timing.start(turnID, language: "en", at: t0)
        timing.mark(.firstText, turnID, at: t0.addingTimeInterval(0.25))
        timing.mark(.finished, turnID, at: t0.addingTimeInterval(1.1))
        #expect(timing.entries().count == 1)
        #expect(timing.entries()[0].firstTextMs == 250)
        await timing.flushPendingWrites()
        #expect(suite.data(forKey: LioTimingLog.defaultsKey) != nil)
    }

    // MARK: - 4. Static Architectural & Main-Thread Sync-Write Guards

    @Test nonisolated func ws5StaticGuardsEnforceTypingIsolationZeroVideoRegressionAndSlimGlassArchitecture() throws {
        let portrait = try loadSource("Redesign/LioMotionPortrait.swift")
        let home = try loadSource("LioHome.swift")
        let picksSegment = try loadSource("Picks/LioPicksGlassSegment.swift")
        let liquidSegment = try loadSource("LioLiquidSegmentedControl.swift")
        let chrome = try loadSource("LioGlassChrome.swift")
        let tabContainer = try loadSource("LioTabContainer.swift")
        let localSupportEditor = try loadSource("LioLocalSupportDraftEditor.swift")
        let mePages = try loadSource("LioMePages.swift")
        let tripHome = try loadSource("LioTripHomeView.swift")

        // 1. P0 regression guard: never reintroduce `(state == .listening || !isTyping)` in LioMotionPortrait.
        #expect(!portrait.contains("state == .listening || !isTyping"))
        #expect(portrait.contains("LioListeningMicroMotionController"))
        #expect(portrait.contains("LioListeningStaticFrameCache"))
        #expect(portrait.contains("isTyping: effectiveIsTyping"))

        // 2. Monolith breakdown guards in LioHome.swift: isolated history list, live bubble, composer input leaf,
        //    and zero `router.tab` reads inside `LioHome.body`.
        #expect(home.contains("private struct LioChatHistoryListView<"))
        #expect(home.contains("private struct LioLiveStreamingBubbleView<"))
        #expect(home.contains("private struct LioComposerInputRow: View"))
        #expect(home.contains("private struct LioRouterSideEffectsBridge: View"))
        #expect(home.contains("private struct LioChatHeaderPortraitSlot: View"))
        #expect(home.contains("await tripHomeModel.reloadAsync()"))

        let homeBodyStart = try #require(home.range(of: "public var body: some View {"))
        let homeBodyEnd = try #require(home.range(of: "/// The Trips tab:"))
        let homeBody = String(home[homeBodyStart.lowerBound..<homeBodyEnd.lowerBound])
        #expect(!homeBody.contains(".onChange(of: tab)"), "LioHome.body must not observe router.tab directly")
        #expect(!homeBody.contains("skipOutsideChat(enabled: redesignLaunch, tab: tab)"))

        // 3. Zero main-thread synchronous reload/write calls on hot tab-switch & support-draft paths.
        #expect(localSupportEditor.contains("await draft.loadAsync()"))
        #expect(localSupportEditor.contains("draft.flushSynchronously()"))
        #expect(mePages.contains("await myCardsModel.reloadAsync()"))
        #expect(!mePages.contains("myCardsModel.reload()"))
        #expect(tripHome.contains("await model.reloadAsync()"))

        // 4. Floating 3-tab capsule + independent Lio bubble preserved with isolated halo leaf & zero nested shadows.
        #expect(chrome.contains("struct LioFloatingTabBar: View"))
        #expect(chrome.contains("private struct LioTabBarLioAvatar: View"))
        #expect(tabContainer.contains("if !keyboardShown { keyboardShown = true }"))
        #expect(tabContainer.contains("if keyboardShown { keyboardShown = false }"))

        // 5. No outer-container `.shadow(` wrapping Material + text in Picks segment/capsule,
        //    and no nested sliding shadow on moving active pills.
        let selectedPillStart = try #require(chrome.range(of: "private func selectedPillSurface("))
        let selectedPillEnd = try #require(chrome.range(of: "private var activeTabCapsule:"))
        let selectedPillSlice = String(chrome[selectedPillStart.lowerBound..<selectedPillEnd.lowerBound])
        #expect(!selectedPillSlice.contains(".shadow("), "Active tab capsule must not rasterize a nested dynamic shadow")

        let picksActiveStart = try #require(picksSegment.range(of: "private func activeSelectedPill<"))
        let picksActiveEnd = try #require(picksSegment.range(of: "private enum LioPicksSegmentMetrics"))
        let picksActiveSlice = String(picksSegment[picksActiveStart.lowerBound..<picksActiveEnd.lowerBound])
        #expect(!picksActiveSlice.contains(".shadow("), "Sliding picks active pill must not rasterize a per-frame shadow")

        let liquidActiveStart = try #require(liquidSegment.range(of: "private func activePill<"))
        let liquidActiveEnd = try #require(liquidSegment.range(of: "private func select("))
        let liquidActiveSlice = String(liquidSegment[liquidActiveStart.lowerBound..<liquidActiveEnd.lowerBound])
        #expect(!liquidActiveSlice.contains(".shadow("), "Sliding liquid segmented pill must not rasterize a per-frame shadow")

        // 6. Zero direct `.write(to:` in hot UI views.
        let hotUIViews = [
            "LioHome.swift",
            "LioTabContainer.swift",
            "LioGlassChrome.swift",
            "Redesign/LioMotionPortrait.swift",
            "Redesign/LioListeningMicroMotion.swift",
            "LioLocalSupportDraftEditor.swift",
        ]
        for file in hotUIViews {
            let text = try loadSource(file)
            #expect(!text.contains(".write(to:"), "Hot UI view \(file) must not perform synchronous file writes")
        }

        // 7. R1 audit guards: LioResultEntrance tab-visibility gate, imperative continueChat tab gate,
        //    and LocalSupportKeychainDraft per-scope epoch fence.
        let resultEntrance = try loadSource("LioResultEntrance.swift")
        #expect(resultEntrance.contains("@Environment(LioRouter.self) private var router: LioRouter?"))
        #expect(resultEntrance.contains("(router?.tab ?? .chat) == .chat"))
        #expect(home.contains("guard blankRecovery === recovery, router.tab == .chat, canRecoverBlank"))
        let keychainDraft = try loadSource("LocalSupportKeychainDraft.swift")
        #expect(keychainDraft.contains("queue.currentEpoch(for: epochKey)"))
        #expect(keychainDraft.contains("queue.advanceEpoch(for: epochKey)"))
    }

    // MARK: - 5. R1 Adversarial Regression Gates (P0 Privacy Epoch Fence, P1 Debounce Token, P1 loadEarlier, P2 Bind Fence)

    private actor AsyncBarrier {
        private var entered = 0
        private var released = 0
        private var entryWaiters: [CheckedContinuation<Void, Never>] = []
        private var releaseWaiters: [CheckedContinuation<Void, Never>] = []

        func waitUntilEntered(count target: Int = 1) async {
            while entered < target {
                await withCheckedContinuation { cont in
                    if entered >= target { cont.resume() } else { entryWaiters.append(cont) }
                }
            }
        }

        func pause() async {
            entered += 1
            let waiters = entryWaiters
            entryWaiters.removeAll()
            waiters.forEach { $0.resume() }
            if released > 0 {
                released -= 1
                return
            }
            await withCheckedContinuation { cont in
                releaseWaiters.append(cont)
            }
        }

        func releaseAll() {
            released += 1
            let waiters = releaseWaiters
            releaseWaiters.removeAll()
            waiters.forEach { $0.resume() }
        }
    }

    private final class ThreadSafeKeyVault: @unchecked Sendable {
        private let lock = NSLock()
        private var key: SymmetricKey?
        private var creates = 0

        var currentKey: SymmetricKey? {
            lock.lock(); defer { lock.unlock() }; return key
        }

        var createCount: Int {
            lock.lock(); defer { lock.unlock() }; return creates
        }

        func read() -> SymmetricKey? {
            lock.lock(); defer { lock.unlock() }; return key
        }

        func create() -> SymmetricKey {
            lock.lock()
            defer { lock.unlock() }
            creates += 1
            let next = SymmetricKey(size: .bits256)
            key = next
            return next
        }

        func remove() {
            lock.lock()
            key = nil
            lock.unlock()
        }
    }

    @MainActor
    private final class ActiveScopeFlag {
        var isActive = true
    }

    private final class StreamContinuationBox: @unchecked Sendable {
        private let lock = NSLock()
        private var continuation: AsyncStream<LioEvent>.Continuation?

        func set(_ cont: AsyncStream<LioEvent>.Continuation) {
            lock.lock(); continuation = cont; lock.unlock()
        }

        var isReady: Bool {
            lock.lock(); defer { lock.unlock() }; return continuation != nil
        }

        func yield(_ event: LioEvent) {
            lock.lock(); let cont = continuation; lock.unlock()
            cont?.yield(event)
        }

        func finish() {
            lock.lock(); let cont = continuation; lock.unlock()
            cont?.finish()
        }
    }

    private enum EpochTestError: Error, Equatable {
        case inactiveScope
    }

    @Test func localSupportSerialQueueEpochFenceBlocksStaleAsyncSaveAndClearAfterScopeCleanup() async throws {
        let root = FileManager.default.temporaryDirectory
            .appendingPathComponent("ws5-epoch-fence-\(UUID().uuidString)", isDirectory: true)
        try FileManager.default.createDirectory(at: root, withIntermediateDirectories: true)
        defer { try? FileManager.default.removeItem(at: root) }

        let queue = LocalSupportDraftSerialQueue()
        let vault = ThreadSafeKeyVault()
        let scopeKey = "test.app|account.ws5"
        let makeIO: @Sendable () -> LocalSupportDraftFileIO = {
            LocalSupportDraftFileIO(
                directory: root,
                scope: Data(scopeKey.utf8),
                keys: .init(read: { vault.read() }, create: { vault.create() }, remove: { vault.remove() }),
                legacy: .init(read: { nil }, isPresent: { false }, remove: {})
            )
        }

        // 1. Session 1 persists a draft.
        try queue.sync { try makeIO().save("session-1-secret") }
        #expect(FileManager.default.fileExists(atPath: makeIO().file.path))
        #expect(vault.createCount == 1)

        // 2. An in-flight saveAsync captures isCurrent==true & epoch E, then pauses before entering queue.run.
        let session1 = ActiveScopeFlag()
        let saveBarrier = AsyncBarrier()
        let staleSave = Task {
            guard let capturedEpoch: UInt64 = await MainActor.run(body: {
                session1.isActive ? queue.currentEpoch(for: scopeKey) : nil
            }) else { throw EpochTestError.inactiveScope }
            await saveBarrier.pause()
            try await queue.run {
                guard queue.currentEpoch(for: scopeKey) == capturedEpoch else {
                    throw EpochTestError.inactiveScope
                }
                try makeIO().save("stale-resurrected-draft")
            }
        }
        await saveBarrier.waitUntilEntered(count: 1)

        // 3. Sign-out / account deletion fences UI and runs synchronous clear + advanceEpoch.
        session1.isActive = false
        try queue.sync {
            _ = queue.advanceEpoch(for: scopeKey)
            try makeIO().clear()
        }
        #expect(!FileManager.default.fileExists(atPath: makeIO().file.path))
        #expect(vault.currentKey == nil)

        // 4. Release stale saveAsync: MUST fail with inactiveScope and NEVER resurrect draft.aesgcm or Keychain key!
        await saveBarrier.releaseAll()
        await #expect(throws: EpochTestError.inactiveScope) {
            try await staleSave.value
        }
        #expect(!FileManager.default.fileExists(atPath: makeIO().file.path))
        #expect(vault.currentKey == nil)
        #expect(vault.createCount == 1, "Stale saveAsync must not recreate Keychain key after cleanup")

        // 5. Symmetrically, an in-flight clearAsync from Session 2 must NEVER wipe Session 3's new draft after sign-out+re-sign-in.
        let session2 = ActiveScopeFlag()
        let clearBarrier = AsyncBarrier()
        let staleClear = Task {
            guard let capturedEpoch: UInt64 = await MainActor.run(body: {
                session2.isActive ? queue.currentEpoch(for: scopeKey) : nil
            }) else { throw EpochTestError.inactiveScope }
            await clearBarrier.pause()
            try await queue.run {
                guard queue.currentEpoch(for: scopeKey) == capturedEpoch else {
                    throw EpochTestError.inactiveScope
                }
                try makeIO().clear()
            }
        }
        await clearBarrier.waitUntilEntered(count: 1)

        session2.isActive = false
        try queue.sync {
            _ = queue.advanceEpoch(for: scopeKey)
            try makeIO().clear()
        }
        // Session 3 signs into the same scope and writes a brand-new draft.
        try queue.sync { try makeIO().save("session-3-fresh-draft") }

        await clearBarrier.releaseAll()
        await #expect(throws: EpochTestError.inactiveScope) {
            try await staleClear.value
        }
        #expect(try queue.sync { try makeIO().load() } == "session-3-fresh-draft")
    }

    @Test func debounceCancelThenRescheduleNeverClearsNewerTaskInContinuityAndLocalSupportDraft() async throws {
        // 1. LioChatContinuity cancel-then-reschedule regression gate (P1-1).
        // Use a generous 5s debounce so parallel test CPU scheduling can never expire Task #2 early;
        // if cancelled Task #1's `defer` wrongly cleared `draftFlushTask`, `updateDraft("v3")` would spawn Task #3.
        actor BytesSink {
            var writes: [Data] = []
            func append(_ data: Data) { writes.append(data) }
            var last: Data? { writes.last }
        }
        let sink = BytesSink()
        let chatID = Data("cancel-reschedule-chat".utf8)
        let continuity = LioChatContinuity(draftDebounce: .seconds(5))
        continuity.selectedID = chatID
        continuity.bindAsyncPositionWriter { data in await sink.append(data) }

        continuity.updateDraft("v1", for: chatID)
        #expect(continuity.scheduledDebounceTaskCount == 1)
        // Cancel task #1 via flushPosition() and immediately schedule task #2 before task #1's defer runs.
        continuity.flushPosition()
        continuity.updateDraft("v2", for: chatID)
        #expect(continuity.scheduledDebounceTaskCount == 2)
        // Let cancelled task #1 run its defer on @MainActor.
        for _ in 0..<4 { await Task.yield() }
        // Typing again MUST reuse live task #2 (never cleared by task #1's defer!).
        continuity.updateDraft("v3", for: chatID)
        #expect(continuity.scheduledDebounceTaskCount == 2, "Cancelled task #1's defer must not clear active task #2")
        continuity.flushPosition()
        await continuity.awaitPendingPositionWrites()
        let restored = LioChatContinuity()
        try restored.restorePosition(try #require(await sink.last))
        #expect(restored.draft == "v3")

        // 2. LocalSupportDraft cancel-then-reschedule regression gate (P1-1).
        actor TextSink {
            var stored: String? = ""
            func save(_ text: String) { stored = text }
            func clear() { stored = nil }
        }
        let textSink = TextSink()
        let storage = LocalSupportDraftStorage(
            load: { "" },
            save: { _ in },
            clear: {},
            loadAsync: { "" },
            saveAsync: { value in await textSink.save(value) },
            clearAsync: { await textSink.clear() }
        )
        let draft = LocalSupportDraft(storage: storage, saveDebounce: .seconds(5))
        await draft.loadAsync()

        draft.edit("d1")
        #expect(draft.scheduledDebounceTaskCount == 1)
        // Cancel task #1 via flush() and immediately schedule task #2 before task #1's defer runs.
        draft.flush()
        draft.edit("d2")
        #expect(draft.scheduledDebounceTaskCount == 2)
        for _ in 0..<4 { await Task.yield() }
        // Typing again MUST reuse task #2 without spawning a 3rd task!
        draft.edit("d3")
        #expect(draft.scheduledDebounceTaskCount == 2, "Cancelled debounce task #1's defer must not clear active task #2")
        draft.flush()
        await draft.awaitPendingOperations()
        #expect(await textSink.stored == "d3")
    }

    private nonisolated static func makeTimelinePage(
        conversationID: String,
        messages: [[String: Any]],
        nextBefore: String?
    ) throws -> LioTimelinePage {
        var json: [String: Any] = [
            "version": "LIO-timeline.2",
            "conversation_id": conversationID,
            "messages": messages,
        ]
        if let nextBefore { json["next_before"] = nextBefore }
        let data = try JSONSerialization.data(withJSONObject: json)
        let wire = try LioTimelineWire.decodePage(data, for: conversationID, version: .v2)
        return LioTimelinePage(
            turns: wire.messages.map { LioTimelineTurn($0) },
            nextBefore: wire.nextBefore,
            conversationID: wire.conversationID
        )
    }

    @Test func conversationLoadEarlierDuringTailAndMidListStreamingNeverDuplicatesOrMisplacesLiveTurn() async throws {
        // Case A1: Normal active tail streaming + `loadEarlier()` prepends `[m0, m1]` before `m2`.
        do {
            let cid = "lio-dialogue-65555555555555555555555555555555"
            let streamBox = StreamContinuationBox()
            let initialPage = try Self.makeTimelinePage(
                conversationID: cid,
                messages: [
                    ["message_id": "m2", "text": "Q2", "answer": "A2", "status": "completed", "sources": []],
                ],
                nextBefore: "m2"
            )
            let earlierPage = try Self.makeTimelinePage(
                conversationID: cid,
                messages: [
                    ["message_id": "m0", "text": "Q0", "answer": "A0", "status": "completed", "sources": []],
                    ["message_id": "m1", "text": "Q1", "answer": "A1", "status": "completed", "sources": []],
                ],
                nextBefore: nil
            )
            let service = LioService(
                updates: { _ in
                    AsyncStream { cont in
                        cont.yield(.snapshot(initialPage))
                        cont.finish()
                    }
                },
                earlier: { _ in earlierPage },
                events: { _ in
                    AsyncStream { cont in
                        streamBox.set(cont)
                    }
                }
            )
            let conversation = LioConversation(service: service, streamingBatchInterval: .milliseconds(5))
            await conversation.refreshTimeline()
            #expect(conversation.send("Q3 tail", language: .english))
            let q3 = try #require(conversation.pending)
            let sendTask = Task { await conversation.receive(q3) }
            for _ in 0..<40 where !streamBox.isReady { try await Task.sleep(for: .milliseconds(2)) }
            streamBox.yield(.text("Tail"))
            for _ in 0..<60 {
                if conversation.liveTurnStore.turn?.answer == "Tail" { break }
                try await Task.sleep(for: .milliseconds(5))
            }
            #expect(!conversation.hasMidListLiveTurn)

            _ = await conversation.loadEarlier()
            #expect(conversation.turns.map(\.question.messageID) == ["m0", "m1", "m2", q3.messageID])
            #expect(conversation.liveTurnStore.turn?.id == q3.id)
            #expect(!conversation.hasMidListLiveTurn)

            streamBox.yield(.text(" done"))
            streamBox.yield(.finished)
            streamBox.finish()
            await sendTask.value
            #expect(conversation.turns.map(\.question.messageID) == ["m0", "m1", "m2", q3.messageID])
            #expect(conversation.turns.last?.answer == "Tail done")
        }

        // Case A2: Active tail streaming + `loadEarlier()` returns an overlapping row with the same ID as the active
        // local `!fromTimeline` live turn: must relocate cleanly to server order with ZERO duplicates while keeping live streaming!
        do {
            let cid = "lio-dialogue-66666666666666666666666666666666"
            let streamBox = StreamContinuationBox()
            let initialPage = try Self.makeTimelinePage(
                conversationID: cid,
                messages: [
                    ["message_id": "m2", "text": "Q2", "answer": "A2", "status": "completed", "sources": []],
                ],
                nextBefore: "m2"
            )
            let liveIDBox = ThreadSafeStringBox()
            let service = LioService(
                updates: { _ in
                    AsyncStream { cont in
                        cont.yield(.snapshot(initialPage))
                        cont.finish()
                    }
                },
                earlier: { _ in
                    let liveID = liveIDBox.get()
                    return try Self.makeTimelinePage(
                        conversationID: cid,
                        messages: [
                            ["message_id": "m1", "text": "Q1", "answer": "A1", "status": "completed", "sources": []],
                            ["message_id": liveID, "text": "Q3 live", "answer": "Live...", "status": "answering", "sources": []],
                        ],
                        nextBefore: nil
                    )
                },
                events: { _ in
                    AsyncStream { cont in
                        streamBox.set(cont)
                    }
                }
            )
            let conversation = LioConversation(service: service, streamingBatchInterval: .milliseconds(5))
            await conversation.refreshTimeline()
            #expect(conversation.turns.map(\.question.messageID) == ["m2"])

            #expect(conversation.send("Q3 live", language: .english))
            let q3 = try #require(conversation.pending)
            liveIDBox.set(q3.messageID)
            let sendTask = Task { await conversation.receive(q3) }
            for _ in 0..<40 where !streamBox.isReady { try await Task.sleep(for: .milliseconds(2)) }
            streamBox.yield(.text("Live..."))
            for _ in 0..<60 {
                if conversation.liveTurnStore.turn?.answer == "Live..." { break }
                try await Task.sleep(for: .milliseconds(5))
            }
            #expect(conversation.liveTurnStore.turn?.id == q3.id)

            _ = await conversation.loadEarlier()
            let ids = conversation.turns.map(\.question.messageID)
            #expect(Set(ids).count == ids.count, "loadEarlier must never duplicate an active liveTurnStore turn")
            // Server placed `q3` in the page before cursor `m2`, so local `!fromTimeline` `q3` relocates before `m2`
            // and remains live in `liveTurnStore` at `liveInsertionIndex == 1`.
            #expect(ids == ["m1", q3.messageID, "m2"])
            #expect(conversation.liveTurnStore.turn?.id == q3.id)
            #expect(conversation.hasMidListLiveTurn)

            streamBox.yield(.text(" done"))
            streamBox.yield(.finished)
            streamBox.finish()
            await sendTask.value
            #expect(!conversation.hasMidListLiveTurn)
            #expect(conversation.turns.map(\.question.messageID) == ["m1", q3.messageID, "m2"])
            #expect(conversation.turns[1].answer == "Live... done")
        }

        // Case B: Mid-list resend active in `liveTurnStore` + `loadEarlier()` prepends turns -> `liveInsertionIndex` shifts cleanly.
        do {
            let cid = "lio-dialogue-77777777777777777777777777777777"
            let streamBox = StreamContinuationBox()
            let initialPage = try Self.makeTimelinePage(
                conversationID: cid,
                messages: [
                    ["message_id": "m2", "text": "Q2", "answer": "A2", "status": "completed", "sources": []],
                ],
                nextBefore: "m2"
            )
            let earlierPage = try Self.makeTimelinePage(
                conversationID: cid,
                messages: [
                    ["message_id": "m0", "text": "Q0", "answer": "A0", "status": "completed", "sources": []],
                    ["message_id": "m1", "text": "Q1", "answer": "A1", "status": "completed", "sources": []],
                ],
                nextBefore: nil
            )
            let resendMode = ThreadSafeBoolBox()
            let service = LioService(
                updates: { _ in
                    AsyncStream { cont in
                        cont.yield(.snapshot(initialPage))
                        cont.finish()
                    }
                },
                earlier: { _ in earlierPage },
                events: { question in
                    if question.isResend || resendMode.get() {
                        return AsyncStream { cont in streamBox.set(cont) }
                    }
                    if question.text == "Q3 mid" {
                        return AsyncStream { cont in
                            cont.yield(.failed(.notSent))
                            cont.finish()
                        }
                    }
                    return AsyncStream { cont in
                        cont.yield(.text("A4"))
                        cont.yield(.finished)
                        cont.finish()
                    }
                }
            )
            let conversation = LioConversation(service: service, streamingBatchInterval: .milliseconds(5))
            await conversation.refreshTimeline()
            #expect(conversation.turns.map(\.question.messageID) == ["m2"])

            // Create failed turn q3 (.notSent), followed by completed turn q4 so q3 sits in the middle of stableTurns.
            #expect(conversation.send("Q3 mid", language: .english))
            let q3 = try #require(conversation.pending)
            await conversation.receive(q3)
            #expect(conversation.send("Q4 tail", language: .english))
            let q4 = try #require(conversation.pending)
            await conversation.receive(q4)
            #expect(conversation.turns.map(\.question.messageID) == ["m2", q3.messageID, q4.messageID])

            // Resend mid-list turn q3: moves q3 into liveTurnStore at liveInsertionIndex == 1.
            resendMode.set(true)
            conversation.resend(q3.id)
            let resent = try #require(conversation.pending)
            let sendTask = Task { await conversation.receive(resent) }
            for _ in 0..<40 where !streamBox.isReady { try await Task.sleep(for: .milliseconds(2)) }
            streamBox.yield(.text("Mid reply"))
            for _ in 0..<60 {
                if conversation.liveTurnStore.turn?.answer == "Mid reply" { break }
                try await Task.sleep(for: .milliseconds(5))
            }
            #expect(conversation.hasMidListLiveTurn)
            #expect(conversation.turns.map(\.question.messageID) == ["m2", q3.messageID, q4.messageID])

            // Prepend m0, m1 while q3 is actively streaming at mid-list!
            _ = await conversation.loadEarlier()
            #expect(conversation.hasMidListLiveTurn)
            #expect(conversation.turns.map(\.question.messageID) == ["m0", "m1", "m2", q3.messageID, q4.messageID])

            // Finish streaming and verify q3 commits at exact mid-list slot (index 3, right between m2 and q4).
            streamBox.yield(.text(" complete"))
            streamBox.yield(.finished)
            streamBox.finish()
            await sendTask.value
            #expect(!conversation.hasMidListLiveTurn)
            #expect(conversation.turns.map(\.question.messageID) == ["m0", "m1", "m2", q3.messageID, q4.messageID])
            #expect(conversation.turns[3].answer == "Mid reply complete")
        }
    }

    private final class ThreadSafeStringBox: @unchecked Sendable {
        private let lock = NSLock()
        private var value = ""
        func set(_ next: String) { lock.lock(); value = next; lock.unlock() }
        func get() -> String { lock.lock(); defer { lock.unlock() }; return value }
    }

    private final class ThreadSafeBoolBox: @unchecked Sendable {
        private let lock = NSLock()
        private var value = false
        func set(_ next: Bool) { lock.lock(); value = next; lock.unlock() }
        func get() -> Bool { lock.lock(); defer { lock.unlock() }; return value }
    }

    @Test func myCardsBindCityAndHotelStoreChangeFencesStaleReloadAsync() async throws {
        let root = FileManager.default.temporaryDirectory
            .appendingPathComponent("ws5-mycards-fence-\(UUID().uuidString)", isDirectory: true)
        try FileManager.default.createDirectory(at: root, withIntermediateDirectories: true)
        defer { try? FileManager.default.removeItem(at: root) }

        let cardsStore = LioMyCardsStore(
            directory: LioMyCardsStore.storageDirectory(inMessageDirectory: root),
            isCurrent: { true }
        )
        let hotelDirA = root.appending(path: "hotelA", directoryHint: .isDirectory)
        let hotelDirB = root.appending(path: "hotelB", directoryHint: .isDirectory)
        let hotelStoreA = LioReturnHotelStore(directory: hotelDirA, isCurrent: { true })
        let hotelStoreB = LioReturnHotelStore(directory: hotelDirB, isCurrent: { true })
        let hotelA = LioStayHotel(
            place: LioTaxiPlace(
                nameZH: "北京A酒店", nameEN: "Hotel A",
                addressZH: "北京市朝阳区", addressEN: "Chaoyang, Beijing",
                coordinate: .init(latitude: 39.9, longitude: 116.4, referenceSystem: .gcj02)
            ),
            roomNumber: "101", source: .manual
        )
        let hotelB = LioStayHotel(
            place: LioTaxiPlace(
                nameZH: "上海B酒店", nameEN: "Hotel B",
                addressZH: "上海市黄浦区", addressEN: "Huangpu, Shanghai",
                coordinate: .init(latitude: 31.2, longitude: 121.4, referenceSystem: .gcj02)
            ),
            roomNumber: "202", source: .manual
        )
        try hotelStoreA.save(hotelA)
        try hotelStoreB.save(hotelB)

        let model = LioMyCardsModel()
        model.bind(sources: .init(store: cardsStore, hotelStore: hotelStoreA, ownerKey: "acct-1", currentCity: "beijing"))
        let staleTask = Task { await model.reloadAsync() }
        // Immediately rebind hotelStore + currentCity on the same ownerKey & cardsStore before staleTask lands.
        model.bind(sources: .init(store: cardsStore, hotelStore: hotelStoreB, ownerKey: "acct-1", currentCity: "shanghai"))
        await staleTask.value
        #expect(model.hotel == nil || model.hotel?.nameZH == "上海B酒店", "Stale reloadAsync from hotelStoreA must be fenced")

        await model.reloadAsync()
        #expect(model.visibleHotel?.nameZH == "上海B酒店")
    }

    #if os(iOS)
    @Test func localSupportKeychainDraftEpochFencePreventsResurrectionAndCrossSessionWipe() async throws {
        let root = FileManager.default.temporaryDirectory
            .appendingPathComponent("ws5-keychain-epoch-\(UUID().uuidString)", isDirectory: true)
        try FileManager.default.createDirectory(at: root, withIntermediateDirectories: true)
        defer { try? FileManager.default.removeItem(at: root) }

        let queue = LocalSupportDraftSerialQueue()
        let vault = ThreadSafeKeyVault()
        let epochKey = "test.ios.bundle|account.race"
        let makeIO: @Sendable () -> LocalSupportDraftFileIO = {
            LocalSupportDraftFileIO(
                directory: root,
                scope: Data(epochKey.utf8),
                keys: .init(read: { vault.read() }, create: { vault.create() }, remove: { vault.remove() }),
                legacy: .init(read: { nil }, isPresent: { false }, remove: {})
            )
        }

        // 1. Session 1 saves initial draft, then starts a saveAsync that pauses right after MainActor isCurrent()+epoch capture.
        let session1 = ActiveScopeFlag()
        let saveGate = AsyncBarrier()
        let storage1 = LocalSupportKeychainDraft.makeStorage(
            queue: queue,
            epochKey: epochKey,
            isCurrent: { session1.isActive },
            makeIO: makeIO,
            beforeAsyncEnqueue: { await saveGate.pause() }
        )
        try storage1.save("initial-secret")
        #expect(vault.createCount == 1)

        let inFlightSave = Task {
            try await storage1.saveAsync?("resurrected-after-logout")
        }
        await saveGate.waitUntilEntered(count: 1)

        // 2. Sign-out sets session1.isActive = false and runs LocalSupportKeychainDraft.clearScoped(...)
        session1.isActive = false
        try LocalSupportKeychainDraft.clearScoped(queue: queue, epochKey: epochKey, makeIO: makeIO)
        #expect(!FileManager.default.fileExists(atPath: makeIO().file.path))
        #expect(vault.currentKey == nil)

        // 3. Resume in-flight saveAsync: must throw Failure.inactiveScope and leave file + key completely absent.
        await saveGate.releaseAll()
        do {
            try await inFlightSave.value
            Issue.record("Expected LocalSupportKeychainDraft.Failure.inactiveScope")
        } catch LocalSupportKeychainDraft.Failure.inactiveScope {
            // Expected!
        }
        #expect(!FileManager.default.fileExists(atPath: makeIO().file.path))
        #expect(vault.currentKey == nil)
        #expect(vault.createCount == 1)

        // 4. Session 2 signs in, starts a clearAsync that pauses right after epoch capture;
        //    then sign-out + Session 3 saves a fresh draft; stale Session 2 clearAsync must NOT wipe Session 3.
        let session2 = ActiveScopeFlag()
        let clearGate = AsyncBarrier()
        let storage2 = LocalSupportKeychainDraft.makeStorage(
            queue: queue,
            epochKey: epochKey,
            isCurrent: { session2.isActive },
            makeIO: makeIO,
            beforeAsyncEnqueue: { await clearGate.pause() }
        )
        let inFlightClear = Task {
            try await storage2.clearAsync?()
        }
        await clearGate.waitUntilEntered(count: 1)

        session2.isActive = false
        try LocalSupportKeychainDraft.clearScoped(queue: queue, epochKey: epochKey, makeIO: makeIO)
        let storage3 = LocalSupportKeychainDraft.makeStorage(
            queue: queue,
            epochKey: epochKey,
            isCurrent: { true },
            makeIO: makeIO
        )
        try storage3.save("session-3-protected-draft")

        await clearGate.releaseAll()
        do {
            try await inFlightClear.value
            Issue.record("Expected LocalSupportKeychainDraft.Failure.inactiveScope for stale clearAsync")
        } catch LocalSupportKeychainDraft.Failure.inactiveScope {
            // Expected!
        }
        #expect(try storage3.load() == "session-3-protected-draft")
    }
    #endif

    #if os(iOS)
    @Test func iosSimulatorRuntimeBenchmarkTypingStreamingTabSwitchAndStaticListeningFrames() async throws {
        // 1. Pre-decode 2 static `.listening` frames off main thread and confirm exact 216x216 @ 3x cache hit.
        let prewarmStart = ContinuousClock.now
        let warmed = await LioListeningStaticFrameCache.prewarm(pointSize: LioMotionPortraitMetrics.diameter, displayScale: 3)
        let prewarmElapsed = ContinuousClock.now - prewarmStart
        #expect(warmed)
        let pair = try #require(LioListeningStaticFrameCache.cachedPair(pointSize: LioMotionPortraitMetrics.diameter, displayScale: 3))
        #expect(pair.resting.cgImage?.width == 216 && pair.resting.cgImage?.height == 216)
        #expect(pair.blink.cgImage?.width == 216 && pair.blink.cgImage?.height == 216)

        // 2. Measure 200 interactive keystrokes on @MainActor (LioComposerStore + debounced LioChatContinuity).
        let composerStore = LioComposerStore()
        let chatID = Data("bench-chat".utf8)
        let continuity = LioChatContinuity(draftDebounce: .milliseconds(1500))
        continuity.selectedID = chatID
        continuity.bindAsyncPositionWriter { _ in }
        let portraitController = LioMotionPortraitController()
        let playback = LioBackgroundPlaybackController()

        composerStore.setFocused(true)
        playback.setTyping(true)
        portraitController.update(
            state: .listening,
            enabled: true,
            reduceMotion: false,
            isSceneActive: true,
            settingsOpen: false,
            sessionSuspended: false,
            isTyping: true
        )
        #expect(portraitController.createdPlayerCount == 0 && portraitController.player == nil)

        let typingStart = ContinuousClock.now
        var draft = ""
        for i in 0..<200 {
            draft.append(i.isMultiple(of: 3) ? "北" : "a")
            composerStore.syncFromComposer(draft)
            continuity.updateDraft(draft, for: chatID)
        }
        let typingElapsed = ContinuousClock.now - typingStart
        let avgKeystrokeMs = (Double(typingElapsed.components.seconds) * 1000.0 + Double(typingElapsed.components.attoseconds) / 1e15) / 200.0
        #expect(avgKeystrokeMs < 2.0, "Average main-thread keystroke time \(avgKeystrokeMs)ms must stay well below 8.3ms 120Hz frame budget")
        #expect(continuity.scheduledDebounceTaskCount == 1)
        continuity.invalidate()

        // 3. Measure 100 rapid streaming chunks through 40ms batcher: confirm >85% reduction in state publications.
        var clock = ContinuousClock.now
        var batchedCount = 0
        var assembled = ""
        let batcher = LioStreamingChunkBatcher(batchInterval: .milliseconds(40), autoSchedule: false, now: { clock }) { chunk in
            batchedCount += 1
            assembled += chunk
        }
        let streamStart = ContinuousClock.now
        for i in 0..<100 {
            clock = clock.advanced(by: .milliseconds(4))
            batcher.append("w\(i) ")
        }
        batcher.flushImmediately()
        let streamElapsed = ContinuousClock.now - streamStart
        #expect(batchedCount <= 12, "100 tokens over 400ms must batch to <= 12 flushes (actual: \(batchedCount))")
        #expect(assembled.contains("w99 "))

        // 4. Measure 40 instant tab switches on LioRouter (preserving floating capsule transaction semantics).
        let router = LioRouter(tab: .chat, toolsShown: true)
        let cycle: [LioTab] = [.trips, .tools, .me, .chat]
        let tabStart = ContinuousClock.now
        for i in 0..<40 {
            withTransaction(LioFloatingTabBarMotion.instantTabTransaction()) {
                router.tab = cycle[i % cycle.count]
            }
        }
        let tabElapsed = ContinuousClock.now - tabStart
        let avgTabSwitchMs = (Double(tabElapsed.components.seconds) * 1000.0 + Double(tabElapsed.components.attoseconds) / 1e15) / 40.0
        #expect(avgTabSwitchMs < 2.0)

        // 5. Mount live `LioHome` with floating 3-tab capsule + Lio bubble inside UIHostingController to verify zero runtime crash.
        let host = UIHostingController(
            rootView: LioHome(language: .english, service: .unavailable, isDemo: true, showsTools: true) {
                EmptyView()
            }
        )
        host.view.frame = CGRect(x: 0, y: 0, width: 393, height: 852)
        host.view.setNeedsLayout()
        host.view.layoutIfNeeded()
        #expect(host.view.bounds.width == 393)

        let prewarmMs = Double(prewarmElapsed.components.seconds) * 1000.0 + Double(prewarmElapsed.components.attoseconds) / 1e15
        let streamMs = Double(streamElapsed.components.seconds) * 1000.0 + Double(streamElapsed.components.attoseconds) / 1e15
        print(String(
            format: "[WS5-SIM-BENCH] prewarm_2frames_ms=%.2f avg_keystroke_ms=%.4f debounce_tasks=%d stream_100tok_flushes=%d stream_cpu_ms=%.3f avg_tab_switch_ms=%.4f listening_avplayers=%d",
            prewarmMs, avgKeystrokeMs, continuity.scheduledDebounceTaskCount, batchedCount, streamMs, avgTabSwitchMs, portraitController.createdPlayerCount
        ))
    }
    #endif
}
