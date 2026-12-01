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
                Text(tileTitle(tool))
                    .lioTypeface(.meta)
                    .foregroundStyle(LioTheme.ink)
                    .lineLimit(typeSize.isAccessibilitySize ? nil : 2)
                    .fixedSize(horizontal: false, vertical: true)
                    .multilineTextAlignment(.center)
            }
            .padding(.horizontal, LioTheme.Spacing.xxs)
            .frame(width: size)
            .frame(minHeight: size)
            .lioCard(RoundedRectangle(cornerRadius: LioTheme.Radius.small))
        }
        .buttonStyle(.plain)
        .accessibilityLabel(tool.name(language))
        .accessibilityIdentifier("lio.tools.suggestion." + tool.rawValue)
    }

    private func tileTitle(_ tool: LioTool) -> String {
        switch tool {
        case .payment: language.text("Payment guide", "支付指南")
        case .translation: language.text("Translate", "翻译")
        case .currency: language.text("Exchange rates", "汇率")
        default: tool.name(language)
        }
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
