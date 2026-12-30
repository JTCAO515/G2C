import Foundation

// MARK: - Transport & Fail-Closed Client

public enum LioLivePulseSubmitResult: Equatable, Sendable {
    case recorded(LioLivePulseVoteResponse)
    case idempotentNoop(LioLivePulseVoteResponse)
    case queuedOffline
    case featureDisabled
    case conflict
    case rateLimited(retryAfterSeconds: Int?)
    case rejected(statusCode: Int)
}

public protocol LioLivePulseTransport: Sendable {
    func submitVote(_ submission: LioLivePulseSubmission) async -> LioLivePulseSubmitResult
    func undoVote(eventID: String, undoToken: String) async -> Bool
    func resetIdentitySalt() async -> Bool
    func fetchSummaries(placeIDs: [String]) async -> [String: LioLivePulsePlaceOverlay]
}

/// Fail-closed Live Pulse client integrating `LioLivePulseFeature`, `LioLivePulseOfflineQueue`,
/// and strict zero-PII closed wire encoding.
public actor LioLivePulseClient {
    private let transport: LioLivePulseTransport
    private let offlineQueue: LioLivePulseOfflineQueue
    private let featureEnabled: @Sendable () -> Bool

    public init(
        transport: LioLivePulseTransport,
        offlineQueue: LioLivePulseOfflineQueue = LioLivePulseOfflineQueue(),
        featureEnabled: @escaping @Sendable () -> Bool = { LioLivePulseFeature.isEnabled() }
    ) {
        self.transport = transport
        self.offlineQueue = offlineQueue
        self.featureEnabled = featureEnabled
    }

    public func submit(
        placeID: String,
        signalType: LioLivePulseSignalType,
        signalValue: LioLivePulseSignalValue,
        triggerSurface: LioLivePulseTriggerSurface,
        proximityHint: LioLivePulseProximityHint = .unknown,
        at now: Date = Date()
    ) async throws -> LioLivePulseSubmitResult {
        guard featureEnabled() else {
            return .featureDisabled
        }
        let submission = try LioLivePulseSubmission(
            placeID: placeID,
            signalType: signalType,
            signalValue: signalValue,
            triggerSurface: triggerSurface,
            proximityHint: proximityHint,
            clientQueuedAgeSeconds: 0
        )
        let result = await transport.submitVote(submission)
        if case .queuedOffline = result {
            _ = try await offlineQueue.enqueue(
                placeID: placeID,
                signalType: signalType,
                signalValue: signalValue,
                triggerSurface: triggerSurface,
                at: now
            )
        }
        return result
    }

    public func undo(eventID: String, undoToken: String) async -> Bool {
        guard featureEnabled() else { return false }
        return await transport.undoVote(eventID: eventID, undoToken: undoToken)
    }

    public func resetIdentitySalt() async -> Bool {
        guard featureEnabled() else { return false }
        await offlineQueue.clearAll()
        return await transport.resetIdentitySalt()
    }

    public func fetchSummaries(placeIDs: [String]) async -> [String: LioLivePulsePlaceOverlay] {
        guard featureEnabled() else { return [:] }
        let valid = placeIDs.filter { LioLivePulsePlaceValidator.isValidCanonicalPlaceID($0) }
        guard !valid.isEmpty else { return [:] }
        return await transport.fetchSummaries(placeIDs: Array(valid.prefix(50)))
    }

    public func flushOfflineQueue(at now: Date = Date()) async -> (flushed: Int, droppedExpired: Int, remaining: Int) {
        guard featureEnabled() else {
            return (0, 0, await offlineQueue.count())
        }
        let tx = transport
        return await offlineQueue.flush(at: now) { submission in
            switch await tx.submitVote(submission) {
            case .recorded, .idempotentNoop, .conflict:
                return true
            case .queuedOffline, .featureDisabled, .rateLimited, .rejected:
                return false
            }
        }
    }

    public func pendingOfflineCount() async -> Int {
        await offlineQueue.count()
    }
}
