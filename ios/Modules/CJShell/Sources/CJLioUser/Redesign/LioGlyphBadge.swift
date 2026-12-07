import SwiftUI

public struct LioGlyphBadge: View {
    public enum Size: CaseIterable, Sendable {
        case compact, regular, header

        fileprivate var diameter: CGFloat {
            switch self {
            case .compact: LioTheme.GlyphBadge.compactDiameter
            case .regular: LioTheme.GlyphBadge.regularDiameter
            case .header: LioTheme.GlyphBadge.headerDiameter
            }
        }
    }

    public enum Tint: CaseIterable, Sendable {
        case vermilion, porcelain

        fileprivate var color: Color {
            self == .vermilion ? LioTheme.vermilion : LioTheme.porcelain
        }
    }

    private let glyph: Character
    private let symbol: String
    private let size: Size
    private let tint: Tint
    private let filled: Bool

    public init(_ glyph: Character, size: Size = .regular, tint: Tint = .vermilion, filled: Bool = false) {
        self.init(glyph, symbol: Self.symbolName(for: glyph), size: size, tint: tint, filled: filled)
    }

    /// #2347: the key's colours and frame with another pictogram, where two tools of one key sit side by side.
    init(_ glyph: Character, symbol: String, size: Size = .regular, tint: Tint = .vermilion, filled: Bool = false) {
        self.glyph = glyph
        self.symbol = symbol
        self.size = size
        self.tint = glyph == "行" ? .porcelain : tint
        self.filled = filled
    }

    /// The pictogram drawn for each category key (JT 2026-12-03, build 60 feedback: no Chinese characters as
    /// icons). Callers still pass the key they always did; the key itself is never shown.
    nonisolated static let symbols: [Character: String] = [
        "行": "tram.fill",
        "住": "bed.double.fill",
        "食": "fork.knife",
        "游": "binoculars.fill",
        "购": "bag.fill",
        "娱": "sparkles",
        "话": "bubble.left.and.bubble.right.fill",
        "钱": "creditcard.fill",
        "急": "cross.case.fill"
    ]

    /// A key without a pictogram of its own gets this one, so a new key cannot bring a character back.
    nonisolated static let fallbackSymbol = "mappin"

    nonisolated static func symbolName(for glyph: Character) -> String { symbols[glyph] ?? fallbackSymbol }

    public var body: some View {
        Image(systemName: symbol)
            .font(.system(size: size.diameter * LioTheme.GlyphBadge.symbolScale, weight: .semibold))
            .fixedSize()
            .foregroundStyle(filled ? LioTheme.onVermilion : tint.color)
            .frame(width: size.diameter, height: size.diameter)
            .background {
                if filled {
                    Circle().fill(tint.color)
                } else {
                    Circle().strokeBorder(tint.color, lineWidth: LioTheme.GlyphBadge.stroke)
                }
            }
            .accessibilityHidden(true)
    }
}

extension LioTheme {
    enum GlyphBadge {
        static let compactDiameter: CGFloat = 20
        static let regularDiameter: CGFloat = 24
        static let headerDiameter: CGFloat = 32
        static let stroke: CGFloat = 1.5
        /// The pictogram's point size as a share of the badge's diameter; like the character before it, it does
        /// not follow Dynamic Type.
        static let symbolScale: CGFloat = 0.5
    }
}
