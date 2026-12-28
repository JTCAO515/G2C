#if os(iOS)
import SwiftUI
import UIKit
import Observation

// Shared pieces of sign-in design A (SPEC §1–§4): the photo wall, Lio's face, and the glass controls. The welcome page
// is in LioSignInAWelcome.swift; the register, reset and code pages in LioSignInAPages.swift.

// MARK: - Metrics

enum LioSignInAMetrics {
    static let tileRadius: CGFloat = 14
    static let fieldRadius: CGFloat = 16
    static let badgeRadius: CGFloat = 6
    static let fieldHeight: CGFloat = 52
    static let roundButton: CGFloat = 54
    static let pillHeight: CGFloat = 36
    static let side: CGFloat = 24
    static let spacing: CGFloat = 12
    static let fieldPadding: CGFloat = 16
    static let iconSize: CGFloat = 20
    static let iconGap: CGFloat = 10
    static let ring: CGFloat = 3
    static let avatar: CGFloat = 220
    static let avatarSmall: CGFloat = 160
    static let avatarCompact: CGFloat = 120
    /// Register, reset and code pages while the keyboard is up (SPEC §8).
    static let avatarTyping: CGFloat = 72
    static let pageFloat: CGFloat = 5
    static let codeBox = CGSize(width: 46, height: 58)
    /// Gradient and glow radii, named for the theme lint.
    static let gradientStart: CGFloat = 0
    static let unitRadius: CGFloat = 1
    static let sparkleGlow: CGFloat = 6
    /// From the screen top, status bar included (SPEC §2, corrected 12-08 from 40). Small screens keep 40: there the
    /// 160 pt avatar at 120 would push the legal line off a 667 pt screen.
    static let avatarTop: CGFloat = 120
    static let avatarTopSmall: CGFloat = 40
    static let floatHeight: CGFloat = 7
    static let floatPeriod: Double = 4.2
    static let sparkleRise: CGFloat = 46
    static let shadowSize = CGSize(width: 140, height: 26)
    static let shadowBlur: CGFloat = 3
    static let fieldShadow = (blur: CGFloat(30), y: CGFloat(10), alpha: 0.30)
    static let roundShadow = (blur: CGFloat(50), y: CGFloat(18), alpha: 0.35)
    /// Below this height (iPhone SE class) the avatar shrinks to 160.
    static let smallScreen: CGFloat = 667
}

enum LioSignInAPalette {
    static func color(_ hex: UInt32, _ alpha: Double = 1) -> Color {
        Color(red: Double((hex >> 16) & 0xFF) / 255, green: Double((hex >> 8) & 0xFF) / 255,
              blue: Double(hex & 0xFF) / 255, opacity: alpha)
    }

    static let base = color(LioSignInAWall.base)
    static let primary = color(LioSignInAColors.primary)
    static func white(_ alpha: Double) -> Color { Color(white: 1, opacity: alpha) }
    static let mask = gradient(LioSignInAWall.mask)
    static let pageMask = gradient(LioSignInAWall.pageMask)

    private static func gradient(_ stops: [(location: Double, rgb: UInt32, alpha: Double)]) -> LinearGradient {
        LinearGradient(stops: stops.map { .init(color: color($0.rgb, $0.alpha), location: $0.location) },
                       startPoint: .top, endPoint: .bottom)
    }
}

/// System font at a design size, scaled with Dynamic Type like the text style it stands for.
struct LioSignInAFont: ViewModifier {
    @ScaledMetric private var size: CGFloat
    private let weight: Font.Weight

    init(_ size: CGFloat, _ weight: Font.Weight = .regular, relativeTo style: Font.TextStyle = .body) {
        _size = ScaledMetric(wrappedValue: size, relativeTo: style)
        self.weight = weight
    }

    func body(content: Content) -> some View { content.font(.system(size: size, weight: weight)) }
}

extension View {
    func lioSignInAFont(_ size: CGFloat, _ weight: Font.Weight = .regular, relativeTo style: Font.TextStyle = .body) -> some View {
        modifier(LioSignInAFont(size, weight, relativeTo: style))
    }
}

// MARK: - Motion clock

/// Elapsed running time that stands still while paused, so the wall and the float stop where they are and carry on
/// from there.
struct LioSignInAClock {
    private var accumulated: TimeInterval = 0
    private var since: Date?

    func elapsed(at now: Date) -> TimeInterval { accumulated + (since.map { max(0, now.timeIntervalSince($0)) } ?? 0) }

    mutating func run(_ running: Bool, at now: Date = .now) {
        if running, since == nil { since = now }
        if !running, let since { accumulated += max(0, now.timeIntervalSince(since)); self.since = nil }
    }
}

/// Reduce Motion or an inactive scene stops every animation on the page (SPEC §1, §4).
struct LioSignInAMotionState {
    let reduceMotion: Bool
    let phase: ScenePhase
    var paused: Bool { reduceMotion || phase != .active }
}

// MARK: - Backdrop: photo wall + scrim

struct LioSignInABackdrop: View {
    /// The register, reset and code pages use a darker scrim (SPEC §8).
    var dense = false
    @Environment(\.accessibilityReduceMotion) private var reduceMotion
    @Environment(\.scenePhase) private var phase

    var body: some View {
        ZStack {
            LioSignInAPalette.base
            LioSignInAWallView(paused: LioSignInAMotionState(reduceMotion: reduceMotion, phase: phase).paused)
            dense ? LioSignInAPalette.pageMask : LioSignInAPalette.mask
        }
        .ignoresSafeArea()
        .accessibilityHidden(true)
        .allowsHitTesting(false)
    }
}

/// Seven tilted rows of photos drifting at 9 pt/s, even rows left, odd rows right, each row a seamless loop.
struct LioSignInAWallView: View {
    let paused: Bool
    @State private var clock = LioSignInAClock()
    private let rows = LioSignInAWall.rowPhotos()

    var body: some View {
        GeometryReader { proxy in
            TimelineView(.animation(minimumInterval: 1.0 / 60, paused: paused)) { context in
                let time = clock.elapsed(at: context.date)
                VStack(spacing: LioSignInAWall.rowGap) {
                    ForEach(rows.indices, id: \.self) { row in
                        strip(rows[row])
                            .offset(x: -LioSignInAWall.offset(row: row, time: time, count: rows[row].count))
                            .frame(width: LioSignInAWall.stage.width, alignment: .leading)
                    }
                }
                .frame(width: LioSignInAWall.stage.width, height: LioSignInAWall.stage.height)
            }
            .rotationEffect(.degrees(LioSignInAWall.angle))
            .position(x: proxy.size.width / 2, y: proxy.size.height / 2)
        }
        .clipped()
        .onAppear { clock.run(!paused) }
        .onChange(of: paused) { _, now in clock.run(!now) }
    }

    /// Three copies of the row so the strip always covers the stage while it moves by up to one loop.
    private func strip(_ names: [String]) -> some View {
        HStack(spacing: LioSignInAWall.gap) {
            ForEach(0..<(names.count * 3), id: \.self) { index in
                Image(LioSignInAPhoto.assetName(names[index % names.count]), bundle: .module)
                    .resizable()
                    .scaledToFill()
                    .frame(width: LioSignInAWall.tile.width, height: LioSignInAWall.tile.height)
                    .clipShape(RoundedRectangle(cornerRadius: LioSignInAMetrics.tileRadius, style: .continuous))
            }
        }
        .fixedSize()
    }
}

extension LioSignInAPhoto {
    static func assetName(_ name: String) -> String { "SignInPhoto-\(name)" }
}

// MARK: - Lio's face model

/// Privacy, blinks and moods (SPEC §4). Timers run only while the page is visible and the scene is active.
@MainActor @Observable
final class LioSignInAFaceModel {
    var privacy = false
    private(set) var blinking = false
    private(set) var mood: LioSignInAMood?
    /// Bumped to play the bounce and the sparkles once.
    private(set) var bounce = 0
    private var moodTask: Task<Void, Never>?
    private var moodNumber = 0

    var face: LioSignInAFace {
        LioSignInAExpressions.shownFace(privacy: privacy, blinking: blinking, mood: mood)
    }

    func tap(animate: Bool) {
        if animate { bounce += 1 }
        show(.happy, for: LioSignInAExpressions.happyDuration)
    }

    func longPress() { show(.shy, for: LioSignInAExpressions.shyDuration) }

    private func show(_ next: LioSignInAMood, for seconds: Double) {
        moodTask?.cancel()
        mood = next
        moodNumber += 1
        let number = moodNumber
        moodTask = Task { [weak self] in
            try? await Task.sleep(for: .seconds(seconds))
            guard let self, !Task.isCancelled, self.moodNumber == number else { return }
            self.mood = nil
        }
    }

    /// Runs until cancelled (page gone or scene inactive).
    func blinkLoop() async {
        defer { blinking = false }
        while !Task.isCancelled {
            do {
                try await Task.sleep(for: .seconds(LioSignInAExpressions.blinkDelay(random: Double.random(in: 0..<1))))
                guard !privacy else { continue }
                try await blink(LioSignInAExpressions.blinkClosed)
                if LioSignInAExpressions.doubles(random: Double.random(in: 0..<1)) {
                    try await Task.sleep(for: .seconds(LioSignInAExpressions.doubleBlinkGap))
                    guard !privacy else { continue }
                    try await blink(LioSignInAExpressions.doubleBlinkClosed)
                }
            } catch { return }
        }
    }

    private func blink(_ seconds: Double) async throws {
        blinking = true
        defer { blinking = false }
        try await Task.sleep(for: .seconds(seconds))
    }

    func stop() {
        moodTask?.cancel()
        mood = nil
        blinking = false
    }
}

// MARK: - Lio

/// The floating Lio head with eyelids, blush, highlight and a soft shadow. Decorative for VoiceOver; touch only:
/// a tap makes Lio happy, a long press shy.
struct LioSignInAAvatar: View {
    let size: CGFloat
    let model: LioSignInAFaceModel
    /// Float amplitude in pt; by default 7 pt at 220 pt, scaled with the size.
    var float: CGFloat?
    @Environment(\.accessibilityReduceMotion) private var reduceMotion
    @Environment(\.scenePhase) private var phase
    @State private var clock = LioSignInAClock()
    @State private var pressStart: Date?
    @State private var longFired = false

    @Environment(\.signInEntranceProgress) private var entrance
    /// "Lio comes home" (SPEC §10): happy, then eyes open; the float settles; no blinks.
    @Environment(\.lioHandoffFrame) private var handoff
    /// Still while the splash hands over (SPEC §9): the float and the blinks start once the transition ends.
    private var paused: Bool { LioSignInAMotionState(reduceMotion: reduceMotion, phase: phase).paused || entrance < 1 }
    private var scale: CGFloat { size / LioSignInAMetrics.avatar }

    var body: some View {
        let face = handoff?.face ?? model.face
        TimelineView(.animation(minimumInterval: 1.0 / 60, paused: paused)) { context in
            let time = clock.elapsed(at: context.date)
            let lift = -(float ?? LioSignInAMetrics.floatHeight * scale)
                * (1 - cos(2 * .pi * time / LioSignInAMetrics.floatPeriod)) / 2 * (handoff?.float ?? 1)
            ZStack(alignment: .bottom) {
                shadow
                head(face)
            }
            .offset(y: lift)
        }
        .frame(width: size, height: size)
        .contentShape(Circle())
        .onLongPressGesture(minimumDuration: LioSignInAExpressions.longPress, maximumDistance: 24) {
            longFired = true
            model.longPress()
        } onPressingChanged: { pressing in
            if pressing { pressStart = .now; longFired = false; return }
            defer { pressStart = nil }
            guard !longFired, let pressStart,
                  Date.now.timeIntervalSince(pressStart) < LioSignInAExpressions.longPress else { return }
            UIImpactFeedbackGenerator(style: .light).impactOccurred()
            model.tap(animate: !reduceMotion)
        }
        .accessibilityHidden(true)
        .onAppear { clock.run(!paused) }
        .onChange(of: paused) { _, now in clock.run(!now) }
        .task(id: phase == .active && entrance >= 1 && handoff == nil) {
            guard phase == .active, entrance >= 1, handoff == nil else { model.stop(); return }
            await model.blinkLoop()
        }
        .onDisappear { model.stop() }
    }

    private var shadow: some View {
        Ellipse()
            .fill(RadialGradient(colors: [Color(white: 0, opacity: 0.55), Color(white: 0, opacity: 0)],
                                 center: .center, startRadius: LioSignInAMetrics.gradientStart, endRadius: LioSignInAMetrics.shadowSize.width / 2 * scale))
            .frame(width: LioSignInAMetrics.shadowSize.width * scale, height: LioSignInAMetrics.shadowSize.height * scale)
            .blur(radius: LioSignInAMetrics.shadowBlur * scale)
            .offset(y: 6 * scale)
    }

    private func head(_ face: LioSignInAFace) -> some View {
        ZStack {
            Image("LioSignInHead", bundle: .module).resizable().scaledToFit()
            LioSignInALowerLids(lower: face.lower)
                .modifier(LioSignInALidChange(value: face.lower, duration: LioSignInAExpressions.lowerLidAnimation,
                                              curve: .easeOut, reduceMotion: reduceMotion))
            LioSignInAUpperLids(closed: face.closed)
                .modifier(LioSignInALidChange(value: face.closed, duration: LioSignInAExpressions.upperLidAnimation,
                                              curve: .easeInOut, reduceMotion: reduceMotion))
            LioSignInABlush()
                .opacity(face.blush)
                .animation(.easeInOut(duration: reduceMotion ? LioSignInAExpressions.reducedFade
                                                             : LioSignInAExpressions.blushAnimation), value: face.blush)
            highlight
            LioSignInASparkles(trigger: model.bounce, scale: scale)
        }
        .frame(width: size, height: size)
        .rotationEffect(.degrees(face.rotation), anchor: .bottom)
        .offset(y: face.drop * scale)
        .animation(reduceMotion ? nil : .spring(duration: 0.35), value: face.rotation)
        .keyframeAnimator(initialValue: LioSignInABounce(), trigger: model.bounce) { [scale] content, value in
            content
                .scaleEffect(x: value.x, y: value.y, anchor: .bottom)
                .offset(y: value.lift * scale)
        } keyframes: { _ in
            let d = LioSignInAExpressions.bounceDuration
            KeyframeTrack(\.x) {
                CubicKeyframe(1.12, duration: d * 0.25); CubicKeyframe(0.92, duration: d * 0.30)
                CubicKeyframe(1.03, duration: d * 0.25); CubicKeyframe(1, duration: d * 0.20)
            }
            KeyframeTrack(\.y) {
                CubicKeyframe(0.88, duration: d * 0.25); CubicKeyframe(1.10, duration: d * 0.30)
                CubicKeyframe(0.97, duration: d * 0.25); CubicKeyframe(1, duration: d * 0.20)
            }
            KeyframeTrack(\.lift) {
                CubicKeyframe(8, duration: d * 0.25); CubicKeyframe(-16, duration: d * 0.30)
                CubicKeyframe(0, duration: d * 0.25); CubicKeyframe(0, duration: d * 0.20)
            }
        }
    }

    /// A static highlight, screen-blended and masked by the head's own alpha.
    private var highlight: some View {
        Rectangle()
            .fill(RadialGradient(colors: [Color(white: 1, opacity: 0.35), Color(white: 1, opacity: 0)],
                                 center: UnitPoint(x: 0.38, y: 0.28), startRadius: LioSignInAMetrics.gradientStart, endRadius: size * 0.4))
            .blendMode(.screen)
            .opacity(0.55)
            .mask(Image("LioSignInHead", bundle: .module).resizable().scaledToFit())
            .allowsHitTesting(false)
    }
}

struct LioSignInABounce {
    var x: CGFloat = 1
    var y: CGFloat = 1
    var lift: CGFloat = 0
}

/// Lids move (110 ms / 220 ms); with Reduce Motion they fade between states in 150 ms instead.
private struct LioSignInALidChange<Value: Hashable>: ViewModifier {
    let value: Value
    let duration: Double
    let curve: Curve
    let reduceMotion: Bool
    enum Curve { case easeOut, easeInOut }

    func body(content: Content) -> some View {
        if reduceMotion {
            ZStack { content.id(value).transition(.opacity) }
                .animation(.easeInOut(duration: LioSignInAExpressions.reducedFade), value: value)
        } else {
            content.animation(curve == .easeOut ? .easeOut(duration: duration) : .easeInOut(duration: duration), value: value)
        }
    }
}

/// Drawing in the 2048 × 2048 space of eyelids-2048.svg.
private enum LioSignInALidDrawing {
    static func scaled(_ context: inout GraphicsContext, _ size: CGSize) {
        context.scaleBy(x: size.width / LioSignInAEyelids.canvas, y: size.height / LioSignInAEyelids.canvas)
    }

    static func eyeClip(_ cx: Double, _ cy: Double) -> Path {
        let r = LioSignInAEyelids.eyeRadius
        return Path(ellipseIn: CGRect(x: cx - r.x, y: cy - r.y, width: r.x * 2, height: r.y * 2))
    }

    static func gradient(_ colors: [UInt32], stops: [Double]) -> Gradient {
        Gradient(stops: zip(colors, stops).map { .init(color: LioSignInAPalette.color($0), location: $1) })
    }

    static let dash = StrokeStyle(lineWidth: 36, lineCap: .round, dash: [5, 9])
}

struct LioSignInAUpperLids: View, Animatable {
    var closed: Double
    nonisolated var animatableData: Double {
        get { closed }
        set { closed = newValue }
    }

    var body: some View {
        Canvas { context, size in
            LioSignInALidDrawing.scaled(&context, size)
            let lid = LioSignInALidDrawing.gradient(LioSignInAEyelids.lidColors, stops: [0, 0.7, 1])
            let fur = LioSignInALidDrawing.gradient(LioSignInAEyelids.furColors, stops: [0, 1])
            for eye in LioSignInAEyelids.eyes {
                context.drawLayer { layer in
                    layer.clip(to: LioSignInALidDrawing.eyeClip(eye.x, eye.y))
                    layer.translateBy(x: 0, y: LioSignInAEyelids.upperOffset(closed: closed))
                    let l = eye.x - 192, r = eye.x + 192
                    var shape = Path()
                    shape.move(to: CGPoint(x: l, y: 821)); shape.addLine(to: CGPoint(x: r, y: 821))
                    shape.addLine(to: CGPoint(x: r, y: 1293))
                    shape.addQuadCurve(to: CGPoint(x: l, y: 1293), control: CGPoint(x: eye.x, y: 1405))
                    shape.closeSubpath()
                    layer.fill(shape, with: .linearGradient(lid, startPoint: CGPoint(x: eye.x, y: 821),
                                                            endPoint: CGPoint(x: eye.x, y: 1349)))
                    var edge = Path()
                    edge.move(to: CGPoint(x: l, y: 1293))
                    edge.addQuadCurve(to: CGPoint(x: r, y: 1293), control: CGPoint(x: eye.x, y: 1405))
                    layer.stroke(edge, with: .linearGradient(fur, startPoint: CGPoint(x: eye.x, y: 1293),
                                                             endPoint: CGPoint(x: eye.x, y: 1349)),
                                 style: StrokeStyle(lineWidth: 54, lineCap: .round))
                    var tuft = Path()
                    tuft.move(to: CGPoint(x: l, y: 1305))
                    tuft.addQuadCurve(to: CGPoint(x: r, y: 1305), control: CGPoint(x: eye.x, y: 1419))
                    layer.opacity = 0.8
                    layer.stroke(tuft, with: .color(LioSignInAPalette.color(LioSignInAEyelids.furEdge)),
                                 style: StrokeStyle(lineWidth: 40, lineCap: .round, dash: [5, 9]))
                }
            }
        }
        .allowsHitTesting(false)
    }
}

struct LioSignInALowerLids: View, Animatable {
    var lower: Double
    nonisolated var animatableData: Double {
        get { lower }
        set { lower = newValue }
    }

    var body: some View {
        Canvas { context, size in
            LioSignInALidDrawing.scaled(&context, size)
            let fur = LioSignInALidDrawing.gradient(LioSignInAEyelids.furColors, stops: [0, 1])
            for eye in LioSignInAEyelids.eyes {
                context.drawLayer { layer in
                    layer.clip(to: LioSignInALidDrawing.eyeClip(eye.x, eye.y))
                    layer.translateBy(x: 0, y: LioSignInAEyelids.lowerOffset(lower: lower))
                    let l = eye.x - 192, r = eye.x + 192
                    var shape = Path()
                    shape.move(to: CGPoint(x: l, y: 1665)); shape.addLine(to: CGPoint(x: r, y: 1665))
                    shape.addLine(to: CGPoint(x: r, y: 1233))
                    shape.addQuadCurve(to: CGPoint(x: l, y: 1233), control: CGPoint(x: eye.x, y: 1031))
                    shape.closeSubpath()
                    layer.fill(shape, with: .linearGradient(fur, startPoint: CGPoint(x: eye.x, y: 1132),
                                                            endPoint: CGPoint(x: eye.x, y: 1665)))
                    var edge = Path()
                    edge.move(to: CGPoint(x: l, y: 1233))
                    edge.addQuadCurve(to: CGPoint(x: r, y: 1233), control: CGPoint(x: eye.x, y: 1031))
                    layer.opacity = 0.9
                    layer.stroke(edge, with: .color(LioSignInAPalette.color(LioSignInAEyelids.furEdge)),
                                 style: LioSignInALidDrawing.dash)
                }
            }
        }
        .allowsHitTesting(false)
    }
}

struct LioSignInABlush: View {
    var body: some View {
        Canvas { context, size in
            LioSignInALidDrawing.scaled(&context, size)
            let pink = LioSignInAEyelids.blushColor
            let gradient = Gradient(colors: [LioSignInAPalette.color(pink, 0.75), LioSignInAPalette.color(pink, 0)])
            for spot in LioSignInAEyelids.blush {
                context.drawLayer { layer in
                    layer.translateBy(x: spot.x, y: spot.y)
                    layer.scaleBy(x: LioSignInAEyelids.blushSize.width, y: LioSignInAEyelids.blushSize.height)
                    layer.fill(Path(ellipseIn: CGRect(x: -1, y: -1, width: 2, height: 2)),
                               with: .radialGradient(gradient, center: .zero, startRadius: LioSignInAMetrics.gradientStart, endRadius: LioSignInAMetrics.unitRadius))
                }
            }
        }
        .allowsHitTesting(false)
    }
}

/// Four golden ✦ that rise 46 pt and fade over 1.2 s when Lio is tapped.
struct LioSignInASparkles: View {
    let trigger: Int
    let scale: CGFloat
    private static let spots: [(x: CGFloat, y: CGFloat, size: CGFloat)] = [
        (-0.36, -0.10, 18), (0.38, -0.16, 22), (-0.20, -0.40, 14), (0.24, -0.42, 16),
    ]

    var body: some View {
        GeometryReader { proxy in
            ZStack {
                ForEach(Self.spots.indices, id: \.self) { index in
                    let spot = Self.spots[index]
                    Text("✦")
                        .font(.system(size: spot.size * scale))
                        .foregroundStyle(LioSignInAPalette.color(LioSignInAEyelids.sparkle))
                        .shadow(color: LioSignInAPalette.color(LioSignInAEyelids.sparkle, 0.8), radius: LioSignInAMetrics.sparkleGlow * scale)
                        .position(x: proxy.size.width * (0.5 + spot.x), y: proxy.size.height * (0.5 + spot.y))
                }
            }
            .keyframeAnimator(initialValue: LioSignInASparkle(), trigger: trigger) { content, value in
                content.opacity(value.opacity).offset(y: -value.rise * LioSignInAMetrics.sparkleRise * scale)
            } keyframes: { _ in
                let d = LioSignInAExpressions.sparkleDuration
                KeyframeTrack(\.opacity) {
                    LinearKeyframe(1, duration: d * 0.15); LinearKeyframe(1, duration: d * 0.35)
                    LinearKeyframe(0, duration: d * 0.5)
                }
                KeyframeTrack(\.rise) { CubicKeyframe(1, duration: d) ; LinearKeyframe(0, duration: 0.01) }
            }
        }
        .allowsHitTesting(false)
    }
}

struct LioSignInASparkle {
    var opacity: Double = 0
    var rise: CGFloat = 0
}

// MARK: - Glass

/// Floating frosted glass (SPEC §3): material plus a dark tint, a hairline white stroke and a soft shadow.
struct LioSignInAGlass<S: InsettableShape>: ViewModifier {
    let shape: S
    let tint: (rgb: UInt32, alpha: Double)
    var stroke = LioSignInAColors.fieldStroke
    var shadow = LioSignInAMetrics.fieldShadow
    @Environment(\.accessibilityReduceTransparency) private var reduceTransparency

    func body(content: Content) -> some View {
        content
            .background {
                if reduceTransparency {
                    shape.fill(LioSignInAPalette.color(tint.rgb, 1.0))
                } else {
                    ZStack {
                        // The system material alone reads lighter than the design's blur; at 60% under the tint it
                        // matches the reference (screens-zh-en.png).
                        shape.fill(.ultraThinMaterial).opacity(LioSignInAColors.materialOpacity)
                        shape.fill(LioSignInAPalette.color(tint.rgb, tint.alpha))
                    }
                    .shadow(color: Color(white: 0, opacity: shadow.alpha), radius: shadow.blur / 2, y: shadow.y)
                }
            }
            .overlay {
                shape.strokeBorder(
                    LioSignInAPalette.white(reduceTransparency ? max(stroke, 0.35) : stroke),
                    lineWidth: 1
                )
                .allowsHitTesting(false)
            }
    }
}

extension View {
    func lioSignInAFieldGlass() -> some View {
        modifier(LioSignInAGlass(shape: RoundedRectangle(cornerRadius: LioSignInAMetrics.fieldRadius, style: .continuous),
                                 tint: LioSignInAColors.fieldGlass))
    }

    func lioSignInARoundGlass() -> some View {
        modifier(LioSignInAGlass(shape: Circle(), tint: LioSignInAColors.roundGlass, shadow: LioSignInAMetrics.roundShadow))
    }

    func lioSignInAPillGlass() -> some View {
        modifier(LioSignInAGlass(shape: Capsule(), tint: LioSignInAColors.roundGlass, shadow: LioSignInAMetrics.roundShadow))
    }
}

/// One input row: icon, field, optional trailing control. Focus brightens the stroke and adds a 3 pt outer ring.
struct LioSignInAFieldRow<Field: View, Trailing: View>: View {
    let symbol: String
    let focused: Bool
    /// A broken rule or a refused value: red border (SPEC §8).
    var alert = false
    @ViewBuilder let field: Field
    @ViewBuilder let trailing: Trailing
    @ScaledMetric(relativeTo: .body) private var height = LioSignInAMetrics.fieldHeight
    @ScaledMetric(relativeTo: .body) private var icon = LioSignInAMetrics.iconSize
    @Environment(\.dynamicTypeSize) private var typeSize

    var body: some View {
        let shape = RoundedRectangle(cornerRadius: LioSignInAMetrics.fieldRadius, style: .continuous)
        HStack(spacing: LioSignInAMetrics.iconGap) {
            // At accessibility sizes the decorative icon gives its width to the text.
            if !typeSize.isAccessibilitySize {
                Image(systemName: symbol)
                    .font(.system(size: icon * 0.85))
                    .frame(width: icon)
                    .foregroundStyle(LioSignInAPalette.white(LioSignInAColors.placeholder))
                    .accessibilityHidden(true)
            }
            field
            trailing
        }
        .padding(.horizontal, LioSignInAMetrics.fieldPadding)
        .frame(minHeight: height)
        .lioSignInAFieldGlass()
        .overlay {
            ZStack {
                shape.strokeBorder(LioSignInAPalette.white(LioSignInAColors.fieldFocusStroke), lineWidth: 1)
                RoundedRectangle(cornerRadius: LioSignInAMetrics.fieldRadius + LioSignInAMetrics.ring, style: .continuous)
                    .strokeBorder(LioSignInAPalette.white(LioSignInAColors.fieldFocusRing), lineWidth: LioSignInAMetrics.ring)
                    .padding(-LioSignInAMetrics.ring)
            }
            .opacity(focused && !alert ? 1 : 0)
            .allowsHitTesting(false)
        }
        .overlay {
            shape.strokeBorder(LioSignInAPalette.color(LioSignInAColors.ruleFailed), lineWidth: 1.5)
                .opacity(alert ? 1 : 0)
                .allowsHitTesting(false)
        }
        .animation(.easeOut(duration: 0.15), value: focused)
        .animation(.easeOut(duration: 0.15), value: alert)
    }
}

/// The email field (SwiftUI): `.username` so AutoFill pairs it with the password.
struct LioSignInAEmailField: View {
    let language: LioLanguage
    @Binding var text: String
    @Binding var focused: Bool
    var identifier = "lio.signin.a.email"
    let onSubmit: () -> Void

    var body: some View {
        // The same UIKit field as the password: it sizes to the font's line height, so large text is never cut.
        LioSignInAFieldRow(symbol: "envelope", focused: focused) {
            LioSignInASecureField(text: $text, focused: $focused, placeholder: LioSignInACopy.email(language),
                                  label: LioSignInACopy.email(language), contentType: .username, rules: nil,
                                  revealed: true, identifier: identifier, returnKey: .next, secure: false,
                                  keyboard: .emailAddress, onSubmit: onSubmit)
        } trailing: { EmptyView() }
    }
}

/// The password field with the eye toggle. UIKit underneath: SwiftUI has no `passwordRules`, and swapping a
/// SecureField for a TextField would drop focus.
struct LioSignInAPasswordField: View {
    let language: LioLanguage
    @Binding var text: String
    @Binding var focused: Bool
    var newPassword = false
    var placeholder: String?
    var alert = false
    var identifier = "lio.signin.a.password"
    var returnKey: UIReturnKeyType = .go
    /// Told when the eye toggles: Lio opens his eyes while the password is shown (SPEC §8).
    var onReveal: ((Bool) -> Void)?
    let onSubmit: () -> Void
    @State private var revealed = false
    @ScaledMetric(relativeTo: .body) private var eye: CGFloat = 18
    @Environment(\.dynamicTypeSize) private var typeSize
    @Environment(\.scenePhase) private var scenePhase

    /// At accessibility sizes the short word, so it fits beside the eye at full size ("Create a password" would not).
    private var shownPlaceholder: String {
        typeSize.isAccessibilitySize ? LioSignInACopy.password(language) : fullPlaceholder
    }

    private var fullPlaceholder: String {
        placeholder ?? (newPassword ? LioSignInACopy.newPassword(language) : LioSignInACopy.password(language))
    }

    var body: some View {
        LioSignInAFieldRow(symbol: "lock", focused: focused, alert: alert) {
            LioSignInASecureField(text: $text, focused: $focused,
                                  placeholder: shownPlaceholder, label: fullPlaceholder,
                                  contentType: newPassword ? .newPassword : .password,
                                  rules: newPassword ? LioPasswordInput.rules : nil,
                                  revealed: revealed, identifier: identifier, returnKey: returnKey, onSubmit: onSubmit)
        } trailing: {
            Button { revealed.toggle(); onReveal?(revealed) } label: {
                Image(systemName: revealed ? "eye.slash" : "eye")
                    .font(.system(size: min(eye, 30)))
                    .foregroundStyle(LioSignInAPalette.white(LioSignInAColors.placeholder))
                    .frame(minWidth: 44, minHeight: 44)
                    .contentShape(Rectangle())
            }
            .buttonStyle(.plain)
            .padding(.trailing, -10)
            .accessibilityLabel(revealed ? LioSignInACopy.hidePassword(language) : LioSignInACopy.showPassword(language))
            .accessibilityIdentifier("\(identifier).reveal")
        }
        // Hide a shown password before the app switcher takes its snapshot.
        .onChange(of: scenePhase) { _, phase in
            if phase != .active, revealed { revealed = false; onReveal?(false) }
        }
    }
}

/// The UIKit text field behind both inputs: passwordRules, the eye toggle without losing focus, and a height from the
/// font's line height.
struct LioSignInASecureField: UIViewRepresentable {
    @Binding var text: String
    @Binding var focused: Bool
    let placeholder: String
    /// VoiceOver always hears the full name, even when the placeholder is shortened.
    let label: String
    let contentType: UITextContentType
    let rules: String?
    let revealed: Bool
    let identifier: String
    let returnKey: UIReturnKeyType
    /// false for the email field (same look and sizing, no secure entry).
    var secure = true
    var keyboard: UIKeyboardType = .default
    let onSubmit: () -> Void

    func makeCoordinator() -> Coordinator { Coordinator(self) }

    func makeUIView(context: Context) -> UITextField {
        let field = UITextField()
        field.delegate = context.coordinator
        field.addTarget(context.coordinator, action: #selector(Coordinator.changed(_:)), for: .editingChanged)
        field.textColor = .white
        field.tintColor = .white
        field.font = UIFontMetrics(forTextStyle: .body).scaledFont(for: .systemFont(ofSize: 16))
        field.adjustsFontForContentSizeCategory = true
        field.autocapitalizationType = .none
        field.autocorrectionType = .no
        field.spellCheckingType = .no
        field.smartQuotesType = .no
        field.smartDashesType = .no
        field.smartInsertDeleteType = .no
        field.keyboardAppearance = .dark
        field.keyboardType = keyboard
        field.setContentHuggingPriority(.defaultLow, for: .horizontal)
        field.setContentCompressionResistancePriority(.defaultLow, for: .horizontal)
        return field
    }

    func updateUIView(_ field: UITextField, context: Context) {
        context.coordinator.parent = self
        if field.text != text { field.text = text }
        field.attributedPlaceholder = NSAttributedString(string: placeholder, attributes: [
            .foregroundColor: UIColor(white: 1, alpha: LioSignInAColors.placeholder)])
        field.accessibilityLabel = label
        field.textContentType = contentType
        field.passwordRules = rules.map { UITextInputPasswordRules(descriptor: $0) }
        if field.isSecureTextEntry != (secure && !revealed) {
            field.isSecureTextEntry = secure && !revealed
            // Toggling secure entry would otherwise clear the field on the next key press.
            let current = field.text
            field.text = nil
            field.text = current
        }
        field.accessibilityIdentifier = identifier
        field.returnKeyType = returnKey
        // Act only when the binding changes, never on a mismatch: a tap makes the field first responder before the
        // binding catches up, and a stale `false` must not take the keyboard away again.
        // The deferred call checks the binding again when it runs: on iOS 26 a tap from the email field to the
        // password field renders once more with the email field's old `true`, and acting on that pass pulled the
        // keyboard back to the email field.
        if focused != context.coordinator.lastFocused {
            context.coordinator.lastFocused = focused
            let coordinator = context.coordinator
            if focused, !field.isFirstResponder {
                DispatchQueue.main.async {
                    if coordinator.parent.focused, field.window != nil, !field.isFirstResponder { field.becomeFirstResponder() }
                }
            } else if !focused, field.isFirstResponder {
                DispatchQueue.main.async {
                    if !coordinator.parent.focused, field.isFirstResponder { field.resignFirstResponder() }
                }
            }
        }
    }

    func sizeThatFits(_ proposal: ProposedViewSize, uiView: UITextField, context: Context) -> CGSize? {
        let height = max(uiView.font?.lineHeight ?? 20, 22) + 8
        return CGSize(width: proposal.width ?? 200, height: height)
    }

    final class Coordinator: NSObject, UITextFieldDelegate {
        var parent: LioSignInASecureField
        /// The focus value last applied or reported, so only real changes move the keyboard.
        var lastFocused = false
        init(_ parent: LioSignInASecureField) { self.parent = parent }

        @objc func changed(_ field: UITextField) { parent.text = field.text ?? "" }
        /// AutoFill (a suggested strong password, a saved login) may fill the field without `editingChanged`; every
        /// fill moves the selection, so the binding catches up here.
        func textFieldDidChangeSelection(_ field: UITextField) {
            let current = field.text ?? ""
            if parent.text != current { parent.text = current }
        }
        func textFieldDidBeginEditing(_ field: UITextField) {
            lastFocused = true
            if !parent.focused { parent.focused = true }
        }
        func textFieldDidEndEditing(_ field: UITextField) {
            lastFocused = false
            if parent.focused { parent.focused = false }
        }
        func textFieldShouldReturn(_ field: UITextField) -> Bool { parent.onSubmit(); return false }
    }
}

/// The red primary button.
struct LioSignInAPrimary: View {
    let title: String
    var busy = false
    /// Conditions not met yet: dimmed and not tappable (SPEC §8).
    var enabled = true
    /// SPEC §10, the welcome page's Sign in: pressed it shrinks and darkens; busy it spins and says "Signing in…".
    var busyTitle: String?
    let identifier: String
    let action: () -> Void
    @ScaledMetric(relativeTo: .body) private var height = LioSignInAMetrics.fieldHeight

    var body: some View {
        Button(action: action) {
            HStack(spacing: 8) {
                if busy {
                    if busyTitle != nil { LioSignInASpinner() } else { ProgressView().tint(.white).accessibilityHidden(true) }
                }
                Text(busy ? busyTitle ?? title : title)
                    .lioSignInAFont(17, .semibold)
                    .multilineTextAlignment(.center)
                    .fixedSize(horizontal: false, vertical: true)
            }
            .foregroundStyle(LioSignInAPalette.white(enabled || busy ? 1 : LioSignInAColors.primaryDimmedText))
            .padding(.vertical, 8)
            .frame(maxWidth: .infinity, minHeight: height)
            .background {
                LioSignInAPrimaryFill(alpha: enabled || busy ? 1 : LioSignInAColors.primaryDimmed,
                                      pressable: busyTitle != nil)
                    .shadow(color: Color(white: 0, opacity: LioSignInAMetrics.fieldShadow.alpha),
                            radius: LioSignInAMetrics.fieldShadow.blur / 2, y: LioSignInAMetrics.fieldShadow.y)
            }
            .contentShape(RoundedRectangle(cornerRadius: LioSignInAMetrics.fieldRadius, style: .continuous))
        }
        .buttonStyle(LioSignInAPrimaryPressStyle(pressable: busyTitle != nil))
        .disabled(busy || !enabled)
        .accessibilityIdentifier(identifier)
    }
}

/// A status line on glass (failures and notices).
struct LioSignInAMessage: View {
    let text: String
    let identifier: String

    var body: some View {
        HStack(alignment: .firstTextBaseline, spacing: 8) {
            Image(systemName: "info.circle").accessibilityHidden(true)
            Text(text).lioSignInAFont(14).fixedSize(horizontal: false, vertical: true)
                .accessibilityIdentifier(identifier)
            Spacer(minLength: 0)
        }
        .foregroundStyle(Color.white)
        .padding(12)
        .lioSignInAFieldGlass()
    }
}

/// Wordmark and BETA tag.
struct LioSignInAWordmark: View {
    /// 24 on the sign-in page, 30 on the splash (SPEC §2, §9).
    var nameSize: CGFloat = 24
    @ScaledMetric(relativeTo: .caption2) private var badgeX: CGFloat = 6
    @ScaledMetric(relativeTo: .caption2) private var badgeY: CGFloat = 3

    @Environment(\.dynamicTypeSize) private var typeSize

    var body: some View {
        // Chosen by text size, not ViewThatFits: the accessibility audit measured the hidden copy ViewThatFits keeps.
        Group {
            if typeSize.isAccessibilitySize {
                VStack(spacing: 4) { name; beta }
            } else {
                HStack(spacing: 8) { name; beta }
            }
        }
        .accessibilityElement(children: .combine)
    }

    private var name: some View {
        Text("Go2China").lioSignInAFont(nameSize, .bold, relativeTo: .title2).foregroundStyle(Color.white)
            .fixedSize()
    }

    private var beta: some View {
        Text("BETA")
            .lioSignInAFont(10, .bold, relativeTo: .caption2)
            .tracking(0.8)
            .foregroundStyle(Color.white)
            .padding(.horizontal, badgeX).padding(.vertical, badgeY)
            .overlay {
                RoundedRectangle(cornerRadius: LioSignInAMetrics.badgeRadius, style: .continuous)
                    .strokeBorder(Color.white, lineWidth: 1)
            }
            .opacity(0.85)
            .fixedSize()
    }
}

extension View {
    /// See `LioSignInAProbe`.
    @ViewBuilder func lioSignInAProbe(_ face: LioSignInAFaceModel, reduceMotion: Bool) -> some View {
        if LioSignInAProbe.on {
            accessibilityValue(LioSignInAProbe.value(privacy: face.privacy, paused: reduceMotion))
        } else {
            self
        }
    }
}

/// The language menu on glass (SPEC §3), filtered by `LioI18nPolicy` (default: `en` and `zh-Hans` only).
struct LioSignInALanguagePill: View {
    let language: LioLanguage
    let select: (LioLanguage) -> Void
    var policy: LioI18nPolicy? = nil
    @Environment(\.lioI18nPolicy) private var environmentPolicy

    private var activePolicy: LioI18nPolicy { policy ?? environmentPolicy }

    var body: some View {
        let choices = activePolicy.orderedEnabledLanguages
        let shown = activePolicy.effectiveLanguage(for: language)
        Menu {
            ForEach(choices, id: \.self) { option in
                Button(option.nativeDisplayName) { select(activePolicy.effectiveLanguage(for: option)) }
            }
        } label: {
            HStack(spacing: 6) {
                Image(systemName: "globe").accessibilityHidden(true)
                Text(LioSignInACopy.languageShortTag(shown)).fixedSize()
                Image(systemName: "chevron.down").font(.caption2.weight(.semibold)).accessibilityHidden(true)
            }
            .lioSignInAFont(14, .semibold)
            .foregroundStyle(Color.white)
            .padding(.horizontal, 14)
            .frame(minHeight: LioSignInAMetrics.pillHeight)
            .lioSignInAPillGlass()
            .frame(minHeight: 44)
            .contentShape(Rectangle())
        }
        .accessibilityLabel(LioSignInACopy.language(shown))
        .accessibilityValue(shown.nativeDisplayName)
        .accessibilityIdentifier("lio.language")
    }
}

/// The legal line (SPEC §5): Terms opens the in-App notice, Privacy the website, then the photo credits.
struct LioSignInALegal: View {
    let language: LioLanguage
    @State private var showingCredits = false
    @State private var showingTerms = false

    private static let privacyURL = URL(string: "https://go2china.space/privacy")!
    private static let termsLink = URL(string: "lio-signin-a://terms")!
    private static let creditsLink = URL(string: "lio-signin-a://credits")!

    var body: some View {
        Text(text)
            .lioSignInAFont(12, relativeTo: .caption)
            .lineSpacing(4)
            .foregroundStyle(LioSignInAPalette.white(LioSignInAColors.legal))
            .tint(LioSignInAPalette.white(LioSignInAColors.legal))
            .multilineTextAlignment(.center)
            .fixedSize(horizontal: false, vertical: true)
            .frame(maxWidth: .infinity)
            .accessibilityIdentifier("lio.signin.a.legal")
            .environment(\.openURL, OpenURLAction { url in
                if url == Self.termsLink { showingTerms = true; return .handled }
                if url == Self.creditsLink { showingCredits = true; return .handled }
                return .systemAction(url)
            })
            .sheet(isPresented: $showingCredits) {
                NavigationStack { LioSignInACreditsPage(language: language) }
            }
            .sheet(isPresented: $showingTerms) {
                NavigationStack {
                    LioDemoNoticePage(language: language) {
                        Button { showingTerms = false } label: {
                            Text(LioSignInACopy.close(language)).frame(minHeight: 44)
                        }
                        .buttonStyle(.bordered)
                        .accessibilityIdentifier("lio.signin.a.terms.close")
                    }
                }
            }
    }

    private var text: AttributedString {
        var text = AttributedString(LioSignInACopy.legalLead(language))
        var terms = AttributedString(LioSignInACopy.terms(language))
        terms.inlinePresentationIntent = .stronglyEmphasized
        terms.link = Self.termsLink
        var privacy = AttributedString(LioSignInACopy.privacy(language))
        privacy.inlinePresentationIntent = .stronglyEmphasized
        privacy.link = Self.privacyURL
        text += terms
        text += AttributedString(LioSignInACopy.legalJoin(language))
        text += privacy
        text += AttributedString(LioSignInACopy.legalEnd(language))
        // Attribution for the photo wall, right after the legal line (SPEC §1).
        var credits = AttributedString(" · " + LioSignInACopy.photoCredits(language))
        credits.link = Self.creditsLink
        text += credits
        return text
    }
}

/// The soft dark halo behind the wordmark and tagline (see `LioSignInAColors.brandHalo`).
struct LioSignInABrandHalo: View {
    var body: some View {
        GeometryReader { proxy in
            Ellipse()
                .fill(RadialGradient(colors: [Color(white: 0, opacity: LioSignInAColors.brandHalo),
                                              Color(white: 0, opacity: LioSignInAColors.brandHalo * 0.75),
                                              Color(white: 0, opacity: 0)],
                                     center: .center, startRadius: LioSignInAMetrics.gradientStart, endRadius: proxy.size.width / 2))
                .scaleEffect(x: 1, y: proxy.size.height / max(proxy.size.width, 1))
        }
        .padding(.horizontal, -48)
        .padding(.vertical, -20)
        .allowsHitTesting(false)
        .accessibilityHidden(true)
    }
}
#endif
