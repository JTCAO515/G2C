#if os(iOS)
import SwiftUI

struct LioThinkingStatus: View {
    let text: String
    let symbol: String?
    let animating: Bool

    var body: some View {
        ZStack(alignment: .leading) {
            HStack(spacing: LioTheme.Spacing.xs) {
                if let symbol {
                    Image(systemName: symbol)
                        .font(.footnote)
                        .foregroundStyle(LioTheme.inkSecondary)
                        .accessibilityHidden(true)
                }
                LioShimmerText(text: text, animating: animating)
            }
            .id(text)
            .transition(animating
                ? .asymmetric(insertion: .offset(y: LioTheme.Spacing.sm).combined(with: .opacity), removal: .identity)
                : .identity)
        }
        .animation(animating ? LioTheme.Motion.thinkingStatus : nil, value: text)
    }
}

extension LioThinkingGaze {
    var eyesState: LioEyes.State {
        switch self {
        case .idle: .idle
        case .left: .look(.left)
        case .up: .look(.up)
        case .right: .look(.right)
        case .down: .look(.down)
        case .closed: .closed
        }
    }
}

extension LioTheme.Motion {
    static let thinkingStatus = Animation.easeOut(duration: 0.32)
}
#endif
