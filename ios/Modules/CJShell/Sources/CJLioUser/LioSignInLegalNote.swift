#if os(iOS)
import SwiftUI

/// JT 12-15: no consent page stands in front of signing in. The page says what signing in means and links the
/// published Terms of Service and Privacy Policy on the website. Used by the pages that are not design A, which has
/// its own line (`LioSignInALegal`).
struct LioSignInLegalNote: View {
    let language: LioLanguage

    private static let privacyURL = LioAppStoreReleaseFeature.privacyURL
    private static let termsURL = LioAppStoreReleaseFeature.termsURL

    var body: some View {
        Text(text)
            .font(.footnote)
            .foregroundStyle(LioSignInPalette.inkSecondary)
            .tint(LioSignInPalette.ink)
            .multilineTextAlignment(.center)
            .fixedSize(horizontal: false, vertical: true)
            .frame(maxWidth: .infinity)
            .accessibilityIdentifier("lio.signin.legal")
    }

    private var text: AttributedString {
        var text = AttributedString(LioSignInACopy.legalLead(language))
        var terms = AttributedString(LioSignInACopy.terms(language))
        terms.inlinePresentationIntent = .stronglyEmphasized
        terms.link = Self.termsURL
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
