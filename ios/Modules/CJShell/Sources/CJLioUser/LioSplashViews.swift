import Foundation

/// Owns notification tokens and delayed tasks for `LioSplashDirector` so they are removed/cancelled on `finish()`
/// and automatically released in `deinit` (even under Swift 6 `@MainActor` isolation).
final class LioSplashResources {
    private var observers: [NSObjectProtocol] = []
    private var tasks: [UUID: Task<Void, Never>] = [:]
    private let centre: NotificationCenter

    init(centre: NotificationCenter = .default) {
        self.centre = centre
    }

    func addObserver(_ token: NSObjectProtocol) {
        observers.append(token)
    }

    func addTask(_ task: Task<Void, Never>, for id: UUID) {
        tasks[id] = task
    }

    func removeTask(_ id: UUID) {
        tasks.removeValue(forKey: id)
    }

    func clear() {
        let tokens = observers
        observers.removeAll()
        tokens.forEach(centre.removeObserver)
        let pending = tasks.values
        tasks.removeAll()
        pending.forEach { $0.cancel() }
    }

    deinit {
        clear()
    }
}

#if os(iOS)
import AVFoundation
import CoreImage
import Observation
import SwiftUI
import UIKit

// Splash E and the T1 transition into sign-in design A (SPEC §9). The numbers are in LioSplash.swift; this file draws
// them. Design A's welcome page reads `signInEntranceProgress` through the modifiers at the end of this file.

extension EnvironmentValues {
    /// 0…1: how far the splash → sign-in transition has got. 1 whenever no splash plays.
    @Entry var signInEntranceProgress: Double = 1
    /// True while LioSplashHost draws the photo wall behind the welcome page, so the wall runs on from the splash
    /// without restarting; the welcome page then leaves out its own backdrop.
    @Entry var signInBackdropHosted: Bool = false
    /// The head frame at the current progress, in global coordinates; nil when no splash plays.
    @Entry var lioSplashHead: CGRect? = nil
    /// True for a moment after the page faded in for VoiceOver: the first field takes the VoiceOver focus.
    @Entry var lioSplashFocusFirstField: Bool = false
    /// The director a `lioSplashStage()` above the page's NavigationStack owns, for the LioSplashHost inside it.
    @Entry var lioSplashStageDirector: LioSplashDirector? = nil
}

/// DEBUG UI tests only. `--lio-splash-probe` puts the splash states so far (`bridge>playing`) on `lio.splash.state`. `-lio.splash.freeze <x>`
/// stops the splash for screenshots: `bridge` holds its first frame (the launch picture), `intro` holds the video a
/// little over a second in, a number 0…1 holds the transition at that p. Never on in release builds.
enum LioSplashDebug {
    enum Freeze: Equatable { case bridge, intro, transition(Double) }

    static var probe: Bool {
        #if DEBUG
        ProcessInfo.processInfo.arguments.contains("--lio-splash-probe")
        #else
        false
        #endif
    }

    static var freeze: Freeze? {
        #if DEBUG
        switch UserDefaults.standard.string(forKey: "lio.splash.freeze") {
        case "bridge": return .bridge
        case "intro": return .intro
        case let value?: return Double(value).map { .transition(LioSplashTimeline.clamp($0)) }
        case nil: return nil
        }
        #else
        nil
        #endif
    }
}

/// The sign-in avatar's frame (global), measured by `lioSignInEntranceAvatar()`: where the head frame lands.
struct LioSplashAvatarFrameKey: PreferenceKey {
    static let defaultValue: CGRect? = nil
    static func reduce(value: inout CGRect?, nextValue: () -> CGRect?) { value = value ?? nextValue() }
}

/// SPEC §9: global floating controls (the SOS fallback) stay hidden through the bridge, E and T1, and fade in with
/// the language switch (0.2 s) after it, or with the page's 0.3 s fade under Reduce Motion / VoiceOver. Read with
/// `overlayPreferenceValue` so it applies in the same pass as the splash's first frame.
struct LioSplashChrome: Equatable {
    var hidden = false
    var reveal = LioSplashTimeline.languageFade
}

struct LioSplashChromeKey: PreferenceKey {
    static let defaultValue = LioSplashChrome()
    static func reduce(value: inout LioSplashChrome, nextValue: () -> LioSplashChrome) {
        let next = nextValue()
        if next.hidden || !value.hidden { value = next }
    }
}

/// Owns the splash director above the sign-in page's NavigationStack. Preferences from inside a NavigationStack reach
/// the App's root only a few frames late, so without this the SOS fallback would show on the first frames and then
/// fade out. Put it on the view that holds the NavigationStack whose root is wrapped in LioSplashHost.
struct LioSplashStage: ViewModifier {
    @State private var director: LioSplashDirector

    init(enabled: Bool) {
        _director = State(initialValue: LioSplashDirector(enabled: enabled))
    }

    func body(content: Content) -> some View {
        content
            .environment(\.lioSplashStageDirector, director)
            .preference(key: LioSplashChromeKey.self, value: director.chrome)
    }
}

extension View {
    func lioSplashStage(enabled: Bool = LioSplashFeature.enabledInBuild) -> some View {
        modifier(LioSplashStage(enabled: enabled))
    }
}

/// The system launch screen as Info.plist describes it (RS-1: LaunchPaper, and LaunchSeal when the launch flag is
/// on), so the splash's first frame is the same picture.
@MainActor
enum LioSplashLaunchPicture {
    static var settings: [String: Any] { Bundle.main.object(forInfoDictionaryKey: "UILaunchScreen") as? [String: Any] ?? [:] }

    /// The paper in the appearance the system launch screen used: the screen's, not the sign-in page's forced dark.
    static var paper: Color {
        let style = (UIApplication.shared.connectedScenes.first as? UIWindowScene)?.screen.traitCollection.userInterfaceStyle
            ?? .light
        guard let name = settings["UIColorName"] as? String, let colour = UIColor(named: name, in: .main, compatibleWith: nil) else {
            return LioSignInAPalette.base
        }
        return Color(uiColor: colour.resolvedColor(with: UITraitCollection(userInterfaceStyle: style)))
    }

    /// Whether the system centres the launch image in the safe area rather than the whole screen.
    static var imageRespectsSafeArea: Bool { settings["UIImageRespectsSafeAreaInsets"] as? Bool ?? false }

    /// The App's window, whose bounds are the global coordinate space and what the launch screen fills. The splash
    /// lays out against it rather than its own frame, which a host may shorten (a bar under it).
    static var window: UIWindow? {
        let scene = UIApplication.shared.connectedScenes.first as? UIWindowScene
        return scene?.keyWindow ?? scene?.windows.first
    }

    /// Where the system puts the launch image's centre, in global coordinates.
    static func imageCentre(in window: CGRect, insets: UIEdgeInsets) -> CGPoint {
        let area = imageRespectsSafeArea ? window.inset(by: insets) : window
        return CGPoint(x: area.midX, y: area.midY)
    }

    /// The centred launch image, if the build names one.
    static var image: UIImage? {
        guard let name = settings["UIImageName"] as? String, !name.isEmpty else { return nil }
        return UIImage(named: name, in: .main, compatibleWith: nil)
    }
}

// MARK: - Director

/// Runs the splash once per process: the paper bridge, the intro video, the hold, the transition. The video is
/// muted, has no audio track, never shows in Now Playing, and plays under `.ambient` so other apps' audio keeps
/// playing.
@MainActor @Observable
final class LioSplashDirector {
    let mode: LioSplashMode
    private(set) var state: LioSplashState { didSet { if trail.last != state { trail.append(state) } } }
    /// Every state so far, for the DEBUG probe: XCTest reads too slowly to see a 0.35 s bridge on its own.
    private(set) var trail: [LioSplashState]
    private(set) var bridgeStart: Date?
    /// True once every bridge value has reached its end (0.45 s), so the page stops redrawing during the video.
    private(set) var bridgeSettled = false
    private(set) var transitionStart: Date?
    private(set) var contentShown: Bool
    /// VoiceOver was running and the page faded in: move the VoiceOver focus to the email field once.
    private(set) var focusFirstField = false
    private(set) var player: AVPlayer?
    private(set) var output: AVPlayerItemVideoOutput?
    let freeze: LioSplashDebug.Freeze?
    @ObservationIgnored private var started = false
    @ObservationIgnored private let resources = LioSplashResources()
    @ObservationIgnored private var restoreCategory: AVAudioSession.Category?
    @ObservationIgnored private var waitingSince = Waiting.unset
    private enum Waiting { case unset, set(Date); var isSet: Bool { if case .set = self { true } else { false } } }

    /// Pure: SwiftUI may build and drop several of these; only `start()` on the kept one has effects.
    init(enabled: Bool) {
        let quiet = UIAccessibility.isReduceMotionEnabled || UIAccessibility.isVoiceOverRunning
        mode = LioSplashLaunch.once.mode(enabled: enabled, reduceMotion: quiet)
        state = mode == .full ? .bridge : .done
        trail = [mode == .full ? .bridge : .done]
        contentShown = mode != .fade
        freeze = mode == .full ? LioSplashDebug.freeze : nil
    }

    /// Seconds since the splash appeared, for the bridge.
    func bridgeTime(at date: Date) -> Double {
        if freeze == .bridge { return 0 }
        guard let bridgeStart else { return 0 }
        return max(0, date.timeIntervalSince(bridgeStart))
    }

    /// 0 until the transition, the smoothstepped transition progress, then 1.
    func progress(at date: Date) -> Double {
        switch state {
        case .bridge, .playing: return 0
        case .transition:
            if case .transition(let p) = freeze { return p }
            return LioSplashTimeline.progress(elapsed: date.timeIntervalSince(transitionStart ?? date))
        case .done: return 1
        }
    }

    /// Whether the page has to redraw every frame right now.
    var animating: Bool {
        switch state {
        case .bridge: freeze != .bridge
        case .playing: !bridgeSettled
        case .transition: if case .transition = freeze { false } else { true }
        case .done: false
        }
    }

    var hostsBackdrop: Bool { mode != .none }

    /// What the global floating controls do now (LioSplashChromeKey).
    var chrome: LioSplashChrome {
        LioSplashChrome(hidden: mode != .none && (state != .done || !contentShown),
                        reveal: mode == .full ? LioSplashTimeline.languageFade : LioSplashTimeline.reducedFade)
    }

    func start() {
        guard !started else { return }
        started = true
        guard mode != .none else { return }
        LioSplashLaunch.once.played()
        switch mode {
        case .none: return
        case .fade:
            withAnimation(.easeOut(duration: LioSplashTimeline.reducedFade)) { contentShown = true }
            if UIAccessibility.isVoiceOverRunning {
                focusFirstField = true
                later(LioSplashTimeline.focusWindow) { $0.focusFirstField = false }
            }
        case .full:
            bridgeStart = .now
            prepareIntro()
            if freeze == .bridge { return }
            later(LioSplashBridge.videoStart) { $0.playIntro() }
            later(LioSplashBridge.length) { $0.bridgeSettled = true }
        }
    }

    func resume() {
        if state == .playing, freeze == nil { player?.play() }
    }

    private func prepareIntro() {
        guard let url = Bundle.module.url(forResource: "LioSplash", withExtension: "mov") else { return }
        let item = AVPlayerItem(url: url)
        // Frames come out as BGRA with the alpha channel kept; LioSplashPlayerView premultiplies and shows them.
        let output = AVPlayerItemVideoOutput(pixelBufferAttributes: [
            kCVPixelBufferPixelFormatTypeKey as String: kCVPixelFormatType_32BGRA,
            kCVPixelBufferIOSurfacePropertiesKey as String: [String: Int](),
        ])
        item.add(output)
        let player = AVPlayer(playerItem: item)
        player.isMuted = true
        player.actionAtItemEnd = .pause
        player.preventsDisplaySleepDuringVideoPlayback = false
        player.allowsExternalPlayback = false
        self.player = player
        self.output = output
        let centre = NotificationCenter.default
        resources.addObserver(centre.addObserver(forName: AVPlayerItem.didPlayToEndTimeNotification, object: item, queue: .main) { [weak self] _ in
            MainActor.assumeIsolated { self?.introEnded() }
        })
        resources.addObserver(centre.addObserver(forName: AVPlayerItem.failedToPlayToEndTimeNotification, object: item, queue: .main) { [weak self] _ in
            MainActor.assumeIsolated { self?.beginTransition() }
        })
    }

    /// At 0.35 s: play if the first frame can be shown; otherwise the bridge holds its last frame until it can.
    private func playIntro() {
        guard state == .bridge else { return }
        guard let player, let item = player.currentItem, item.status != .failed else {
            state = .playing
            later(LioSplashTimeline.hold) { $0.beginTransition() }
            return
        }
        guard item.status == .readyToPlay else {
            later(LioSplashTimeline.readyPoll) { $0.playIntro() }
            if !waitingSince.isSet { waitingSince = .set(.now) }
            if case .set(let since) = waitingSince, Date.now.timeIntervalSince(since) > LioSplashTimeline.watchdog {
                player.replaceCurrentItem(with: nil)
                self.player = nil
                playIntro()
            }
            return
        }
        state = .playing
        let session = AVAudioSession.sharedInstance()
        if session.category == .soloAmbient, (try? session.setCategory(.ambient)) != nil { restoreCategory = .soloAmbient }
        player.play()
        if freeze == .intro {
            later(LioSplashTimeline.introShot) { $0.player?.pause() }
            return
        }
        later(LioSplashTimeline.watchdog) { $0.beginTransition() }
    }

    private func introEnded() {
        later(LioSplashTimeline.hold) { $0.beginTransition() }
    }

    private func beginTransition() {
        guard state == .playing, freeze != .intro else { return }
        state = .transition
        transitionStart = .now
        if case .transition = freeze { return }
        later(LioSplashTimeline.transition) { $0.finish() }
    }

    /// The page went away before the splash ended (a session restored under it, say): drop the player and observers,
    /// and give the audio category back, as `finish()` would have.
    func stop() {
        guard state != .done || !contentShown else { return }
        contentShown = true
        focusFirstField = false
        finish()
    }

    private func finish() {
        state = .done
        player?.pause()
        player = nil
        output = nil
        resources.clear()
        if let restoreCategory, AVAudioSession.sharedInstance().category == .ambient {
            try? AVAudioSession.sharedInstance().setCategory(restoreCategory)
        }
        restoreCategory = nil
    }

    private func later(_ seconds: Double, _ action: @escaping @MainActor (LioSplashDirector) -> Void) {
        let id = UUID()
        let task = Task { @MainActor [weak self] in
            defer { self?.resources.removeTask(id) }
            do {
                try await Task.sleep(for: .seconds(seconds))
            } catch {
                return
            }
            guard !Task.isCancelled, let self else { return }
            action(self)
        }
        resources.addTask(task, for: id)
    }
}

// MARK: - Host

/// Wraps design A's welcome page. On a cold start while signed out it draws splash E over the page and runs T1;
/// otherwise it only passes the page through (progress 1). Taps reach the page only once the splash is done.
struct LioSplashHost<Content: View>: View {
    let language: LioLanguage
    private let content: Content
    /// Used only when no `lioSplashStage()` is above (the stage's director wins).
    @State private var own: LioSplashDirector
    @Environment(\.lioSplashStageDirector) private var staged
    @State private var avatar: CGRect?
    @Environment(\.scenePhase) private var phase
    /// SPEC §10: with the hand-off on, the photo wall is drawn here so the hand-off's circle can be cut out of it.
    @Environment(\.lioSignInHandoff) private var handoff

    init(language: LioLanguage, enabled: Bool = LioSplashFeature.enabledInBuild, @ViewBuilder content: () -> Content) {
        self.language = language
        self.content = content()
        _own = State(initialValue: LioSplashDirector(enabled: enabled))
    }

    private var director: LioSplashDirector { staged ?? own }

    var body: some View {
        // No splash (switch off, already played, another first screen) and no hand-off: the page as it is, nothing
        // wrapped around it. The hand-off needs the hosted backdrop, which its circle is cut out of (SPEC §10).
        if LioSplashHosting.passesThrough(splash: director.mode, handingOff: handoff != nil) {
            content.overlay(alignment: .topLeading) { probe }
        } else {
            splash
        }
    }

    @ViewBuilder private var probe: some View {
        if LioSplashDebug.probe {
            Color.clear.frame(width: 1, height: 1)
                .accessibilityElement()
                .accessibilityLabel("splash")
                .accessibilityValue(director.trail.map(\.rawValue).joined(separator: ">"))
                .accessibilityIdentifier("lio.splash.state")
        }
    }

    private var splash: some View {
        TimelineView(.animation(minimumInterval: 1.0 / 60, paused: !director.animating)) { context in
            let p = director.progress(at: context.date)
            let t = director.bridgeTime(at: context.date)
            GeometryReader { proxy in
                // The whole screen in global coordinates (the window's bounds); the page itself keeps the safe
                // area. `layer` is where this view's safe-area-ignoring layers start, in the same coordinates.
                let safe = proxy.frame(in: .global), insets = proxy.safeAreaInsets
                let layer = CGPoint(x: safe.minX - insets.leading, y: safe.minY - insets.top)
                let window = LioSplashLaunchPicture.window
                let screen = window.map { CGRect(origin: .zero, size: $0.bounds.size) }
                    ?? CGRect(x: layer.x, y: layer.y, width: safe.width + insets.leading + insets.trailing,
                              height: safe.height + insets.top + insets.bottom)
                let seal = LioSplashLaunchPicture.imageCentre(in: screen, insets: window?.safeAreaInsets ?? .zero)
                let rest = LioSplashLayout.frame(screen: screen.size)
                let target = avatar ?? LioSplashLayout.fallbackTarget(screen: screen.size)
                    .offsetBy(dx: screen.minX, dy: screen.minY)
                let head = LioSplashLayout.head(p, from: rest.head.offsetBy(dx: screen.minX, dy: screen.minY), to: target)
                ZStack {
                    if director.mode != .none, director.state != .done || !director.contentShown {
                        LioSplashLaunchView(time: director.mode == .full ? t : 0)
                    }
                    ZStack {
                        if LioSplashHosting.hostsBackdrop(splash: director.mode, handingOff: handoff != nil) {
                            LioSplashBackdrop(progress: director.mode == .full ? p : 1)
                                .opacity(director.mode == .full ? LioSplashBridge.wall(t) : 1)
                                .lioHandoffHole()
                        }
                        if handoff != nil { LioHandoffClearNavigationHook() }
                        content
                            .environment(\.signInEntranceProgress, p)
                            .environment(\.signInBackdropHosted,
                                         LioSplashHosting.hostsBackdrop(splash: director.mode, handingOff: handoff != nil))
                            .environment(\.lioSplashHead, director.mode == .full ? head : nil)
                            .environment(\.lioSplashFocusFirstField, director.focusFirstField)
                            .accessibilityHidden(director.state != .done)
                    }
                    .opacity(director.contentShown ? 1 : 0)
                    if director.mode == .full, director.state != .done {
                        LioSplashLayer(language: language, progress: p, bridge: t, rest: rest,
                                       head: head.offsetBy(dx: -screen.minX, dy: -screen.minY),
                                       player: director.player, output: director.output,
                                       videoShown: director.state != .bridge)
                            .offset(x: screen.minX - layer.x, y: screen.minY - layer.y)
                            .ignoresSafeArea()
                        if t < LioSplashBridge.sealOut || director.freeze == .bridge {
                            LioSplashSeal(time: t, centre: CGPoint(x: seal.x - layer.x, y: seal.y - layer.y))
                        }
                    }
                }
            }
        }
        .allowsHitTesting(director.state == .done)
        .onPreferenceChange(LioSplashAvatarFrameKey.self) { avatar = $0 }
        .preference(key: LioSplashChromeKey.self, value: director.chrome)
        .overlay(alignment: .topLeading) { probe }
        .onAppear { director.start() }
        .onDisappear { director.stop() }
        .onChange(of: phase) { _, now in if now == .active { director.resume() } }
    }
}

/// The system launch screen's paper, full screen, under everything until the page has arrived.
private struct LioSplashLaunchView: View {
    let time: Double

    var body: some View {
        LioSplashLaunchPicture.paper
            .ignoresSafeArea()
            .accessibilityHidden(true)
            .allowsHitTesting(false)
    }
}

/// The launch seal at the system launch screen's place and size (natural size, centred on the whole screen or on
/// the safe area as UIImageRespectsSafeAreaInsets says), fading out and shrinking to 0.92 over the first 0.30 s.
private struct LioSplashSeal: View {
    let time: Double
    /// The system's centre for the image (LioSplashLaunchPicture.imageCentre), in this view's coordinates with the
    /// safe area ignored.
    let centre: CGPoint

    var body: some View {
        if let image = LioSplashLaunchPicture.image {
            Image(uiImage: image)
                .scaleEffect(LioSplashBridge.sealScale(time))
                .opacity(LioSplashBridge.seal(time))
                .position(centre)
                .frame(maxWidth: .infinity, maxHeight: .infinity, alignment: .topLeading)
                .ignoresSafeArea()
                .accessibilityHidden(true)
                .allowsHitTesting(false)
        }
    }
}

/// The one photo wall that runs from the splash into the sign-in page, under a scrim that turns from the splash
/// scrim into the sign-in scrim. The wall itself is design A's (LioSignInAWallView).
private struct LioSplashBackdrop: View {
    let progress: Double
    @Environment(\.accessibilityReduceMotion) private var reduceMotion
    @Environment(\.scenePhase) private var phase

    var body: some View {
        ZStack {
            LioSignInAPalette.base
            LioSignInAWallView(paused: LioSignInAMotionState(reduceMotion: reduceMotion, phase: phase).paused)
            LinearGradient(stops: LioSplashScrim.stops(progress).map {
                .init(color: Color(red: $0.red, green: $0.green, blue: $0.blue, opacity: $0.alpha), location: $0.location)
            }, startPoint: .top, endPoint: .bottom)
        }
        .ignoresSafeArea()
        .accessibilityHidden(true)
        .allowsHitTesting(false)
    }
}

// MARK: - Splash layer

/// Glow, Lio video and brand, drawn in full-screen coordinates over the sign-in page.
private struct LioSplashLayer: View {
    let language: LioLanguage
    let progress: Double
    /// Seconds into the paper bridge.
    let bridge: Double
    let rest: LioSplashLayout.Frame
    /// The head frame in this layer's coordinates.
    let head: CGRect
    let player: AVPlayer?
    let output: AVPlayerItemVideoOutput?
    /// SPEC §9: the video appears when it starts playing (0.35 s), not during the bridge; it stays mounted so its
    /// first frame is ready.
    let videoShown: Bool

    var body: some View {
        let video = LioSplashLayout.video(for: head, rest: rest)
        let scale = video.width / rest.video.width
        let glow = LioSplashLayout.glow(progress, head: head, rest: rest)
        let line = LioSplashLayout.vanishLine(progress, head: head, rest: rest)
        // The vanishing line in the video's own (unscaled) coordinates, as fractions of its height.
        let lineUnit = (line - video.minY) / video.height
        let featherUnit = LioSplashLayout.vanishFeather / video.height
        ZStack {
            LioSplashGlowView()
                .frame(width: glow.width, height: glow.height)
                .position(x: glow.midX, y: glow.midY)
                .opacity(LioSplashBridge.glow(bridge) * LioSplashFades.glowOpacity(progress))
            if let player, let output {
                LioSplashVideo(player: player, output: output, featherTop: lineUnit - featherUnit, line: lineUnit)
                    .frame(width: rest.video.width, height: rest.video.height)
                    .scaleEffect(scale)
                    .position(x: video.midX, y: video.midY)
                    .opacity(videoShown ? LioSplashFades.video(progress) : 0)
            }
            LioSplashBrand(language: language)
                .frame(maxWidth: .infinity)
                .offset(y: CGFloat(LioSplashFades.brandDrop(progress)))
                .opacity(LioSplashBridge.brand(bridge) * LioSplashFades.brand(progress))
                .frame(maxWidth: .infinity, maxHeight: .infinity, alignment: .top)
                .padding(.top, rest.brandTop)
        }
        .frame(maxWidth: .infinity, maxHeight: .infinity)
        .allowsHitTesting(false)
        .accessibilityElement(children: .ignore)
        .accessibilityLabel("Go2China")
    }
}

private struct LioSplashGlowView: View {
    var body: some View {
        ZStack {
            blob(LioSplashGlow.red)
            blob(LioSplashGlow.violet)
        }
        .blur(radius: LioSplashGlow.blur)
        .accessibilityHidden(true)
    }

    private func blob(_ blob: LioSplashGlow.Blob) -> some View {
        Rectangle().fill(EllipticalGradient(
            colors: [LioSignInAPalette.color(blob.rgb, blob.alpha), LioSignInAPalette.color(blob.rgb, 0)],
            center: UnitPoint(x: blob.centre.x, y: blob.centre.y),
            startRadiusFraction: LioSignInAMetrics.gradientStart, endRadiusFraction: blob.reach))
    }
}

private struct LioSplashBrand: View {
    let language: LioLanguage

    var body: some View {
        VStack(spacing: 0) {
            LioSignInAWordmark(nameSize: LioSplashBrandMetrics.name)
            Text(LioSignInACopy.tagline(language))
                .lioSignInAFont(LioSplashBrandMetrics.tagline, relativeTo: .subheadline)
                .foregroundStyle(LioSignInAPalette.white(LioSplashBrandMetrics.taglineAlpha))
                .multilineTextAlignment(.center)
                .padding(.top, LioSplashBrandMetrics.taglineGap)
            LioSplashDots()
                .padding(.top, LioSplashBrandMetrics.dotsGap)
        }
        .shadow(color: Color(white: 0, opacity: LioSplashBrandMetrics.shadowAlpha),
                radius: LioSplashBrandMetrics.shadowBlur, y: LioSplashBrandMetrics.shadowY)
    }
}

private struct LioSplashDots: View {
    @State private var origin = Date.now

    var body: some View {
        TimelineView(.animation(minimumInterval: 1.0 / 30)) { context in
            let time = context.date.timeIntervalSince(origin)
            HStack(spacing: LioSplashBrandMetrics.dotSpacing) {
                ForEach(0..<3, id: \.self) { index in
                    Circle()
                        .fill(LioSignInAPalette.white(1))
                        .frame(width: LioSplashBrandMetrics.dot, height: LioSplashBrandMetrics.dot)
                        .opacity(LioSplashBrandMetrics.dotOpacity(index: index, time: time))
                }
            }
        }
    }
}

// MARK: - Video

/// HEVC with alpha. Frames are pulled from an AVPlayerItemVideoOutput as BGRA with straight alpha, premultiplied on
/// the GPU (Core Image) into IOSurface buffers and shown as layer contents: the same path on device and in the
/// simulator, where AVPlayerLayer drew the transparent parts white. A gradient mask makes Lio transparent below the
/// vanishing line.
private struct LioSplashVideo: UIViewRepresentable {
    let player: AVPlayer
    let output: AVPlayerItemVideoOutput
    /// Fractions of the video's height: opaque above `featherTop`, clear below `line`.
    let featherTop: CGFloat
    let line: CGFloat

    func makeUIView(context: Context) -> LioSplashPlayerView {
        let view = LioSplashPlayerView()
        view.output = output
        return view
    }

    func updateUIView(_ view: LioSplashPlayerView, context: Context) {
        if view.output !== output { view.output = output }
        view.setVanish(featherTop: featherTop, line: line)
    }

    static func dismantleUIView(_ view: LioSplashPlayerView, coordinator: ()) { view.output = nil }
}

final class LioSplashPlayerView: UIView {
    var output: AVPlayerItemVideoOutput? { didSet { updateLink() } }
    private let frameLayer = CALayer()
    private let vanish = CAGradientLayer()
    private var link: CADisplayLink?
    private var pool: CVPixelBufferPool?
    private var poolSize = CGSize.zero
    /// The last few frames stay referenced so the pool never reuses a surface the layer still shows.
    private var recent: [CVPixelBuffer] = []
    /// No colour management: alpha is multiplied into the encoded values, as Core Animation composites them. In a
    /// linear working space the half-transparent edge comes back brighter than it should (a light rim on the dark wall).
    private static let context = CIContext(options: [.cacheIntermediates: false, .workingColorSpace: NSNull(),
                                                     .outputColorSpace: NSNull()])

    override init(frame: CGRect) {
        super.init(frame: frame)
        isOpaque = false
        backgroundColor = .clear
        isUserInteractionEnabled = false
        frameLayer.contentsGravity = .resizeAspect
        frameLayer.isOpaque = false
        layer.addSublayer(frameLayer)
        vanish.colors = [UIColor.white.cgColor, UIColor.white.cgColor, UIColor.clear.cgColor, UIColor.clear.cgColor]
        vanish.startPoint = CGPoint(x: 0.5, y: 0)
        vanish.endPoint = CGPoint(x: 0.5, y: 1)
        layer.mask = vanish
        setVanish(featherTop: 2, line: 2)
    }

    required init?(coder: NSCoder) { nil }

    override func didMoveToWindow() {
        super.didMoveToWindow()
        updateLink()
    }

    private func updateLink() {
        if window != nil, output != nil {
            guard link == nil else { return }
            let link = CADisplayLink(target: self, selector: #selector(tick))
            link.preferredFrameRateRange = CAFrameRateRange(minimum: 30, maximum: 60, preferred: 60)
            link.add(to: .main, forMode: .common)
            self.link = link
        } else {
            link?.invalidate()
            link = nil
        }
    }

    @objc private func tick(_ link: CADisplayLink) {
        guard let output else { return }
        let time = output.itemTime(forHostTime: CACurrentMediaTime())
        guard output.hasNewPixelBuffer(forItemTime: time),
              let source = output.copyPixelBuffer(forItemTime: time, itemTimeForDisplay: nil),
              let shown = premultiplied(source) else { return }
        guard let surface = CVPixelBufferGetIOSurface(shown)?.takeUnretainedValue() else { return }
        recent.append(shown)
        if recent.count > 3 { recent.removeFirst() }
        CATransaction.begin()
        CATransaction.setDisableActions(true)
        frameLayer.contents = surface
        CATransaction.commit()
    }

    /// The decoder gives straight alpha (transparent pixels keep their colour); layers expect premultiplied.
    private func premultiplied(_ source: CVPixelBuffer) -> CVPixelBuffer? {
        let size = CGSize(width: CVPixelBufferGetWidth(source), height: CVPixelBufferGetHeight(source))
        if pool == nil || poolSize != size {
            var created: CVPixelBufferPool?
            CVPixelBufferPoolCreate(nil, nil, [
                kCVPixelBufferPixelFormatTypeKey as String: kCVPixelFormatType_32BGRA,
                kCVPixelBufferWidthKey as String: Int(size.width),
                kCVPixelBufferHeightKey as String: Int(size.height),
                kCVPixelBufferIOSurfacePropertiesKey as String: [String: Int](),
            ] as CFDictionary, &created)
            pool = created
            poolSize = size
        }
        guard let pool else { return nil }
        var target: CVPixelBuffer?
        guard CVPixelBufferPoolCreatePixelBuffer(nil, pool, &target) == kCVReturnSuccess, let target else { return nil }
        let image = CIImage(cvPixelBuffer: source).premultiplyingAlpha()
        Self.context.render(image, to: target)
        return target
    }

    func setVanish(featherTop: CGFloat, line: CGFloat) {
        let bottom = min(max(line, 0), 1)
        let top = min(max(featherTop, 0), bottom)
        CATransaction.begin()
        CATransaction.setDisableActions(true)
        vanish.locations = [0, NSNumber(value: Double(top)), NSNumber(value: Double(bottom)), 1]
        CATransaction.commit()
    }

    override func layoutSubviews() {
        super.layoutSubviews()
        CATransaction.begin()
        CATransaction.setDisableActions(true)
        frameLayer.frame = bounds
        vanish.frame = bounds
        CATransaction.commit()
    }
}

// MARK: - Entrance hooks for design A's welcome page

extension View {
    /// One of the sign-in page's groups floating up during T1 (opacity 0 → 1, from 24 pt below).
    func lioSignInEntrance(_ group: LioSignInEntranceGroup) -> some View {
        modifier(LioSignInEntranceModifier(group: group))
    }

    /// The sign-in avatar: follows the head frame during T1 and fades in over p 0.50 → 0.62. Also reports its frame,
    /// which is where the head frame lands.
    func lioSignInEntranceAvatar() -> some View { modifier(LioSignInEntranceAvatarModifier()) }

    /// The language pill: hidden until the transition ends, then a 0.2 s fade in.
    func lioSignInEntranceLanguage() -> some View { modifier(LioSignInEntranceLanguageModifier()) }

    /// The email field: takes the VoiceOver focus when the page has just faded in for VoiceOver.
    func lioSignInEntranceFocus() -> some View { modifier(LioSignInEntranceFocusModifier()) }
}

private struct LioSignInEntranceFocusModifier: ViewModifier {
    @Environment(\.lioSplashFocusFirstField) private var wanted
    @AccessibilityFocusState private var focused: Bool

    func body(content: Content) -> some View {
        content
            .accessibilityFocused($focused)
            .task(id: wanted) {
                guard wanted else { return }
                // After the 0.3 s fade, so VoiceOver lands on a visible field.
                try? await Task.sleep(for: .seconds(LioSplashTimeline.reducedFade))
                focused = true
            }
    }
}

private struct LioSignInEntranceModifier: ViewModifier {
    let group: LioSignInEntranceGroup
    @Environment(\.signInEntranceProgress) private var progress

    func body(content: Content) -> some View {
        content
            .opacity(group.progress(progress))
            .offset(y: CGFloat(group.offset(progress)))
            // "Lio comes home" (SPEC §10): the same groups leave in reverse order.
            .modifier(LioHandoffExit(group: group.exit))
    }
}

private struct LioSignInEntranceAvatarModifier: ViewModifier {
    @Environment(\.signInEntranceProgress) private var progress
    @Environment(\.lioSplashHead) private var head
    @State private var frame: CGRect?

    func body(content: Content) -> some View {
        let fit = head.flatMap { head in frame.map { LioSplashLayout.fit($0, onto: head) } } ?? (1, .zero)
        content
            .scaleEffect(fit.scale)
            .offset(fit.offset)
            .opacity(progress >= 1 ? 1 : LioSplashFades.avatar(progress))
            .onGeometryChange(for: CGRect.self) { $0.frame(in: .global) } action: { frame = $0 }
            .preference(key: LioSplashAvatarFrameKey.self, value: frame)
            // SPEC §10: the pulse, then the flight to Chat's top avatar.
            .modifier(LioHandoffAvatar())
    }
}

private struct LioSignInEntranceLanguageModifier: ViewModifier {
    @Environment(\.signInEntranceProgress) private var progress

    func body(content: Content) -> some View {
        let shown = progress >= 1
        content
            .opacity(shown ? 1 : 0)
            .allowsHitTesting(shown)
            .animation(.easeIn(duration: LioSplashTimeline.languageFade), value: shown)
            // SPEC §10 does not list it: leaves with the first group, like the SOS fallback.
            .modifier(LioHandoffExit(group: .legal))
    }
}
#endif
