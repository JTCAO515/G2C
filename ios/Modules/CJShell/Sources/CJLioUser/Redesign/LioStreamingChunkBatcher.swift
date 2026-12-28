import Foundation

/// Lightweight frame-paced coalescer (~40ms default window, within the 33–50ms budget) for
/// incremental streaming `.text` chunks arriving inside `LioConversation.receive(_:)`.
///
/// Guarantees:
/// 1. First non-empty chunk flushes synchronously (zero TTFB delay).
/// 2. High-frequency 1–2 token deltas arriving inside the batch window merge in a plain `String`
///    buffer and publish in a single UI update (~25Hz cap instead of 60–120Hz full-list churn).
/// 3. Any non-text or terminal event (`flushImmediately()`) commits buffered characters synchronously
///    with zero dropped bytes and cancels any scheduled timer.
@MainActor
final class LioStreamingChunkBatcher {
    /// Default coalescing window (40ms — 25Hz cadence inside the 33–50ms WS-5 budget).
    static let defaultBatchInterval: Duration = .milliseconds(40)

    let batchInterval: Duration
    private let autoSchedule: Bool
    private let now: @MainActor () -> ContinuousClock.Instant
    private let onFlush: @MainActor (String) -> Void

    private var buffered = ""
    private var hasFlushedFirstChunk = false
    private var lastFlushInstant: ContinuousClock.Instant?
    private var flushTask: Task<Void, Never>?
    private(set) var flushCount = 0

    var hasPendingChunks: Bool { !buffered.isEmpty }

    init(
        batchInterval: Duration = LioStreamingChunkBatcher.defaultBatchInterval,
        autoSchedule: Bool = true,
        now: @escaping @MainActor () -> ContinuousClock.Instant = { ContinuousClock.now },
        onFlush: @escaping @MainActor (String) -> Void
    ) {
        self.batchInterval = batchInterval
        self.autoSchedule = autoSchedule
        self.now = now
        self.onFlush = onFlush
    }

    func append(_ delta: String) {
        guard !delta.isEmpty else { return }
        buffered += delta
        let currentNow = now()

        // First visible chunk always bypasses batching for instant TTFB.
        if !hasFlushedFirstChunk {
            hasFlushedFirstChunk = true
            commitBuffered(at: currentNow)
            return
        }

        if let lastFlushInstant, currentNow - lastFlushInstant >= batchInterval {
            commitBuffered(at: currentNow)
            return
        }

        scheduleFlushIfNeeded(currentNow: currentNow)
    }

    /// Flushes buffered chunks if the batch window has elapsed (used by deterministic tests).
    @discardableResult
    func flushIfDue() -> Bool {
        guard !buffered.isEmpty else { return false }
        let currentNow = now()
        if let lastFlushInstant, currentNow - lastFlushInstant < batchInterval {
            return false
        }
        commitBuffered(at: currentNow)
        return true
    }

    /// Commits any buffered text immediately and cancels scheduled flushes (lossless boundary).
    func flushImmediately() {
        cancelScheduledFlush()
        guard !buffered.isEmpty else { return }
        hasFlushedFirstChunk = true
        commitBuffered(at: now())
    }

    /// Cancels any pending scheduled flush without emitting remaining buffer (e.g. on cancellation/suspension).
    func cancel() {
        cancelScheduledFlush()
        buffered = ""
    }

    private func commitBuffered(at instant: ContinuousClock.Instant) {
        cancelScheduledFlush()
        let chunk = buffered
        buffered = ""
        lastFlushInstant = instant
        flushCount += 1
        onFlush(chunk)
    }

    private func scheduleFlushIfNeeded(currentNow: ContinuousClock.Instant) {
        guard autoSchedule, flushTask == nil else { return }
        let elapsed = lastFlushInstant.map { currentNow - $0 } ?? .zero
        let remaining = elapsed < batchInterval ? batchInterval - elapsed : .zero
        flushTask = Task { @MainActor [weak self] in
            if remaining > .zero {
                try? await Task.sleep(for: remaining)
            }
            guard !Task.isCancelled, let self else { return }
            self.flushTask = nil
            guard !self.buffered.isEmpty else { return }
            self.commitBuffered(at: self.now())
        }
    }

    private func cancelScheduledFlush() {
        flushTask?.cancel()
        flushTask = nil
    }
}
