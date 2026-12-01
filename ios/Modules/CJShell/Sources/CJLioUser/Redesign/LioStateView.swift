#if os(iOS)
import SwiftUI

enum LioStateKind: String {
    case empty, error, offline

    var eyes: LioEyes.State {
        switch self {
        case .empty: .idle
        case .error: .look(.down)
        case .offline: .closed
        }
    }

    init(failure: Error) {
        if let error = failure as? URLError,
           [.notConnectedToInternet, .networkConnectionLost, .dataNotAllowed].contains(error.code) {
            self = .offline
        } else {
            self = .error
        }
    }

    static var redesignEnabled: Bool {
        #if DEBUG
        if ProcessInfo.processInfo.arguments.contains("--lio-rd-tool-states") { return true }
        #endif
        return LioRedesignFlags.current[.eyes]
    }
}

struct LioStateView<Message: View, Action: View>: View {
    let kind: LioStateKind
    let title: String
    let identifier: String
    @ViewBuilder let message: () -> Message
    @ViewBuilder let action: () -> Action

    var body: some View {
        VStack(spacing: LioTheme.Spacing.sm) {
            LioEyes(state: kind.eyes, size: .large)
                .accessibilityHidden(true)
            Text(title)
                .lioTypeface(.cardTitle)
                .foregroundStyle(LioTheme.ink)
                .accessibilityAddTraits(.isHeader)
                .accessibilityIdentifier(identifier)
            message()
                .lioTypeface(.secondary)
                .foregroundStyle(LioTheme.inkSecondary)
            action()
        }
        .multilineTextAlignment(.center)
        .frame(maxWidth: .infinity)
        .padding(LioTheme.Spacing.md)
        .accessibilityElement(children: .contain)
        .accessibilityIdentifier(identifier + ".state." + kind.rawValue)
    }
}

extension LioStateView where Message == EmptyView {
    init(kind: LioStateKind, title: String, identifier: String, @ViewBuilder action: @escaping () -> Action) {
        self.init(kind: kind, title: title, identifier: identifier, message: { EmptyView() }, action: action)
    }
}

extension LioStateView where Message == EmptyView, Action == EmptyView {
    init(kind: LioStateKind, title: String, identifier: String) {
        self.init(kind: kind, title: title, identifier: identifier, action: { EmptyView() })
    }
}
extension View {
    @ViewBuilder func lioStateNotice(_ kind: LioStateKind, title: String, identifier: String) -> some View {
        if LioStateKind.redesignEnabled {
            LioStateView(kind: kind, title: title, identifier: identifier)
        } else {
            self
        }
    }
}
#endif
