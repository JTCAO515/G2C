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

    /// #2693 (`RDTripHome`): tiles of one height, the name in two reserved lines, so a one-line name ("翻译")
    /// and a two-line one ("Payment guide") line up. Off: as before.
    // #2782 (agreed with UI-1): the Tools page's row is even too when only the tool groups are on.
    private var equalTiles: Bool { LioRedesignFlags.current[.tripHome] || LioRedesignFlags.current[.toolsGroups] }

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
                    HStack(alignment: equalTiles ? .top : .center, spacing: LioTheme.Spacing.xs) {
                        ForEach(tools, id: \.self) { tool in
                            if let route = LioToolSuggestions.route(for: tool, stage: stage, hour: hour) {
                                tile(tool, route: route)
                            }
                        }
                    }
                    // #2693: every tile as tall as the tallest one (each fills the row's height).
                    .fixedSize(horizontal: false, vertical: equalTiles)
                }
                .scrollIndicators(.hidden)
            }
        }
    }

    private func tile(_ tool: LioTool, route: LioRoute) -> some View {
        let badge = LioToolCatalog.badgeKeyByTool[tool]
        let size = typeSize.isAccessibilitySize ? accessibleTileSize : 72
        return Button {
            open(route)
        } label: {
            VStack(spacing: LioTheme.Spacing.xxs) {
                if let badge, let symbol = LioToolSuggestions.symbol(for: tool) {
                    // `LioGlyphBadge` draws the getting-around key in porcelain by itself.
                    LioGlyphBadge(badge, symbol: symbol, size: .header)
                }
                tileName(tool)
                    .fixedSize(horizontal: false, vertical: true)
                    .multilineTextAlignment(.center)
            }
            .padding(.horizontal, LioTheme.Spacing.xxs)
            .frame(width: size)
            // #2693: in a filled tile the icon stays at the top; at accessibility sizes the names differ in lines.
            .frame(minHeight: size, maxHeight: equalTiles ? .infinity : nil, alignment: equalTiles ? .top : .center)
            .lioCard(RoundedRectangle(cornerRadius: LioTheme.Radius.small))
        }
        .buttonStyle(.plain)
        .accessibilityLabel(tool.name(language))
        .accessibilityIdentifier("lio.tools.suggestion." + tool.rawValue)
    }

    @ViewBuilder private func tileName(_ tool: LioTool) -> some View {
        let text = Text(tileTitle(tool)).lioTypeface(.meta).foregroundStyle(LioTheme.ink)
        if typeSize.isAccessibilitySize {
            text.lineLimit(nil)
        } else {
            text.lineLimit(2, reservesSpace: equalTiles)
        }
    }

    private func tileTitle(_ tool: LioTool) -> String {
        switch tool {
        case .payment: language.text("Payment guide", "支付指南")
        case .translation: language.text("Translate", "翻译")
        case .currency: language.text("Exchange rates", "汇率")
        default: tool.name(language)
        }
    }

}
#endif
