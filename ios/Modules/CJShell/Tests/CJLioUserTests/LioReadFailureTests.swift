import Foundation
import Testing
import CJMessageHTTP
@testable import CJLioUser

/// The first read fails; every later read waits until it is cancelled, so the observation can never end on its
/// own (nor run out its window) while the test looks. Nothing here depends on how fast the machine is (#1661).
private actor ReadFailureBoundary {
    var attempts = 0
    func read() async throws -> LioTimelineWire.Page {
        attempts += 1
        if attempts == 1 { throw URLError(.timedOut) }
        try await Task.sleep(for: .seconds(3600))
        throw CancellationError()
    }
}

@MainActor private final class Signal {
    private var fired = false
    private var waiter: CheckedContinuation<Void, Never>?

    func fire() {
        fired = true
        let continuation = waiter
        waiter = nil
        continuation?.resume()
    }

    func wait() async {
        if fired || Task.isCancelled { return }
        await withTaskCancellationHandler {
            await withCheckedContinuation { continuation in
                if fired || Task.isCancelled {
                    continuation.resume()
                } else {
                    waiter = continuation
                }
            }
        } onCancel: {
            Task { @MainActor in self.fire() }
        }
    }
}

@MainActor private func waitUntil(_ predicate: () -> Bool) async {
    while !predicate() && !Task.isCancelled {
        let changed = Signal()
        let alreadyTrue = withObservationTracking {
            predicate()
        } onChange: {
            Task { @MainActor in changed.fire() }
        }
        if alreadyTrue { return }
        await changed.wait()
    }
}

@MainActor @Observable private final class ReaderState {
    var finished = false
}

@MainActor struct LioReadFailureTests {
    @Test(.timeLimit(.minutes(1)))
    func failedReadIsVisibleBeforeTheObservationWindowWithoutAnEmptySuccess() async {
        let boundary = ReadFailureBoundary()
        let service = LioService.timeline(send: { _ in Issue.record("Read-only recovery must not send"); return .uncertain },
            read: { _,_ in try await boundary.read() }, pollInterval: .milliseconds(10), observationWindow: .seconds(3600))
        let model = LioConversation(service: service)
        let state = ReaderState()
        let reader = Task {
            await model.refreshTimeline()
            state.finished = true
        }
        // Suspend via Observation tracking rather than yielding in a tight @MainActor loop, so the
        // reader task is never starved under heavy concurrent load.
        await waitUntil { model.timelineUnavailable || state.finished }
        // Still observing: the failure showed up while the window was open, not because the stream ended.
        #expect(!state.finished)
        #expect(!model.hasLoadedTimeline && model.timelineUnavailable && model.turns.isEmpty)
        #expect(model.timelineFailure != nil)
        #expect(await boundary.attempts > 0)
        reader.cancel()
        await reader.value
        #expect(state.finished)
    }
}
