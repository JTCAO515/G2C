import CJMessageClient
import CJMessageHTTP
import Foundation
#if canImport(UIKit)
import UIKit
#endif

/// 58.2 perf: adaptive timeline polling, behind `G2CAdaptivePollingEnabled` (off unless the build says YES). With the
/// flag off the observer keeps its fixed interval and its old failure handling, byte for byte.
enum LioAdaptivePollingFeature {
    static let infoKey = "G2CAdaptivePollingEnabled"
    static func enabled(infoValue: Any?) -> Bool { infoValue as? String == "YES" }

    static var enabledInBuild: Bool {
        if enabled(infoValue: Bundle.main.object(forInfoDictionaryKey: infoKey)) { return true }
        #if DEBUG
        return ProcessInfo.processInfo.arguments.contains("--lio-adaptive-polling-preview")
        #else
        return false
        #endif
    }
}

/// 58.2 perf: the status probe (LIO-timeline-status.1) behind `G2CTimelineProbeEnabled`. Off unless the build says YES, and
/// then only with adaptive polling on as well: the probe is a mode of the adaptive observer, never of the fixed one. With
/// the flag off nothing is probed and the observer is exactly the adaptive one.
enum LioTimelineProbeFeature {
    static let infoKey = "G2CTimelineProbeEnabled"
    static func enabled(infoValue: Any?) -> Bool { infoValue as? String == "YES" }

    /// The probe applies only when both switches are on.
    static func applies(adaptive: Bool, probe: Bool) -> Bool { adaptive && probe }

    static var enabledInBuild: Bool {
        guard LioAdaptivePollingFeature.enabledInBuild else { return false }
        if enabled(infoValue: Bundle.main.object(forInfoDictionaryKey: infoKey)) { return true }
        #if DEBUG
        return ProcessInfo.processInfo.arguments.contains("--lio-timeline-probe-preview")
        #else
        return false
        #endif
    }
}

/// Remembers, for the App session, that the server has no status probe (404), so a later observation does not ask again.
/// A restart asks again once. Shared by every observation of the process; tests pass their own.
final class LioProbeAvailability: @unchecked Sendable {
    static let shared = LioProbeAvailability()
    private let lock = NSLock()
    private var missing = false

    var isUnavailable: Bool { lock.withLock { missing } }
    func markUnavailable() { lock.withLock { missing = true } }
}

/// #2632: when each awaited message was first probed, shared by every observation of the process, so the 60 s probe limit
/// (#2635) counts per message rather than per observation. Without it every new observation of the same unanswered
/// message (the App back in front, the chat screen taking over after the send gave up) probed for another 60 s at
/// 400 ms. Kept in memory only; a restart starts afresh. Tests pass their own.
final class LioProbeBudget: @unchecked Sendable {
    static let shared = LioProbeBudget()
    /// Entries older than this are dropped when a new one is added (they are long past any limit).
    static let retention: Duration = .seconds(600)
    private let lock = NSLock()
    private var firstProbed: [Data: ContinuousClock.Instant] = [:]

    /// The probing time already spent on `messages` (since the earliest of them was first probed), recording `now` for
    /// those not seen before. Zero for no messages (an observation that waits for nothing has no budget).
    func used(by messages: Set<Data>, at now: ContinuousClock.Instant) -> Duration {
        guard !messages.isEmpty else { return .zero }
        return lock.withLock {
            if messages.contains(where: { firstProbed[$0] == nil }) {
                firstProbed = firstProbed.filter { $0.value.duration(to: now) < Self.retention }
            }
            var earliest = now
            for message in messages {
                let first = firstProbed[message] ?? now
                firstProbed[message] = first
                earliest = min(earliest, first)
            }
            return earliest.duration(to: now)
        }
    }
}

/// #2632: when each active answer last changed (its state, text length or progress), shared by every observation of the
/// process, so an answer the server never moves is slowed after `stallSlowAfter` and left after `stallStopAfter` however
/// often the App comes back to the front. A manual refresh (`restart`) starts the count again. In memory only.
final class LioStallClock: @unchecked Sendable {
    static let shared = LioStallClock()
    /// Entries not touched for this long are dropped when a new one is added.
    static let retention: Duration = .seconds(3600)
    private struct Entry { var signature: Int; var changed: ContinuousClock.Instant; var seen: ContinuousClock.Instant }
    private let lock = NSLock()
    private var entries: [Data: Entry] = [:]

    /// Records what a read showed of `turns` (id and a signature of state, text and progress) and returns how long the
    /// most recently changed of them has been unchanged. Zero for no turns, and for a turn seen for the first time.
    func quiet(_ turns: [(id: Data, signature: Int)], at now: ContinuousClock.Instant) -> Duration {
        guard !turns.isEmpty else { return .zero }
        return lock.withLock {
            if turns.contains(where: { entries[$0.id] == nil }) {
                entries = entries.filter { $0.value.seen.duration(to: now) < Self.retention }
            }
            var latest: ContinuousClock.Instant?
            for turn in turns {
                var entry = entries[turn.id] ?? Entry(signature: turn.signature, changed: now, seen: now)
                if entry.signature != turn.signature {
                    entry.signature = turn.signature
                    entry.changed = now
                }
                entry.seen = now
                entries[turn.id] = entry
                latest = max(latest ?? entry.changed, entry.changed)
            }
            return (latest ?? now).duration(to: now)
        }
    }

    /// A manual refresh: the count for these answers starts again now.
    func restart(_ ids: Set<Data>, at now: ContinuousClock.Instant = .now) {
        lock.withLock {
            for id in ids where entries[id] != nil {
                entries[id]?.changed = now
                entries[id]?.seen = now
            }
        }
    }
}

/// What the observer needs to poll adaptively. The service layer knows nothing of UIKit: the foreground check is a closure.
struct LioAdaptivePolling: Sendable {
    var tuning: LioPollSchedule.Tuning = .standard
    /// False while the App is in the background: no request is sent until it is true again, then one read at once.
    var isForeground: @Sendable () -> Bool = { true }
    /// A random draw in 0..<1 for the failure backoff.
    var jitter: @Sendable () -> Double = { Double.random(in: 0..<1) }
    /// The status probe (LIO-timeline-status.1); nil (the default) means none: adaptive full reads only.
    var probe: LioStatusProbe?
    var probeAvailability: LioProbeAvailability = .shared
    /// #2632: the per-message probe time, shared across observations (the App's is `.shared`, see `standard`; a value
    /// made directly, as in tests, has its own).
    var probeBudget = LioProbeBudget()
    /// #2632: when each active answer last changed, shared across observations (`.shared` in the App, see `standard`).
    var stallClock = LioStallClock()

    /// `probe` is used only when `LioTimelineProbeFeature` says both switches are on; its interval is 400 ms.
    static func standard(probe: LioStatusProbe? = nil, probeSwitch: Bool = false) -> Self {
        var value = Self(isForeground: { LioForeground.shared.isForeground })
        value.probeBudget = .shared
        value.stallClock = .shared
        if LioTimelineProbeFeature.applies(adaptive: true, probe: probeSwitch), let probe {
            value.tuning.probeInterval = .milliseconds(400)
            value.probe = probe
        }
        return value
    }
}

extension LioService {
    /// The probe of a signed client. Errors are mapped onto what the observer acts on; nothing is logged or noted, and the
    /// client records no observation for it.
    static func statusProbe(_ client: LioTimelineHTTP) -> LioStatusProbe {
        statusProbe { conversationID in try await client.timelineStatus(conversationID: conversationID) }
    }

    static func statusProbe(
        fetch: @escaping @Sendable (String?) async throws -> LioTimelineStatusWire.Status) -> LioStatusProbe {
        { conversationID in
            do {
                let status = try await fetch(conversationID)
                return status.latest.map { LioStatusReading(messageID: $0.messageID, revision: $0.revision, settled: $0.settled) }
            } catch is CancellationError {
                throw CancellationError()
            } catch let failure as LioTimelineStatusFailure {
                switch failure {
                case .unavailable: throw LioStatusProbeError.unavailable
                case .rateLimited: throw LioStatusProbeError.rateLimited
                case .sessionInvalid: throw LioStatusProbeError.sessionInvalid
                }
            } catch MessageHTTPFailure.credentialsUnavailable {
                throw LioStatusProbeError.sessionInvalid
            } catch RecoveryError.inactive {
                throw LioStatusProbeError.sessionInvalid
            }
        }
    }
}

/// The App's foreground state, from the system's own notifications (no UIKit outside this file). Elsewhere (macOS tests)
/// it is always foreground.
final class LioForeground: @unchecked Sendable {
    static let shared = LioForeground()
    private let lock = NSLock()
    private var background = false

    var isForeground: Bool { lock.withLock { !background } }

    private func set(background: Bool) { lock.withLock { self.background = background } }

    private init() {
        #if canImport(UIKit)
        let center = NotificationCenter.default
        center.addObserver(forName: UIApplication.didEnterBackgroundNotification, object: nil, queue: nil) { [weak self] _ in
            self?.set(background: true)
        }
        center.addObserver(forName: UIApplication.willEnterForegroundNotification, object: nil, queue: nil) { [weak self] _ in
            self?.set(background: false)
        }
        Task { @MainActor [weak self] in
            self?.set(background: UIApplication.shared.applicationState == .background)
        }
        #endif
    }
}
