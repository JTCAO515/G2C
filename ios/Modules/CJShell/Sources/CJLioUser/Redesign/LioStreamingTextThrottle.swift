import Foundation
import SwiftUI

/// Coalesces high-frequency streaming text updates onto a 30–40ms (default 35ms) flush cadence so
/// SwiftUI message lists never re-layout at 120Hz on every token while still guaranteeing:
/// 1. First non-empty token renders immediately (zero perceived TTFB delay).
/// 2. Intermediate chunks inside the flush window coalesce into a single UI publication.
/// 3. Completion (`finish`) cancels any pending timer and flushes immediately with zero dropped text.
@MainActor @Observable
public final class LioStreamingTextThrottle {
    /// Default coalescing window (35ms — midpoint of the Wave U2 30–40ms budget).
    public static let defaultFlushInterval: Duration = .milliseconds(35)
    /// Soft fade-in duration for newly appended text segments.
    public static let segmentFadeDuration: Double = 0.15

    public let flushInterval: Duration
    public private(set) var displayedText: String = ""
    public private(set) var pendingText: String?
    public private(set) var isStreaming: Bool = false
    public private(set) var flushCount: Int = 0
    /// Newly appended UTF-16/character range from the most recent flush, used for soft fade-in.
    public private(set) var lastAppendedRange: Range<Int>?
    public private(set) var lastFlushInstant: ContinuousClock.Instant?

    private let nowProvider: @MainActor () -> ContinuousClock.Instant
    private let autoSchedule: Bool
    private var flushTask: Task<Void, Never>?

    public init(
        flushInterval: Duration = LioStreamingTextThrottle.defaultFlushInterval,
        autoSchedule: Bool = true,
        now: @escaping @MainActor () -> ContinuousClock.Instant = { ContinuousClock.now }
    ) {
        self.flushInterval = flushInterval
        self.autoSchedule = autoSchedule
        self.nowProvider = now
    }

    /// Returns the soft 150ms fade-in animation for newly streamed segments, or `nil` under Reduce Motion.
    public static func segmentFadeAnimation(reduceMotion: Bool) -> Animation? {
        LioTheme.Motion.animation(.easeOut(duration: segmentFadeDuration), reduceMotion: reduceMotion)
    }

    /// Receives a cumulative streaming snapshot.
    /// The very first non-empty snapshot flushes synchronously; later updates coalesce inside `flushInterval`.
    public func receive(_ snapshot: String) {
        isStreaming = true
        if snapshot == displayedText && pendingText == nil {
            return
        }
        let currentNow = nowProvider()
        // First visible text always bypasses the throttle window for instant first-token feedback.
        if displayedText.isEmpty && !snapshot.isEmpty {
            cancelScheduledFlush()
            commit(snapshot, at: currentNow)
            return
        }
        pendingText = snapshot
        if let lastFlushInstant, currentNow - lastFlushInstant >= flushInterval {
            cancelScheduledFlush()
            commit(snapshot, at: currentNow)
            return
        }
        if lastFlushInstant == nil {
            cancelScheduledFlush()
            commit(snapshot, at: currentNow)
            return
        }
        scheduleFlushIfNeeded(currentNow: currentNow)
    }

    /// Appends an incremental token delta onto the latest queued or displayed text.
    public func append(_ delta: String) {
        guard !delta.isEmpty else { return }
        receive((pendingText ?? displayedText) + delta)
    }

    /// Flushes any pending snapshot whose window has elapsed. Useful for deterministic clock-driven tests.
    @discardableResult
    public func flushIfDue() -> Bool {
        guard let pendingText else { return false }
        let currentNow = nowProvider()
        guard let lastFlushInstant else {
            cancelScheduledFlush()
            commit(pendingText, at: currentNow)
            return true
        }
        guard currentNow - lastFlushInstant >= flushInterval else { return false }
        cancelScheduledFlush()
        commit(pendingText, at: currentNow)
        return true
    }

    /// Cancels any delayed flush and commits the final complete text immediately so zero characters are lost.
    public func finish(finalText: String? = nil) {
        cancelScheduledFlush()
        let resolved = finalText ?? pendingText ?? displayedText
        isStreaming = false
        let currentNow = nowProvider()
        if resolved != displayedText || pendingText != nil {
            commit(resolved, at: currentNow)
        } else {
            pendingText = nil
        }
    }

    /// Clears buffered state for turn reuse or reset.
    public func reset() {
        cancelScheduledFlush()
        displayedText = ""
        pendingText = nil
        isStreaming = false
        flushCount = 0
        lastAppendedRange = nil
        lastFlushInstant = nil
    }

    /// Cancels any background sleep task when the owning view leaves the screen.
    public func cancelScheduledFlush() {
        flushTask?.cancel()
        flushTask = nil
    }

    private func scheduleFlushIfNeeded(currentNow: ContinuousClock.Instant) {
        guard autoSchedule, flushTask == nil else { return }
        let elapsed = lastFlushInstant.map { currentNow - $0 } ?? .zero
        let remaining = elapsed < flushInterval ? flushInterval - elapsed : .zero
        flushTask = Task { @MainActor [weak self] in
            if remaining > .zero {
                try? await Task.sleep(for: remaining)
            }
            guard !Task.isCancelled, let self else { return }
            self.flushTask = nil
            guard let pending = self.pendingText else { return }
            self.commit(pending, at: self.nowProvider())
        }
    }

    private func commit(_ next: String, at instant: ContinuousClock.Instant) {
        let previous = displayedText
        let previousCount = previous.count
        let nextCount = next.count
        if next.hasPrefix(previous) && nextCount > previousCount {
            lastAppendedRange = previousCount..<nextCount
        } else {
            lastAppendedRange = nil
        }
        displayedText = next
        pendingText = nil
        lastFlushInstant = instant
        flushCount += 1
    }
}
