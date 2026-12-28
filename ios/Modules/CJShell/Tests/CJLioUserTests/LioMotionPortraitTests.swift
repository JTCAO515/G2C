import AVFoundation
import CoreGraphics
import CryptoKit
import Foundation
import ImageIO
import Observation
import Testing
@testable import CJLioUser

/// #3444 (idea 05) & #3653 (Build 109): 5-state Muse circular motion portrait (72pt, 200ms crossfade,
/// `.listening` composer-focus state, zero-FBO active breathing ring, downsampled stills, 0-audio-track MP4s).
struct LioMotionPortraitTests {
    private static let shell = URL(fileURLWithPath: #filePath)
        .deletingLastPathComponent().deletingLastPathComponent().deletingLastPathComponent()
    private static let repoRoot = shell.deletingLastPathComponent().deletingLastPathComponent().deletingLastPathComponent()

    private func makeTurn(
        messageID: String = "m1",
        status: LioTurn.Status = .thinking,
        answer: String = "",
        fromTimeline: Bool = true,
        readFailure: LioRequestProblem? = nil
    ) -> LioTurn {
        var turn = LioTurn(
            question: LioQuestion(messageID: messageID, text: "Plan Beijing", language: .english),
            status: status,
            answer: answer,
            fromTimeline: fromTimeline
        )
        turn.readFailure = readFailure
        return turn
    }

    // MARK: - Flag registration (default OFF, enabled for Build 104+ in release.on)

    @Test func flagDefaultsOffAndIsOnForRelease() throws {
        #expect(!LioRedesignFlags(info: [:])[.motionPortrait])
        for off: Any in ["", "NO", "yes", " YES", "YES ", true, 1] {
            #expect(!LioRedesignFlags(info: ["G2CRDMotionPortraitEnabled": off])[.motionPortrait])
        }
        #expect(LioRedesignFlags(info: ["G2CRDMotionPortraitEnabled": "YES"])[.motionPortrait])

        let plist = try String(contentsOf: Self.repoRoot.appendingPathComponent("ios/App/Info.plist"), encoding: .utf8)
        #expect(plist.contains("<key>G2CRDMotionPortraitEnabled</key><string>$(G2C_RD_MOTION_PORTRAIT_ENABLED)</string>"))

        let data = try Data(contentsOf: Self.repoRoot.appendingPathComponent("tooling/release/app_flags.json"))
        let manifest = try JSONSerialization.jsonObject(with: data) as? [String: Any]
        let flags = manifest?["flags"] as? [[String: String]] ?? []
        let release = manifest?["release"] as? [String: Any]
        let releaseOn = release?["on"] as? [String] ?? []
        #expect(flags.contains { $0["setting"] == "G2C_RD_MOTION_PORTRAIT_ENABLED" && $0["plist"] == "G2CRDMotionPortraitEnabled" })
        #expect(releaseOn.contains("G2C_RD_MOTION_PORTRAIT_ENABLED"))
    }

    // MARK: - Exact 5-state mapping & .listening priority

    @Test func allFiveStatesExistInCanonicalOrder() {
        #expect(LioMotionPortraitState.allCases == [.idle, .listening, .thinking, .searching, .speaking])
    }

    @Test func resolvesIdleWhenNoPendingHistoryOrLocalOnly() {
        let activeHistory = makeTurn(messageID: "old", status: .answering, answer: "Hello", fromTimeline: true)
        #expect(LioMotionPortraitState.resolveState(pendingID: nil, turns: [activeHistory]) == .idle)
        #expect(LioMotionPortraitState.resolveState(pendingID: Data("new".utf8), turns: [activeHistory]) == .idle)
        let localThinking = makeTurn(messageID: "new", status: .thinking, fromTimeline: false)
        #expect(LioMotionPortraitState.resolveState(pendingID: localThinking.id, turns: [localThinking]) == .idle)
        let localSearching = makeTurn(messageID: "new", status: .working(.places), fromTimeline: false)
        #expect(LioMotionPortraitState.resolveState(pendingID: localSearching.id, turns: [localSearching]) == .idle)
        let localSpeaking = makeTurn(messageID: "new", status: .answering, answer: "Hi", fromTimeline: false)
        #expect(LioMotionPortraitState.resolveState(pendingID: localSpeaking.id, turns: [localSpeaking]) == .idle)
    }

    @Test func resolvesIdleForQueuedPausedReadFailureFailedAndFinished() {
        let queued = makeTurn(messageID: "q", status: .working(.queued))
        #expect(LioMotionPortraitState.resolveState(pendingID: queued.id, turns: [queued]) == .idle)

        let paused = makeTurn(messageID: "p", status: .thinking)
        #expect(LioMotionPortraitState.resolveState(pendingID: paused.id, turns: [paused], pausedIDs: [paused.id]) == .idle)

        let sampleProblem = LioRequestProblem(URLError(.timedOut), stage: .firstSendLookup)
        let readFailTurn = makeTurn(messageID: "rf", status: .thinking, readFailure: sampleProblem)
        #expect(LioMotionPortraitState.resolveState(pendingID: readFailTurn.id, turns: [readFailTurn]) == .idle)

        let thinking = makeTurn(messageID: "t", status: .thinking)
        #expect(LioMotionPortraitState.resolveState(pendingID: thinking.id, turns: [thinking], timelineFailure: sampleProblem) == .idle)
        #expect(LioMotionPortraitState.resolveState(pendingID: thinking.id, turns: [thinking], timelineUnavailable: true) == .idle)
        #expect(LioMotionPortraitState.resolveState(pendingID: thinking.id, turns: [thinking], sessionSuspended: true) == .idle)

        let finished = makeTurn(messageID: "f", status: .finished, answer: "Done")
        #expect(LioMotionPortraitState.resolveState(pendingID: finished.id, turns: [finished]) == .idle)

        for failure in [LioFailure.notSent, .invalidInput, .dailyLimit, .busy, .serviceLimit, .unfinished, .waiting, .unavailable] {
            let failed = makeTurn(messageID: "err", status: .failed(failure))
            #expect(LioMotionPortraitState.resolveState(pendingID: failed.id, turns: [failed]) == .idle)
        }
    }

    @Test func resolvesThinkingSearchingAndSpeakingForTimelinePendingTurn() {
        let thinking = makeTurn(messageID: "m1", status: .thinking)
        #expect(LioMotionPortraitState.resolveState(pendingID: thinking.id, turns: [thinking]) == .thinking)

        for activity in [LioActivity.places, .weather, .directions, .travelInformation] {
            let searching = makeTurn(messageID: "m1", status: .working(activity))
            #expect(LioMotionPortraitState.resolveState(pendingID: searching.id, turns: [searching]) == .searching)
        }

        let answeringEmpty = makeTurn(messageID: "m1", status: .answering, answer: "")
        #expect(LioMotionPortraitState.resolveState(pendingID: answeringEmpty.id, turns: [answeringEmpty]) == .idle)
        let answeringWhitespace = makeTurn(messageID: "m1", status: .answering, answer: "   \n")
        #expect(LioMotionPortraitState.resolveState(pendingID: answeringWhitespace.id, turns: [answeringWhitespace]) == .idle)

        let speaking = makeTurn(messageID: "m1", status: .answering, answer: "Start at the Temple of Heaven.")
        #expect(LioMotionPortraitState.resolveState(pendingID: speaking.id, turns: [speaking]) == .speaking)
    }

    @Test func listeningStateEntersOnComposerFocusYieldsToActiveServerTurnsAndReturnsToIdleOnBlur() {
        let finished = makeTurn(messageID: "f", status: .finished, answer: "Done")
        // Idle + composer focused -> .listening; blur -> .idle.
        #expect(LioMotionPortraitState.resolveState(pendingID: nil, turns: [finished], isComposerFocused: true) == .listening)
        #expect(LioMotionPortraitState.resolveState(pendingID: nil, turns: [finished], isComposerFocused: false) == .idle)
        #expect(LioMotionPortraitState.resolveState(pendingID: finished.id, turns: [finished], isComposerFocused: true) == .listening)

        // Active server states strictly take precedence over .listening even while focused.
        let thinking = makeTurn(messageID: "t", status: .thinking)
        #expect(LioMotionPortraitState.resolveState(pendingID: thinking.id, turns: [thinking], isComposerFocused: true) == .thinking)

        for activity in [LioActivity.places, .weather, .directions, .travelInformation] {
            let searching = makeTurn(messageID: "s", status: .working(activity))
            #expect(LioMotionPortraitState.resolveState(pendingID: searching.id, turns: [searching], isComposerFocused: true) == .searching)
        }

        let speaking = makeTurn(messageID: "sp", status: .answering, answer: "Take Metro Line 2.")
        #expect(LioMotionPortraitState.resolveState(pendingID: speaking.id, turns: [speaking], isComposerFocused: true) == .speaking)

        // Suspended / broken timeline always stays .idle even when composer is focused.
        let problem = LioRequestProblem(URLError(.timedOut), stage: .firstSendLookup)
        #expect(LioMotionPortraitState.resolveState(pendingID: nil, turns: [], timelineFailure: problem, isComposerFocused: true) == .idle)
        #expect(LioMotionPortraitState.resolveState(pendingID: nil, turns: [], timelineUnavailable: true, isComposerFocused: true) == .idle)
        #expect(LioMotionPortraitState.resolveState(pendingID: nil, turns: [], sessionSuspended: true, isComposerFocused: true) == .idle)

        // Pure leaf overlay used by LioMotionPortraitView keeps LioHome.body free of focus observation.
        #expect(LioMotionPortraitState.idle.resolvingListening(isComposerFocused: true, canListen: true) == .listening)
        #expect(LioMotionPortraitState.idle.resolvingListening(isComposerFocused: true, canListen: false) == .idle)
        #expect(LioMotionPortraitState.idle.resolvingListening(isComposerFocused: false, canListen: true) == .idle)
        #expect(LioMotionPortraitState.thinking.resolvingListening(isComposerFocused: true, canListen: true) == .thinking)
        #expect(LioMotionPortraitState.searching.resolvingListening(isComposerFocused: true, canListen: true) == .searching)
        #expect(LioMotionPortraitState.speaking.resolvingListening(isComposerFocused: true, canListen: true) == .speaking)
    }

    // MARK: - 72pt metrics, 200ms crossfade, rim & zero-FBO breathing ring invariants

    @Test func metricsEnforce72ptDiameter200msCrossfadeHairlineRimAndBreathingGuards() {
        #expect(LioMotionPortraitMetrics.diameter == 72)
        #expect(LioMotionPortraitMetrics.crossfadeDuration == 0.20)
        #expect(LioMotionPortraitMetrics.crossfadeAnimation(reduceMotion: false) != nil)
        #expect(LioMotionPortraitMetrics.crossfadeAnimation(reduceMotion: true) == nil)
        #expect(LioMotionPortraitMetrics.rimLineWidth >= 0.5 && LioMotionPortraitMetrics.rimLineWidth <= 1.0)
        #expect(LioMotionPortraitMetrics.breathPeakScale > LioMotionPortraitMetrics.breathRestingScale)
        #expect(LioMotionPortraitMetrics.breathPeakScale <= 1.08)
        #expect(LioMotionPortraitMetrics.breathPeakOpacity > LioMotionPortraitMetrics.breathRestingOpacity)

        #expect(!LioMotionPortraitMetrics.showsActiveRing(for: .idle))
        #expect(LioMotionPortraitMetrics.showsActiveRing(for: .listening))
        // WS-5 P0: `.listening` and `isTyping == true` must NEVER run `repeatForever` breathing ring animation.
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
        for active in [LioMotionPortraitState.thinking, .searching, .speaking] {
            #expect(LioMotionPortraitMetrics.showsActiveRing(for: active))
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
            #expect(!LioMotionPortraitMetrics.shouldAnimateBreathingRing(
                state: active,
                reduceMotion: false,
                isSceneActive: true,
                settingsOpen: false,
                sessionSuspended: false,
                isChatTabVisible: true,
                isOnScreen: true,
                isOccluded: false,
                isTyping: true
            ))
        }

        // Idle, Reduce Motion, background, Settings, suspended, off-tab, off-screen, or occluded all stop breathing.
        #expect(!LioMotionPortraitMetrics.shouldAnimateBreathingRing(
            state: .idle, reduceMotion: false, isSceneActive: true, settingsOpen: false, sessionSuspended: false, isChatTabVisible: true, isOnScreen: true, isOccluded: false
        ))
        #expect(!LioMotionPortraitMetrics.shouldAnimateBreathingRing(
            state: .listening, reduceMotion: true, isSceneActive: true, settingsOpen: false, sessionSuspended: false, isChatTabVisible: true, isOnScreen: true, isOccluded: false
        ))
        #expect(!LioMotionPortraitMetrics.shouldAnimateBreathingRing(
            state: .thinking, reduceMotion: false, isSceneActive: false, settingsOpen: false, sessionSuspended: false, isChatTabVisible: true, isOnScreen: true, isOccluded: false
        ))
        #expect(!LioMotionPortraitMetrics.shouldAnimateBreathingRing(
            state: .searching, reduceMotion: false, isSceneActive: true, settingsOpen: true, sessionSuspended: false, isChatTabVisible: true, isOnScreen: true, isOccluded: false
        ))
        #expect(!LioMotionPortraitMetrics.shouldAnimateBreathingRing(
            state: .speaking, reduceMotion: false, isSceneActive: true, settingsOpen: false, sessionSuspended: true, isChatTabVisible: true, isOnScreen: true, isOccluded: false
        ))
        #expect(!LioMotionPortraitMetrics.shouldAnimateBreathingRing(
            state: .listening, reduceMotion: false, isSceneActive: true, settingsOpen: false, sessionSuspended: false, isChatTabVisible: false, isOnScreen: true, isOccluded: false
        ))
        #expect(!LioMotionPortraitMetrics.shouldAnimateBreathingRing(
            state: .listening, reduceMotion: false, isSceneActive: true, settingsOpen: false, sessionSuspended: false, isChatTabVisible: true, isOnScreen: false, isOccluded: false
        ))
        #expect(!LioMotionPortraitMetrics.shouldAnimateBreathingRing(
            state: .speaking, reduceMotion: false, isSceneActive: true, settingsOpen: false, sessionSuspended: false, isChatTabVisible: true, isOnScreen: true, isOccluded: true
        ))
    }

    // MARK: - Single muted player lifecycle, .listening playback, occlusion pause & Reduce Motion

    @MainActor
    @Test func controllerMaintainsSingleMutedPlayerPlaysListeningPausesOnTabOcclusionAndReleasesOnHardStop() {
        final class FakePlayer: LioMotionVideoPlayer {
            var isMuted = false
            private(set) var currentState: LioMotionPortraitState?
            private(set) var isPlaying = false
            private(set) var isReadyForDisplay = false
            var onReadyForDisplayChange: (@MainActor (Bool) -> Void)?
            var loadCount = 0
            var playCount = 0
            var pauseCount = 0
            var releaseCount = 0

            func load(state: LioMotionPortraitState, url: URL) {
                currentState = state
                isReadyForDisplay = true
                loadCount += 1
                onReadyForDisplayChange?(true)
            }

            func play() {
                isPlaying = true
                playCount += 1
            }

            func pause() {
                isPlaying = false
                pauseCount += 1
            }

            func stopAndRelease() {
                isPlaying = false
                isReadyForDisplay = false
                currentState = nil
                releaseCount += 1
            }
        }

        var players: [FakePlayer] = []
        let controller = LioMotionPortraitController(
            makePlayer: {
                let player = FakePlayer()
                players.append(player)
                return player
            },
            resolveVideoURL: { URL(fileURLWithPath: "/tmp/\($0.videoResourceName).mp4") }
        )

        // Flag off -> never creates a player.
        controller.update(state: .thinking, enabled: false, reduceMotion: false, isSceneActive: true, settingsOpen: false, sessionSuspended: false)
        #expect(controller.createdPlayerCount == 0)
        #expect(controller.player == nil)
        #expect(!controller.isUsingVideo)
        #expect(!controller.showsVideoLayer)

        // Reduce Motion on -> never creates a player; keeps still state.
        controller.update(state: .listening, enabled: true, reduceMotion: true, isSceneActive: true, settingsOpen: false, sessionSuspended: false, isTyping: true)
        #expect(controller.displayedState == .listening)
        #expect(controller.createdPlayerCount == 0)
        #expect(!controller.isUsingVideo)

        // Idle stays on downsampled static still image -> never creates or decodes video.
        controller.update(state: .idle, enabled: true, reduceMotion: false, isSceneActive: true, settingsOpen: false, sessionSuspended: false)
        #expect(controller.displayedState == .idle)
        #expect(controller.createdPlayerCount == 0)
        #expect(controller.player == nil)
        #expect(!controller.isUsingVideo)

        // Typing during an active server state (.thinking) keeps paused on static still image (PR-B dual-load guard).
        controller.update(state: .thinking, enabled: true, reduceMotion: false, isSceneActive: true, settingsOpen: false, sessionSuspended: false, isTyping: true)
        #expect(controller.createdPlayerCount == 0)
        #expect(!controller.isUsingVideo)

        // WS-5 P0: Focused composer enters `.listening` on 2 pre-decoded static frames — ZERO AVPlayer creation or video decoding!
        controller.update(state: .listening, enabled: true, reduceMotion: false, isSceneActive: true, settingsOpen: false, sessionSuspended: false, isTyping: true)
        #expect(controller.displayedState == .listening)
        #expect(controller.createdPlayerCount == 0)
        #expect(controller.player == nil)
        #expect(!controller.isUsingVideo && !controller.showsVideoLayer)

        // Even with hardware keyboard (`isTyping: false`), `.listening` stays on static pre-decoded frames (0 AVPlayer).
        controller.update(state: .listening, enabled: true, reduceMotion: false, isSceneActive: true, settingsOpen: false, sessionSuspended: false, isTyping: false)
        #expect(controller.createdPlayerCount == 0)
        #expect(!controller.isUsingVideo && !controller.showsVideoLayer)

        // Leaving input mode into active server turns (`.thinking` -> `.searching` -> `.speaking`)
        // creates and reuses the single warm muted player; redundant same-state updates do not reload.
        for state in [LioMotionPortraitState.thinking, .searching, .speaking, .speaking] {
            controller.update(state: state, enabled: true, reduceMotion: false, isSceneActive: true, settingsOpen: false, sessionSuspended: false)
        }
        #expect(controller.createdPlayerCount == 1)
        #expect(players.count == 1)
        let first = players[0]
        #expect(first.isMuted && first.isPlaying && first.currentState == .speaking)
        #expect(first.loadCount == 3)
        #expect(controller.isUsingVideo && controller.showsVideoLayer)

        // Modal sheet / pushed navigation occlusion pauses WITHOUT destroying AVPlayer, then resumes cleanly.
        controller.update(state: .speaking, enabled: true, reduceMotion: false, isSceneActive: true, settingsOpen: false, sessionSuspended: false, isOccluded: true)
        #expect(controller.player === first)
        #expect(!first.isPlaying && !controller.isUsingVideo && !controller.showsVideoLayer && first.releaseCount == 0)
        controller.update(state: .speaking, enabled: true, reduceMotion: false, isSceneActive: true, settingsOpen: false, sessionSuspended: false, isOccluded: false)
        #expect(controller.createdPlayerCount == 1 && first.isPlaying && controller.showsVideoLayer && first.loadCount == 3)

        // Leaving Chat tab or going off-screen pauses WITHOUT destroying/recreating AVPlayer.
        controller.update(state: .speaking, enabled: true, reduceMotion: false, isSceneActive: true, settingsOpen: false, sessionSuspended: false, isChatTabVisible: false, isOnScreen: false)
        #expect(controller.player === first)
        #expect(!first.isPlaying && !controller.isUsingVideo && first.releaseCount == 0 && controller.releasedPlayerCount == 0)

        // Returning to Chat tab resumes the exact same player without reloading or recreating.
        controller.update(state: .speaking, enabled: true, reduceMotion: false, isSceneActive: true, settingsOpen: false, sessionSuspended: false, isChatTabVisible: true, isOnScreen: true)
        #expect(controller.createdPlayerCount == 1 && controller.player === first && first.isPlaying && controller.isUsingVideo && first.loadCount == 3)

        // Typing while speaking pauses on static still frame without destroying player, then resumes cleanly.
        controller.update(state: .speaking, enabled: true, reduceMotion: false, isSceneActive: true, settingsOpen: false, sessionSuspended: false, isTyping: true)
        #expect(controller.player === first && !first.isPlaying && !controller.isUsingVideo && first.releaseCount == 0)
        controller.update(state: .speaking, enabled: true, reduceMotion: false, isSceneActive: true, settingsOpen: false, sessionSuspended: false, isTyping: false)
        #expect(controller.createdPlayerCount == 1 && first.isPlaying && controller.isUsingVideo)

        // Entering `.listening` from an active warm player pauses immediately without playing video, then resumes on `.thinking`.
        controller.update(state: .listening, enabled: true, reduceMotion: false, isSceneActive: true, settingsOpen: false, sessionSuspended: false, isTyping: true)
        #expect(controller.player === first && !first.isPlaying && !controller.isUsingVideo && first.releaseCount == 0)
        controller.update(state: .thinking, enabled: true, reduceMotion: false, isSceneActive: true, settingsOpen: false, sessionSuspended: false, isTyping: false)
        #expect(controller.createdPlayerCount == 1 && first.isPlaying && controller.isUsingVideo)

        // Returning to idle pauses on static still frame without destroying player.
        controller.update(state: .idle, enabled: true, reduceMotion: false, isSceneActive: true, settingsOpen: false, sessionSuspended: false)
        #expect(controller.player === first && !first.isPlaying && !controller.isUsingVideo && first.releaseCount == 0)

        // Background / inactive stops and releases.
        controller.update(state: .speaking, enabled: true, reduceMotion: false, isSceneActive: false, settingsOpen: false, sessionSuspended: false)
        #expect(controller.player == nil && !controller.isUsingVideo && first.releaseCount == 1)

        // Resuming creates a fresh single player; opening Settings stops and releases.
        controller.update(state: .thinking, enabled: true, reduceMotion: false, isSceneActive: true, settingsOpen: false, sessionSuspended: false)
        #expect(controller.createdPlayerCount == 2)
        let second = players[1]
        #expect(second.isMuted && second.isPlaying)
        controller.update(state: .thinking, enabled: true, reduceMotion: false, isSceneActive: true, settingsOpen: true, sessionSuspended: false)
        #expect(controller.player == nil && second.releaseCount == 1)

        // Session suspended stops and releases.
        controller.update(state: .searching, enabled: true, reduceMotion: false, isSceneActive: true, settingsOpen: false, sessionSuspended: false)
        let third = players[2]
        controller.update(state: .searching, enabled: true, reduceMotion: false, isSceneActive: true, settingsOpen: false, sessionSuspended: true)
        #expect(controller.player == nil && third.releaseCount == 1)

        // Switching to Reduce Motion while playing stops and releases.
        controller.update(state: .speaking, enabled: true, reduceMotion: false, isSceneActive: true, settingsOpen: false, sessionSuspended: false)
        let fourth = players[3]
        #expect(fourth.isPlaying)
        controller.update(state: .speaking, enabled: true, reduceMotion: true, isSceneActive: true, settingsOpen: false, sessionSuspended: false)
        #expect(controller.player == nil && fourth.releaseCount == 1 && !controller.isUsingVideo)
    }

    @MainActor
    @Test func controllerTracksAsyncReadinessAndRejectsStaleCallbacksAfterStateSwitchAndRelease() {
        final class AsyncFakePlayer: LioMotionVideoPlayer {
            var isMuted = false
            private(set) var currentState: LioMotionPortraitState?
            private(set) var isPlaying = false
            private(set) var isReadyForDisplay = false
            private(set) var loadGeneration = 0
            var onReadyForDisplayChange: (@MainActor (Bool) -> Void)?

            func load(state: LioMotionPortraitState, url: URL) {
                loadGeneration += 1
                currentState = state
                isReadyForDisplay = false
                onReadyForDisplayChange?(false)
            }

            func completeAsyncReadiness(forGeneration generation: Int, ready: Bool) {
                guard loadGeneration == generation else { return }
                isReadyForDisplay = ready
                onReadyForDisplayChange?(ready)
            }

            func play() { isPlaying = true }
            func pause() { isPlaying = false }

            func stopAndRelease() {
                loadGeneration += 1
                isPlaying = false
                isReadyForDisplay = false
                currentState = nil
            }
        }

        var players: [AsyncFakePlayer] = []
        let controller = LioMotionPortraitController(
            makePlayer: {
                let player = AsyncFakePlayer()
                players.append(player)
                return player
            },
            resolveVideoURL: { URL(fileURLWithPath: "/tmp/\($0.videoResourceName).mp4") }
        )

        // 1. Newly loaded clip is not ready yet: controller uses video slot but hides layer until ready.
        controller.update(state: .thinking, enabled: true, reduceMotion: false, isSceneActive: true, settingsOpen: false, sessionSuspended: false)
        #expect(players.count == 1)
        let first = players[0]
        let firstGen = first.loadGeneration
        #expect(controller.isUsingVideo)
        #expect(!controller.isVideoReadyForDisplay)
        #expect(!controller.showsVideoLayer)

        // 2. Async readiness resolves for the active generation -> showsVideoLayer turns true.
        first.completeAsyncReadiness(forGeneration: firstGen, ready: true)
        #expect(controller.isVideoReadyForDisplay)
        #expect(controller.showsVideoLayer)

        // 3. Switching state resets readiness immediately; stale generation callback is ignored.
        controller.update(state: .speaking, enabled: true, reduceMotion: false, isSceneActive: true, settingsOpen: false, sessionSuspended: false)
        let secondGen = first.loadGeneration
        #expect(secondGen > firstGen)
        #expect(controller.isUsingVideo)
        #expect(!controller.isVideoReadyForDisplay)
        #expect(!controller.showsVideoLayer)

        first.completeAsyncReadiness(forGeneration: firstGen, ready: true)
        #expect(!controller.isVideoReadyForDisplay)
        #expect(!controller.showsVideoLayer)

        first.completeAsyncReadiness(forGeneration: secondGen, ready: true)
        #expect(controller.isVideoReadyForDisplay)
        #expect(controller.showsVideoLayer)

        // 4. Capturing an in-flight callback before release(): stale delivery after release OR
        // after a brand new unready player is mounted must never pollute current showsVideoLayer.
        let staleCapturedCallback = first.onReadyForDisplayChange
        controller.update(state: .thinking, enabled: true, reduceMotion: false, isSceneActive: false, settingsOpen: false, sessionSuspended: false)
        #expect(controller.player == nil)
        #expect(first.onReadyForDisplayChange == nil)
        #expect(!controller.isVideoReadyForDisplay && !controller.showsVideoLayer)

        staleCapturedCallback?(true)
        #expect(!controller.isVideoReadyForDisplay && !controller.showsVideoLayer)

        controller.update(state: .searching, enabled: true, reduceMotion: false, isSceneActive: true, settingsOpen: false, sessionSuspended: false)
        #expect(players.count == 2)
        let second = players[1]
        #expect(controller.isUsingVideo && !controller.isVideoReadyForDisplay && !controller.showsVideoLayer)

        // Old player's captured closure firing true must NOT mark the new player ready.
        staleCapturedCallback?(true)
        #expect(!controller.isVideoReadyForDisplay && !controller.showsVideoLayer)

        second.completeAsyncReadiness(forGeneration: second.loadGeneration, ready: true)
        #expect(controller.isVideoReadyForDisplay && controller.showsVideoLayer)
    }

    // MARK: - Zero timers, zero AVAudioSession IPC, zero offscreen FBO shadows & downsampled stills

    @Test func sourceContainsNoTimersNoAudioSessionIPCNoOffscreenShadowAndUsesDownsampler() throws {
        let source = try String(
            contentsOf: Self.shell.appendingPathComponent("Sources/CJLioUser/Redesign/LioMotionPortrait.swift"),
            encoding: .utf8
        )
        #expect(!source.contains("Timer.scheduledTimer"))
        #expect(!source.contains("Timer.publish"))
        #expect(!source.contains("Task.sleep"))
        #expect(!source.contains("DispatchQueue.main.asyncAfter"))
        #expect(source.contains(".accessibilityHidden(true)"))
        #expect(source.contains("isMuted = true"))
        #expect(!source.contains(".setActive("))
        #expect(!source.contains("AVAudioSession"))
        #expect(!source.contains("setCategory"))
        #expect(source.contains("controller.pause()"))
        #expect(!source.contains("controller.release()"))

        // Build 109 + PR-B render red lines: zero .shadow / .compositingGroup / .blur / TimelineView,
        // uses LioPortraitCGImageCache downsampling and 200ms crossfade.
        #expect(!source.contains(".shadow("))
        #expect(!source.contains(".compositingGroup()"))
        #expect(!source.contains(".blur("))
        #expect(!source.contains("TimelineView"))
        #expect(source.contains("LioPortraitCGImageCache"))
        #expect(source.contains("LioPortraitDownsampler.targetPixelSide"))
        #expect(source.contains("LioMotionPortraitMetrics.crossfadeAnimation(reduceMotion: reduceMotion)"))
        #expect(source.contains("LioMotionPortraitMetrics.rimLineWidth"))
        #expect(source.contains("Circle()\n            .stroke("))

        // R1 P1/P2 concurrency & lifecycle guards: authoritative MainActor status read (no off-actor snapshot),
        // generation-checked endObserver replay, and isSceneActive gate on effectiveState listening.
        #expect(source.contains("self.setReadyForDisplay(self.player?.currentItem?.status == .readyToPlay)"))
        #expect(!source.contains("observedItem.status"))
        #expect(source.contains("guard let self, self.loadGeneration == generation else { return }\n                self.replayFromStart()"))
        #expect(source.contains("isComposerFocused: effectiveIsComposerFocused && isSceneActive && isChatTabVisible && !settingsOpen && !effectiveIsOccluded"))
    }

    // MARK: - Bundled 5-state resources exist, AVAsset confirms 0 audio tracks, stills align & downsample

    @Test func bundledFiveStateMotionResourcesExistHaveZeroAudioTracksAlignAndDownsample() async throws {
        let directory = Self.shell.appendingPathComponent("Sources/CJLioUser/Resources/LioMotion")
        let files = try FileManager.default.contentsOfDirectory(at: directory, includingPropertiesForKeys: [.fileSizeKey])
        let totalBytes = try files.reduce(0) { sum, url in
            sum + (try url.resourceValues(forKeys: [.fileSizeKey]).fileSize ?? 0)
        }
        #expect(files.count == 10, "Expected exact 10 files (5 mp4 + 5 still png) with no stale leftovers")
        #expect(totalBytes > 0)
        #expect(totalBytes <= 5 * 1024 * 1024, "LioMotion resources total \(totalBytes) bytes exceeds 5 MiB limit")

        for state in LioMotionPortraitState.allCases {
            let videoURL = try #require(state.videoURL)
            let stillURL = try #require(state.stillURL)
            let videoData = try Data(contentsOf: videoURL)
            let stillData = try Data(contentsOf: stillURL)
            #expect(!videoData.isEmpty)
            #expect(!stillData.isEmpty)
            #expect(videoData.range(of: Data("avc1".utf8)) != nil, "\(state.videoResourceName).mp4 must be H.264 (avc1)")
            #expect(videoData.range(of: Data("soun".utf8)) == nil, "\(state.videoResourceName).mp4 must not contain a soun atom")

            // AVFoundation authoritative track verification: strictly 0 audio tracks, 1 video track @ 480x480.
            let asset = AVURLAsset(url: videoURL)
            let audioTracks = try await asset.loadTracks(withMediaType: .audio)
            let videoTracks = try await asset.loadTracks(withMediaType: .video)
            #expect(audioTracks.isEmpty, "\(state.videoResourceName).mp4 must have 0 audio tracks")
            #expect(videoTracks.count == 1, "\(state.videoResourceName).mp4 must have exactly 1 video track")
            let naturalSize = try await videoTracks[0].load(.naturalSize)
            #expect(Int(naturalSize.width.rounded()) == 480 && Int(naturalSize.height.rounded()) == 480)

            // Pixel-dimension alignment with still PNG & crisp downsampling for 72pt @ 3x (216px) and @ 2x (144px).
            let imageSource = try #require(CGImageSourceCreateWithURL(stillURL as CFURL, nil))
            let cgImage = try #require(CGImageSourceCreateImageAtIndex(imageSource, 0, nil))
            #expect(cgImage.width == 480 && cgImage.height == 480)

            let side3x = LioPortraitDownsampler.targetPixelSide(pointSize: LioMotionPortraitMetrics.diameter, displayScale: 3)
            let side2x = LioPortraitDownsampler.targetPixelSide(pointSize: LioMotionPortraitMetrics.diameter, displayScale: 2)
            #expect(side3x == 216)
            #expect(side2x == 144)
            let thumb3x = try #require(LioPortraitDownsampler.downsample(cgImage, targetPixelSide: side3x))
            let thumb2x = try #require(LioPortraitDownsampler.downsample(cgImage, targetPixelSide: side2x))
            #expect(thumb3x.width == 216 && thumb3x.height == 216)
            #expect(thumb2x.width == 144 && thumb2x.height == 144)
        }

        let package = try String(contentsOf: Self.shell.appendingPathComponent("Package.swift"), encoding: .utf8)
        #expect(package.contains(#".copy("Resources/LioMotion")"#))
    }

    @Test func digitalAssetsArchiveManifestMatchesAllMasterAndBundleChecksums() async throws {
        let archiveDir = Self.repoRoot.appendingPathComponent("digital-assets/lio-motion/2026-12-26")
        let readme = try String(contentsOf: archiveDir.appendingPathComponent("README.md"), encoding: .utf8)
        #expect(readme.contains("lio-listening.mp4"))
        #expect(readme.contains("lio-bust-b2-muse-pastel.png"))
        #expect(readme.contains("lio-bust-v2-storyboard.png"))

        let manifestData = try Data(contentsOf: archiveDir.appendingPathComponent("manifest.json"))
        let manifest = try #require(try JSONSerialization.jsonObject(with: manifestData) as? [String: Any])

        func verifyEntry(_ dict: [String: Any], fileURL: URL) throws {
            let data = try Data(contentsOf: fileURL)
            let expectedBytes = try #require(dict["bytes"] as? Int)
            let expectedSHA = try #require(dict["sha256"] as? String)
            let actualSHA = SHA256.hash(data: data).map { String(format: "%02x", $0) }.joined()
            #expect(data.count == expectedBytes, "Byte mismatch for \(fileURL.lastPathComponent)")
            #expect(actualSHA == expectedSHA, "SHA-256 mismatch for \(fileURL.lastPathComponent)")
        }

        let reference = try #require(manifest["reference"] as? [String: Any])
        try verifyEntry(reference, fileURL: archiveDir.appendingPathComponent("lio-bust-b2-muse-pastel.png"))

        let storyboard = try #require(manifest["storyboard"] as? [String: Any])
        try verifyEntry(storyboard, fileURL: archiveDir.appendingPathComponent("lio-bust-v2-storyboard.png"))

        let clips = try #require(manifest["clips"] as? [[String: Any]])
        #expect(clips.count == 5)
        let iosDir = Self.shell.appendingPathComponent("Sources/CJLioUser/Resources/LioMotion")
        for clip in clips {
            let file = try #require(clip["file"] as? String)
            let still = try #require(clip["still"] as? String)
            let video = try #require(clip["video"] as? [String: Any])
            let poster = try #require(clip["poster"] as? [String: Any])
            #expect(video["audio_tracks"] as? Int == 0)
            let masterVideoURL = archiveDir.appendingPathComponent(file)
            try verifyEntry(video, fileURL: masterVideoURL)
            try verifyEntry(poster, fileURL: archiveDir.appendingPathComponent(still))

            // Verify 720p master MP4 also has 0 audio tracks via AVURLAsset.
            let masterAsset = AVURLAsset(url: masterVideoURL)
            let masterAudioTracks = try await masterAsset.loadTracks(withMediaType: .audio)
            #expect(masterAudioTracks.isEmpty, "Master \(file) must have 0 audio tracks")

            let iosBundle = try #require(clip["ios_bundle"] as? [String: Any])
            let iosVideo = try #require(iosBundle["video"] as? [String: Any])
            let iosPoster = try #require(iosBundle["poster"] as? [String: Any])
            #expect(iosVideo["audio_tracks"] as? Int == 0)
            try verifyEntry(iosVideo, fileURL: iosDir.appendingPathComponent(file))
            try verifyEntry(iosPoster, fileURL: iosDir.appendingPathComponent(still))
        }
    }
}
