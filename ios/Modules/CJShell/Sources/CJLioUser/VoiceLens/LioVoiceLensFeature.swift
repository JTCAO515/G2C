import CoreFoundation
import Foundation

/// Fail-closed feature switches and surface policy for Build 114-C Voice Lens 2.0 (#2969).
///
/// Compliance invariants:
///   - Master switch (`CJ_VOICE_LENS_2_ENABLED` / `G2CVoiceLens2Enabled`) defaults strictly to `false`.
///   - Strict ADR-0020 provider allowlist: ONLY Alibaba Cloud DashScope (`dashscope_sg`, `dashscope_cn`),
///     Google Gemini Live (`gemini_live`), and Apple on-device OS frameworks (`ios_on_device`).
///   - Zero disk persistence of raw audio PCM or camera frames.
public enum LioVoiceLensFeature {
    public static let masterSwitchKey = "CJ_VOICE_LENS_2_ENABLED"
    public static let masterInfoKey = "G2CVoiceLens2Enabled"
    public static let voiceRealtimeInfoKey = "G2CVoiceRealtime2Enabled"
    public static let liveLensInfoKey = "G2CVisualLiveLensEnabled"

    /// Strictly allowlisted ADR-0020 execution providers (fail-closed on any unlisted provider).
    public static let allowedProviders: Set<String> = [
        "dashscope_sg",
        "dashscope_cn",
        "gemini_live",
        "ios_on_device",
    ]

    public static func isProviderAllowed(_ provider: String) -> Bool {
        allowedProviders.contains(provider.trimmingCharacters(in: .whitespacesAndNewlines).lowercased())
    }

    public static func parseFailClosedSwitch(_ value: Any?) -> Bool {
        guard let value else { return false }
        // Guard against NSNumber integer-to-Bool bridging (e.g. Int(1) or Int(42) must NOT parse as Bool true).
        if let number = value as? NSNumber {
            guard CFGetTypeID(number) == CFBooleanGetTypeID() else {
                return false
            }
            return number.boolValue
        }
        if let raw = value as? String {
            let norm = raw.trimmingCharacters(in: .whitespacesAndNewlines).lowercased()
            return norm == "1" || norm == "on" || norm == "yes"
        }
        return false
    }

    public static func isEnabled(
        infoValue: Any? = Bundle.main.object(forInfoDictionaryKey: masterInfoKey),
        envValue: String? = ProcessInfo.processInfo.environment[masterSwitchKey],
        launchArguments: [String] = ProcessInfo.processInfo.arguments
    ) -> Bool {
        #if DEBUG
        if launchArguments.contains("--lio-voice-lens-2-preview") {
            return true
        }
        #endif
        if let infoValue {
            return parseFailClosedSwitch(infoValue)
        }
        if let envValue {
            return parseFailClosedSwitch(envValue)
        }
        return false
    }

    public static var isEnabledInBuild: Bool {
        isEnabled()
    }

    public static func isVoiceRealtime2Enabled(
        masterEnabled: Bool = isEnabledInBuild,
        subFlagValue: Any? = Bundle.main.object(forInfoDictionaryKey: voiceRealtimeInfoKey)
    ) -> Bool {
        guard masterEnabled else { return false }
        if let subFlagValue {
            return parseFailClosedSwitch(subFlagValue)
        }
        return true
    }

    public static func isVisualLiveLensEnabled(
        masterEnabled: Bool = isEnabledInBuild,
        subFlagValue: Any? = Bundle.main.object(forInfoDictionaryKey: liveLensInfoKey)
    ) -> Bool {
        guard masterEnabled else { return false }
        if let subFlagValue {
            return parseFailClosedSwitch(subFlagValue)
        }
        return true
    }
}

/// Build 114-C surface availability policy fixing G01 (1.8s captive-portal breaker) & G02
/// (keeping Face-to-Face Track 3 and offline Live Lens accessible when offline or captive-degraded).
public enum LioVoiceLensSurfacePolicy {
    /// Returns true when on-device Track 3 should take over immediately (offline OR 1.8s captive-portal breaker).
    public static func shouldUseOnDeviceTrack3(
        connectivityState: LioConnectivityState,
        isSystemOffline: Bool,
        onPhoneOnly: Bool,
        voiceLens2Enabled: Bool
    ) -> Bool {
        if onPhoneOnly || isSystemOffline {
            return true
        }
        guard voiceLens2Enabled else {
            return false
        }
        return connectivityState.usesOfflineSurvival
    }

    /// Face-to-Face stays available even offline / captive-degraded when Voice Lens 2.0 is enabled.
    public static func showsFaceToFace(
        flagEnabled: Bool,
        hasRelay: Bool,
        onPhoneOnly: Bool,
        voiceLens2Enabled: Bool
    ) -> Bool {
        if voiceLens2Enabled && flagEnabled {
            return true
        }
        return flagEnabled && hasRelay && !onPhoneOnly
    }

    /// Visual Live Lens stays available offline ($0 AR road signs, QR anti-confusion, 3C scanner) when enabled.
    public static func showsLiveLensScan(
        hasScan: Bool,
        onPhoneOnly: Bool,
        voiceLens2Enabled: Bool
    ) -> Bool {
        if voiceLens2Enabled && hasScan {
            return true
        }
        return hasScan && !onPhoneOnly
    }
}
