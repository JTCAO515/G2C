#if os(iOS)
import SwiftUI

struct LioToolGroupHeading: View {
    let group: LioToolCatalog.Group
    let language: LioLanguage

    var body: some View {
        HStack(spacing: LioTheme.Spacing.xs) {
            LioGlyphBadge(group.glyph, size: .header, tint: group == .transit ? .porcelain : .vermilion)
            Text(group.title(language))
                .lioTypeface(.section)
                .foregroundStyle(LioTheme.ink)
                .accessibilityAddTraits(.isHeader)
                .accessibilityIdentifier("lio.tools.group." + group.rawValue)
        }
    }
}
#endif
