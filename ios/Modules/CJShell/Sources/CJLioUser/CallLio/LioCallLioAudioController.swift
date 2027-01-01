import Foundation
#if canImport(AVFoundation)
import AVFoundation
#endif
#if os(iOS)
import Darwin
import os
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

// MARK: - Bidirectional Full-Duplex PCM16 Audio Codec, Uplink Chunker & Downlink Generation Queue

/// Deterministic cross-platform PCM16 codec for Call Lio real-time streaming:
/// - Uplink: `16kHz mono PCM16 (Int16 LE)` in `20–60ms` frames (default `40ms` = `640` samples = `1,280` bytes).
/// - Downlink: `24kHz` (or arbitrary `8–48kHz`) mono PCM16 LE -> `Float32` for `AVAudioPlayerNode`.
/// - Strictly in-memory: zero file I/O, zero recording persistence.
public enum LioCallLioPCM16Codec {
    public static let uplinkSampleRate: Double = 16_000.0
    public static let defaultDownlinkSampleRate: Double = 24_000.0
    public static let minChunkDurationMs: Int = 20
    public static let defaultChunkDurationMs: Int = 40
    public static let maxChunkDurationMs: Int = 60
    public static let bytesPerSample: Int = 2

    public static func bytesPerChunk(durationMs: Int = defaultChunkDurationMs, sampleRate: Double = uplinkSampleRate) -> Int {
        let clampedMs = min(max(durationMs, minChunkDurationMs), maxChunkDurationMs)
        let samples = Int((sampleRate * Double(clampedMs) / 1000.0).rounded())
        return max(1, samples) * bytesPerSample
    }

    /// Resamples mono Float32 samples to mono Int16 little-endian PCM data.
    public static func resampleFloat32ToPCM16LE(
        samples: [Float],
        inputSampleRate: Double,
        outputSampleRate: Double = uplinkSampleRate
    ) -> Data {
        guard !samples.isEmpty, inputSampleRate > 0, outputSampleRate > 0 else {
            return Data()
        }
        let resampled = resampleFloat32(samples, from: inputSampleRate, to: outputSampleRate)
        return encodeFloat32ToPCM16LE(resampled)
    }

    /// Linearly resamples mono Float32 PCM between sample rates.
    public static func resampleFloat32(
        _ samples: [Float],
        from inputRate: Double,
        to outputRate: Double
    ) -> [Float] {
        guard !samples.isEmpty, inputRate > 0, outputRate > 0 else { return [] }
        if abs(inputRate - outputRate) < 1.0 {
            return samples
        }
        let ratio = outputRate / inputRate
        let outCount = max(1, Int((Double(samples.count) * ratio).rounded()))
        var out = [Float](repeating: 0, count: outCount)
        let maxIdx = samples.count - 1
        for i in 0..<outCount {
            let srcPos = Double(i) / ratio
            let idx0 = min(maxIdx, Int(srcPos))
            let idx1 = min(maxIdx, idx0 + 1)
            let frac = Float(srcPos - Double(idx0))
            out[i] = samples[idx0] * (1.0 - frac) + samples[idx1] * frac
        }
        return out
    }

    public static func encodeFloat32ToPCM16LE(_ samples: [Float]) -> Data {
        var data = Data(capacity: samples.count * bytesPerSample)
        for sample in samples {
            let finite = sample.isFinite ? sample : 0.0
            let clamped = max(-1.0, min(1.0, finite))
            let scaled = clamped >= 1.0 ? Int16.max : Int16((clamped * 32767.0).rounded())
            var le = scaled.littleEndian
            withUnsafeBytes(of: &le) { data.append(contentsOf: $0) }
        }
        return data
    }

    public static func decodePCM16LEToFloat32(_ data: Data) -> [Float] {
        let sampleCount = data.count / bytesPerSample
        guard sampleCount > 0 else { return [] }
        var out = [Float](repeating: 0, count: sampleCount)
        data.withUnsafeBytes { raw in
            let bytes = raw.bindMemory(to: UInt8.self)
            for i in 0..<sampleCount {
                let lo = UInt16(bytes[i * 2])
                let hi = UInt16(bytes[i * 2 + 1])
                let rawInt = Int16(bitPattern: lo | (hi << 8))
                out[i] = Float(rawInt) / 32768.0
            }
        }
        return out
    }

    public static func encodeBase64(_ pcm16Data: Data) -> String {
        pcm16Data.base64EncodedString()
    }

    public static func decodeBase64(_ base64: String) -> Data? {
        let trimmed = base64.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !trimmed.isEmpty,
              let decoded = Data(base64Encoded: trimmed),
              !decoded.isEmpty,
              decoded.count % bytesPerSample == 0 else {
            return nil
        }
        return decoded
    }
}

/// Accumulates 16kHz mono PCM16 bytes and slices strictly into fixed `20–60ms` uplink frames.
public struct LioCallLioUplinkPCM16Chunker: Sendable {
    public let chunkByteSize: Int
    private var pending = Data()

    public init(chunkDurationMs: Int = LioCallLioPCM16Codec.defaultChunkDurationMs) {
        self.chunkByteSize = LioCallLioPCM16Codec.bytesPerChunk(durationMs: chunkDurationMs)
    }

    public mutating func append(_ pcm16Data: Data) -> [Data] {
        guard !pcm16Data.isEmpty else { return [] }
        pending.append(pcm16Data)
        var emitted: [Data] = []
        while pending.count >= chunkByteSize {
            emitted.append(Data(pending.prefix(chunkByteSize)))
            pending.removeFirst(chunkByteSize)
        }
        return emitted
    }

    public mutating func drainRemainder() -> Data? {
        let evenCount = pending.count - (pending.count % LioCallLioPCM16Codec.bytesPerSample)
        guard evenCount > 0 else {
            pending.removeAll(keepingCapacity: true)
            return nil
        }
        let out = Data(pending.prefix(evenCount))
        pending.removeAll(keepingCapacity: true)
        return out
    }

    public mutating func reset() {
        pending.removeAll(keepingCapacity: true)
    }

    public var bufferedBytes: Int { pending.count }
}

/// Bounded downlink playback queue with `response_id` generation fencing to prevent stale-frame crosstalk
/// and enforce `< 50ms` barge-in / `audio.clear` flush guarantees.
public struct LioCallLioDownlinkAudioQueue: Equatable, Sendable {
    public enum EnqueueDecision: Equatable, Sendable {
        case accepted(generation: UInt64)
        case droppedStaleResponse(responseID: String)
        case droppedBufferFull
    }

    /// Cap queued downlink PCM16 at 3 seconds @ 24kHz mono (~144 KiB) to bound memory & latency.
    public static let defaultMaxBufferedBytes: Int = 144_000
    public static let maxCancelledHistory: Int = 64

    public let maxBufferedBytes: Int
    public private(set) var generation: UInt64 = 0
    public private(set) var activeResponseID: String?
    public private(set) var queuedBytes: Int = 0
    public private(set) var droppedStaleFramesCount: Int = 0
    public private(set) var droppedOverflowFramesCount: Int = 0
    public private(set) var suppressAnonymousUntilNewResponse: Bool = false
    private var cancelledResponseOrder: [String] = []
    private var cancelledResponseSet: Set<String> = []

    public init(maxBufferedBytes: Int = defaultMaxBufferedBytes) {
        self.maxBufferedBytes = max(4_096, maxBufferedBytes)
    }

    public mutating func enqueue(byteCount: Int, responseID: String?) -> EnqueueDecision {
        guard byteCount > 0 else { return .accepted(generation: generation) }
        if let rid = responseID, !rid.isEmpty {
            if cancelledResponseSet.contains(rid) {
                droppedStaleFramesCount += 1
                return .droppedStaleResponse(responseID: rid)
            }
            // A fresh non-cancelled response_id starts a new utterance and lifts anonymous suppression.
            suppressAnonymousUntilNewResponse = false
            if activeResponseID != rid {
                activeResponseID = rid
            }
        } else if suppressAnonymousUntilNewResponse {
            droppedStaleFramesCount += 1
            return .droppedStaleResponse(responseID: "")
        }
        guard queuedBytes + byteCount <= maxBufferedBytes else {
            droppedOverflowFramesCount += 1
            return .droppedBufferFull
        }
        queuedBytes += byteCount
        return .accepted(generation: generation)
    }

    public mutating func markPlayed(byteCount: Int, generation chunkGeneration: UInt64) {
        guard chunkGeneration == generation else { return }
        queuedBytes = max(0, queuedBytes - max(0, byteCount))
    }

    /// Re-enables playback of anonymous (`response_id == nil`) downlink frames once a new server turn begins.
    public mutating func allowAnonymousResponse() {
        suppressAnonymousUntilNewResponse = false
    }

    @discardableResult
    public mutating func clear(responseID: String? = nil, suppressAnonymous: Bool = false) -> UInt64 {
        generation &+= 1
        queuedBytes = 0
        if suppressAnonymous {
            suppressAnonymousUntilNewResponse = true
        } else if responseID == nil {
            // Server-initiated global audio.clear completes old turn; upcoming anonymous frames belong to next turn.
            suppressAnonymousUntilNewResponse = false
        }
        if let rid = responseID, !rid.isEmpty {
            recordCancelledResponseID(rid)
            if activeResponseID == rid {
                activeResponseID = nil
            }
        } else if let current = activeResponseID, !current.isEmpty {
            recordCancelledResponseID(current)
            activeResponseID = nil
        }
        return generation
    }

    public mutating func resetAll() {
        generation &+= 1
        activeResponseID = nil
        queuedBytes = 0
        droppedStaleFramesCount = 0
        droppedOverflowFramesCount = 0
        suppressAnonymousUntilNewResponse = false
        cancelledResponseOrder.removeAll()
        cancelledResponseSet.removeAll()
    }

    public func isResponseCancelled(_ responseID: String) -> Bool {
        cancelledResponseSet.contains(responseID)
    }

    private mutating func recordCancelledResponseID(_ rid: String) {
        guard cancelledResponseSet.insert(rid).inserted else { return }
        cancelledResponseOrder.append(rid)
        if cancelledResponseOrder.count > Self.maxCancelledHistory {
            let evicted = cancelledResponseOrder.removeFirst()
            cancelledResponseSet.remove(evicted)
        }
    }
}

// MARK: - Hardware Audio Routing, Bidirectional PCM16 Engine, Proximity Sensor & ShowCard Mandarin TTS Protocol

@MainActor
public protocol LioCallLioAudioHardwareControlling: AnyObject {
    var onProximityNearEarChanged: (@MainActor (Bool) -> Void)? { get set }
    /// Live in-memory microphone VAD & ambient SPL metering callback (never writes audio to disk).
    var onLiveAudioMetrics: (@MainActor (_ isSpeechDetected: Bool, _ ambientDBSPL: Double) -> Void)? { get set }
    /// Live in-memory `16kHz mono PCM16 (Int16 LE)` uplink chunk (`20–60ms`) callback (never writes audio to disk).
    var onUplinkPCM16Chunk: (@MainActor (Data) -> Void)? { get set }
    /// True when Apple hardware Voice Processing AEC (`setVoiceProcessingEnabled(true)`) is active.
    var isVoiceProcessingAECEnabled: Bool { get }
    /// Checks microphone permission and requests it if undetermined; returns `false` when denied (P0-1).
    func ensureMicrophonePermission() async -> Bool
    func activateVoiceSession(initialRoute: LioCallLioAudioRoute)
    /// Activates AVAudioSession + full-duplex AVAudioEngine; returns `false` if audio engine startup fails (P0-1).
    func activateVoiceSessionResult(initialRoute: LioCallLioAudioRoute) -> Bool
    /// Atomic hardware-level uplink capture gate (P0-2): when `false`, mic tap drops frames & resets chunker.
    func setUplinkCaptureEnabled(_ enabled: Bool)
    func applyAudioRoute(_ route: LioCallLioAudioRoute)
    func setProximityMonitoringEnabled(_ enabled: Bool)
    func enqueueDownlinkPCM16(_ pcm16Data: Data, sampleRate: Int, responseID: String?)
    @discardableResult
    func interruptDownlinkPlayback(responseID: String?, suppressAnonymous: Bool) -> TimeInterval
    func allowAnonymousDownlinkPlayback()
    func drainUplinkChunkRemainder() -> Data?
    func speakMandarinPhrase(_ chineseText: String)
    func stopMandarinSpeech()
    /// Track 3 offline-only speech synthesis helper — strictly no-op whenever cloud audio is active.
    func speakOfflineTrack3Caption(_ text: String, language: LioLanguage, isCloudTrackActive: Bool)
    func deactivateVoiceSession()
}

public extension LioCallLioAudioHardwareControlling {
    var onUplinkPCM16Chunk: (@MainActor (Data) -> Void)? {
        get { nil }
        set {}
    }
    var isVoiceProcessingAECEnabled: Bool { false }
    func ensureMicrophonePermission() async -> Bool { true }
    func activateVoiceSessionResult(initialRoute: LioCallLioAudioRoute) -> Bool {
        activateVoiceSession(initialRoute: initialRoute)
        return true
    }
    func setUplinkCaptureEnabled(_ enabled: Bool) {}
    func enqueueDownlinkPCM16(_ pcm16Data: Data, sampleRate: Int, responseID: String?) {}
    @discardableResult
    func interruptDownlinkPlayback(responseID: String?, suppressAnonymous: Bool = false) -> TimeInterval { 0 }
    func allowAnonymousDownlinkPlayback() {}
    func drainUplinkChunkRemainder() -> Data? { nil }
    func speakOfflineTrack3Caption(_ text: String, language: LioLanguage, isCloudTrackActive: Bool) {}
}

/// Deterministic no-op / spy-friendly fallback used on macOS host unit tests.
@MainActor
public final class LioCallLioNoopAudioHardwareController: LioCallLioAudioHardwareControlling {
    public struct RecordedDownlinkChunk: Equatable, Sendable {
        public let pcm16Data: Data
        public let sampleRate: Int
        public let responseID: String?
        public let generation: UInt64
    }

    public var onProximityNearEarChanged: (@MainActor (Bool) -> Void)?
    public var onLiveAudioMetrics: (@MainActor (_ isSpeechDetected: Bool, _ ambientDBSPL: Double) -> Void)?
    public var onUplinkPCM16Chunk: (@MainActor (Data) -> Void)?
    public var simulatedMicrophonePermissionGranted: Bool = true
    public var simulatedAudioEngineStartSucceeds: Bool = true
    public private(set) var permissionRequestCount: Int = 0
    public private(set) var isUplinkCaptureEnabled: Bool = false
    public private(set) var isVoiceProcessingAECEnabled = false
    public private(set) var isSessionActive = false
    public private(set) var currentRoute: LioCallLioAudioRoute = .speaker
    public private(set) var proximityMonitoringEnabled = false
    public private(set) var proximityToggleHistory: [Bool] = []
    public private(set) var spokenMandarinPhrases: [String] = []
    public private(set) var spokenOfflineCaptions: [String] = []
    public private(set) var downlinkQueue = LioCallLioDownlinkAudioQueue()
    public private(set) var acceptedDownlinkChunks: [RecordedDownlinkChunk] = []
    public private(set) var interruptCount: Int = 0
    public private(set) var lastInterruptLatencySeconds: TimeInterval = 0
    private var uplinkChunker = LioCallLioUplinkPCM16Chunker()

    public init(maxDownlinkBufferBytes: Int = LioCallLioDownlinkAudioQueue.defaultMaxBufferedBytes) {
        self.downlinkQueue = LioCallLioDownlinkAudioQueue(maxBufferedBytes: maxDownlinkBufferBytes)
    }

    public func ensureMicrophonePermission() async -> Bool {
        permissionRequestCount += 1
        return simulatedMicrophonePermissionGranted
    }

    public func activateVoiceSession(initialRoute: LioCallLioAudioRoute) {
        _ = activateVoiceSessionResult(initialRoute: initialRoute)
    }

    public func activateVoiceSessionResult(initialRoute: LioCallLioAudioRoute) -> Bool {
        guard simulatedMicrophonePermissionGranted, simulatedAudioEngineStartSucceeds else {
            isSessionActive = false
            isVoiceProcessingAECEnabled = false
            return false
        }
        isSessionActive = true
        isVoiceProcessingAECEnabled = true
        currentRoute = initialRoute
        setProximityMonitoringEnabled(true)
        return true
    }

    public func setUplinkCaptureEnabled(_ enabled: Bool) {
        isUplinkCaptureEnabled = enabled
        if !enabled {
            uplinkChunker.reset()
        }
    }

    public func applyAudioRoute(_ route: LioCallLioAudioRoute) {
        currentRoute = route
    }

    public func setProximityMonitoringEnabled(_ enabled: Bool) {
        proximityMonitoringEnabled = enabled
        proximityToggleHistory.append(enabled)
    }

    public func enqueueDownlinkPCM16(_ pcm16Data: Data, sampleRate: Int, responseID: String?) {
        let decision = downlinkQueue.enqueue(byteCount: pcm16Data.count, responseID: responseID)
        if case .accepted(let generation) = decision {
            acceptedDownlinkChunks.append(
                RecordedDownlinkChunk(
                    pcm16Data: pcm16Data,
                    sampleRate: sampleRate,
                    responseID: responseID,
                    generation: generation
                )
            )
        }
    }

    @discardableResult
    public func interruptDownlinkPlayback(responseID: String?, suppressAnonymous: Bool = false) -> TimeInterval {
        let start = Date()
        _ = downlinkQueue.clear(responseID: responseID, suppressAnonymous: suppressAnonymous)
        interruptCount += 1
        let elapsed = max(0, Date().timeIntervalSince(start))
        lastInterruptLatencySeconds = elapsed
        return elapsed
    }

    public func allowAnonymousDownlinkPlayback() {
        downlinkQueue.allowAnonymousResponse()
    }

    public func drainUplinkChunkRemainder() -> Data? {
        uplinkChunker.drainRemainder()
    }

    public var uplinkBufferedBytes: Int {
        uplinkChunker.bufferedBytes
    }

    public func speakMandarinPhrase(_ chineseText: String) {
        spokenMandarinPhrases.append(chineseText)
    }

    public func stopMandarinSpeech() {}

    public func speakOfflineTrack3Caption(_ text: String, language: LioLanguage, isCloudTrackActive: Bool) {
        guard !isCloudTrackActive else { return }
        let trimmed = text.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !trimmed.isEmpty else { return }
        spokenOfflineCaptions.append(trimmed)
    }

    public func deactivateVoiceSession() {
        isSessionActive = false
        isVoiceProcessingAECEnabled = false
        isUplinkCaptureEnabled = false
        uplinkChunker.reset()
        downlinkQueue.resetAll()
        setProximityMonitoringEnabled(false)
    }

    public func simulateProximityChange(nearEar: Bool) {
        onProximityNearEarChanged?(nearEar)
    }

    public func simulateLiveAudioMetrics(isSpeechDetected: Bool, ambientDBSPL: Double) {
        onLiveAudioMetrics?(isSpeechDetected, ambientDBSPL)
    }

    public func simulateUplinkPCM16(_ pcm16Data: Data) {
        // P0-2: Hardware-level capture gate drops frames & resets buffer when disabled (muted/standby/PTT-released).
        guard isUplinkCaptureEnabled else {
            uplinkChunker.reset()
            return
        }
        for chunk in uplinkChunker.append(pcm16Data) {
            onUplinkPCM16Chunk?(chunk)
        }
    }

    public func simulateUplinkFloat32(_ samples: [Float], sampleRate: Double) {
        guard isUplinkCaptureEnabled else {
            uplinkChunker.reset()
            return
        }
        let pcm16 = LioCallLioPCM16Codec.resampleFloat32ToPCM16LE(
            samples: samples,
            inputSampleRate: sampleRate,
            outputSampleRate: LioCallLioPCM16Codec.uplinkSampleRate
        )
        simulateUplinkPCM16(pcm16)
    }
}

#if os(iOS)
/// Live iOS full-duplex hardware audio, AEC, streaming playback & proximity controller.
///
/// Compliance invariants (Apple 2.5.4 & 5.1.1):
/// - Uses ONLY standard `AVAudioSession` (`.playAndRecord` + `.voiceChat`) + `UIBackgroundModes: ["audio"]`.
/// - Enables Apple hardware voice-processing AEC (`inputNode.setVoiceProcessingEnabled(true)`) with graceful fallback.
/// - Streams uplink `16kHz mono PCM16 (Int16 LE)` (`40ms` chunks) via `AVAudioConverter` and plays downlink PCM16
///   through a single shared-engine `AVAudioPlayerNode` with `< 50ms` barge-in clear.
/// - Strictly ZERO VoIP/telephony framework usage.
/// - Strictly in-memory: NEVER writes raw microphone audio to disk.
@MainActor
public final class LioCallLioIOSAudioHardwareController: LioCallLioAudioHardwareControlling {
    private struct UplinkTapState: Sendable {
        var captureEnabled: Bool = false
        var chunker = LioCallLioUplinkPCM16Chunker()
    }

    public var onProximityNearEarChanged: (@MainActor (Bool) -> Void)?
    public var onLiveAudioMetrics: (@MainActor (_ isSpeechDetected: Bool, _ ambientDBSPL: Double) -> Void)?
    public var onUplinkPCM16Chunk: (@MainActor (Data) -> Void)?
    public private(set) var isVoiceProcessingAECEnabled: Bool = false

    private nonisolated(unsafe) var proximityObserver: NSObjectProtocol?
    private nonisolated(unsafe) var interruptionObserver: NSObjectProtocol?
    private nonisolated(unsafe) var engineConfigObserver: NSObjectProtocol?
    private nonisolated(unsafe) var ownsActiveAudioSession = false
    private nonisolated(unsafe) let speechSynthesizer = AVSpeechSynthesizer()
    private nonisolated(unsafe) var audioEngine: AVAudioEngine?
    private nonisolated(unsafe) var playerNode: AVAudioPlayerNode?
    private var activeRouteForRecovery: LioCallLioAudioRoute = .speaker
    private var isAudioInterrupted: Bool = false
    private nonisolated(unsafe) let playbackFormat = AVAudioFormat(
        commonFormat: .pcmFormatFloat32,
        sampleRate: LioCallLioPCM16Codec.defaultDownlinkSampleRate,
        channels: 1,
        interleaved: false
    )
    private let uplinkTapStateLock = OSAllocatedUnfairLock(initialState: UplinkTapState())
    private let downlinkQueueLock = OSAllocatedUnfairLock(initialState: LioCallLioDownlinkAudioQueue())

    public init() {}

    deinit {
        if let observer = proximityObserver {
            NotificationCenter.default.removeObserver(observer)
        }
        if let observer = interruptionObserver {
            NotificationCenter.default.removeObserver(observer)
        }
        if let observer = engineConfigObserver {
            NotificationCenter.default.removeObserver(observer)
        }
        playerNode?.stop()
        playerNode?.reset()
        audioEngine?.inputNode.removeTap(onBus: 0)
        audioEngine?.stop()
        playerNode = nil
        audioEngine = nil
        speechSynthesizer.stopSpeaking(at: .immediate)
        if ownsActiveAudioSession {
            ownsActiveAudioSession = false
            try? AVAudioSession.sharedInstance().setActive(false, options: .notifyOthersOnDeactivation)
        }
        Task { @MainActor in
            UIDevice.current.isProximityMonitoringEnabled = false
        }
    }

    public func ensureMicrophonePermission() async -> Bool {
        switch AVAudioApplication.shared.recordPermission {
        case .granted:
            return true
        case .denied:
            return false
        case .undetermined:
            return await withCheckedContinuation { continuation in
                AVAudioApplication.requestRecordPermission { granted in
                    continuation.resume(returning: granted)
                }
            }
        @unknown default:
            return false
        }
    }

    public func activateVoiceSession(initialRoute: LioCallLioAudioRoute) {
        _ = activateVoiceSessionResult(initialRoute: initialRoute)
    }

    public func activateVoiceSessionResult(initialRoute: LioCallLioAudioRoute) -> Bool {
        guard AVAudioApplication.shared.recordPermission == .granted else {
            return false
        }
        activeRouteForRecovery = initialRoute
        isAudioInterrupted = false
        let session = AVAudioSession.sharedInstance()
        do {
            #if compiler(>=6.2)
            let options: AVAudioSession.CategoryOptions = [.defaultToSpeaker, .allowBluetoothHFP, .allowBluetoothA2DP]
            #else
            let options: AVAudioSession.CategoryOptions = [.defaultToSpeaker, .allowBluetooth, .allowBluetoothA2DP]
            #endif
            try session.setCategory(.playAndRecord, mode: .voiceChat, options: options)
            try session.setPreferredSampleRate(LioCallLioPCM16Codec.uplinkSampleRate)
            try session.setPreferredIOBufferDuration(0.02)
            try session.setActive(true)
            ownsActiveAudioSession = true
        } catch {
            ownsActiveAudioSession = false
            return false
        }
        applyAudioRoute(initialRoute)
        setProximityMonitoringEnabled(true)
        installAudioSessionObservers()
        guard startFullDuplexEngineIfPermitted() else {
            deactivateVoiceSession()
            return false
        }
        return true
    }

    public func setUplinkCaptureEnabled(_ enabled: Bool) {
        uplinkTapStateLock.withLock { state in
            state.captureEnabled = enabled
            if !enabled {
                state.chunker.reset()
            }
        }
    }

    /// Constructs a strictly `nonisolated` CoreAudio tap block outside `@MainActor` isolation so Swift 6
    /// emits zero `swift_task_isCurrentExecutor(MainActor)` assertions on `AURemoteIO::IOThread` (R2-P0).
    /// Uses strictly non-blocking `withLockIfAvailable` + `CLOCK_UPTIME_RAW` (~200 ms throttle) to prevent
    /// priority inversion (P1-4) and drops uplink frames with zero buffering when capture gate is closed (P0-2).
    private nonisolated static func makeMeteringTapBlock(
        onMetrics: @escaping @Sendable (Bool, Double) -> Void,
        converter: AVAudioConverter? = nil,
        targetFormat: AVAudioFormat? = nil,
        tapStateLock: OSAllocatedUnfairLock<UplinkTapState>? = nil,
        onUplinkChunk: (@Sendable (Data) -> Void)? = nil
    ) -> AVAudioNodeTapBlock {
        let lastDispatchNanos = OSAllocatedUnfairLock<UInt64>(initialState: 0)
        let throttleIntervalNanos: UInt64 = 200_000_000
        return { buffer, _ in
            let frameLength = Int(buffer.frameLength)
            guard frameLength > 0 else { return }

            // 1. Throttled in-memory RMS/dB SPL metering for VAD & >70dB street noise detection.
            let nowNanos = clock_gettime_nsec_np(CLOCK_UPTIME_RAW)
            let shouldEmit = lastDispatchNanos.withLockIfAvailable { last -> Bool in
                if last == 0 || nowNanos &- last >= throttleIntervalNanos {
                    last = nowNanos
                    return true
                }
                return false
            } ?? false
            if shouldEmit, let channelData = buffer.floatChannelData?[0] {
                var sumSq: Double = 0
                for i in 0..<frameLength {
                    let s = Double(channelData[i])
                    sumSq += s * s
                }
                let rms = sqrt(sumSq / Double(frameLength))
                let dbfs = rms > 1e-6 ? 20.0 * log10(rms) : -96.0
                let estimatedSPL = max(30.0, min(115.0, dbfs + 97.0))
                let isSpeech = dbfs >= -38.0
                onMetrics(isSpeech, estimatedSPL)
            }

            // 2. Atomic hardware uplink gate (P0-2) + strictly non-blocking lock (P1-4):
            //    When muted/standby/PTT-released, skip conversion & emit zero MainActor wakeups.
            guard let tapStateLock, let onUplinkChunk else { return }
            let captureEnabled = tapStateLock.withLockIfAvailable { state -> Bool in
                if !state.captureEnabled {
                    state.chunker.reset()
                    return false
                }
                return true
            } ?? false
            guard captureEnabled else { return }

            var pcm16Bytes: Data?
            if let converter, let targetFormat {
                let ratio = targetFormat.sampleRate / max(1.0, buffer.format.sampleRate)
                let outCapacity = max(1, AVAudioFrameCount(ceil(Double(frameLength) * ratio)) + 16)
                if let outBuffer = AVAudioPCMBuffer(pcmFormat: targetFormat, frameCapacity: outCapacity) {
                    var provided = false
                    var convError: NSError?
                    let status = converter.convert(to: outBuffer, error: &convError) { _, outStatus in
                        if provided {
                            outStatus.pointee = .noDataNow
                            return nil
                        }
                        provided = true
                        outStatus.pointee = .haveData
                        return buffer
                    }
                    if (status == .haveData || status == .inputRanDry),
                       convError == nil,
                       outBuffer.frameLength > 0,
                       let int16Ptr = outBuffer.int16ChannelData?[0] {
                        pcm16Bytes = Data(bytes: int16Ptr, count: Int(outBuffer.frameLength) * MemoryLayout<Int16>.size)
                    }
                }
            }
            if pcm16Bytes == nil, let channelData = buffer.floatChannelData?[0] {
                let samples = Array(UnsafeBufferPointer(start: channelData, count: frameLength))
                pcm16Bytes = LioCallLioPCM16Codec.resampleFloat32ToPCM16LE(
                    samples: samples,
                    inputSampleRate: buffer.format.sampleRate,
                    outputSampleRate: LioCallLioPCM16Codec.uplinkSampleRate
                )
            }
            guard let pcm16Bytes, !pcm16Bytes.isEmpty else { return }
            let chunks = tapStateLock.withLockIfAvailable { state -> [Data] in
                guard state.captureEnabled else {
                    state.chunker.reset()
                    return []
                }
                return state.chunker.append(pcm16Bytes)
            } ?? []
            for chunk in chunks {
                onUplinkChunk(chunk)
            }
        }
    }

    private nonisolated static func makeMainActorMetricsBridge(
        owner: LioCallLioIOSAudioHardwareController
    ) -> @Sendable (Bool, Double) -> Void {
        { [weak owner] isSpeech, estimatedSPL in
            Task { @MainActor [weak owner] in
                owner?.onLiveAudioMetrics?(isSpeech, estimatedSPL)
            }
        }
    }

    private nonisolated static func makeMainActorUplinkBridge(
        owner: LioCallLioIOSAudioHardwareController
    ) -> @Sendable (Data) -> Void {
        { [weak owner] chunk in
            Task { @MainActor [weak owner] in
                owner?.onUplinkPCM16Chunk?(chunk)
            }
        }
    }

    /// Starts the unified full-duplex `AVAudioEngine` with Apple hardware AEC (`setVoiceProcessingEnabled(true)`),
    /// a shared `AVAudioPlayerNode` for low-latency downlink PCM16 playback, and a strictly in-memory
    /// `AVAudioConverter` tap streaming `16kHz mono PCM16 (Int16 LE)` uplink frames.
    @discardableResult
    private func startFullDuplexEngineIfPermitted() -> Bool {
        stopFullDuplexEngine(resetCaptureGate: false)
        guard AVAudioApplication.shared.recordPermission == .granted else {
            return false
        }
        let engine = AVAudioEngine()
        let inputNode = engine.inputNode

        // Enable Apple hardware Voice Processing AEC (graceful fallback on simulator/test hosts).
        do {
            try inputNode.setVoiceProcessingEnabled(true)
            self.isVoiceProcessingAECEnabled = true
        } catch {
            self.isVoiceProcessingAECEnabled = false
        }

        // Attach downlink player node onto the SAME AVAudioEngine so hardware AEC receives the playback reference.
        let player = AVAudioPlayerNode()
        engine.attach(player)
        if let playbackFormat {
            engine.connect(player, to: engine.mainMixerNode, format: playbackFormat)
        } else {
            engine.connect(player, to: engine.mainMixerNode, format: nil)
        }

        let format = inputNode.outputFormat(forBus: 0)
        guard format.sampleRate > 0, format.channelCount > 0 else {
            player.stop()
            engine.stop()
            return false
        }

        let targetFormat = AVAudioFormat(
            commonFormat: .pcmFormatInt16,
            sampleRate: LioCallLioPCM16Codec.uplinkSampleRate,
            channels: 1,
            interleaved: true
        )
        let converter = targetFormat.flatMap { AVAudioConverter(from: format, to: $0) }
        let tapBlock = Self.makeMeteringTapBlock(
            onMetrics: Self.makeMainActorMetricsBridge(owner: self),
            converter: converter,
            targetFormat: targetFormat,
            tapStateLock: uplinkTapStateLock,
            onUplinkChunk: Self.makeMainActorUplinkBridge(owner: self)
        )
        inputNode.installTap(onBus: 0, bufferSize: 1024, format: format, block: tapBlock)

        do {
            engine.prepare()
            try engine.start()
            player.play()
            self.audioEngine = engine
            self.playerNode = player
            return true
        } catch {
            inputNode.removeTap(onBus: 0)
            player.stop()
            engine.stop()
            self.playerNode = nil
            self.audioEngine = nil
            self.isVoiceProcessingAECEnabled = false
            return false
        }
    }

    private func stopFullDuplexEngine(resetCaptureGate: Bool = true) {
        uplinkTapStateLock.withLock { state in
            if resetCaptureGate {
                state.captureEnabled = false
            }
            state.chunker.reset()
        }
        downlinkQueueLock.withLock { $0.resetAll() }
        if let player = playerNode {
            player.stop()
            player.reset()
            playerNode = nil
        }
        if let engine = audioEngine {
            engine.inputNode.removeTap(onBus: 0)
            engine.stop()
            audioEngine = nil
        }
        isVoiceProcessingAECEnabled = false
    }

    private func installAudioSessionObservers() {
        if interruptionObserver == nil {
            interruptionObserver = NotificationCenter.default.addObserver(
                forName: AVAudioSession.interruptionNotification,
                object: AVAudioSession.sharedInstance(),
                queue: .main
            ) { [weak self] notification in
                let rawType = (notification.userInfo?[AVAudioSessionInterruptionTypeKey] as? NSNumber)?.uintValue
                Task { @MainActor [weak self] in
                    self?.handleAudioSessionInterruption(rawType: rawType)
                }
            }
        }
        if engineConfigObserver == nil {
            engineConfigObserver = NotificationCenter.default.addObserver(
                forName: .AVAudioEngineConfigurationChange,
                object: nil,
                queue: .main
            ) { [weak self] _ in
                Task { @MainActor [weak self] in
                    self?.handleAudioEngineConfigurationChange()
                }
            }
        }
    }

    private func removeAudioSessionObservers() {
        if let observer = interruptionObserver {
            NotificationCenter.default.removeObserver(observer)
            interruptionObserver = nil
        }
        if let observer = engineConfigObserver {
            NotificationCenter.default.removeObserver(observer)
            engineConfigObserver = nil
        }
    }

    private func handleAudioSessionInterruption(rawType: UInt?) {
        guard ownsActiveAudioSession, let rawType,
              let type = AVAudioSession.InterruptionType(rawValue: rawType) else { return }
        switch type {
        case .began:
            isAudioInterrupted = true
            playerNode?.pause()
            audioEngine?.pause()
        case .ended:
            isAudioInterrupted = false
            try? AVAudioSession.sharedInstance().setActive(true)
            applyAudioRoute(activeRouteForRecovery)
            _ = startFullDuplexEngineIfPermitted()
        @unknown default:
            break
        }
    }

    private func handleAudioEngineConfigurationChange() {
        guard ownsActiveAudioSession, !isAudioInterrupted else { return }
        applyAudioRoute(activeRouteForRecovery)
        _ = startFullDuplexEngineIfPermitted()
    }

    public func enqueueDownlinkPCM16(_ pcm16Data: Data, sampleRate: Int, responseID: String?) {
        guard !pcm16Data.isEmpty,
              let player = playerNode,
              let engine = audioEngine,
              let playbackFormat else {
            return
        }
        let decision = downlinkQueueLock.withLock { queue in
            queue.enqueue(byteCount: pcm16Data.count, responseID: responseID)
        }
        guard case .accepted(let chunkGeneration) = decision else { return }

        let inputRate = Double(min(max(sampleRate, 8_000), 48_000))
        let floatSamples = LioCallLioPCM16Codec.decodePCM16LEToFloat32(pcm16Data)
        let resampled = LioCallLioPCM16Codec.resampleFloat32(
            floatSamples,
            from: inputRate,
            to: playbackFormat.sampleRate
        )
        guard !resampled.isEmpty,
              let buffer = AVAudioPCMBuffer(pcmFormat: playbackFormat, frameCapacity: AVAudioFrameCount(resampled.count)),
              let dst = buffer.floatChannelData?[0] else {
            downlinkQueueLock.withLock { $0.markPlayed(byteCount: pcm16Data.count, generation: chunkGeneration) }
            return
        }
        buffer.frameLength = AVAudioFrameCount(resampled.count)
        resampled.withUnsafeBufferPointer { src in
            if let base = src.baseAddress {
                dst.update(from: base, count: resampled.count)
            }
        }

        if !engine.isRunning {
            try? engine.start()
        }
        if !player.isPlaying {
            player.play()
        }

        let byteCount = pcm16Data.count
        let queueLock = downlinkQueueLock
        player.scheduleBuffer(buffer) {
            queueLock.withLock { $0.markPlayed(byteCount: byteCount, generation: chunkGeneration) }
        }
    }

    @discardableResult
    public func interruptDownlinkPlayback(responseID: String?, suppressAnonymous: Bool = false) -> TimeInterval {
        let startNanos = clock_gettime_nsec_np(CLOCK_UPTIME_RAW)
        _ = downlinkQueueLock.withLock { $0.clear(responseID: responseID, suppressAnonymous: suppressAnonymous) }
        if let player = playerNode {
            player.stop()
            player.reset()
            if audioEngine?.isRunning == true {
                player.play()
            }
        }
        let endNanos = clock_gettime_nsec_np(CLOCK_UPTIME_RAW)
        return Double(endNanos &- startNanos) / 1_000_000_000.0
    }

    public func allowAnonymousDownlinkPlayback() {
        downlinkQueueLock.withLock { $0.allowAnonymousResponse() }
    }

    public func drainUplinkChunkRemainder() -> Data? {
        uplinkTapStateLock.withLock { $0.chunker.drainRemainder() }
    }

    public func applyAudioRoute(_ route: LioCallLioAudioRoute) {
        activeRouteForRecovery = route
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
        _ = interruptDownlinkPlayback(responseID: nil, suppressAnonymous: false)
        speechSynthesizer.stopSpeaking(at: .immediate)
        let utterance = AVSpeechUtterance(string: trimmed)
        utterance.voice = AVSpeechSynthesisVoice(language: "zh-CN")
        utterance.rate = AVSpeechUtteranceDefaultSpeechRate * 0.94
        speechSynthesizer.speak(utterance)
    }

    public func stopMandarinSpeech() {
        speechSynthesizer.stopSpeaking(at: .immediate)
    }

    /// Track 3 offline fallback TTS ONLY — strictly blocked whenever cloud Track 1/2 audio is active
    /// so captions never double-speak over live cloud voice.
    public func speakOfflineTrack3Caption(_ text: String, language: LioLanguage, isCloudTrackActive: Bool) {
        guard !isCloudTrackActive else { return }
        let trimmed = text.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !trimmed.isEmpty else { return }
        speechSynthesizer.stopSpeaking(at: .immediate)
        let utterance = AVSpeechUtterance(string: trimmed)
        utterance.voice = AVSpeechSynthesisVoice(language: language.bcp47)
        utterance.rate = AVSpeechUtteranceDefaultSpeechRate * 0.96
        speechSynthesizer.speak(utterance)
    }

    public func deactivateVoiceSession() {
        removeAudioSessionObservers()
        isAudioInterrupted = false
        stopFullDuplexEngine(resetCaptureGate: true)
        stopMandarinSpeech()
        setProximityMonitoringEnabled(false)
        if ownsActiveAudioSession {
            ownsActiveAudioSession = false
            try? AVAudioSession.sharedInstance().setActive(false, options: .notifyOthersOnDeactivation)
        }
    }
}
#endif
