import SwiftUI
#if os(iOS)
import UIKit
#endif

public struct LioHaptics: Sendable {
    public enum Event: Equatable, Sendable {
        case sent, selection, pressDown, pressDone, flip, wake, warning
    }

    private let emit: @MainActor @Sendable (Event) -> Void

    public init(emit: @escaping @MainActor @Sendable (Event) -> Void) {
        self.emit = emit
    }

    @MainActor public func play(_ event: Event) {
        emit(event)
    }

    public static let system = LioHaptics { event in
        #if os(iOS)
        switch event {
        case .sent:
            UIImpactFeedbackGenerator(style: .light).impactOccurred()
        case .selection:
            UISelectionFeedbackGenerator().selectionChanged()
        case .pressDown:
            UIImpactFeedbackGenerator(style: .rigid).impactOccurred(intensity: 0.9)
        case .pressDone:
            UINotificationFeedbackGenerator().notificationOccurred(.success)
        case .flip:
            UIImpactFeedbackGenerator(style: .medium).impactOccurred()
        case .wake:
            UIImpactFeedbackGenerator(style: .soft).impactOccurred()
        case .warning:
            UINotificationFeedbackGenerator().notificationOccurred(.warning)
        }
        #endif
    }
}

extension EnvironmentValues {
    @Entry public var lioHaptics = LioHaptics.system
}
