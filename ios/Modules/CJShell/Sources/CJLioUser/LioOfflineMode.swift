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

/// Whether the phone has a connection right now, as the system reports it. Only what the offline banner and the
/// translation path need: no host is contacted to find out.
@MainActor @Observable public final class LioNetworkStatus {
    public static let shared = LioNetworkStatus()

    public private(set) var isOffline: Bool

    private var monitor: NWPathMonitor?

    /// `forcedOffline` is for tests and the Debug argument `--lio-offline-simulated`: offline, no monitor started.
    public init(forcedOffline: Bool? = nil) {
        #if DEBUG
        let simulated = ProcessInfo.processInfo.arguments.contains("--lio-offline-simulated")
        #else
        let simulated = false
        #endif
        if let forced = forcedOffline ?? (simulated ? true : nil) {
            isOffline = forced
            return
        }
        isOffline = false
        let monitor = NWPathMonitor()
        monitor.pathUpdateHandler = { [weak self] path in
            let offline = path.status != .satisfied
            Task { @MainActor in self?.isOffline = offline }
        }
        monitor.start(queue: DispatchQueue(label: "lio.network-status"))
        self.monitor = monitor
    }
}
