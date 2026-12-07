#if os(iOS)
import SwiftUI
import UIKit

extension EnvironmentValues {
    @Entry var lioQuoteCardEnabled = LioRedesignFlags.current[.share]
}

extension View {
    func lioQuoteCardMenu(_ answer: String?, language: LioLanguage) -> some View {
        modifier(LioQuoteCardMenu(answer: answer, language: language))
    }
}

private struct LioQuoteCardMenu: ViewModifier {
    let answer: String?
    let language: LioLanguage
    @Environment(\.lioQuoteCardEnabled) private var enabled
    @Environment(\.colorScheme) private var colorScheme
    @State private var share: LioSharedImage?
    @State private var preview: LioQuoteCardPreview?
    @State private var failed = false

    private var title: String { language.text("Make a card", "做成卡片") }

    func body(content: Content) -> some View {
        if enabled, let answer, let displayed = LioReplyMarkdown.render(answer), !displayed.characters.isEmpty {
            let text = String(displayed.characters)
            content
                .contentShape(Rectangle())
                .contextMenu {
                    Button {
                        UIPasteboard.general.string = text
                    } label: {
                        Label(language.text("Copy", "复制"), systemImage: "doc.on.doc")
                    }
                    Button { makeCard(text) } label: {
                        Label(title, systemImage: "rectangle.portrait")
                    }
                    .accessibilityIdentifier("lio.answer.make-card")
                }
                .accessibilityAction(named: Text(title)) { makeCard(text) }
                .sheet(item: $share) { LioShareSheet($0).ignoresSafeArea() }
                // #2340: with the share lions on, the card opens as a preview first so the lion's pose can be changed.
                .sheet(item: $preview) { LioQuoteCardSheet(text: $0.text, language: language) }
                .alert(language.text("Couldn’t make this card", "未能生成卡片"), isPresented: $failed) {
                    Button(language.text("OK", "好"), role: .cancel) {}
                }
        } else {
            content
        }
    }

    private func makeCard(_ text: String) {
        if LioShareLion.enabled {
            preview = LioQuoteCardPreview(text: text)
            return
        }
        let card = LioQuoteCardView(text: text, language: language)
        guard let image = LioShareRenderer.render(card, pixels: LioQuoteCardView.pixels, colorScheme: colorScheme) else {
            failed = true
            return
        }
        share = LioSharedImage(image)
    }
}

private struct LioQuoteCardPreview: Identifiable {
    let id = UUID()
    let text: String
}
#endif
