import SwiftUI

extension LioTheme {
    public enum Typeface: Equatable, Sendable {
        case hanziHero, hanziTitle, hanziStop
        case displayEN, pageTitle, section, cardTitle, body, secondary, meta, kicker, timeMono
        case sealText(SealSize), sealSub, glyph(diameter: CGFloat)
        case showCardZH, showCardAddr, showCardPolite

        static let hanziHeroSize: CGFloat = 44
        static let hanziHeroMaximum: CGFloat = 64

        static func sealTextSize(_ size: SealSize) -> CGFloat {
            switch size {
            case .small: 11
            case .medium: 18
            case .large: 26
            }
        }

        var lineSpacing: CGFloat {
            switch self {
            case .hanziHero: Self.hanziHeroSize * 0.05
            case .hanziTitle: 28 * 0.10
            case .hanziStop: 17 * 0.25
            case .body: 4
            case .showCardZH: 34 * 0.18
            default: 0
            }
        }

        var tracking: CGFloat {
            switch self {
            case .kicker: 0.6
            case .sealSub: 1.2
            default: 0
            }
        }

        var minimumScaleFactor: CGFloat {
            self == .showCardZH ? 24.0 / 34 : 1
        }

        func font(heroSize: CGFloat, text: String?) -> Font {
            func displayFontName() -> String { LioRedesignFont.fontName(for: text) }
            switch self {
            case .hanziHero:
                return .custom(displayFontName(), fixedSize: min(heroSize, Self.hanziHeroMaximum))
            case .hanziTitle:
                return .custom(displayFontName(), size: 28, relativeTo: .title)
            case .hanziStop:
                return .custom(displayFontName(), size: 17, relativeTo: .headline)
            case .displayEN: return .system(.title2, design: .serif, weight: .semibold)
            case .pageTitle: return .system(.largeTitle, design: .serif, weight: .bold)
            case .section: return .system(.title3, weight: .semibold)
            case .cardTitle: return .system(.headline, weight: .semibold)
            case .body: return .body
            case .secondary: return .subheadline
            case .meta: return .footnote
            case .kicker: return .system(.caption, weight: .semibold)
            case .timeMono: return .footnote.monospacedDigit()
            case let .sealText(size): return .custom(displayFontName(), fixedSize: Self.sealTextSize(size))
            case .sealSub: return .system(size: 9, weight: .semibold)
            case let .glyph(diameter): return .custom(displayFontName(), fixedSize: diameter * 0.56)
            case .showCardZH: return .custom(LioRedesignFont.fallbackName, size: 34, relativeTo: .largeTitle)
            case .showCardAddr: return .custom(LioRedesignFont.fallbackName, size: 20, relativeTo: .title3)
            case .showCardPolite: return .custom("PingFangSC-Regular", size: 17, relativeTo: .body)
            }
        }
    }
}

private struct LioTypefaceModifier: ViewModifier {
    let role: LioTheme.Typeface
    let text: String?
    @ScaledMetric(relativeTo: .largeTitle) private var heroSize = LioTheme.Typeface.hanziHeroSize

    func body(content: Content) -> some View {
        content
            .font(role.font(heroSize: heroSize, text: text))
            .lineSpacing(role.lineSpacing)
            .tracking(role.tracking)
            .minimumScaleFactor(role.minimumScaleFactor)
    }
}

extension View {
    /// Pass the entire displayed string to use the bundled font when every character is covered.
    public func lioTypeface(_ role: LioTheme.Typeface, text: String? = nil) -> some View {
        modifier(LioTypefaceModifier(role: role, text: text))
    }
}
