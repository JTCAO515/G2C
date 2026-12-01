import CoreText
import Foundation
import OSLog

public enum LioRedesignFont {
    static let name = "LioTravelSerifSC-Heavy"
    static let fallbackName = "PingFangSC-Semibold"
    static let fileURL = Bundle.module.url(forResource: name, withExtension: "otf", subdirectory: "Fonts")

    private static let coverage: CharacterSet? = {
        guard let fileURL else {
            logger.error("Lio display font is missing from the resource bundle.")
            return nil
        }
        var error: Unmanaged<CFError>?
        guard CTFontManagerRegisterFontsForURL(fileURL as CFURL, .process, &error) else {
            if let registrationError = error?.takeRetainedValue() {
                let code = CFErrorGetCode(registrationError)
                logger.error("Lio display font registration failed with code \(code).")
            }
            return nil
        }
        let font = CTFontCreateWithName(name as CFString, 17, nil)
        return CTFontCopyCharacterSet(font) as CharacterSet
    }()

    private static let logger = Logger(subsystem: "space.go2china", category: "LioRedesignFont")

    /// Registers the bundled subset once for this process. Font failure keeps the app on PingFang.
    public static func register() {
        _ = coverage
    }

    static func fontName(for text: String?) -> String {
        guard let text, let coverage, text.unicodeScalars.allSatisfy(coverage.contains) else {
            return fallbackName
        }
        return name
    }
}
