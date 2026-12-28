import Foundation
#if os(iOS) && canImport(CoreHaptics)
import CoreHaptics
import UIKit
#endif

// MARK: - Oriental Jade Seal CoreHaptics Specification (东方玉印触觉规范)

/// Signature Go2China CoreHaptics patterns designed around an Oriental Jade Seal tactile language:
/// restrained, non-fatiguing, bounded duration, with automatic safe degradation when hardware
/// lacks CoreHaptics, Reduce Motion is active, or Low Power Mode is enabled.
public nonisolated enum LioJadeSealHapticPattern: String, CaseIterable, Equatable, Hashable, Sendable {
    /// 玉印落纸：soft buffer -> crisp jade seal impression -> gentle xuan-paper settle.
    case sealStamp = "seal_stamp"
    /// 纸页翻转：subtle paper turn resistance -> crisp show-card settle.
    case cardFlip = "card_flip"
    /// 同传换麦：quiet twin crystalline tap signaling bilingual turn readiness.
    case voiceTurnReady = "voice_turn_ready"
    /// 警觉双脉：measured twin-pulse alert for delays, visa thresholds, or critical notices.
    case travelAlert = "travel_alert"

    /// Semantic UIKit fallback used whenever CoreHaptics degrades (unsupported device / Low Power Mode).
    public var fallbackEvent: LioHaptics.Event {
        switch self {
        case .sealStamp: .pressDone
        case .cardFlip: .flip
        case .voiceTurnReady: .wake
        case .travelAlert: .warning
        }
    }
}

public nonisolated enum LioHapticStepKind: String, Equatable, Sendable {
    case transient
    case continuous
}

/// Platform-independent CoreHaptics event step allowing deterministic unit tests on macOS and iOS.
public nonisolated struct LioHapticStep: Equatable, Hashable, Sendable {
    public let kind: LioHapticStepKind
    public let relativeTime: TimeInterval
    public let duration: TimeInterval
    public let intensity: Float
    public let sharpness: Float

    public init(
        kind: LioHapticStepKind,
        relativeTime: TimeInterval,
        duration: TimeInterval = 0,
        intensity: Float,
        sharpness: Float
    ) {
        self.kind = kind
        self.relativeTime = max(0, relativeTime)
        self.duration = kind == .continuous ? max(0.01, duration) : 0
        self.intensity = min(max(intensity, 0), 1)
        self.sharpness = min(max(sharpness, 0), 1)
    }

    public var endTime: TimeInterval {
        relativeTime + duration
    }
}

/// Complete AHAP-equivalent curve specification for a `LioJadeSealHapticPattern`.
public nonisolated struct LioJadeSealHapticCurve: Equatable, Sendable {
    public static let maximumDuration: TimeInterval = 0.45
    public static let reducedMotionIntensityCap: Float = 0.55

    public let pattern: LioJadeSealHapticPattern
    public let steps: [LioHapticStep]

    public var totalDuration: TimeInterval {
        steps.map(\.endTime).max() ?? 0
    }

    /// Canonical Oriental Jade Seal tactile curves.
    public static func fullCurve(for pattern: LioJadeSealHapticPattern) -> LioJadeSealHapticCurve {
        switch pattern {
        case .sealStamp:
            return LioJadeSealHapticCurve(
                pattern: .sealStamp,
                steps: [
                    // 1. Light xuan-paper cushion pre-touch
                    LioHapticStep(kind: .transient, relativeTime: 0.000, intensity: 0.48, sharpness: 0.32),
                    // 2. Crisp jade seal impression
                    LioHapticStep(kind: .transient, relativeTime: 0.048, intensity: 0.90, sharpness: 0.52),
                    // 3. Restrained warm resonance settle
                    LioHapticStep(kind: .continuous, relativeTime: 0.062, duration: 0.125, intensity: 0.34, sharpness: 0.24)
                ]
            )
        case .cardFlip:
            return LioJadeSealHapticCurve(
                pattern: .cardFlip,
                steps: [
                    // 1. Subtle paper lift friction
                    LioHapticStep(kind: .continuous, relativeTime: 0.000, duration: 0.085, intensity: 0.28, sharpness: 0.25),
                    // 2. Clean landing snap
                    LioHapticStep(kind: .transient, relativeTime: 0.088, intensity: 0.64, sharpness: 0.46)
                ]
            )
        case .voiceTurnReady:
            return LioJadeSealHapticCurve(
                pattern: .voiceTurnReady,
                steps: [
                    // Quiet twin porcelain chime taps
                    LioHapticStep(kind: .transient, relativeTime: 0.000, intensity: 0.44, sharpness: 0.74),
                    LioHapticStep(kind: .transient, relativeTime: 0.068, intensity: 0.30, sharpness: 0.64)
                ]
            )
        case .travelAlert:
            return LioJadeSealHapticCurve(
                pattern: .travelAlert,
                steps: [
                    // Measured twin alert beats (distinct from generic taps, never jarring)
                    LioHapticStep(kind: .transient, relativeTime: 0.000, intensity: 0.78, sharpness: 0.66),
                    LioHapticStep(kind: .transient, relativeTime: 0.155, intensity: 0.84, sharpness: 0.72),
                    LioHapticStep(kind: .continuous, relativeTime: 0.175, duration: 0.095, intensity: 0.32, sharpness: 0.40)
                ]
            )
        }
    }

    /// Reduce-Motion-compliant single soft transient curve (zero continuous rumble, intensity <= 0.55).
    public static func reducedMotionCurve(for pattern: LioJadeSealHapticPattern) -> LioJadeSealHapticCurve {
        let baseIntensity: Float = switch pattern {
        case .sealStamp: 0.50
        case .cardFlip: 0.40
        case .voiceTurnReady: 0.34
        case .travelAlert: 0.52
        }
        return LioJadeSealHapticCurve(
            pattern: pattern,
            steps: [
                LioHapticStep(
                    kind: .transient,
                    relativeTime: 0.0,
                    intensity: min(baseIntensity, reducedMotionIntensityCap),
                    sharpness: 0.38
                )
            ]
        )
    }
}

// MARK: - Safe Degradation Policy (Unsupported Hardware / Reduce Motion / Low Power / Background)

public nonisolated struct LioHapticsEnvironmentSnapshot: Equatable, Sendable {
    public let hardwareSupportsHaptics: Bool
    public let reduceMotion: Bool
    public let isLowPowerModeEnabled: Bool
    public let isAppActive: Bool

    public init(
        hardwareSupportsHaptics: Bool,
        reduceMotion: Bool,
        isLowPowerModeEnabled: Bool,
        isAppActive: Bool = true
    ) {
        self.hardwareSupportsHaptics = hardwareSupportsHaptics
        self.reduceMotion = reduceMotion
        self.isLowPowerModeEnabled = isLowPowerModeEnabled
        self.isAppActive = isAppActive
    }
}

public nonisolated enum LioHapticExecutionMode: Equatable, Sendable {
    /// Play full multi-step Jade Seal `CHHapticPattern` via `CHHapticEngine`.
    case coreHapticsFull
    /// Play single restrained `CHHapticEvent` transient (`intensity <= 0.55`, zero continuous vibration).
    case coreHapticsReducedSingleTap
    /// Skip `CHHapticEngine` and safely degrade to lightweight UIKit `UIFeedbackGenerator`.
    case degradedUIKitFallback
    /// Suppress tactile emission completely (e.g. app not in active foreground).
    case suppressed
}

public nonisolated enum LioHapticsEnvironmentPolicy {
    /// Determines the exact tactile execution mode for a given hardware & accessibility state.
    /// - Background / inactive -> `.suppressed`
    /// - Low Power Mode -> `.degradedUIKitFallback` (avoids waking `CHHapticEngine` to preserve battery)
    /// - Unsupported hardware -> `.degradedUIKitFallback` (never crashes on iPad / Simulator / legacy devices)
    /// - Reduce Motion -> `.coreHapticsReducedSingleTap` (removes multi-pulse/continuous waves, caps intensity)
    /// - Full capability -> `.coreHapticsFull`
    public static func resolve(_ snapshot: LioHapticsEnvironmentSnapshot) -> LioHapticExecutionMode {
        guard snapshot.isAppActive else { return .suppressed }
        guard !snapshot.isLowPowerModeEnabled else { return .degradedUIKitFallback }
        guard snapshot.hardwareSupportsHaptics else { return .degradedUIKitFallback }
        if snapshot.reduceMotion {
            return .coreHapticsReducedSingleTap
        }
        return .coreHapticsFull
    }

    /// Resolves the exact curve to send to `CHHapticEngine`, or `nil` when CoreHaptics should not run.
    public static func curve(
        for pattern: LioJadeSealHapticPattern,
        environment: LioHapticsEnvironmentSnapshot
    ) -> LioJadeSealHapticCurve? {
        switch resolve(environment) {
        case .coreHapticsFull:
            return LioJadeSealHapticCurve.fullCurve(for: pattern)
        case .coreHapticsReducedSingleTap:
            return LioJadeSealHapticCurve.reducedMotionCurve(for: pattern)
        case .degradedUIKitFallback, .suppressed:
            return nil
        }
    }
}

// MARK: - Production iOS CoreHaptics Driver (Lazy Engine + Lifecycle Hygiene + Auto Fallback)

#if os(iOS) && canImport(CoreHaptics)
@MainActor
final class LioCoreHapticsDriver {
    static let shared = LioCoreHapticsDriver()

    private var engine: CHHapticEngine?
    private var engineStarted = false
    private var isStartingEngine = false
    private var engineInstanceID: UInt64 = 0
    private var startGeneration: UInt64 = 0
    private var backgroundObserver: NSObjectProtocol?
    private var resignActiveObserver: NSObjectProtocol?

    private init() {
        backgroundObserver = NotificationCenter.default.addObserver(
            forName: UIApplication.didEnterBackgroundNotification,
            object: nil,
            queue: .main
        ) { [weak self] _ in
            MainActor.assumeIsolated {
                self?.stopEngine()
            }
        }
        resignActiveObserver = NotificationCenter.default.addObserver(
            forName: UIApplication.willResignActiveNotification,
            object: nil,
            queue: .main
        ) { [weak self] _ in
            MainActor.assumeIsolated {
                self?.stopEngine()
            }
        }
    }

    func currentEnvironment() -> LioHapticsEnvironmentSnapshot {
        LioHapticsEnvironmentSnapshot(
            hardwareSupportsHaptics: CHHapticEngine.capabilitiesForHardware().supportsHaptics,
            reduceMotion: UIAccessibility.isReduceMotionEnabled,
            isLowPowerModeEnabled: ProcessInfo.processInfo.isLowPowerModeEnabled,
            isAppActive: UIApplication.shared.applicationState == .active
        )
    }

    /// Non-blocking asynchronous prewarm of `CHHapticEngine` (zero synchronous main-thread IPC).
    func prepare() {
        let env = currentEnvironment()
        let mode = LioHapticsEnvironmentPolicy.resolve(env)
        guard mode == .coreHapticsFull || mode == .coreHapticsReducedSingleTap else { return }
        warmEngineAsync()
    }

    /// Plays `pattern` with ZERO synchronous `engine.start()` blocking on `@MainActor`.
    /// When the engine is not yet warm, immediately emits the UIKit `fallback` and starts the
    /// `CHHapticEngine` asynchronously so subsequent cues play the full Jade Seal curve.
    func play(
        _ pattern: LioJadeSealHapticPattern,
        fallback: (LioHaptics.Event) -> Void
    ) {
        let env = currentEnvironment()
        let mode = LioHapticsEnvironmentPolicy.resolve(env)
        switch mode {
        case .suppressed:
            stopEngine()
            return
        case .degradedUIKitFallback:
            stopEngine()
            fallback(pattern.fallbackEvent)
            return
        case .coreHapticsFull, .coreHapticsReducedSingleTap:
            guard let curve = LioHapticsEnvironmentPolicy.curve(for: pattern, environment: env) else {
                fallback(pattern.fallbackEvent)
                return
            }
            guard engineStarted, let activeEngine = engine else {
                fallback(pattern.fallbackEvent)
                warmEngineAsync()
                return
            }
            do {
                let chEvents: [CHHapticEvent] = curve.steps.map { step in
                    let params = [
                        CHHapticEventParameter(parameterID: .hapticIntensity, value: step.intensity),
                        CHHapticEventParameter(parameterID: .hapticSharpness, value: step.sharpness)
                    ]
                    switch step.kind {
                    case .transient:
                        return CHHapticEvent(
                            eventType: .hapticTransient,
                            parameters: params,
                            relativeTime: step.relativeTime
                        )
                    case .continuous:
                        return CHHapticEvent(
                            eventType: .hapticContinuous,
                            parameters: params,
                            relativeTime: step.relativeTime,
                            duration: step.duration
                        )
                    }
                }
                let hapticPattern = try CHHapticPattern(events: chEvents, parameters: [])
                let player = try activeEngine.makePlayer(with: hapticPattern)
                try player.start(atTime: CHHapticTimeImmediate)
            } catch {
                engineStarted = false
                isStartingEngine = false
                fallback(pattern.fallbackEvent)
                warmEngineAsync()
            }
        }
    }

    func stopEngine() {
        engineInstanceID &+= 1
        startGeneration &+= 1
        engineStarted = false
        isStartingEngine = false
        let existing = engine
        engine = nil
        existing?.stop(completionHandler: nil)
    }

    private func warmEngineAsync() {
        guard !engineStarted, !isStartingEngine else { return }
        let targetEngine: CHHapticEngine
        let instanceID: UInt64
        if let existing = engine {
            targetEngine = existing
            instanceID = engineInstanceID
        } else {
            guard let created = try? CHHapticEngine() else { return }
            engineInstanceID &+= 1
            instanceID = engineInstanceID
            created.playsHapticsOnly = true
            created.isAutoShutdownEnabled = true
            created.stoppedHandler = { [weak self] _ in
                Task { @MainActor [weak self] in
                    guard let self, self.engineInstanceID == instanceID else {
                        return
                    }
                    self.startGeneration &+= 1
                    self.engineStarted = false
                    self.isStartingEngine = false
                }
            }
            created.resetHandler = { [weak self] in
                Task { @MainActor [weak self] in
                    guard let self, self.engineInstanceID == instanceID else {
                        return
                    }
                    self.engineInstanceID &+= 1
                    self.startGeneration &+= 1
                    self.engineStarted = false
                    self.isStartingEngine = false
                    self.engine = nil
                }
            }
            engine = created
            targetEngine = created
        }

        startGeneration &+= 1
        let startGen = startGeneration
        isStartingEngine = true
        targetEngine.start { [weak self] error in
            Task { @MainActor [weak self] in
                guard let self,
                      self.engineInstanceID == instanceID,
                      self.startGeneration == startGen else {
                    return
                }
                self.isStartingEngine = false
                self.engineStarted = (error == nil)
            }
        }
    }
}
#endif
