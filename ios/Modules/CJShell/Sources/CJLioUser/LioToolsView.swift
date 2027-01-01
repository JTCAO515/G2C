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
    @Environment(\.accessibilityReduceMotion) private var reduceMotion
    @Namespace private var picksZoomNamespace
    @Environment(\.lioRoadbookDirectory) private var roadbookDirectory
    @Environment(\.lioSavedPlans) private var savedPlans
    @Environment(\.lioJourneyStore) private var journey
    @Environment(\.lioMenuService) private var menuService
    @Environment(\.lioConsent) private var consent
    @Environment(\.lioToolServices) private var services
    @Environment(\.lioAddPlaceToTrip) private var addPlaceToTrip
    @Environment(LioPicksOverlayStore.self) private var picksOverlayStore: LioPicksOverlayStore?
    @Environment(LioAppContent.self) private var appContent: LioAppContent?
    @Environment(LioRouter.self) private var router: LioRouter?
    @Environment(\.lioOpenOfflineEmergencyCard) private var openOfflineEmergencyCard
    /// Pages open when no router is present (previews).
    @State private var localPath: [LioRoute] = []
    @AppStorage(LioArrivalProgress.storageKey) private var storedArrivalProgress = ""
    @State private var dismissedArrivalScope = ""
    @State private var dismissedArrivalKeys: Set<String> = []
    @State private var manuallyExpandedArrival = false
    @State private var selectedPicksCategory: LioPicksCategory = .hotels
    @State private var manualPicksCity: String?
    @State private var hasManualPicksCity = false
    @State private var openedPick: LioPlaceCatalog.Entry?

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
        context.journeyStore = journey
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
            let (profile, today) = context.cachedTravelProfile(now: clock.date)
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
                        Text(language.pick(
                            en: "Show arrival checklist (\(progress.doneCount)/\(LioArrivalStep.allCases.count))",
                            zh: "展开落地清单（\(progress.doneCount)/\(LioArrivalStep.allCases.count)）",
                            fr: "Afficher la liste d’arrivée (\(progress.doneCount)/\(LioArrivalStep.allCases.count))",
                            ja: "到着チェックリストを表示（\(progress.doneCount)/\(LioArrivalStep.allCases.count)）",
                            ru: "Показать список прибытия (\(progress.doneCount)/\(LioArrivalStep.allCases.count))",
                            es: "Mostrar lista de llegada (\(progress.doneCount)/\(LioArrivalStep.allCases.count))",
                            ko: "도착 체크리스트 보기 (\(progress.doneCount)/\(LioArrivalStep.allCases.count))",
                            de: "Ankunfts-Checkliste zeigen (\(progress.doneCount)/\(LioArrivalStep.allCases.count))"
                        ))
                            .font(.footnote.weight(.medium))
                            .lioNumericStyle(value: progress.doneCount)
                    }
                    .foregroundStyle(LioTheme.inkSecondary)
                    .padding(.horizontal, LioTheme.Spacing.sm)
                    .frame(minHeight: 44)
                    .lioElevatedCard(Capsule())
                }
                .buttonStyle(LioPressableCardStyle(haptic: .lightTap))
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

    private func toolContext(defaultCity: String?) -> LioToolContext {
        var copy = context
        copy.defaultCity = defaultCity
        return copy
    }

    var body: some View {
        let checkDate = picksOverlayStore?.currentDate ?? .now
        let resolvedCatalog = LioPicksCatalog.current.resolved(using: picksOverlayStore, asOf: checkDate)
        let tripCityID = context.cachedTravelProfile(now: checkDate).profile.city?.id
        let activeCity = LioPicksNavigation.defaultShowcaseCity(
            manualCity: manualPicksCity,
            hasManualSelection: hasManualPicksCity,
            tripCityID: tripCityID
        )
        let availableCities = resolvedCatalog.cities(for: .forYou)
        let toolContext = toolContext(defaultCity: activeCity)

        let availability = toolContext.availability()
        // Cards are the nine tools of #1980; a route also opens a tool that has no card of its own.
        let visible = LioToolCatalog.visible(availability)
        let visibleSet = Set(visible)
        let cards = shownCards(availability, visible: visible, context: toolContext)
        let pageTitle = LioTabCopy.title(.tools, language: language)
        NavigationStack(path: path) {
            ScrollView {
                VStack(alignment: .leading, spacing: LioTheme.Spacing.md) {
                    toolkitHeader(
                        title: pageTitle,
                        activeCity: activeCity,
                        availableCities: availableCities
                    )
                    if redesignGroups {
                        arrivalBannerSection(toolContext, visible: visible)
                        toolkitQuickGrid(visible: visibleSet)
                        picksSection(resolvedCatalog: resolvedCatalog, checkDate: checkDate, activeCity: activeCity)
                        compactToolsGrid(visible: visible)
                    } else {
                        grid(cards, grouped: false)
                    }
                    travelEssentialsSection(activeCity: activeCity)
                    previewServicesSection
                }
                .padding(.horizontal, LioTheme.Spacing.md)
                .padding(.vertical, 18)
            }
            .lioPageCanvas()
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
                page(route, context: toolContext, visible: visible)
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
        .task(id: arrivalDismissScope) {
            await context.warmTravelProfile()
        }
        .sheet(item: $openedPick) { entry in
            let resolvedCatalog = LioPicksCatalog.current.resolved(
                using: picksOverlayStore,
                asOf: picksOverlayStore?.currentDate ?? .now
            )
            NavigationStack {
                LioPlacePage(
                    placeID: entry.id,
                    language: language,
                    repository: resolvedCatalog.base.repository,
                    onAddToTrip: addPlaceToTrip.map { add in
                        { @MainActor place in LioWishlistReceipt(toolSucceeded: add(place)) }
                    },
                    showsStayDates: entry.place.category == .hotel && LioPlaceToolsFeature.drawersInBuild
                )
            }
            .lioPicksZoomDestination(entry.id, in: picksZoomNamespace, reduceMotion: reduceMotion)
        }
    }

    private func toolkitQuickGrid(visible: Set<LioTool>) -> some View {
        let slots = LioToolkitLayout.QuickSlot.allCases
        let columns = typeSize.isAccessibilitySize ? 1 : (typeSize >= .xxLarge ? 2 : 3)
        let rows = stride(from: 0, to: slots.count, by: columns).map {
            Array(slots[$0..<min($0 + columns, slots.count)])
        }
        return VStack(alignment: .leading, spacing: LioTheme.Spacing.xs) {
            heading(language.pick(
                en: "Quick access",
                zh: "快捷工具",
                fr: "Accès rapide",
                ja: "クイックツール",
                ru: "Быстрый доступ",
                es: "Acceso rápido",
                ko: "빠른 도구",
                de: "Schnellzugriff"
            ))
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
                : language.pick(
                    en: "Not available in this version",
                    zh: "当前版本暂未开启",
                    fr: "Indisponible dans cette version",
                    ja: "このバージョンでは利用できません",
                    ru: "Недоступно в этой версии",
                    es: "No disponible en esta versión",
                    ko: "이 버전에서는 사용할 수 없어요",
                    de: "In dieser Version nicht verfügbar"
                )
            routeLink(route,
                      identifier: slot.identifier(visible: visible),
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
                        .minimumScaleFactor(0.82)
                        .fixedSize(horizontal: false, vertical: true)
                }
                .padding(.horizontal, 6)
                .padding(.vertical, 10)
                .frame(maxWidth: .infinity, minHeight: 74, maxHeight: .infinity)
                .opacity(isAvailable ? 1 : 0.65)
                .lioElevatedCard(cornerRadius: LioTheme.Radius.card)
                .contentShape(RoundedRectangle(cornerRadius: LioTheme.Radius.card, style: .continuous))
            }
        }
    }

    @ViewBuilder private func compactToolsGrid(visible: [LioTool]) -> some View {
        let tools = LioToolkitLayout.compactTools(visible: visible)
        if !tools.isEmpty {
            let columns = typeSize.isAccessibilitySize ? 2 : (typeSize >= .xxxLarge ? 3 : 4)
            let toolRows = rows(tools, columns: columns)
            Grid(horizontalSpacing: LioTheme.Spacing.xs, verticalSpacing: LioTheme.Spacing.sm) {
                ForEach(toolRows, id: \.self) { row in
                    GridRow(alignment: .top) {
                        ForEach(row, id: \.self) { tool in
                            compactToolLink(tool)
                        }
                        if row.count < columns {
                            ForEach(0..<(columns - row.count), id: \.self) { _ in
                                Color.clear.gridCellUnsizedAxes([.horizontal, .vertical])
                            }
                        }
                    }
                }
            }
            .padding(.horizontal, LioTheme.Spacing.xs)
            .padding(.vertical, LioTheme.Spacing.sm)
            .frame(maxWidth: .infinity)
            .lioElevatedCard(cornerRadius: LioTheme.Radius.card)
            .accessibilityIdentifier("lio.tools.compact.grid")
        }
    }

    @ViewBuilder private func compactToolLink(_ tool: LioTool) -> some View {
        if let route = LioRoute(tool: tool) {
            routeLink(route, identifier: tool.identifier, accessibilityLabel: tool.accessibilityLabel(language)) {
                LioCompactToolTile(tool: tool, language: language)
            }
        }
    }

    @ViewBuilder private func toolkitHeader(
        title: String,
        activeCity: String?,
        availableCities: [LioStayFilter.City]
    ) -> some View {
        let headingText = Text(title)
            .font(LioTheme.display(.largeTitle).bold())
            .foregroundStyle(LioTheme.ink)
            .lineLimit(typeSize.isAccessibilitySize ? nil : 1)
            .minimumScaleFactor(0.82)
            .accessibilityAddTraits(.isHeader)
        if redesignGroups {
            let cityPill = LioPicksGlassCityPill(
                language: language,
                activeCity: activeCity,
                availableCities: availableCities,
                identifier: "lio.tools.picks.city",
                onSelect: { cityID in
                    hasManualPicksCity = true
                    manualPicksCity = cityID
                }
            )
            ViewThatFits(in: .horizontal) {
                HStack(alignment: .center, spacing: LioTheme.Spacing.sm) {
                    headingText
                    Spacer(minLength: 8)
                    cityPill
                    if let openOfflineEmergencyCard {
                        offlineEmergencyButton(openOfflineEmergencyCard)
                    }
                }
                VStack(alignment: .leading, spacing: LioTheme.Spacing.xxs) {
                    HStack(alignment: .center, spacing: LioTheme.Spacing.sm) {
                        headingText
                        Spacer(minLength: 8)
                        if let openOfflineEmergencyCard {
                            offlineEmergencyButton(openOfflineEmergencyCard)
                        }
                    }
                    cityPill
                }
            }
        } else {
            HStack(alignment: .center, spacing: LioTheme.Spacing.sm) {
                headingText.frame(maxWidth: .infinity, alignment: .leading)
                if let openOfflineEmergencyCard {
                    offlineEmergencyButton(openOfflineEmergencyCard)
                }
            }
        }
    }

    private func offlineEmergencyButton(_ action: LioOpenOfflineEmergencyAction) -> some View {
        Button {
            action()
        } label: {
            Image(systemName: "sos.circle")
                .font(.system(size: 20, weight: .regular))
                .foregroundStyle(LioGlassPalette.sos)
                .frame(width: 44, height: 44)
                .contentShape(Circle())
        }
        .buttonStyle(LioPressableCardStyle(haptic: .lightTap))
        .lioFloatingSurface(Circle(), interactive: true, style: .clear)
        .accessibilityLabel(LioV4FocusCopy.emergencyTitle(language))
        .accessibilityHint(LioV4FocusCopy.emergencyHelpAccessibilityHint(language))
        .accessibilityIdentifier("lio.v4.tools.sos")
    }

    private func picksSection(
        resolvedCatalog: LioPicksCatalog,
        checkDate: Date,
        activeCity: String?
    ) -> some View {
        let allItems = resolvedCatalog.items(
            category: selectedPicksCategory,
            city: activeCity,
            sort: .smart,
            language: language,
            asOf: checkDate,
            content: selectedPicksCategory == .hotels ? appContent : nil
        )
        let previewItems = LioPicksNavigation.previewItems(from: allItems, limit: LioPicksNavigation.defaultPreviewLimit)
        let models = previewItems.map { item in
            let intro = item.entry.isDevelopment ? nil : appContent?.intro(for: item.place)?.text(language)
            return LioPicksCardModel.make(
                item: item,
                category: selectedPicksCategory,
                language: language,
                asOf: checkDate,
                contentIntro: intro
            )
        }

        return VStack(alignment: .leading, spacing: LioTheme.Spacing.xs) {
            HStack(alignment: .center, spacing: 8) {
                picksTitleAndAvatar
                Spacer(minLength: 8)
                picksSeeAllLink(activeCity: activeCity)
            }

            LioLiquidSegmentedControl(
                items: LioPicksNavigation.showcaseCategories,
                selection: $selectedPicksCategory,
                title: { $0.title(language) },
                identifier: { "lio.tools.picks." + $0.rawValue },
                compact: true
            )
            .accessibilityIdentifier("lio.tools.picks.segments")

            if models.isEmpty {
                LioPicksInlineEmptyRow(
                    language: language,
                    category: selectedPicksCategory,
                    activeCity: activeCity,
                    showAllCities: {
                        hasManualPicksCity = true
                        manualPicksCity = nil
                    }
                )
            } else {
                LioPicksInlineCarousel(
                    models: models,
                    category: selectedPicksCategory,
                    activeCity: activeCity,
                    language: language,
                    zoomNamespace: picksZoomNamespace,
                    onOpen: { openedPick = $0 },
                    seeMoreLink: { route in
                        routeLink(
                            route,
                            identifier: "lio.tools.picks.more",
                            accessibilityLabel: LioPicksNavigation.seeMoreTitle(for: selectedPicksCategory, language)
                        ) {
                            LioPicksSeeMoreCard(
                                category: selectedPicksCategory,
                                city: activeCity,
                                language: language,
                                usesFlexibleWidth: true
                            )
                        }
                    }
                )
            }
        }
    }

    private var picksTitleAndAvatar: some View {
        HStack(spacing: 6) {
            LioHeadImage(size: 28)
            Text(LioPicksCopy.picksTitle(language))
                .font(.headline.weight(.bold))
                .foregroundStyle(LioTheme.ink)
                .lineLimit(1)
                .fixedSize(horizontal: true, vertical: false)
                .accessibilityAddTraits(.isHeader)
                .accessibilityIdentifier("lio.tools.picks.title")
        }
    }

    @ViewBuilder private func picksSeeAllLink(activeCity: String?) -> some View {
        if let route = LioPicksNavigation.seeAllRoute(city: activeCity) {
            routeLink(
                route,
                identifier: LioToolkitLayout.PicksSlot.all.identifier,
                accessibilityLabel: "\(LioPicksCopy.picksTitle(language)), \(LioPicksCopy.seeAll(language))"
            ) {
                HStack(spacing: 3) {
                    Text(LioPicksCopy.seeAll(language))
                        .font(.subheadline.weight(.medium))
                        .foregroundStyle(LioGlassPalette.ink)
                        .lineLimit(1)
                    Image(systemName: "chevron.right")
                        .font(.caption2.weight(.semibold))
                        .foregroundStyle(LioGlassPalette.ink)
                        .accessibilityHidden(true)
                }
                .fixedSize(horizontal: true, vertical: false)
                .frame(minHeight: 44)
                .contentShape(Rectangle())
            }
        }
    }

    private func travelEssentialsSection(activeCity: String?) -> some View {
        VStack(alignment: .leading, spacing: LioTheme.Spacing.xs) {
            heading(language.pick(
                en: "Travel essentials",
                zh: "出行实用工具",
                fr: "Essentiels de voyage",
                ja: "旅の必須ツール",
                ru: "Важное в поездке",
                es: "Esenciales de viaje",
                ko: "여행 필수 도구",
                de: "Wichtig für die Reise"
            ))
                .accessibilityIdentifier("lio.tools.essentials.title")
            LazyVGrid(columns: Array(repeating: GridItem(.flexible(), spacing: LioTheme.Spacing.xs), count: columnCount), spacing: LioTheme.Spacing.xs) {
                if LioAudioGuideData.isToolsEntryVisible() {
                    essentialLink(
                        title: LioTool.audioGuide.name(language),
                        subtitle: LioTool.audioGuide.summary(language),
                        symbol: LioTool.audioGuide.symbol,
                        id: LioTool.audioGuide.identifier
                    ) {
                        LioAudioGuideView(
                            language: language,
                            initialCity: LioAudioGuideCity.resolve(cityID: activeCity)
                        )
                    }
                }
                essentialLink(
                    title: LioTool.chinaSim.name(language),
                    subtitle: LioTool.chinaSim.summary(language),
                    symbol: LioTool.chinaSim.symbol,
                    id: LioTool.chinaSim.identifier
                ) {
                    LioChinaSimView(language: language)
                }
                essentialLink(
                    title: LioTransitFlashCopy.title(language),
                    subtitle: LioTransitFlashCopy.toolSubtitle(language),
                    symbol: "airplane.departure",
                    id: "lio.tools.essential.transit-flash"
                ) {
                    LioTransitFlashView(language: language)
                }
                essentialLink(
                    title: LioCareBridgeData.entryTitle.text(language),
                    subtitle: LioCareBridgeData.entrySubtitle.text(language),
                    symbol: "cross.case.fill",
                    id: "lio.tools.essential.care-bridge"
                ) {
                    LioCareBridgeView(language: language)
                }
                if LioAppStoreReleaseFeature.showsESIMToolkitEntry() {
                    essentialLink(
                        title: language.pick(
                            en: "eSIM",
                            zh: "上网卡",
                            fr: "eSIM",
                            ja: "eSIM",
                            ru: "eSIM",
                            es: "eSIM",
                            ko: "eSIM",
                            de: "eSIM"
                        ),
                        subtitle: LioCommercePreviewModeFeature.isEnabled()
                            ? language.pick(
                                en: "Preview plans & setup",
                                zh: "演示套餐与安装预览",
                                fr: "Aperçu forfaits et installation",
                                ja: "プランと設定のプレビュー",
                                ru: "Просмотр тарифов и настройки",
                                es: "Vista previa de planes",
                                ko: "요금제 및 설정 미리보기",
                                de: "Tarife & Einrichtung prüfen"
                            )
                            : language.pick(
                                en: "Check & install guide",
                                zh: "兼容性自检与安装",
                                fr: "Compatibilité et guide",
                                ja: "対応確認と設定ガイド",
                                ru: "Совместимость и установка",
                                es: "Compatibilidad e instalación",
                                ko: "호환성 확인 및 설치 안내",
                                de: "Kompatibilität & Einrichtung"
                            ),
                        symbol: "esim",
                        id: "lio.tools.essential.esim"
                    ) {
                        LioESIMStoreView(language: language)
                    }
                }
                essentialLink(
                    title: language.pick(
                        en: "Payment check",
                        zh: "支付体检",
                        fr: "Vérif. paiement",
                        ja: "決済チェック",
                        ru: "Проверка оплаты",
                        es: "Revisión de pagos",
                        ko: "결제 점검",
                        de: "Zahlungs-Check"
                    ),
                    subtitle: language.pick(
                        en: "Card setup & ATM tips",
                        zh: "外卡绑卡与取现",
                        fr: "Cartes et retraits DAB",
                        ja: "カード登録と ATM のコツ",
                        ru: "Карты и советы по банкоматам",
                        es: "Tarjetas y cajeros ATM",
                        ko: "해외 카드 등록 및 ATM 팁",
                        de: "Karten-Setup & Geldautomat"
                    ),
                    symbol: "checkmark.shield",
                    id: "lio.tools.essential.payment-check"
                ) {
                    LioPaymentReadinessView(language: language)
                }
                essentialLink(
                    title: language.pick(
                        en: "Anti-scam & 110",
                        zh: "防骗与拒绝卡",
                        fr: "Anti-arnaque & 110",
                        ja: "詐欺対策・110番",
                        ru: "Защита и 110",
                        es: "Antiestafas y 110",
                        ko: "사기 예방·110",
                        de: "Betrugsschutz & 110"
                    ),
                    subtitle: language.pick(
                        en: "Offline alerts & help",
                        zh: "离线预警与 110 卡",
                        fr: "Alertes hors ligne et aide",
                        ja: "オフライン警告と 110 カード",
                        ru: "Офлайн-предупреждения и помощь",
                        es: "Alertas offline y ayuda",
                        ko: "오프라인 경보 및 110 카드",
                        de: "Offline-Hinweise & Hilfe"
                    ),
                    symbol: "shield.lefthalf.filled",
                    id: "lio.tools.essential.antiscam"
                ) {
                    LioAntiScamGuideView(language: language)
                }
                essentialLink(
                    title: language.pick(
                        en: "Tax refund",
                        zh: "离境退税",
                        fr: "Détaxe",
                        ja: "免税還付",
                        ru: "Такс-фри",
                        es: "Reembolso IVA",
                        ko: "출국 세금 환급",
                        de: "Steuererstattung"
                    ),
                    subtitle: language.pick(
                        en: "11% (~9% net) tool",
                        zh: "即买即退估算",
                        fr: "Estimation 11 % (~9 % net)",
                        ja: "11%（実質約 9%）試算",
                        ru: "Расчёт 11% (~9% чистыми)",
                        es: "Cálculo 11 % (~9 % neto)",
                        ko: "11%(순 약 9%) 환급 계산",
                        de: "11 % (~9 % netto) Rechner"
                    ),
                    symbol: "percent",
                    id: "lio.tools.essential.tax-refund"
                ) {
                    LioTaxRefundCalculatorView(language: language)
                }
                essentialLink(
                    title: LioChinaReadyT72Copy.title(language),
                    subtitle: LioChinaReadyT72Copy.landingPulseTitle(language),
                    symbol: "shield.checkered",
                    id: "lio.tools.essential.t72-survival"
                ) {
                    LioChinaReadyT72SurvivalView(language: language)
                }
                essentialLink(
                    title: LioPowerBank3CCopy.title(language),
                    subtitle: LioShowCardI18n.text(language, en: "CAAC 3C & Wh check", zh: "国内航班 3C 秒检", fr: "Contrôle 3C & Wh", ja: "3C・Wh 判定", ru: "Проверка 3C и Вт·ч", es: "Revisión 3C y Wh", ko: "3C·Wh 검사", de: "CAAC 3C & Wh prüfen"),
                    symbol: "battery.100percent.bolt",
                    id: "lio.tools.essential.powerbank-3c"
                ) {
                    LioPowerBank3CScannerView(language: language)
                }
                essentialLink(
                    title: LioExpensePackCopy.title(language),
                    subtitle: LioShowCardI18n.text(language, en: "In-app order CSV", zh: "站内订单报销 CSV", fr: "CSV commandes app", ja: "アプリ内注文 CSV", ru: "CSV заказов в app", es: "CSV pedidos en app", ko: "앱 내 주문 CSV", de: "In-App-Bestellungen CSV"),
                    symbol: "doc.plaintext",
                    id: "lio.tools.essential.expense-pack"
                ) {
                    LioExpenseExportPackView(language: language)
                }
            }
        }
    }

    private func essentialLink<Destination: View>(
        title: String,
        subtitle: String,
        symbol: String,
        id: String,
        @ViewBuilder destination: () -> Destination
    ) -> some View {
        NavigationLink(destination: destination) {
            VStack(alignment: .leading, spacing: 4) {
                Image(systemName: symbol)
                    .font(.body.weight(.semibold))
                    .foregroundStyle(LioGlassPalette.ink)
                    .accessibilityHidden(true)
                Text(title)
                    .font(.subheadline.weight(.semibold))
                    .foregroundStyle(LioTheme.ink)
                    .fixedSize(horizontal: false, vertical: true)
                Text(subtitle)
                    .font(.caption2)
                    .foregroundStyle(LioTheme.inkSecondary)
                    .fixedSize(horizontal: false, vertical: true)
            }
            .padding(LioTheme.Spacing.sm)
            .frame(maxWidth: .infinity, maxHeight: .infinity, alignment: .topLeading)
            .lioElevatedCard(cornerRadius: LioTheme.Radius.card)
            .contentShape(RoundedRectangle(cornerRadius: LioTheme.Radius.card, style: .continuous))
        }
        .buttonStyle(LioPressableCardStyle(haptic: .lightTap))
        .accessibilityIdentifier(id)
    }

    @ViewBuilder
    private var previewServicesSection: some View {
        if LioCommercePreviewModeFeature.isEnabled() {
            VStack(alignment: .leading, spacing: LioTheme.Spacing.xs) {
                heading(LioCommercePreviewCopy.servicesSectionTitle(language))
                    .accessibilityIdentifier("lio.tools.preview-services.title")
                LioCommercePreviewBanner(
                    language: language,
                    subtitle: LioCommercePreviewCopy.servicesSectionNote(language)
                )
                LazyVGrid(
                    columns: Array(repeating: GridItem(.flexible(), spacing: LioTheme.Spacing.xs), count: columnCount),
                    spacing: LioTheme.Spacing.xs
                ) {
                    ForEach(LioPreviewServiceKind.allCases) { kind in
                        essentialLink(
                            title: kind.title(language),
                            subtitle: kind.subtitle(language),
                            symbol: kind.symbol,
                            id: kind.accessibilityID
                        ) {
                            LioPreviewServiceDetailView(kind: kind, language: language)
                        }
                    }
                }
            }
            .accessibilityIdentifier("lio.tools.preview-services")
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
            .buttonStyle(LioPressableCardStyle(haptic: .lightTap))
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
        Text(language.pick(
            en: "This tool isn’t available in this version.",
            zh: "这个版本还没有这个工具。",
            fr: "Cet outil n’est pas disponible dans cette version.",
            ja: "このツールはこのバージョンでは利用できません。",
            ru: "Этот инструмент недоступен в данной версии.",
            es: "Esta herramienta no está disponible en esta versión.",
            ko: "이 도구는 이 버전에서 사용할 수 없어요.",
            de: "Dieses Tool ist in dieser Version nicht verfügbar."
        ))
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
        .lioElevatedCard(cornerRadius: LioTheme.Radius.card)
        .contentShape(RoundedRectangle(cornerRadius: LioTheme.Radius.card, style: .continuous))
    }
}

private struct LioCompactToolTile: View {
    let tool: LioTool
    let language: LioLanguage
    @Environment(\.dynamicTypeSize) private var typeSize

    var body: some View {
        VStack(spacing: 6) {
            Image(systemName: LioToolkitLayout.compactSymbol(tool))
                .font(.system(size: 18, weight: .semibold))
                .foregroundStyle(LioGlassPalette.ink)
                .frame(width: 40, height: 40)
                .background(LioGlassPalette.tint.opacity(0.95), in: RoundedRectangle(cornerRadius: LioTheme.Radius.small, style: .continuous))
                .overlay {
                    RoundedRectangle(cornerRadius: LioTheme.Radius.small, style: .continuous)
                        .stroke(LioTheme.hairline, lineWidth: 0.75)
                }
                .accessibilityHidden(true)
            Text(LioToolkitLayout.compactTitle(tool, language: language))
                .font(.caption2.weight(.medium))
                .foregroundStyle(LioTheme.ink)
                .multilineTextAlignment(.center)
                .lineLimit(typeSize.isAccessibilitySize ? nil : 2)
                .minimumScaleFactor(0.85)
                .fixedSize(horizontal: false, vertical: true)
        }
        .frame(maxWidth: .infinity, minHeight: 68, alignment: .top)
        .padding(.vertical, 4)
        .contentShape(Rectangle())
    }
}

private struct LioPicksInlineEmptyRow: View {
    let language: LioLanguage
    let category: LioPicksCategory
    let activeCity: String?
    let showAllCities: () -> Void

    var body: some View {
        HStack(spacing: LioTheme.Spacing.sm) {
            Text(LioPicksCopy.emptyCityCategory(
                category: category,
                cityLabel: LioPicksCopy.cityLabel(id: activeCity, language),
                language
            ))
            .font(.footnote)
            .foregroundStyle(LioTheme.inkSecondary)
            Spacer(minLength: 8)
            Button(LioPicksCopy.allCities(language), action: showAllCities)
                .font(.footnote.weight(.semibold))
                .foregroundStyle(LioGlassPalette.ink)
                .frame(minHeight: 44)
                .accessibilityIdentifier("lio.tools.picks.showAllCities")
        }
        .padding(.horizontal, 12)
        .padding(.vertical, 8)
        .lioElevatedCard(cornerRadius: LioTheme.Radius.card)
    }
}

private struct LioPicksInlineCarousel<SeeMoreLink: View>: View {
    let models: [LioPicksCardModel]
    let category: LioPicksCategory
    let activeCity: String?
    let language: LioLanguage
    let zoomNamespace: Namespace.ID
    let onOpen: (LioPlaceCatalog.Entry) -> Void
    @ViewBuilder let seeMoreLink: (LioRoute) -> SeeMoreLink

    @Environment(\.dynamicTypeSize) private var typeSize
    @Environment(\.accessibilityReduceMotion) private var reduceMotion

    private var visibleCount: Int {
        typeSize.isAccessibilitySize ? 1 : 2
    }

    var body: some View {
        let spacing = CGFloat(LioPicksCarouselLayout.interCardSpacing)
        let isReduceMotion = reduceMotion
        ScrollView(.horizontal, showsIndicators: false) {
            HStack(alignment: .top, spacing: spacing) {
                ForEach(models, id: \.item.id) { model in
                    LioPicksPreviewCard(model: model, usesFlexibleWidth: true) {
                        onOpen(model.item.entry)
                    }
                    .lioPicksZoomSource(model.item.id, in: zoomNamespace, reduceMotion: isReduceMotion)
                    .containerRelativeFrame(.horizontal, count: visibleCount, spacing: spacing)
                    .frame(maxHeight: .infinity, alignment: .top)
                    .scrollTransition(.interactive, axis: .horizontal) { content, phase in
                        content
                            .scaleEffect(LioScrollCardMotion.scale(isIdentity: phase.isIdentity, reduceMotion: isReduceMotion))
                            .opacity(LioScrollCardMotion.opacity(isIdentity: phase.isIdentity, reduceMotion: isReduceMotion))
                    }
                }
                if let moreRoute = LioPicksNavigation.seeMoreRoute(category: category, city: activeCity) {
                    seeMoreLink(moreRoute)
                        .containerRelativeFrame(.horizontal, count: visibleCount, spacing: spacing)
                        .frame(maxHeight: .infinity, alignment: .top)
                        .scrollTransition(.interactive, axis: .horizontal) { content, phase in
                            content
                                .scaleEffect(LioScrollCardMotion.scale(isIdentity: phase.isIdentity, reduceMotion: isReduceMotion))
                                .opacity(LioScrollCardMotion.opacity(isIdentity: phase.isIdentity, reduceMotion: isReduceMotion))
                        }
                }
            }
            .scrollTargetLayout()
            .fixedSize(horizontal: false, vertical: true)
            .padding(.vertical, 2)
        }
        .scrollTargetBehavior(.viewAligned)
        .accessibilityIdentifier("lio.tools.picks.carousel")
    }
}
#endif
