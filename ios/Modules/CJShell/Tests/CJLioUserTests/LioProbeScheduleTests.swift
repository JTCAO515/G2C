import Foundation
import Testing
@testable import CJLioUser

/// 58.2 perf groundwork: the schedule for the future status probe (LIO-timeline-status.1 draft), driven by a fake probe
/// and a fake clock. No endpoint, no HTTP client and no contract field exist yet; the App does not use this.
struct LioProbeScheduleTests {
    typealias Reading = LioStatusReading

    private func schedule(interval: Duration = .milliseconds(400)) -> LioProbeSchedule {
        var tuning = LioPollSchedule.Tuning.standard
        tuning.probeInterval = interval
        return LioProbeSchedule(tuning)
    }

    private func step(_ schedule: inout LioProbeSchedule, _ outcome: LioProbeSchedule.Outcome, at seconds: Double,
                      jitter: Double = 0.5) -> LioProbeSchedule.Step {
        schedule.afterProbe(outcome, at: .seconds(seconds), jitter: jitter)
    }

    private func reading(_ revision: Int, id: String = "m1", settled: Bool = false) -> LioProbeSchedule.Outcome {
        .reading(Reading(messageID: id, revision: revision, settled: settled))
    }

    @Test func aFullReadHappensOnlyWhenTheReadingChanged() {
        var probe = schedule()
        let first = step(&probe, reading(0), at: 0)
        #expect(first.fullRead && first.wait == .milliseconds(400) && !first.stop, "nothing saved yet")
        for time in [0.4, 0.8, 1.2] { #expect(!step(&probe, reading(0), at: time).fullRead, "t=\(time)") }
        #expect(step(&probe, reading(1), at: 1.6).fullRead, "the answer moved on")
        #expect(!step(&probe, reading(1), at: 2.0).fullRead)
        #expect(step(&probe, reading(2), at: 2.4).fullRead)
        #expect(step(&probe, reading(0, id: "m2"), at: 2.8).fullRead, "a new message")
        #expect(!step(&probe, reading(0, id: "m2"), at: 3.2).fullRead)
    }

    @Test func settledIsReadOnceAndProbingStops() {
        var probe = schedule()
        _ = step(&probe, reading(3), at: 0)
        let last = step(&probe, reading(7, settled: true), at: 0.4)
        #expect(last.fullRead && last.stop)
    }

    @Test func anAlreadySettledAnswerIsReadOnceAndThatIsAll() {
        var probe = schedule()
        let only = step(&probe, reading(9, settled: true), at: 0)
        #expect(only.fullRead && only.stop)
    }

    @Test func noMessageYetIsReadOnceThenWaitedFor() {
        var probe = schedule()
        #expect(step(&probe, .reading(nil), at: 0).fullRead)
        #expect(!step(&probe, .reading(nil), at: 0.4).fullRead)
        #expect(step(&probe, reading(0), at: 0.8).fullRead, "the first message appeared")
    }

    @Test func theSlowSafetyNetStillReadsWhenNothingChanged() {
        var probe = schedule()
        _ = step(&probe, reading(0), at: 0)
        #expect(!step(&probe, reading(0), at: 4.8).fullRead)
        #expect(step(&probe, reading(0), at: 5.0).fullRead, "5 s without a full read")
        #expect(!step(&probe, reading(0), at: 5.4).fullRead)
        #expect(step(&probe, reading(0), at: 10.0).fullRead)
    }

    @Test func aLimitedProbeBacksOffWithoutAskingTheServerForMoreAndRecovers() {
        var probe = schedule()
        _ = step(&probe, reading(0), at: 0)
        var time = 0.4
        for expected in [1.0, 2, 4, 8, 8] {
            let limited = step(&probe, .rateLimited, at: time)
            #expect(limited.wait == .seconds(expected))
            #expect(!limited.fullRead && !limited.stop, "a limited server gets no extra full read")
            time += 0.4
        }
        #expect(probe.mode == .probing, "429 never ends probing")
        let low = step(&probe, .rateLimited, at: time, jitter: 0).wait, high = step(&probe, .rateLimited, at: time + 0.1, jitter: 0.999999).wait
        #expect(low >= .milliseconds(6399) && low <= .milliseconds(6401), "8 s - 20%")
        #expect(high < .milliseconds(9600) && high > .milliseconds(9590), "8 s + 20%")
        let recovered = step(&probe, reading(0), at: time + 0.2)
        #expect(recovered.wait == .milliseconds(400) && !recovered.fullRead)
        #expect(step(&probe, .rateLimited, at: time + 0.6).wait == .seconds(1), "the count started over")
    }

    @Test func aLimitedProbeStillAllowsTheSlowSafetyNet() {
        var probe = schedule()
        _ = step(&probe, reading(0), at: 0)
        #expect(!step(&probe, .rateLimited, at: 3).fullRead)
        #expect(step(&probe, .rateLimited, at: 5.5).fullRead)
    }

    @Test func aMissingEndpointGoesBackToFullReadsOnlyForGood() {
        var probe = schedule()
        _ = step(&probe, reading(0), at: 0)
        let missing = step(&probe, .unavailable, at: 0.4)
        #expect(missing.fullRead && !missing.stop && probe.mode == .fullReadsOnly)
        // Whatever a later probe says, nothing waits on it any more.
        #expect(step(&probe, reading(0), at: 0.5).fullRead)
        #expect(step(&probe, .rateLimited, at: 0.6).fullRead)
    }

    @Test func aProbeThatKeepsFailingIsGivenUp() {
        var probe = schedule()
        _ = step(&probe, reading(0), at: 0)
        #expect(!step(&probe, .failed, at: 0.4).fullRead && probe.mode == .probing)
        #expect(!step(&probe, .failed, at: 1.6).fullRead && probe.mode == .probing)
        #expect(step(&probe, .failed, at: 4).fullRead && probe.mode == .fullReadsOnly, "third failure in a row")
    }

    @Test func theProbeIntervalComesFromTheTuningAndIsSeparateFromFullReadIntervals() {
        var probe = schedule(interval: .milliseconds(300))
        #expect(step(&probe, reading(0), at: 0).wait == .milliseconds(300))
        var plain = LioPollSchedule(.standard)
        #expect(plain.afterRead(.zero, knownActive: true, withinWindow: true, at: .zero, recovery: nil) == .milliseconds(650))
        #expect(LioPollSchedule.Tuning.standard.probeInterval == nil, "no probe is configured today")
    }

    /// A fake probe closure of the shape the observer will get; its errors map onto the schedule's outcomes.
    @Test func aFakeProbeDrivesTheScheduleThroughAnAnswer() async throws {
        actor Script {
            var calls = 0
            let results: [Result<Reading?, LioStatusProbeError>]
            init(_ results: [Result<Reading?, LioStatusProbeError>]) { self.results = results }
            func next() throws -> Reading? { defer { calls += 1 }; return try results[min(calls, results.count - 1)].get() }
        }
        let script = Script([.success(nil), .success(Reading(messageID: "m1", revision: 0, settled: false)),
                             .failure(.rateLimited), .success(Reading(messageID: "m1", revision: 4, settled: false)),
                             .success(Reading(messageID: "m1", revision: 4, settled: false)),
                             .success(Reading(messageID: "m1", revision: 9, settled: true))])
        let probe: LioStatusProbe = { _ in try await script.next() }
        var schedule = schedule()
        var reads = 0, probes = 0, now = 0.0
        while probes < 20 {
            probes += 1
            let outcome: LioProbeSchedule.Outcome
            do { outcome = .reading(try await probe(nil)) }
            catch LioStatusProbeError.unavailable { outcome = .unavailable }
            catch LioStatusProbeError.rateLimited { outcome = .rateLimited }
            catch { outcome = .failed }
            let next = schedule.afterProbe(outcome, at: .seconds(now), jitter: 0.5)
            if next.fullRead { reads += 1 }
            if next.stop { break }
            now += Double(next.wait.components.seconds) + Double(next.wait.components.attoseconds) / 1e18
        }
        // 6 probes; full reads at: the empty start, the first message, rev 4, and the settled one (the rest were quiet).
        #expect(probes == 6 && reads == 4)
    }
}
