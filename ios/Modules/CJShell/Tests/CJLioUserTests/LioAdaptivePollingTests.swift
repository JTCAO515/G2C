import CJMessageHTTP
import Foundation
import Testing
@testable import CJLioUser

/// 58.2 perf: adaptive timeline polling behind `G2CAdaptivePollingEnabled`. The schedule is pure, so most of this drives
/// it with a fake clock (plain `Duration` offsets); a few tests run the observer itself with millisecond tuning.
struct LioAdaptivePollingTests {
    typealias Schedule = LioPollSchedule
    typealias Progress = LioPollSchedule.Progress

    // MARK: flag

    @Test func flagIsOffUnlessTheBuildSaysYes() {
        #expect(LioAdaptivePollingFeature.infoKey == "G2CAdaptivePollingEnabled")
        #expect(!LioAdaptivePollingFeature.enabled(infoValue: nil))
        #expect(!LioAdaptivePollingFeature.enabled(infoValue: "NO"))
        #expect(!LioAdaptivePollingFeature.enabled(infoValue: true))
        #expect(LioAdaptivePollingFeature.enabled(infoValue: "YES"))
        #expect(!LioAdaptivePollingFeature.enabledInBuild, "the test bundle sets no flag")
    }

    @Test func infoPlistReadsTheFlagFromABuildSettingThatNoConfigurationSets() throws {
        let ios = URL(fileURLWithPath: #filePath)
            .deletingLastPathComponent().deletingLastPathComponent().deletingLastPathComponent()
            .deletingLastPathComponent().deletingLastPathComponent()
        let plist = try String(contentsOf: ios.appendingPathComponent("App/Info.plist"), encoding: .utf8)
        let project = try String(contentsOf: ios.appendingPathComponent("CJProbeApp.xcodeproj/project.pbxproj"), encoding: .utf8)
        #expect(plist.contains("<key>G2CAdaptivePollingEnabled</key><string>$(G2C_ADAPTIVE_POLLING_ENABLED)</string>"))
        #expect(!project.contains("G2C_ADAPTIVE_POLLING_ENABLED"), "off unless the release script passes it")
    }

    @Test func flagIsListedButNotOnInTheRelease() throws {
        let root = URL(fileURLWithPath: #filePath)
            .deletingLastPathComponent().deletingLastPathComponent().deletingLastPathComponent()
            .deletingLastPathComponent().deletingLastPathComponent().deletingLastPathComponent()
        let manifestURL = root.appendingPathComponent("tooling/release/app_flags.json")
        let manifest = try #require(JSONSerialization.jsonObject(with: Data(contentsOf: manifestURL)) as? [String: Any])
        let flags = try #require(manifest["flags"] as? [[String: String]])
        #expect(flags.contains(["setting": "G2C_ADAPTIVE_POLLING_ENABLED", "plist": "G2CAdaptivePollingEnabled"]))
        let release = try #require(manifest["release"] as? [String: Any])
        // 58.2 (build 60) turns it on for the release; the plist and project checks above still say it is only on when the script passes it.
        #expect(try #require(release["on"] as? [String]).contains("G2C_ADAPTIVE_POLLING_ENABLED"))
    }

    // MARK: schedule, fake clock

    private func read(_ schedule: inout Schedule, _ progress: Progress = .zero, active: Bool = true, window: Bool = true,
                      at seconds: Double, recovery: Duration? = nil) -> Duration {
        schedule.afterRead(progress, knownActive: active, withinWindow: window, at: .seconds(seconds), recovery: recovery)
    }

    @Test func theFirstSecondsAfterSendingReadAtTheBurstInterval() {
        var schedule = Schedule()
        for time in [0.0, 0.65, 1.3, 1.95, 2.6] {
            #expect(read(&schedule, at: time) == .milliseconds(650), "t=\(time)")
        }
        #expect(Schedule.Tuning.standard.burstInterval >= .milliseconds(500), "never below 500 ms (server cost)")
    }

    @Test func withNoTextTheBurstEndsAndTheReadsBackOffToOneThenTwoSeconds() {
        var schedule = Schedule()
        #expect(read(&schedule, at: 2.9) == .milliseconds(650))
        #expect(read(&schedule, at: 3.5) == .seconds(1))
        #expect(read(&schedule, at: 7.9) == .seconds(1))
        #expect(read(&schedule, at: 8.5) == .seconds(2), "the ceiling, as the fixed interval was")
        #expect(read(&schedule, at: 30) == .seconds(2))
    }

    @Test func growingTextKeepsTheReadsFastAndAStallBacksOffAgain() {
        var schedule = Schedule()
        var text = 0
        var last = 0.0
        for time in stride(from: 1.0, through: 9.0, by: 0.7) {
            text += 12
            last = time
            #expect(read(&schedule, Progress(scalars: text, rank: 2), at: time) == .milliseconds(700), "t=\(time)")
        }
        #expect(read(&schedule, Progress(scalars: text, rank: 2), at: last + 1.0) == .milliseconds(700))
        #expect(read(&schedule, Progress(scalars: text, rank: 2), at: last + 2.9) == .milliseconds(700))
        #expect(read(&schedule, Progress(scalars: text, rank: 2), at: last + 3.1) == .seconds(1))
        #expect(read(&schedule, Progress(scalars: text, rank: 2), at: last + 8.1) == .seconds(2))
        // More text arrives: fast again.
        #expect(read(&schedule, Progress(scalars: text + 5, rank: 2), at: last + 9) == .milliseconds(700))
    }

    @Test func aStateMovingOnCountsAsProgressEvenWithoutNewText() {
        var schedule = Schedule()
        #expect(read(&schedule, at: 5) == .seconds(1), "waiting, burst over")
        #expect(read(&schedule, Progress(scalars: 0, rank: 1), at: 6) == .milliseconds(700), "searching places")
        #expect(read(&schedule, Progress(scalars: 0, rank: 1), at: 7) == .milliseconds(700), "still within the hold")
    }

    @Test func shorterTextOrAnOlderStateIsNotProgress() {
        var schedule = Schedule()
        _ = read(&schedule, Progress(scalars: 40, rank: 2), at: 1)
        // A different set of rows came back; nothing got longer than the best seen.
        #expect(read(&schedule, Progress(scalars: 10, rank: 2), at: 5) == .seconds(1))
    }

    @Test func notKnownActiveAfterTheBurstUsesTheFixedIntervalOfBefore() {
        var schedule = Schedule()
        #expect(read(&schedule, active: false, at: 1) == .milliseconds(650), "right after sending, not on the timeline yet")
        #expect(read(&schedule, active: false, at: 4) == .seconds(2))
    }

    @Test func afterTheWindowOnlyAnActiveAnswerKeepsPollingElseTheRecoveryInterval() {
        var schedule = Schedule()
        #expect(read(&schedule, active: false, window: false, at: 100, recovery: .seconds(15)) == .seconds(15))
        #expect(read(&schedule, active: true, window: false, at: 101) == .seconds(2))
        #expect(read(&schedule, Progress(scalars: 3, rank: 2), active: true, window: false, at: 102) == .milliseconds(700))
    }

    @Test func noDelayIsEverLongerThanTheCallersPollInterval() {
        var schedule = Schedule(ceiling: .milliseconds(100))
        #expect(read(&schedule, at: 0) == .milliseconds(100))
        #expect(read(&schedule, at: 20) == .milliseconds(100))
    }

    @Test func failuresBackOffToTheCapWithBoundedJitterAndRecoveryReturnsToTheAdaptiveRhythm() {
        var schedule = Schedule()
        let seconds = [1.0, 2, 4, 8, 15, 15, 15]
        for (index, base) in seconds.enumerated() {
            let step = schedule.afterFailure(needsPerson: false, jitter: 0.5)
            #expect(step.delay == .seconds(base))
            #expect(step.notify == (index + 1 >= 3), "told only after three failures in a row")
        }
        var low = Schedule(), high = Schedule()
        for index in 0..<5 {
            let floor = low.afterFailure(needsPerson: false, jitter: 0).delay
            let ceiling = high.afterFailure(needsPerson: false, jitter: 0.999999).delay
            let base = Duration.seconds(seconds[index])
            #expect(floor >= base * 0.8 - .milliseconds(1) && floor <= base * 0.8 + .milliseconds(1))
            #expect(ceiling <= base * 1.2 && ceiling > base * 1.19)
        }
        // One good read: the count starts over, and the rhythm is the adaptive one.
        #expect(schedule.consecutiveFailures == 7)
        #expect(read(&schedule, Progress(scalars: 4, rank: 2), at: 40) == .milliseconds(700))
        #expect(schedule.consecutiveFailures == 0)
        #expect(schedule.afterFailure(needsPerson: false, jitter: 0.5).delay == .seconds(1))
        #expect(!schedule.afterFailure(needsPerson: false, jitter: 0.5).notify)
    }

    @Test func aFailureOnlyThePersonCanFixIsShownAtOnce() {
        var schedule = Schedule()
        #expect(schedule.afterFailure(needsPerson: true, jitter: 0.5).notify)
    }

    @Test func theStatusProbeIntervalIsSeparateAndAbsentByDefault() {
        #expect(Schedule().probeDelay() == nil)
        var tuning = Schedule.Tuning.standard
        tuning.probeInterval = .milliseconds(400)
        var schedule = Schedule(tuning)
        #expect(schedule.probeDelay() == .milliseconds(400))
        #expect(read(&schedule, at: 0) == .milliseconds(650), "full reads keep their own intervals")
    }

    // MARK: #2632 an answer the server never moves

    @Test func theStallClockCountsFromTheLastChangeOfTheMostRecentlyMovedAnswer() {
        let clock = LioStallClock()
        let t0 = ContinuousClock.now
        let a = Data("a".utf8), b = Data("b".utf8)
        #expect(clock.quiet([], at: t0) == .zero)
        #expect(clock.quiet([(a, 1)], at: t0) == .zero, "first seen")
        #expect(clock.quiet([(a, 1)], at: t0.advanced(by: .seconds(100))) == .seconds(100))
        #expect(clock.quiet([(a, 2)], at: t0.advanced(by: .seconds(120))) == .zero, "it changed")
        #expect(clock.quiet([(a, 2)], at: t0.advanced(by: .seconds(200))) == .seconds(80))
        // Another answer that is moving keeps the pair from counting as stalled.
        #expect(clock.quiet([(a, 2), (b, 1)], at: t0.advanced(by: .seconds(210))) == .zero)
        #expect(clock.quiet([(a, 2), (b, 1)], at: t0.advanced(by: .seconds(250))) == .seconds(40))
        // A manual refresh starts the count again.
        clock.restart([a], at: t0.advanced(by: .seconds(300)))
        #expect(clock.quiet([(a, 2)], at: t0.advanced(by: .seconds(310))) == .seconds(10))
        // The numbers JT's coordinator approved.
        #expect(Schedule.Tuning.standard.stallSlowAfter == .seconds(180))
        #expect(Schedule.Tuning.standard.stallInterval == .seconds(30))
        #expect(Schedule.Tuning.standard.stallStopAfter == .seconds(900))
    }

    @Test func theSignatureChangesWithStateTextOrProgressOnly() throws {
        let one = try LioTimelinePage(Self.page("Hel", "answering")).turns[0]
        let same = try LioTimelinePage(Self.page("Hel", "answering")).turns[0]
        let longer = try LioTimelinePage(Self.page("Hell", "answering")).turns[0]
        let done = try LioTimelinePage(Self.page("Hel", "completed")).turns[0]
        #expect(LioTimelineSessionStall.signature(one) == LioTimelineSessionStall.signature(same))
        #expect(LioTimelineSessionStall.signature(one) != LioTimelineSessionStall.signature(longer))
        #expect(LioTimelineSessionStall.signature(one) != LioTimelineSessionStall.signature(done))
    }

    private actor ReadLog {
        private(set) var times: [ContinuousClock.Instant] = []
        private var count = 0
        let answer: @Sendable (Int) -> (String, String)
        init(answer: @escaping @Sendable (Int) -> (String, String)) { self.answer = answer }
        func read() throws -> LioTimelineWire.Page {
            times.append(.now)
            count += 1
            let (text, status) = answer(count)
            return try LioAdaptivePollingTests.page(text, status)
        }
        var reads: Int { times.count }
    }

    private func stallTuning(slowAfter: Duration = .seconds(60), interval: Duration = .milliseconds(150),
                             stopAfter: Duration = .seconds(60)) -> Schedule.Tuning {
        var tuning = Self.fast
        tuning.stallSlowAfter = slowAfter
        tuning.stallInterval = interval
        tuning.stallStopAfter = stopAfter
        return tuning
    }

    private func observe(_ log: ReadLog, tuning: Schedule.Tuning, clock: LioStallClock) -> AsyncStream<LioTimelineUpdate> {
        var adaptive = LioAdaptivePolling(tuning: tuning)
        adaptive.stallClock = clock
        let service = LioService.timeline(send: { _ in .uncertain }, read: { _, _ in try await log.read() },
                                          pollInterval: .milliseconds(5), observationWindow: .seconds(30), adaptive: adaptive)
        return service.updates!([Data("m1".utf8)])
    }

    private static func waitUntil(_ condition: () async -> Bool) async {
        while !(await condition()) { try? await Task.sleep(for: .milliseconds(2)) }
    }

    @Test(.timeLimit(.minutes(1)))
    func anUnchangedAnswerIsReadEveryStallIntervalOnceItHasNotMovedForTheSlowAfterTime() async throws {
        let log = ReadLog { _ in ("Hel", "answering") }
        // Windows are wide on purpose: on a loaded CI host the ordinary pace can be far slower than the tuning says.
        let tuning = stallTuning(slowAfter: .milliseconds(400), interval: .milliseconds(500))
        let consumer = Task { for await _ in observe(log, tuning: tuning, clock: LioStallClock()) {} }
        await Self.waitUntil { await log.reads >= 2 }
        let first = await log.times[0]
        // Wait for three reads that began well after the slow-down started.
        await Self.waitUntil { await log.times.filter { first.duration(to: $0) > .milliseconds(600) }.count >= 3 }
        consumer.cancel()
        _ = await consumer.value
        let times = await log.times
        let early = times.filter { first.duration(to: $0) < .milliseconds(300) }
        let late = times.filter { first.duration(to: $0) > .milliseconds(600) }
        #expect(early.count >= 3, "before the slow-down it read at the ordinary pace: \(early.count)")
        for (earlier, later) in zip(late, late.dropFirst()) {
            #expect(earlier.duration(to: later) >= .milliseconds(495), "slowed reads \(earlier.duration(to: later)) apart")
        }
    }

    @Test(.timeLimit(.minutes(1)))
    func anAnswerWhoseTextKeepsGrowingIsNeverSlowedOrPaused() async throws {
        let log = ReadLog { count in (String(repeating: "x", count: count), "answering") }
        let tuning = stallTuning(slowAfter: .milliseconds(20), interval: .seconds(5), stopAfter: .milliseconds(40))
        var events: [String] = []
        let began = ContinuousClock.now
        for await update in observe(log, tuning: tuning, clock: LioStallClock()) {
            if case .paused = update { events.append("paused") }
            if await log.reads >= 30, began.duration(to: .now) > .milliseconds(120) { break }
        }
        #expect(!events.contains("paused"))
        let times = await log.times
        #expect(zip(times, times.dropFirst()).allSatisfy { $0.duration(to: $1) < .seconds(1) }, "never slowed to 5 s")
    }

    @Test(.timeLimit(.minutes(1)))
    func afterTheStopTimeTheObserverPausesAndANewObservationOfTheSameAnswerPausesAtItsFirstRead() async throws {
        let clock = LioStallClock()
        let log = ReadLog { _ in ("", "sending") }
        let tuning = stallTuning(slowAfter: .milliseconds(100), interval: .milliseconds(5), stopAfter: .milliseconds(500))
        var first: [String] = []
        for await update in observe(log, tuning: tuning, clock: clock) {
            if case .paused(let ids) = update { first.append("paused:\(ids == [Data("m1".utf8)])") }
        }
        #expect(first == ["paused:true"], "the stream ended with the pause")
        let reads = await log.reads
        #expect(reads >= 2)

        // The App comes back to the front: one read, and the answer is still paused.
        var second: [String] = []
        for await update in observe(log, tuning: tuning, clock: clock) {
            if case .paused = update { second.append("paused") }
        }
        #expect(second == ["paused"])
        #expect(await log.reads == reads + 1, "no new 15 minutes for the same answer")

        // A manual refresh starts the count again: more than one read before the next pause.
        clock.restart([Data("m1".utf8)])
        for await _ in observe(log, tuning: tuning, clock: clock) {}
        #expect(await log.reads >= reads + 3)
    }

    @MainActor @Test func aPausedAnswerIsNotReadAgainUntilThePersonRefreshes() async throws {
        let page = try LioTimelinePage(Self.page("Hel", "answering"))
        let calls = Counter()
        let service = LioService(updates: { _ in
            calls.add()
            return AsyncStream { $0.yield(.snapshot(page)); $0.yield(.paused([Data("m1".utf8)])); $0.finish() }
        }) { _ in AsyncStream { $0.finish() } }
        let model = LioConversation(service: service)
        await model.refreshTimeline()
        #expect(model.pausedIDs == [Data("m1".utf8)])
        #expect(calls.value == 1)
        await model.refreshTimeline()
        #expect(calls.value == 1, "the App coming back to the front does not read a paused answer again")
        model.resumePausedReads(clock: LioStallClock())
        #expect(model.pausedIDs.isEmpty)
        await model.refreshTimeline()
        #expect(calls.value == 2, "after the person asks, it is read again")
    }

    @MainActor @Test func aPausedAnswerThatTurnsOutFinishedNoLongerOffersARefresh() async throws {
        let stuck = try LioTimelinePage(Self.page("Hel", "answering"))
        let done = try LioTimelinePage(Self.page("Hello", "completed"))
        let calls = Counter()
        let service = LioService(updates: { _ in
            calls.add()
            let first = calls.value == 1
            return AsyncStream {
                if first { $0.yield(.snapshot(stuck)); $0.yield(.paused([Data("m1".utf8)])) } else { $0.yield(.snapshot(done)) }
                $0.finish()
            }
        }) { _ in AsyncStream { $0.finish() } }
        let model = LioConversation(service: service)
        await model.refreshTimeline()
        model.resumePausedReads(clock: LioStallClock())
        await model.refreshTimeline()
        #expect(model.pausedIDs.isEmpty && model.turns.last?.status == .finished)
    }

    private static func rows(_ rows: [(id: String, answer: String, status: String)]) throws -> LioTimelinePage {
        let data = try JSONSerialization.data(withJSONObject: [
            "version": "LIO-timeline.1", "conversation_id": "lio-dialogue-0123456789abcdef0123456789abcdef",
            "messages": rows.map { ["message_id": $0.id, "text": "Q", "answer": $0.answer, "status": $0.status, "sources": []] },
            "next_before": NSNull()
        ])
        return LioTimelinePage(try LioTimelineWire.decodePage(
            data, for: "lio-dialogue-0123456789abcdef0123456789abcdef", version: .v1))
    }

    /// Review of #2860 (B1): an older answer that stalled long ago must not pause the wait for a message just sent that
    /// the timeline does not show yet.
    @Test(.timeLimit(.minutes(1)))
    func anOlderStalledAnswerDoesNotPauseTheWaitForANewMessageNotOnTheTimelineYet() async throws {
        let clock = LioStallClock()
        // The stop time is wide so a loaded CI host still reads several times before it.
        let tuning = stallTuning(slowAfter: .seconds(60), interval: .milliseconds(5), stopAfter: .seconds(1))
        let old = try Self.rows([("p", "Hel", "answering")])
        let oldTurn = old.turns[0]
        // "p" has not changed for far longer than the stop time.
        _ = clock.quiet([(oldTurn.id, LioTimelineSessionStall.signature(oldTurn))],
                        at: ContinuousClock.now.advanced(by: .seconds(-10)))
        let reads = Counter()
        var adaptive = LioAdaptivePolling(tuning: tuning)
        adaptive.stallClock = clock
        let service = LioService.timeline(send: { _ in .uncertain }, read: { _, _ in
            reads.add()
            return try LioAdaptivePollingTests.wirePage([("p", "Hel", "answering")])
        }, pollInterval: .milliseconds(5), observationWindow: .seconds(30), adaptive: adaptive)
        var paused: Set<Data>?
        for await update in service.updates!([Data("m1".utf8)]) {
            if case .paused(let ids) = update { paused = ids }
        }
        #expect(reads.value >= 5, "the new message was waited for, not paused at the first read: \(reads.value) reads")
        #expect(paused?.contains(Data("m1".utf8)) == true, "when it did pause, after the stop time, it named the new message")
        #expect(LioTimelineSessionStall.entries(old.turns, waiting: [Data("m1".utf8)]).map(\.id) == [Data("m1".utf8)])
        #expect(LioTimelineSessionStall.entries(old.turns, waiting: []).map(\.id) == [oldTurn.id])
    }

    private static func wirePage(_ rows: [(String, String, String)]) throws -> LioTimelineWire.Page {
        let data = try JSONSerialization.data(withJSONObject: [
            "version": "LIO-timeline.1", "conversation_id": "lio-dialogue-0123456789abcdef0123456789abcdef",
            "messages": rows.map { ["message_id": $0.0, "text": "Q", "answer": $0.1, "status": $0.2, "sources": []] },
            "next_before": NSNull()
        ])
        return try LioTimelineWire.decodePage(data, for: "lio-dialogue-0123456789abcdef0123456789abcdef", version: .v1)
    }

    /// A paused answer that a later read (for another answer still followed) shows finished stops offering a refresh,
    /// without the person refreshing it.
    @MainActor @Test func aPausedAnswerShownFinishedByAReadForAnotherAnswerDropsItsRefresh() async throws {
        let first = try Self.rows([("p", "Hel", "answering"), ("q", "Hi", "answering")])
        let second = try Self.rows([("p", "Hello", "completed"), ("q", "Hi", "answering")])
        let calls = Counter()
        let service = LioService(updates: { _ in
            calls.add()
            let isFirst = calls.value == 1
            return AsyncStream {
                if isFirst { $0.yield(.snapshot(first)); $0.yield(.paused([Data("p".utf8)])) } else { $0.yield(.snapshot(second)) }
                $0.finish()
            }
        }) { _ in AsyncStream { $0.finish() } }
        let model = LioConversation(service: service)
        await model.refreshTimeline()
        #expect(model.pausedIDs == [Data("p".utf8)])
        await model.refreshTimeline()
        #expect(calls.value == 2, "q is still followed, so the timeline is read")
        #expect(model.pausedIDs.isEmpty, "p is finished: no refresh offered any more")
    }

    /// The send's own observation pausing: the question stays as it was (not "no answer yet"), the send is over and the
    /// message offers a refresh.
    @MainActor @Test func aSendWhoseAnswerPausesKeepsItsStateAndOffersARefresh() async throws {
        let service = LioService(updates: nil) { question in
            AsyncStream { $0.yield(.paused([question.id])); $0.finish() }
        }
        let model = LioConversation(service: service)
        #expect(model.send("Where is the metro?", language: .english))
        let question = try #require(model.pending)
        await model.receive(question)
        #expect(model.pending == nil)
        #expect(model.pausedIDs == [question.id])
        #expect(model.turns.last?.status == .thinking)
    }

    /// Defensive: a pause naming only other answers does not leave the question waiting forever without a refresh.
    @MainActor @Test func aPauseThatDoesNotNameTheQuestionEndsItsWaitAsBefore() async throws {
        let service = LioService(updates: nil) { _ in
            AsyncStream { $0.yield(.paused([Data("other".utf8)])); $0.finish() }
        }
        let model = LioConversation(service: service)
        #expect(model.send("Where is the metro?", language: .english))
        let question = try #require(model.pending)
        await model.receive(question)
        #expect(model.pausedIDs.isEmpty)
        #expect(model.turns.last?.status == .failed(.waiting))
    }

    /// #2632 (third part): a message waited for that never shows on the timeline, with nothing active, was read every
    /// recovery interval for as long as the chat stayed open. Now it is slowed, then paused, like a stalled answer.
    private func missing(_ reads: Counter, times: TimeLog? = nil, tuning: Schedule.Tuning,
                         clock: LioStallClock) -> AsyncStream<LioTimelineUpdate> {
        var adaptive = LioAdaptivePolling(tuning: tuning)
        adaptive.stallClock = clock
        let service = LioService.timeline(send: { _ in .uncertain }, read: { _, _ in
            reads.add()
            times?.add()
            return try LioAdaptivePollingTests.wirePage([("p", "Hello", "completed")])
        }, pollInterval: .milliseconds(5), observationWindow: .milliseconds(20), recoveryInterval: .milliseconds(5),
           adaptive: adaptive)
        return service.updates!([Data("m1".utf8)])
    }

    private final class TimeLog: @unchecked Sendable {
        private let lock = NSLock()
        private var stamps: [ContinuousClock.Instant] = []
        func add() { lock.withLock { stamps.append(.now) } }
        var times: [ContinuousClock.Instant] { lock.withLock { stamps } }
    }

    @Test(.timeLimit(.minutes(1)))
    func aMessageThatNeverShowsWithNothingActiveIsReadLessOftenAfterTheSlowAfterTime() async throws {
        let reads = Counter(), log = TimeLog()
        // Windows are wide on purpose: on a loaded CI host the recovery pace can be far slower than the tuning says.
        let tuning = stallTuning(slowAfter: .milliseconds(400), interval: .milliseconds(500))
        let consumer = Task { for await _ in missing(reads, times: log, tuning: tuning, clock: LioStallClock()) {} }
        await Self.waitUntil { log.times.count >= 2 }
        let first = log.times[0]
        await Self.waitUntil { log.times.filter { first.duration(to: $0) > .milliseconds(600) }.count >= 3 }
        consumer.cancel()
        _ = await consumer.value
        let times = log.times
        let early = times.filter { first.duration(to: $0) < .milliseconds(300) }
        let late = times.filter { first.duration(to: $0) > .milliseconds(600) }
        #expect(early.count >= 3, "before, the recovery interval as before: \(early.count)")
        for (earlier, later) in zip(late, late.dropFirst()) {
            #expect(earlier.duration(to: later) >= .milliseconds(495), "slowed reads \(earlier.duration(to: later)) apart")
        }
    }

    @Test(.timeLimit(.minutes(1)))
    func aMessageThatNeverShowsIsPausedAfterTheStopTimeAndStaysPausedAcrossObservations() async throws {
        let clock = LioStallClock()
        let reads = Counter()
        let tuning = stallTuning(slowAfter: .milliseconds(100), interval: .milliseconds(5), stopAfter: .milliseconds(500))
        var paused: [Set<Data>] = []
        for await update in missing(reads, tuning: tuning, clock: clock) {
            if case .paused(let ids) = update { paused.append(ids) }
        }
        #expect(paused == [[Data("m1".utf8)]], "the stream ended with the pause of the missing message")
        let count = reads.value
        #expect(count >= 3)
        var again: [Set<Data>] = []
        for await update in missing(reads, tuning: tuning, clock: clock) {
            if case .paused(let ids) = update { again.append(ids) }
        }
        #expect(again == [[Data("m1".utf8)]])
        #expect(reads.value == count + 1, "a new observation reads once and pauses: no new 15 minutes")
    }

    @Test(.timeLimit(.minutes(1)))
    func aMessageThatShowsSettledEndsTheObservationAsBeforeWithoutAPause() async throws {
        let clock = LioStallClock()
        var adaptive = LioAdaptivePolling(tuning: stallTuning(slowAfter: .milliseconds(1), interval: .milliseconds(1),
                                                              stopAfter: .milliseconds(1)))
        adaptive.stallClock = clock
        let service = LioService.timeline(send: { _ in .uncertain }, read: { _, _ in
            try LioAdaptivePollingTests.wirePage([("m1", "Hello", "completed")])
        }, pollInterval: .milliseconds(5), observationWindow: .milliseconds(20), recoveryInterval: .milliseconds(5),
           adaptive: adaptive)
        var events: [String] = []
        for await update in service.updates!([Data("m1".utf8)]) {
            if case .paused = update { events.append("paused") } else { events.append("other") }
        }
        #expect(events == ["other"], "found and settled: one snapshot and the end, as before")
    }

    private final class Counter: @unchecked Sendable {
        private let lock = NSLock()
        private var count = 0
        func add() { lock.withLock { count += 1 } }
        var value: Int { lock.withLock { count } }
    }

    // MARK: observer

    private static let fast = Schedule.Tuning(
        burstWindow: .milliseconds(30), burstInterval: .milliseconds(1), streamingInterval: .milliseconds(1),
        holdFast: .milliseconds(30), mediumInterval: .milliseconds(2), mediumUntil: .milliseconds(80),
        backoff: [.milliseconds(2), .milliseconds(4), .milliseconds(8)], jitterFraction: 0.2, noticeThreshold: 3,
        pausedCheckInterval: .milliseconds(1))

    private static func page(_ answer: String, _ status: String) throws -> LioTimelineWire.Page {
        let data = try JSONSerialization.data(withJSONObject: [
            "version": "LIO-timeline.1", "conversation_id": "lio-dialogue-0123456789abcdef0123456789abcdef",
            "messages": [["message_id": "m1", "text": "Q", "answer": answer, "status": status, "sources": []]],
            "next_before": NSNull()
        ])
        return try LioTimelineWire.decodePage(data, for: "lio-dialogue-0123456789abcdef0123456789abcdef", version: .v1)
    }

    private actor Script {
        var results: [Result<(String, String), URLError>]
        private(set) var reads = 0
        init(_ results: [Result<(String, String), URLError>]) { self.results = results }
        func read() throws -> LioTimelineWire.Page {
            reads += 1
            let next = results.count > 1 ? results.removeFirst() : results[0]
            switch next {
            case .success(let value): return try LioAdaptivePollingTests.page(value.0, value.1)
            case .failure(let error): throw error
            }
        }
    }

    private final class Flag: @unchecked Sendable {
        private let lock = NSLock()
        private var value: Bool
        init(_ value: Bool) { self.value = value }
        var current: Bool { get { lock.withLock { value } } set { lock.withLock { value = newValue } } }
    }

    private func updates(_ script: Script, adaptive: LioAdaptivePolling?, window: Duration = .seconds(30),
                         interval: Duration = .milliseconds(5)) -> AsyncStream<LioTimelineUpdate> {
        let service = LioService.timeline(send: { _ in .uncertain }, read: { _, _ in try await script.read() },
                                          pollInterval: interval, observationWindow: window, adaptive: adaptive)
        return service.updates!([Data("m1".utf8)])
    }

    @Test(.timeLimit(.minutes(1)))
    func aFlakyReadIsNotShownUntilThreeFailuresInARowAndTheAnswerStillArrives() async throws {
        let script = Script([.failure(URLError(.timedOut)), .failure(URLError(.timedOut)), .success(("Hel", "answering")),
                             .failure(URLError(.notConnectedToInternet)), .failure(URLError(.notConnectedToInternet)),
                             .failure(URLError(.notConnectedToInternet)), .success(("Hello", "completed"))])
        var events: [String] = []
        for await update in updates(script, adaptive: LioAdaptivePolling(tuning: Self.fast)) {
            switch update {
            case .failed(let problem): events.append("failed:\(problem.diagnosis.category)")
            case .snapshot(let page): events.append("snapshot:\(page.turns.first?.answer ?? "")")
            case .paused: events.append("paused")
            }
        }
        // Two failures are silent; the snapshot resets the count; three in a row are shown (the third one only).
        #expect(events == ["snapshot:Hel", "failed:network", "snapshot:Hello"])
        #expect(await script.reads == 7)
    }

    @Test(.timeLimit(.minutes(1)))
    func withTheFlagOffTheFirstFailedReadIsShownAtOnceAsBefore() async throws {
        let script = Script([.failure(URLError(.timedOut)), .success(("Hello", "completed"))])
        var events: [String] = []
        for await update in updates(script, adaptive: nil, interval: .milliseconds(1)) {
            switch update {
            case .failed: events.append("failed")
            case .snapshot(let page): events.append("snapshot:\(page.turns.first?.answer ?? "")")
            case .paused: events.append("paused")
            }
        }
        #expect(events == ["failed", "snapshot:Hello"])
    }

    @Test(.timeLimit(.minutes(1)))
    func aFailureThatNeedsSignInIsShownAtOnceNotAfterThreeReads() async throws {
        let service = LioService.timeline(send: { _ in .uncertain },
            read: { _, _ in throw MessageHTTPFailure.credentialsUnavailable },
            pollInterval: .milliseconds(5), observationWindow: .seconds(30), adaptive: LioAdaptivePolling(tuning: Self.fast))
        let observed = service.updates!([Data("m1".utf8)])
        var first: LioTimelineUpdate?
        for await update in observed { first = update; break }
        guard case .failed(let problem)? = first else { Issue.record("expected an immediate failure"); return }
        #expect(problem.needsReconnect)
    }

    @Test(.timeLimit(.minutes(1)))
    func inTheBackgroundNothingIsRequestedAndTheForegroundReadsAtOnce() async throws {
        let script = Script([.success(("", "sending"))])
        let foreground = Flag(false)
        var adaptive = LioAdaptivePolling(tuning: Self.fast)
        adaptive.isForeground = { foreground.current }
        let stream = updates(script, adaptive: adaptive)
        let consumer = Task { var count = 0; for await _ in stream { count += 1 }; return count }
        try await Task.sleep(for: .milliseconds(60))
        #expect(await script.reads == 0, "background: no request at all")
        foreground.current = true
        while await script.reads == 0 { try await Task.sleep(for: .milliseconds(1)) }
        #expect(await script.reads >= 1, "foreground: a read follows at once")
        // Back to the background mid-observation: the reads stop.
        foreground.current = false
        try await Task.sleep(for: .milliseconds(20))
        let paused = await script.reads
        try await Task.sleep(for: .milliseconds(60))
        #expect(await script.reads == paused)
        consumer.cancel()
        _ = await consumer.value
    }

    // MARK: measurement

    /// A fake server: no text until `first`, then the answer grows every 200 ms until it completes at `finish`.
    private struct FakeServer {
        let first: Double
        let finish: Double = 8
        func state(at time: Double) -> (scalars: Int, rank: Int, done: Bool) {
            if time >= finish { return (160, 3, true) }
            if time < first { return (0, 0, false) }
            return (max(1, Int((time - first) / 0.2) * 8), 2, false)
        }
    }

    struct Run: Equatable { var firstText: Double; var done: Double; var reads: Int; var peak: Double }

    /// Drives a policy against the fake server in virtual time. A read takes `rtt`; it sees the server in the middle of it;
    /// the next one is scheduled after the answer arrives, as in the observer (it sleeps after each read).
    private func simulate(first: Double, rtt: Double, next: (Progress, Bool, Double) -> Double) -> Run {
        let server = FakeServer(first: first)
        var time = 0.0, reads = 0, firstText: Double?
        var shortest = Double.infinity
        while time < 90 {
            reads += 1
            let seen = server.state(at: time + rtt / 2)
            let arrived = time + rtt
            if seen.scalars > 0, firstText == nil { firstText = arrived }
            if seen.done { return Run(firstText: firstText ?? arrived, done: arrived, reads: reads, peak: 1 / shortest) }
            let delay = next(Progress(scalars: seen.scalars, rank: seen.rank), true, arrived)
            shortest = min(shortest, rtt + delay)
            time = arrived + delay
        }
        return Run(firstText: firstText ?? 90, done: 90, reads: reads, peak: 1 / shortest)
    }

    private func old(first: Double, rtt: Double) -> Run { simulate(first: first, rtt: rtt) { _, _, _ in 2 } }

    private func adaptive(first: Double, rtt: Double) -> Run {
        var schedule = Schedule()
        return simulate(first: first, rtt: rtt) { progress, active, at in
            let delay = schedule.afterRead(progress, knownActive: active, withinWindow: at < 90, at: .seconds(at), recovery: nil)
            return Double(delay.components.seconds) + Double(delay.components.attoseconds) / 1e18
        }
    }

    /// How long after the text exists the person sees it (arrival of the first read that saw it, minus `first`).
    private func lag(_ run: Run, first: Double) -> Double { run.firstText - first }

    @Test func firstVisibleTextArrivesSoonerOnAverageAndInTheWorstCaseWithBoundedRequests() {
        let rtt = 0.2
        var rows = ["| first text at | old: text seen | new: text seen | old: reads | new: reads | old: done seen | new: done seen |",
                    "|---|---|---|---|---|---|---|"]
        for first in [0.4, 1.2, 3.0, 6.0] {
            let before = old(first: first, rtt: rtt), after = adaptive(first: first, rtt: rtt)
            rows.append(String(format: "| %.1f s | %.2f s | %.2f s | %d | %d | %.2f s | %.2f s |", first, before.firstText,
                               after.firstText, before.reads, after.reads, before.done, after.done))
            #expect(after.peak <= 1 / (0.65 + rtt) + 0.0001, "never faster than the burst interval plus the round trip")
            #expect(after.done <= before.done + 0.0001)
            #expect(after.reads <= 12, "an 8 s answer costs at most 12 reads (old: 5)")
        }
        // The same over every moment the first text can appear (0.1 s to 7.5 s, every 50 ms).
        var oldLags: [Double] = [], newLags: [Double] = []
        for step in 2...150 {
            let first = Double(step) * 0.05
            oldLags.append(lag(old(first: first, rtt: rtt), first: first))
            newLags.append(lag(adaptive(first: first, rtt: rtt), first: first))
        }
        func mean(_ values: [Double]) -> Double { values.reduce(0, +) / Double(values.count) }
        func p95(_ values: [Double]) -> Double { values.sorted()[Int(Double(values.count) * 0.95)] }
        rows.append(String(format: "| mean wait for the text once it exists | %.2f s | %.2f s | | | | |", mean(oldLags), mean(newLags)))
        rows.append(String(format: "| p95 wait | %.2f s | %.2f s | | | | |", p95(oldLags), p95(newLags)))
        rows.append(String(format: "| worst wait | %.2f s | %.2f s | | | | |", oldLags.max()!, newLags.max()!))
        #expect(mean(newLags) < mean(oldLags))
        #expect(p95(newLags) < p95(oldLags))
        #expect(newLags.max()! <= oldLags.max()! + 0.0001)
        print("ADAPTIVE-POLLING-TABLE\n" + rows.joined(separator: "\n"))
    }

    @Test func theOldRhythmReallyIsTheFixedTwoSeconds() {
        let run = old(first: 0.4, rtt: 0.2)
        // Reads at 0 s and 2.2 s: the text that existed at 0.4 s was seen at 2.4 s (the second read arrives at 2.4 s).
        #expect(abs(run.firstText - 2.4) < 0.0001)
    }
}
