import Foundation

/// 58.2 perf: the status probe of LIO-timeline-status.1 (`GET /v4/lio/timeline/status`), behind
/// `G2CTimelineProbeEnabled` (and only with `G2CAdaptivePollingEnabled` on). It returns, for the answer in progress, the
/// message id, a `revision` that grows with every committed step of the answer (0 before it starts) and `settled` (the
/// answer is final). The probe is cheaper than a full read on the server, so it runs every `probeInterval` (400 ms) and a
/// full timeline read happens only when the reading changed.
///
/// The probe is used ONLY UNTIL THE FIRST TEXT: once a full read shows the answer streaming (text, or the answering
/// state), probing ends and the ordinary adaptive full reads of #2193 (`LioPollSchedule`) take over unchanged, so the
/// streaming phase costs the server what #2193 costs.
struct LioStatusReading: Sendable, Equatable {
    let messageID: String
    let revision: Int
    let settled: Bool
}

enum LioStatusProbeError: Error, Sendable, Equatable {
    /// 404: the server's switch is off. The observer goes back to full reads only, and does not ask again this session.
    case unavailable
    /// 429 `quota`: the account's probe budget (burst 12, 6 per second) is spent.
    case rateLimited
    /// 401/403 or no usable sign-in: the full read meets the same and tells the person, so the probe steps aside.
    case sessionInvalid
}

/// A status probe for a conversation (nil = the default one). Returns nil while the conversation has no message.
typealias LioStatusProbe = @Sendable (String?) async throws -> LioStatusReading?

/// Decides, from probe outcomes and a clock, when to probe and when to do a full read. Pure logic: no I/O and no clock of
/// its own, every time is the offset since the observation started (a test drives it with a fake clock).
///
/// - The first thing is one probe (so the first full read already has a saved reading to compare with).
/// - The saved reading is the last probe taken before the last completed full read. A full read is wanted when a probe
///   differs from it in message id, revision or `settled`. Nothing else triggers one, except the slow safety net.
/// - Full reads are never closer than `probeFullReadFloor` (650 ms, end to start): a change seen earlier waits for it.
/// - The safety net: a full read at least every `probeFallbackFullRead` (2 s) however quiet the probe is, for what it
///   cannot see (an earlier message's card, a saved trip). A 429 or a failing probe never stops it.
/// - 404: the probe is over for good (`sawUnavailable`: the caller remembers it for the session). 401/403: over for this
///   observation. A 429 backs off 1, 2, 4, 8 s (+-20%) and keeps probing; any other failure backs off the same way and
///   after `noticeThreshold` in a row hands over to full reads for this observation.
/// - A settled answer that was being waited for (it failed or ended without text), once read, ends probing (`finished`).
/// - The first full read that shows the answer streaming ends probing (`finished`): `fullReadDone(at:streaming:)`.
/// - #2635: probing ends `probeLimit` (60 s) after the observation started (`finished`), for a row the server never moves.
///   #2632: the 60 s count for the messages waited for, not for each observation: `alreadyUsed` is the time since an
///   earlier observation first probed for them (`LioProbeBudget`), so a new observation of the same messages (the App
///   back in front, the chat screen observing after the send gave up) does not start another 60 s.
struct LioProbeSchedule: Sendable {
    enum Outcome: Sendable, Equatable {
        case reading(LioStatusReading?)
        case unavailable
        case rateLimited
        case sessionInvalid
        /// 400, 503, no network, a damaged reply ...: what the timeline read would also meet.
        case failed
    }

    enum Mode: Sendable, Equatable { case probing, fullReadsOnly }

    enum Action: Sendable, Equatable {
        case probe
        case fullRead
        /// Nothing to do for this long (a probe or a full read comes then).
        case wait(Duration)
        /// Probing is over: the ordinary full-read schedule takes it from here.
        case finished
    }

    let tuning: LioPollSchedule.Tuning
    /// The messages being waited for (utf8 of the ids sent). Empty: any message counts.
    private let watching: Set<Data>
    /// #2632: probing time already spent on these messages by earlier observations (zero for the first one).
    let alreadyUsed: Duration
    private(set) var mode = Mode.probing
    private(set) var consecutiveFailures = 0
    /// A settled answer was read after its probe said so.
    private(set) var settledReadDone = false
    /// A full read showed the answer streaming: probing is over, the #2193 schedule goes on.
    private(set) var streamingStarted = false
    /// A probe answered 404: this server has no probe (or it is switched off).
    private(set) var sawUnavailable = false
    private var saved: LioStatusReading??
    private var latest: LioStatusReading??
    private var wantRead = false
    private var probedOnce = false
    private var lastFullRead: Duration?
    private var nextProbe: Duration = .zero

    init(_ tuning: LioPollSchedule.Tuning = .standard, watching: Set<Data> = [], alreadyUsed: Duration = .zero) {
        self.tuning = tuning
        self.watching = watching
        self.alreadyUsed = max(alreadyUsed, .zero)
    }

    /// When, counted from this observation's start, probing ends.
    private var limit: Duration { tuning.probeLimit - alreadyUsed }

    private var interval: Duration { tuning.probeInterval ?? .milliseconds(400) }

    func next(at now: Duration) -> Action {
        guard mode == .probing, !settledReadDone, !streamingStarted, now < limit else { return .finished }
        guard probedOnce else { return .probe }
        let fallback = lastFullRead.map { $0 + tuning.probeFallbackFullRead }
        if wantRead || fallback.map({ now >= $0 }) == true {
            let notBefore = lastFullRead.map { $0 + tuning.probeFullReadFloor } ?? .zero
            return now >= notBefore ? .fullRead : .wait(notBefore - now)
        }
        if now >= nextProbe { return .probe }
        return .wait(min(nextProbe, fallback ?? nextProbe, limit) - now)
    }

    /// A probe finished (`now`: when). `jitter` is in 0..<1 (a random draw in the App) for the backoff.
    mutating func probed(_ outcome: Outcome, at now: Duration, jitter: Double = 0.5) {
        probedOnce = true
        switch outcome {
        case .unavailable:
            mode = .fullReadsOnly
            sawUnavailable = true
        case .sessionInvalid:
            mode = .fullReadsOnly
        case .rateLimited, .failed:
            consecutiveFailures += 1
            if outcome == .failed, consecutiveFailures >= tuning.noticeThreshold {
                // A probe that keeps failing is not worth waiting for: the full reads take over.
                mode = .fullReadsOnly
                return
            }
            let steps = tuning.probeBackoff.isEmpty ? [interval] : tuning.probeBackoff
            let base = steps[min(consecutiveFailures - 1, steps.count - 1)]
            let spread = tuning.jitterFraction * (2 * min(max(jitter, 0), 1) - 1)
            nextProbe = now + base * (1 + spread)
            // Nothing to compare with yet: read once now rather than wait for the safety net.
            if lastFullRead == nil { wantRead = true }
        case .reading(let reading):
            consecutiveFailures = 0
            latest = .some(reading)
            nextProbe = now + interval
            if saved.map({ $0 != reading }) ?? true { wantRead = true }
        }
    }

    /// A full read finished successfully (`now`: when). The reading it is compared with later is the last probe before it.
    /// `streaming`: the read showed text, or the answer in the answering state, for the message(s) waited for.
    mutating func fullReadDone(at now: Duration, streaming: Bool = false) {
        lastFullRead = now
        if streaming { streamingStarted = true }
        wantRead = false
        if let latest { saved = latest }
        if case .some(.some(let reading)) = latest, reading.settled,
           watching.isEmpty || watching.contains(Data(reading.messageID.utf8)) {
            settledReadDone = true
        }
    }

    /// A full read failed: the retry is a full read again (after the failure backoff), not another probe.
    mutating func fullReadFailed() { wantRead = true }
}
