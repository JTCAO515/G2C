import CoreGraphics
import Foundation
import Observation
import SwiftUI

/// Real conversation and composer-focus states that drive the Build 109 5-state Muse motion portrait (#3444, #3653).
enum LioMotionPortraitState: String, CaseIterable, Sendable, Equatable {
    case idle
    case listening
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

    /// Layers local composer-focus `.listening` strictly beneath active server-timeline states
    /// (`.thinking` / `.searching` / `.speaking`). Keeping this pure overlay inside `LioMotionPortraitView`
    /// ensures `LioHome.body` never observes composer focus or keystrokes (PR-A 120Hz typing invariant).
    func resolvingListening(
        isComposerFocused: Bool,
        canListen: Bool = true
    ) -> LioMotionPortraitState {
        guard self == .idle, canListen, isComposerFocused else {
            return self
        }
        return .listening
    }

    /// Maps the current conversation state strictly from real server-timeline events, optionally
    /// overlaying `.listening` when no server turn is active and the composer is focused.
    /// Never invents or advances states via a timer.
    static func resolveState(
        pendingID: Data?,
        turns: [LioTurn],
        pausedIDs: Set<Data> = [],
        timelineFailure: LioRequestProblem? = nil,
        timelineUnavailable: Bool = false,
        sessionSuspended: Bool = false,
        isComposerFocused: Bool = false
    ) -> LioMotionPortraitState {
        guard !sessionSuspended,
              timelineFailure == nil,
              !timelineUnavailable else {
            return .idle
        }
        let serverState: LioMotionPortraitState = {
            guard let pendingID,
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
        }()
        return serverState.resolvingListening(isComposerFocused: isComposerFocused, canListen: true)
    }

    /// Idle and listening stay on pre-decoded static frames (zero H.264 `AVPlayer` decoding while
    /// idle or during keyboard typing/focus); active server phases (`.thinking`, `.searching`,
    /// `.speaking`) animate video when playback guards permit.
    var playsVideo: Bool {
        switch self {
        case .idle, .listening: false
        case .thinking, .searching, .speaking: true
        }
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
    /// Switching tabs, leaving the screen, modal/pushed occlusion, idling, composer focus (`.listening`),
    /// or active typing (`isTyping == true`) strictly pause on crisp pre-decoded static frames without
    /// running H.264 video decoding during input (WS-5 P0 fix for PR #3694 regression).
    static func shouldPlayVideo(
        state: LioMotionPortraitState = .thinking,
        enabled: Bool,
        reduceMotion: Bool,
        isSceneActive: Bool,
        settingsOpen: Bool,
        sessionSuspended: Bool,
        isChatTabVisible: Bool = true,
        isOnScreen: Bool = true,
        isTyping: Bool = false,
        isOccluded: Bool = false
    ) -> Bool {
        mayRetainPlayer(
            enabled: enabled,
            reduceMotion: reduceMotion,
            isSceneActive: isSceneActive,
            settingsOpen: settingsOpen,
            sessionSuspended: sessionSuspended
        ) && state.playsVideo
          && isChatTabVisible
          && isOnScreen
          && !isOccluded
          && !isTyping
    }
}

/// Cross-platform geometry, crossfade, rim, and breathing-ring tokens for the Build 109
/// Muse-style 5-state circular motion portrait.
enum LioMotionPortraitMetrics {
    /// Circular portrait diameter (expanded from 64pt to 72pt in Build 109 for half-body bust framing).
    static let diameter: CGFloat = 72
    /// Soft crossfade duration between still/video layers and across the 5 portrait states (200ms).
    static let crossfadeDuration: Double = 0.20
    /// Hairline translucent liquid-glass rim highlight around the circular avatar edge (0.5–1pt).
    static let rimLineWidth: CGFloat = 0.75
    /// Lightweight outer breathing ring geometry & subtle pulse envelope (zero `.shadow`, zero offscreen FBO).
    static let breathRingLineWidth: CGFloat = 1.5
    static let breathRingOutset: CGFloat = 3
    static let breathCycleDuration: Double = 2.6
    static let breathRestingScale: CGFloat = 1.0
    static let breathPeakScale: CGFloat = 1.055
    static let breathRestingOpacity: Double = 0.22
    static let breathPeakOpacity: Double = 0.50
    static let breathReducedMotionOpacity: Double = 0.30

    /// Returns `nil` under Reduce Motion so state and still/video switches snap immediately with zero animation.
    static func crossfadeAnimation(reduceMotion: Bool) -> Animation? {
        LioTheme.Motion.animation(.easeInOut(duration: crossfadeDuration), reduceMotion: reduceMotion)
    }

    static var breathingAnimation: Animation {
        .easeInOut(duration: breathCycleDuration / 2).repeatForever(autoreverses: true)
    }

    /// Non-idle states show the subtle outer ring (`.listening` stays strictly static with zero animation;
    /// `.thinking`, `.searching`, `.speaking` breathe only when not typing). `.idle` hides it.
    static func showsActiveRing(for state: LioMotionPortraitState) -> Bool {
        state != .idle
    }

    /// Breathing `repeatForever` animation is strictly forbidden during `.listening`, while typing
    /// (`isTyping == true`), under Reduce Motion, offscreen/tab-switch, sheet/navigation occlusion,
    /// Settings, background, or session suspension.
    static func shouldAnimateBreathingRing(
        state: LioMotionPortraitState,
        reduceMotion: Bool,
        isSceneActive: Bool,
        settingsOpen: Bool,
        sessionSuspended: Bool,
        isChatTabVisible: Bool,
        isOnScreen: Bool,
        isOccluded: Bool,
        isTyping: Bool = false
    ) -> Bool {
        state.playsVideo
            && !isTyping
            && !reduceMotion
            && isSceneActive
            && !settingsOpen
            && !sessionSuspended
            && isChatTabVisible
            && isOnScreen
            && !isOccluded
    }
}

/// Minimal abstraction over a single muted looping video player so lifecycle rules are testable on macOS.
@MainActor
protocol LioMotionVideoPlayer: AnyObject {
    var isMuted: Bool { get set }
    var currentState: LioMotionPortraitState? { get }
    var isPlaying: Bool { get }
    var isReadyForDisplay: Bool { get }
    var onReadyForDisplayChange: (@MainActor (Bool) -> Void)? { get set }
    func load(state: LioMotionPortraitState, url: URL)
    func play()
    func pause()
    func stopAndRelease()
}

extension LioMotionVideoPlayer {
    var isReadyForDisplay: Bool { currentState != nil }
    var onReadyForDisplayChange: (@MainActor (Bool) -> Void)? {
        get { nil }
        set {}
    }
}

/// Owns at most one muted video player for the Lio chat portrait.
/// Pauses without destroying the player on tab switches, occlusion, or idle; hard-releases when
/// the flag is off, Reduce Motion is on, the app leaves `.active`, Settings is open, or the session is suspended.
@MainActor @Observable
final class LioMotionPortraitController {
    private(set) var displayedState: LioMotionPortraitState = .idle
    private(set) var isUsingVideo = false
    private(set) var isVideoReadyForDisplay = false
    private(set) var player: (any LioMotionVideoPlayer)?
    private(set) var createdPlayerCount = 0
    private(set) var releasedPlayerCount = 0

    var showsVideoLayer: Bool {
        isUsingVideo && isVideoReadyForDisplay
    }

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
        isTyping: Bool = false,
        isOccluded: Bool = false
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
            isTyping: isTyping,
            isOccluded: isOccluded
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
            created.onReadyForDisplayChange = { [weak self, weak created] ready in
                guard let self, let created, self.player === created else { return }
                self.isVideoReadyForDisplay = ready
            }
            player = created
            createdPlayerCount += 1
            activePlayer = created
        }
        activePlayer.isMuted = true
        if activePlayer.currentState != state {
            activePlayer.load(state: state, url: url)
        }
        isVideoReadyForDisplay = activePlayer.isReadyForDisplay
        if !activePlayer.isPlaying {
            activePlayer.play()
        }
        isUsingVideo = true
    }

    /// Pauses playback and shows the downsampled static still frame while keeping the `AVPlayer` warm across tab switches and sheets.
    func pause() {
        player?.pause()
        isUsingVideo = false
    }

    func release() {
        guard let existing = player else {
            isUsingVideo = false
            isVideoReadyForDisplay = false
            return
        }
        existing.onReadyForDisplayChange = nil
        existing.stopAndRelease()
        player = nil
        isUsingVideo = false
        isVideoReadyForDisplay = false
        releasedPlayerCount += 1
    }
}

#if !os(iOS)
@MainActor
private final class LioNoopMotionVideoPlayer: LioMotionVideoPlayer {
    var isMuted = true
    private(set) var currentState: LioMotionPortraitState?
    private(set) var isPlaying = false
    var isReadyForDisplay: Bool { currentState != nil }
    var onReadyForDisplayChange: (@MainActor (Bool) -> Void)?

    func load(state: LioMotionPortraitState, url: URL) {
        currentState = state
        onReadyForDisplayChange?(true)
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
        onReadyForDisplayChange?(false)
    }
}
#endif

#if os(iOS)
import AVFoundation
import UIKit

/// Single muted AVPlayer wrapper for video-only (0 audio track) H.264 clips.
/// Never touches the system audio session on the main thread, so it causes zero `mediaserverd` IPC stalls
/// and never interrupts the traveler's background music or podcasts.
@MainActor
final class LioAVMotionVideoPlayer: LioMotionVideoPlayer {
    private(set) var player: AVPlayer?
    private(set) var currentState: LioMotionPortraitState?
    private(set) var isPlaying = false
    private(set) var isReadyForDisplay = false
    var onReadyForDisplayChange: (@MainActor (Bool) -> Void)?
    var isMuted = true {
        didSet { player?.isMuted = isMuted }
    }

    private var endObserver = EndObserverBox()
    private var statusObserver = KeyValueObserverBox()
    private var loadGeneration = 0

    func load(state: LioMotionPortraitState, url: URL) {
        endObserver.clear()
        statusObserver.clear()
        loadGeneration &+= 1
        let generation = loadGeneration
        setReadyForDisplay(false)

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

        if item.status == .readyToPlay {
            setReadyForDisplay(true)
        }
        statusObserver.store(item.observe(\.status, options: [.initial, .new]) { [weak self] _, _ in
            Task { @MainActor [weak self] in
                guard let self, self.loadGeneration == generation else { return }
                self.setReadyForDisplay(self.player?.currentItem?.status == .readyToPlay)
            }
        })
        endObserver.store(NotificationCenter.default.addObserver(
            forName: AVPlayerItem.didPlayToEndTimeNotification,
            object: item,
            queue: .main
        ) { [weak self] _ in
            MainActor.assumeIsolated {
                guard let self, self.loadGeneration == generation else { return }
                self.replayFromStart()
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
        loadGeneration &+= 1
        endObserver.clear()
        statusObserver.clear()
        player?.pause()
        player?.replaceCurrentItem(with: nil)
        player = nil
        currentState = nil
        isPlaying = false
        setReadyForDisplay(false)
    }

    private func setReadyForDisplay(_ ready: Bool) {
        guard isReadyForDisplay != ready else { return }
        isReadyForDisplay = ready
        onReadyForDisplayChange?(ready)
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

private final class KeyValueObserverBox {
    private var observation: NSKeyValueObservation?

    func store(_ observation: NSKeyValueObservation) {
        clear()
        self.observation = observation
    }

    func clear() {
        observation?.invalidate()
        observation = nil
    }

    deinit {
        observation?.invalidate()
    }
}

/// Per-state, per-pixel-bucket downsampled still cache backed by `LioPortraitCGImageCache`
/// (`LioPortraitDownsampler`), preserving Display P3 / RGB source color space while avoiding
/// oversized texture uploads on the 72pt circular portrait.
@MainActor
private enum LioMotionPortraitStillCache {
    private struct Key: Hashable {
        let state: LioMotionPortraitState
        let pixelSide: Int
        let scaleTenths: Int
    }

    private static var cgCaches: [LioMotionPortraitState: LioPortraitCGImageCache] = [:]
    private static var uiCache: [Key: UIImage] = [:]
    private static var prewarmedBuckets: Set<Int> = []

    /// Pre-decodes all 5 state stills and both static `.listening` frames off `@MainActor`
    /// so composer focus and state switches perform zero synchronous disk reads or PNG decodes.
    static func prewarm(pointSize: CGFloat, displayScale: CGFloat) async {
        let scale = max(displayScale, 1)
        let pixelSide = LioPortraitDownsampler.targetPixelSide(pointSize: pointSize, displayScale: scale)
        let scaleTenths = Int((scale * 10).rounded())
        let bucketHash = pixelSide * 100 + scaleTenths
        let alreadyWarmedStills = prewarmedBuckets.contains(bucketHash)

        async let listeningReady = LioListeningStaticFrameCache.prewarm(pointSize: pointSize, displayScale: scale)
        if !alreadyWarmedStills {
            let stillURLs: [(LioMotionPortraitState, URL)] = LioMotionPortraitState.allCases.compactMap { state in
                state.stillURL.map { (state, $0) }
            }
            let decoded: [(LioMotionPortraitState, CGImage)] = await Task.detached(priority: .utility) {
                stillURLs.compactMap { state, url in
                    LioListeningStaticFrameDecoder.decodeStill(url: url, targetPixelSide: pixelSide).map { (state, $0) }
                }
            }.value
            for (state, cgImage) in decoded {
                let key = Key(state: state, pixelSide: pixelSide, scaleTenths: scaleTenths)
                if uiCache.count >= 32 {
                    uiCache.removeAll(keepingCapacity: true)
                }
                uiCache[key] = UIImage(cgImage: cgImage, scale: scale, orientation: .up)
            }
            prewarmedBuckets.insert(bucketHash)
        }
        _ = await listeningReady
    }

    static func image(for state: LioMotionPortraitState, pointSize: CGFloat, displayScale: CGFloat) -> UIImage? {
        let scale = max(displayScale, 1)
        let pixelSide = LioPortraitDownsampler.targetPixelSide(pointSize: pointSize, displayScale: scale)
        let key = Key(state: state, pixelSide: pixelSide, scaleTenths: Int((scale * 10).rounded()))
        if let cached = uiCache[key] {
            return cached
        }
        let cgCache: LioPortraitCGImageCache
        if let existing = cgCaches[state] {
            cgCache = existing
        } else {
            let created = LioPortraitCGImageCache {
                guard let url = state.stillURL,
                      let image = UIImage(contentsOfFile: url.path) else {
                    return nil
                }
                return image.cgImage
            }
            cgCaches[state] = created
            cgCache = created
        }
        guard let cgImage = cgCache.image(pointSize: pointSize, displayScale: scale) else {
            return nil
        }
        let uiImage = UIImage(cgImage: cgImage, scale: scale, orientation: .up)
        if uiCache.count >= 32 {
            uiCache.removeAll(keepingCapacity: true)
        }
        uiCache[key] = uiImage
        return uiImage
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

/// Decorative 5-state Muse motion portrait driven by real server-timeline events plus edge-only
/// composer focus (`.listening`) observed inside this leaf view so `LioHome.body` never recomputes
/// while typing. Uses a 200ms soft crossfade (instant under Reduce Motion), a 0.75pt translucent
/// liquid-glass rim, and a zero-offscreen-FBO lightweight active breathing ring.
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
    var isOccluded: Bool = false
    var canListen: Bool = true
    var composerState: LioComposerDraftState? = nil
    var isComposerFocused: Bool? = nil
    var microExpression: LioPortraitMicroExpression? = nil

    @Environment(\.colorScheme) private var colorScheme
    @Environment(\.accessibilityReduceMotion) private var reduceMotion
    @Environment(\.accessibilityReduceTransparency) private var reduceTransparency
    @Environment(\.displayScale) private var displayScale
    @Environment(\.lioBackgroundPlayback) private var playback
    @State private var onScreen = false
    @State private var breathExpanded = false
    @State private var breathTask: Task<Void, Never>?
    @State private var listeningMotion = LioListeningMicroMotionController()
    @State private var prewarmRevision = 0

    private var effectiveIsTyping: Bool {
        if let isTyping { return isTyping }
        return (playback?.isTyping ?? false) || effectiveIsComposerFocused
    }

    private var effectiveIsOccluded: Bool {
        isOccluded || (playback?.isOccluded ?? false)
    }

    private var effectiveIsComposerFocused: Bool {
        isComposerFocused ?? (composerState?.isComposerFocused ?? false)
    }

    private var effectiveState: LioMotionPortraitState {
        state.resolvingListening(
            isComposerFocused: effectiveIsComposerFocused && isSceneActive && isChatTabVisible && !settingsOpen && !effectiveIsOccluded,
            canListen: canListen && !sessionSuspended
        )
    }

    private var effectiveMicroExpression: LioPortraitMicroExpression? {
        LioPortraitMicroExpressionResolver.resolve(
            requested: microExpression,
            portraitState: effectiveState,
            isTyping: effectiveIsTyping,
            isComposing: effectiveIsComposerFocused,
            sessionSuspended: sessionSuspended
        )
    }

    private var isListeningMicroMotionActive: Bool {
        effectiveState == .listening
            && onScreen
            && isSceneActive
            && isChatTabVisible
            && !settingsOpen
            && !sessionSuspended
            && !effectiveIsOccluded
    }

    private var shouldAnimateBreathing: Bool {
        LioMotionPortraitMetrics.shouldAnimateBreathingRing(
            state: effectiveState,
            reduceMotion: reduceMotion,
            isSceneActive: isSceneActive,
            settingsOpen: settingsOpen,
            sessionSuspended: sessionSuspended,
            isChatTabVisible: isChatTabVisible,
            isOnScreen: onScreen,
            isOccluded: effectiveIsOccluded,
            isTyping: effectiveIsTyping
        )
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
        let isOccluded: Bool
    }

    private var syncKey: SyncKey {
        SyncKey(
            state: effectiveState,
            enabled: enabled,
            reduceMotion: reduceMotion,
            isSceneActive: isSceneActive,
            settingsOpen: settingsOpen,
            sessionSuspended: sessionSuspended,
            isChatTabVisible: isChatTabVisible,
            onScreen: onScreen,
            isTyping: effectiveIsTyping,
            isOccluded: effectiveIsOccluded
        )
    }

    var body: some View {
        let currentState = effectiveState
        let currentMicroExpression = effectiveMicroExpression
        let crossfade = LioMotionPortraitMetrics.crossfadeAnimation(reduceMotion: reduceMotion)
        let showsVideo = controller.showsVideoLayer && currentMicroExpression == nil
        let showsRing = LioMotionPortraitMetrics.showsActiveRing(for: currentState) || currentMicroExpression != nil
        let animateRing = shouldAnimateBreathing && currentMicroExpression == nil

        ZStack {
            stillView(for: currentState, microExpression: currentMicroExpression)
                .id(currentMicroExpression?.rawValue ?? currentState.rawValue)
                .transition(.opacity)
            if let avPlayer = (controller.player as? LioAVMotionVideoPlayer)?.player {
                LioMotionPlayerLayerRepresentable(player: avPlayer)
                    .opacity(showsVideo ? 1 : 0)
                    .allowsHitTesting(false)
            }
        }
        .animation(crossfade, value: currentState)
        .animation(crossfade, value: currentMicroExpression)
        .animation(crossfade, value: showsVideo)
        .frame(width: size, height: size)
        .clipShape(Circle())
        .overlay {
            glassRimOverlay
        }
        .overlay(alignment: .bottomTrailing) {
            if let currentMicroExpression, let symbol = currentMicroExpression.badgeSymbolName {
                microExpressionBadge(expression: currentMicroExpression, symbol: symbol)
                    .transition(.opacity)
            }
        }
        .background {
            activeBreathingRing(
                showsRing: showsRing,
                shouldAnimate: animateRing,
                microExpression: currentMicroExpression,
                crossfade: crossfade
            )
        }
        .allowsHitTesting(false)
        .accessibilityHidden(true)
        .onAppear {
            onScreen = true
            sync()
            syncBreathing(active: animateRing)
            syncListeningMotion()
        }
        .onDisappear {
            onScreen = false
            controller.pause()
            syncBreathing(active: false)
            listeningMotion.reset()
        }
        .onChange(of: syncKey) { _, _ in
            sync()
            syncListeningMotion()
        }
        .onChange(of: animateRing) { _, active in
            syncBreathing(active: active)
        }
        .task(id: displayScale) {
            await LioMotionPortraitStillCache.prewarm(pointSize: size, displayScale: displayScale)
            await LioPortraitMicroExpressionStillCache.prewarm(pointSize: size, displayScale: displayScale)
            prewarmRevision &+= 1
        }
    }

    @ViewBuilder
    private func stillView(
        for targetState: LioMotionPortraitState,
        microExpression: LioPortraitMicroExpression?
    ) -> some View {
        let _ = prewarmRevision
        if let microExpression,
           let image = LioPortraitMicroExpressionStillCache.cachedImage(
               for: microExpression,
               pointSize: size,
               displayScale: displayScale
           ) ?? LioMotionPortraitStillCache.image(
               for: microExpression.backingPortraitState,
               pointSize: size,
               displayScale: displayScale
           ) {
            Image(uiImage: image)
                .resizable()
                .scaledToFill()
        } else if targetState == .listening {
            let slot = listeningMotion.activeFrame
            let image = LioListeningStaticFrameCache
                .cachedPair(pointSize: size, displayScale: displayScale)?
                .image(for: slot)
                ?? LioMotionPortraitStillCache.image(for: .listening, pointSize: size, displayScale: displayScale)
            Group {
                if let image {
                    Image(uiImage: image)
                        .resizable()
                        .scaledToFill()
                } else {
                    LioHeadImage(size: size)
                }
            }
            .offset(y: listeningMotion.isNodding ? LioListeningMicroMotionMetrics.nodOffsetY : 0)
            .animation(
                LioListeningMicroMotionMetrics.nodAnimation(reduceMotion: reduceMotion),
                value: listeningMotion.isNodding
            )
        } else if let image = LioMotionPortraitStillCache.image(for: targetState, pointSize: size, displayScale: displayScale) {
            Image(uiImage: image)
                .resizable()
                .scaledToFill()
        } else {
            LioHeadImage(size: size)
        }
    }

    private var glassRimOverlay: some View {
        Circle()
            .strokeBorder(
                reduceTransparency
                    ? AnyShapeStyle(LioGlassPalette.ring)
                    : AnyShapeStyle(
                        LinearGradient(
                            colors: [LioGlassPalette.rimTop, LioGlassPalette.rimBottom],
                            startPoint: .top,
                            endPoint: .bottom
                        )
                    ),
                lineWidth: LioMotionPortraitMetrics.rimLineWidth
            )
            .allowsHitTesting(false)
            .accessibilityHidden(true)
    }

    private func microExpressionBadge(expression: LioPortraitMicroExpression, symbol: String) -> some View {
        let isDark = colorScheme == .dark
        let bg = LioLiveActivityColorPalette.color(
            LioPortraitMicroExpressionPalette.ringHex(for: expression, isDark: isDark)
        )
        let fg = LioLiveActivityColorPalette.color(
            LioPortraitMicroExpressionPalette.badgeForegroundHex(isDark: isDark)
        )
        let side = max(18, size * 0.28)
        return ZStack {
            Circle().fill(bg)
            Image(systemName: symbol)
                .font(.system(size: side * 0.52, weight: .bold))
                .foregroundStyle(fg)
        }
        .frame(width: side, height: side)
        .allowsHitTesting(false)
        .accessibilityHidden(true)
    }

    private func activeBreathingRing(
        showsRing: Bool,
        shouldAnimate: Bool,
        microExpression: LioPortraitMicroExpression?,
        crossfade: Animation?
    ) -> some View {
        let isDark = colorScheme == .dark
        let scale: CGFloat = shouldAnimate && breathExpanded
            ? LioMotionPortraitMetrics.breathPeakScale
            : LioMotionPortraitMetrics.breathRestingScale
        let ringOpacity: Double = {
            if microExpression != nil {
                return 0.72
            }
            if reduceMotion {
                return LioMotionPortraitMetrics.breathReducedMotionOpacity
            }
            return shouldAnimate && breathExpanded
                ? LioMotionPortraitMetrics.breathPeakOpacity
                : LioMotionPortraitMetrics.breathRestingOpacity
        }()
        let ringDiameter = size + LioMotionPortraitMetrics.breathRingOutset * 2
        let strokeStyle: AnyShapeStyle = {
            if let microExpression {
                let hex = LioPortraitMicroExpressionPalette.ringHex(for: microExpression, isDark: isDark)
                return AnyShapeStyle(LioLiveActivityColorPalette.color(hex))
            }
            return AnyShapeStyle(
                LinearGradient(
                    colors: [LioGlassPalette.portraitBreathStart, LioGlassPalette.portraitBreathEnd],
                    startPoint: .topLeading,
                    endPoint: .bottomTrailing
                )
            )
        }()

        return Circle()
            .stroke(
                strokeStyle,
                lineWidth: LioMotionPortraitMetrics.breathRingLineWidth
            )
            .frame(width: ringDiameter, height: ringDiameter)
            .scaleEffect(scale)
            .opacity(ringOpacity)
            .id(shouldAnimate)
            .opacity(showsRing ? 1 : 0)
            .animation(crossfade, value: showsRing)
            .allowsHitTesting(false)
            .accessibilityHidden(true)
    }

    private func syncBreathing(active: Bool) {
        breathTask?.cancel()
        breathTask = nil
        var reset = Transaction()
        reset.disablesAnimations = true
        withTransaction(reset) { breathExpanded = false }
        guard active else { return }
        breathTask = Task { @MainActor in
            await Task.yield()
            guard !Task.isCancelled, shouldAnimateBreathing else { return }
            withAnimation(LioMotionPortraitMetrics.breathingAnimation) {
                breathExpanded = true
            }
        }
    }

    private func syncListeningMotion() {
        listeningMotion.updateListening(
            active: isListeningMicroMotionActive,
            reduceMotion: reduceMotion,
            lastKeystrokeAt: { [composerState] in composerState?.lastKeystrokeInstant }
        )
    }

    private func sync() {
        controller.update(
            state: effectiveState,
            enabled: enabled,
            reduceMotion: reduceMotion,
            isSceneActive: isSceneActive,
            settingsOpen: settingsOpen,
            sessionSuspended: sessionSuspended,
            isChatTabVisible: isChatTabVisible,
            isOnScreen: onScreen,
            isTyping: effectiveIsTyping,
            isOccluded: effectiveIsOccluded
        )
    }
}
#endif
