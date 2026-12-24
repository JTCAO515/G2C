import SwiftUI
#if os(iOS)
import UIKit
#endif

public struct LioHaptics: Sendable {
    /// Minimum cooldown interval applied to high-frequency `.selection` and `.lightTap` (`.sent`) cues.
    public static let defaultCooldown: TimeInterval = 0.03

    public enum Event: String, CaseIterable, Equatable, Sendable {
        case sent, selection, pressDown, pressDone, flip, wake, warning, error

        /// Semantic alias for light card or control taps (`.sent` light impact).
        public static let lightTap: Event = .sent
        /// Semantic alias for successful completions (`.pressDone` success notification).
        public static let success: Event = .pressDone

        /// Returns whether this event participates in high-frequency tap debouncing.
        public var isDebounced: Bool {
            switch self {
            case .selection, .sent: true
            case .pressDown, .pressDone, .flip, .wake, .warning, .error: false
            }
        }
    }

    @MainActor
    private final class DebounceState {
        private var lastPlayed: [Event: TimeInterval] = [:]

        func shouldEmit(_ event: Event, cooldown: TimeInterval, now: TimeInterval) -> Bool {
            guard cooldown > 0, event.isDebounced else { return true }
            if let previous = lastPlayed[event], now - previous < cooldown {
                return false
            }
            lastPlayed[event] = now
            return true
        }
    }

    private let emit: @MainActor @Sendable (Event) -> Void
    private let preparer: @MainActor @Sendable (Event) -> Void
    private let cooldown: TimeInterval
    private let now: @MainActor @Sendable () -> TimeInterval
    private let debounceState: DebounceState

    public init(
        emit: @escaping @MainActor @Sendable (Event) -> Void,
        prepare: @escaping @MainActor @Sendable (Event) -> Void = { _ in },
        cooldown: TimeInterval = LioHaptics.defaultCooldown,
        now: @escaping @MainActor @Sendable () -> TimeInterval = { ProcessInfo.processInfo.systemUptime }
    ) {
        self.emit = emit
        self.preparer = prepare
        self.cooldown = max(0, cooldown)
        self.now = now
        self.debounceState = DebounceState()
    }

    @MainActor public func play(_ event: Event) {
        guard debounceState.shouldEmit(event, cooldown: cooldown, now: now()) else { return }
        emit(event)
    }

    /// Optional hint to wake the Taptic Engine immediately before a gesture completes.
    @MainActor public func prepare(_ event: Event) {
        preparer(event)
    }

    public static let system = LioHaptics(
        emit: { event in
            #if os(iOS)
            LioSystemHapticsDriver.shared.play(event)
            #endif
        },
        prepare: { event in
            #if os(iOS)
            LioSystemHapticsDriver.shared.prepare(event)
            #endif
        }
    )
}

#if os(iOS)
/// Reuses UIKit feedback generators on the main actor to avoid allocation jitter on frequent taps.
@MainActor
private final class LioSystemHapticsDriver {
    static let shared = LioSystemHapticsDriver()

    private let lightImpact = UIImpactFeedbackGenerator(style: .light)
    private let mediumImpact = UIImpactFeedbackGenerator(style: .medium)
    private let softImpact = UIImpactFeedbackGenerator(style: .soft)
    private let rigidImpact = UIImpactFeedbackGenerator(style: .rigid)
    private let selectionGenerator = UISelectionFeedbackGenerator()
    private let notificationGenerator = UINotificationFeedbackGenerator()

    private init() {}

    func prepare(_ event: LioHaptics.Event) {
        switch event {
        case .sent: lightImpact.prepare()
        case .selection: selectionGenerator.prepare()
        case .pressDown: rigidImpact.prepare()
        case .pressDone, .warning, .error: notificationGenerator.prepare()
        case .flip: mediumImpact.prepare()
        case .wake: softImpact.prepare()
        }
    }

    func play(_ event: LioHaptics.Event) {
        switch event {
        case .sent:
            lightImpact.impactOccurred()
        case .selection:
            selectionGenerator.selectionChanged()
        case .pressDown:
            rigidImpact.impactOccurred(intensity: 0.9)
        case .pressDone:
            notificationGenerator.notificationOccurred(.success)
        case .flip:
            mediumImpact.impactOccurred()
        case .wake:
            softImpact.impactOccurred()
        case .warning:
            notificationGenerator.notificationOccurred(.warning)
        case .error:
            notificationGenerator.notificationOccurred(.error)
        }
    }
}
#endif

extension EnvironmentValues {
    @Entry public var lioHaptics = LioHaptics.system
}
