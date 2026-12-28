import Foundation
import os

/// Process-wide single parse of the 242 KB `LioPlaces.v1.json` resource shared across `LioPlaceCatalog.current`,
/// `LioPlaceRepository.bundled`, `LioPlaceLookups.standard`, and `LioStayCandidatePreview`.
///
/// Replaces four separate full-file parses (1× `JSONSerialization` + 3× `JSONDecoder`) with exactly one
/// single-pass `JSONDecoder` decode that can be prewarmed off the main thread at launch.
enum LioBundledPlaces {
    private static let parseCountLock = OSAllocatedUnfairLock(initialState: 0)

    /// Number of times `LioPlaces.v1.json` has been read and decoded in this process (at most 1).
    static var parseCount: Int {
        parseCountLock.withLock { $0 }
    }

    static let entries: [LioPlaceCatalog.Entry] = {
        parseCountLock.withLock { $0 += 1 }
        guard let data = LioPlaceRepository.resource(LioPlaceRepository.libraryResource) else { return [] }
        return LioPlaceCatalog.decodeEntries(in: data, isDevelopment: false)
    }()

    static let places: [LioPlace] = entries.map(\.place)

    /// Forces the one-time parse (intended to be called from a background utility task).
    static func prewarm() {
        _ = entries
    }
}

/// Runs one-time off-main-thread prewarming of static bundled datasets and thumbnail indices at app startup,
/// independent of the Build 103 remote beta gate (`LioBetaContent.eligible`).
public enum LioContentPrewarmer {
    private static let startedLock = OSAllocatedUnfairLock(initialState: false)

    /// Schedules a single `.utility`-priority background task per process to prewarm static bundled resources.
    public static func startBackgroundPrewarm() {
        let shouldStart = startedLock.withLock { started -> Bool in
            if started { return false }
            started = true
            return true
        }
        guard shouldStart else { return }
        Task.detached(priority: .utility) {
            prewarmSynchronously()
        }
    }

    /// Synchronously warms every static bundled cache (safe to call from any thread; each cache is `static let`).
    static func prewarmSynchronously() {
        LioBundledPlaces.prewarm()
        _ = LioPlaceCatalog.current
        _ = LioPicksCatalog.current
        LioPlaceThumbnailResolver.prewarm()
        _ = LioPlaceThumbAssetRegistry.bundled
        _ = LioMetroCity.allCases
        _ = try? LioArrivalRules.bundled()
        _ = LioTripBusinessGuide.bundled()
        _ = LioHubPack.bundled()
    }
}
