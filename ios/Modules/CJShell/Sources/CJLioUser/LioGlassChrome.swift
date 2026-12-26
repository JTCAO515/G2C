#if os(iOS)
import SwiftUI
import UIKit

/// The Ask Lio chrome (2026-12-07 design): the off-white page with a red and a violet glow, and one clear glass for the floating controls
/// (header circles, composer, the two tab bar pieces, the attachment menu). The glass differs only slightly from the
/// page behind it; a thin bright rim, a light blur and a soft shadow lift it.
enum LioGlassPalette {
    /// Everyday icons and text on the glass.
    static let ink = dynamic(light: 0x544459, dark: 0xEDE2F0)
    /// Unselected tab icons and labels, and placeholders. A shade deeper than the design's #6A5869: the 11pt labels
    /// must keep 4.5:1 on the glass as the iOS 26 accessibility audit measures it.
    static let muted = dynamic(light: 0x5E4D60, dark: 0xCDBDD2)
    /// The selected tab, a little darker than the rest (design #514055).
    static let selected = dynamic(light: 0x463549, dark: 0xFFFFFF)
    /// SOS. Slightly deeper than the design's #D9384D so the small "SOS" letters keep a 4.5:1 contrast on the glass.
    static let sos = dynamic(light: 0xBF2C42, dark: 0xFF7385)
    /// The thin rings around the composer's plus and microphone.
    static let ring = dynamic(light: 0x6A5869, dark: 0xCDBDD2, alpha: 0.42)
    /// The plus ring's fill while the attachment menu is open.
    static let ringActive = dynamic(light: 0xB9A2D0, dark: 0x8A73A0, alpha: 0.32)
    /// The selected-tab short line and subtle pill wash for clearer hierarchy on the thinner glass bar.
    static let selectedFill = dynamic(light: 0xFFFFFF, dark: 0xFFFFFF, alpha: 0.52, darkAlpha: 0.14)
    static let marker = Color.white
    static let markerEdge = dynamic(light: 0x6A5869, dark: 0x2A2030, alpha: 0.35)

    /// The glass's own tint: pale pink-lavender, close to the page.
    static let tint = dynamic(light: 0xF6EDF6, dark: 0x3B2E42, alpha: 0.28)
    /// The glass fill on systems without Liquid Glass, over a thin material.
    static let fill = dynamic(light: 0xF7EFF7, dark: 0x352A3B, alpha: 0.52)
    /// Reduce Transparency: an opaque fill of the same colour.
    static let solid = dynamic(light: 0xF3E8F2, dark: 0x30263A)
    static let rimTop = dynamic(light: 0xFFFFFF, dark: 0xFFFFFF, alpha: 0.9, darkAlpha: 0.28)
    static let rimBottom = dynamic(light: 0xFFFFFF, dark: 0xFFFFFF, alpha: 0.32, darkAlpha: 0.08)
    static let shadow = dynamic(light: 0x5B3F66, dark: 0x000000, alpha: 0.09, darkAlpha: 0.35)

    /// The page background (see `LioAskLioBackground`): its base, and the colour of its two glows at their fullest.
    /// Light is the warm off-white of option 6 (JT 2026-12-08); dark is D1 "deep violet night" (JT 2026-12-08). Only
    /// the colours differ between the two: the glows move the same way in both.
    static let canvasBase = dynamic(light: 0xF7F2F1, dark: 0x1A1420)
    static let canvasRedGlow = dynamic(light: 0xE0505E, dark: 0xE0505E, alpha: 0.58, darkAlpha: 0.38)
    static let canvasVioletGlow = dynamic(light: 0x9466D6, dark: 0x9466D6, alpha: 0.56, darkAlpha: 0.44)
    /// Soft vertical ambient sheen giving both appearances velvety depth without banding or losing brightness balance.
    static let canvasAmbientTop = dynamic(light: 0xFCF7FB, dark: 0x261B36, alpha: 0.22, darkAlpha: 0.20)
    static let canvasAmbientBottom = dynamic(light: 0xF2E9F3, dark: 0x130E1A, alpha: 0.14, darkAlpha: 0.24)
    /// Soft top-header fade veil tint matching the upper blush-lavender / deep-violet aurora zone.
    static let headerVeil = dynamic(light: 0xF8F2F6, dark: 0x1D1626)
    /// Subtle rose-to-lavender halo stops for the active motion portrait breathing ring (zero-shadow stroke).
    static let portraitBreathStart = dynamic(light: 0xE06B82, dark: 0xF28CA0, alpha: 0.78, darkAlpha: 0.74)
    static let portraitBreathEnd = dynamic(light: 0x9B72DC, dark: 0xB996F0, alpha: 0.78, darkAlpha: 0.80)

    private static func dynamic(light: UInt32, dark: UInt32, alpha: CGFloat = 1, darkAlpha: CGFloat? = nil) -> Color {
        Color(uiColor: UIColor { traits in
            let isDark = traits.userInterfaceStyle == .dark
            return color(isDark ? dark : light, alpha: isDark ? (darkAlpha ?? alpha) : alpha)
        })
    }

    private static func color(_ hex: UInt32, alpha: CGFloat) -> UIColor {
        UIColor(red: CGFloat((hex >> 16) & 0xFF) / 255, green: CGFloat((hex >> 8) & 0xFF) / 255,
                blue: CGFloat(hex & 0xFF) / 255, alpha: alpha)
    }
}

/// Shared geometry: the composer and the tab bar share their outer edges.
enum LioGlassMetrics {
    /// Screen edge to the composer, the tab bar and the header circles.
    static let edge: CGFloat = 29
    /// Widest the composer and the tab bar grow (iPad, landscape).
    static let maxBarWidth: CGFloat = 560
    static let headerCircle: CGFloat = 48
    static let portrait: CGFloat = 72
    /// Cushion beneath the floating chat header controls before scroll content and scroll indicators start.
    static let headerBottomSpacing: CGFloat = LioTheme.Spacing.sm
    /// Full-strength veil band below the top safe area (also extends upward across the status bar / Dynamic Island).
    static let headerVeilSolidBand: CGFloat = 48
    /// Smooth multi-stop fade band below `headerVeilSolidBand`, ending cleanly above the first message (48 + 42 = 90pt < 92pt).
    static let headerVeilFadeBand: CGFloat = 42
    static let tabHeight: CGFloat = 52
    static let askWidth: CGFloat = 64
    static let tabGap: CGFloat = 10
    /// The tab bar sits this far into the home-indicator area while keeping ≥44pt comfortable touch height.
    static let tabIntoHomeArea: CGFloat = 15
    static let composerHeight: CGFloat = 44
    static let composerToTabs: CGFloat = 12
    static let ring: CGFloat = 31
    static let ringLine: CGFloat = 0.9
    static let ringInset: CGFloat = 24
    /// Blur of the soft shadow under the selected Ask Lio portrait.
    static let portraitShadowBlur: CGFloat = 2
    /// Blur of the soft shadow under every glass surface.
    static let surfaceShadowBlur: CGFloat = 10
    /// Corner of the attachment menu's glass panel.
    static let menuCorner: CGFloat = 22
}

/// The page background (JT 2026-12-08): option 6 "left and right lights" with motion G2 "drift and breathe". A red
/// glow on the left edge and a violet glow on the right edge, each an ellipse 70% of the screen wide and 45% tall that
/// fades out by 70% of its radius. Light and dark mode share one shape and one movement; only the colours in
/// `LioGlassPalette` (`canvasBase`, `canvasRedGlow`, `canvasVioletGlow`) differ, so switching appearance changes the
/// colours and never where a glow is or how it moves.
///
/// Rendered by a single CoreAnimation `CAGradientLayer` stack at 12–15 fps (no `TimelineView`, no `GeometryReader`,
/// no SwiftUI per-frame layout). The `CADisplayLink` runs strictly on `RunLoop.Mode.default` so any scroll gesture
/// pauses updates automatically, and `LioBackgroundPlaybackController` pauses frames while typing, scrolling, or
/// occluded by a pushed page or modal sheet. Under Reduce Motion or `.background`, both glows settle halfway.
struct LioAskLioBackground: View {
    @Environment(\.accessibilityReduceMotion) private var reduceMotion
    @Environment(\.scenePhase) private var scenePhase
    @Environment(\.lioBackgroundPlayback) private var playback

    /// Where a glow is in its movement. The offset is in fractions of the screen; opacity scales the glow's colour.
    struct Pose: Equatable {
        var x: CGFloat, y: CGFloat, scale: CGFloat, opacity: Double

        static func between(_ a: Pose, _ b: Pose, _ t: CGFloat) -> Pose {
            Pose(x: a.x + (b.x - a.x) * t, y: a.y + (b.y - a.y) * t,
                 scale: a.scale + (b.scale - a.scale) * t, opacity: a.opacity + (b.opacity - a.opacity) * Double(t))
        }
    }

    /// Radial glow stop definition (shared by animated root and static pushed/sheet backdrop).
    struct GlowStop: Equatable {
        let location: Double
        let alphaFactor: CGFloat
    }

    static let glowStops: [GlowStop] = [
        GlowStop(location: 0.0, alphaFactor: 1.0),
        GlowStop(location: 0.36, alphaFactor: 0.50),
        GlowStop(location: 0.68, alphaFactor: 0.12),
        GlowStop(location: 1.0, alphaFactor: 0.0),
    ]

    /// The one movement both appearances use. Each glow eases from `from` to `to` in a half cycle and back in the next.
    enum Motion {
        /// Red, anchored on the left edge 35% down: from low, full and a little small to high, large and faint.
        static let redAnchor = UnitPoint(x: 0, y: 0.35)
        static let redFrom = Pose(x: -20 / 390, y: 220 / 844, scale: 0.9, opacity: 1)
        static let redTo = Pose(x: 60 / 390, y: -290 / 844, scale: 1.2, opacity: 0.15)
        static let redHalfCycle: TimeInterval = 4.5
        /// Violet, anchored on the right edge 68% down: the reverse, from high, large and faint to low and full.
        static let violetAnchor = UnitPoint(x: 1, y: 0.68)
        static let violetFrom = Pose(x: 20 / 390, y: -250 / 844, scale: 1.2, opacity: 0.15)
        static let violetTo = Pose(x: -60 / 390, y: 260 / 844, scale: 0.9, opacity: 1)
        static let violetHalfCycle: TimeInterval = 5.5

        /// 0 → 1 → 0 over two half cycles, easing in and out at both ends. A nil time is the resting point, 0.5.
        static func progress(_ time: TimeInterval?, halfCycle: TimeInterval) -> CGFloat {
            guard let time else { return 0.5 }
            return CGFloat((1 - cos(.pi * time / halfCycle)) / 2)
        }

        static func red(at time: TimeInterval?) -> Pose {
            .between(redFrom, redTo, progress(time, halfCycle: redHalfCycle))
        }

        static func violet(at time: TimeInterval?) -> Pose {
            .between(violetFrom, violetTo, progress(time, halfCycle: violetHalfCycle))
        }
    }

    /// 15 fps (12–15 fps range) keeps the 9 s / 11 s aurora drift silky while cutting GPU/Liquid Glass re-blur load.
    static let frameInterval: TimeInterval = 1.0 / 15.0

    static func shouldPause(reduceMotion: Bool, scenePhase: ScenePhase) -> Bool {
        // Only rest at midpoint on Reduce Motion or `.background` so transient `.inactive` overlays never jump glows.
        reduceMotion || scenePhase == .background
    }

    static func shouldPause(
        reduceMotion: Bool,
        scenePhase: ScenePhase,
        isTyping: Bool,
        isOccluded: Bool
    ) -> Bool {
        LioBackgroundPlaybackController.shouldPause(
            reduceMotion: reduceMotion,
            scenePhase: scenePhase,
            isTyping: isTyping,
            isOccluded: isOccluded
        )
    }

    var body: some View {
        let restAtMidpoint = Self.shouldPause(reduceMotion: reduceMotion, scenePhase: scenePhase)
        let paused = Self.shouldPause(
            reduceMotion: reduceMotion,
            scenePhase: scenePhase,
            isTyping: playback?.isTyping ?? false,
            isOccluded: playback?.isOccluded ?? false
        )
        LioAskLioCanvasRepresentable(paused: paused, restAtMidpoint: restAtMidpoint, playback: playback)
            .ignoresSafeArea()
            .accessibilityHidden(true)
            .allowsHitTesting(false)
    }
}

private struct LioAskLioCanvasRepresentable: UIViewRepresentable {
    let paused: Bool
    let restAtMidpoint: Bool
    let playback: LioBackgroundPlaybackController?

    func makeUIView(context: Context) -> LioAskLioCanvasUIView {
        let view = LioAskLioCanvasUIView(animated: true)
        view.playback = playback
        view.updatePlayback(paused: paused, restAtMidpoint: restAtMidpoint)
        return view
    }

    func updateUIView(_ view: LioAskLioCanvasUIView, context: Context) {
        view.playback = playback
        view.updatePlayback(paused: paused, restAtMidpoint: restAtMidpoint)
    }
}

/// Pure `CALayer` / `CAGradientLayer` implementation of the Ask Lio aurora backdrop.
/// Used once at the `LioTabContainer` root (`animated: true`, 12–15 fps `CADisplayLink` on `.default` RunLoop mode)
/// and statically (`animated: false`, zero timers) behind pushed `NavigationStack` pages and modal sheets.
final class LioAskLioCanvasUIView: UIView {
    private let animated: Bool
    weak var playback: LioBackgroundPlaybackController?
    private let redGlowLayer = CAGradientLayer()
    private let violetGlowLayer = CAGradientLayer()
    private let ambientLayer = CAGradientLayer()

    private let displayLinkBox = DisplayLinkBox()
    private var isPaused = false
    private var restAtMidpoint = false
    private var animationClock: TimeInterval = Date.timeIntervalSinceReferenceDate
    private var staticClockTime: TimeInterval?
    private var lastTickTimestamp: CFTimeInterval?
    private var lastAppliedSize: CGSize = .zero

    var isDisplayLinkRunning: Bool { displayLinkBox.isRunning }

    init(animated: Bool, staticClockTime: TimeInterval? = nil) {
        self.animated = animated
        self.staticClockTime = staticClockTime
        super.init(frame: .zero)
        isOpaque = true
        clipsToBounds = true
        isUserInteractionEnabled = false
        isAccessibilityElement = false

        configureGlowLayer(redGlowLayer)
        configureGlowLayer(violetGlowLayer)
        ambientLayer.type = .axial
        ambientLayer.startPoint = CGPoint(x: 0.5, y: 0)
        ambientLayer.endPoint = CGPoint(x: 0.5, y: 1)
        ambientLayer.locations = [0, 0.48, 1]

        layer.addSublayer(redGlowLayer)
        layer.addSublayer(violetGlowLayer)
        layer.addSublayer(ambientLayer)

        registerForTraitChanges([UITraitUserInterfaceStyle.self]) { (self: Self, _) in
            self.applyColors()
        }
        applyColors()
    }

    @available(*, unavailable)
    required init?(coder: NSCoder) { fatalError() }

    private func configureGlowLayer(_ glow: CAGradientLayer) {
        glow.type = .radial
        glow.startPoint = CGPoint(x: 0.5, y: 0.5)
        glow.endPoint = CGPoint(x: 1.0, y: 1.0)
        glow.locations = LioAskLioBackground.glowStops.map { NSNumber(value: $0.location) }
    }

    func applyStaticClock(_ time: TimeInterval?) {
        guard !animated else { return }
        staticClockTime = time
        applyPoses(time: time)
    }

    func updatePlayback(paused: Bool, restAtMidpoint: Bool) {
        guard animated else { return }
        let changed = (isPaused != paused) || (self.restAtMidpoint != restAtMidpoint)
        isPaused = paused
        self.restAtMidpoint = restAtMidpoint
        if restAtMidpoint {
            applyPoses(time: nil)
        } else if changed && !paused {
            lastTickTimestamp = nil
        }
        syncDisplayLink()
    }

    override func didMoveToWindow() {
        super.didMoveToWindow()
        if window == nil {
            displayLinkBox.stop()
            lastTickTimestamp = nil
        } else {
            applyColors()
            applyLayoutIfNeeded(force: true)
            syncDisplayLink()
        }
    }

    override func layoutSubviews() {
        super.layoutSubviews()
        applyLayoutIfNeeded(force: false)
    }

    private func applyLayoutIfNeeded(force: Bool) {
        let size = bounds.size
        guard size.width > 0, size.height > 0 else { return }
        guard force || size != lastAppliedSize else { return }
        lastAppliedSize = size

        CATransaction.begin()
        CATransaction.setDisableActions(true)
        ambientLayer.frame = bounds
        // Visual ellipse where radial alpha reaches 0 is 70% of (radiusX, radiusY) on each side:
        // diameter = 2 * 0.7 * radius = 1.4 * radius.
        let glowBounds = CGRect(x: 0, y: 0, width: size.width * 0.7 * 1.4, height: size.height * 0.45 * 1.4)
        redGlowLayer.bounds = glowBounds
        violetGlowLayer.bounds = glowBounds
        let time: TimeInterval? = animated ? (restAtMidpoint ? nil : animationClock) : staticClockTime
        applyPosesWithoutTransaction(time: time, in: size)
        CATransaction.commit()
    }

    private func applyColors() {
        let traits = traitCollection
        let base = UIColor(LioGlassPalette.canvasBase).resolvedColor(with: traits)
        let red = UIColor(LioGlassPalette.canvasRedGlow).resolvedColor(with: traits)
        let violet = UIColor(LioGlassPalette.canvasVioletGlow).resolvedColor(with: traits)
        let ambientTop = UIColor(LioGlassPalette.canvasAmbientTop).resolvedColor(with: traits)
        let ambientBottom = UIColor(LioGlassPalette.canvasAmbientBottom).resolvedColor(with: traits)

        CATransaction.begin()
        CATransaction.setDisableActions(true)
        layer.backgroundColor = base.cgColor
        redGlowLayer.colors = Self.glowCGColors(for: red)
        violetGlowLayer.colors = Self.glowCGColors(for: violet)
        ambientLayer.colors = [ambientTop.cgColor, UIColor.clear.cgColor, ambientBottom.cgColor]
        CATransaction.commit()
    }

    private static func glowCGColors(for resolved: UIColor) -> [CGColor] {
        var r: CGFloat = 0, g: CGFloat = 0, b: CGFloat = 0, a: CGFloat = 0
        resolved.getRed(&r, green: &g, blue: &b, alpha: &a)
        return LioAskLioBackground.glowStops.map { stop in
            UIColor(red: r, green: g, blue: b, alpha: a * stop.alphaFactor).cgColor
        }
    }

    private func applyPoses(time: TimeInterval?) {
        let size = bounds.size
        guard size.width > 0, size.height > 0 else { return }
        CATransaction.begin()
        CATransaction.setDisableActions(true)
        applyPosesWithoutTransaction(time: time, in: size)
        CATransaction.commit()
    }

    private func applyPosesWithoutTransaction(time: TimeInterval?, in size: CGSize) {
        if animated {
            playback?.latestClockSnapshot = time
        }
        apply(
            pose: LioAskLioBackground.Motion.red(at: time),
            anchor: LioAskLioBackground.Motion.redAnchor,
            to: redGlowLayer,
            in: size
        )
        apply(
            pose: LioAskLioBackground.Motion.violet(at: time),
            anchor: LioAskLioBackground.Motion.violetAnchor,
            to: violetGlowLayer,
            in: size
        )
    }

    private func apply(pose: LioAskLioBackground.Pose, anchor: UnitPoint, to glow: CAGradientLayer, in size: CGSize) {
        glow.position = CGPoint(
            x: (anchor.x + pose.x) * size.width,
            y: (anchor.y + pose.y) * size.height
        )
        glow.transform = CATransform3DMakeScale(pose.scale, pose.scale, 1)
        glow.opacity = Float(pose.opacity)
    }

    private func syncDisplayLink() {
        guard animated, window != nil, !isPaused, !restAtMidpoint else {
            displayLinkBox.stop()
            lastTickTimestamp = nil
            return
        }
        guard !displayLinkBox.isRunning else { return }
        let proxy = DisplayLinkProxy(owner: self)
        displayLinkBox.start(target: proxy, selector: #selector(DisplayLinkProxy.tick(_:)))
    }

    fileprivate func handleDisplayLinkTick(_ link: CADisplayLink) {
        guard animated, !isPaused, !restAtMidpoint else {
            displayLinkBox.stop()
            return
        }
        let now = link.timestamp
        if let last = lastTickTimestamp {
            let dt = now - last
            if dt < LioAskLioBackground.frameInterval - 0.002 {
                return
            }
            animationClock += min(max(dt, 0), 0.25)
        }
        lastTickTimestamp = now
        applyPoses(time: animationClock)
    }

    @MainActor
    private final class DisplayLinkProxy: NSObject {
        weak var owner: LioAskLioCanvasUIView?
        init(owner: LioAskLioCanvasUIView) { self.owner = owner }

        @objc func tick(_ link: CADisplayLink) {
            owner?.handleDisplayLinkTick(link)
        }
    }

    private final class DisplayLinkBox {
        private var link: CADisplayLink?
        @MainActor var isRunning: Bool { link != nil }

        @MainActor func start(target: AnyObject, selector: Selector) {
            stop()
            let displayLink = CADisplayLink(target: target, selector: selector)
            displayLink.preferredFrameRateRange = CAFrameRateRange(
                minimum: LioBackgroundPlaybackController.minPreferredFPS,
                maximum: LioBackgroundPlaybackController.maxPreferredFPS,
                preferred: LioBackgroundPlaybackController.preferredFPS
            )
            // `.default` mode only: UIKit enters `.tracking` while the user drags a `UIScrollView`,
            // automatically pausing background ticks during interactive scroll tracking without per-scrollView plumbing.
            displayLink.add(to: .main, forMode: .default)
            link = displayLink
        }

        @MainActor func stop() {
            link?.invalidate()
            link = nil
        }

        deinit {
            link?.invalidate()
        }
    }
}

// MARK: - Page canvas

extension EnvironmentValues {
    /// Set by the floating-tab-bar app: every page in it, not only Ask Lio, sits on the Ask Lio background (JT 2026-12-08).
    /// Pages shown anywhere else keep `paper`.
    @Entry public var lioAskLioCanvas = false
}

/// The page background: inside the tab app, tab root pages stay transparent so the single root `LioAskLioBackground`
/// shines through with zero duplicate layers; pushed `NavigationStack` pages and modal sheets use a 0-fps static
/// resting backdrop (preventing push ghosting and pausing the occluded root canvas). Outside the tab app, keeps `paper`.
struct LioPageCanvas: View {
    @Environment(\.lioAskLioCanvas) private var askLioCanvas
    @Environment(\.lioBackgroundPlayback) private var playback

    var body: some View {
        if askLioCanvas {
            LioPageCanvasBackdrop(playback: playback)
                .ignoresSafeArea()
                .accessibilityHidden(true)
                .allowsHitTesting(false)
        } else {
            LioTheme.paper.ignoresSafeArea().accessibilityHidden(true)
        }
    }
}

private struct LioPageCanvasBackdrop: UIViewRepresentable {
    let playback: LioBackgroundPlaybackController?

    func makeUIView(context: Context) -> LioPageCanvasBackdropView {
        let view = LioPageCanvasBackdropView()
        view.playback = playback
        return view
    }

    func updateUIView(_ view: LioPageCanvasBackdropView, context: Context) {
        view.playback = playback
    }
}

/// Resolves whether a `.lioPageCanvas()` site sits directly on a tab root (transparent pass-through to the single root
/// `LioAskLioBackground`) or inside a pushed destination / modal sheet (0-fps static canvas + async root occlusion pause).
final class LioPageCanvasBackdropView: UIView {
    weak var playback: LioBackgroundPlaybackController? {
        didSet {
            guard oldValue !== playback else { return }
            occlusionLease.set(playback: playback, occluding: isResolvedOccluding)
        }
    }

    private let occlusionLease = LioBackgroundOcclusionLease()
    private var isResolvedOccluding = false
    private var hasResolvedAttachment = false
    private weak var resolvedWindow: UIWindow?
    private weak var resolvedSuperview: UIView?
    private var staticCanvasView: LioAskLioCanvasUIView?
    private(set) var hierarchyResolutionCount = 0

    override init(frame: CGRect) {
        super.init(frame: frame)
        isOpaque = false
        backgroundColor = .clear
        isUserInteractionEnabled = false
        isAccessibilityElement = false
    }

    @available(*, unavailable)
    required init?(coder: NSCoder) { fatalError() }

    override func didMoveToSuperview() {
        super.didMoveToSuperview()
        hasResolvedAttachment = false
        syncBackdropModeIfNeeded()
    }

    override func willMove(toWindow newWindow: UIWindow?) {
        super.willMove(toWindow: newWindow)
        if newWindow == nil {
            isResolvedOccluding = false
            hasResolvedAttachment = false
            resolvedWindow = nil
            occlusionLease.set(playback: playback, occluding: false)
        }
    }

    override func didMoveToWindow() {
        super.didMoveToWindow()
        hasResolvedAttachment = false
        syncBackdropModeIfNeeded()
    }

    override func layoutSubviews() {
        super.layoutSubviews()
        syncBackdropModeIfNeeded()
        if let staticCanvasView, !staticCanvasView.isHidden, staticCanvasView.frame != bounds {
            staticCanvasView.frame = bounds
        }
    }

    private func syncBackdropModeIfNeeded() {
        guard window != nil else {
            isResolvedOccluding = false
            resolvedWindow = nil
            resolvedSuperview = superview
            hasResolvedAttachment = false
            occlusionLease.set(playback: playback, occluding: false)
            return
        }
        guard !hasResolvedAttachment || resolvedWindow !== window || resolvedSuperview !== superview else {
            return
        }
        hasResolvedAttachment = true
        resolvedWindow = window
        resolvedSuperview = superview
        hierarchyResolutionCount += 1

        if let tabController = Self.directTabBarController(for: self) {
            clearTabRootContainers(upTo: tabController.view)
            staticCanvasView?.isHidden = true
            isResolvedOccluding = false
            occlusionLease.set(playback: playback, occluding: false)
        } else {
            let snapshotClock = playback?.latestClockSnapshot
            let canvas = staticCanvasView ?? {
                let created = LioAskLioCanvasUIView(animated: false, staticClockTime: snapshotClock)
                created.frame = bounds
                created.autoresizingMask = [.flexibleWidth, .flexibleHeight]
                addSubview(created)
                staticCanvasView = created
                return created
            }()
            if canvas.isHidden {
                canvas.applyStaticClock(snapshotClock)
                canvas.isHidden = false
            }
            if canvas.frame != bounds {
                canvas.frame = bounds
            }
            isResolvedOccluding = true
            occlusionLease.set(playback: playback, occluding: true)
        }
    }

    private func clearTabRootContainers(upTo stopView: UIView) {
        var node: UIView? = superview
        while let current = node {
            if current.backgroundColor != .clear {
                current.backgroundColor = .clear
            }
            if current.isOpaque {
                current.isOpaque = false
            }
            if current === stopView { break }
            node = current.superview
        }
    }

    /// Returns the enclosing `UITabBarController` when `view` belongs directly to a tab's root screen
    /// (not a pushed `UINavigationController` destination and not a modally presented sheet/cover).
    private static func directTabBarController(for view: UIView) -> UITabBarController? {
        var responder: UIResponder? = view.next
        var hostVC: UIViewController?
        while let current = responder {
            if let vc = current as? UIViewController {
                hostVC = vc
                break
            }
            responder = current.next
        }
        var current = hostVC
        while let vc = current {
            if let tabController = vc as? UITabBarController {
                return tabController
            }
            if vc.presentingViewController != nil {
                return nil
            }
            if let nav = vc.parent as? UINavigationController, nav.viewControllers.first !== vc {
                return nil
            }
            current = vc.parent
        }
        return nil
    }
}

/// On `paper`, the navigation bar is `paper` too. On the Ask Lio background it is the system bar, clear at the top of the page
/// and frosted once content scrolls under it, so no flat band covers the picture.
private struct LioNavigationBarBackground: ViewModifier {
    @Environment(\.lioAskLioCanvas) private var askLioCanvas
    let alwaysVisible: Bool

    func body(content: Content) -> some View {
        content
            .toolbarBackground(askLioCanvas ? AnyShapeStyle(.bar) : AnyShapeStyle(LioTheme.paper), for: .navigationBar)
            .toolbarBackground(alwaysVisible && !askLioCanvas ? .visible : .automatic, for: .navigationBar)
    }
}

/// A `paper` patch behind a piece of text, dropped on the Ask Lio background where it would show as a block.
private struct LioPaperPatch: ViewModifier {
    @Environment(\.lioAskLioCanvas) private var askLioCanvas

    func body(content: Content) -> some View {
        content.background(askLioCanvas ? Color.clear : LioTheme.paper)
    }
}

public extension View {
    /// The page background (`LioPageCanvas`) behind a whole page.
    func lioPageCanvas() -> some View {
        background { LioPageCanvas() }
    }

    /// The navigation bar background that goes with `lioPageCanvas()`. `alwaysVisible` keeps a `paper` bar shown
    /// before anything scrolls under it; on the Ask Lio background the bar always follows the system.
    func lioNavigationBarBackground(alwaysVisible: Bool = true) -> some View {
        modifier(LioNavigationBarBackground(alwaysVisible: alwaysVisible))
    }

    func lioPaperPatch() -> some View {
        modifier(LioPaperPatch())
    }

    /// Text that would sit straight on the Ask Lio background in the middle of a page (an empty state) goes on a `surface`
    /// card there, like the rows and cards around it; on `paper` the content is left as it is.
    func lioCanvasCard() -> some View {
        modifier(LioCanvasCard())
    }
}

private struct LioCanvasCard: ViewModifier {
    @Environment(\.lioAskLioCanvas) private var askLioCanvas

    func body(content: Content) -> some View {
        if askLioCanvas {
            content
                .lioCard(RoundedRectangle(cornerRadius: LioTheme.Radius.card, style: .continuous))
                .padding(.horizontal, LioTheme.Spacing.md)
        } else {
            content
        }
    }
}

/// A list or card-group section title. Uses `LioTheme.ink` so contrast stays WCAG AA/AAA on both
/// `paper` (avoiding system `.secondary` at 3.4:1) and the glowing Ask Lio canvas (avoiding
/// `LioGlassPalette.ink` dipping below 4.5:1 on peak light glows).
struct LioSectionHeader: View {
    let title: String

    init(_ title: String) { self.title = title }

    var body: some View {
        Text(title)
            .font(.subheadline.weight(.semibold))
            .foregroundStyle(LioTheme.ink)
            .textCase(nil)
            .multilineTextAlignment(.leading)
            .fixedSize(horizontal: false, vertical: true)
            .accessibilityAddTraits(.isHeader)
    }
}

/// The transparent Lio head (2026-11-25 master), with no circle behind it.
struct LioHeadImage: View {
    let size: CGFloat

    var body: some View {
        Image("LioHead", bundle: .module)
            .resizable()
            .scaledToFit()
            .frame(width: size, height: size)
            .accessibilityHidden(true)
    }
}

/// A fixed design size that still follows Dynamic Type, relative to a text style.
private struct LioScaledSystemFont: ViewModifier {
    @ScaledMetric private var size: CGFloat
    let weight: Font.Weight

    init(size: CGFloat, weight: Font.Weight, relativeTo style: Font.TextStyle) {
        _size = ScaledMetric(wrappedValue: size, relativeTo: style)
        self.weight = weight
    }

    func body(content: Content) -> some View {
        content.font(.system(size: size, weight: weight))
    }
}

extension View {
    func lioScaledFont(_ size: CGFloat, weight: Font.Weight = .regular, relativeTo style: Font.TextStyle = .body) -> some View {
        modifier(LioScaledSystemFont(size: size, weight: weight, relativeTo: style))
    }
}

// MARK: - Tab bar visibility

/// Pages that need the whole screen (show cards, SOS) hide the floating tab bar while they are shown.
@MainActor @Observable
final class LioTabBarVisibility {
    private(set) var hiders: Set<UUID> = []
    var hidden: Bool { !hiders.isEmpty }

    func hide(_ id: UUID) { hiders.insert(id) }
    func show(_ id: UUID) { hiders.remove(id) }
}

extension EnvironmentValues {
    @Entry var lioTabBarVisibility: LioTabBarVisibility?
}

private struct LioHidesTabBar: ViewModifier {
    @Environment(\.lioTabBarVisibility) private var visibility
    @State private var id = UUID()

    func body(content: Content) -> some View {
        content
            .toolbar(.hidden, for: .tabBar)
            .onAppear { visibility?.hide(id) }
            .onDisappear { visibility?.show(id) }
    }
}

extension View {
    /// Hides the floating tab bar while this page is on screen.
    func lioHidesTabBar() -> some View { modifier(LioHidesTabBar()) }
}

// MARK: - Floating tab bar

/// A tab's caption. Like a system tab item, each tab is one accessibility element: the button carries the name and
/// the large content viewer, so the caption is drawn rather than exposed as a second text node. It follows Dynamic
/// Type up to the bar's cap and shrinks a little rather than wrap.
private struct LioTabCaption: View {
    let title: String
    let selected: Bool
    let color: Color
    @ScaledMetric(relativeTo: .caption2) private var size: CGFloat = 11

    var body: some View {
        Canvas { context, canvas in
            var text = context.resolve(Text(title).font(.system(size: size, weight: selected ? .semibold : .medium)))
            text.shading = .color(color)
            let measured = text.measure(in: CGSize(width: .greatestFiniteMagnitude, height: canvas.height))
            let scale = measured.width > canvas.width ? max(canvas.width / measured.width, 0.75) : 1
            context.translateBy(x: canvas.width / 2, y: canvas.height / 2)
            context.scaleBy(x: scale, y: scale)
            context.draw(text, at: .zero, anchor: .center)
        }
        .frame(height: max(13, size * 1.2))
        .padding(.horizontal, 2)
        .accessibilityHidden(true)
    }
}

/// Observable model bridged into `LioTabBarHost`'s single `UIHostingController` so `LioFloatingTabBar`
/// observes `router` and chrome props directly without overwriting `hosting.rootView` on every parent update.
@MainActor @Observable
final class LioTabBarModel {
    var router: LioRouter
    var language: LioLanguage
    var toolsShown: Bool
    var isVisible: Bool
    var handoff: LioHandoffFrame?
    @ObservationIgnored var haptics: LioHaptics
    @ObservationIgnored var reselect: (LioTab) -> Void

    init(
        router: LioRouter,
        language: LioLanguage,
        toolsShown: Bool,
        isVisible: Bool,
        handoff: LioHandoffFrame?,
        haptics: LioHaptics,
        reselect: @escaping (LioTab) -> Void
    ) {
        self.router = router
        self.language = language
        self.toolsShown = toolsShown
        self.isVisible = isVisible
        self.handoff = handoff
        self.haptics = haptics
        self.reselect = reselect
    }
}

/// Hosts the floating bar in a UIKit view with the tab bar trait, so VoiceOver and UI tests find it as a tab bar
/// (`app.tabBars`), as they did the system one. The hosting view takes no safe area: the bar is placed by its parent.
/// Never overwrites `hosting.rootView` in `updateUIView`; `LioFloatingTabBar` observes `@Observable` `router` and `model`.
struct LioTabBarHost: UIViewRepresentable {
    let router: LioRouter
    let language: LioLanguage
    let toolsShown: Bool
    let isVisible: Bool
    let reselect: (LioTab) -> Void
    /// The sign-in hand-off's clock (SPEC §10) and haptics driver. The bar lives in its own hosting controller,
    /// which does not inherit SwiftUI's environment, so both are handed over explicitly.
    @Environment(\.lioHandoffFrame) private var handoff
    @Environment(\.lioHaptics) private var haptics

    func makeUIView(context: Context) -> Container {
        let model = LioTabBarModel(
            router: router,
            language: language,
            toolsShown: toolsShown,
            isVisible: isVisible,
            handoff: handoff,
            haptics: haptics,
            reselect: reselect
        )
        let container = Container(model: model)
        container.applyVisibility(isVisible)
        return container
    }

    func updateUIView(_ view: Container, context: Context) {
        view.update(
            router: router,
            language: language,
            toolsShown: toolsShown,
            isVisible: isVisible,
            handoff: handoff,
            haptics: haptics,
            reselect: reselect
        )
    }

    func sizeThatFits(_ proposal: ProposedViewSize, uiView: Container, context: Context) -> CGSize? {
        CGSize(width: proposal.width ?? LioGlassMetrics.maxBarWidth, height: LioGlassMetrics.tabHeight)
    }

    /// An empty, transparent `UITabBar`: it draws nothing itself and only gives the hosted bar its tab bar role.
    final class Container: UITabBar {
        let model: LioTabBarModel
        let hosting: UIHostingController<LioFloatingTabBar>

        init(model: LioTabBarModel) {
            self.model = model
            hosting = UIHostingController(rootView: LioFloatingTabBar(model: model))
            super.init(frame: .zero)
            hosting.safeAreaRegions = []
            hosting.view.backgroundColor = .clear
            hosting.view.translatesAutoresizingMaskIntoConstraints = false
            addSubview(hosting.view)
            NSLayoutConstraint.activate([
                hosting.view.leadingAnchor.constraint(equalTo: leadingAnchor),
                hosting.view.trailingAnchor.constraint(equalTo: trailingAnchor),
                hosting.view.topAnchor.constraint(equalTo: topAnchor),
                hosting.view.bottomAnchor.constraint(equalTo: bottomAnchor),
            ])
            let clear = UITabBarAppearance()
            clear.configureWithTransparentBackground()
            clear.shadowColor = .clear
            clear.backgroundEffect = nil
            standardAppearance = clear
            scrollEdgeAppearance = clear
            items = []
            backgroundColor = .clear
            isAccessibilityElement = false
            accessibilityIdentifier = "lio.tabBar"
        }

        func update(
            router: LioRouter,
            language: LioLanguage,
            toolsShown: Bool,
            isVisible: Bool,
            handoff: LioHandoffFrame?,
            haptics: LioHaptics,
            reselect: @escaping (LioTab) -> Void
        ) {
            if model.router !== router { model.router = router }
            if model.language != language { model.language = language }
            if model.toolsShown != toolsShown { model.toolsShown = toolsShown }
            if model.isVisible != isVisible { model.isVisible = isVisible }
            if model.handoff != handoff { model.handoff = handoff }
            model.haptics = haptics
            model.reselect = reselect
            applyVisibility(isVisible)
        }

        func applyVisibility(_ isVisible: Bool) {
            if isHidden != !isVisible {
                isHidden = !isVisible
            }
            if isUserInteractionEnabled != isVisible {
                isUserInteractionEnabled = isVisible
            }
            if hosting.view.isUserInteractionEnabled != isVisible {
                hosting.view.isUserInteractionEnabled = isVisible
            }
            if accessibilityElementsHidden != !isVisible {
                accessibilityElementsHidden = !isVisible
            }
        }

        override var accessibilityElements: [Any]? {
            get { accessibilityElementsHidden ? [] : [hosting.view as Any] }
            set {}
        }

        override func sizeThatFits(_ size: CGSize) -> CGSize {
            CGSize(width: size.width, height: LioGlassMetrics.tabHeight)
        }

        @available(*, unavailable)
        required init?(coder: NSCoder) { fatalError() }

        override func didMoveToWindow() {
            super.didMoveToWindow()
            // Keep the hosting controller attached for the lifetime of `LioTabContainer`; keyboard show/hide
            // hides the bar via opacity/hit-testing instead of tearing down and rebuilding this controller.
            guard window != nil else {
                if hosting.parent != nil {
                    hosting.willMove(toParent: nil)
                    hosting.removeFromParent()
                }
                return
            }
            guard hosting.parent == nil, let parent = nearestController else { return }
            parent.addChild(hosting)
            hosting.didMove(toParent: parent)
        }

        private var nearestController: UIViewController? {
            var responder: UIResponder? = next
            while let current = responder {
                if let controller = current as? UIViewController { return controller }
                responder = current.next
            }
            return nil
        }
    }
}

/// Trips, Toolkit and Me in one slim glass pill, Lio in a companion pill on the right. Both are 52pt high
/// (≥44pt touch target); observes `@Observable` `router` directly, switches `router.tab` instantaneously with
/// `Transaction(disablesAnimations: true)`, and animates only the local sliding capsule pill (`0.22s` spring).
struct LioFloatingTabBar: View {
    let model: LioTabBarModel

    @Environment(\.accessibilityReduceMotion) private var reduceMotion
    @Environment(\.accessibilityReduceTransparency) private var reduceTransparency
    @Environment(\.scenePhase) private var scenePhase
    @Namespace private var tabNamespace
    @State private var indicatorTab: LioTab
    @State private var iconBounceCounts: [LioTab: Int] = [:]
    @State private var haloExpanded = false
    @State private var haloTask: Task<Void, Never>?

    init(model: LioTabBarModel) {
        self.model = model
        _indicatorTab = State(initialValue: model.router.tab)
    }

    private var selectedTab: LioTab { model.router.tab }

    var body: some View {
        let breathingActive = LioFloatingTabBarMotion.shouldBreatheHalo(
            selected: selectedTab == .chat,
            reduceMotion: reduceMotion,
            isAppActive: scenePhase == .active && model.isVisible
        )
        HStack(spacing: LioGlassMetrics.tabGap) {
            HStack(spacing: 2) {
                item(.trips, title: LioTabCopy.title(.trips, language: model.language), symbol: LioTabCopy.symbol(.trips))
                if model.toolsShown {
                    item(.tools, title: LioTabCopy.title(.tools, language: model.language), symbol: LioTabCopy.symbol(.tools))
                }
                item(.me, title: LioTabCopy.title(.me, language: model.language), symbol: LioTabCopy.symbol(.me))
            }
            .padding(.horizontal, 4)
            .frame(maxWidth: .infinity)
            .frame(height: LioGlassMetrics.tabHeight)
            .lioFloatingSurface(Capsule(), interactive: true, style: .clear)
            .lioHandoffEntrance(.tabBar)
            lioPill(breathingActive: breathingActive)
                .frame(width: LioGlassMetrics.askWidth, height: LioGlassMetrics.tabHeight)
                .lioFloatingSurface(Capsule(), interactive: true, style: .clear)
                .lioHandoffEntrance(.askLio)
        }
        .lioFloatingGroup()
        .dynamicTypeSize(...DynamicTypeSize.xxLarge)
        .environment(\.lioHandoffFrame, model.handoff)
        .onAppear {
            if indicatorTab != selectedTab { indicatorTab = selectedTab }
            syncHalo(active: breathingActive)
        }
        .onChange(of: selectedTab) { _, newTab in
            guard indicatorTab != newTab else { return }
            withAnimation(LioFloatingTabBarMotion.selectionAnimation(reduceMotion: reduceMotion)) {
                indicatorTab = newTab
            }
        }
        .onChange(of: breathingActive) { _, active in syncHalo(active: active) }
        .onDisappear {
            haloTask?.cancel()
            haloTask = nil
        }
    }

    private func syncHalo(active: Bool) {
        haloTask?.cancel()
        haloTask = nil
        var reset = Transaction()
        reset.disablesAnimations = true
        withTransaction(reset) { haloExpanded = false }
        guard active else { return }
        haloTask = Task { @MainActor in
            await Task.yield()
            guard !Task.isCancelled,
                  LioFloatingTabBarMotion.shouldBreatheHalo(
                      selected: selectedTab == .chat,
                      reduceMotion: reduceMotion,
                      isAppActive: scenePhase == .active && model.isVisible
                  ) else { return }
            withAnimation(LioFloatingTabBarMotion.haloBreathing) {
                haloExpanded = true
            }
        }
    }

    private func select(_ tab: LioTab) {
        model.haptics.play(.selection)
        if !reduceMotion {
            iconBounceCounts[tab, default: 0] += 1
        }
        guard model.router.tab != tab else { return model.reselect(tab) }
        // Instant `router.tab` flip so `TabView` never inherits spring animation lag;
        // only the local `indicatorTab` capsule glides with the 0.22s spring.
        withTransaction(LioFloatingTabBarMotion.instantTabTransaction()) {
            model.router.tab = tab
        }
        withAnimation(LioFloatingTabBarMotion.selectionAnimation(reduceMotion: reduceMotion)) {
            indicatorTab = tab
        }
    }

    @ViewBuilder
    private func selectedPillSurface(horizontalInset: CGFloat = 0) -> some View {
        Capsule()
            .fill(reduceTransparency ? LioTheme.surface : LioGlassPalette.selectedFill)
            .shadow(
                color: reduceTransparency ? .clear : LioGlassPalette.shadow.opacity(0.65),
                radius: LioFloatingTabBarMotion.activeShadowBlur,
                y: 1
            )
            .overlay {
                Capsule()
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
                        lineWidth: LioFloatingTabBarMotion.activeRimWidth
                    )
            }
            .padding(.vertical, 4)
            .padding(.horizontal, horizontalInset)
            .allowsHitTesting(false)
            .accessibilityHidden(true)
    }

    @ViewBuilder
    private var activeTabCapsule: some View {
        let capsule = selectedPillSurface()

        if LioFloatingTabBarMotion.usesMatchedGeometry(reduceMotion: reduceMotion) {
            capsule.matchedGeometryEffect(id: LioFloatingTabBarMotion.activePillID, in: tabNamespace)
        } else {
            capsule
        }
    }

    @ViewBuilder
    private func tabSymbol(_ symbol: String, tab: LioTab, selected: Bool) -> some View {
        let image = Image(systemName: symbol)
            .font(.system(size: 19, weight: selected ? .semibold : .regular))
            .accessibilityHidden(true)
            .frame(height: 22)
            .padding(.top, 5)
        if reduceMotion {
            image
        } else {
            image.symbolEffect(.bounce.byLayer, value: iconBounceCounts[tab, default: 0])
        }
    }

    private func item(_ tab: LioTab, title: String, symbol: String) -> some View {
        let selected = selectedTab == tab
        let pillSelected = indicatorTab == tab
        let color = selected ? LioGlassPalette.selected : LioGlassPalette.muted
        return Button { select(tab) } label: {
            VStack(spacing: 0) {
                tabSymbol(symbol, tab: tab, selected: selected)
                LioTabCaption(title: title, selected: selected, color: color)
                    .padding(.top, 1)
                Capsule()
                    .fill(LioGlassPalette.marker)
                    .overlay { Capsule().stroke(LioGlassPalette.markerEdge, lineWidth: 0.5) }
                    .frame(width: 16, height: 1.7)
                    .padding(.top, 2)
                    .opacity(selected ? 1 : 0)
                Spacer(minLength: 0)
            }
            .foregroundStyle(color)
            .frame(maxWidth: .infinity, minHeight: 44, maxHeight: .infinity)
            .background {
                if pillSelected {
                    activeTabCapsule
                }
            }
            .contentShape(Rectangle())
        }
        .buttonStyle(LioTabPressPrepareStyle { model.haptics.prepare(.selection) })
        .accessibilityLabel(title)
        .accessibilityAddTraits(selected ? .isSelected : [])
        .accessibilityShowsLargeContentViewer()
        .accessibilityIdentifier(LioTabCopy.identifier(tab))
    }

    private func lioPill(breathingActive: Bool) -> some View {
        let selected = selectedTab == .chat
        let pillSelected = indicatorTab == .chat
        let title = LioTabCopy.title(.chat, language: model.language)
        let haloScale = breathingActive && haloExpanded
            ? LioFloatingTabBarMotion.haloPeakScale
            : LioFloatingTabBarMotion.haloRestingScale
        let haloOpacity = selected
            ? (breathingActive && haloExpanded
                ? LioFloatingTabBarMotion.haloPeakOpacity
                : LioFloatingTabBarMotion.haloRestingOpacity)
            : 0
        return Button { select(.chat) } label: {
            VStack(spacing: 0) {
                LioPortrait(size: 28)
                    .scaleEffect(haloScale)
                    .overlay {
                        Circle()
                            .stroke(Color.white, lineWidth: 2)
                            .opacity(selected ? 1 : 0)
                    }
                    .background {
                        Circle()
                            .stroke(LioGlassPalette.rimTop, lineWidth: 1.5)
                            .scaleEffect(haloScale * 1.12)
                            .opacity(haloOpacity)
                            .id(breathingActive)
                            .allowsHitTesting(false)
                            .accessibilityHidden(true)
                    }
                    .shadow(color: LioGlassPalette.shadow.opacity(selected ? 1 : 0), radius: LioGlassMetrics.portraitShadowBlur, y: 1)
                    .frame(height: 28)
                    .padding(.top, 4)
                LioTabCaption(title: title, selected: selected,
                              color: selected ? LioGlassPalette.selected : LioGlassPalette.muted)
                    .padding(.top, 1)
                Spacer(minLength: 0)
            }
            .foregroundStyle(selected ? LioGlassPalette.selected : LioGlassPalette.muted)
            .frame(maxWidth: .infinity, minHeight: 44, maxHeight: .infinity)
            .background {
                if pillSelected {
                    selectedPillSurface(horizontalInset: 4)
                }
            }
            .contentShape(Rectangle())
        }
        .buttonStyle(LioTabPressPrepareStyle { model.haptics.prepare(.selection) })
        .accessibilityLabel(title)
        .accessibilityAddTraits(selected ? .isSelected : [])
        .accessibilityShowsLargeContentViewer()
        .accessibilityIdentifier(LioTabCopy.identifier(.chat))
    }
}

private struct LioTabPressPrepareStyle: ButtonStyle {
    let onPressDown: () -> Void

    func makeBody(configuration: Configuration) -> some View {
        configuration.label
            .onChange(of: configuration.isPressed) { wasPressed, isPressed in
                if !wasPressed, isPressed { onPressDown() }
            }
    }
}
#endif
