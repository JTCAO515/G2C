import SwiftUI
#if os(iOS)
import UIKit
#endif

public struct LioHaptics: Sendable {
    public enum Event: String, CaseIterable, Equatable, Sendable {
        case sent, selection, pressDown, pressDone, flip, wake, warning, error

        /// Semantic alias for light card or control taps (`.sent` light impact).
        public static let lightTap: Event = .sent
        /// Semantic alias for successful completions (`.pressDone` success notification).
        public static let success: Event = .pressDone
    }

    private let emit: @MainActor @Sendable (Event) -> Void
    private let preparer: @MainActor @Sendable (Event) -> Void

    public init(
        emit: @escaping @MainActor @Sendable (Event) -> Void,
        prepare: @escaping @MainActor @Sendable (Event) -> Void = { _ in }
    ) {
        self.emit = emit
        self.preparer = prepare
    }

    @MainActor public func play(_ event: Event) {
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
