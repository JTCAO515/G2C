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
    @AppStorage(LioArrivalProgress.storageKey) private var storedArrivalProgress = ""
    @State private var dismissedArrivalScope = ""
    @State private var dismissedArrivalKeys: Set<String> = []
    @State private var manuallyExpandedArrival = false

    private var arrivalDismissScope: String {
        LioStageBannerDismissals.scope(for: roadbookDirectory)
    }

    private var activeDismissedArrivalKeys: Set<String> {
        let scope = arrivalDismissScope
        return dismissedArrivalScope == scope
            ? dismissedArrivalKeys
            : LioArrivalBannerDismissal.dismissedKeys(scope: scope)
    }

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

    private var columnCount: Int { typeSize.isAccessibilitySize ? 1 : 2 }

    /// The cards in rows of `columns`.
    private func rows(_ tools: [LioTool], columns: Int) -> [[LioTool]] {
        stride(from: 0, to: tools.count, by: columns).map { Array(tools[$0..<min($0 + columns, tools.count)]) }
    }

    private func arrivalBannerSection(_ context: LioToolContext, visible: [LioTool]) -> some View {
        TimelineView(.everyMinute) { clock in
            let (profile, today) = context.travelProfile(now: clock.date)
            let phase = profile.tripPhase
                ?? LioTripChecklist.phase(arrival: profile.arrival, lastDay: profile.lastDay, today: today)
            let tripKey = LioArrivalBannerDismissal.tripKey(tripID: profile.currentTrip?.id, arrival: profile.arrival)
            let arrivalAvailable = visible.contains(.arrival)
            let stage = forcedSuggestionStage(context) ?? phase.stage
            let progress = LioArrivalProgress(stored: storedArrivalProgress)
            let scope = arrivalDismissScope
            let currentDismissed = activeDismissedArrivalKeys
            let manual = (dismissedArrivalScope == scope && manuallyExpandedArrival) || debugForcesArrivalBanner(context)
            if LioArrivalBannerDismissal.shouldShow(stage: stage,
                                                  arrivalToolAvailable: arrivalAvailable,
                                                  tripKey: tripKey,
                                                  dismissedKeys: currentDismissed,
                                                  manuallyExpanded: manual),
               let route = LioRoute(tool: .arrival) {
                LioArrivalBannerView(
                    language: language,
                    doneCount: progress.doneCount,
                    totalCount: LioArrivalStep.allCases.count,
                    open: { path.wrappedValue.append(route) },
                    dismiss: {
                        LioArrivalBannerDismissal.dismiss(tripKey, scope: scope)
                        var updated = currentDismissed
                        updated.insert(tripKey)
                        dismissedArrivalScope = scope
                        dismissedArrivalKeys = updated
                        manuallyExpandedArrival = false
                    }
                )
            } else if LioArrivalBannerDismissal.canRestore(stage: stage,
                                                           arrivalToolAvailable: arrivalAvailable,
                                                           tripKey: tripKey,
                                                           dismissedKeys: currentDismissed,
                                                           manuallyExpanded: manual) {
                Button {
                    dismissedArrivalScope = scope
                    manuallyExpandedArrival = true
                } label: {
                    HStack(spacing: LioTheme.Spacing.xs) {
                        Image(systemName: "airplane.arrival")
                            .font(.footnote.weight(.semibold))
                            .accessibilityHidden(true)
                        Text(language.text("Show arrival checklist (\(progress.doneCount)/\(LioArrivalStep.allCases.count))",
                                           "展开落地清单（\(progress.doneCount)/\(LioArrivalStep.allCases.count)）"))
                            .font(.footnote.weight(.medium))
                    }
                    .foregroundStyle(LioTheme.inkSecondary)
                    .padding(.horizontal, LioTheme.Spacing.sm)
                    .frame(minHeight: 44)
                    .lioCard(Capsule())
                }
                .buttonStyle(.plain)
                .accessibilityIdentifier("lio.tools.arrival.restore")
            }
        }
    }

    private func forcedSuggestionStage(_ context: LioToolContext) -> LioTripStage? {
        #if DEBUG
        let arguments = context.arguments
        if let index = arguments.firstIndex(of: "--lio-rd-suggestion-moment"), arguments.count > index + 1,
           let rawStage = Int(arguments[index + 1]), let stage = LioTripStage(rawValue: rawStage) {
            return stage
        }
        #endif
        return nil
    }

    private func debugForcesArrivalBanner(_ context: LioToolContext) -> Bool {
        #if DEBUG
        return context.arguments.contains("--lio-toolkit-show-arrival")
        #else
        return false
        #endif
    }

    var body: some View {
        let context = context
        let availability = context.availability()
        // Cards are the nine tools of #1980; a route also opens a tool that has no card of its own.
        let visible = LioToolCatalog.visible(availability)
        let visibleSet = Set(visible)
        let cards = shownCards(availability, visible: visible, context: context)
        let pageTitle = LioTabCopy.title(.tools, language: language)
        NavigationStack(path: path) {
            ScrollView {
                VStack(alignment: .leading, spacing: LioTheme.Spacing.md) {
                    Text(pageTitle)
                        .font(LioTheme.display(.largeTitle).bold())
                        .foregroundStyle(LioTheme.ink)
                        .frame(maxWidth: .infinity, alignment: .leading)
                        .accessibilityAddTraits(.isHeader)
                    if redesignGroups {
                        arrivalBannerSection(context, visible: visible)
                        toolkitQuickGrid(visible: visibleSet)
                        picksSection
                        ForEach(LioToolkitLayout.sections(visible: visible)) { section in
                            VStack(alignment: .leading, spacing: LioTheme.Spacing.sm) {
                                heading(section.id.title(language))
                                    .accessibilityIdentifier("lio.tools.group." + section.id.rawValue)
                                grid(section.tools, grouped: true)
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
            .navigationTitle(pageTitle)
            .navigationBarTitleDisplayMode(.inline)
            .toolbar(.hidden, for: .navigationBar)
            .navigationDestination(for: LioRoute.self) { route in
                page(route, context: context, visible: visible)
                    .toolbar(.visible, for: .navigationBar)
            }
        }
        .tint(LioTheme.vermilion)
        .onAppear {
            let scope = arrivalDismissScope
            dismissedArrivalScope = scope
            dismissedArrivalKeys = LioArrivalBannerDismissal.dismissedKeys(scope: scope)
        }
        .onChange(of: arrivalDismissScope) { _, newScope in
            dismissedArrivalScope = newScope
            dismissedArrivalKeys = LioArrivalBannerDismissal.dismissedKeys(scope: newScope)
            manuallyExpandedArrival = false
        }
    }

    private func toolkitQuickGrid(visible: Set<LioTool>) -> some View {
        let slots = LioToolkitLayout.QuickSlot.allCases
        let columns = typeSize.isAccessibilitySize ? 1 : (typeSize >= .xxLarge ? 2 : 3)
        let rows = stride(from: 0, to: slots.count, by: columns).map {
            Array(slots[$0..<min($0 + columns, slots.count)])
        }
        return VStack(alignment: .leading, spacing: LioTheme.Spacing.xs) {
            heading(language.text("Quick access", "快捷工具"))
                .accessibilityIdentifier("lio.tools.quick.title")
            Grid(horizontalSpacing: LioTheme.Spacing.xs, verticalSpacing: LioTheme.Spacing.xs) {
                ForEach(rows, id: \.first?.id) { row in
                    GridRow {
                        ForEach(row) { slot in
                            quickTile(slot, visible: visible)
                        }
                    }
                }
            }
        }
    }

    @ViewBuilder private func quickTile(_ slot: LioToolkitLayout.QuickSlot, visible: Set<LioTool>) -> some View {
        let tool = slot.tool(visible: visible)
        let isAvailable = visible.contains(tool)
        if let route = slot.route(visible: visible) {
            let label = slot.title(language)
            let subtitle = slot.subtitle(language)
            let hint = isAvailable
                ? subtitle
                : language.text("Not available in this version", "当前版本暂未开启")
            routeLink(route,
                      identifier: tool.identifier,
                      accessibilityLabel: "\(label), \(hint)") {
                VStack(spacing: 6) {
                    Image(systemName: slot.symbol)
                        .font(.system(size: 20, weight: .semibold))
                        .foregroundStyle(isAvailable ? LioGlassPalette.ink : LioTheme.inkSecondary)
                        .frame(height: 24)
                        .accessibilityHidden(true)
                    Text(label)
                        .font(.subheadline.weight(.semibold))
                        .foregroundStyle(isAvailable ? LioTheme.ink : LioTheme.inkSecondary)
                        .multilineTextAlignment(.center)
                        .lineLimit(typeSize.isAccessibilitySize ? nil : 2)
                        .fixedSize(horizontal: false, vertical: true)
                }
                .padding(.horizontal, 6)
                .padding(.vertical, 10)
                .frame(maxWidth: .infinity, minHeight: 74, maxHeight: .infinity)
                .opacity(isAvailable ? 1 : 0.65)
                .lioCard(RoundedRectangle(cornerRadius: LioTheme.Radius.card, style: .continuous))
                .contentShape(Rectangle())
            }
        }
    }

    private var picksSection: some View {
        VStack(alignment: .leading, spacing: LioTheme.Spacing.xs) {
            HStack(alignment: .center) {
                heading(LioToolkitLayout.picksTitle(language))
                    .accessibilityIdentifier("lio.tools.picks.title")
                Spacer(minLength: 8)
                if let route = LioToolkitLayout.PicksSlot.all.route {
                    routeLink(route,
                              identifier: LioToolkitLayout.PicksSlot.all.identifier,
                              accessibilityLabel: "\(LioToolkitLayout.picksTitle(language)), \(LioToolkitLayout.PicksSlot.all.title(language))") {
                        HStack(spacing: 4) {
                            Text(LioToolkitLayout.PicksSlot.all.title(language))
                                .font(.subheadline.weight(.medium))
                                .foregroundStyle(LioTheme.vermilion)
                            Image(systemName: "chevron.right")
                                .font(.caption2.weight(.semibold))
                                .foregroundStyle(LioTheme.vermilion)
                                .accessibilityHidden(true)
                        }
                        .frame(minHeight: 44)
                        .contentShape(Rectangle())
                    }
                }
            }
            let cards = LioToolkitLayout.PicksSlot.primaryCards
            let columns = typeSize.isAccessibilitySize ? 1 : 3
            let rows = stride(from: 0, to: cards.count, by: columns).map {
                Array(cards[$0..<min($0 + columns, cards.count)])
            }
            Grid(horizontalSpacing: LioTheme.Spacing.xs, verticalSpacing: LioTheme.Spacing.xs) {
                ForEach(rows, id: \.first?.id) { row in
                    GridRow {
                        ForEach(row) { slot in
                            if let route = slot.route {
                                routeLink(route,
                                          identifier: slot.identifier,
                                          accessibilityLabel: "\(LioToolkitLayout.picksTitle(language)), \(slot.title(language))") {
                                    VStack(spacing: 5) {
                                        Image(systemName: slot.symbol)
                                            .font(.system(size: 18, weight: .semibold))
                                            .foregroundStyle(LioGlassPalette.ink)
                                            .frame(height: 22)
                                            .accessibilityHidden(true)
                                        Text(slot.title(language))
                                            .font(.subheadline.weight(.semibold))
                                            .foregroundStyle(LioTheme.ink)
                                            .multilineTextAlignment(.center)
                                            .fixedSize(horizontal: false, vertical: true)
                                    }
                                    .padding(.horizontal, 6)
                                    .padding(.vertical, 10)
                                    .frame(maxWidth: .infinity, minHeight: 68, maxHeight: .infinity)
                                    .lioCard(RoundedRectangle(cornerRadius: LioTheme.Radius.card, style: .continuous))
                                    .contentShape(Rectangle())
                                }
                            }
                        }
                    }
                }
            }
        }
    }

    private func heading(_ title: String) -> some View {
        Text(title)
            .font(.subheadline.weight(.semibold))
            .foregroundStyle(LioTheme.inkSecondary)
            .fixedSize(horizontal: false, vertical: true)
            .accessibilityAddTraits(.isHeader)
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
            routeLink(route, identifier: identifier, accessibilityLabel: tool.accessibilityLabel(language), label: label)
        }
    }

    private func routeLink<Content: View>(_ route: LioRoute, identifier: String, accessibilityLabel: String,
                                          @ViewBuilder label: () -> Content) -> some View {
        NavigationLink(value: route, label: label)
            .contentShape(Rectangle())
            .buttonStyle(LioToolCardStyle())
            .accessibilityElement(children: .ignore)
            .accessibilityLabel(accessibilityLabel)
            .accessibilityAddTraits(.isButton)
            .accessibilityIdentifier(identifier)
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
