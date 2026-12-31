import Foundation
#if canImport(ActivityKit) && os(iOS)
import ActivityKit
#endif

// MARK: - Zero-PII Dynamic Island / Live Activity Snapshot for Call Lio (Stage 3)

/// Strictly zero-PII Live Activity state payload for an active Call Lio session on Lock Screen & Dynamic Island.
/// NEVER includes transcript lines, place names, passport/hotel info, or personal user identifiers.
public struct LioCallLioLiveActivitySnapshot: Codable, Equatable, Hashable, Sendable {
    public let avatarStateRaw: String
    public let elapsedSeconds: Int
    public let remainingSeconds: Int
    public let isMuted: Bool
    public let isHalfRateStandby: Bool
    public let trackRaw: String
    public let languageCode: String
    public let updatedAtEpoch: TimeInterval

    public init(
        avatarState: LioCallLioAvatarState,
        elapsedSeconds: Int,
        remainingSeconds: Int,
        isMuted: Bool,
        isHalfRateStandby: Bool,
        track: LioCallLioTrack,
        language: LioLanguage,
        updatedAt: Date = .now
    ) {
        self.avatarStateRaw = avatarState.rawValue
        self.elapsedSeconds = max(0, elapsedSeconds)
        self.remainingSeconds = max(0, remainingSeconds)
        self.isMuted = isMuted
        self.isHalfRateStandby = isHalfRateStandby
        self.trackRaw = track.rawValue
        self.languageCode = language.wireCode
        self.updatedAtEpoch = updatedAt.timeIntervalSince1970.isFinite ? updatedAt.timeIntervalSince1970 : 0
    }

    public var avatarState: LioCallLioAvatarState {
        LioCallLioAvatarState(rawValue: avatarStateRaw) ?? .listening
    }

    public var track: LioCallLioTrack {
        LioCallLioTrack(rawValue: trackRaw) ?? .qwenAudio4Live
    }

    public var language: LioLanguage {
        LioLanguage(normalizing: languageCode)
    }

    public var formattedElapsed: String {
        LioCallLioWalletSnapshot.formatClock(seconds: elapsedSeconds)
    }

    public var formattedRemaining: String {
        LioCallLioWalletSnapshot.formatClock(seconds: remainingSeconds)
    }

    public var statusLine: String {
        if isMuted {
            return LioCallLioCopy.muteLabel.text(language)
        }
        if isHalfRateStandby {
            return LioCallLioCopy.halfRateStandbyIndicator.text(language)
        }
        return avatarState.label(language)
    }

    /// Defense-in-depth verification confirming zero PII ever leaks to the Lock Screen / Dynamic Island.
    public var passesZeroPIIGuard: Bool {
        let fields = [avatarStateRaw, trackRaw, languageCode, formattedElapsed, formattedRemaining, statusLine]
        return fields.allSatisfy { !LioLiveActivityPrivacyGuard.containsForbiddenPII($0) }
    }
}

#if canImport(ActivityKit) && os(iOS)
@available(iOS 17.0, *)
public struct LioCallLioActivityAttributes: ActivityAttributes, Sendable {
    public typealias ContentState = LioCallLioLiveActivitySnapshot

    public let sessionToken: String
    public let brandTitle: String

    public init(sessionToken: String = UUID().uuidString, brandTitle: String = "Go2China") {
        self.sessionToken = sessionToken
        self.brandTitle = brandTitle
    }
}
#endif

// MARK: - Injectable Runtime & Controller (macOS + iOS Safe)

public protocol LioCallLioLiveActivityRuntime: Sendable {
    func start(snapshot: LioCallLioLiveActivitySnapshot) async -> Bool
    func update(snapshot: LioCallLioLiveActivitySnapshot) async
    func end() async
}

/// System ActivityKit runtime compiled strictly under `#if canImport(ActivityKit) && os(iOS)`.
/// Stores only the `Sendable` activity identifier and resolves `Activity.activities` inside nonisolated helpers
/// for strict Swift 6 region-isolation compliance.
public actor LioCallLioSystemLiveActivityRuntime: LioCallLioLiveActivityRuntime {
    private var activeActivityID: String?

    public init() {}

    public func start(snapshot: LioCallLioLiveActivitySnapshot) async -> Bool {
        guard snapshot.passesZeroPIIGuard else { return false }
        #if canImport(ActivityKit) && os(iOS)
        guard ActivityAuthorizationInfo().areActivitiesEnabled else { return false }
        await end()
        let createdID = Self.performRequest(snapshot: snapshot)
        activeActivityID = createdID
        return createdID != nil
        #else
        return false
        #endif
    }

    public func update(snapshot: LioCallLioLiveActivitySnapshot) async {
        guard snapshot.passesZeroPIIGuard else { return }
        #if canImport(ActivityKit) && os(iOS)
        guard let id = activeActivityID else { return }
        await Self.performUpdate(activityID: id, snapshot: snapshot)
        #endif
    }

    public func end() async {
        #if canImport(ActivityKit) && os(iOS)
        let id = activeActivityID
        activeActivityID = nil
        if let id {
            await Self.performEnd(activityID: id)
        }
        #endif
    }

    #if canImport(ActivityKit) && os(iOS)
    private nonisolated static func performRequest(snapshot: LioCallLioLiveActivitySnapshot) -> String? {
        do {
            let attributes = LioCallLioActivityAttributes()
            let content = ActivityContent(state: snapshot, staleDate: nil)
            let activity = try Activity<LioCallLioActivityAttributes>.request(
                attributes: attributes,
                content: content,
                pushType: nil
            )
            return activity.id
        } catch {
            return nil
        }
    }

    private nonisolated static func performUpdate(
        activityID: String,
        snapshot: LioCallLioLiveActivitySnapshot
    ) async {
        guard let activity = Activity<LioCallLioActivityAttributes>.activities.first(where: { $0.id == activityID }) else {
            return
        }
        await activity.update(ActivityContent(state: snapshot, staleDate: nil))
    }

    private nonisolated static func performEnd(activityID: String) async {
        guard let activity = Activity<LioCallLioActivityAttributes>.activities.first(where: { $0.id == activityID }) else {
            return
        }
        await activity.end(nil, dismissalPolicy: .immediate)
    }
    #endif
}

/// Coordinates starting, deduplicating updates, and ending the Call Lio Dynamic Island Live Activity.
/// Guards `runtime.start` against Swift concurrency actor reentrancy so concurrent `sync` calls
/// never create duplicate Live Activities and `end()` during an in-flight `start()` cleans up immediately.
@MainActor
public final class LioCallLioLiveActivityController {
    private let runtime: any LioCallLioLiveActivityRuntime
    private let isFeatureEnabled: @Sendable () -> Bool
    public private(set) var isActive: Bool = false
    public private(set) var latestSnapshot: LioCallLioLiveActivitySnapshot?
    private var isStarting: Bool = false
    private var pendingSnapshotDuringStart: LioCallLioLiveActivitySnapshot?
    private var lifecycleGeneration: UInt64 = 0

    public init(
        runtime: any LioCallLioLiveActivityRuntime = LioCallLioSystemLiveActivityRuntime(),
        isFeatureEnabled: @escaping @Sendable () -> Bool = { LioLiveActivityFeature.enabledInBuild }
    ) {
        self.runtime = runtime
        self.isFeatureEnabled = isFeatureEnabled
    }

    public func sync(snapshot: LioCallLioLiveActivitySnapshot) async {
        guard isFeatureEnabled(), snapshot.passesZeroPIIGuard else { return }

        // Coalesce concurrent updates arriving while an initial start() is already suspended.
        if isStarting {
            pendingSnapshotDuringStart = snapshot
            return
        }

        if isActive {
            let myGen = lifecycleGeneration
            latestSnapshot = snapshot
            await runtime.update(snapshot: snapshot)
            guard lifecycleGeneration == myGen, isActive else { return }
            return
        }

        // Flip `isStarting` synchronously BEFORE suspending on `runtime.start` to prevent reentrant double-start.
        isStarting = true
        pendingSnapshotDuringStart = nil
        let myGen = lifecycleGeneration

        let started = await runtime.start(snapshot: snapshot)

        // Fence: if end() ran while start() was suspended, never mark active and clean up the late-started activity.
        guard lifecycleGeneration == myGen else {
            if started && !isStarting && !isActive {
                await runtime.end()
            }
            return
        }

        isStarting = false
        isActive = started
        guard started else {
            pendingSnapshotDuringStart = nil
            return
        }

        latestSnapshot = snapshot

        if let pending = pendingSnapshotDuringStart {
            pendingSnapshotDuringStart = nil
            latestSnapshot = pending
            await runtime.update(snapshot: pending)
        }
    }

    public func end() async {
        lifecycleGeneration &+= 1
        isStarting = false
        isActive = false
        latestSnapshot = nil
        pendingSnapshotDuringStart = nil
        await runtime.end()
    }
}
