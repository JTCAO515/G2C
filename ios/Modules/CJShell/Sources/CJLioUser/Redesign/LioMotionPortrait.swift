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

    /// Determines whether the single muted video player may exist and play.
    static func shouldPlayVideo(
        enabled: Bool,
        reduceMotion: Bool,
        isSceneActive: Bool,
        settingsOpen: Bool,
        sessionSuspended: Bool,
        isChatTabVisible: Bool = true,
        isOnScreen: Bool = true
    ) -> Bool {
        enabled && !reduceMotion && isSceneActive && !settingsOpen && !sessionSuspended && isChatTabVisible && isOnScreen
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
    func stopAndRelease()
}

/// Owns at most one muted video player for the Lio chat portrait.
/// Releases the player whenever the flag is off, Reduce Motion is on, the app leaves `.active`,
/// Settings is open, the session is suspended, or the portrait leaves the screen.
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
        isOnScreen: Bool = true
    ) {
        displayedState = state
        let canPlay = LioMotionPortraitState.shouldPlayVideo(
            enabled: enabled,
            reduceMotion: reduceMotion,
            isSceneActive: isSceneActive,
            settingsOpen: settingsOpen,
            sessionSuspended: sessionSuspended,
            isChatTabVisible: isChatTabVisible,
            isOnScreen: isOnScreen
        )
        guard canPlay, let url = resolveVideoURL(state) else {
            release()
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

/// Single muted AVPlayer wrapper. Never interrupts other apps' audio: leaves non-`.soloAmbient` categories untouched,
/// only temporarily switches `.soloAmbient` to `.ambient` without calling `setActive`, and restores it on release.
@MainActor
final class LioAVMotionVideoPlayer: LioMotionVideoPlayer {
    private(set) var player: AVPlayer?
    private(set) var currentState: LioMotionPortraitState?
    private(set) var isPlaying = false
    var isMuted = true {
        didSet { player?.isMuted = isMuted }
    }

    private var endObserver = EndObserverBox()
    private var restoreCategory: AVAudioSession.Category?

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
        configureAmbientAudioIfNeeded()
        player.isMuted = true
        player.play()
        isPlaying = true
    }

    func stopAndRelease() {
        endObserver.clear()
        player?.pause()
        player?.replaceCurrentItem(with: nil)
        player = nil
        currentState = nil
        isPlaying = false
        restoreAudioIfNeeded()
    }

    private func replayFromStart() {
        guard isPlaying, let player else { return }
        player.seek(to: .zero)
        player.play()
    }

    private func configureAmbientAudioIfNeeded() {
        let session = AVAudioSession.sharedInstance()
        if session.category == .soloAmbient, (try? session.setCategory(.ambient)) != nil {
            restoreCategory = .soloAmbient
        }
    }

    private func restoreAudioIfNeeded() {
        guard let restoreCategory else { return }
        if AVAudioSession.sharedInstance().category == .ambient {
            try? AVAudioSession.sharedInstance().setCategory(restoreCategory)
        }
        self.restoreCategory = nil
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

    @Environment(\.accessibilityReduceMotion) private var reduceMotion
    @State private var onScreen = false

    private struct SyncKey: Equatable {
        let state: LioMotionPortraitState
        let enabled: Bool
        let reduceMotion: Bool
        let isSceneActive: Bool
        let settingsOpen: Bool
        let sessionSuspended: Bool
        let isChatTabVisible: Bool
        let onScreen: Bool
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
            onScreen: onScreen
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
            controller.release()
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
            isOnScreen: onScreen
        )
    }
}
#endif
