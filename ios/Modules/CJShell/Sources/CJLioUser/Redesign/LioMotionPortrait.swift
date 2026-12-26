import Foundation
import Observation

/// Real conversation states that drive the Lio motion portrait (#3444).
enum LioMotionPortraitState: String, CaseIterable, Sendable, Equatable {
    case idle
    case thinking
    case searching
    case speaking

    var videoResourceName: String { "lio-\(rawValue)" }
    var videoExtension: String { "mp4" }
    var stillResourceName: String { "lio-\(rawValue)-still" }
    var stillExtension: String { "png" }

    var videoURL: URL? {
        Bundle.module.url(forResource: videoResourceName, withExtension: videoExtension, subdirectory: "LioMotion")
    }

    var stillURL: URL? {
        Bundle.module.url(forResource: stillResourceName, withExtension: stillExtension, subdirectory: "LioMotion")
    }

    /// Maps the current conversation state strictly from real server-timeline events.
    /// Never invents or advances states via a timer.
    static func resolveState(
        pendingID: Data?,
        turns: [LioTurn],
        pausedIDs: Set<Data> = [],
        timelineFailure: LioRequestProblem? = nil,
        timelineUnavailable: Bool = false,
        sessionSuspended: Bool = false
    ) -> LioMotionPortraitState {
        guard !sessionSuspended,
              timelineFailure == nil,
              !timelineUnavailable,
              let pendingID,
              !pausedIDs.contains(pendingID),
              let turn = turns.first(where: { $0.id == pendingID }),
              turn.fromTimeline,
              turn.readFailure == nil else {
            return .idle
        }
        switch turn.status {
        case .thinking:
            return .thinking
        case .working(.places), .working(.weather), .working(.directions), .working(.travelInformation):
            return .searching
        case .working(.queued):
            return .idle
        case .answering:
            return turn.answer.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty ? .idle : .speaking
        case .finished, .failed:
            return .idle
        }
    }

    /// Idle stays on the crisp static still frame; only active conversation phases animate video.
    var playsVideo: Bool {
        self != .idle
    }

    /// Determines whether an existing muted video player may stay alive (warm/paused) rather than being released.
    static func mayRetainPlayer(
        enabled: Bool,
        reduceMotion: Bool,
        isSceneActive: Bool,
        settingsOpen: Bool,
        sessionSuspended: Bool
    ) -> Bool {
        enabled && !reduceMotion && isSceneActive && !settingsOpen && !sessionSuspended
    }

    /// Determines whether the single muted video player should actively play right now.
    /// Switching tabs, leaving the screen, idling, or typing pause on the static still frame without
    /// destroying and recreating the `AVPlayer`.
    static func shouldPlayVideo(
        state: LioMotionPortraitState = .thinking,
        enabled: Bool,
        reduceMotion: Bool,
        isSceneActive: Bool,
        settingsOpen: Bool,
        sessionSuspended: Bool,
        isChatTabVisible: Bool = true,
        isOnScreen: Bool = true,
        isTyping: Bool = false
    ) -> Bool {
        mayRetainPlayer(
            enabled: enabled,
            reduceMotion: reduceMotion,
            isSceneActive: isSceneActive,
            settingsOpen: settingsOpen,
            sessionSuspended: sessionSuspended
        ) && state.playsVideo && isChatTabVisible && isOnScreen && !isTyping
    }
}

/// Minimal abstraction over a single muted looping video player so lifecycle rules are testable on macOS.
@MainActor
protocol LioMotionVideoPlayer: AnyObject {
    var isMuted: Bool { get set }
    var currentState: LioMotionPortraitState? { get }
    var isPlaying: Bool { get }
    func load(state: LioMotionPortraitState, url: URL)
    func play()
    func pause()
    func stopAndRelease()
}

/// Owns at most one muted video player for the Lio chat portrait.
/// Pauses without destroying the player on tab switches, idle, or typing; hard-releases when
/// the flag is off, Reduce Motion is on, the app leaves `.active`, Settings is open, or the session is suspended.
@MainActor @Observable
final class LioMotionPortraitController {
    private(set) var displayedState: LioMotionPortraitState = .idle
    private(set) var isUsingVideo = false
    private(set) var player: (any LioMotionVideoPlayer)?
    private(set) var createdPlayerCount = 0
    private(set) var releasedPlayerCount = 0

    @ObservationIgnored private let makePlayer: @MainActor () -> any LioMotionVideoPlayer
    @ObservationIgnored private let resolveVideoURL: @Sendable (LioMotionPortraitState) -> URL?

    init(
        makePlayer: @escaping @MainActor () -> any LioMotionVideoPlayer = LioMotionPortraitController.defaultMakePlayer,
        resolveVideoURL: @escaping @Sendable (LioMotionPortraitState) -> URL? = { $0.videoURL }
    ) {
        self.makePlayer = makePlayer
        self.resolveVideoURL = resolveVideoURL
    }

    static func defaultMakePlayer() -> any LioMotionVideoPlayer {
        #if os(iOS)
        LioAVMotionVideoPlayer()
        #else
        LioNoopMotionVideoPlayer()
        #endif
    }

    func update(
        state: LioMotionPortraitState,
        enabled: Bool,
        reduceMotion: Bool,
        isSceneActive: Bool,
        settingsOpen: Bool,
        sessionSuspended: Bool,
        isChatTabVisible: Bool = true,
        isOnScreen: Bool = true,
        isTyping: Bool = false
    ) {
        displayedState = state
        let mayRetain = LioMotionPortraitState.mayRetainPlayer(
            enabled: enabled,
            reduceMotion: reduceMotion,
            isSceneActive: isSceneActive,
            settingsOpen: settingsOpen,
            sessionSuspended: sessionSuspended
        )
        guard mayRetain else {
            release()
            return
        }
        let canPlay = LioMotionPortraitState.shouldPlayVideo(
            state: state,
            enabled: enabled,
            reduceMotion: reduceMotion,
            isSceneActive: isSceneActive,
            settingsOpen: settingsOpen,
            sessionSuspended: sessionSuspended,
            isChatTabVisible: isChatTabVisible,
            isOnScreen: isOnScreen,
            isTyping: isTyping
        )
        guard canPlay, let url = resolveVideoURL(state) else {
            pause()
            return
        }
        let activePlayer: any LioMotionVideoPlayer
        if let existing = player {
            activePlayer = existing
        } else {
            let created = makePlayer()
            created.isMuted = true
            player = created
            createdPlayerCount += 1
            activePlayer = created
        }
        activePlayer.isMuted = true
        if activePlayer.currentState != state {
            activePlayer.load(state: state, url: url)
        }
        if !activePlayer.isPlaying {
            activePlayer.play()
        }
        isUsingVideo = true
    }

    /// Pauses playback and shows the static still frame while keeping the `AVPlayer` warm across tab switches.
    func pause() {
        player?.pause()
        isUsingVideo = false
    }

    func release() {
        guard let existing = player else {
            isUsingVideo = false
            return
        }
        existing.stopAndRelease()
        player = nil
        isUsingVideo = false
        releasedPlayerCount += 1
    }
}

#if !os(iOS)
@MainActor
private final class LioNoopMotionVideoPlayer: LioMotionVideoPlayer {
    var isMuted = true
    private(set) var currentState: LioMotionPortraitState?
    private(set) var isPlaying = false

    func load(state: LioMotionPortraitState, url: URL) {
        currentState = state
    }

    func play() {
        isPlaying = currentState != nil
    }

    func pause() {
        isPlaying = false
    }

    func stopAndRelease() {
        isPlaying = false
        currentState = nil
    }
}
#endif

#if os(iOS)
import AVFoundation
import SwiftUI
import UIKit

/// Single muted AVPlayer wrapper for video-only (trackless-audio) H.264 clips.
/// Never touches the system audio session on the main thread, so it causes zero `mediaserverd` IPC stalls
/// and never interrupts the traveler's background music or podcasts.
@MainActor
final class LioAVMotionVideoPlayer: LioMotionVideoPlayer {
    private(set) var player: AVPlayer?
    private(set) var currentState: LioMotionPortraitState?
    private(set) var isPlaying = false
    var isMuted = true {
        didSet { player?.isMuted = isMuted }
    }

    private var endObserver = EndObserverBox()

    func load(state: LioMotionPortraitState, url: URL) {
        endObserver.clear()
        let item = AVPlayerItem(url: url)
        let activePlayer: AVPlayer
        if let existing = player {
            activePlayer = existing
            activePlayer.replaceCurrentItem(with: item)
        } else {
            let created = AVPlayer(playerItem: item)
            created.isMuted = true
            created.volume = 0
            created.allowsExternalPlayback = false
            created.preventsDisplaySleepDuringVideoPlayback = false
            created.audiovisualBackgroundPlaybackPolicy = .pauses
            created.automaticallyWaitsToMinimizeStalling = false
            created.actionAtItemEnd = .none
            player = created
            activePlayer = created
        }
        activePlayer.isMuted = true
        currentState = state
        endObserver.store(NotificationCenter.default.addObserver(
            forName: AVPlayerItem.didPlayToEndTimeNotification,
            object: item,
            queue: .main
        ) { [weak self] _ in
            MainActor.assumeIsolated {
                self?.replayFromStart()
            }
        })
    }

    func play() {
        guard let player, currentState != nil else { return }
        player.isMuted = true
        player.play()
        isPlaying = true
    }

    func pause() {
        guard isPlaying else { return }
        player?.pause()
        isPlaying = false
    }

    func stopAndRelease() {
        endObserver.clear()
        player?.pause()
        player?.replaceCurrentItem(with: nil)
        player = nil
        currentState = nil
        isPlaying = false
    }

    private func replayFromStart() {
        guard isPlaying, let player else { return }
        player.seek(to: .zero)
        player.play()
    }
}

private final class EndObserverBox {
    private var observer: NSObjectProtocol?

    func store(_ token: NSObjectProtocol) {
        clear()
        observer = token
    }

    func clear() {
        if let observer {
            NotificationCenter.default.removeObserver(observer)
            self.observer = nil
        }
    }

    deinit {
        if let observer {
            NotificationCenter.default.removeObserver(observer)
        }
    }
}

@MainActor
private enum LioMotionPortraitStillCache {
    private static var cache: [LioMotionPortraitState: UIImage] = [:]

    static func image(for state: LioMotionPortraitState) -> UIImage? {
        if let cached = cache[state] { return cached }
        guard let url = state.stillURL, let image = UIImage(contentsOfFile: url.path) else { return nil }
        cache[state] = image
        return image
    }
}

private struct LioMotionPlayerLayerRepresentable: UIViewRepresentable {
    let player: AVPlayer

    func makeUIView(context: Context) -> LioMotionPlayerLayerView {
        let view = LioMotionPlayerLayerView()
        view.playerLayer.player = player
        return view
    }

    func updateUIView(_ view: LioMotionPlayerLayerView, context: Context) {
        if view.playerLayer.player !== player {
            view.playerLayer.player = player
        }
    }

    static func dismantleUIView(_ view: LioMotionPlayerLayerView, coordinator: ()) {
        view.playerLayer.player = nil
    }
}

private final class LioMotionPlayerLayerView: UIView {
    override class var layerClass: AnyClass { AVPlayerLayer.self }

    var playerLayer: AVPlayerLayer {
        guard let layer = self.layer as? AVPlayerLayer else {
            preconditionFailure("Expected AVPlayerLayer backing layer")
        }
        return layer
    }

    override init(frame: CGRect) {
        super.init(frame: frame)
        isOpaque = false
        backgroundColor = .clear
        isUserInteractionEnabled = false
        isAccessibilityElement = false
        playerLayer.videoGravity = .resizeAspectFill
        playerLayer.backgroundColor = UIColor.clear.cgColor
    }

    @available(*, unavailable)
    required init?(coder: NSCoder) { nil }
}

/// Decorative motion portrait driven solely by real conversation state events.
/// Shows the matching still frame under Reduce Motion or while inactive/suspended,
/// and stays completely hidden from VoiceOver.
struct LioMotionPortraitView: View {
    let state: LioMotionPortraitState
    let size: CGFloat
    let controller: LioMotionPortraitController
    let isSceneActive: Bool
    let settingsOpen: Bool
    let sessionSuspended: Bool
    let isChatTabVisible: Bool
    let enabled: Bool
    var isTyping: Bool? = nil

    @Environment(\.accessibilityReduceMotion) private var reduceMotion
    @Environment(\.lioBackgroundPlayback) private var playback
    @State private var onScreen = false

    private var effectiveIsTyping: Bool {
        isTyping ?? (playback?.isTyping ?? false)
    }

    private struct SyncKey: Equatable {
        let state: LioMotionPortraitState
        let enabled: Bool
        let reduceMotion: Bool
        let isSceneActive: Bool
        let settingsOpen: Bool
        let sessionSuspended: Bool
        let isChatTabVisible: Bool
        let onScreen: Bool
        let isTyping: Bool
    }

    private var syncKey: SyncKey {
        SyncKey(
            state: state,
            enabled: enabled,
            reduceMotion: reduceMotion,
            isSceneActive: isSceneActive,
            settingsOpen: settingsOpen,
            sessionSuspended: sessionSuspended,
            isChatTabVisible: isChatTabVisible,
            onScreen: onScreen,
            isTyping: effectiveIsTyping
        )
    }

    var body: some View {
        ZStack {
            stillView
            if controller.isUsingVideo,
               let avPlayer = (controller.player as? LioAVMotionVideoPlayer)?.player {
                LioMotionPlayerLayerRepresentable(player: avPlayer)
                    .allowsHitTesting(false)
            }
        }
        .frame(width: size, height: size)
        .clipShape(Circle())
        .allowsHitTesting(false)
        .accessibilityHidden(true)
        .onAppear {
            onScreen = true
            sync()
        }
        .onDisappear {
            onScreen = false
            controller.pause()
        }
        .onChange(of: syncKey) { _, _ in
            sync()
        }
    }

    @ViewBuilder
    private var stillView: some View {
        if let image = LioMotionPortraitStillCache.image(for: state) {
            Image(uiImage: image)
                .resizable()
                .scaledToFill()
        } else {
            LioHeadImage(size: size)
        }
    }

    private func sync() {
        controller.update(
            state: state,
            enabled: enabled,
            reduceMotion: reduceMotion,
            isSceneActive: isSceneActive,
            settingsOpen: settingsOpen,
            sessionSuspended: sessionSuspended,
            isChatTabVisible: isChatTabVisible,
            isOnScreen: onScreen,
            isTyping: effectiveIsTyping
        )
    }
}
#endif
