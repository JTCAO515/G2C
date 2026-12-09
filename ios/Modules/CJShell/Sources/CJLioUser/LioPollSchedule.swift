import Foundation

/// 58.2 perf: when the next full timeline read happens. Pure logic: no I/O, no clock of its own. Callers pass the time
/// since the observation started (`at`), so a test can drive it with a fake clock.
///
/// Rules (every number is in `Tuning`):
/// - The first `burstWindow` after a question is sent, and while no answer progress has been seen: `burstInterval`.
/// - A read that shows progress (the answer got longer, or the state moved on): `streamingInterval`, and the clock for
///   "no change" restarts.
/// - No change for less than `holdFast`: stay at `streamingInterval`; then `mediumInterval` until `mediumUntil`; then
///   the ceiling (the caller's legacy `pollInterval`, 2 s). Idle conversations never poll fast.
/// - Not known to be active (the question is not on the timeline yet, past the burst): the ceiling, as before.
/// - Past the observation window with nothing active: the caller's recovery interval, as before.
/// - A failed read backs off 1, 2, 4, 8, 15 s (capped, +-20% jitter) and raises a notice only after
///   `noticeThreshold` failures in a row (at once for a failure that needs the person: sign-in, a damaged record).
///
/// The full read costs the server about 0.2 s and a few dozen queries, so the shortest interval is 650 ms. The cheap
/// status probe (LIO-timeline-status.1, `LioProbeSchedule`) uses `probeInterval`, separately from the full-read intervals:
/// with `probeInterval == nil`, the case unless the probe switch is on, only full reads happen.
struct LioPollSchedule: Sendable {
    struct Tuning: Sendable, Equatable {
        var burstWindow: Duration = .seconds(3)
        var burstInterval: Duration = .milliseconds(650)
        var streamingInterval: Duration = .milliseconds(700)
        var holdFast: Duration = .seconds(3)
        var mediumInterval: Duration = .seconds(1)
        var mediumUntil: Duration = .seconds(8)
        var backoff: [Duration] = [.seconds(1), .seconds(2), .seconds(4), .seconds(8), .seconds(15)]
        var jitterFraction = 0.2
        var noticeThreshold = 3
        /// How often the observer re-checks the foreground while the App is in the background (no request is sent).
        var pausedCheckInterval: Duration = .milliseconds(250)
        /// Interval of the status probe (between the end of one probe and the start of the next); nil (the default) means
        /// there is none and nothing is probed. A build with the probe switch on uses 400 ms (the contract says 300-500).
        var probeInterval: Duration?
        /// With a probe, a full read still happens at least this often (the slow safety net for what a probe cannot see:
        /// a saved-trip card, a memory card, an earlier message).
        var probeFallbackFullRead: Duration = .seconds(2)
        /// Waits after a status probe the server limited (429) or that failed; same cap and jitter rules as full reads.
        var probeBackoff: [Duration] = [.seconds(1), .seconds(2), .seconds(4), .seconds(8)]
        /// With a probe, two full reads are never closer than this (end of one to start of the next): the probe makes
        /// full reads rarer, never more frequent than without it.
        var probeFullReadFloor: Duration = .milliseconds(650)
        /// #2635: probing ends this long after the observation started, whatever the probe says, and the ordinary full
        /// reads take over. Every answer the server finished on 12-09 took at most 31 s; a row stuck in `sending`, or in
        /// `answering` without text, would otherwise be probed every 400 ms for as long as the App stays in front.
        var probeLimit: Duration = .seconds(60)
        /// #2632: an active answer whose state and text have not changed for this long (across observations, see
        /// `LioStallClock`) is read only every `stallInterval`; an answer that is moving is never affected.
        var stallSlowAfter: Duration = .seconds(180)
        var stallInterval: Duration = .seconds(30)
        /// #2632: after this long without a change, automatic reads stop and the message offers "Tap to refresh"; a manual
        /// refresh starts the count again.
        var stallStopAfter: Duration = .seconds(900)

        static let standard = Tuning()
    }

    /// What a read showed about the answers being waited for.
    struct Progress: Sendable, Equatable {
        var scalars = 0
        var rank = 0
        static let zero = Progress()

        func advanced(over previous: Progress) -> Bool { scalars > previous.scalars || rank > previous.rank }
        func merged(with other: Progress) -> Progress {
            Progress(scalars: max(scalars, other.scalars), rank: max(rank, other.rank))
        }
    }

    struct Failure: Sendable, Equatable {
        let delay: Duration
        let notify: Bool
    }

    let tuning: Tuning
    /// The caller's `pollInterval`: no adaptive delay is ever longer than this.
    let ceiling: Duration
    private(set) var consecutiveFailures = 0
    private var best = Progress.zero
    private var sawProgress = false
    private var lastChange: Duration = .zero

    init(_ tuning: Tuning = .standard, ceiling: Duration = .seconds(2)) {
        self.tuning = tuning
        self.ceiling = ceiling
    }

    /// The wait before the next full read after a successful one.
    mutating func afterRead(_ progress: Progress, knownActive: Bool, withinWindow: Bool, at now: Duration,
                            recovery: Duration?) -> Duration {
        consecutiveFailures = 0
        let advanced = progress.advanced(over: best)
        best = best.merged(with: progress)
        if advanced {
            sawProgress = true
            lastChange = now
        }
        guard knownActive || withinWindow else { return recovery ?? ceiling }
        let delay: Duration
        if advanced {
            delay = tuning.streamingInterval
        } else if !sawProgress && now < tuning.burstWindow {
            delay = tuning.burstInterval
        } else if !knownActive {
            delay = ceiling
        } else {
            let quiet = now - lastChange
            delay = quiet < tuning.holdFast ? tuning.streamingInterval
                : quiet < tuning.mediumUntil ? tuning.mediumInterval : ceiling
        }
        return min(delay, ceiling)
    }

    /// The wait after a failed read, and whether the person is told. `jitter` is in 0..<1 (a random draw in the App).
    mutating func afterFailure(needsPerson: Bool, jitter: Double) -> Failure {
        consecutiveFailures += 1
        let steps = tuning.backoff.isEmpty ? [ceiling] : tuning.backoff
        let base = steps[min(consecutiveFailures - 1, steps.count - 1)]
        let spread = tuning.jitterFraction * (2 * min(max(jitter, 0), 1) - 1)
        return Failure(delay: base * (1 + spread), notify: needsPerson || consecutiveFailures >= tuning.noticeThreshold)
    }

    /// The wait between two status probes, or nil when there is no probe (a full read each time).
    func probeDelay() -> Duration? { tuning.probeInterval }
}
