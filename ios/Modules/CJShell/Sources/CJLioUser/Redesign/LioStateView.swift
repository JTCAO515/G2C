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

    /// The bundled lion sticker for this state (#2330): sheepish with paws spread for an error, curled up asleep
    /// while offline (both as the sticker list #2138 intended), and walking off with a backpack when nothing was found.
    var stickerID: String {
        switch self {
        case .empty: "lio.sticker.walk"
        case .error: "lio.sticker.oops"
        case .offline: "lio.sticker.sleep"
        }
    }

    static var redesignEnabled: Bool {
        #if DEBUG
        if ProcessInfo.processInfo.arguments.contains("--lio-rd-tool-states") { return true }
        #endif
        return LioRedesignFlags.current[.eyes]
    }

    /// Off by default (G2C_RD_LION_STATES_ENABLED). Off, the states keep build 60's eyes.
    static var lionEnabled: Bool {
        #if DEBUG
        if ProcessInfo.processInfo.arguments.contains("--lio-rd-lion-states") { return true }
        #endif
        return LioRedesignFlags.current[.lionStates]
    }
}

#if os(iOS)
struct LioStateView<Message: View, Action: View>: View {
    let kind: LioStateKind
    let title: String
    let identifier: String
    @ViewBuilder let message: () -> Message
    @ViewBuilder let action: () -> Action
    var lionEnabled = LioStateKind.lionEnabled

    @Environment(\.dynamicTypeSize) private var dynamicTypeSize

    var body: some View {
        VStack(spacing: LioTheme.Spacing.sm) {
            figure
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

    /// The lion is decoration: the title beside it says what happened. Without the bundled sticker, the eyes.
    @ViewBuilder private var figure: some View {
        if lionEnabled, let image = LioRedesignAssets.image(id: kind.stickerID) {
            let side = dynamicTypeSize.isAccessibilitySize ? LioTheme.StateLion.compact : LioTheme.StateLion.side
            image.resizable().scaledToFit()
                .frame(width: side, height: side)
        } else {
            LioEyes(state: kind.eyes, size: .large)
        }
    }
}

extension LioTheme {
    /// The state lion stands a little smaller than the one on the empty chat, so the message stays the focus.
    enum StateLion {
        static let side: CGFloat = 112
        /// At accessibility text sizes the words need the room.
        static let compact: CGFloat = 72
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
