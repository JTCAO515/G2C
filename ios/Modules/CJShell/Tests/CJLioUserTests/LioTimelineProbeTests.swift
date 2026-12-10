import CJMessageHTTP
import Foundation
import Testing
@testable import CJLioUser

/// 58.2 perf: the status probe in the observer, behind `G2CTimelineProbeEnabled` (and only with adaptive polling on).
/// The schedule itself is tested in `LioProbeScheduleTests`; here: the switch, the observer driven by a fake probe and a
/// fake server, and the measurement against the fixed 2 s and the adaptive full reads of #2193 (virtual time).
struct LioTimelineProbeTests {
    typealias Reading = LioStatusReading

    // MARK: the switch

    @Test func flagIsOffUnlessTheBuildSaysYesAndNeedsAdaptivePollingToo() {
        #expect(LioTimelineProbeFeature.infoKey == "G2CTimelineProbeEnabled")
        #expect(!LioTimelineProbeFeature.enabled(infoValue: nil))
        #expect(!LioTimelineProbeFeature.enabled(infoValue: "NO"))
        #expect(!LioTimelineProbeFeature.enabled(infoValue: true))
        #expect(LioTimelineProbeFeature.enabled(infoValue: "YES"))
        #expect(!LioTimelineProbeFeature.enabledInBuild, "the test bundle sets no flag")
        #expect(!LioTimelineProbeFeature.applies(adaptive: false, probe: true), "the probe alone never turns anything on")
        #expect(!LioTimelineProbeFeature.applies(adaptive: true, probe: false))
        #expect(LioTimelineProbeFeature.applies(adaptive: true, probe: true))
    }

    @Test func theProbeIsOnlyConfiguredWhenBothSwitchesAreOn() {
        let probe: LioStatusProbe = { _ in nil }
        #expect(LioAdaptivePolling.standard().probe == nil)
        #expect(LioAdaptivePolling.standard(probe: probe, probeSwitch: false).probe == nil, "switch off: no probe at all")
        #expect(LioAdaptivePolling.standard(probe: probe, probeSwitch: false).tuning == LioAdaptivePolling.standard().tuning)
        let on = LioAdaptivePolling.standard(probe: probe, probeSwitch: true)
        #expect(on.probe != nil && on.tuning.probeInterval == .milliseconds(400))
        #expect(LioPollSchedule.Tuning.standard.probeInterval == nil)
        // The probe's own numbers: 300-500 ms between probes, a 2 s safety net, never closer full reads than 650 ms.
        #expect(on.tuning.probeFallbackFullRead == .seconds(2) && on.tuning.probeFullReadFloor == .milliseconds(650))
    }

    @Test func infoPlistReadsTheFlagFromABuildSettingThatNoConfigurationSets() throws {
        let ios = URL(fileURLWithPath: #filePath)
            .deletingLastPathComponent().deletingLastPathComponent().deletingLastPathComponent()
            .deletingLastPathComponent().deletingLastPathComponent()
        let plist = try String(contentsOf: ios.appendingPathComponent("App/Info.plist"), encoding: .utf8)
        let project = try String(contentsOf: ios.appendingPathComponent("CJProbeApp.xcodeproj/project.pbxproj"), encoding: .utf8)
        #expect(plist.contains("<key>G2CTimelineProbeEnabled</key><string>$(G2C_TIMELINE_PROBE_ENABLED)</string>"))
        #expect(!project.contains("G2C_TIMELINE_PROBE_ENABLED"), "off unless the release script passes it")
    }

    @Test func flagIsListedAndOnInTheRelease() throws {
        let root = URL(fileURLWithPath: #filePath)
            .deletingLastPathComponent().deletingLastPathComponent().deletingLastPathComponent()
            .deletingLastPathComponent().deletingLastPathComponent().deletingLastPathComponent()
        let manifestURL = root.appendingPathComponent("tooling/release/app_flags.json")
        let manifest = try #require(JSONSerialization.jsonObject(with: Data(contentsOf: manifestURL)) as? [String: Any])
        let flags = try #require(manifest["flags"] as? [[String: String]])
        #expect(flags.contains(["setting": "G2C_TIMELINE_PROBE_ENABLED", "plist": "G2CTimelineProbeEnabled"]))
        let release = try #require(manifest["release"] as? [String: Any])
        let on = try #require(release["on"] as? [String])
        // 58.2 (build 60): both are on in the release. The probe only works with adaptive polling, so the two go together.
        #expect(on.contains("G2C_TIMELINE_PROBE_ENABLED"))
        #expect(on.contains("G2C_ADAPTIVE_POLLING_ENABLED"))
    }

    // MARK: the observer, with a fake probe and a fake server

    private static let fast: LioPollSchedule.Tuning = {
        var tuning = LioPollSchedule.Tuning(
            burstWindow: .milliseconds(30), burstInterval: .milliseconds(1), streamingInterval: .milliseconds(1),
            holdFast: .milliseconds(30), mediumInterval: .milliseconds(2), mediumUntil: .milliseconds(80),
            backoff: [.milliseconds(2), .milliseconds(4), .milliseconds(8)], jitterFraction: 0.2, noticeThreshold: 3,
            pausedCheckInterval: .milliseconds(1))
        tuning.probeInterval = .milliseconds(2)
        tuning.probeFallbackFullRead = .seconds(30)
        tuning.probeBackoff = [.milliseconds(10), .milliseconds(20), .milliseconds(40)]
        tuning.probeFullReadFloor = .milliseconds(1)
        return tuning
    }()

    private static let conversation = "lio-dialogue-0123456789abcdef0123456789abcdef"

    private static func page(_ answer: String, _ status: String) throws -> LioTimelineWire.Page {
        let data = try JSONSerialization.data(withJSONObject: [
            "version": "LIO-timeline.1", "conversation_id": conversation,
            "messages": [["message_id": "m1", "text": "Q", "answer": answer, "status": status, "sources": []]],
            "next_before": NSNull()
        ])
        return try LioTimelineWire.decodePage(data, for: conversation, version: .v1)
    }

    /// The fake server: its pages by read number (the last repeats), its probe readings by probe number (the last repeats),
    /// with a record of every call.
    private actor Backend {
        let pages: [Result<(String, String), any Error>]
        let probes: [Result<Reading?, any Error>]
        private(set) var readTimes: [(start: ContinuousClock.Instant, end: ContinuousClock.Instant)] = []
        private(set) var probeIDs: [String?] = []
        var reads: Int { readTimes.count }
        var probeCount: Int { probeIDs.count }
        init(pages: [Result<(String, String), any Error>], probes: [Result<Reading?, any Error>] = []) {
            self.pages = pages
            self.probes = probes
        }

        func read() throws -> LioTimelineWire.Page {
            let start = ContinuousClock.now
            let index = readTimes.count
            readTimes.append((start, start))
            switch pages[min(index, pages.count - 1)] {
            case .success(let value): return try LioTimelineProbeTests.page(value.0, value.1)
            case .failure(let error): throw error
            }
        }

        func probe(_ id: String?) throws -> Reading? {
            probeIDs.append(id)
            guard !probes.isEmpty else { return nil }
            return try probes[min(probeIDs.count - 1, probes.count - 1)].get()
        }
    }

    /// Polls `condition` every 2 ms until it holds (at most 20 s, then the test's own expectations report the shortfall).
    private static func waitUntil(_ condition: () async -> Bool) async {
        let deadline = ContinuousClock.now.advanced(by: .seconds(20))
        while ContinuousClock.now < deadline {
            if await condition() { return }
            try? await Task.sleep(for: .milliseconds(2))
        }
    }

    private static func milliseconds(_ duration: Duration) -> Int {
        let parts = duration.components
        return Int(parts.seconds) * 1000 + Int(parts.attoseconds / 1_000_000_000_000_000)
    }

    private final class Flag: @unchecked Sendable {
        private let lock = NSLock()
        private var value: Bool
        init(_ value: Bool) { self.value = value }
        var current: Bool { get { lock.withLock { value } } set { lock.withLock { value = newValue } } }
    }

    private func reading(_ revision: Int, settled: Bool = false) -> Result<Reading?, any Error> {
        .success(Reading(messageID: "m1", revision: revision, settled: settled))
    }

    private func polling(_ backend: Backend, tuning: LioPollSchedule.Tuning = fast,
                         availability: LioProbeAvailability = LioProbeAvailability(), foreground: Flag? = nil,
                         withProbe: Bool = true, budget: LioProbeBudget = LioProbeBudget()) -> LioAdaptivePolling {
        var adaptive = LioAdaptivePolling(tuning: tuning)
        adaptive.probeBudget = budget
        if withProbe { adaptive.probe = { id in try await backend.probe(id) } }
        adaptive.probeAvailability = availability
        if let foreground { adaptive.isForeground = { foreground.current } }
        return adaptive
    }

    private func updates(_ backend: Backend, adaptive: LioAdaptivePolling?, destination: LioTimelineWire.V2Destination? = nil,
                         window: Duration = .seconds(30), interval: Duration = .milliseconds(5),
                         waiting: [Data] = [Data("m1".utf8)]) -> AsyncStream<LioTimelineUpdate> {
        let service = LioService.timeline(send: { _ in .uncertain }, read: { _, _ in try await backend.read() },
                                          destination: destination, pollInterval: interval, observationWindow: window,
                                          adaptive: adaptive)
        return service.updates!(waiting)
    }

    private func events(_ stream: AsyncStream<LioTimelineUpdate>) async -> [String] {
        var events: [String] = []
        for await update in stream {
            switch update {
            case .failed(let problem): events.append("failed:\(problem.diagnosis.category)")
            case .snapshot(let page): events.append("snapshot:\(page.turns.first?.answer ?? "")")
            case .paused: events.append("paused")
            }
        }
        return events
    }

    @Test(.timeLimit(.minutes(1)))
    func beforeTheFirstTextAFullReadHappensOnlyWhenTheProbeShowsAChangeAndTheFirstTextEndsProbing() async throws {
        let backend = Backend(
            pages: [.success(("", "sending")), .success(("", "sending")), .success(("Hel", "answering")),
                    .success(("Hello", "completed"))],
            probes: [reading(0), reading(0), reading(0), reading(0), reading(0), reading(1), reading(1), reading(1),
                     reading(2)])
        let seen = await events(updates(backend, adaptive: polling(backend)))
        #expect(seen == ["snapshot:", "snapshot:", "snapshot:Hel", "snapshot:Hello"])
        #expect(await backend.probeCount == 9, "no read for the quiet probes; the third read showed text")
        #expect(await backend.reads == 4, "the last one is the ordinary adaptive read that finds the answer done")
        try await Task.sleep(for: .milliseconds(40))
        #expect(await backend.probeCount == 9, "no probe once the answer streams")
    }

    @Test(.timeLimit(.minutes(1)))
    func afterTheFirstTextTheReadsFollowTheAdaptiveScheduleOfThe2193AndTheProbeIsSilent() async throws {
        // The probe keeps changing, as it would while streaming; it is not asked, and the reads are #2193's.
        let backend = Backend(
            pages: [.success(("", "sending")), .success(("Hel", "answering")), .success(("Hello", "answering")),
                    .success(("Hello", "answering")), .success(("Hello wor", "answering")), .success(("Hello world", "completed"))],
            probes: (0..<100).map { reading($0) })
        let probed = await events(updates(backend, adaptive: polling(backend)))
        #expect(probed.count == 6)
        #expect(await backend.probeCount == 2, "the baseline and the change that showed the text")
        let reference = Backend(
            pages: [.success(("", "sending")), .success(("Hel", "answering")), .success(("Hello", "answering")),
                    .success(("Hello", "answering")), .success(("Hello wor", "answering")), .success(("Hello world", "completed"))])
        var plain = LioAdaptivePolling(tuning: Self.fast)
        plain.probeAvailability = LioProbeAvailability()
        #expect(await events(updates(reference, adaptive: plain)) == probed)
        #expect(await backend.reads == reference.reads)
    }

    @Test(.timeLimit(.minutes(1)))
    func aSettledAnswerWithoutTextIsReadOnceAndProbingStopsThenFullReadsGoOn() async throws {
        let backend = Backend(
            pages: [.success(("", "sending")), .success(("", "sending")), .success(("", "sending")),
                    .success(("Hello", "completed"))],
            probes: [reading(0), reading(3, settled: true)])
        let seen = await events(updates(backend, adaptive: polling(backend)))
        #expect(seen.last == "snapshot:Hello")
        #expect(await backend.probeCount == 2, "the settled reading was the last probe")
        #expect(await backend.reads >= 4, "the full reads kept the observation going")
    }

    @Test(.timeLimit(.minutes(1)))
    func aProbeThatAnswers404GoesBackToAdaptiveFullReadsAndIsNotAskedAgainThisSession() async throws {
        let backend = Backend(
            pages: [.success(("", "sending")), .success(("Hel", "answering")), .success(("Hello", "completed"))],
            probes: [.failure(LioStatusProbeError.unavailable)])
        let availability = LioProbeAvailability()
        let seen = await events(updates(backend, adaptive: polling(backend, availability: availability)))
        #expect(seen == ["snapshot:", "snapshot:Hel", "snapshot:Hello"], "the answer arrives as with #2193")
        #expect(await backend.probeCount == 1)
        #expect(availability.isUnavailable)
        // A later observation of the same session does not ask at all.
        let again = Backend(pages: [.success(("Hello", "completed"))], probes: [reading(0)])
        _ = await events(updates(again, adaptive: polling(again, availability: availability)))
        #expect(await again.probeCount == 0)
        #expect(await again.reads == 1)
    }

    @Test(.timeLimit(.minutes(1)))
    func aLimitedProbeBacksOffAndOnlyTheSafetyNetReadsMeanwhile() async throws {
        var tuning = Self.fast
        tuning.probeFallbackFullRead = .milliseconds(25)
        let backend = Backend(
            pages: Array(repeating: .success(("", "sending")), count: 41) + [.success(("Hello", "completed"))],
            probes: [.failure(LioStatusProbeError.rateLimited)])
        let stream = updates(backend, adaptive: polling(backend, tuning: tuning))
        let consumer = Task { await events(stream) }
        // Wait for the observer to have done its work rather than for a fixed time: a loaded CI runner (1600 tests
        // in parallel) delays the timers, and the bounds below follow the time that really passed.
        let began = ContinuousClock.now
        await Self.waitUntil {
            let probes = await backend.probeCount, reads = await backend.reads
            return probes >= 2 && reads >= 3
        }
        let elapsed = Self.milliseconds(began.duration(to: .now))
        consumer.cancel()
        let seen = await consumer.value
        let probes = await backend.probeCount, reads = await backend.reads
        // Backoff 10, 20, 40, 40 ... ms: a handful of probes (an unthrottled probe would make one every 2 ms).
        #expect(probes >= 2 && probes <= 4 + elapsed / 40, "probes: \(probes) in \(elapsed) ms")
        #expect(reads >= 3 && reads <= 2 + elapsed / 25, "the safety net every 25 ms, not a read per probe: \(reads) in \(elapsed) ms")
        #expect(!seen.contains { $0.hasPrefix("failed") }, "429 is never shown to the person")
    }

    @Test(.timeLimit(.minutes(1)))
    func aProbeThatFailsThreeTimesInARowIsGivenUpAndTheFullReadsCarryOn() async throws {
        let backend = Backend(
            pages: [.success(("", "sending")), .success(("Hel", "answering")), .success(("Hello", "completed"))],
            probes: [.failure(URLError(.notConnectedToInternet))])
        let seen = await events(updates(backend, adaptive: polling(backend)))
        #expect(seen.last == "snapshot:Hello")
        #expect(await backend.probeCount == 3, "three failures, then no more probes")
        #expect(!seen.contains { $0.hasPrefix("failed") }, "a probe failure alone is not shown")
    }

    @Test(.timeLimit(.minutes(1)))
    func aProbeThatFailsOnceAndRecoversKeepsProbing() async throws {
        let backend = Backend(
            pages: [.success(("", "sending")), .success(("", "sending")), .success(("Hello", "completed"))],
            probes: [.failure(URLError(.timedOut)), reading(0), reading(0), reading(1, settled: true)])
        let seen = await events(updates(backend, adaptive: polling(backend)))
        #expect(seen.last == "snapshot:Hello")
        #expect(await backend.probeCount == 4)
    }

    @Test(.timeLimit(.minutes(1)))
    func aLostSignInInTheProbeLetsTheFullReadTellThePersonAtOnce() async throws {
        let backend = Backend(pages: [.failure(MessageHTTPFailure.credentialsUnavailable)],
                              probes: [.failure(LioStatusProbeError.sessionInvalid)])
        var first: LioTimelineUpdate?
        for await update in updates(backend, adaptive: polling(backend)) { first = update; break }
        guard case .failed(let problem)? = first else { Issue.record("expected an immediate failure"); return }
        #expect(problem.needsReconnect)
        #expect(await backend.probeCount == 1)
    }

    @Test(.timeLimit(.minutes(1)))
    func aFailedFullReadBacksOffLikeAdaptiveFullReadsAndIsRetriedWithoutAProbe() async throws {
        let backend = Backend(
            pages: [.failure(URLError(.timedOut)), .failure(URLError(.timedOut)), .success(("Hello", "completed"))],
            probes: [reading(0), reading(0), reading(0), reading(1, settled: true)])
        let seen = await events(updates(backend, adaptive: polling(backend)))
        #expect(seen == ["snapshot:Hello"], "two failures are silent (the third one would be shown)")
        #expect(await backend.reads == 3)
        #expect(await backend.probeCount == 1, "the retries are full reads; the first probe's reading stood")
    }

    @Test(.timeLimit(.minutes(1)))
    func twoFullReadsAreNeverCloserThanTheFloorWhateverTheProbeSays() async throws {
        var tuning = Self.fast
        tuning.probeFullReadFloor = .milliseconds(30)
        tuning.probeInterval = .milliseconds(1)
        // The answer changes at every probe, so a read is wanted all the time.
        let backend = Backend(
            pages: Array(repeating: .success(("", "sending")), count: 6) + [.success(("Hello", "completed"))],
            probes: (0..<200).map { reading($0) } + [reading(500, settled: true)])
        _ = await events(updates(backend, adaptive: polling(backend, tuning: tuning)))
        let reads = await backend.readTimes.map(\.start)
        #expect(reads.count == 7)
        for (earlier, later) in zip(reads, reads.dropFirst()) {
            #expect(earlier.duration(to: later) >= .milliseconds(29), "reads \(earlier.duration(to: later)) apart")
        }
    }

    /// #2635: a row the server never moves stops being probed at the limit; the ordinary full reads carry on.
    @Test(.timeLimit(.minutes(1)))
    func aRowStuckWithoutTextIsProbedOnlyUntilTheLimitThenFullReadsCarryOn() async throws {
        var tuning = Self.fast
        // Wide enough that a loaded CI runner still probes before it (the probe interval here is 2 ms).
        tuning.probeLimit = .milliseconds(300)
        // The probe never changes and the safety net is 30 s away, so before the limit only the first read happens.
        let backend = Backend(pages: [.success(("", "sending"))], probes: [reading(0)])
        let consumer = Task { await events(updates(backend, adaptive: polling(backend, tuning: tuning))) }
        // Wait for reads that only the ordinary schedule makes, rather than for a fixed time (a loaded CI runner).
        await Self.waitUntil { await backend.reads >= 4 }
        let probes = await backend.probeCount, reads = await backend.reads
        await Self.waitUntil { await backend.reads >= reads + 3 }
        consumer.cancel()
        _ = await consumer.value
        #expect(reads >= 4, "full reads went on after the limit: \(reads)")
        #expect(probes >= 1, "the probe ran before the limit: \(probes)")
        #expect(await backend.probeCount == probes, "no probe after the limit")
        #expect(await backend.reads >= reads + 3)
    }

    /// #2632: a new observation of the same stuck message (the App back in front, the chat screen taking over after the
    /// send gave up) does not probe for another limit: the time counts per message. Another message is probed as before.
    @Test(.timeLimit(.minutes(1)))
    func aNewObservationOfTheSameStuckMessageDoesNotProbeAgainAfterTheLimit() async throws {
        var tuning = Self.fast
        tuning.probeLimit = .milliseconds(300)
        let budget = LioProbeBudget()
        let backend = Backend(pages: [.success(("", "sending"))], probes: [reading(0)])
        let first = Task { await events(updates(backend, adaptive: polling(backend, tuning: tuning, budget: budget))) }
        await Self.waitUntil { await backend.reads >= 4 }
        first.cancel()
        _ = await first.value
        let probes = await backend.probeCount
        #expect(probes >= 1, "the first observation probed: \(probes)")

        let reads = await backend.reads
        let second = Task { await events(updates(backend, adaptive: polling(backend, tuning: tuning, budget: budget))) }
        await Self.waitUntil { await backend.reads >= reads + 3 }
        second.cancel()
        _ = await second.value
        #expect(await backend.probeCount == probes, "the second observation of m1 sent no probe, only full reads")

        // A different message has its own budget: it is probed again.
        let other = Task {
            await events(updates(backend, adaptive: polling(backend, tuning: tuning, budget: budget), waiting: [Data("m2".utf8)]))
        }
        await Self.waitUntil { await backend.probeCount > probes }
        other.cancel()
        _ = await other.value
        #expect(await backend.probeCount > probes)
    }

    @Test(.timeLimit(.minutes(1)))
    func theSlowSafetyNetStillReadsWhenTheProbeSeesNothingNew() async throws {
        var tuning = Self.fast
        // Long beside the probe's backoff (at most 40 ms), so probes outnumber full reads on a slow machine too.
        tuning.probeFallbackFullRead = .milliseconds(200)
        let backend = Backend(pages: [.success(("", "sending"))], probes: [reading(0)])
        let consumer = Task { await events(updates(backend, adaptive: polling(backend, tuning: tuning))) }
        // As above: wait for the reads instead of a fixed time, and bound them by the time that really passed.
        let began = ContinuousClock.now
        await Self.waitUntil { await backend.reads >= 3 }
        let elapsed = Self.milliseconds(began.duration(to: .now))
        consumer.cancel()
        _ = await consumer.value
        let reads = await backend.reads, probes = await backend.probeCount
        #expect(reads >= 3 && reads <= 2 + elapsed / 200, "a read about every 200 ms, none for the probes: \(reads) in \(elapsed) ms")
        #expect(probes > reads, "the probe ran far more often: \(probes)")
    }

    @Test(.timeLimit(.minutes(1)))
    func inTheBackgroundNeitherProbesNorReadsAreSentAndTheForegroundProbesAtOnce() async throws {
        let backend = Backend(pages: [.success(("", "sending"))], probes: [reading(0)])
        let foreground = Flag(false)
        let stream = updates(backend, adaptive: polling(backend, foreground: foreground))
        let consumer = Task { var count = 0; for await _ in stream { count += 1 }; return count }
        try await Task.sleep(for: .milliseconds(60))
        let idle = (await backend.probeCount, await backend.reads)
        #expect(idle == (0, 0), "background: no request at all")
        foreground.current = true
        while await backend.probeCount == 0 { try await Task.sleep(for: .milliseconds(1)) }
        while await backend.reads == 0 { try await Task.sleep(for: .milliseconds(1)) }
        foreground.current = false
        try await Task.sleep(for: .milliseconds(20))
        let (probes, reads) = (await backend.probeCount, await backend.reads)
        try await Task.sleep(for: .milliseconds(60))
        let after = (await backend.probeCount, await backend.reads)
        #expect(after == (probes, reads), "back to the background: nothing")
        consumer.cancel()
        _ = await consumer.value
    }

    @Test(.timeLimit(.minutes(1)))
    func withoutAProbeTheObserverIsExactlyTheAdaptiveOne() async throws {
        let pages: [Result<(String, String), any Error>] = [
            .success(("", "sending")), .success(("Hel", "answering")), .success(("Hello", "completed"))]
        let plain = Backend(pages: pages, probes: [reading(0)])
        let withOut = await events(updates(plain, adaptive: polling(plain, withProbe: false)))
        let adaptiveOnly = Backend(pages: pages)
        var reference = LioAdaptivePolling(tuning: Self.fast)
        reference.probeAvailability = LioProbeAvailability()
        let expected = await events(updates(adaptiveOnly, adaptive: reference))
        #expect(withOut == expected && withOut == ["snapshot:", "snapshot:Hel", "snapshot:Hello"])
        #expect(await plain.probeCount == 0, "no probe is ever sent without one configured")
        let (plainReads, referenceReads) = (await plain.reads, await adaptiveOnly.reads)
        #expect(plainReads == referenceReads)
        // And with adaptive polling off altogether: the fixed interval and the first failure shown at once.
        let old = Backend(pages: [.failure(URLError(.timedOut)), .success(("Hello", "completed"))], probes: [reading(0)])
        #expect(await events(updates(old, adaptive: nil, interval: .milliseconds(1))) == ["failed:network", "snapshot:Hello"])
        #expect(await old.probeCount == 0)
    }

    @Test(.timeLimit(.minutes(1)))
    func aNewChatWhoseConversationIsNotKnownYetIsReadAsBeforeNotProbed() async throws {
        let backend = Backend(pages: [.success(("", "sending"))], probes: [reading(0)])
        let stream = updates(backend, adaptive: polling(backend), destination: .newChat)
        let consumer = Task { var count = 0; for await _ in stream { count += 1 }; return count }
        try await Task.sleep(for: .milliseconds(60))
        consumer.cancel()
        #expect(await consumer.value >= 1)
        #expect(await backend.probeCount == 0, "there is no conversation to ask about")
    }

    @Test(.timeLimit(.minutes(1)))
    func theProbeAsksAboutTheConversationItIsReading() async throws {
        let backend = Backend(pages: [.success(("Hello", "completed"))], probes: [reading(1, settled: true)])
        _ = await events(updates(backend, adaptive: polling(backend), destination: .existing(Self.conversation)))
        #expect(await backend.probeIDs == [Self.conversation])
        let unscoped = Backend(pages: [.success(("Hello", "completed"))], probes: [reading(1, settled: true)])
        _ = await events(updates(unscoped, adaptive: polling(unscoped)))
        #expect(await unscoped.probeIDs == [nil], "the account's default conversation")
    }

    // MARK: the client's errors

    @Test func theClientsErrorsMapOntoWhatTheObserverActsOn() async throws {
        func probe(_ failure: any Error) -> LioStatusProbe { LioService.statusProbe(fetch: { _ in throw failure }) }
        func mapped(_ failure: any Error) async -> LioStatusProbeError? {
            do { _ = try await probe(failure)("lio-dialogue-0123456789abcdef0123456789abcdef"); return nil }
            catch { return error as? LioStatusProbeError }
        }
        #expect(await mapped(LioTimelineStatusFailure.unavailable) == .unavailable)
        #expect(await mapped(LioTimelineStatusFailure.rateLimited) == .rateLimited)
        #expect(await mapped(LioTimelineStatusFailure.sessionInvalid) == .sessionInvalid)
        #expect(await mapped(MessageHTTPFailure.credentialsUnavailable) == .sessionInvalid, "no bearer: a lost sign-in")
        // Anything else stays what it was: the observer counts it as a failed probe.
        #expect(await mapped(URLError(.timedOut)) == nil)
        #expect(await mapped(MessageHTTPFailure.invalidResponse) == nil)
        do {
            _ = try await probe(CancellationError())(nil)
            Issue.record("expected cancellation")
        } catch is CancellationError {}
    }

    @Test func aReadingBecomesTheSchedulesReadingAndNoMessageBecomesNil() async throws {
        let latest = LioTimelineStatusWire.Latest(messageID: "m1", position: 4, revision: 9, settled: true)
        let some = LioService.statusProbe(fetch: { id in
            .init(conversationID: id, latest: latest)
        })
        #expect(try await some(Self.conversation) == Reading(messageID: "m1", revision: 9, settled: true))
        let none = LioService.statusProbe(fetch: { _ in .init(conversationID: nil, latest: nil) })
        #expect(try await none(nil) == nil)
    }

    // MARK: measurement, virtual time

    /// The fake server of #2193's measurement: no text until `first`, then the answer grows every 200 ms (each step is one
    /// revision) until it completes at 8 s.
    private struct FakeServer {
        let first: Double
        let finish: Double = 8
        func state(at time: Double) -> (scalars: Int, rank: Int, done: Bool, revision: Int) {
            if time >= finish { return (160, 3, true, 2 + Int((finish - first) / 0.2)) }
            if time < first { return (0, 0, false, 0) }
            let steps = Int((time - first) / 0.2)
            return (max(1, steps * 8), 2, false, 1 + steps)
        }
    }

    struct Run: Equatable {
        var firstText: Double
        var done: Double
        var reads: Int
        var probes: Int
        /// Fastest sustained rate: one over the shortest gap between two starts of the same kind.
        var peakReads: Double
        var peakProbes: Double
    }

    private typealias Progress = LioPollSchedule.Progress

    private func seconds(_ duration: Duration) -> Double {
        Double(duration.components.seconds) + Double(duration.components.attoseconds) / 1e18
    }

    /// The old fixed 2 s, or #2193's adaptive full reads (`adaptive`), a read taking `rtt`.
    private func fullReads(first: Double, rtt: Double, adaptive: Bool) -> Run {
        let server = FakeServer(first: first)
        var schedule = LioPollSchedule()
        var time = 0.0, reads = 0, firstText: Double?
        var shortest = Double.infinity
        while time < 90 {
            reads += 1
            let seen = server.state(at: time + rtt / 2)
            let arrived = time + rtt
            if seen.scalars > 0, firstText == nil { firstText = arrived }
            if seen.done {
                return Run(firstText: firstText ?? arrived, done: arrived, reads: reads, probes: 0,
                           peakReads: 1 / shortest, peakProbes: 0)
            }
            let delay = adaptive
                ? seconds(schedule.afterRead(Progress(scalars: seen.scalars, rank: seen.rank), knownActive: true,
                                             withinWindow: arrived < 90, at: .milliseconds(Int(arrived * 1000)), recovery: nil))
                : 2.0
            shortest = min(shortest, rtt + delay)
            time = arrived + delay
        }
        return Run(firstText: firstText ?? 90, done: 90, reads: reads, probes: 0, peakReads: 1 / shortest, peakProbes: 0)
    }

    /// The probe mode: probes taking `probeRTT`, full reads `readRTT`. Probes only until the first read that shows the
    /// answer streaming; from then on the adaptive schedule of #2193 (which has seen every read, as in the observer).
    private func probeMode(first: Double, probeRTT: Double, readRTT: Double) -> Run {
        let server = FakeServer(first: first)
        var tuning = LioPollSchedule.Tuning.standard
        tuning.probeInterval = .milliseconds(400)
        var schedule = LioProbeSchedule(tuning, watching: [Data("m1".utf8)])
        var adaptive = LioPollSchedule()
        func clock(_ seconds: Double) -> Duration { .milliseconds(Int((seconds * 1000).rounded())) }
        var time = 0.0, reads = 0, probes = 0, firstText: Double?
        var lastRead: Double?, lastProbe: Double?
        var shortestRead = Double.infinity, shortestProbe = Double.infinity
        var probing = true
        var lastDelayAfterProbing = 0.0
        func result(_ done: Double) -> Run {
            Run(firstText: firstText ?? done, done: done, reads: reads, probes: probes,
                peakReads: 1 / shortestRead, peakProbes: 1 / shortestProbe)
        }
        func fullRead() -> (done: Bool, delay: Double) {
            reads += 1
            if let lastRead { shortestRead = min(shortestRead, time - lastRead) }
            lastRead = time
            let seen = server.state(at: time + readRTT / 2)
            time += readRTT
            if seen.scalars > 0, firstText == nil { firstText = time }
            let delay = seconds(adaptive.afterRead(Progress(scalars: seen.scalars, rank: seen.rank), knownActive: true,
                                                   withinWindow: time < 90, at: clock(time), recovery: nil))
            if probing {
                schedule.fullReadDone(at: clock(time), streaming: seen.scalars > 0 || seen.rank >= 2)
            }
            return (seen.done, delay)
        }
        while time < 90 {
            if !probing {
                let read = fullRead()
                if read.done { return result(time) }
                time += read.delay
                continue
            }
            switch schedule.next(at: clock(time)) {
            case .finished:
                probing = false
                // The read that ended probing already set the pace: wait the adaptive delay it returned.
                time += lastDelayAfterProbing
            case .wait(let pause):
                time += max(0.001, seconds(pause))
            case .probe:
                probes += 1
                if let lastProbe { shortestProbe = min(shortestProbe, time - lastProbe) }
                lastProbe = time
                let seen = server.state(at: time + probeRTT / 2)
                time += probeRTT
                schedule.probed(.reading(Reading(messageID: "m1", revision: seen.revision, settled: seen.done)), at: clock(time))
            case .fullRead:
                let read = fullRead()
                if read.done { return result(time) }
                lastDelayAfterProbing = read.delay
            }
        }
        return result(90)
    }

    @Test func firstVisibleTextAndTheRequestsOfAnEightSecondAnswerOldVersusAdaptiveVersusProbe() {
        let probeRTT = 0.1, readRTT = 0.2
        var rows = ["| first text at | old: text seen | #2193: text seen | probe: text seen | old reads | #2193 reads | probe reads | probe probes | probe: done seen |",
                    "|---|---|---|---|---|---|---|---|---|"]
        var totals = (old: 0, adaptive: 0, reads: 0, probes: 0)
        for first in [0.4, 1.2, 3.0, 6.0] {
            let old = fullReads(first: first, rtt: readRTT, adaptive: false)
            let adaptive = fullReads(first: first, rtt: readRTT, adaptive: true)
            let probe = probeMode(first: first, probeRTT: probeRTT, readRTT: readRTT)
            rows.append(String(format: "| %.1f s | %.2f s | %.2f s | %.2f s | %d | %d | %d | %d | %.2f s |", first, old.firstText,
                               adaptive.firstText, probe.firstText, old.reads, adaptive.reads, probe.reads, probe.probes, probe.done))
            totals.old += old.reads; totals.adaptive += adaptive.reads; totals.reads += probe.reads; totals.probes += probe.probes
            #expect(probe.peakReads <= 1 / (0.65 + readRTT) + 0.0001, "never closer than the floor plus the round trip")
            #expect(probe.peakProbes <= 1 / (0.4 + probeRTT) + 0.0001, "about 2 per second")
            #expect(probe.peakProbes <= 6, "inside the account's sustained 6 per second")
            #expect(probe.done <= old.done + 0.0001, "the end of the answer is never seen later than with the fixed 2 s")
            #expect(probe.reads <= old.reads + 8)
            #expect(probe.firstText <= old.firstText + 0.0001)
        }
        // Every moment the first text can appear (0.1 s to 7.5 s, every 50 ms).
        var lags: (old: [Double], adaptive: [Double], probe: [Double]) = ([], [], [])
        var counts = (adaptiveReads: 0, probeReads: 0, probeProbes: 0, oldReads: 0)
        for step in 2...150 {
            let first = Double(step) * 0.05
            let old = fullReads(first: first, rtt: readRTT, adaptive: false)
            let adaptive = fullReads(first: first, rtt: readRTT, adaptive: true)
            let probe = probeMode(first: first, probeRTT: probeRTT, readRTT: readRTT)
            lags.old.append(old.firstText - first)
            lags.adaptive.append(adaptive.firstText - first)
            lags.probe.append(probe.firstText - first)
            counts.oldReads += old.reads; counts.adaptiveReads += adaptive.reads
            counts.probeReads += probe.reads; counts.probeProbes += probe.probes
        }
        func mean(_ values: [Double]) -> Double { values.reduce(0, +) / Double(values.count) }
        func p95(_ values: [Double]) -> Double { values.sorted()[Int(Double(values.count) * 0.95)] }
        rows.append(String(format: "| mean wait once the text exists | %.2f s | %.2f s | %.2f s | | | | | |",
                           mean(lags.old), mean(lags.adaptive), mean(lags.probe)))
        rows.append(String(format: "| p95 wait | %.2f s | %.2f s | %.2f s | | | | | |",
                           p95(lags.old), p95(lags.adaptive), p95(lags.probe)))
        rows.append(String(format: "| worst wait | %.2f s | %.2f s | %.2f s | | | | | |",
                           lags.old.max()!, lags.adaptive.max()!, lags.probe.max()!))
        let n = Double(lags.old.count)
        rows.append(String(format: "| mean requests per answer (first text 0.1-7.5 s) | | | | %.1f | %.1f | %.1f | %.1f | |",
                           Double(counts.oldReads) / n, Double(counts.adaptiveReads) / n, Double(counts.probeReads) / n,
                           Double(counts.probeProbes) / n))
        #expect(mean(lags.probe) < mean(lags.old))
        #expect(p95(lags.probe) < p95(lags.old))
        #expect(lags.probe.max()! <= lags.old.max()! + 0.0001)
        print("PROBE-POLLING-TABLE\n" + rows.joined(separator: "\n"))
    }

    @Test func fiftyAnswersAtOnceStayInsideTheProbeLimitAndAskForFewerFullReadsThanAdaptive() {
        // 50 conversations answering an 8 s answer at the same time, one account each (the limit is per account).
        let probe = probeMode(first: 1.2, probeRTT: 0.1, readRTT: 0.2)
        let adaptive = fullReads(first: 1.2, rtt: 0.2, adaptive: true)
        let old = fullReads(first: 1.2, rtt: 0.2, adaptive: false)
        let span = 8.0
        let rows = [
            "| 50 conversations, answer with text from 1.2 s to 8 s | old (2 s) | #2193 | probe |",
            "|---|---|---|---|",
            String(format: "| full reads per answer | %d | %d | %d |", old.reads, adaptive.reads, probe.reads),
            String(format: "| probes per answer | 0 | 0 | %d |", probe.probes),
            String(format: "| full reads / s, peak, 50 conversations | %.1f | %.1f | %.1f |", 50 * old.peakReads, 50 * adaptive.peakReads,
                           50 * probe.peakReads),
            String(format: "| full reads / s, average over %.0f s, 50 conversations | %.1f | %.1f | %.1f |", span,
                   50 * Double(old.reads) / span, 50 * Double(adaptive.reads) / span, 50 * Double(probe.reads) / span),
            String(format: "| probes / s, peak, 50 conversations | 0 | 0 | %.1f |", 50 * probe.peakProbes),
            String(format: "| probes / s per account, peak (limit 6) | 0 | 0 | %.1f |", probe.peakProbes),
        ]
        print("PROBE-QPS-TABLE\n" + rows.joined(separator: "\n"))
        #expect(probe.peakProbes <= 6)
        #expect(50 * probe.peakReads <= 50 * adaptive.peakReads + 0.01, "the probe never makes full reads more frequent")
        #expect(probe.reads <= adaptive.reads)
    }
}
