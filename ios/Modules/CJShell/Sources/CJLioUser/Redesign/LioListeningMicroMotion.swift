import AVFoundation
import CoreGraphics
import Foundation
import ImageIO
import Observation
import SwiftUI
#if os(iOS)
import UIKit
#endif

/// The two pre-decoded static frames used for `.listening` during keyboard focus / typing.
/// Using pre-decoded static bitmaps eliminates H.264 `AVPlayer` decoding and `repeatForever`
/// GPU redraws while the traveler is actively typing (WS-5 P0 fix for PR #3694 regression).
enum LioListeningFrameSlot: Equatable, Sendable {
    /// Open-eyed attentive listening still (`lio-listening-still.png`, downsampled off `@MainActor`).
    case resting
    /// Closed-eye natural blink frame pre-extracted once off `@MainActor` from `lio-listening.mp4`.
    case blink
}

/// Cross-platform timing and geometry constants for discrete `.listening` micro-motion.
enum LioListeningMicroMotionMetrics {
    /// One-shot gentle nod duration on focus entry (70ms down + 70ms return = 140ms total).
    static let nodDuration: Duration = .milliseconds(140)
    static let nodHalfDuration: Duration = .milliseconds(70)
    static let nodHalfDurationSeconds: Double = 0.07
    static let nodOffsetY: CGFloat = 2.0

    /// Stillness threshold after focus entry or last keystroke before performing one discrete blink.
    static let idleBeforeBlinkDelay: Duration = .milliseconds(2500)
    /// Duration the pre-decoded blink frame remains visible before returning to `.resting`.
    static let blinkDuration: Duration = .milliseconds(130)

    /// Exact verified full-closed blink frame in `lio-listening.mp4` (frame 97 @ 30 fps ≈ 3.233s).
    static let blinkSourceFrameValue: Int64 = 97
    static let blinkSourceTimescale: Int32 = 30
    static var blinkSourceTime: CMTime {
        CMTime(value: blinkSourceFrameValue, timescale: blinkSourceTimescale)
    }

    static func nodAnimation(reduceMotion: Bool) -> Animation? {
        LioTheme.Motion.animation(.easeInOut(duration: nodHalfDurationSeconds), reduceMotion: reduceMotion)
    }
}

/// Discrete, non-looping micro-motion state machine for `.listening` (keyboard focus / typing).
/// - On entering `.listening` (with Reduce Motion off): performs a single 140ms gentle nod, then
///   waits until `2.5s` of typing stillness before firing a single discrete blink (`.resting -> .blink -> .resting`).
/// - Strictly zero `repeatForever`, zero `AVPlayer`, zero per-keystroke task churn: typing timestamps
///   are sampled lazily on wake via `lastKeystrokeAt()` so keystrokes emit zero Observation invalidations.
/// - Leaving `.listening` or enabling Reduce Motion immediately cancels pending work and resets to `.resting`.
@MainActor @Observable
final class LioListeningMicroMotionController {
    typealias ClockNow = @MainActor () -> ContinuousClock.Instant
    typealias SleepFn = @MainActor (Duration) async throws -> Void

    private(set) var activeFrame: LioListeningFrameSlot = .resting
    private(set) var isNodding: Bool = false
    private(set) var isActive: Bool = false
    private(set) var nodCount: Int = 0
    private(set) var blinkCount: Int = 0

    @ObservationIgnored private let now: ClockNow
    @ObservationIgnored private let sleep: SleepFn
    @ObservationIgnored private var sequenceTask: Task<Void, Never>?
    @ObservationIgnored private var activationGeneration: UInt64 = 0

    init(
        now: @escaping ClockNow = { ContinuousClock.now },
        sleep: @escaping SleepFn = { try await Task.sleep(for: $0) }
    ) {
        self.now = now
        self.sleep = sleep
    }

    /// Updates active `.listening` state. Only acts on state edges or Reduce Motion toggling on.
    func updateListening(
        active: Bool,
        reduceMotion: Bool,
        lastKeystrokeAt: @escaping @MainActor () -> ContinuousClock.Instant? = { nil }
    ) {
        if !active {
            guard isActive || sequenceTask != nil || isNodding || activeFrame != .resting else { return }
            reset()
            return
        }
        if reduceMotion {
            cancelSequence()
            isActive = true
            isNodding = false
            activeFrame = .resting
            return
        }
        guard !isActive else { return }
        cancelSequence()
        isActive = true
        activeFrame = .resting
        isNodding = false
        activationGeneration &+= 1
        let generation = activationGeneration
        let enteredAt = now()

        sequenceTask = Task { @MainActor [weak self] in
            guard let self else { return }
            await self.runDiscreteSequence(
                generation: generation,
                enteredAt: enteredAt,
                lastKeystrokeAt: lastKeystrokeAt
            )
        }
    }

    func reset() {
        cancelSequence()
        isActive = false
        isNodding = false
        activeFrame = .resting
    }

    private func cancelSequence() {
        activationGeneration &+= 1
        sequenceTask?.cancel()
        sequenceTask = nil
    }

    private func runDiscreteSequence(
        generation: UInt64,
        enteredAt: ContinuousClock.Instant,
        lastKeystrokeAt: @escaping @MainActor () -> ContinuousClock.Instant?
    ) async {
        defer {
            if activationGeneration == generation {
                sequenceTask = nil
            }
        }
        // 1. One-shot 140ms gentle nod (70ms downward dip + 70ms return).
        guard isStillValid(generation) else { return }
        isNodding = true
        nodCount += 1
        do {
            try await sleep(LioListeningMicroMotionMetrics.nodHalfDuration)
        } catch {
            if isStillValid(generation) { isNodding = false }
            return
        }
        guard isStillValid(generation) else { return }
        isNodding = false
        do {
            try await sleep(LioListeningMicroMotionMetrics.nodHalfDuration)
        } catch {
            return
        }

        // 2. Wait until 2.5s of genuine stillness has elapsed since focus entry & last keystroke.
        // Checking lazily on wake avoids cancelling/re-spawning Tasks on every keystroke.
        while isStillValid(generation) {
            let reference = latest(enteredAt, lastKeystrokeAt())
            let elapsed = now() - reference
            if elapsed >= LioListeningMicroMotionMetrics.idleBeforeBlinkDelay {
                break
            }
            let remaining = LioListeningMicroMotionMetrics.idleBeforeBlinkDelay - elapsed
            do {
                try await sleep(remaining)
            } catch {
                return
            }
        }

        // 3. Single discrete blink (Frame 1 for 130ms, then back to Frame 0 and terminate).
        guard isStillValid(generation) else { return }
        activeFrame = .blink
        blinkCount += 1
        do {
            try await sleep(LioListeningMicroMotionMetrics.blinkDuration)
        } catch {
            if isStillValid(generation) { activeFrame = .resting }
            return
        }
        guard isStillValid(generation) else { return }
        activeFrame = .resting
    }

    private func isStillValid(_ generation: UInt64) -> Bool {
        !Task.isCancelled && isActive && activationGeneration == generation
    }

    private func latest(
        _ first: ContinuousClock.Instant,
        _ second: ContinuousClock.Instant?
    ) -> ContinuousClock.Instant {
        guard let second else { return first }
        return second > first ? second : first
    }
}

/// Cross-platform background pre-decoder for the 2 static `.listening` `CGImage` frames
/// (resting PNG + single blink frame extracted once from `lio-listening.mp4`, zero `AVPlayer`).
enum LioListeningStaticFrameDecoder {
    struct DecodedPair: @unchecked Sendable {
        let resting: CGImage
        let blink: CGImage
    }

    /// Loads & downsamples a single still PNG off the main thread using ImageIO + `LioPortraitDownsampler`.
    static func decodeStill(url: URL, targetPixelSide: Int) -> CGImage? {
        guard let source = CGImageSourceCreateWithURL(url as CFURL, nil),
              let raw = CGImageSourceCreateImageAtIndex(source, 0, nil) else {
            return nil
        }
        return LioPortraitDownsampler.downsample(raw, targetPixelSide: targetPixelSide)
    }

    /// Extracts the single static blink frame from `lio-listening.mp4` via `AVAssetImageGenerator`
    /// (zero `AVPlayer` instance, zero continuous decoder pipeline) and downsamples to `targetPixelSide`.
    static func decodeBlinkFrame(videoURL: URL, targetPixelSide: Int) async -> CGImage? {
        let asset = AVURLAsset(url: videoURL)
        let generator = AVAssetImageGenerator(asset: asset)
        generator.appliesPreferredTrackTransform = true
        generator.requestedTimeToleranceBefore = .zero
        generator.requestedTimeToleranceAfter = .zero
        guard let (image, _) = try? await generator.image(at: LioListeningMicroMotionMetrics.blinkSourceTime) else {
            return nil
        }
        return LioPortraitDownsampler.downsample(image, targetPixelSide: targetPixelSide)
    }

    /// Pre-decodes both static `.listening` frames off `@MainActor`.
    static func decodeListeningPair(
        stillURL: URL,
        videoURL: URL?,
        targetPixelSide: Int
    ) async -> DecodedPair? {
        guard let resting = decodeStill(url: stillURL, targetPixelSide: targetPixelSide) else {
            return nil
        }
        let blink: CGImage
        if let videoURL, let extracted = await decodeBlinkFrame(videoURL: videoURL, targetPixelSide: targetPixelSide) {
            blink = extracted
        } else {
            blink = resting
        }
        return DecodedPair(resting: resting, blink: blink)
    }
}

#if os(iOS)
/// Bounded main-actor memory cache of the 2 pre-decoded `.listening` `UIImage` frames.
/// Hydrated off `@MainActor` by `prewarm(pointSize:displayScale:)` so keyboard focus never
/// triggers synchronous PNG decoding or H.264 `AVPlayer` startup.
@MainActor
enum LioListeningStaticFrameCache {
    private struct Key: Hashable {
        let pixelSide: Int
        let scaleTenths: Int
    }

    struct ImagePair {
        let resting: UIImage
        let blink: UIImage

        func image(for slot: LioListeningFrameSlot) -> UIImage {
            switch slot {
            case .resting: resting
            case .blink: blink
            }
        }
    }

    private static var pairs: [Key: ImagePair] = [:]
    private static var inFlight: Set<Key> = []

    static func cachedPair(pointSize: CGFloat, displayScale: CGFloat) -> ImagePair? {
        let key = cacheKey(pointSize: pointSize, displayScale: displayScale)
        return pairs[key]
    }

    @discardableResult
    static func prewarm(pointSize: CGFloat, displayScale: CGFloat) async -> Bool {
        let scale = max(displayScale, 1)
        let pixelSide = LioPortraitDownsampler.targetPixelSide(pointSize: pointSize, displayScale: scale)
        let key = Key(pixelSide: pixelSide, scaleTenths: Int((scale * 10).rounded()))
        if pairs[key] != nil || inFlight.contains(key) {
            return pairs[key] != nil
        }
        guard let stillURL = LioMotionPortraitState.listening.stillURL else { return false }
        let videoURL = LioMotionPortraitState.listening.videoURL
        inFlight.insert(key)
        defer { inFlight.remove(key) }

        let decoded = await Task.detached(priority: .utility) {
            await LioListeningStaticFrameDecoder.decodeListeningPair(
                stillURL: stillURL,
                videoURL: videoURL,
                targetPixelSide: pixelSide
            )
        }.value

        guard let decoded else { return false }
        let pair = ImagePair(
            resting: UIImage(cgImage: decoded.resting, scale: scale, orientation: .up),
            blink: UIImage(cgImage: decoded.blink, scale: scale, orientation: .up)
        )
        if pairs.count >= 8 {
            pairs.removeAll(keepingCapacity: true)
        }
        pairs[key] = pair
        return true
    }

    private static func cacheKey(pointSize: CGFloat, displayScale: CGFloat) -> Key {
        let scale = max(displayScale, 1)
        let pixelSide = LioPortraitDownsampler.targetPixelSide(pointSize: pointSize, displayScale: scale)
        return Key(pixelSide: pixelSide, scaleTenths: Int((scale * 10).rounded()))
    }
}
#endif
