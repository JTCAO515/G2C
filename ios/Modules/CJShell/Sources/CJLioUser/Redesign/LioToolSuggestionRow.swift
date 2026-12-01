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
        let glyph = glyph(for: tool)
        let size = typeSize.isAccessibilitySize ? accessibleTileSize : 72
        return Button {
            open(route)
        } label: {
            VStack(spacing: LioTheme.Spacing.xxs) {
                LioGlyphBadge(glyph, size: .header, tint: glyph == "行" ? .porcelain : .vermilion)
                Text(tool.name(language))
                    .lioTypeface(.meta)
                    .foregroundStyle(LioTheme.ink)
                    .lineLimit(2)
                    .multilineTextAlignment(.center)
            }
            .padding(.horizontal, LioTheme.Spacing.xxs)
            .frame(width: size, height: size)
            .lioCard(RoundedRectangle(cornerRadius: LioTheme.Radius.small))
        }
        .buttonStyle(.plain)
        .accessibilityLabel(tool.name(language))
        .accessibilityIdentifier("lio.tools.suggestion." + tool.rawValue)
    }

    private func glyph(for tool: LioTool) -> Character {
        switch tool {
        case .metro, .taxi, .returnHotel: "行"
        case .arrival: "住"
        case .menuOrder, .nearby: "食"
        case .currency, .payment: "钱"
        default: "话"
        }
    }
}
#endif
