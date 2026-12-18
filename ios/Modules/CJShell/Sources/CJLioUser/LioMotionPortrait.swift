import AVFoundation
import Foundation
import ImageIO
import Observation
import OSLog

/// #3444: the four Lio clips (`digital-assets/lio-motion/2026-12-08`) the Ask Lio portrait plays behind
/// `G2C_RD_MOTION_PORTRAIT_ENABLED`. Off by default; off keeps the still head exactly as before.
enum LioPortraitClip: String, CaseIterable, Sendable {
    case idle, thinking, searching, speaking

    /// The clip for what the conversation is really doing. Only the pending question can move the portrait, and only by
    /// what the service said about it: nothing here counts time.
    ///
    /// - `thinking`: the pending question is a row of the server's timeline and that row is still waiting.
    /// - `searching`: the same question reports a places, weather, directions or travel-information activity.
    /// - `speaking`: the same question is answering and some answer text has arrived.
    /// - `idle` otherwise: no pending question, older history, a question waiting its turn to be sent again, reads
    ///   paused until the person refreshes, a read that failed, a failure, or the answer finished.
    static func current(pending: Data?, turns: [LioTurn], paused: Set<Data>) -> Self {
        guard let pending, !paused.contains(pending),
              let turn = turns.last(where: { $0.id == pending }), turn.readFailure == nil else { return .idle }
        switch turn.status {
        case .thinking: return turn.fromTimeline ? .thinking : .idle
        case .working(.places), .working(.weather), .working(.directions), .working(.travelInformation): return .searching
        case .working(.queued), .finished, .failed: return .idle
        case .answering: return turn.answer.isEmpty ? .idle : .speaking
        }
    }

    static let folder = "LioMotionPortrait"

    /// Bundled files: `lio-<clip>.mp4` (2 s, 720 × 720, H.264, no audio) and its first frame `lio-<clip>-still.png`.
    static func bundled(_ clip: Self, _ kind: Kind) -> URL? {
        switch kind {
        case .movie: Bundle.module.url(forResource: "lio-\(clip.rawValue)", withExtension: "mp4", subdirectory: folder)
        case .still: Bundle.module.url(forResource: "lio-\(clip.rawValue)-still", withExtension: "png", subdirectory: folder)
        }
    }

    enum Kind: Sendable { case movie, still }
}

/// What the portrait should show now: a clip, and whether it may move.
struct LioPortraitCue: Equatable, Sendable {
    let clip: LioPortraitClip
    let animates: Bool

    /// `visible` is false while the Ask Lio page is not in front (another tab, Settings open, the App not active) or its
    /// session is suspended; the portrait then rests on the idle still and no player is kept. With Reduce Motion the
    /// matching still is shown and no player is made.
    static func resolve(pending: Data?, turns: [LioTurn], paused: Set<Data>, visible: Bool, reduceMotion: Bool) -> Self {
        guard visible else { return Self(clip: .idle, animates: false) }
        return Self(clip: LioPortraitClip.current(pending: pending, turns: turns, paused: paused), animates: !reduceMotion)
    }
}

/// The one player of the signed-in home (#3444). A clip change reuses the same muted queue player; a cue that may not
/// move, or `release()`, stops it and lets it go.
@MainActor @Observable
final class LioPortraitPlayback {
    private(set) var player: AVQueuePlayer?
    private(set) var clip = LioPortraitClip.idle
    /// The current clip's first frame, decoded small once per clip change (nil when the file is missing: the view then
    /// keeps the original head).
    private(set) var still: CGImage?
    /// How many players this object has made (tests: one per release cycle, never one per clip).
    @ObservationIgnored private(set) var playersMade = 0
    /// How many loops this object has started (tests: the same clip never starts a second one).
    @ObservationIgnored private(set) var loopsMade = 0
    @ObservationIgnored private var looper: AVPlayerLooper?
    @ObservationIgnored private var stillClip: LioPortraitClip?
    @ObservationIgnored private let resource: @MainActor (LioPortraitClip, LioPortraitClip.Kind) -> URL?
    private static let logger = Logger(subsystem: "space.go2china.lio", category: "motion-portrait")

    init(resource: @escaping @MainActor (LioPortraitClip, LioPortraitClip.Kind) -> URL? = LioPortraitClip.bundled) {
        self.resource = resource
    }

    func show(_ cue: LioPortraitCue) {
        loadStill(cue.clip)
        guard cue.animates else {
            clip = cue.clip
            release()
            return
        }
        // Same clip, already playing: nothing is rebuilt.
        if clip == cue.clip, player != nil { return }
        clip = cue.clip
        stopLoop()
        guard let url = resource(cue.clip, .movie) else {
            Self.logger.error("Lio motion portrait clip missing: \(cue.clip.rawValue, privacy: .public)")
            release()
            return
        }
        let queue: AVQueuePlayer
        if let player {
            queue = player
        } else {
            queue = AVQueuePlayer()
            queue.isMuted = true
            queue.allowsExternalPlayback = false
            #if os(iOS)
            // A looping portrait must not keep the screen awake.
            queue.preventsDisplaySleepDuringVideoPlayback = false
            #endif
            playersMade += 1
            player = queue
        }
        looper = AVPlayerLooper(player: queue, templateItem: AVPlayerItem(url: url))
        loopsMade += 1
        queue.play()
    }

    /// Stops the loop, empties the queue and lets the player go (background, Settings, a suspended session, the view
    /// leaving).
    func release() {
        stopLoop()
        player = nil
    }

    private func stopLoop() {
        player?.pause()
        looper?.disableLooping()
        looper = nil
        player?.removeAllItems()
    }

    private func loadStill(_ next: LioPortraitClip) {
        guard stillClip != next else { return }
        stillClip = next
        guard let url = resource(next, .still), let source = CGImageSourceCreateWithURL(url as CFURL, nil),
              let image = CGImageSourceCreateThumbnailAtIndex(source, 0, [
                  kCGImageSourceCreateThumbnailFromImageAlways: true,
                  kCGImageSourceThumbnailMaxPixelSize: 240,
              ] as CFDictionary) else {
            Self.logger.error("Lio motion portrait still missing: \(next.rawValue, privacy: .public)")
            still = nil
            return
        }
        still = image
    }
}

#if os(iOS)
import SwiftUI
import UIKit

extension LioGlassMetrics {
    /// The moving portrait is a little larger than the still head (64): the clips show Lio's whole body on a grey ground.
    static let motionPortrait: CGFloat = 76
}

/// The Ask Lio header portrait with the flag on. Hidden from VoiceOver: none of its changes are announced.
struct LioMotionPortrait: View {
    let playback: LioPortraitPlayback

    var body: some View {
        ZStack {
            if let still = playback.still {
                Image(decorative: still, scale: 1).resizable().scaledToFill()
            } else {
                LioHeadImage(size: LioGlassMetrics.motionPortrait)
            }
            if let player = playback.player {
                LioPortraitVideoLayer(player: player)
            }
        }
        .frame(width: LioGlassMetrics.motionPortrait, height: LioGlassMetrics.motionPortrait)
        .clipShape(RoundedRectangle(cornerRadius: LioTheme.Radius.card, style: .continuous))
        .allowsHitTesting(false)
        .accessibilityHidden(true)
    }
}

/// Drives `playback` from the conversation while the portrait is on screen; leaving the screen lets the player go.
struct LioMotionPortraitDriver: ViewModifier {
    let playback: LioPortraitPlayback
    let cue: LioPortraitCue

    func body(content: Content) -> some View {
        content
            .onAppear { playback.show(cue) }
            .onChange(of: cue) { _, next in playback.show(next) }
            .onDisappear { playback.release() }
    }
}

private struct LioPortraitVideoLayer: UIViewRepresentable {
    let player: AVPlayer

    final class Surface: UIView {
        override class var layerClass: AnyClass { AVPlayerLayer.self }
        var video: AVPlayerLayer { layer as! AVPlayerLayer }
    }

    func makeUIView(context: Context) -> Surface {
        let view = Surface()
        view.video.videoGravity = .resizeAspectFill
        view.isAccessibilityElement = false
        view.accessibilityElementsHidden = true
        return view
    }

    func updateUIView(_ view: Surface, context: Context) {
        if view.video.player !== player { view.video.player = player }
    }

    static func dismantleUIView(_ view: Surface, coordinator: ()) { view.video.player = nil }
}
#endif
