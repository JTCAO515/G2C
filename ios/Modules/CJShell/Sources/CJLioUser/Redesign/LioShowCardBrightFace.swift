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
            ScrollView {
                VStack(alignment: .leading, spacing: LioTheme.Spacing.lg) {
                    Text(content.presentation.greeting)
                        .lioTypeface(.showCardPolite)
                    if let lead = content.leadZH {
                        Text(lead).lioTypeface(.showCardPolite)
                    }
                    Text(content.mainZH)
                        .lioTypeface(.showCardZH)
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
                    if !content.detailsZH.contains("谢谢！") {
                        Text(verbatim: "谢谢！").lioTypeface(.showCardPolite)
                    }
                    Spacer(minLength: 0)
                    HStack(spacing: LioTheme.Spacing.xs) {
                        ZStack {
                            LioSeal("", size: .small, accessibilityLabel: "")
                            LioEyes(state: .wide, size: .inline, palette: .onVermilion)
                        }
                        .accessibilityHidden(true)
                        Text(verbatim: "Go2China").lioTypeface(.meta)
                    }
                }
                .padding(LioTheme.Spacing.lg)
                .frame(minHeight: geometry.size.height, alignment: .topLeading)
                .frame(maxWidth: .infinity, alignment: .leading)
                .contentShape(Rectangle())
                .onTapGesture(perform: flipBack)
            }
        }
        .background(LioTheme.onPhoto.ignoresSafeArea())
        .foregroundStyle(.black)
        .accessibilityElement(children: .contain)
        .accessibilityAction(named: Text(language.text("Turn card back", "翻回卡片")), flipBack)
        .accessibilityIdentifier(identifierPrefix + ".bright")
    }
}
#endif
