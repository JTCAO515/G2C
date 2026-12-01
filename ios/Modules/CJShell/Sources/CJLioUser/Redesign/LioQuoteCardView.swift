#if os(iOS)
import SwiftUI

public struct LioQuoteCardView: View {
    public static let pixels: CGSize = LioTheme.Share.card

    let text: String
    let language: LioLanguage

    public init(text: String, language: LioLanguage) {
        self.text = text
        self.language = language
    }

    static func excerpt(_ text: String) -> String {
        let prefix = text.prefix(280)
        return prefix.endIndex == text.endIndex ? text : String(prefix) + "…"
    }

    public var body: some View {
        VStack(alignment: .leading, spacing: LioTheme.Share.gap) {
            Text(verbatim: Self.excerpt(text))
                .font(LioTheme.Share.Role.quote.font)
                .lineSpacing(LioTheme.Share.quoteLeading)
                .frame(maxHeight: .infinity, alignment: .center)
            HStack {
                LioShareSignature(language: language, caption: .init(en: "Lio · Go2China", zh: "Lio · Go2China"))
                Spacer()
                LioSeal("印", style: .outline, size: .small, accessibilityLabel: language.text("Lio seal", "Lio 印章"))
                    .scaleEffect(2)
                    .accessibilityHidden(true)
            }
        }
        .padding(LioTheme.Share.inset)
        .frame(width: Self.pixels.width, height: Self.pixels.height, alignment: .leading)
        .foregroundStyle(LioTheme.ink)
        .background(LioTheme.paper)
    }
}
#endif
