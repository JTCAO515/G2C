import Foundation
import Testing
@testable import CJLioUser

/// #3444 (idea 05): Lio header portrait follows real server-timeline states behind `G2C_RD_MOTION_PORTRAIT_ENABLED`.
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

    // MARK: - Flag registration (default OFF, enabled for Build 104 in release.on)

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
        // Build 104 turns G2C_RD_MOTION_PORTRAIT_ENABLED on in release.on (#2640, #3444); default remains off unless set to "YES".
        #expect(releaseOn.contains("G2C_RD_MOTION_PORTRAIT_ENABLED"))
    }

    // MARK: - Exact 4-state mapping from real events

    @Test func resolvesIdleWhenNoPendingHistoryOrLocalOnly() {
        let activeHistory = makeTurn(messageID: "old", status: .answering, answer: "Hello", fromTimeline: true)
        // No pending question -> always idle even if an older turn is active.
        #expect(LioMotionPortraitState.resolveState(pendingID: nil, turns: [activeHistory]) == .idle)
        // Pending question does not match old history turn -> idle.
        #expect(LioMotionPortraitState.resolveState(pendingID: Data("new".utf8), turns: [activeHistory]) == .idle)
        // Local optimistic turn not yet confirmed on server timeline -> idle.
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

    // MARK: - Single muted player lifecycle & Reduce Motion

    @MainActor
    @Test func controllerMaintainsSingleMutedPlayerPausesOnTabSwitchIdleTypingAndReleasesOnHardStop() {
        final class FakePlayer: LioMotionVideoPlayer {
            var isMuted = false
            private(set) var currentState: LioMotionPortraitState?
            private(set) var isPlaying = false
            var loadCount = 0
            var playCount = 0
            var pauseCount = 0
            var releaseCount = 0

            func load(state: LioMotionPortraitState, url: URL) {
                currentState = state
                loadCount += 1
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

        // Reduce Motion on -> never creates a player; keeps still state.
        controller.update(state: .searching, enabled: true, reduceMotion: true, isSceneActive: true, settingsOpen: false, sessionSuspended: false)
        #expect(controller.displayedState == .searching)
        #expect(controller.createdPlayerCount == 0)
        #expect(!controller.isUsingVideo)

        // Idle stays on static still image -> never creates or decodes video.
        controller.update(state: .idle, enabled: true, reduceMotion: false, isSceneActive: true, settingsOpen: false, sessionSuspended: false)
        #expect(controller.displayedState == .idle)
        #expect(controller.createdPlayerCount == 0)
        #expect(controller.player == nil)
        #expect(!controller.isUsingVideo)

        // Typing while active stays on static still image -> never creates player.
        controller.update(state: .thinking, enabled: true, reduceMotion: false, isSceneActive: true, settingsOpen: false, sessionSuspended: false, isTyping: true)
        #expect(controller.createdPlayerCount == 0)
        #expect(!controller.isUsingVideo)

        // Active conversation sequence (.thinking -> .searching -> .speaking) reuses ONE muted player;
        // redundant same-state updates (e.g. streamed chunks while speaking) do not reload.
        for state in [LioMotionPortraitState.thinking, .searching, .speaking, .speaking] {
            controller.update(state: state, enabled: true, reduceMotion: false, isSceneActive: true, settingsOpen: false, sessionSuspended: false)
        }
        #expect(controller.createdPlayerCount == 1)
        #expect(players.count == 1)
        let first = players[0]
        #expect(first.isMuted)
        #expect(first.isPlaying)
        #expect(first.currentState == .speaking)
        #expect(first.loadCount == 3)
        #expect(controller.isUsingVideo)

        // Leaving Chat tab or going off-screen pauses WITHOUT destroying/recreating AVPlayer.
        controller.update(state: .speaking, enabled: true, reduceMotion: false, isSceneActive: true, settingsOpen: false, sessionSuspended: false, isChatTabVisible: false, isOnScreen: false)
        #expect(controller.player === first)
        #expect(!first.isPlaying)
        #expect(!controller.isUsingVideo)
        #expect(first.releaseCount == 0)
        #expect(controller.releasedPlayerCount == 0)
        #expect(first.pauseCount == 1)

        // Returning to Chat tab resumes the exact same player without reloading or recreating.
        controller.update(state: .speaking, enabled: true, reduceMotion: false, isSceneActive: true, settingsOpen: false, sessionSuspended: false, isChatTabVisible: true, isOnScreen: true)
        #expect(controller.createdPlayerCount == 1)
        #expect(controller.player === first)
        #expect(first.isPlaying)
        #expect(controller.isUsingVideo)
        #expect(first.loadCount == 3)

        // Typing while speaking pauses on static still frame without destroying player, then resumes cleanly.
        controller.update(state: .speaking, enabled: true, reduceMotion: false, isSceneActive: true, settingsOpen: false, sessionSuspended: false, isTyping: true)
        #expect(controller.player === first)
        #expect(!first.isPlaying && !controller.isUsingVideo && first.releaseCount == 0)
        controller.update(state: .speaking, enabled: true, reduceMotion: false, isSceneActive: true, settingsOpen: false, sessionSuspended: false, isTyping: false)
        #expect(controller.createdPlayerCount == 1 && first.isPlaying && controller.isUsingVideo)

        // Returning to idle pauses on static still frame without destroying player.
        controller.update(state: .idle, enabled: true, reduceMotion: false, isSceneActive: true, settingsOpen: false, sessionSuspended: false)
        #expect(controller.player === first)
        #expect(!first.isPlaying && !controller.isUsingVideo && first.releaseCount == 0)

        // Background / inactive stops and releases.
        controller.update(state: .speaking, enabled: true, reduceMotion: false, isSceneActive: false, settingsOpen: false, sessionSuspended: false)
        #expect(controller.player == nil)
        #expect(!controller.isUsingVideo)
        #expect(first.releaseCount == 1)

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
        controller.update(state: .speaking, enabled: true, reduceMotion: false, isSceneActive: true, settingsOpen: false, sessionSuspended: false)
        #expect(fourth.isPlaying)
        controller.update(state: .speaking, enabled: true, reduceMotion: true, isSceneActive: true, settingsOpen: false, sessionSuspended: false)
        #expect(controller.player == nil && fourth.releaseCount == 1 && !controller.isUsingVideo)
    }

    // MARK: - No timer-faked state transitions & no main-thread AVAudioSession IPC

    @Test func sourceContainsNoTimersNoAudioSessionIPCAndHidesMotionFromVoiceOver() throws {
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
    }

    // MARK: - Bundled resources exist, are silent H.264, and total <= 5 MB

    @Test func bundledMotionResourcesExistWithoutAudioAndStayUnderFiveMegabytes() throws {
        let directory = Self.shell.appendingPathComponent("Sources/CJLioUser/Resources/LioMotion")
        let files = try FileManager.default.contentsOfDirectory(at: directory, includingPropertiesForKeys: [.fileSizeKey])
        let totalBytes = try files.reduce(0) { sum, url in
            sum + (try url.resourceValues(forKeys: [.fileSizeKey]).fileSize ?? 0)
        }
        #expect(files.count == 8)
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
            #expect(videoData.range(of: Data("soun".utf8)) == nil, "\(state.videoResourceName).mp4 must not contain an audio track")
        }

        let package = try String(contentsOf: Self.shell.appendingPathComponent("Package.swift"), encoding: .utf8)
        #expect(package.contains(#".copy("Resources/LioMotion")"#))
    }
}
