import Foundation
#if canImport(AVFoundation)
import AVFoundation
#endif
#if os(iOS)
import UIKit
#endif

// MARK: - Deterministic Ambient Noise & Anti-Burn Silence Monitor (macOS + iOS Testable)

public struct LioCallLioAcousticTickResult: Equatable, Sendable {
    public let ambientDBSPL: Double
    public let shouldSuggestHoldToTalk: Bool
    public let enteredHalfRateStandby30s: Bool
    public let shouldAutoHangup60s: Bool
    public let exitedStandby: Bool
}

/// Pure deterministic acoustic & silence guardrail state machine for Call Lio:
/// - Ambient street noise `> 70 dB SPL` sustained for `>= 3 s` -> suggests switching to Hold-to-Talk.
/// - Continuous silence `>= 30 s` -> enters half-rate standby (`0.5x` billing).
/// - Continuous silence `>= 60 s` -> triggers automatic hangup & session release.
/// - Tool wait / network reconnect pauses silence & billing clocks so users are never overcharged.
public struct LioCallLioAcousticMonitor: Equatable, Sendable {
    public static let highNoiseThresholdDBSPL: Double = 70.0
    public static let highNoiseDurationSeconds: Double = 3.0
    public static let standbySilenceSeconds: Double = 30.0
    public static let autoHangupSilenceSeconds: Double = 60.0

    public private(set) var continuousHighNoiseSeconds: Double = 0.0
    public private(set) var continuousSilenceSeconds: Double = 0.0
    public private(set) var highNoiseBannerTriggered: Bool = false
    public private(set) var highNoiseBannerDismissed: Bool = false
    public private(set) var inHalfRateStandby: Bool = false
    public private(set) var autoHangupTriggered: Bool = false

    public init() {}

    /// Advances the monitor by `deltaSeconds` (typically 1.0s per UI tick or 0.02s per PCM frame).
    public mutating func ingest(
        deltaSeconds: Double,
        isSpeechDetected: Bool,
        ambientDBSPL: Double,
        pickupMode: LioCallLioPickupMode,
        isPausedForToolOrReconnect: Bool
    ) -> LioCallLioAcousticTickResult {
        let dt = (deltaSeconds.isFinite && deltaSeconds > 0) ? deltaSeconds : 0.0
        let clampedDB = ambientDBSPL.isFinite ? min(max(ambientDBSPL, 25.0), 120.0) : 40.0

        // 1. Ambient > 70 dB for 3 consecutive seconds suggests Hold-to-Talk when in hands-free mode.
        var suggestNow = false
        if pickupMode == .handsFreeDuplex && !highNoiseBannerDismissed {
            if clampedDB > Self.highNoiseThresholdDBSPL {
                continuousHighNoiseSeconds += dt
                if continuousHighNoiseSeconds >= Self.highNoiseDurationSeconds {
                    if !highNoiseBannerTriggered {
                        highNoiseBannerTriggered = true
                        suggestNow = true
                    }
                }
            } else {
                continuousHighNoiseSeconds = 0.0
            }
        } else {
            continuousHighNoiseSeconds = 0.0
        }

        // 2. Pause silence timers while waiting on Harness v4 tools or reconnecting.
        if isPausedForToolOrReconnect {
            return LioCallLioAcousticTickResult(
                ambientDBSPL: clampedDB,
                shouldSuggestHoldToTalk: suggestNow || (highNoiseBannerTriggered && !highNoiseBannerDismissed),
                enteredHalfRateStandby30s: false,
                shouldAutoHangup60s: false,
                exitedStandby: false
            )
        }

        // 3. Valid speech resets silence clock and wakes from standby immediately.
        if isSpeechDetected {
            let wasStandby = inHalfRateStandby
            continuousSilenceSeconds = 0.0
            inHalfRateStandby = false
            return LioCallLioAcousticTickResult(
                ambientDBSPL: clampedDB,
                shouldSuggestHoldToTalk: suggestNow || (highNoiseBannerTriggered && !highNoiseBannerDismissed),
                enteredHalfRateStandby30s: false,
                shouldAutoHangup60s: false,
                exitedStandby: wasStandby
            )
        }

        // 4. Advance silence clock -> 30s half-rate standby -> 60s auto-hangup.
        continuousSilenceSeconds += dt
        var enteredStandby = false
        if !inHalfRateStandby && continuousSilenceSeconds >= Self.standbySilenceSeconds {
            inHalfRateStandby = true
            enteredStandby = true
        }
        var shouldHangup = false
        if !autoHangupTriggered && continuousSilenceSeconds >= Self.autoHangupSilenceSeconds {
            autoHangupTriggered = true
            shouldHangup = true
        }

        return LioCallLioAcousticTickResult(
            ambientDBSPL: clampedDB,
            shouldSuggestHoldToTalk: suggestNow || (highNoiseBannerTriggered && !highNoiseBannerDismissed),
            enteredHalfRateStandby30s: enteredStandby,
            shouldAutoHangup60s: shouldHangup,
            exitedStandby: false
        )
    }

    public mutating func dismissHighNoiseSuggestion() {
        highNoiseBannerDismissed = true
        continuousHighNoiseSeconds = 0.0
    }

    public mutating func resetSpeechActivity() {
        continuousSilenceSeconds = 0.0
        inHalfRateStandby = false
    }

    public mutating func resetAll() {
        continuousHighNoiseSeconds = 0.0
        continuousSilenceSeconds = 0.0
        highNoiseBannerTriggered = false
        highNoiseBannerDismissed = false
        inHalfRateStandby = false
        autoHangupTriggered = false
    }
}

// MARK: - Hardware Audio Routing, Proximity Sensor & ShowCard Mandarin TTS Protocol

@MainActor
public protocol LioCallLioAudioHardwareControlling: AnyObject {
    var onProximityNearEarChanged: (@MainActor (Bool) -> Void)? { get set }
    func activateVoiceSession(initialRoute: LioCallLioAudioRoute)
    func applyAudioRoute(_ route: LioCallLioAudioRoute)
    func setProximityMonitoringEnabled(_ enabled: Bool)
    func speakMandarinPhrase(_ chineseText: String)
    func stopMandarinSpeech()
    func deactivateVoiceSession()
}

/// Deterministic no-op / spy-friendly fallback used on macOS host unit tests.
@MainActor
public final class LioCallLioNoopAudioHardwareController: LioCallLioAudioHardwareControlling {
    public var onProximityNearEarChanged: (@MainActor (Bool) -> Void)?
    public private(set) var isSessionActive = false
    public private(set) var currentRoute: LioCallLioAudioRoute = .speaker
    public private(set) var proximityMonitoringEnabled = false
    public private(set) var spokenMandarinPhrases: [String] = []

    public init() {}

    public func activateVoiceSession(initialRoute: LioCallLioAudioRoute) {
        isSessionActive = true
        currentRoute = initialRoute
    }

    public func applyAudioRoute(_ route: LioCallLioAudioRoute) {
        currentRoute = route
    }

    public func setProximityMonitoringEnabled(_ enabled: Bool) {
        proximityMonitoringEnabled = enabled
    }

    public func speakMandarinPhrase(_ chineseText: String) {
        spokenMandarinPhrases.append(chineseText)
    }

    public func stopMandarinSpeech() {}

    public func deactivateVoiceSession() {
        isSessionActive = false
        proximityMonitoringEnabled = false
    }

    public func simulateProximityChange(nearEar: Bool) {
        onProximityNearEarChanged?(nearEar)
    }
}

#if os(iOS)
/// Live iOS hardware audio & proximity controller.
///
/// Compliance invariants (Apple 2.5.4 & 5.1.1):
/// - Uses ONLY standard `AVAudioSession` (`.playAndRecord` + `.voiceChat`) + `UIBackgroundModes: ["audio"]`.
/// - Strictly ZERO VoIP/telephony framework usage.
/// - Enables `UIDevice.current.isProximityMonitoringEnabled` so raising the phone to the ear
///   automatically switches audio to earpiece and turns off the screen to prevent accidental taps.
/// - Strictly in-memory: NEVER writes raw microphone audio to disk.
@MainActor
public final class LioCallLioIOSAudioHardwareController: LioCallLioAudioHardwareControlling {
    public var onProximityNearEarChanged: (@MainActor (Bool) -> Void)?

    private nonisolated(unsafe) var proximityObserver: NSObjectProtocol?
    private nonisolated(unsafe) var ownsActiveAudioSession = false
    private nonisolated(unsafe) let speechSynthesizer = AVSpeechSynthesizer()

    public init() {}

    deinit {
        if let observer = proximityObserver {
            NotificationCenter.default.removeObserver(observer)
        }
        speechSynthesizer.stopSpeaking(at: .immediate)
        if ownsActiveAudioSession {
            ownsActiveAudioSession = false
            try? AVAudioSession.sharedInstance().setActive(false, options: .notifyOthersOnDeactivation)
        }
        Task { @MainActor in
            UIDevice.current.isProximityMonitoringEnabled = false
        }
    }

    public func activateVoiceSession(initialRoute: LioCallLioAudioRoute) {
        let session = AVAudioSession.sharedInstance()
        do {
            #if compiler(>=6.2)
            let options: AVAudioSession.CategoryOptions = [.defaultToSpeaker, .allowBluetoothHFP, .allowBluetoothA2DP]
            #else
            let options: AVAudioSession.CategoryOptions = [.defaultToSpeaker, .allowBluetooth, .allowBluetoothA2DP]
            #endif
            try session.setCategory(.playAndRecord, mode: .voiceChat, options: options)
            try session.setPreferredSampleRate(16_000)
            try session.setPreferredIOBufferDuration(0.02)
            try session.setActive(true)
            ownsActiveAudioSession = true
        } catch {
            ownsActiveAudioSession = false
        }
        applyAudioRoute(initialRoute)
        setProximityMonitoringEnabled(true)
    }

    public func applyAudioRoute(_ route: LioCallLioAudioRoute) {
        let session = AVAudioSession.sharedInstance()
        switch route {
        case .speaker:
            try? session.overrideOutputAudioPort(.speaker)
        case .earpiece:
            try? session.overrideOutputAudioPort(.none)
        case .bluetooth:
            try? session.overrideOutputAudioPort(.none)
            if let btInput = session.availableInputs?.first(where: {
                $0.portType == .bluetoothHFP || $0.portType == .bluetoothLE
            }) {
                try? session.setPreferredInput(btInput)
            }
        }
    }

    public func setProximityMonitoringEnabled(_ enabled: Bool) {
        UIDevice.current.isProximityMonitoringEnabled = enabled
        if enabled {
            if proximityObserver == nil {
                proximityObserver = NotificationCenter.default.addObserver(
                    forName: UIDevice.proximityStateDidChangeNotification,
                    object: UIDevice.current,
                    queue: .main
                ) { [weak self] _ in
                    Task { @MainActor [weak self] in
                        let nearEar = UIDevice.current.proximityState
                        self?.onProximityNearEarChanged?(nearEar)
                    }
                }
            }
        } else {
            if let observer = proximityObserver {
                NotificationCenter.default.removeObserver(observer)
                proximityObserver = nil
            }
        }
    }

    public func speakMandarinPhrase(_ chineseText: String) {
        let trimmed = chineseText.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !trimmed.isEmpty else { return }
        speechSynthesizer.stopSpeaking(at: .immediate)
        let utterance = AVSpeechUtterance(string: trimmed)
        utterance.voice = AVSpeechSynthesisVoice(language: "zh-CN")
        utterance.rate = AVSpeechUtteranceDefaultSpeechRate * 0.94
        speechSynthesizer.speak(utterance)
    }

    public func stopMandarinSpeech() {
        speechSynthesizer.stopSpeaking(at: .immediate)
    }

    public func deactivateVoiceSession() {
        stopMandarinSpeech()
        setProximityMonitoringEnabled(false)
        if ownsActiveAudioSession {
            ownsActiveAudioSession = false
            try? AVAudioSession.sharedInstance().setActive(false, options: .notifyOthersOnDeactivation)
        }
    }
}
#endif
