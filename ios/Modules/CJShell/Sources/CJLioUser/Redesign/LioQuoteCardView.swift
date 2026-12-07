#if os(iOS)
import SwiftUI

public struct LioQuoteCardView: View {
    public static let pixels: CGSize = LioTheme.Share.card

    let text: String
    let language: LioLanguage
    /// #2340: the full-body lion in the bottom-right corner; nil keeps the card as it was before the share lions.
    var lion: LioChatHomePose?

    public init(text: String, language: LioLanguage) {
        self.text = text
        self.language = language
    }

    init(text: String, language: LioLanguage, lion: LioChatHomePose?) {
        self.text = text
        self.language = language
        self.lion = lion
    }

    public var body: some View {
        VStack(alignment: .leading, spacing: LioTheme.Share.gap) {
            if let lion {
                quote
                    .minimumScaleFactor(0.7)
                    .frame(maxHeight: .infinity, alignment: .center)
                lionFooter(lion)
            } else {
                quote
                    .frame(maxHeight: .infinity, alignment: .center)
                HStack {
                    LioShareSignature(language: language, caption: LioShareCopy.quoteSignature)
                    Spacer()
                    seal
                }
            }
        }
        .padding(LioTheme.Share.inset)
        .frame(width: Self.pixels.width, height: Self.pixels.height, alignment: .leading)
        .foregroundStyle(LioTheme.ink)
        .background(LioTheme.paper)
    }

    private var quote: some View {
        Text(verbatim: LioShareCopy.quoteExcerpt(text))
            .font(LioTheme.Share.Role.quote.font)
            .lineSpacing(LioTheme.Share.quoteLeading)
    }

    private var seal: some View {
        LioSeal("印", style: .outline, size: .small, accessibilityLabel: LioShareCopy.quoteSeal.text(language))
            .scaleEffect(2)
            .accessibilityHidden(true)
    }

    /// One lion per picture: the signature drops its round portrait while the lion stands beside the seal.
    private func lionFooter(_ lion: LioChatHomePose) -> some View {
        HStack(alignment: .bottom, spacing: LioTheme.Share.gap) {
            LioShareSignature(language: language, caption: LioShareCopy.quoteSignature, showsPortrait: false)
            Spacer(minLength: 0)
            seal
                .frame(width: LioTheme.SealSize.small.sealWidth * 2, height: LioTheme.SealSize.small.sealHeight * 2)
            Group {
                if let image = LioRedesignAssets.image(id: lion.assetID) {
                    image.resizable().scaledToFit()
                } else {
                    LioPortrait(size: LioTheme.Share.portrait)
                }
            }
            .frame(width: LioTheme.Share.quoteLion, height: LioTheme.Share.quoteLion, alignment: .bottom)
            .accessibilityHidden(true)
        }
    }
}
#endif
