import AVFoundation
import Foundation
import Testing
@testable import CJLioUser

/// #3444: the Ask Lio portrait follows only what the service said about the pending question, keeps one muted player,
/// and makes none under Reduce Motion. Behind `G2C_RD_MOTION_PORTRAIT_ENABLED`, off by default.
@MainActor struct LioMotionPortraitTests {
    private let question = LioQuestion(messageID: "fixture-pending", text: "Where can I eat?", language: .english)

    private func turn(_ status: LioTurn.Status, answer: String = "", fromTimeline: Bool = true,
                      of question: LioQuestion? = nil) -> LioTurn {
        var turn = LioTurn(question: question ?? self.question)
        turn.status = status
        turn.answer = answer
        turn.fromTimeline = fromTimeline
        return turn
    }

    private func clip(_ turn: LioTurn, pending: Data?? = nil, paused: Set<Data> = []) -> LioPortraitClip {
        LioPortraitClip.current(pending: pending ?? question.id, turns: [turn], paused: paused)
    }

    // MARK: mapping

    @Test func thinkingOnlyForTheServerRowOfThePendingQuestion() {
        #expect(clip(turn(.thinking)) == .thinking)
        // The question just sent, before the server's timeline shows it: no claim that Lio is thinking.
        #expect(clip(turn(.thinking, fromTimeline: false)) == .idle)
    }

    @Test func searchingForEachLookupActivity() {
        for activity in [LioActivity.places, .weather, .directions, .travelInformation] {
            #expect(clip(turn(.working(activity))) == .searching)
            #expect(clip(turn(.working(activity), fromTimeline: false)) == .searching)
        }
    }

    @Test func queuedIsIdle() {
        #expect(clip(turn(.working(.queued))) == .idle)
        #expect(clip(turn(.working(.queued), fromTimeline: false)) == .idle)
    }

    @Test func speakingOnlyOnceAnswerTextArrived() {
        #expect(clip(turn(.answering)) == .idle)
        #expect(clip(turn(.answering, answer: "Try the noodle shop")) == .speaking)
        #expect(clip(turn(.answering, answer: "Try the noodle shop", fromTimeline: false)) == .speaking)
    }

    @Test func finishedAndEveryFailureAreIdle() {
        #expect(clip(turn(.finished, answer: "Done")) == .idle)
        let failures: [LioFailure] = [.notSent, .invalidInput, .dailyLimit, .busy, .serviceLimit, .unfinished, .waiting,
                                      .unavailable]
        for failure in failures {
            #expect(clip(turn(.failed(failure))) == .idle)
            #expect(clip(turn(.failed(failure), answer: "Partial")) == .idle)
        }
    }

    @Test func pausedReadsAreIdle() {
        #expect(clip(turn(.answering, answer: "Partial"), paused: [question.id]) == .idle)
        #expect(clip(turn(.thinking), paused: [question.id]) == .idle)
        // A pause for some other answer does not stop this one.
        #expect(clip(turn(.thinking), paused: [Data("other".utf8)]) == .thinking)
    }

    @Test func aFailedReadIsIdle() {
        var failed = turn(.answering, answer: "Partial")
        failed.readFailure = LioRequestProblem(URLError(.timedOut), stage: .timeline)
        #expect(clip(failed) == .idle)
        failed.status = .thinking
        #expect(clip(failed) == .idle)
    }

    @Test func noPendingQuestionOrOlderHistoryIsIdle() {
        // Older history still answering on the server, but nothing pending in this chat.
        #expect(clip(turn(.answering, answer: "Old"), pending: .some(nil)) == .idle)
        #expect(clip(turn(.thinking), pending: .some(nil)) == .idle)
        #expect(LioPortraitClip.current(pending: nil, turns: [], paused: []) == .idle)
        // Pending, but its turn is not on screen.
        #expect(LioPortraitClip.current(pending: question.id, turns: [], paused: []) == .idle)
    }

    @Test func onlyThePendingTurnCounts() {
        let older = LioQuestion(messageID: "fixture-older", text: "Weather?", language: .english)
        let olderTurn = turn(.answering, answer: "Sunny", of: older)
        let olderSearching = turn(.working(.weather), of: older)
        // The pending question has finished; an older answering or searching row does not move the portrait.
        #expect(LioPortraitClip.current(pending: question.id, turns: [turn(.finished), olderTurn], paused: []) == .idle)
        #expect(LioPortraitClip.current(pending: question.id, turns: [olderSearching, turn(.finished)], paused: []) == .idle)
        // The pending question is thinking; the older row is ignored.
        #expect(LioPortraitClip.current(pending: question.id, turns: [olderTurn, turn(.thinking)], paused: []) == .thinking)
        // Pending is some other question: this turn does not count.
        #expect(clip(turn(.answering, answer: "Hi"), pending: .some(older.id)) == .idle)
    }

    // MARK: cue

    @Test func hiddenOrSuspendedRestsOnTheIdleStill() {
        let speaking = [turn(.answering, answer: "Hello")]
        let hidden = LioPortraitCue.resolve(pending: question.id, turns: speaking, paused: [], visible: false,
                                            reduceMotion: false)
        #expect(hidden == LioPortraitCue(clip: .idle, animates: false))
        let shown = LioPortraitCue.resolve(pending: question.id, turns: speaking, paused: [], visible: true,
                                           reduceMotion: false)
        #expect(shown == LioPortraitCue(clip: .speaking, animates: true))
    }

    @Test func reduceMotionKeepsTheMatchingStillOnly() {
        for (status, answer, expected) in [(LioTurn.Status.thinking, "", LioPortraitClip.thinking),
                                           (.working(.places), "", .searching), (.answering, "Hi", .speaking),
                                           (.finished, "Hi", .idle)] {
            let cue = LioPortraitCue.resolve(pending: question.id, turns: [turn(status, answer: answer)], paused: [],
                                             visible: true, reduceMotion: true)
            #expect(cue == LioPortraitCue(clip: expected, animates: false))
        }
    }

    // MARK: resources

    @Test func theFourClipsAndStillsAreBundled() throws {
        for clip in LioPortraitClip.allCases {
            let movie = try #require(LioPortraitClip.bundled(clip, .movie))
            let still = try #require(LioPortraitClip.bundled(clip, .still))
            #expect(movie.lastPathComponent == "lio-\(clip.rawValue).mp4")
            #expect(still.lastPathComponent == "lio-\(clip.rawValue)-still.png")
            #expect(try movie.resourceValues(forKeys: [.fileSizeKey]).fileSize ?? 0 > 0)
        }
    }

    // MARK: playback

    @Test func oneMutedPlayerAcrossClipChanges() throws {
        let playback = LioPortraitPlayback()
        #expect(playback.player == nil)
        playback.show(LioPortraitCue(clip: .idle, animates: true))
        let player = try #require(playback.player)
        #expect(player.isMuted)
        #expect(!player.allowsExternalPlayback)
        #expect(playback.still != nil)
        #expect(playback.loopsMade == 1)
        // Same clip again: nothing rebuilt.
        playback.show(LioPortraitCue(clip: .idle, animates: true))
        #expect(playback.loopsMade == 1)
        var previous = LioPortraitClip.idle
        for clip in [LioPortraitClip.thinking, .searching, .speaking, .idle] {
            playback.show(LioPortraitCue(clip: clip, animates: true))
            #expect(playback.player === player)
            #expect(playback.clip == clip)
            // The old loop was stopped and its items cleared before the new one began.
            let old = try #require(LioPortraitClip.bundled(previous, .movie))
            #expect(!player.items().contains { ($0.asset as? AVURLAsset)?.url == old })
            previous = clip
        }
        #expect(playback.playersMade == 1)
        #expect(playback.loopsMade == 5)
        playback.release()
    }

    @Test func releaseStopsAndLetsThePlayerGo() throws {
        let playback = LioPortraitPlayback()
        playback.show(LioPortraitCue(clip: .speaking, animates: true))
        let first = try #require(playback.player)
        // Background, Settings, a suspended session or the view leaving all arrive as a cue that may not move.
        playback.show(LioPortraitCue(clip: .idle, animates: false))
        #expect(playback.player == nil)
        #expect(playback.clip == .idle)
        #expect(first.items().isEmpty)
        #expect(first.rate == 0)
        playback.show(LioPortraitCue(clip: .thinking, animates: true))
        let second = try #require(playback.player)
        #expect(second !== first)
        #expect(playback.playersMade == 2)
        playback.release()
        #expect(playback.player == nil)
        #expect(second.items().isEmpty)
        #expect(second.rate == 0)
    }

    @Test func reduceMotionMakesNoPlayer() {
        let playback = LioPortraitPlayback()
        for clip in LioPortraitClip.allCases {
            playback.show(LioPortraitCue(clip: clip, animates: false))
            #expect(playback.player == nil)
            #expect(playback.clip == clip)
            #expect(playback.still != nil)
        }
        #expect(playback.playersMade == 0)
        #expect(playback.loopsMade == 0)
    }

    @Test func missingFilesFallBackWithoutAPlayer() {
        let playback = LioPortraitPlayback { _, _ in nil }
        playback.show(LioPortraitCue(clip: .speaking, animates: true))
        #expect(playback.player == nil)
        #expect(playback.still == nil)
        #expect(playback.playersMade == 0)
        playback.show(LioPortraitCue(clip: .thinking, animates: false))
        #expect(playback.player == nil)
    }

    // MARK: flag

    @Test func theFlagIsOffByDefault() throws {
        #expect(LioRedesignFlags.Flag.motionPortrait.rawValue == "G2CRDMotionPortraitEnabled")
        #expect(!LioRedesignFlags(info: [:])[.motionPortrait])
        for off: Any in ["", "NO", "yes", true, 1] {
            #expect(!LioRedesignFlags(info: ["G2CRDMotionPortraitEnabled": off])[.motionPortrait])
        }
        #expect(LioRedesignFlags(info: ["G2CRDMotionPortraitEnabled": "YES"])[.motionPortrait])

        let root = URL(fileURLWithPath: #filePath)
            .deletingLastPathComponent().deletingLastPathComponent().deletingLastPathComponent()
            .deletingLastPathComponent().deletingLastPathComponent().deletingLastPathComponent()
        let plist = try String(contentsOf: root.appendingPathComponent("ios/App/Info.plist"), encoding: .utf8)
        #expect(plist.contains("<key>G2CRDMotionPortraitEnabled</key><string>$(G2C_RD_MOTION_PORTRAIT_ENABLED)</string>"))
        let manifest = try String(contentsOf: root.appendingPathComponent("tooling/release/app_flags.json"), encoding: .utf8)
        #expect(manifest.contains(#"{ "setting": "G2C_RD_MOTION_PORTRAIT_ENABLED", "plist": "G2CRDMotionPortraitEnabled" }"#))
    }
}
