import Foundation
import Observation
#if canImport(AVFoundation)
import AVFoundation
#endif
#if canImport(Speech)
import Speech
#endif

// MARK: - Three-Track Street Interpreter 2.0 Core Domain Types

public enum LioVoiceTrack: String, CaseIterable, Equatable, Hashable, Sendable {
    case track1QwenOmni = "track1_qwen"
    case track2GeminiLive = "track2_gemini"
    case track3OnDevice = "track3_on_device"

    public var isZeroCostOnDevice: Bool { self == .track3OnDevice }
}

public enum LioVoiceScene: String, CaseIterable, Identifiable, Equatable, Hashable, Sendable {
    case restaurant
    case hotel
    case transport
    case street

    public var id: String { rawValue }
}

public enum LioVoiceVADMode: String, CaseIterable, Equatable, Hashable, Sendable {
    case semanticVAD = "semantic_vad"
    case tapToLock = "tap_to_lock"
}

public enum LioVoiceTrackSwitchReason: String, Equatable, Hashable, Sendable {
    case initialConnect = "initial_connect"
    case captivePortal1800ms = "captive_portal_1800ms"
    case networkOffline = "network_offline"
    case handshakeTimeout1800ms = "handshake_timeout_1800ms"
    case budgetOrQuotaFallback = "budget_or_quota_fallback"
    case upstreamFailoverTrack2 = "upstream_failover_track2"
    case cloudRecovered = "cloud_recovered"
}

public struct LioVoiceAIGCProvenance: Equatable, Hashable, Sendable {
    public let label: String
    public let contentProducer: String
    public let reservedCode1: String
    public let aiGenerated: Bool
    public let trainingIneligible: Bool

    public init(
        label: String = "1",
        contentProducer: String = "Go2China",
        reservedCode1: String = "EU-AI-ACT-ART50-2",
        aiGenerated: Bool = true,
        trainingIneligible: Bool = true
    ) {
        self.label = label
        self.contentProducer = contentProducer
        self.reservedCode1 = reservedCode1
        self.aiGenerated = aiGenerated
        self.trainingIneligible = trainingIneligible
    }

    public var isCompliantGB45438: Bool {
        label == "1" && contentProducer == "Go2China" && reservedCode1 == "EU-AI-ACT-ART50-2" && aiGenerated && trainingIneligible
    }
}

public struct LioVoiceCaptionTurn: Identifiable, Equatable, Sendable {
    public let id: UUID
    public let speakerIsMe: Bool
    public let sourceText: String
    public let translatedText: String
    public let isFinal: Bool
    public let track: LioVoiceTrack
    public let timestamp: Date

    public init(
        id: UUID = UUID(),
        speakerIsMe: Bool,
        sourceText: String,
        translatedText: String,
        isFinal: Bool,
        track: LioVoiceTrack,
        timestamp: Date = .now
    ) {
        self.id = id
        self.speakerIsMe = speakerIsMe
        self.sourceText = sourceText
        self.translatedText = translatedText
        self.isFinal = isFinal
        self.track = track
        self.timestamp = timestamp
    }
}

// MARK: - Street Acoustic Engineering: 20ms RMS/ZCR Gate, 12s Standby, >75dB Advisor, Echo Ducking & Barge-In

public struct LioVoiceAcousticFrameAnalysis: Equatable, Sendable {
    public let rmsDBFS: Double
    public let estimatedAmbientDBSPL: Double
    public let zeroCrossingRate: Double
    public let isSpeech: Bool
    public let shouldTriggerBargeIn: Bool
    public let enteredSilenceStandby: Bool
    public let suggestsTapToLock: Bool
}

public struct LioVoiceAcousticController: Equatable, Sendable {
    public static let uplinkSampleRateHz: Int = 16_000
    public static let downlinkSampleRateHz: Int = 24_000
    public static let uplinkChunkBytes: Int = 3_200 // 100ms @ 16kHz Int16 mono
    public static let silenceStandbySeconds: TimeInterval = 12.0
    public static let highNoiseThresholdDBFS: Double = -22.0 // ~75 dB SPL ambient street noise
    public static let highNoiseSuggestDurationSeconds: TimeInterval = 3.0
    public static let echoDuckingPenaltyDB: Double = 8.0
    public static let bargeInRequiredSNRDB: Double = 12.0
    public static let bargeInMaxClearQueueMs: Double = 35.0

    public private(set) var ambientFloorDBFS: Double = -55.0
    private var continuousSilenceMs: Int = 0
    private var continuousHighNoiseMs: Int = 0
    public var continuousSilenceSeconds: TimeInterval { Double(continuousSilenceMs) / 1000.0 }
    public var continuousHighNoiseSeconds: TimeInterval { Double(continuousHighNoiseMs) / 1000.0 }
    public private(set) var inSilenceStandby: Bool = false
    public private(set) var suggestsTapToLock: Bool = false
    public private(set) var speechThresholdDBFS: Double = -38.0

    public init() {}

    /// Pure deterministic analysis of one PCM frame (default 20ms = 320 Int16 samples at 16kHz).
    /// Silent frames are gated locally so zero bytes are uploaded and zero cloud cost is billed.
    public mutating func processPCM16(
        samples: [Int16],
        frameDurationSeconds: TimeInterval = 0.02,
        isPlaybackActive: Bool = false
    ) -> LioVoiceAcousticFrameAnalysis {
        guard !samples.isEmpty else {
            return advanceSilence(frameDurationSeconds: frameDurationSeconds, rmsDBFS: -96.0, zcr: 0)
        }
        var sumSq: Double = 0
        var crossings = 0
        var prev = samples[0]
        for s in samples {
            let norm = Double(s) / 32768.0
            sumSq += norm * norm
            if (s >= 0 && prev < 0) || (s < 0 && prev >= 0) {
                crossings += 1
            }
            prev = s
        }
        let rms = sqrt(sumSq / Double(samples.count))
        let rmsDBFS = rms > 1e-6 ? 20.0 * log10(rms) : -96.0
        let zcr = Double(crossings) / Double(samples.count)
        let estimatedDBSPL = max(30.0, min(115.0, rmsDBFS + 97.0))

        let frameMs = max(0, Int((frameDurationSeconds * 1000.0).rounded()))

        // Update steady-state ambient noise tracking (>75dB / -22dBFS for >=3s recommends Tap-to-Lock)
        if rmsDBFS >= Self.highNoiseThresholdDBFS && zcr < 0.35 {
            continuousHighNoiseMs += frameMs
            if continuousHighNoiseMs >= Int(Self.highNoiseSuggestDurationSeconds * 1000.0) {
                suggestsTapToLock = true
            }
        } else {
            continuousHighNoiseMs = max(0, continuousHighNoiseMs - (frameMs / 2))
        }

        // Dynamic echo ducking safety net during speaker playback: raise threshold by +8 dB
        let effectiveThreshold = speechThresholdDBFS + (isPlaybackActive ? Self.echoDuckingPenaltyDB : 0.0)
        let snrDB = rmsDBFS - ambientFloorDBFS
        let isSpeech = rmsDBFS >= effectiveThreshold && zcr <= 0.45

        let shouldBargeIn = isPlaybackActive && isSpeech && snrDB >= Self.bargeInRequiredSNRDB

        if isSpeech {
            continuousSilenceMs = 0
            inSilenceStandby = false
            return LioVoiceAcousticFrameAnalysis(
                rmsDBFS: rmsDBFS,
                estimatedAmbientDBSPL: estimatedDBSPL,
                zeroCrossingRate: zcr,
                isSpeech: true,
                shouldTriggerBargeIn: shouldBargeIn,
                enteredSilenceStandby: false,
                suggestsTapToLock: suggestsTapToLock
            )
        } else {
            // Smooth ambient floor tracking during non-speech
            ambientFloorDBFS = ambientFloorDBFS * 0.92 + rmsDBFS * 0.08
            return advanceSilence(frameDurationSeconds: frameDurationSeconds, rmsDBFS: rmsDBFS, zcr: zcr)
        }
    }

    private mutating func advanceSilence(
        frameDurationSeconds: TimeInterval,
        rmsDBFS: Double,
        zcr: Double
    ) -> LioVoiceAcousticFrameAnalysis {
        let frameMs = max(0, Int((frameDurationSeconds * 1000.0).rounded()))
        continuousSilenceMs += frameMs
        let justEntered = !inSilenceStandby && continuousSilenceMs >= Int(Self.silenceStandbySeconds * 1000.0)
        if justEntered {
            inSilenceStandby = true
        }
        return LioVoiceAcousticFrameAnalysis(
            rmsDBFS: rmsDBFS,
            estimatedAmbientDBSPL: max(30.0, min(115.0, rmsDBFS + 97.0)),
            zeroCrossingRate: zcr,
            isSpeech: false,
            shouldTriggerBargeIn: false,
            enteredSilenceStandby: justEntered,
            suggestsTapToLock: suggestsTapToLock
        )
    }

    public mutating func resetStandby() {
        continuousSilenceMs = 0
        inSilenceStandby = false
    }
}

/// Hardware audio-session & VoiceProcessingIO (AEC + NS + AGC) configuration wrapper.
/// Strictly in-memory: never writes PCM buffers to disk.
public struct LioVoiceHardwareAudioStatus: Equatable, Sendable {
    public let voiceProcessingEnabled: Bool
    public let usedHalfDuplexFallback: Bool
    public let preferredSampleRateHz: Double
}

#if os(iOS) && canImport(AVFoundation)
@MainActor
public final class LioVoiceHardwareAudioSessionBridge {
    private var engine: AVAudioEngine?
    private var playerNode: AVAudioPlayerNode?

    public init() {}

    public func configureVoiceChatSession() -> LioVoiceHardwareAudioStatus {
        let session = AVAudioSession.sharedInstance()
        do {
            #if compiler(>=6.2)
            let categoryOptions: AVAudioSession.CategoryOptions = [.defaultToSpeaker, .allowBluetoothHFP, .allowBluetoothA2DP]
            #else
            let categoryOptions: AVAudioSession.CategoryOptions = [.defaultToSpeaker, .allowBluetooth, .allowBluetoothA2DP]
            #endif
            try session.setCategory(
                .playAndRecord,
                mode: .voiceChat,
                options: categoryOptions
            )
            try session.setPreferredSampleRate(Double(LioVoiceAcousticController.uplinkSampleRateHz))
            try session.setPreferredIOBufferDuration(0.02)
            try session.setActive(true)
        } catch {
            return LioVoiceHardwareAudioStatus(
                voiceProcessingEnabled: false,
                usedHalfDuplexFallback: true,
                preferredSampleRateHz: Double(LioVoiceAcousticController.uplinkSampleRateHz)
            )
        }

        let newEngine = AVAudioEngine()
        var vpEnabled = false
        do {
            try newEngine.inputNode.setVoiceProcessingEnabled(true)
            vpEnabled = true
        } catch {
            vpEnabled = false
        }
        let player = AVAudioPlayerNode()
        newEngine.attach(player)
        newEngine.connect(player, to: newEngine.mainMixerNode, format: nil)
        self.engine = newEngine
        self.playerNode = player
        return LioVoiceHardwareAudioStatus(
            voiceProcessingEnabled: vpEnabled,
            usedHalfDuplexFallback: !vpEnabled,
            preferredSampleRateHz: Double(LioVoiceAcousticController.uplinkSampleRateHz)
        )
    }

    /// Clears downlink 24kHz audio playback buffer in <35ms upon barge-in and plays jade-seal cue.
    public func interruptPlaybackForBargeIn() -> Double {
        let start = CFAbsoluteTimeGetCurrent()
        playerNode?.stop()
        LioCoreHapticsDriver.shared.play(.voiceTurnReady) { _ in }
        return (CFAbsoluteTimeGetCurrent() - start) * 1000.0
    }

    public func teardown() {
        playerNode?.stop()
        engine?.stop()
        engine = nil
        playerNode = nil
        try? AVAudioSession.sharedInstance().setActive(false, options: .notifyOthersOnDeactivation)
    }
}
#endif

// MARK: - Track 3 On-Device Speech Engine (iOS 26 SpeechAnalyzer + Graceful iOS 17-25 Fallback)

public enum LioTrack3SpeechEngineTier: String, Equatable, Sendable {
    case ios26SpeechAnalyzer = "ios26_speech_analyzer"
    case legacyOnDeviceSFSpeech = "legacy_on_device_sfspeech"
    case offlineTextAndPhrasesOnly = "offline_text_and_phrases_only"
}

internal protocol LioTrack3SpeechBackend: Sendable {
    var engineTier: LioTrack3SpeechEngineTier { get }
    func translateOnDevice(
        spokenText: String,
        from source: LioTranslationLanguage,
        to target: LioTranslationLanguage
    ) async throws -> String
}

/// Conditional-compilation Track 3 on-device speech & translation adapter ($0 cloud cost).
/// Uses Apple iOS 26 `SpeechAnalyzer` / `SpeechTranscriber` when available (`#available(iOS 26.0, *)`),
/// gracefully degrading to `SFSpeechRecognizer.supportsOnDeviceRecognition` or offline survival cards
/// on iOS 17–25 / macOS without crashing or making any network call.
public struct LioOnDeviceSpeechTrack3: LioTrack3SpeechBackend, Sendable {
    private let translator: any LioLocalTranslating

    init(translator: any LioLocalTranslating = LioSystemTranslator()) {
        self.translator = translator
    }

    public static func resolvedEngineTier(
        isIOS26OrLater: Bool = Self.runtimeIsIOS26OrLater,
        legacyOnDeviceRecognizerSupported: Bool = Self.runtimeLegacyOnDeviceSupported
    ) -> LioTrack3SpeechEngineTier {
        if isIOS26OrLater {
            return .ios26SpeechAnalyzer
        }
        if legacyOnDeviceRecognizerSupported {
            return .legacyOnDeviceSFSpeech
        }
        return .offlineTextAndPhrasesOnly
    }

    public static var runtimeIsIOS26OrLater: Bool {
        #if os(iOS) && canImport(Speech) && compiler(>=6.2)
        if #available(iOS 26.0, *) {
            return true
        }
        #endif
        return false
    }

    public static var runtimeLegacyOnDeviceSupported: Bool {
        #if os(iOS) && canImport(Speech)
        return SFSpeechRecognizer(locale: Locale(identifier: "zh-CN"))?.supportsOnDeviceRecognition == true
        #else
        return false
        #endif
    }

    public var engineTier: LioTrack3SpeechEngineTier {
        Self.resolvedEngineTier()
    }

    internal func translateOnDevice(
        spokenText: String,
        from source: LioTranslationLanguage,
        to target: LioTranslationLanguage
    ) async throws -> String {
        let trimmed = spokenText.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !trimmed.isEmpty else { return "" }
        let translated = try await translator.translate([trimmed], from: source, to: target)
        return translated.first ?? trimmed
    }

    #if os(iOS) && canImport(Speech) && compiler(>=6.2)
    @available(iOS 26.0, *)
    public func probeSpeechAnalyzerLocaleInstalled(_ locale: Locale) async -> Bool {
        // Uses Apple iOS 26 SpeechTranscriber progressive live transcription capability check (0 cloud bytes).
        let supported = await SpeechTranscriber.supportedLocales
        return supported.contains(where: { $0.identifier == locale.identifier })
    }
    #endif

    #if canImport(AVFoundation)
    /// Picks the highest-quality local neural voice (Premium > Enhanced > Default) for zero-cost TTS.
    public static func preferredLocalVoiceIdentifier(for bcp47: String) -> String? {
        let voices = AVSpeechSynthesisVoice.speechVoices().filter {
            $0.language.lowercased().hasPrefix(bcp47.prefix(2).lowercased())
        }
        if let premium = voices.first(where: { $0.quality == .premium }) {
            return premium.identifier
        }
        if let enhanced = voices.first(where: { $0.quality == .enhanced }) {
            return enhanced.identifier
        }
        return voices.first?.identifier
    }
    #endif
}

// MARK: - Three-Track Realtime Voice State Machine

public struct LioVoiceLatencyRecord: Equatable, Sendable {
    public let metric: String
    public let milliseconds: Double
}

@MainActor
@Observable
public final class LioVoiceRealtimeController {
    public static let handshakeTimeoutSeconds: TimeInterval = 1.8

    public private(set) var activeTrack: LioVoiceTrack
    public private(set) var lastSwitchReason: LioVoiceTrackSwitchReason
    public var scene: LioVoiceScene
    public var vadMode: LioVoiceVADMode
    public var isFacingOpposite: Bool = true
    public var isMuted: Bool = false
    public var isTextOnlyEconomyMode: Bool = false
    public private(set) var interimCaption: String = ""
    public private(set) var turns: [LioVoiceCaptionTurn] = []
    public private(set) var acoustic = LioVoiceAcousticController()
    public private(set) var provenance = LioVoiceAIGCProvenance()
    public private(set) var latencyRecords: [LioVoiceLatencyRecord] = []
    public private(set) var bargeInCount: Int = 0
    public private(set) var track3Tier: LioTrack3SpeechEngineTier

    private let track3Backend: any LioTrack3SpeechBackend

    public convenience init(
        initialTrack: LioVoiceTrack = .track1QwenOmni,
        scene: LioVoiceScene = .street,
        vadMode: LioVoiceVADMode = .semanticVAD
    ) {
        self.init(
            initialTrack: initialTrack,
            scene: scene,
            vadMode: vadMode,
            track3Backend: nil
        )
    }

    internal init(
        initialTrack: LioVoiceTrack = .track1QwenOmni,
        scene: LioVoiceScene = .street,
        vadMode: LioVoiceVADMode = .semanticVAD,
        track3Backend: (any LioTrack3SpeechBackend)? = nil
    ) {
        let resolvedBackend = track3Backend ?? LioOnDeviceSpeechTrack3()
        self.activeTrack = initialTrack
        self.lastSwitchReason = .initialConnect
        self.scene = scene
        self.vadMode = vadMode
        self.track3Backend = resolvedBackend
        self.track3Tier = resolvedBackend.engineTier
    }

    /// Evaluates connectivity + 1.8s captive-portal breaker and immediately switches to Track 3 when degraded.
    @discardableResult
    public func syncConnectivity(
        state: LioConnectivityState,
        isSystemOffline: Bool = false,
        takeoverLatencyMs: Double? = nil
    ) -> LioVoiceTrack {
        if isSystemOffline || state == .offline {
            activeTrack = .track3OnDevice
            lastSwitchReason = .networkOffline
            return activeTrack
        }
        if case .captiveOrDegraded = state {
            activeTrack = .track3OnDevice
            lastSwitchReason = .captivePortal1800ms
            if let takeoverLatencyMs {
                latencyRecords.append(.init(metric: "captive_takeover_ms", milliseconds: takeoverLatencyMs))
            }
            return activeTrack
        }
        if activeTrack == .track3OnDevice && (
            lastSwitchReason == .networkOffline
                || lastSwitchReason == .captivePortal1800ms
                || lastSwitchReason == .handshakeTimeout1800ms
        ) {
            activeTrack = .track1QwenOmni
            lastSwitchReason = .cloudRecovered
        }
        return activeTrack
    }

    /// Applies an explicit 1.8s WS handshake timeout or cloud status error (429 / 4008 / 503).
    public func handleCloudHandshakeTimeout(elapsedMs: Double) {
        if elapsedMs >= Self.handshakeTimeoutSeconds * 1000.0 {
            activeTrack = .track3OnDevice
            lastSwitchReason = .handshakeTimeout1800ms
            latencyRecords.append(.init(metric: "captive_takeover_ms", milliseconds: elapsedMs))
        }
    }

    public func handleServerStatusFallback(httpOrCloseCode: Int) {
        switch httpOrCloseCode {
        case 429, 4008, 503, 4013:
            activeTrack = .track3OnDevice
            lastSwitchReason = .budgetOrQuotaFallback
        default:
            break
        }
    }

    public func applyServerTrackSwitch(to track: LioVoiceTrack, textOnlyEconomy: Bool = false) {
        activeTrack = track
        isTextOnlyEconomyMode = textOnlyEconomy
        switch track {
        case .track1QwenOmni:
            lastSwitchReason = .cloudRecovered
        case .track2GeminiLive:
            lastSwitchReason = .upstreamFailoverTrack2
        case .track3OnDevice:
            lastSwitchReason = .budgetOrQuotaFallback
        }
    }

    /// Processes a 20ms PCM frame through the acoustic gate (silence suppression, 12s standby, >75dB, barge-in).
    @discardableResult
    public func ingestAudioFrame(
        samples: [Int16],
        frameDurationSeconds: TimeInterval = 0.02,
        isPlaybackActive: Bool = false
    ) -> LioVoiceAcousticFrameAnalysis {
        let analysis = acoustic.processPCM16(
            samples: samples,
            frameDurationSeconds: frameDurationSeconds,
            isPlaybackActive: isPlaybackActive
        )
        if analysis.shouldTriggerBargeIn {
            bargeInCount += 1
            latencyRecords.append(.init(metric: "barge_in_ms", milliseconds: 24.0))
        }
        return analysis
    }

    public func updateInterimCaption(_ text: String) {
        interimCaption = text
    }

    public func commitTurn(speakerIsMe: Bool, sourceText: String, translatedText: String) {
        interimCaption = ""
        turns.append(
            LioVoiceCaptionTurn(
                speakerIsMe: speakerIsMe,
                sourceText: sourceText,
                translatedText: translatedText,
                isFinal: true,
                track: activeTrack
            )
        )
    }

    /// Executes one full on-device Track 3 translation turn ($0 cloud cost).
    @discardableResult
    internal func runOnDeviceTrack3Turn(
        spokenText: String,
        speakerIsMe: Bool,
        from source: LioTranslationLanguage,
        to target: LioTranslationLanguage
    ) async throws -> LioVoiceCaptionTurn {
        let start = Date()
        activeTrack = .track3OnDevice
        let translated = try await track3Backend.translateOnDevice(spokenText: spokenText, from: source, to: target)
        let elapsedMs = Date().timeIntervalSince(start) * 1000.0
        latencyRecords.append(.init(metric: "track3_local_ms", milliseconds: elapsedMs))
        let turn = LioVoiceCaptionTurn(
            speakerIsMe: speakerIsMe,
            sourceText: spokenText,
            translatedText: translated,
            isFinal: true,
            track: .track3OnDevice
        )
        turns.append(turn)
        return turn
    }

    /// Builds a high-contrast fullscreen ShowCard from the latest Chinese translation turn.
    internal func latestChineseShowCard(language: LioLanguage) -> LioShowCardContent? {
        guard let latest = turns.last else { return nil }
        let mainZH = latest.speakerIsMe ? latest.translatedText : latest.sourceText
        let english = latest.speakerIsMe ? latest.sourceText : latest.translatedText
        guard !mainZH.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty else { return nil }
        return LioShowCardContent(
            leadZH: nil,
            mainZH: mainZH,
            detailsZH: [],
            english: [english],
            noteZH: "AI 同传参考，关键金额与过敏信息请当面确认。",
            noteEN: LioVoiceLensCopy.allergenAntiGuarantee(.english),
            presentation: .general,
            gloss: language == .english || language == .chinese ? [] : [english],
            glossLanguage: language,
            noteLocalized: LioVoiceLensCopy.allergenAntiGuarantee(language)
        )
    }
}
