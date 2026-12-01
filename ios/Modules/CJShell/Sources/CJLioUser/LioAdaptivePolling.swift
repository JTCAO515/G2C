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

/// What the observer needs to poll adaptively. The service layer knows nothing of UIKit: the foreground check is a closure.
struct LioAdaptivePolling: Sendable {
    var tuning: LioPollSchedule.Tuning = .standard
    /// False while the App is in the background: no request is sent until it is true again, then one read at once.
    var isForeground: @Sendable () -> Bool = { true }
    /// A random draw in 0..<1 for the failure backoff.
    var jitter: @Sendable () -> Double = { Double.random(in: 0..<1) }

    static func standard() -> Self { Self(isForeground: { LioForeground.shared.isForeground }) }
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
