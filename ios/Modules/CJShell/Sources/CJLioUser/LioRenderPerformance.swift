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
    private(set) var isScrolling = false
    private(set) var occlusionTokens: Set<UUID> = []

    var isOccluded: Bool { !occlusionTokens.isEmpty }

    func setTyping(_ typing: Bool) {
        guard isTyping != typing else { return }
        isTyping = typing
    }

    func setScrolling(_ scrolling: Bool) {
        guard isScrolling != scrolling else { return }
        isScrolling = scrolling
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
    /// typing, scrolling, or occluded by a pushed navigation page / modal presentation).
    static func shouldPause(
        reduceMotion: Bool,
        scenePhase: ScenePhase,
        isTyping: Bool = false,
        isScrolling: Bool = false,
        isOccluded: Bool = false
    ) -> Bool {
        shouldRestAtMidpoint(reduceMotion: reduceMotion, scenePhase: scenePhase)
            || isTyping
            || isScrolling
            || isOccluded
    }

    func isPaused(reduceMotion: Bool, scenePhase: ScenePhase) -> Bool {
        Self.shouldPause(
            reduceMotion: reduceMotion,
            scenePhase: scenePhase,
            isTyping: isTyping,
            isScrolling: isScrolling,
            isOccluded: isOccluded
        )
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
        guard let context = CGContext(
            data: nil,
            width: targetPixelSide,
            height: targetPixelSide,
            bitsPerComponent: 8,
            bytesPerRow: 0,
            space: CGColorSpaceCreateDeviceRGB(),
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
