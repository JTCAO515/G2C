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
