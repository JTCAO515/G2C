#if os(iOS)
import SwiftUI

struct LioToolSuggestionRow: View {
    let stage: LioTripStage
    let hour: Int
    let available: Set<LioTool>
    let language: LioLanguage
    let open: (LioRoute) -> Void

    @Environment(\.dynamicTypeSize) private var typeSize
    @ScaledMetric(relativeTo: .footnote) private var accessibleTileSize = 72.0

    var body: some View {
        let tools = LioToolSuggestions.pick(stage: stage, hour: hour, available: available)
        if !tools.isEmpty {
            VStack(alignment: .leading, spacing: LioTheme.Spacing.xs) {
                Text(language.text("Useful right now", "此刻用得上"))
                    .lioTypeface(.section)
                    .foregroundStyle(LioTheme.ink)
                    .accessibilityAddTraits(.isHeader)
                    .accessibilityIdentifier("lio.tools.suggestions.title")
                ScrollView(.horizontal) {
                    HStack(spacing: LioTheme.Spacing.xs) {
                        ForEach(tools, id: \.self) { tool in
                            if let route = LioToolSuggestions.route(for: tool, stage: stage, hour: hour) {
                                tile(tool, route: route)
                            }
                        }
                    }
                }
                .scrollIndicators(.hidden)
            }
        }
    }

    private func tile(_ tool: LioTool, route: LioRoute) -> some View {
        let group = LioToolCatalog.groupsByTool[tool]
        let name = tool.name(language)
        let lines = name.contains(" ") ? 2 : 1
        let size = typeSize.isAccessibilitySize ? accessibleTileSize : 72
        return Button {
            open(route)
        } label: {
            VStack(spacing: LioTheme.Spacing.xxs) {
                if let group {
                    LioGlyphBadge(group.glyph, size: .header, tint: group == .transit ? .porcelain : .vermilion)
                }
                Text(name)
                    .lioTypeface(.meta)
                    .foregroundStyle(LioTheme.ink)
                    .lineLimit(typeSize.isAccessibilitySize ? nil : lines)
                    .minimumScaleFactor(typeSize.isAccessibilitySize ? 1 : 0.75)
                    .allowsTightening(!typeSize.isAccessibilitySize)
                    .fixedSize(horizontal: false, vertical: true)
                    .multilineTextAlignment(.center)
            }
            .padding(.horizontal, LioTheme.Spacing.xxs)
            .frame(width: size)
            .frame(minHeight: size)
            .lioCard(RoundedRectangle(cornerRadius: LioTheme.Radius.small))
        }
        .buttonStyle(.plain)
        .accessibilityLabel(name)
        .accessibilityIdentifier("lio.tools.suggestion." + tool.rawValue)
    }

}
#endif
