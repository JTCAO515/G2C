#if os(iOS)
import SwiftUI
import UIKit

extension UIScreen: LioShowCardScreen {}

struct LioShowCardScreenAnchor: UIViewRepresentable {
    let brightness: LioShowCardBrightness

    func makeUIView(context: Context) -> Anchor {
        let view = Anchor()
        view.brightness = brightness
        return view
    }

    func updateUIView(_ view: Anchor, context: Context) {}

    static func dismantleUIView(_ view: Anchor, coordinator: ()) {
        view.brightness?.disappear()
    }

    final class Anchor: UIView {
        weak var brightness: LioShowCardBrightness?

        override func didMoveToWindow() {
            super.didMoveToWindow()
            brightness?.attach(window?.windowScene?.screen)
        }
    }
}

/// The visitor-facing side uses the existing Chinese card content.
struct LioShowCardBrightFace: View {
    let content: LioShowCardContent
    let language: LioLanguage
    let identifierPrefix: String
    let flipBack: () -> Void

    var body: some View {
        GeometryReader { geometry in
            ViewThatFits(in: .vertical) {
                face(compact: false, height: geometry.size.height)
                face(compact: true, height: geometry.size.height)
                ScrollView { face(compact: true, height: geometry.size.height) }
            }
        }
        .background(LioTheme.onPhoto.ignoresSafeArea())
        .foregroundStyle(LioTheme.ShowCard.ink)
        .accessibilityElement(children: .contain)
        .accessibilityAction(named: Text(language.text("Turn card back", "翻回卡片")), flipBack)
        .accessibilityIdentifier(identifierPrefix + ".bright")
    }

    private func face(compact: Bool, height: CGFloat) -> some View {
        VStack(alignment: .leading, spacing: LioTheme.Spacing.lg) {
            // The sentence sits near the middle of the screen, where the person shown looks first (#2676).
            Spacer(minLength: 0)
            if let greeting = content.brightFace.greeting {
                Text(greeting).lioTypeface(.showCardPolite)
            }
            if let lead = content.leadZH {
                Text(lead).lioTypeface(.showCardPolite)
            }
            mainText(compact: compact)
                .fixedSize(horizontal: false, vertical: true)
                .accessibilityAddTraits(.isHeader)
                .accessibilityIdentifier(identifierPrefix + ".bright.name")
            if !content.detailsZH.isEmpty {
                Text(content.detailsZH.joined(separator: "\n"))
                    .lioTypeface(.showCardAddr)
                    .accessibilityIdentifier(identifierPrefix + ".bright.address")
            }
            if let note = content.noteZH {
                Text(note).lioTypeface(.showCardPolite)
            }
            if let closing = content.brightFaceClosing {
                Text(verbatim: closing).lioTypeface(.showCardPolite)
            }
            Spacer(minLength: 0)
            if content.presentation != .allergy {
                HStack(spacing: LioTheme.Spacing.xs) {
                    ZStack {
                        LioSeal("", size: .small, accessibilityLabel: "")
                        LioEyes(state: .wide, size: .inline, palette: .onVermilion)
                    }
                    .accessibilityHidden(true)
                    Text(verbatim: "Go2China").lioTypeface(.meta)
                }
            }
        }
        .padding(LioTheme.Spacing.lg)
        .frame(minHeight: height, alignment: .topLeading)
        .frame(maxWidth: .infinity, alignment: .leading)
        .contentShape(Rectangle())
        .onTapGesture(perform: flipBack)
    }

    @ViewBuilder private func mainText(compact: Bool) -> some View {
        if compact {
            Text(content.brightFace.main).font(LioTheme.ShowCard.compactMain)
                .lineSpacing(LioTheme.ShowCard.compactLineSpacing)
        } else {
            Text(content.brightFace.main).lioTypeface(.showCardZH)
        }
    }
}

extension LioTheme {
    enum ShowCard {
        static let ink = Color.black
        static let compactMain = Font.custom("PingFangSC-Semibold", size: 24, relativeTo: .largeTitle)
        static let compactLineSpacing: CGFloat = 24 * 0.18
    }
}
#endif
