import CoreText
import Foundation
import OSLog

/// #1934: Roboto Medium for the "Sign in with Google" title only (Google's sign-in branding). The bundled file is
/// Google Fonts' variable Roboto; `Roboto-Medium` is its weight-500 instance. Sources, sizes and digests are in
/// `Resources/SignInFonts/NOTICE.md`. If the font cannot be registered the button keeps the system font.
enum LioSignInFont {
    static let googleTitle = "Roboto-Medium"
    static let fileURL = Bundle.module.url(forResource: "Roboto[wdth,wght]", withExtension: "ttf")

    /// Registers the font once for this process; true when the Medium instance is available.
    static let available: Bool = {
        guard let fileURL else {
            logger.error("Sign-in button font is missing from the resource bundle.")
            return false
        }
        var error: Unmanaged<CFError>?
        if !CTFontManagerRegisterFontsForURL(fileURL as CFURL, .process, &error) {
            // Already registered in this process is fine; anything else falls back to the system font.
            let code = error.map { CFErrorGetCode($0.takeRetainedValue()) } ?? 0
            if code != CTFontManagerError.alreadyRegistered.rawValue {
                logger.error("Sign-in button font registration failed with code \(code).")
                return false
            }
        }
        return CTFontCopyPostScriptName(CTFontCreateWithName(googleTitle as CFString, 17, nil)) as String == googleTitle
    }()

    private static let logger = Logger(subsystem: "space.go2china", category: "LioSignInFont")
}
