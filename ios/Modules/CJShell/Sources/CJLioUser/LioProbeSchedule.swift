import Foundation

/// 58.2 perf, groundwork only: the status probe of the LIO-timeline-status.1 draft (`GET /v4/lio/timeline/status`,
/// not built on the server yet). Nothing here talks to the network and nothing in the App uses it yet: the real probe
/// client comes in its own PR once the server has the endpoint. It exists so the schedule's shape is fixed and tested now.
///
/// What the draft returns for the latest message: its id, a `revision` that grows with every committed step of the answer
/// (0 before it starts) and `settled` (the answer is final). The probe is cheap, so it runs every `probeInterval`
/// (300-500 ms) and a full timeline read happens only when the reading changed.
struct LioStatusReading: Sendable, Equatable {
    let messageID: String
    let revision: Int
    let settled: Bool
}

enum LioStatusProbeError: Error, Sendable, Equatable {
    /// 404: the server's switch is off, or no probe is configured. The observer goes back to full reads only.
    case unavailable
    /// 429 `quota`: the account's probe budget (burst 12, 6 per second) is spent.
    case rateLimited
}

/// A status probe for a conversation (nil = the default one). Returns nil while the conversation has no message.
typealias LioStatusProbe = @Sendable (String?) async throws -> LioStatusReading?

/// Decides, from probe outcomes, whether to do a full read and how long to wait. Pure logic, driven by a fake clock.
struct LioProbeSchedule: Sendable {
    enum Outcome: Sendable, Equatable {
        case reading(LioStatusReading?)
        case unavailable
        case rateLimited
        /// 401, 400, 503, no network ...: what the timeline read would also meet.
        case failed
    }

    enum Mode: Sendable, Equatable { case probing, fullReadsOnly }

    struct Step: Sendable, Equatable {
        /// Do one full timeline read now.
        var fullRead: Bool
        /// Wait this long before the next probe (or, in `fullReadsOnly`, hand over to the full-read schedule).
        var wait: Duration
        /// This answer is settled and is being read for the last time: stop probing.
        var stop: Bool
    }

    let tuning: LioPollSchedule.Tuning
    private(set) var mode = Mode.probing
    private(set) var consecutiveFailures = 0
    private var saved: LioStatusReading??
    private var lastFullRead: Duration?

    init(_ tuning: LioPollSchedule.Tuning = .standard) { self.tuning = tuning }

    private var interval: Duration { tuning.probeInterval ?? .milliseconds(400) }

    mutating func afterProbe(_ outcome: Outcome, at now: Duration, jitter: Double = 0.5) -> Step {
        if mode == .fullReadsOnly { return Step(fullRead: true, wait: .zero, stop: false) }
        switch outcome {
        case .unavailable:
            mode = .fullReadsOnly
            return Step(fullRead: true, wait: .zero, stop: false)
        case .rateLimited, .failed:
            consecutiveFailures += 1
            if outcome == .failed, consecutiveFailures >= tuning.noticeThreshold {
                // A probe that keeps failing is not worth waiting for: the full reads take over.
                mode = .fullReadsOnly
                return Step(fullRead: true, wait: .zero, stop: false)
            }
            let steps = tuning.probeBackoff.isEmpty ? [interval] : tuning.probeBackoff
            let base = steps[min(consecutiveFailures - 1, steps.count - 1)]
            let spread = tuning.jitterFraction * (2 * min(max(jitter, 0), 1) - 1)
            // Only the slow safety net may read while the probe is limited: a limited server is not asked for more.
            return Step(fullRead: due(now), wait: base * (1 + spread), stop: false).recording(&lastFullRead, at: now)
        case .reading(let reading):
            consecutiveFailures = 0
            let changed = saved.map { $0 != reading } ?? true
            saved = .some(reading)
            let settled = reading?.settled == true
            let read = changed || settled || due(now)
            return Step(fullRead: read, wait: interval, stop: settled).recording(&lastFullRead, at: now)
        }
    }

    private func due(_ now: Duration) -> Bool {
        guard let lastFullRead else { return true }
        return now - lastFullRead >= tuning.probeFallbackFullRead
    }
}

private extension LioProbeSchedule.Step {
    func recording(_ last: inout Duration?, at now: Duration) -> Self {
        if fullRead { last = now }
        return self
    }
}
