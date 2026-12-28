import Foundation
import Network
import Observation

/// #2854 (A-10): what the App offers without a connection — today's trip, the show cards, key phone numbers, and
/// translation on this phone. `G2COfflineModeEnabled`: off unless the build says YES.
public enum LioOfflineModeFeature {
    public static func enabled(infoValue: Any?) -> Bool { infoValue as? String == "YES" }

    /// The build's switch, or the Debug preview argument `--lio-offline-mode-preview`.
    public static var enabledInBuild: Bool {
        #if DEBUG
        if ProcessInfo.processInfo.arguments.contains("--lio-offline-mode-preview") { return true }
        #endif
        return enabled(infoValue: Bundle.main.object(forInfoDictionaryKey: "G2COfflineModeEnabled"))
    }
}

/// Whether the phone has a connection right now, as the system reports it, enhanced with the
/// Build 110 1.8s captive-portal / fake-online circuit breaker (`LioCaptivePortalBreaker`).
/// Default initialization contacts no external host unless `probeCaptivePortal` is explicitly triggered.
@MainActor @Observable public final class LioNetworkStatus {
    public static let shared = LioNetworkStatus()

    public private(set) var isOffline: Bool
    public private(set) var connectivityState: LioConnectivityState
    private var breaker: LioCaptivePortalBreaker

    private var monitor: NWPathMonitor?

    /// True when the phone is offline OR tripped by the 1.8s fake-online captive-portal breaker.
    public var isOfflineSurvivalActive: Bool {
        isOffline || connectivityState.usesOfflineSurvival
    }

    /// `forcedOffline` is for tests and the Debug argument `--lio-offline-simulated`: offline, no monitor started.
    public init(forcedOffline: Bool? = nil) {
        #if DEBUG
        let simulated = ProcessInfo.processInfo.arguments.contains("--lio-offline-simulated")
        #else
        let simulated = false
        #endif
        if let forced = forcedOffline ?? (simulated ? true : nil) {
            isOffline = forced
            let initial: LioConnectivityState = forced ? .offline : .online
            connectivityState = initial
            breaker = LioCaptivePortalBreaker(initialState: initial)
            return
        }
        isOffline = false
        connectivityState = .online
        breaker = LioCaptivePortalBreaker(initialState: .online)
        let monitor = NWPathMonitor()
        monitor.pathUpdateHandler = { [weak self] path in
            let offline = path.status != .satisfied
            Task { @MainActor in
                guard let self else { return }
                self.isOffline = offline
                self.connectivityState = self.breaker.applySystemPath(satisfied: !offline)
            }
        }
        monitor.start(queue: DispatchQueue(label: "lio.network-status"))
        self.monitor = monitor
    }

    /// Runs a bounded 1.8s captive-portal check and immediately switches into Offline Survival Mode
    /// if a Chinese airport/hotel Wi-Fi portal redirects or times out beyond 1.8s.
    @discardableResult
    public func probeCaptivePortal(
        force: Bool = false,
        now: Date = .now,
        probe: @escaping @Sendable () async -> LioConnectivityProbeOutcome,
        sleep: @escaping @Sendable (TimeInterval) async throws -> Void = { seconds in
            try await Task.sleep(nanoseconds: UInt64(max(0, seconds) * 1_000_000_000))
        }
    ) async -> LioConnectivityState {
        if isOffline {
            connectivityState = breaker.applySystemPath(satisfied: false, at: now)
            return connectivityState
        }
        guard breaker.canProbe(at: now, force: force) else {
            return connectivityState
        }
        let result = await LioCaptivePortalBreaker.runBoundedProbe(
            timeoutSeconds: LioCaptivePortalBreaker.timeoutSeconds,
            probe: probe,
            sleep: sleep
        )
        switch result {
        case .success(let outcome):
            connectivityState = breaker.applyProbeOutcome(outcome, at: now)
        case .failure(.timeout1800ms):
            connectivityState = breaker.recordTimeout(at: now)
        case .failure:
            connectivityState = breaker.applyProbeOutcome(.transportFailure, at: now)
        }
        return connectivityState
    }
}
