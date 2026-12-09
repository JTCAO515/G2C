import Foundation
import Testing
@testable import CJLioUser

/// 58.2 perf: the schedule of the status probe (LIO-timeline-status.1), driven by a fake clock. Every time is the offset
/// since the observation started, in seconds.
struct LioProbeScheduleTests {
    typealias Reading = LioStatusReading
    typealias Schedule = LioProbeSchedule

    private func schedule(interval: Duration = .milliseconds(400), watching: Set<Data> = []) -> Schedule {
        var tuning = LioPollSchedule.Tuning.standard
        tuning.probeInterval = interval
        return Schedule(tuning, watching: watching)
    }

    private func reading(_ revision: Int, id: String = "m1", settled: Bool = false) -> Schedule.Outcome {
        .reading(Reading(messageID: id, revision: revision, settled: settled))
    }

    private func at(_ seconds: Double) -> Duration { .milliseconds(Int((seconds * 1000).rounded())) }

    private func millis(_ duration: Duration) -> Int {
        Int((Double(duration.components.seconds) * 1000 + Double(duration.components.attoseconds) / 1e15).rounded())
    }

    /// Runs the schedule like the observer would, with a probe that always takes `probeRTT` and a full read `readRTT`.
    /// Returns the action log: (kind, start second).
    private struct Run {
        var schedule: Schedule
        var time = 0.0
        var probes: [Double] = []
        var reads: [(start: Double, end: Double)] = []
        let probeRTT: Double, readRTT: Double
        init(_ schedule: Schedule, probeRTT: Double = 0.1, readRTT: Double = 0.2) {
            self.schedule = schedule
            self.probeRTT = probeRTT
            self.readRTT = readRTT
        }

        private func clock(_ seconds: Double) -> Duration { .milliseconds(Int((seconds * 1000).rounded())) }

        /// Plays until `until`; `answer(time)` is what a probe taken at that moment says.
        mutating func play(until: Double, answer: (Double) -> Schedule.Outcome) {
            while time < until {
                switch schedule.next(at: clock(time)) {
                case .finished:
                    return
                case .wait(let pause):
                    time += max(0.001, Double(pause.components.seconds) + Double(pause.components.attoseconds) / 1e18)
                case .probe:
                    probes.append(time)
                    let outcome = answer(time + probeRTT / 2)
                    time += probeRTT
                    schedule.probed(outcome, at: clock(time), jitter: 0.5)
                case .fullRead:
                    reads.append((time, time + readRTT))
                    time += readRTT
                    schedule.fullReadDone(at: clock(time))
                }
            }
        }
    }

    // MARK: when a full read happens

    @Test func theFirstThingIsOneProbeAndThenOneFullReadBecauseNothingIsSavedYet() {
        var probe = schedule()
        #expect(probe.next(at: .zero) == .probe)
        probe.probed(reading(0), at: at(0.1))
        #expect(probe.next(at: at(0.1)) == .fullRead)
        probe.fullReadDone(at: at(0.3))
        #expect(probe.next(at: at(0.3)) == .wait(.milliseconds(200)), "the next probe is 400 ms after the first")
    }

    @Test func aFullReadHappensOnlyWhenTheReadingChanged() {
        var run = Run(schedule())
        var revision = 0
        run.play(until: 1.6) { time in
            if time > 0.95 && revision == 0 { revision = 1 }
            return reading(revision)
        }
        // Probes at 0 and 0.5, 0.9 (+0.1 RTT each) ... the one after the change starts a full read; none before.
        #expect(run.reads.count == 2, "the baseline and the one change: \(run.reads)")
        #expect(run.reads[0].start == 0.1)
        #expect(run.reads[1].start >= 0.95)
    }

    @Test func eachDifferenceInIDRevisionOrSettledIsAChange() {
        var probe = schedule()
        probe.probed(reading(1), at: at(0.1))
        probe.fullReadDone(at: at(0.3))
        probe.probed(reading(1), at: at(1.0))
        #expect(probe.next(at: at(1.0)) == .wait(.milliseconds(400)), "same: nothing to read")
        probe.probed(reading(2), at: at(1.5))
        #expect(probe.next(at: at(1.5)) == .fullRead, "revision")
        probe.fullReadDone(at: at(1.7))
        probe.probed(reading(2, id: "m2"), at: at(2.5))
        #expect(probe.next(at: at(2.5)) == .fullRead, "a new message")
        probe.fullReadDone(at: at(2.7))
        probe.probed(reading(2, id: "m2", settled: true), at: at(3.5))
        #expect(probe.next(at: at(3.5)) == .fullRead, "settled turned true")
    }

    @Test func aChangeSeenBeforeTheFloorWaitsForItAndTheFloorIsSixHundredFiftyMilliseconds() {
        var probe = schedule()
        probe.probed(reading(0), at: at(0.1))
        probe.fullReadDone(at: at(1.0))
        probe.probed(reading(1), at: at(1.1))
        #expect(probe.next(at: at(1.1)) == .wait(.milliseconds(550)), "650 ms after the read ended at 1.0")
        #expect(probe.next(at: at(1.649)) == .wait(.milliseconds(1)))
        #expect(probe.next(at: at(1.65)) == .fullRead)
        #expect(LioPollSchedule.Tuning.standard.probeFullReadFloor == .milliseconds(650))
    }

    @Test func noTwoFullReadsAreCloserThanTheFloorOverAnyAnswerAndAnyProbeOutcomes() {
        // A busy answer (revision up every 100 ms) and then flaky probes: reads still never come closer than 650 ms.
        var run = Run(schedule(), probeRTT: 0.05, readRTT: 0.15)
        var count = 0
        run.play(until: 30) { time in
            count += 1
            if count % 11 == 0 { return .rateLimited }
            if count % 17 == 0 { return .failed }
            return reading(Int(time * 10))
        }
        #expect(run.reads.count > 10)
        for (earlier, later) in zip(run.reads, run.reads.dropFirst()) {
            #expect(later.start - earlier.end >= 0.65 - 0.0011, "read at \(later.start) after one ending \(earlier.end)")
        }
    }

    @Test func aSettledAnswerBeingWaitedForIsReadOnceAndProbingStops() {
        var probe = schedule(watching: [Data("m1".utf8)])
        probe.probed(reading(3), at: at(0.1))
        probe.fullReadDone(at: at(0.3))
        probe.probed(reading(7, settled: true), at: at(1.0))
        #expect(probe.next(at: at(1.0)) == .fullRead)
        #expect(!probe.settledReadDone)
        probe.fullReadDone(at: at(1.2))
        #expect(probe.settledReadDone)
        #expect(probe.next(at: at(1.2)) == .finished)
        #expect(probe.next(at: at(60)) == .finished, "nothing more is asked")
    }

    /// #2632: the 60 s count for the messages, not for each observation: time an earlier observation already spent
    /// probing them shortens this one's limit, and a spent budget means no probe at all.
    @Test func probingTimeAlreadySpentOnTheMessagesShortensTheLimit() {
        var tuning = LioPollSchedule.Tuning.standard
        tuning.probeInterval = .milliseconds(400)
        var run = Run(Schedule(tuning, watching: [Data("m1".utf8)], alreadyUsed: .seconds(50)))
        run.play(until: 300) { _ in reading(0) }
        #expect(run.time < 10.5, "probing ended 10 s in (50 s were already spent): \(run.time)")
        #expect(run.probes.count > 15 && run.probes.allSatisfy { $0 < 10 }, "probes: \(run.probes.count)")
        #expect(run.schedule.next(at: at(10)) == .finished)

        let spent = Schedule(tuning, watching: [Data("m1".utf8)], alreadyUsed: .seconds(60))
        #expect(spent.next(at: .zero) == .finished, "nothing is probed once the budget is spent")
        let over = Schedule(tuning, watching: [Data("m1".utf8)], alreadyUsed: .seconds(3600))
        #expect(over.next(at: .zero) == .finished)

        // Nothing spent (the first observation): exactly the #2635 behaviour.
        var fresh = Schedule(tuning, watching: [Data("m1".utf8)], alreadyUsed: .zero)
        fresh.probed(reading(0), at: at(0.1))
        fresh.fullReadDone(at: at(0.3))
        #expect(fresh.next(at: at(59.9)) != .finished)
        #expect(fresh.next(at: at(60)) == .finished)
        // A wait never runs past the shortened limit.
        var short = Schedule(tuning, watching: [Data("m1".utf8)], alreadyUsed: .milliseconds(59_800))
        short.probed(reading(0), at: at(0.0))
        short.fullReadDone(at: at(0.05))
        short.probed(reading(0), at: at(0.1))
        #expect(short.next(at: at(0.1)) == .wait(at(0.1)), "waits until the limit (0.2 s), not the next probe at 0.5 s")
    }

    /// #2632: the shared record of when each awaited message was first probed.
    @Test func theProbeBudgetCountsFromTheFirstProbeOfTheEarliestMessage() {
        let budget = LioProbeBudget()
        let t0 = ContinuousClock.now
        let a = Data("a".utf8), b = Data("b".utf8)
        #expect(budget.used(by: [], at: t0) == .zero, "an observation that waits for nothing has no budget")
        #expect(budget.used(by: [a], at: t0) == .zero, "first observation of a message")
        #expect(budget.used(by: [a], at: t0.advanced(by: .seconds(20))) == .seconds(20))
        #expect(budget.used(by: [b], at: t0.advanced(by: .seconds(30))) == .zero, "another message has its own")
        #expect(budget.used(by: [a, b], at: t0.advanced(by: .seconds(40))) == .seconds(40), "the earliest counts")
        // Old entries are dropped when a new message comes, long after any limit.
        let later = t0.advanced(by: LioProbeBudget.retention + .seconds(20))
        #expect(budget.used(by: [Data("c".utf8)], at: later) == .zero)
        #expect(budget.used(by: [a], at: later) == .zero, "a's entry was older than the retention and was dropped")
        #expect(budget.used(by: [b], at: later) == LioProbeBudget.retention - .seconds(10), "b's was not")
    }

    /// #2635: a row the server never moves (`sending`, or `answering` without text) is probed for 60 s at most.
    @Test func aRowTheServerNeverMovesIsProbedForAtMostSixtySeconds() {
        #expect(LioPollSchedule.Tuning.standard.probeLimit == .seconds(60))
        var run = Run(schedule())
        run.play(until: 300) { _ in reading(0) }
        #expect(run.time < 60.5, "probing ended at the limit, not at the end of the run: \(run.time)")
        #expect(run.probes.count > 100, "the probe ran at its own pace until then: \(run.probes.count)")
        #expect(run.probes.allSatisfy { $0 < 60 } && run.reads.allSatisfy { $0.start < 60 })
        #expect(run.probes.last.map { $0 > 59 } == true, "and right up to it")
        // The safety net (2 s after the end of the last read) went on meanwhile.
        #expect(zip(run.reads, run.reads.dropFirst()).allSatisfy { $1.start - $0.end < 2.5 } && run.reads.count > 20,
                "reads: \(run.reads.map(\.start))")
        #expect(run.schedule.next(at: at(60)) == .finished)
        #expect(run.schedule.next(at: at(600)) == .finished)
        // A wait never runs past the limit.
        var quiet = schedule()
        quiet.probed(reading(0), at: at(59.7))
        quiet.fullReadDone(at: at(59.8))
        #expect(quiet.next(at: at(59.8)) == .wait(.milliseconds(200)))
    }

    @Test func theFirstReadThatShowsTheAnswerStreamingEndsProbingForGood() {
        var probe = schedule()
        probe.probed(reading(0), at: at(0.1))
        probe.fullReadDone(at: at(0.3))
        probe.probed(reading(1), at: at(1.0))
        #expect(probe.next(at: at(1.0)) == .fullRead, "revision moved, no text yet: probing goes on")
        probe.fullReadDone(at: at(1.2), streaming: false)
        #expect(probe.next(at: at(1.2)) != .finished)
        probe.probed(reading(2), at: at(1.8))
        probe.fullReadDone(at: at(2.0), streaming: true)
        #expect(probe.streamingStarted)
        #expect(probe.next(at: at(2.0)) == .finished)
        #expect(probe.next(at: at(30)) == .finished, "no probe and no probe-driven read after the first text")
    }

    @Test func untilTheFirstTextAQuietAnswerIsStillReadEveryTwoSecondsAndNeverCloserThanTheFloor() {
        var run = Run(schedule())
        run.play(until: 10) { _ in reading(0) }
        #expect(run.reads.count >= 4)
        for (earlier, later) in zip(run.reads, run.reads.dropFirst()) {
            #expect(later.start - earlier.end >= 0.65 - 0.0011)
            #expect(later.start - earlier.end <= 2.101)
        }
    }

    @Test func anAlreadySettledAnswerIsReadOnceAndThatIsAll() {
        var probe = schedule()
        probe.probed(reading(9, settled: true), at: at(0.1))
        #expect(probe.next(at: at(0.1)) == .fullRead)
        probe.fullReadDone(at: at(0.3))
        #expect(probe.next(at: at(0.3)) == .finished)
    }

    @Test func aSettledAnswerNobodyIsWaitingForDoesNotEndProbing() {
        var probe = schedule(watching: [Data("m2".utf8)])
        probe.probed(reading(9, id: "m1", settled: true), at: at(0.1))
        probe.fullReadDone(at: at(0.3))
        #expect(probe.next(at: at(0.3)) != .finished, "m2 is the one being waited for, and it has not shown up")
        probe.probed(reading(0, id: "m2"), at: at(1.0))
        #expect(probe.next(at: at(1.0)) == .fullRead)
    }

    @Test func noMessageYetIsReadOnceThenWaitedFor() {
        var probe = schedule()
        probe.probed(.reading(nil), at: at(0.1))
        #expect(probe.next(at: at(0.1)) == .fullRead)
        probe.fullReadDone(at: at(0.3))
        probe.probed(.reading(nil), at: at(0.9))
        #expect(probe.next(at: at(0.9)) == .wait(.milliseconds(400)))
        probe.probed(reading(0), at: at(1.5))
        #expect(probe.next(at: at(1.5)) == .fullRead, "the first message appeared")
    }

    // MARK: the safety net

    @Test func aFullReadHappensAtLeastEveryTwoSecondsHoweverQuietTheProbeIs() {
        var run = Run(schedule())
        run.play(until: 12) { _ in reading(0) }
        let starts = run.reads.map(\.start)
        #expect(starts.count >= 5)
        for (earlier, later) in zip(run.reads, run.reads.dropFirst()) {
            let gap = later.start - earlier.end
            #expect(gap >= 1.999 && gap <= 2.101, "every 2 s after the last one ended (a probe may be under way): \(gap)")
        }
        #expect(LioPollSchedule.Tuning.standard.probeFallbackFullRead == .seconds(2))
    }

    @Test func theNextWakeUpIsTheEarlierOfTheNextProbeAndTheSafetyNet() {
        var probe = schedule()
        probe.probed(reading(0), at: at(0.1))
        probe.fullReadDone(at: at(0.3))
        probe.probed(reading(0), at: at(1.9))
        // Next probe at 2.3, the safety net at 2.3 too; nudge: a probe at 1.8 makes the next one 2.2, before the net.
        #expect(probe.next(at: at(1.9)) == .wait(.milliseconds(400)))
        probe.probed(reading(0), at: at(2.0))
        #expect(probe.next(at: at(2.0)) == .wait(.milliseconds(300)), "the net at 2.3 comes before the probe at 2.4")
        #expect(probe.next(at: at(2.3)) == .fullRead)
    }

    // MARK: limits and failures

    @Test func aMissingEndpointGoesBackToFullReadsOnlyForGood() {
        var probe = schedule()
        probe.probed(reading(0), at: at(0.1))
        probe.fullReadDone(at: at(0.3))
        probe.probed(.unavailable, at: at(0.8))
        #expect(probe.mode == .fullReadsOnly && probe.sawUnavailable)
        #expect(probe.next(at: at(0.8)) == .finished)
        probe.probed(reading(5), at: at(0.9))
        #expect(probe.next(at: at(0.9)) == .finished, "whatever a later probe says, nothing waits on it any more")
    }

    @Test func aMissingEndpointOnTheVeryFirstProbeIsTheSame() {
        var probe = schedule()
        probe.probed(.unavailable, at: at(0.1))
        #expect(probe.next(at: at(0.1)) == .finished && probe.sawUnavailable)
    }

    @Test func aLostSignInEndsProbingForThisObservationOnlyAndIsNotRemembered() {
        var probe = schedule()
        probe.probed(.sessionInvalid, at: at(0.1))
        #expect(probe.next(at: at(0.1)) == .finished)
        #expect(!probe.sawUnavailable)
    }

    @Test func aLimitedProbeBacksOffAndNeverStopsProbing() {
        var run = Run(schedule())
        run.play(until: 40) { _ in .rateLimited }
        #expect(run.schedule.mode == .probing, "429 never ends probing")
        // Probe starts are one probe round trip plus the backoff apart: 1, 2, 4, 8, 8 ... seconds.
        let gaps = zip(run.probes, run.probes.dropFirst()).map { ($1 - $0 - 0.1) }
        #expect(gaps.count >= 5)
        for (gap, expected) in zip(gaps, [1.0, 2, 4, 8, 8]) { #expect(abs(gap - expected) < 0.002, "gap \(gap)") }
        // The slow safety net kept reading meanwhile, and only that.
        #expect(run.reads.count >= 6)
    }

    @Test func aLimitedProbeIsNotAskedAgainBeforeTheBackoffEndsButTheSafetyNetStillReads() {
        var probe = schedule()
        probe.probed(reading(0), at: at(0.1))
        probe.fullReadDone(at: at(0.3))
        probe.probed(.rateLimited, at: at(0.8))   // backoff 1 s: next probe at 1.8; the net is due at 2.3
        #expect(probe.next(at: at(1.0)) == .wait(.milliseconds(800)))
        #expect(probe.next(at: at(1.8)) == .probe)
        probe.probed(.rateLimited, at: at(1.9))   // backoff 2 s: next probe at 3.9
        #expect(probe.next(at: at(2.3)) == .fullRead, "a limited server still gets the slow safety net")
        probe.fullReadDone(at: at(2.5))
        #expect(probe.next(at: at(2.5)) == .wait(.milliseconds(1400)), "3.9 is the next probe")
    }

    @Test func theBackoffJitterIsBoundedAndAGoodProbeStartsTheCountOver() {
        var low = schedule(), high = schedule()
        low.probed(reading(0), at: .zero); low.fullReadDone(at: .zero)
        high.probed(reading(0), at: .zero); high.fullReadDone(at: .zero)
        low.probed(.rateLimited, at: .zero, jitter: 0)
        high.probed(.rateLimited, at: .zero, jitter: 0.999999)
        // Next probe: 1 s -20% / +20% after the 429.
        guard case .wait(let floor) = low.next(at: .zero), case .wait(let ceiling) = high.next(at: .zero) else {
            Issue.record("expected both to wait"); return
        }
        #expect(millis(floor) == 800 && millis(ceiling) == 1200)
        var again = schedule()
        again.probed(reading(0), at: .zero); again.fullReadDone(at: .zero)
        again.probed(.rateLimited, at: .zero); again.probed(.rateLimited, at: .zero)
        again.probed(reading(0), at: at(3))
        again.fullReadDone(at: at(3))
        again.probed(.rateLimited, at: at(3.5))
        guard case .wait(let restarted) = again.next(at: at(3.5)) else { Issue.record("expected a wait"); return }
        #expect(millis(restarted) == 1000, "the count started over: 1 s again")
    }

    @Test func aFirstProbeThatIsLimitedOrFailedReadsAtOnceBecauseThereIsNothingToCompareWith() {
        var limited = schedule()
        limited.probed(.rateLimited, at: at(0.1))
        #expect(limited.next(at: at(0.1)) == .fullRead)
        var failed = schedule()
        failed.probed(.failed, at: at(0.1))
        #expect(failed.next(at: at(0.1)) == .fullRead)
    }

    @Test func aProbeThatKeepsFailingIsGivenUpAfterThreeInARow() {
        var probe = schedule()
        probe.probed(reading(0), at: at(0.1))
        probe.fullReadDone(at: at(0.3))
        probe.probed(.failed, at: at(0.5))
        probe.probed(.failed, at: at(1.6))
        #expect(probe.mode == .probing)
        probe.probed(.failed, at: at(4))
        #expect(probe.mode == .fullReadsOnly && probe.next(at: at(4)) == .finished && !probe.sawUnavailable)
    }

    @Test func aGoodProbeInBetweenResetsTheFailureCount() {
        var probe = schedule()
        probe.probed(reading(0), at: at(0.1))
        probe.fullReadDone(at: at(0.3))
        probe.probed(.failed, at: at(0.5))
        probe.probed(.failed, at: at(1.6))
        probe.probed(reading(0), at: at(3.7))
        probe.probed(.failed, at: at(4.2))
        probe.probed(.failed, at: at(5.4))
        #expect(probe.mode == .probing)
    }

    @Test func aFailedFullReadIsRetriedAsAFullReadNotAsAProbe() {
        var probe = schedule()
        probe.probed(reading(0), at: at(0.1))
        probe.fullReadFailed()
        #expect(probe.next(at: at(1.2)) == .fullRead)
        probe.fullReadDone(at: at(1.4))
        #expect(probe.next(at: at(1.4)) != .fullRead, "a good read puts it back to comparing")
    }

    @Test func aFullReadSavesTheProbeBeforeItNotTheStateItFound() {
        // The probe said revision 1; while the read ran the answer moved to 2. The next probe (2) differs from the saved
        // one (1): another read, so a step committed during a read is never lost.
        var probe = schedule()
        probe.probed(reading(1), at: at(0.1))
        probe.fullReadDone(at: at(0.3))
        probe.probed(reading(2), at: at(0.9))
        #expect(probe.next(at: at(0.95)) == .fullRead)
    }

    @Test func theProbeIntervalComesFromTheTuningAndIsSeparateFromTheFullReadIntervals() {
        var probe = schedule(interval: .milliseconds(300))
        probe.probed(reading(0), at: .zero)
        probe.fullReadDone(at: .zero)
        #expect(probe.next(at: .zero) == .wait(.milliseconds(300)))
        var plain = LioPollSchedule(.standard)
        #expect(plain.afterRead(.zero, knownActive: true, withinWindow: true, at: .zero, recovery: nil) == .milliseconds(650))
        #expect(LioPollSchedule.Tuning.standard.probeInterval == nil, "no probe unless the switch is on")
        #expect(LioAdaptivePolling.standard().tuning.probeInterval == nil)
        #expect(LioAdaptivePolling.standard().probe == nil)
    }
}
