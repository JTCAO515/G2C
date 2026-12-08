#if os(iOS)
import SwiftUI
import UIKit

// "Lio comes home" (SPEC §10, #2552). The root keeps the sign-in page on top of the newly mounted Chat for about
// 1.9 s: the page's groups leave, the real sign-in avatar flies to Chat's top avatar, and a growing circle is cut out
// of the page's photo wall and groups so Chat shows through underneath. Everything reads one clock, `lioHandoffTime`.

extension EnvironmentValues {
    @Entry var lioSignInHandoff: LioSignInHandoff? = nil
    /// nil unless the hand-off is playing.
    @Entry var lioHandoffFrame: LioHandoffFrame? = nil
}

// MARK: - Root, page and Chat layers

extension View {
    /// On the root holding both the sign-in page and Chat: arms the page, starts the hand-off once `signedIn`
    /// turns true, keeps the global SOS fallback in step and (DEBUG) shows the `lio.signin.handoff` probe.
    public func lioSignInHandoff(_ handoff: LioSignInHandoff, signedIn: Bool, ceremony: Bool) -> some View {
        modifier(LioSignInHandoffRoot(handoff: handoff, signedIn: signedIn, ceremony: ceremony))
    }

    /// On the sign-in page while it may hand over.
    public func lioSignInHandoffPage(_ handoff: LioSignInHandoff) -> some View {
        modifier(LioSignInHandoffPage(handoff: handoff))
    }

    /// On Chat (the signed-in home) while it may be handed to.
    public func lioSignInHandoffChat(_ handoff: LioSignInHandoff) -> some View {
        modifier(LioSignInHandoffChat(handoff: handoff))
    }
}

private struct LioSignInHandoffRoot: ViewModifier {
    let handoff: LioSignInHandoff
    let signedIn: Bool
    let ceremony: Bool
    @Environment(\.accessibilityReduceMotion) private var reduceMotion
    @Environment(\.accessibilityVoiceOverEnabled) private var voiceOver

    func body(content: Content) -> some View {
        content
            .environment(\.lioSignInHandoff, handoff.enabled ? handoff : nil)
            .onChange(of: signedIn) { _, now in
                guard now else { return }
                handoff.begin(reduceMotion: reduceMotion, voiceOver: voiceOver, ceremony: ceremony)
            }
            .overlay(alignment: .bottomLeading) { probe }
    }

    @ViewBuilder private var probe: some View {
        #if DEBUG
        if !handoff.trail.isEmpty, ProcessInfo.processInfo.arguments.contains("--lio-signin-a-probe") {
            Color.clear.frame(width: 1, height: 1)
                .accessibilityElement()
                .accessibilityLabel("handoff")
                .accessibilityIdentifier("lio.signin.handoff")
                .accessibilityValue(handoff.trail.map(\.rawValue).joined(separator: ">"))
                .allowsHitTesting(false)
        }
        #endif
    }
}

private struct LioSignInHandoffPage: ViewModifier {
    let handoff: LioSignInHandoff

    func body(content: Content) -> some View {
        let playing = handoff.playing
        TimelineView(.animation(minimumInterval: nil, paused: !playing || handoff.mode != .full)) { context in
            let t = handoff.time(at: context.date)
            let hidesChrome = (t ?? 0) >= LioSignInHandoffTimeline.t0 || handoff.mode == .fade && playing
            content
                .environment(\.lioHandoffFrame, t.map(handoff.frame(at:)))
                // The global SOS fallback leaves with the first group (SPEC §10); Chat brings its own. Transformed,
                // not set, so the splash's own value from inside the page still gets through otherwise.
                .transformPreference(LioSplashChromeKey.self) { chrome in
                    if hidesChrome { chrome = LioSplashChrome(hidden: true, reveal: LioHandoffExitGroup.length) }
                }
        }
        // Fade mode: the whole page goes in 0.3 s, over Chat.
        .opacity(handoff.mode == .fade && playing ? 0 : 1)
        .animation(handoff.mode == .fade ? .easeOut(duration: LioSignInHandoffTimeline.fade) : nil,
                   value: playing)
        .allowsHitTesting(!playing)
        .accessibilityHidden(playing)
        // No taps get through to Chat while the page is on top of it.
        .overlay { if playing { Color.clear.contentShape(Rectangle()).accessibilityHidden(true) } }
    }
}

private struct LioSignInHandoffChat: ViewModifier {
    let handoff: LioSignInHandoff

    func body(content: Content) -> some View {
        let playing = handoff.playing
        TimelineView(.animation(minimumInterval: nil, paused: !playing || handoff.mode != .full)) { context in
            content.environment(\.lioHandoffFrame, handoff.time(at: context.date).map(handoff.frame(at:)))
        }
        .environment(\.lioSignInHandoff, handoff.enabled ? handoff : nil)
        .disabled(playing)
    }
}

// MARK: - The cut-out circle

private struct LioHandoffHole: ViewModifier {
    @Environment(\.lioHandoffFrame) private var frame

    func body(content: Content) -> some View {
        if let frame, frame.full, let hole = frame.hole, frame.radius > 0 {
            content.mask {
                GeometryReader { proxy in
                    let origin = proxy.frame(in: .global).origin
                    let centre = UnitPoint(x: (hole.x - origin.x) / max(proxy.size.width, 1),
                                           y: (hole.y - origin.y) / max(proxy.size.height, 1))
                    let inner = max(0, frame.radius - LioSignInHandoffTimeline.feather) / frame.radius
                    Rectangle()
                        .overlay {
                            RadialGradient(stops: [.init(color: .black, location: 0),
                                                   .init(color: .black, location: inner),
                                                   .init(color: .clear, location: 1)],
                                           center: centre, startRadius: .zero, endRadius: frame.radius)
                                .blendMode(.destinationOut)
                        }
                        .compositingGroup()
                }
            }
        } else {
            content
        }
    }
}

extension View {
    /// Cuts the hand-off's circle out of this part of the sign-in page.
    func lioHandoffHole() -> some View { modifier(LioHandoffHole()) }
}

// MARK: - Sign-in page hooks (through the splash's entrance modifiers)

/// A group of the sign-in page leaving: opacity 1 → 0 and 20 pt down, easeInCubic (SPEC §10).
struct LioHandoffExit: ViewModifier {
    let group: LioHandoffExitGroup
    @Environment(\.lioHandoffFrame) private var frame

    func body(content: Content) -> some View {
        let e = frame.flatMap { $0.full ? group.progress($0.t) : nil } ?? 0
        content
            .opacity(1 - e)
            .offset(y: LioHandoffExitGroup.drop * CGFloat(e))
            .lioHandoffHole()
    }
}

/// The sign-in avatar: reports its box while the page is up; during the hand-off pulses, then flies to Chat's top
/// avatar and fades out as Chat's own fades in.
struct LioHandoffAvatar: ViewModifier {
    @Environment(\.lioSignInHandoff) private var handoff
    @Environment(\.lioHandoffFrame) private var frame

    func body(content: Content) -> some View {
        let full = frame?.full == true
        let pulse = full ? LioSignInHandoffTimeline.pulse(frame!.t) : 1
        let fly = flight
        content
            .onGeometryChange(for: CGRect.self) { $0.frame(in: .global) } action: { box in
                if handoff?.playing != true { handoff?.source = box }
            }
            .onAppear { handoff?.welcome(shown: true) }
            .onDisappear { handoff?.welcome(shown: false) }
            .scaleEffect(pulse * fly.scale)
            .offset(fly.offset)
            .opacity(full ? 1 - LioSignInHandoffTimeline.handover(frame!.t) : 1)
    }

    private var flight: (scale: CGFloat, offset: CGSize) {
        guard let frame, frame.full, let source = frame.source, let box = frame.box, source.width > 0 else {
            return (1, .zero)
        }
        return (box.width / source.width, CGSize(width: box.midX - source.midX, height: box.midY - source.midY))
    }
}

extension LioHandoffFrame {
    /// Lio is happy from S until the eyes go back at T0 + 0.15; the float settles over T0 → T0 + 0.4.
    var face: LioSignInAFace? {
        guard full else { return nil }
        return LioSignInAExpressions.shownFace(privacy: false, blinking: false,
                                               mood: t < LioSignInHandoffTimeline.eyesBack ? .happy : nil)
    }
    var float: CGFloat { full ? CGFloat(LioSignInHandoffTimeline.float(t)) : 1 }
}

// MARK: - Chat hooks

extension View {
    /// One of Chat's elements coming in from Tc (SPEC §10 table).
    func lioHandoffEntrance(_ element: LioHandoffChatElement?) -> some View {
        modifier(LioHandoffEntranceModifier(element: element))
    }

    /// Chat's top avatar: where the sign-in avatar lands; fades in as the flown one fades out.
    func lioHandoffTarget() -> some View { modifier(LioHandoffTargetModifier()) }

    /// Chat's greeting: takes the VoiceOver focus after the fade (SPEC §10).
    func lioHandoffFocus() -> some View { modifier(LioHandoffFocusModifier()) }
}

private struct LioHandoffEntranceModifier: ViewModifier {
    let element: LioHandoffChatElement?
    @Environment(\.lioHandoffFrame) private var frame

    func body(content: Content) -> some View {
        let e = frame.flatMap { frame in element.flatMap { frame.full ? $0.progress(frame.t) : nil } } ?? 1
        let rise = element?.rise ?? 0
        content
            .opacity(e)
            .offset(y: rise * CGFloat(1 - e))
    }
}

private struct LioHandoffTargetModifier: ViewModifier {
    @Environment(\.lioSignInHandoff) private var handoff
    @Environment(\.lioHandoffFrame) private var frame

    func body(content: Content) -> some View {
        content
            .onGeometryChange(for: CGRect.self) { $0.frame(in: .global) } action: { box in
                if handoff?.target != box { handoff?.target = box }
            }
            .opacity(frame.map { $0.full ? LioSignInHandoffTimeline.handover($0.t) : 1 } ?? 1)
    }
}

private struct LioHandoffFocusModifier: ViewModifier {
    @Environment(\.lioSignInHandoff) private var handoff
    @AccessibilityFocusState private var focused: Bool

    func body(content: Content) -> some View {
        content
            .accessibilityFocused($focused)
            .task(id: handoff?.state) {
                guard handoff?.state == .done, handoff?.mode == .fade else { return }
                focused = true
            }
    }
}

/// The native tab bar comes in with the table's `tabBar` row: UIKit, so its alpha and position are set directly.
struct LioHandoffTabBar: UIViewRepresentable {
    let progress: Double?

    func makeUIView(context: Context) -> Anchor { Anchor() }
    func updateUIView(_ view: Anchor, context: Context) { view.apply(progress) }

    final class Anchor: UIView {
        init() {
            super.init(frame: .zero)
            isAccessibilityElement = false
            isUserInteractionEnabled = false
        }
        @available(*, unavailable)
        required init?(coder: NSCoder) { fatalError() }

        /// The latest progress: SwiftUI updates the view only when it changes, and the bar holds at 0 for most of the
        /// hand-off, so the first value (often before the view is in a window) is applied again once it is.
        private var progress: Double?
        /// Whether this anchor changed the bar, so a Chat that never hands over leaves it alone.
        private var touched = false

        override func didMoveToWindow() {
            super.didMoveToWindow()
            apply(progress)
        }

        func apply(_ progress: Double?) {
            self.progress = progress
            guard progress != nil || touched, let bar = tabBar else { return }
            touched = progress != nil
            let e = CGFloat(progress ?? 1)
            bar.alpha = e
            bar.transform = e >= 1 ? .identity
                : CGAffineTransform(translationX: 0, y: LioHandoffChatElement.tabBar.rise * (1 - e))
        }

        private var tabBar: UITabBar? {
            var responder: UIResponder? = self
            while let current = responder {
                if let tabs = current as? UITabBarController { return tabs.tabBar }
                if let controller = current as? UIViewController, let tabs = controller.tabBarController {
                    return tabs.tabBar
                }
                responder = current.next
            }
            return nil
        }
    }
}

/// Reads the clock for the tab bar.
struct LioHandoffTabBarHook: View {
    @Environment(\.lioHandoffFrame) private var frame

    var body: some View {
        LioHandoffTabBar(progress: frame.flatMap { $0.full ? LioHandoffChatElement.tabBar.progress($0.t) : nil })
            .frame(width: 0, height: 0)
            .accessibilityHidden(true)
    }
}
#endif

#if os(iOS)
// MARK: - "Signing in" on the welcome page's Sign in button (SPEC §10)

enum LioSignInABusy {
    /// Pressed: 0.97 and a darker red, over 0.14 s.
    static let pressedScale: CGFloat = 0.97
    static let pressedColour: UInt32 = 0xA52A21
    static let press = 0.14
    /// The spinner: 18 pt across, 2.2 pt line, a 27 % white ring under a 100° white arc, 1.25 turns a second.
    static let spinner: CGFloat = 18
    static let line: CGFloat = 2.2
    static let ring = 0.27
    static let arc = 100.0
    static let turns = 1.25

    static func title(_ l: LioLanguage) -> String { l.text("Signing in…", "登录中…") }
}

extension EnvironmentValues {
    @Entry var lioSignInAPrimaryPressed: Bool = false
}

/// Design A's primary buttons. `pressable` (the welcome page's Sign in): pressed, it shrinks to 0.97 and turns
/// `#A52A21`; otherwise the same press as `LioSignInPressStyle`.
struct LioSignInAPrimaryPressStyle: ButtonStyle {
    let pressable: Bool

    func makeBody(configuration: Configuration) -> some View {
        if pressable {
            LioSignInAPrimaryPressed(configuration: configuration)
        } else {
            LioSignInPressStyle().makeBody(configuration: configuration)
        }
    }
}

private struct LioSignInAPrimaryPressed: View {
    let configuration: ButtonStyleConfiguration
    @Environment(\.isEnabled) private var isEnabled

    var body: some View {
        let pressed = configuration.isPressed && isEnabled
        configuration.label
            .environment(\.lioSignInAPrimaryPressed, pressed)
            .scaleEffect(pressed ? LioSignInABusy.pressedScale : 1)
            .animation(.easeOut(duration: LioSignInABusy.press), value: pressed)
    }
}

/// The primary button's rounded fill: its red, darker while the welcome page's Sign in is pressed.
struct LioSignInAPrimaryFill: View {
    let alpha: Double
    let pressable: Bool
    @Environment(\.lioSignInAPrimaryPressed) private var pressed

    var body: some View {
        RoundedRectangle(cornerRadius: LioSignInAMetrics.fieldRadius, style: .continuous)
            .fill(LioSignInAPalette.color(pressable && pressed ? LioSignInABusy.pressedColour : LioSignInAColors.primary,
                                          alpha))
    }
}

struct LioSignInASpinner: View {
    var body: some View {
        TimelineView(.animation) { context in
            let turn = context.date.timeIntervalSinceReferenceDate * LioSignInABusy.turns
            ZStack {
                Circle().stroke(LioSignInAPalette.white(LioSignInABusy.ring), lineWidth: LioSignInABusy.line)
                Circle()
                    .trim(from: 0, to: LioSignInABusy.arc / 360)
                    .stroke(LioSignInAPalette.white(1), style: StrokeStyle(lineWidth: LioSignInABusy.line, lineCap: .round))
                    .rotationEffect(.degrees(turn.truncatingRemainder(dividingBy: 1) * 360))
            }
        }
        .frame(width: LioSignInABusy.spinner, height: LioSignInABusy.spinner)
        .accessibilityHidden(true)
    }
}
#endif

#if os(iOS)
// MARK: - A see-through navigation stack

/// The sign-in page sits in a NavigationStack, whose UIKit views paint an opaque system background under the page.
/// While the hand-off cuts its circle, those views are made clear so Chat shows through (iOS 17 has no
/// `containerBackground(_:for: .navigation)`); their colours come back as soon as it ends.
struct LioHandoffClearNavigation: UIViewRepresentable {
    let active: Bool

    func makeUIView(context: Context) -> Anchor { Anchor() }
    func updateUIView(_ view: Anchor, context: Context) { view.set(active) }

    final class Anchor: UIView {
        private var saved: [(view: UIView, colour: UIColor?)] = []

        init() {
            super.init(frame: .zero)
            isAccessibilityElement = false
            isUserInteractionEnabled = false
        }
        @available(*, unavailable)
        required init?(coder: NSCoder) { fatalError() }

        func set(_ active: Bool) {
            if active, saved.isEmpty {
                var view = superview
                while let current = view {
                    saved.append((current, current.backgroundColor))
                    current.backgroundColor = .clear
                    // Up to and including the navigation controller's own view.
                    if current.next is UINavigationController { break }
                    view = current.superview
                }
            } else if !active, !saved.isEmpty {
                for (view, colour) in saved { view.backgroundColor = colour }
                saved = []
            }
        }
    }
}

/// Reads the clock for `LioHandoffClearNavigation`.
struct LioHandoffClearNavigationHook: View {
    @Environment(\.lioHandoffFrame) private var frame

    var body: some View {
        LioHandoffClearNavigation(active: frame?.full == true)
            .frame(width: 0, height: 0)
            .accessibilityHidden(true)
    }
}
#endif
