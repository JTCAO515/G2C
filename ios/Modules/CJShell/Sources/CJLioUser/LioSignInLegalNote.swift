#if os(iOS)
import SwiftUI

/// JT 12-15: no consent page stands in front of signing in. The page says what signing in means and links the terms
/// (the in-App notice) and the privacy policy (the website). Used by the pages that are not design A, which has its own
/// line (`LioSignInALegal`).
struct LioSignInLegalNote: View {
    let language: LioLanguage
    @State private var showingTerms = false

    private static let privacyURL = URL(string: "https://go2china.space/privacy")!
    private static let termsLink = URL(string: "lio-signin://terms")!

    var body: some View {
        Text(text)
            .font(.footnote)
            .foregroundStyle(LioSignInPalette.inkSecondary)
            .tint(LioSignInPalette.ink)
            .multilineTextAlignment(.center)
            .fixedSize(horizontal: false, vertical: true)
            .frame(maxWidth: .infinity)
            .accessibilityIdentifier("lio.signin.legal")
            .environment(\.openURL, OpenURLAction { url in
                if url == Self.termsLink { showingTerms = true; return .handled }
                return .systemAction(url)
            })
            .sheet(isPresented: $showingTerms) {
                NavigationStack {
                    LioDemoNoticePage(language: language) {
                        Button { showingTerms = false } label: {
                            Text(language.text("Close", "关闭")).frame(minHeight: 44)
                        }
                        .buttonStyle(.bordered)
                        .accessibilityIdentifier("lio.signin.terms.close")
                    }
                }
            }
    }

    private var text: AttributedString {
        var text = AttributedString(LioSignInACopy.legalLead(language))
        var terms = AttributedString(LioSignInACopy.terms(language))
        terms.inlinePresentationIntent = .stronglyEmphasized
        terms.link = Self.termsLink
        var privacy = AttributedString(LioSignInACopy.privacy(language))
        privacy.inlinePresentationIntent = .stronglyEmphasized
        privacy.link = Self.privacyURL
        text += terms
        text += AttributedString(LioSignInACopy.legalJoin(language))
        text += privacy
        text += AttributedString(LioSignInACopy.legalEnd(language))
        return text
    }
}
#endif
