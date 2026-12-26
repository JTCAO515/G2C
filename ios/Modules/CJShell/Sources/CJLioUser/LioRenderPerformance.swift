import CoreGraphics
import Foundation
import Observation
import SwiftUI

/// Coordinates playback pausing for the single root `LioAskLioBackground` and motion portrait typing state.
/// Kept cross-platform so pause/resume state machines are directly verified under both macOS `swift test`
/// and iOS Simulator tests.
@MainActor @Observable
final class LioBackgroundPlaybackController {
    /// Target cadence for the root aurora drift: 12–15 fps keeps the 9 s / 11 s motion smooth while
    /// avoiding 30 fps full-screen Liquid Glass backdrop re-blurring and thermal throttling.
    nonisolated static let minPreferredFPS: Float = 12
    nonisolated static let maxPreferredFPS: Float = 15
    nonisolated static let preferredFPS: Float = 15
    nonisolated static let frameInterval: TimeInterval = 1.0 / 15.0

    private(set) var isTyping = false
    private(set) var occlusionTokens: Set<UUID> = []

    /// Latest aurora clock value rendered by the single root canvas (`nil` when resting at midpoint).
    /// Intentionally `@ObservationIgnored` so 15 fps updates never trigger SwiftUI body invalidations;
    /// pushed pages and modal sheets read it once to seed their 0 fps static backdrop without a pose seam.
    @ObservationIgnored var latestClockSnapshot: TimeInterval?

    var isOccluded: Bool { !occlusionTokens.isEmpty }

    func setTyping(_ typing: Bool) {
        guard isTyping != typing else { return }
        isTyping = typing
    }

    func beginOcclusion(_ token: UUID) {
        occlusionTokens.insert(token)
    }

    func endOcclusion(_ token: UUID) {
        occlusionTokens.remove(token)
    }

    /// True when the aurora must rest at its neutral midpoint pose (Reduce Motion or `.background`).
    static func shouldRestAtMidpoint(reduceMotion: Bool, scenePhase: ScenePhase) -> Bool {
        reduceMotion || scenePhase == .background
    }

    /// True whenever the root aurora should stop ticking frames (resting or temporarily frozen while
    /// typing or occluded by a pushed navigation page / modal presentation).
    static func shouldPause(
        reduceMotion: Bool,
        scenePhase: ScenePhase,
        isTyping: Bool = false,
        isOccluded: Bool = false
    ) -> Bool {
        shouldRestAtMidpoint(reduceMotion: reduceMotion, scenePhase: scenePhase)
            || isTyping
            || isOccluded
    }

    func isPaused(reduceMotion: Bool, scenePhase: ScenePhase) -> Bool {
        Self.shouldPause(
            reduceMotion: reduceMotion,
            scenePhase: scenePhase,
            isTyping: isTyping,
            isOccluded: isOccluded
        )
    }
}

/// Coalesced async occlusion lease for `LioBackgroundPlaybackController`.
/// Never mutates `@Observable` `occlusionTokens` synchronously during SwiftUI `updateUIView` or UIKit
/// `layoutSubviews`; instead coalesces the target state onto the next `@MainActor` turn and releases
/// its token in `deinit` if the owning view is torn down without `willMove(toWindow: nil)`.
final class LioBackgroundOcclusionLease: @unchecked Sendable {
    let token: UUID
    private let lock = NSLock()
    private weak var targetController: LioBackgroundPlaybackController?
    private weak var activeController: LioBackgroundPlaybackController?
    private var desiredOccluding = false
    private var flushScheduled = false

    init(token: UUID = UUID()) {
        self.token = token
    }

    @MainActor
    func set(playback: LioBackgroundPlaybackController?, occluding: Bool) {
        let needsSchedule: Bool
        lock.lock()
        let desiredActive: LioBackgroundPlaybackController? = occluding ? playback : nil
        if !flushScheduled && targetController === playback && desiredOccluding == occluding && activeController === desiredActive {
            lock.unlock()
            return
        }
        targetController = playback
        desiredOccluding = occluding
        if !flushScheduled {
            flushScheduled = true
            needsSchedule = true
        } else {
            needsSchedule = false
        }
        lock.unlock()

        guard needsSchedule else { return }
        Task { @MainActor [weak self] in
            self?.flush()
        }
    }

    @MainActor
    private func flush() {
        lock.lock()
        flushScheduled = false
        let nextActive: LioBackgroundPlaybackController? = desiredOccluding ? targetController : nil
        let previous = activeController
        activeController = nextActive
        lock.unlock()

        if let previous, previous !== nextActive {
            previous.endOcclusion(token)
        }
        if let nextActive, nextActive !== previous {
            nextActive.beginOcclusion(token)
        }
    }

    deinit {
        lock.lock()
        let previous = activeController
        let pendingTarget = targetController
        activeController = nil
        targetController = nil
        desiredOccluding = false
        lock.unlock()

        guard previous != nil || pendingTarget != nil else { return }
        let token = self.token
        Task { @MainActor in
            previous?.endOcclusion(token)
            if let pendingTarget, pendingTarget !== previous {
                pendingTarget.endOcclusion(token)
            }
        }
    }
}

extension EnvironmentValues {
    @Entry var lioBackgroundPlayback: LioBackgroundPlaybackController? = nil
}

/// Cross-platform CoreGraphics downsampler for `LioPortrait`, preventing 1024×1024 avatar uploads
/// on 22pt/28pt tab bar and chat bubble portraits.
enum LioPortraitDownsampler {
    static func targetPixelSide(pointSize: CGFloat, displayScale: CGFloat) -> Int {
        let clampedPoints = max(pointSize, 1)
        let clampedScale = max(displayScale, 1)
        return max(1, Int(ceil(clampedPoints * clampedScale)))
    }

    static func downsample(_ source: CGImage, targetPixelSide: Int) -> CGImage? {
        guard targetPixelSide > 0 else { return nil }
        if source.width <= targetPixelSide && source.height <= targetPixelSide {
            return source
        }
        let colorSpace: CGColorSpace = {
            if let sourceSpace = source.colorSpace, sourceSpace.model == .rgb {
                return sourceSpace
            }
            return CGColorSpace(name: CGColorSpace.sRGB) ?? CGColorSpaceCreateDeviceRGB()
        }()
        guard let context = CGContext(
            data: nil,
            width: targetPixelSide,
            height: targetPixelSide,
            bitsPerComponent: 8,
            bytesPerRow: 0,
            space: colorSpace,
            bitmapInfo: CGImageAlphaInfo.premultipliedLast.rawValue
        ) else {
            return nil
        }
        context.interpolationQuality = .high
        let target = CGFloat(targetPixelSide)
        let sourceWidth = CGFloat(source.width)
        let sourceHeight = CGFloat(source.height)
        let scale = max(target / sourceWidth, target / sourceHeight)
        let drawWidth = sourceWidth * scale
        let drawHeight = sourceHeight * scale
        let drawRect = CGRect(
            x: (target - drawWidth) / 2,
            y: (target - drawHeight) / 2,
            width: drawWidth,
            height: drawHeight
        )
        context.draw(source, in: drawRect)
        return context.makeImage()
    }
}

/// Bounded per-pixel-size cache of downsampled portrait `CGImage` thumbnails.
@MainActor
final class LioPortraitCGImageCache {
    private let maxEntries: Int
    private let sourceProvider: @MainActor () -> CGImage?
    private var cache: [Int: CGImage] = [:]
    private(set) var sourceLoadCount = 0
    private(set) var downsampleCount = 0

    init(maxEntries: Int = 16, sourceProvider: @escaping @MainActor () -> CGImage?) {
        self.maxEntries = max(1, maxEntries)
        self.sourceProvider = sourceProvider
    }

    var cachedPixelSides: Set<Int> { Set(cache.keys) }

    func image(pointSize: CGFloat, displayScale: CGFloat) -> CGImage? {
        let pixelSide = LioPortraitDownsampler.targetPixelSide(pointSize: pointSize, displayScale: displayScale)
        if let hit = cache[pixelSide] {
            return hit
        }
        sourceLoadCount += 1
        guard let source = sourceProvider(),
              let downsampled = LioPortraitDownsampler.downsample(source, targetPixelSide: pixelSide) else {
            return nil
        }
        downsampleCount += 1
        if cache.count >= maxEntries {
            cache.removeAll(keepingCapacity: true)
        }
        cache[pixelSide] = downsampled
        return downsampled
    }

    func removeAll() {
        cache.removeAll(keepingCapacity: false)
    }
}
