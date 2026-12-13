#if os(iOS)
import CJRunClient
import SwiftUI
import UIKit

/// The Tools tab (#1421): a two-column grid of tool cards. Hidden tools are not listed. Cards and pages come from
/// `LioToolRegistry` (#1724); routes from elsewhere in the app arrive through `LioRouter.toolsPath`.
struct LioToolsView: View {
    let language: LioLanguage
    let history: LioTranslationHistory?
    let relay: LioRelayTranslationClient?
    let currencyRelay: LioCurrencyRelayClient?
    let enabled: Bool
    let sessionIsCurrent: @MainActor () -> Bool
    @Environment(\.lioTaxiEntry) private var taxiEntry
    @Environment(\.lioNearbyService) private var nearbyService
    @Environment(\.lioHotelFinder) private var hotelFinder
    @Environment(\.dynamicTypeSize) private var typeSize
    @Environment(\.lioRoadbookDirectory) private var roadbookDirectory
    @Environment(\.lioSavedPlans) private var savedPlans
    @Environment(\.lioMenuService) private var menuService
    @Environment(\.lioConsent) private var consent
    @Environment(\.lioToolServices) private var services
    @Environment(LioRouter.self) private var router: LioRouter?
    /// Pages open when no router is present (previews).
    @State private var localPath: [LioRoute] = []

    private var context: LioToolContext {
        var context = LioToolContext(language: language)
        context.services = services
        context.enabled = enabled
        context.sessionIsCurrent = sessionIsCurrent
        context.translationHistory = history
        context.translationRelay = relay
        context.currencyRelay = currencyRelay
        context.taxiEntry = taxiEntry
        context.nearbyService = nearbyService
        context.hotelFinder = hotelFinder
        context.roadbookDirectory = roadbookDirectory
        context.savedPlans = savedPlans
        context.menuService = menuService
        context.aiProcessingAllowed = consent.allowsAIProcessing
        return context
    }

    private var path: Binding<[LioRoute]> {
        guard let router else { return $localPath }
        return Binding(get: { router.toolsPath }, set: { router.toolsPath = $0 })
    }

    /// The nine cards (#1980). Debug acceptance runs that open a tool the cards no longer show (Local Support,
    /// Payment Guide) pass `--lio-tools-all-cards` to list every available tool.
    private func shownCards(_ availability: LioToolCatalog.Availability, visible: [LioTool],
                            context: LioToolContext) -> [LioTool] {
        #if DEBUG
        if context.arguments.contains("--lio-tools-all-cards") { return visible }
        #endif
        return LioToolCatalog.cards(availability)
    }

    var redesignGroups: Bool {
        #if DEBUG
        if ProcessInfo.processInfo.arguments.contains("--lio-rd-tools-groups") { return true }
        #endif
        return LioRedesignFlags.current[.toolsGroups]
    }

    private func suggestions(_ context: LioToolContext, visible: [LioTool]) -> some View {
        TimelineView(.everyMinute) { clock in
            let (stage, hour) = suggestionMoment(context, now: clock.date)
            let tools = LioToolSuggestions.pick(stage: stage, hour: hour, available: Set(visible))
            if !tools.isEmpty {
                VStack(alignment: .leading, spacing: LioTheme.Spacing.xs) {
                    heading(language.text("Useful right now", "此刻用得上"))
                        .accessibilityIdentifier("lio.tools.suggestions.title")
                    toolButtons(tools) { tool in
                        if let route = LioToolSuggestions.route(for: tool, stage: stage, hour: hour) {
                            Button {
                                path.wrappedValue.append(route)
                            } label: {
                                toolTitle(tool)
                            }
                            .buttonStyle(.plain)
                            .accessibilityLabel(tool.name(language))
                            .accessibilityIdentifier("lio.tools.suggestion." + tool.rawValue)
                        }
                    }
                }
            }
        }
    }

    private func suggestionMoment(_ context: LioToolContext, now: Date) -> (LioTripStage, Int) {
        #if DEBUG
        let arguments = context.arguments
        if let index = arguments.firstIndex(of: "--lio-rd-suggestion-moment"), arguments.count > index + 2,
           let rawStage = Int(arguments[index + 1]), let stage = LioTripStage(rawValue: rawStage),
           let hour = Int(arguments[index + 2]), (0...23).contains(hour) {
            return (stage, hour)
        }
        #endif
        let (profile, today) = context.travelProfile(now: now)
        let phase = profile.tripPhase
            ?? LioTripChecklist.phase(arrival: profile.arrival, lastDay: profile.lastDay, today: today)
        return (phase.stage, Calendar.autoupdatingCurrent.component(.hour, from: now))
    }

    private var columnCount: Int { typeSize.isAccessibilitySize ? 1 : 2 }

    /// The cards in rows of `columns`.
    private func rows(_ tools: [LioTool], columns: Int) -> [[LioTool]] {
        stride(from: 0, to: tools.count, by: columns).map { Array(tools[$0..<min($0 + columns, tools.count)]) }
    }

    var body: some View {
        let context = context
        let availability = context.availability()
        // Cards are the nine tools of #1980; a route also opens a tool that has no card of its own.
        let visible = LioToolCatalog.visible(availability)
        let cards = shownCards(availability, visible: visible, context: context)
        NavigationStack(path: path) {
            ScrollView {
                VStack(alignment: .leading, spacing: LioTheme.Spacing.md) {
                    Text(LioToolCatalog.title(language))
                        .font(LioTheme.display(.largeTitle).bold())
                        .foregroundStyle(LioTheme.ink)
                        .frame(maxWidth: .infinity, alignment: .leading)
                        .accessibilityAddTraits(.isHeader)
                    if redesignGroups {
                        let home = LioToolCatalog.home(cards: cards, visible: visible)
                        if !home.quick.isEmpty {
                            quickAccess(home.quick)
                        }
                        suggestions(context, visible: visible)
                        ForEach(home.sections) { section in
                            VStack(alignment: .leading, spacing: LioTheme.Spacing.sm) {
                                heading(section.group.title(language))
                                    .accessibilityIdentifier("lio.tools.group." + section.group.rawValue)
                                grid(section.tools, grouped: true)
                                ForEach(LioToolCatalog.shortcuts(in: section, visible: visible), id: \.self) { tool in
                                    shortcut(tool)
                                }
                            }
                        }
                    } else {
                        grid(cards, grouped: false)
                    }
                }
                .padding(.horizontal, LioTheme.Spacing.md)
                .padding(.vertical, 18)
            }
            .lioPageCanvas()
            // #2675: the root page hides its navigation bar, so scrolled content ran under the status bar. A bar
            // material behind the status bar only, like the navigation bars of the pages it opens.
            .safeAreaInset(edge: .top, spacing: 0) {
                Color.clear.frame(height: 0).background(.bar, ignoresSafeAreaEdges: .top)
            }
            .safeAreaInset(edge: .bottom, spacing: 0) {
                // Grouped Tools already has Ask Lio in the floating tab bar. Keep the flat layout unchanged.
                if !redesignGroups {
                    LioAskLioBar(context: "", language: language)
                }
            }
            .navigationTitle(LioToolCatalog.title(language))
            .navigationBarTitleDisplayMode(.inline)
            .toolbar(.hidden, for: .navigationBar)
            .navigationDestination(for: LioRoute.self) { route in
                page(route, context: context, visible: visible)
                    .toolbar(.visible, for: .navigationBar)
            }
        }
        .tint(LioTheme.vermilion)
    }

    private func heading(_ title: String) -> some View {
        Text(title)
            .font(.subheadline.weight(.semibold))
            .foregroundStyle(LioTheme.inkSecondary)
            .fixedSize(horizontal: false, vertical: true)
            .accessibilityAddTraits(.isHeader)
    }

    private func quickAccess(_ tools: [LioTool]) -> some View {
        VStack(alignment: .leading, spacing: LioTheme.Spacing.xs) {
            heading(language.text("Quick access", "常用工具"))
            toolButtons(tools) { tool in
                link(tool, identifier: tool.identifier) {
                    toolTitle(tool)
                }
            }
        }
    }

    private func toolButtons<Content: View>(_ tools: [LioTool],
                                             @ViewBuilder button: @escaping (LioTool) -> Content) -> some View {
        let columns = typeSize >= .xxLarge ? 1 : (tools.count == 3 ? 3 : 2)
        return Grid(horizontalSpacing: LioTheme.Spacing.xs, verticalSpacing: LioTheme.Spacing.xs) {
            ForEach(rows(tools, columns: columns), id: \.self) { row in
                GridRow {
                    ForEach(row, id: \.self) { tool in button(tool) }
                }
            }
        }
    }

    private func toolTitle(_ tool: LioTool) -> some View {
        Text(tool.name(language))
            .font(.subheadline.bold())
            .foregroundStyle(LioTheme.ink)
            .multilineTextAlignment(.center)
            .fixedSize(horizontal: false, vertical: true)
            .padding(LioTheme.Spacing.xs)
            .frame(maxWidth: .infinity, minHeight: 44, maxHeight: .infinity)
            .lioCard(RoundedRectangle(cornerRadius: LioTheme.Radius.small))
            .contentShape(Rectangle())
    }

    private func shortcut(_ tool: LioTool) -> some View {
        link(tool, identifier: "lio.shortcut." + tool.rawValue) {
            HStack {
                Text(tool.name(language))
                    .font(.body)
                    .foregroundStyle(LioTheme.ink)
                    .fixedSize(horizontal: false, vertical: true)
                Spacer()
                Image(systemName: "chevron.right").font(.footnote)
            }
            .padding(.horizontal, LioTheme.Spacing.md)
            .padding(.vertical, LioTheme.Spacing.xs)
            .frame(minHeight: 44)
            .lioCard(RoundedRectangle(cornerRadius: LioTheme.Radius.small))
        }
    }

    /// An eager grid preserves offscreen cards for the Dynamic Type audit (#1742).
    private func grid(_ tools: [LioTool], grouped: Bool) -> some View {
        Grid(horizontalSpacing: LioTheme.Spacing.sm, verticalSpacing: LioTheme.Spacing.sm) {
            ForEach(rows(tools, columns: columnCount), id: \.self) { row in
                GridRow(alignment: .top) {
                    // #2675: in the grouped layout a card alone in its row takes the whole row, so a one-card group
                    // ("Help") or the last card of an odd group no longer leaves half a row empty.
                    if LioToolCatalog.cardSpansRow(cardsInRow: row.count, grouped: grouped), let tool = row.first {
                        card(tool).gridCellColumns(columnCount)
                    } else {
                        ForEach(row, id: \.self) { tool in card(tool) }
                        if row.count < columnCount {
                            Color.clear.gridCellUnsizedAxes([.horizontal, .vertical])
                        }
                    }
                }
            }
        }
    }

    private func card(_ tool: LioTool) -> some View {
        link(tool, identifier: tool.identifier) {
            LioToolCard(tool: tool, language: language)
        }
    }

    @ViewBuilder private func link<Content: View>(_ tool: LioTool, identifier: String,
                                                  @ViewBuilder label: () -> Content) -> some View {
        if let route = LioRoute(tool: tool) {
            NavigationLink(value: route, label: label)
                .contentShape(Rectangle())
                .buttonStyle(LioToolCardStyle())
                .accessibilityElement(children: .ignore)
                .accessibilityLabel(tool.accessibilityLabel(language))
                .accessibilityAddTraits(.isButton)
                .accessibilityIdentifier(identifier)
        }
    }

    /// The route's page; a tool this build does not show opens a short notice instead.
    @ViewBuilder private func page(_ route: LioRoute, context: LioToolContext, visible: [LioTool]) -> some View {
        if visible.contains(route.tool), let entry = LioToolRegistry.entry(for: route.tool) {
            if redesignGroups || LioRedesignFlags.current[.tripHome], route.tool == .showCards,
               route[LioShowCardSection.routeKey] == LioToolSuggestions.restaurantSection {
                LioShowCardPhraseList(category: .dining, language: language)
            } else {
                entry.page(context, route)
            }
        } else {
            LioToolUnavailableView(language: language)
        }
    }
}

/// Shown when a route names a tool this build or account does not have.
struct LioToolUnavailableView: View {
    let language: LioLanguage

    var body: some View {
        Text(language.text("This tool isn’t available in this version.", "这个版本还没有这个工具。"))
            .font(.body)
            .foregroundStyle(LioTheme.inkSecondary)
            .multilineTextAlignment(.center)
            .padding(LioTheme.Spacing.md)
            .frame(maxWidth: .infinity, maxHeight: .infinity)
            .lioPageCanvas()
            .accessibilityIdentifier("lio.tools.unavailable")
    }
}

/// Shared by the Tools grid and the category directories.
struct LioToolCard: View {
    let tool: LioTool
    let language: LioLanguage

    var body: some View {
        VStack(alignment: .leading, spacing: LioTheme.Spacing.xs) {
            // No line limit (#1821): at larger text sizes the name and summary wrap and the card grows, so nothing
            // is cut off. The text size is never reduced.
            Text(tool.name(language))
                .font(.headline)
                .foregroundStyle(LioTheme.ink)
                .fixedSize(horizontal: false, vertical: true)
            Text(tool.summary(language))
                .font(.footnote)
                .foregroundStyle(LioTheme.inkSecondary)
                .fixedSize(horizontal: false, vertical: true)
        }
        .multilineTextAlignment(.leading)
        .frame(maxWidth: .infinity, maxHeight: .infinity, alignment: .topLeading)
        .padding(LioTheme.Spacing.md)
        .lioCard(RoundedRectangle(cornerRadius: LioTheme.Radius.card))
        .contentShape(RoundedRectangle(cornerRadius: LioTheme.Radius.card))
    }
}

private struct LioToolCardStyle: ButtonStyle {
    @Environment(\.accessibilityReduceMotion) private var reduceMotion

    func makeBody(configuration: Configuration) -> some View {
        configuration.label
            .scaleEffect(configuration.isPressed && !reduceMotion ? 0.97 : 1)
            .opacity(configuration.isPressed ? 0.85 : 1)
            .animation(LioTheme.Motion.animation(LioTheme.Motion.micro, reduceMotion: reduceMotion),
                       value: configuration.isPressed)
    }
}
#endif
