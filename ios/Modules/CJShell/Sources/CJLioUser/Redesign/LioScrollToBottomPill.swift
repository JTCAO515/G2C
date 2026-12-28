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
    public private(set) var isUserInteracting: Bool = false

    /// True only when auto-follow is active AND the traveler is not actively touching/scrolling the list.
    public var shouldAutoScroll: Bool { isFollowing && !isUserInteracting }

    public init(isFollowing: Bool = true, isNearBottom: Bool = true, unreadCount: Int = 0, isUserInteracting: Bool = false) {
        self.isFollowing = isFollowing
        self.isNearBottom = isNearBottom
        self.unreadCount = max(0, unreadCount)
        self.isUserInteracting = isUserInteracting
    }

    /// Pauses or resumes streaming auto-scroll while the traveler's finger is touching or decelerating
    /// the scroll view so slow upward drags inside the 0–64pt bottom band never fight `scrollTo`.
    public mutating func setUserInteracting(_ interacting: Bool) {
        isUserInteracting = interacting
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
        isUserInteracting = false
    }

    public mutating func reset() {
        self = LioScrollFollowState()
    }
}

/// Thread-safe handle allowing `@MainActor` `LioScrollToBottomThrottle.deinit` to cancel any pending
/// trailing-edge sleep task without violating Swift 6 concurrency isolation.
private final class LioTrailingScrollTaskHandle: @unchecked Sendable {
    private let lock = NSLock()
    private var task: Task<Void, Never>?

    var isScheduled: Bool {
        lock.lock()
        defer { lock.unlock() }
        return task != nil
    }

    func installIfEmpty(_ makeTask: () -> Task<Void, Never>) {
        lock.lock()
        defer { lock.unlock() }
        guard task == nil else { return }
        task = makeTask()
    }

    func clear() {
        lock.lock()
        task = nil
        lock.unlock()
    }

    func cancel() {
        let old: Task<Void, Never>? = {
            lock.lock()
            defer { lock.unlock() }
            let existing = task
            task = nil
            return existing
        }()
        old?.cancel()
    }
}

/// Throttles streaming `scrollTo("lio.bottom")` requests to at most 12Hz (default 85ms)
/// with leading-edge responsiveness and a single coalesced trailing-edge flush so final
/// content always settles at the bottom without flooding ScrollView layout at 50Hz.
@MainActor
public final class LioScrollToBottomThrottle {
    /// 85ms (~11.76Hz) keeps streaming scroll-follow strictly at or below 12Hz.
    public static let defaultMinimumInterval: Duration = .milliseconds(85)

    public let minimumInterval: Duration
    private let nowProvider: @MainActor () -> ContinuousClock.Instant
    private let autoSchedule: Bool
    private var lastScrollInstant: ContinuousClock.Instant?
    private var pendingAction: (@MainActor () -> Void)?
    private let trailingTask = LioTrailingScrollTaskHandle()

    public var hasPendingScroll: Bool { pendingAction != nil }

    public init(
        minimumInterval: Duration = LioScrollToBottomThrottle.defaultMinimumInterval,
        autoSchedule: Bool = true,
        now: @escaping @MainActor () -> ContinuousClock.Instant = { ContinuousClock.now }
    ) {
        self.minimumInterval = minimumInterval
        self.autoSchedule = autoSchedule
        self.nowProvider = now
    }

    deinit {
        trailingTask.cancel()
    }

    /// Requests a scroll-to-bottom action. Runs immediately when `immediate == true` or
    /// when at least `minimumInterval` has elapsed since the previous scroll; otherwise
    /// coalesces onto one trailing-edge execution.
    public func request(immediate: Bool = false, perform: @escaping @MainActor () -> Void) {
        let now = nowProvider()
        if immediate {
            cancel()
            lastScrollInstant = now
            perform()
            return
        }
        if let last = lastScrollInstant, now - last < minimumInterval {
            pendingAction = perform
            scheduleTrailingIfNeeded(remaining: minimumInterval - (now - last))
            return
        }
        cancel()
        lastScrollInstant = now
        perform()
    }

    /// Flushes a coalesced trailing action when the interval has elapsed (for deterministic tests).
    @discardableResult
    public func flushIfDue() -> Bool {
        guard let action = pendingAction else { return false }
        let now = nowProvider()
        if let last = lastScrollInstant, now - last < minimumInterval {
            return false
        }
        trailingTask.cancel()
        pendingAction = nil
        lastScrollInstant = now
        action()
        return true
    }

    /// Cancels any pending trailing scroll (e.g., when the traveler scrolls up or leaves the view).
    public func cancel() {
        trailingTask.cancel()
        pendingAction = nil
    }

    public func reset() {
        cancel()
        lastScrollInstant = nil
    }

    private func scheduleTrailingIfNeeded(remaining: Duration) {
        guard autoSchedule, !trailingTask.isScheduled else { return }
        trailingTask.installIfEmpty {
            Task { @MainActor [weak self] in
                if remaining > .zero {
                    do {
                        try await Task.sleep(for: remaining)
                    } catch {
                        return
                    }
                }
                guard !Task.isCancelled, let self else { return }
                self.trailingTask.clear()
                guard let action = self.pendingAction else { return }
                self.pendingAction = nil
                self.lastScrollInstant = self.nowProvider()
                action()
            }
        }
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
        let ruLabel: String = switch LioPluralCategory.integer(unreadCount, for: .russian) {
        case .one: "\(unreadCount) новое сообщение"
        case .few: "\(unreadCount) новых сообщения"
        case .zero, .two, .many, .other: "\(unreadCount) новых сообщений"
        }
        return language.pick(
            en: unreadCount == 1 ? "1 new message" : "\(unreadCount) new messages",
            zh: "\(unreadCount) 条新消息",
            fr: unreadCount == 1 ? "1 nouveau message" : "\(unreadCount) nouveaux messages",
            ja: "新着メッセージ \(unreadCount) 件",
            ru: ruLabel,
            es: unreadCount == 1 ? "1 mensaje nuevo" : "\(unreadCount) mensajes nuevos",
            ko: "새 메시지 \(unreadCount)개",
            de: unreadCount == 1 ? "1 neue Nachricht" : "\(unreadCount) neue Nachrichten"
        )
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
        .accessibilityLabel(language.pick(
            en: "Jump to latest",
            zh: "回到最新",
            fr: "Aller au dernier message",
            ja: "最新へ移動",
            ru: "К последнему сообщению",
            es: "Ir al último mensaje",
            ko: "최신 메시지로 이동",
            de: "Zum Neuesten springen"
        ))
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
