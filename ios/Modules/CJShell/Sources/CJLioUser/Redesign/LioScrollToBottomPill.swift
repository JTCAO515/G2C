import SwiftUI

/// Pure, cross-platform state machine for smart anti-scroll-hijack behavior (Wave U2).
/// When the traveler scrolls up to read history, incoming messages increment `unreadCount`
/// without ever snapping the viewport back to the bottom.
public struct LioScrollFollowState: Equatable, Sendable {
    public static let defaultBottomThreshold: CGFloat = 64
    public static let detachHysteresisMultiplier: CGFloat = 1.5

    public private(set) var isFollowing: Bool = true
    public private(set) var isNearBottom: Bool = true
    public private(set) var unreadCount: Int = 0

    public init(isFollowing: Bool = true, isNearBottom: Bool = true, unreadCount: Int = 0) {
        self.isFollowing = isFollowing
        self.isNearBottom = isNearBottom
        self.unreadCount = max(0, unreadCount)
    }

    /// Whether the floating scroll-to-bottom pill should be visible.
    public func showsPill(hasMessages: Bool) -> Bool {
        hasMessages && !isFollowing
    }

    /// Called when the user explicitly drags upward to read earlier messages.
    public mutating func userScrolledUp() {
        isFollowing = false
        isNearBottom = false
    }

    /// Updates bottom proximity from scroll geometry.
    /// Reaching the bottom re-engages auto-follow and clears unread counts; streaming growth alone
    /// never steals focus unless `allowDetach` is explicitly true (e.g., user-driven scroll).
    public mutating func updateScrollGeometry(
        distanceFromBottom: CGFloat,
        threshold: CGFloat = LioScrollFollowState.defaultBottomThreshold,
        allowDetach: Bool = false
    ) {
        let clamped = max(0, distanceFromBottom)
        let near = clamped <= threshold
        isNearBottom = near
        if near {
            isFollowing = true
            unreadCount = 0
        } else if allowDetach && clamped > threshold * Self.detachHysteresisMultiplier {
            isFollowing = false
        }
    }

    /// Records a newly arrived message turn while detached (never forces `isFollowing` back to true).
    public mutating func receiveNewTurn(count: Int = 1) {
        guard !isFollowing, count > 0 else { return }
        unreadCount += count
    }

    /// Records incremental streaming text for the active turn without inflating the badge per token.
    public mutating func receiveStreamingChunk() {
        guard !isFollowing else { return }
        unreadCount = max(unreadCount, 1)
    }

    /// Re-engages following and resets unread count when tapping the pill or sending a new prompt.
    public mutating func jumpToBottom() {
        isFollowing = true
        isNearBottom = true
        unreadCount = 0
    }

    public mutating func reset() {
        self = LioScrollFollowState()
    }
}

/// Shared geometry, accessibility, and motion tokens for `LioScrollToBottomPill`.
public enum LioScrollToBottomMetrics {
    public static let defaultIdentifier = "lio.chat.scrollToBottom"
    public static let diameter: CGFloat = 44
    public static let badgeCap = 99
    public static let springResponse: Double = 0.30
    public static let springDamping: Double = 0.78
    public static let pulseCycle: Double = 1.6

    public static func badgeText(unreadCount: Int) -> String? {
        guard unreadCount > 0 else { return nil }
        return unreadCount > badgeCap ? "\(badgeCap)+" : "\(unreadCount)"
    }

    public static func presentationAnimation(reduceMotion: Bool) -> Animation? {
        LioTheme.Motion.animation(
            .spring(response: springResponse, dampingFraction: springDamping),
            reduceMotion: reduceMotion
        )
    }

    public static func shouldPulseBadge(unreadCount: Int, reduceMotion: Bool, isAppActive: Bool) -> Bool {
        unreadCount > 0 && !reduceMotion && isAppActive
    }

    public static func accessibilityValue(unreadCount: Int, language: LioLanguage) -> String {
        guard unreadCount > 0 else { return "" }
        if unreadCount == 1 {
            return language.text("1 new message", "1 条新消息")
        }
        return language.text("\(unreadCount) new messages", "\(unreadCount) 条新消息")
    }
}

#if os(iOS)
/// Liquid-glass circular "scroll to bottom" button with optional unread badge pulse.
/// Respects `accessibilityReduceMotion`, `accessibilityReduceTransparency`, and >= 44pt touch target.
struct LioScrollToBottomPill: View {
    let unreadCount: Int
    let language: LioLanguage
    var accessibilityIdentifier: String = LioScrollToBottomMetrics.defaultIdentifier
    let action: () -> Void

    @Environment(\.accessibilityReduceMotion) private var reduceMotion
    @Environment(\.scenePhase) private var scenePhase
    @Environment(\.lioHaptics) private var haptics
    @State private var pulsing = false

    private var pulseActive: Bool {
        LioScrollToBottomMetrics.shouldPulseBadge(
            unreadCount: unreadCount,
            reduceMotion: reduceMotion,
            isAppActive: scenePhase == .active
        )
    }

    var body: some View {
        let badge = LioScrollToBottomMetrics.badgeText(unreadCount: unreadCount)
        Button {
            haptics.play(.lightTap)
            action()
        } label: {
            Image(systemName: "arrow.down")
                .font(.body.weight(.semibold))
                .dynamicTypeSize(...DynamicTypeSize.xxxLarge)
                .foregroundStyle(LioGlassPalette.ink)
                .frame(width: LioScrollToBottomMetrics.diameter, height: LioScrollToBottomMetrics.diameter)
                .contentShape(Circle())
        }
        .buttonStyle(.plain)
        .lioFloatingSurface(Circle(), interactive: true, style: .clear)
        .overlay(alignment: .topTrailing) {
            if let badge {
                Text(verbatim: badge)
                    .font(.caption2.weight(.bold))
                    .foregroundStyle(LioTheme.onVermilion)
                    .lioNumericStyle(value: unreadCount)
                    .padding(.horizontal, unreadCount > 9 ? 5 : 4)
                    .frame(minWidth: 18, minHeight: 18)
                    .background(LioTheme.vermilion, in: Capsule())
                    .background {
                        if pulseActive {
                            Circle()
                                .stroke(LioTheme.vermilion.opacity(pulsing ? 0 : 0.55), lineWidth: 2)
                                .scaleEffect(pulsing ? 1.55 : 1)
                                .allowsHitTesting(false)
                                .accessibilityHidden(true)
                        }
                    }
                    .offset(x: 4, y: -4)
                    .allowsHitTesting(false)
                    .accessibilityHidden(true)
            }
        }
        .accessibilityLabel(language.text("Jump to latest", "回到最新"))
        .accessibilityValue(LioScrollToBottomMetrics.accessibilityValue(unreadCount: unreadCount, language: language))
        .accessibilityIdentifier(accessibilityIdentifier)
        .onAppear { syncPulse(active: pulseActive) }
        .onChange(of: pulseActive) { _, active in syncPulse(active: active) }
        .onDisappear { pulsing = false }
    }

    private func syncPulse(active: Bool) {
        var reset = Transaction()
        reset.disablesAnimations = true
        withTransaction(reset) { pulsing = false }
        guard active else { return }
        withAnimation(.easeOut(duration: LioScrollToBottomMetrics.pulseCycle / 2).repeatForever(autoreverses: false)) {
            pulsing = true
        }
    }
}
#endif
