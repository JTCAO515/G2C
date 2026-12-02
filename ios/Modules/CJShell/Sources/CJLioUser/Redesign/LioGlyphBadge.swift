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
    private let size: Size
    private let tint: Tint
    private let filled: Bool

    public init(_ glyph: Character, size: Size = .regular, tint: Tint = .vermilion, filled: Bool = false) {
        self.glyph = glyph
        self.size = size
        self.tint = glyph == "行" ? .porcelain : tint
        self.filled = filled
    }

    public var body: some View {
        Text(verbatim: String(glyph))
            .lioTypeface(.glyph(diameter: size.diameter), text: String(glyph))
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
    }
}
