#if os(iOS)
import MapKit
import SwiftUI

/// Explore (#2005): restaurants, sights and shops near the traveller that are also in our place library, best first.
/// The search is AMap's (`LioNearbyService`, the same relay as Nearby); only results that are places we have collected
/// are shown, so this is a short list of recommendations rather than everything around. Sight booking and the menu
/// helper open from here. "Save to wishlist" goes through the host's `lioAddPlaceToTrip`.
struct LioExploreView: View {
    let language: LioLanguage
    let service: LioNearbyService
    var catalog: LioPlaceCatalog = .current
    var defaultCity: String? = nil

    private enum Phase: Equatable {
        case locating, searching, ready
        case failed(LioNearbyFailure)
    }

    @Environment(\.lioAddPlaceToTrip) private var addToTrip
    @Environment(\.lioTaxiEntry) private var taxiEntry
    @Environment(\.colorScheme) private var colorScheme
    @Environment(\.dismiss) private var dismiss
    @Environment(LioRouter.self) private var router: LioRouter?
    @State private var kinds = Set(LioExploreGuide.Kind.allCases)
    @State private var radius = 1000
    @State private var here: LioTaxiPlace?
    @State private var hereAddress: String?
    @State private var failureKind: LioStateKind = .error
    @State private var phase = Phase.locating
    private enum Panel { case kind, distance, sort }
    @State private var panel: Panel?
    @State private var nearest = false
    @State private var resultQuery: LioNearbyQuery?
    @State private var matches: [LioExploreGuide.Item] = []
    @State private var camera: MapCameraPosition = .automatic

    private var items: [LioExploreGuide.Item] {
        guard phase == .ready, query == resultQuery else { return [] }
        return nearest ? matches.sorted { ($0.metres ?? .max) < ($1.metres ?? .max) } : matches
    }
    @State private var opened: LioPlaceCatalog.Entry?

    /// Only the kinds Explore offers count: a library of hotels alone is an empty guide here.
    private var libraryIsEmpty: Bool {
        !catalog.entries.contains { LioExploreGuide.Kind($0.place.category) != nil }
    }

    private var query: LioNearbyQuery? {
        guard let here, !kinds.isEmpty, !libraryIsEmpty else { return nil }
        return LioExploreGuide.query(center: here.coordinate, kinds: kinds, radius: radius)
    }

    private struct SearchTrigger: Equatable {
        let query: LioNearbyQuery?
        let address: String?
    }

    private var searchTrigger: SearchTrigger {
        SearchTrigger(query: query, address: hereAddress)
    }

    var body: some View {
        ScrollView {
            VStack(alignment: .leading, spacing: LioTheme.Spacing.md) { pageContent }
                .padding(LioTheme.Spacing.md)
                .frame(maxWidth: .infinity, alignment: .leading)
        }
        .lioPageCanvas()
        .foregroundStyle(LioTheme.ink)
        .tint(LioTheme.vermilion)
        .navigationTitle(language.text("Explore", "吃喝玩"))
        .navigationBarTitleDisplayMode(.inline)
        .lioNavigationBarBackground()
        .toolbarColorScheme(colorScheme, for: .navigationBar)
        .sheet(item: $opened) { entry in
            NavigationStack {
                LioPlacePage(placeID: entry.id, language: language, repository: catalog.repository,
                             onAddToTrip: placePageAction)
            }
        }
        .task { if !libraryIsEmpty { await locate() } }
        .task(id: searchTrigger) { await search() }
    }

    @ViewBuilder private var pageContent: some View {
        if catalog.isDevelopment { LioDevelopmentDataBanner(language: language) }
        if libraryIsEmpty {
            note(libraryEmptyText, id: "lio.explore.library-empty")
        } else {
            filters
            content
        }
        entries
    }

    private var libraryEmptyText: String {
        language.text("We’re still collecting places worth recommending. Nothing to show yet.",
                      "值得推荐的地点还在收录中，暂时没有可看的。")
    }

    private var placePageAction: (@MainActor (LioPlace) -> LioWishlistReceipt)? {
        guard let add = addToTrip else { return nil }
        return { place in LioWishlistReceipt(toolSucceeded: add(place)) }
    }

    // MARK: Filters

    private var kindList: [LioExploreGuide.Kind] { LioExploreGuide.Kind.allCases }

    @ViewBuilder private var filters: some View {
        if LioPlaceToolsFeature.drawersInBuild {
            drawerFilters
        } else {
            VStack(alignment: .leading, spacing: 4) {
                ScrollView(.horizontal, showsIndicators: false) {
                    HStack(spacing: LioTheme.Spacing.xs) {
                        ForEach(kindList, id: \.self) { kind in
                            LioFilterChip(title: kind.title(language), selected: kinds.contains(kind),
                                          identifier: "lio.explore.kind." + kind.identifier) {
                                if kinds.contains(kind) { kinds.remove(kind) } else { kinds.insert(kind) }
                            }
                        }
                    }
                }
                Picker(language.text("Distance", "距离"), selection: $radius) {
                    ForEach([1000, 3000], id: \.self) { value in Text("\(value / 1000) km").tag(value) }
                }
                .pickerStyle(.segmented)
                .frame(maxWidth: 220)
                .accessibilityIdentifier("lio.explore.radius")
            }
        }
    }

    private var drawerFilters: some View {
        let selected = kindList.filter { kinds.contains($0) }.map { $0.title(language) }
        let best = language.text("Best", "推荐")
        let closest = language.text("Closest", "最近")
        return LioPlaceDrawers(prefix: "lio.explore.filters", options: [
            (.kind, "kind", language.text("Category", "分类"),
             selected.isEmpty ? language.text("None", "未选择") : selected.joined(separator: " · ")),
            (.distance, "distance", language.text("Distance", "距离"), "\(radius / 1000) km"),
            (.sort, "sort", language.text("Sort", "排序"), nearest ? closest : best)
        ], open: $panel) { choice in
            switch choice {
            case .kind:
                ScrollView(.horizontal, showsIndicators: false) {
                    HStack(spacing: LioTheme.Spacing.xs) {
                        ForEach(kindList, id: \.self) { kind in
                            LioFilterChip(title: kind.title(language), selected: kinds.contains(kind),
                                          identifier: "lio.explore.kind." + kind.identifier) {
                                if kinds.contains(kind) { kinds.remove(kind) } else { kinds.insert(kind) }
                            }
                        }
                    }
                }
            case .distance:
                ForEach([1000, 3000], id: \.self) { value in
                    LioFilterChip(title: "\(value / 1000) km", selected: radius == value,
                                  identifier: "lio.explore.radius.\(value)") {
                        radius = value
                        panel = nil
                    }
                }
            case .sort:
                LioFilterChip(title: best, selected: !nearest, identifier: "lio.explore.sort.best") {
                    nearest = false
                    panel = nil
                }
                LioFilterChip(title: closest, selected: nearest, identifier: "lio.explore.sort.closest") {
                    nearest = true
                    panel = nil
                }
            }
        }
    }

    // MARK: Results

    @ViewBuilder private var content: some View {
        switch phase {
        case .locating, .searching:
            ProgressView(phase == .locating ? language.text("Finding where you are…", "正在确定你的位置…")
                                            : language.text("Looking around…", "正在查找附近…"))
                .frame(maxWidth: .infinity, minHeight: 80)
        case .failed(let failure):
            if LioStateKind.redesignEnabled {
                LioStateView(kind: failureKind, title: message(failure), identifier: "lio.explore.problem") {
                    exploreRecovery(failure)
                }
                .lioCard(RoundedRectangle(cornerRadius: LioTheme.Radius.card))
            } else {
                VStack(alignment: .leading, spacing: LioTheme.Spacing.xs) {
                    Text(message(failure)).accessibilityIdentifier("lio.explore.problem")
                    exploreRecovery(failure)
                }
                .padding(LioTheme.Spacing.md)
                .frame(maxWidth: .infinity, alignment: .leading)
                .lioCard(RoundedRectangle(cornerRadius: LioTheme.Radius.card))
            }
        case .ready:
            let items = self.items
            if kinds.isEmpty {
                let text = language.text("Choose at least one kind of place.", "请至少选择一类地点。")
                if LioStateKind.redesignEnabled {
                    LioStateView(kind: .empty, title: text, identifier: "lio.explore.choose")
                } else {
                    note(text, id: "lio.explore.choose")
                }
            } else if resultQuery != query {
                ProgressView(language.text("Looking around…", "正在查找附近…"))
            } else if items.isEmpty {
                let text = language.text("No places in our guide nearby.", "附近暂无收录地点。")
                if LioStateKind.redesignEnabled {
                    LioStateView(kind: .empty, title: text, identifier: "lio.explore.empty", action: anotherArea)
                } else {
                    VStack(spacing: LioTheme.Spacing.sm) {
                        note(text, id: "lio.explore.empty")
                        anotherArea()
                    }
                }
            } else {
                if LioPlaceToolsFeature.drawersInBuild {
                    resultMap(items)
                }
                ForEach(items) { item in card(item) }
                if LioPlaceToolsFeature.drawersInBuild {
                    Text(language.text("Nearby results from Gaode (AMap)", "附近地点信息来自高德"))
                        .font(.footnote).foregroundStyle(LioTheme.inkSecondary)
                }
            }
        }
    }

    private func resultMap(_ items: [LioExploreGuide.Item]) -> some View {
        let userCoord = here.map { ($0.coordinate.latitude, $0.coordinate.longitude) }
        let userIsGCJ02 = here?.coordinate.referenceSystem == .gcj02
        let useWGS84 = LioMainlandCoordinates.shouldDisplayWGS84(
            userCoordinate: userCoord,
            userCoordinateIsGCJ02: userIsGCJ02
        )
        return Map(position: $camera) {
            ForEach(items) { item in
                let display = LioMainlandCoordinates.displayCoordinate(
                    latitude: item.coordinate.latitude,
                    longitude: item.coordinate.longitude,
                    isGCJ02: item.coordinate.referenceSystem == .gcj02,
                    useWGS84: useWGS84
                )
                Marker(item.entry.place.name(language),
                       coordinate: CLLocationCoordinate2D(latitude: display.latitude,
                                                          longitude: display.longitude))
                    .tint(LioTheme.vermilion)
            }
        }
        .frame(height: 220)
        .clipShape(RoundedRectangle(cornerRadius: LioTheme.Radius.card))
        .accessibilityIdentifier("lio.explore.map")
    }

    @ViewBuilder private func exploreRecovery(_ failure: LioNearbyFailure) -> some View {
        if failure == .consentNeeded {
            LioLocationConsentButton(language: language) { Task { await locate() } }
        }
        Button(language.text("Try again", "重试")) { Task { here == nil ? await locate() : await search() } }
            .frame(minHeight: 44)
        cityPicksFallbackButton
    }

    @ViewBuilder private var cityPicksFallbackButton: some View {
        if let city = LioPicksNavigation.normalizedCity(defaultCity),
           let route = LioPicksNavigation.seeAllRoute(city: city),
           router?.toolsShown == true {
            Button(LioPicksCopy.browseCityPicks(city: LioPicksCopy.cityLabel(id: city, language), language)) {
                router?.toolsPath.append(route)
            }
            .buttonStyle(LioSecondaryButtonStyle())
            .accessibilityIdentifier("lio.explore.browse-city-picks")
        }
    }

    private func anotherArea() -> some View {
        VStack(spacing: LioTheme.Spacing.xs) {
            Button(language.text("Search another area", "换个地方找")) { searchAnotherArea() }
                .buttonStyle(LioSecondaryButtonStyle())
                .accessibilityIdentifier("lio.explore.change-area")
            cityPicksFallbackButton
        }
    }

    private func card(_ item: LioExploreGuide.Item) -> some View {
        let place = item.entry.place
        return VStack(alignment: .leading, spacing: LioTheme.Spacing.xs) {
            Button { opened = item.entry } label: {
                VStack(alignment: .leading, spacing: 4) {
                    Text(place.name(language)).font(.headline).multilineTextAlignment(.leading)
                    if let other = place.secondaryName(language) {
                        Text(other).font(.subheadline).foregroundStyle(LioTheme.inkSecondary).multilineTextAlignment(.leading)
                    }
                    Text(([item.kind.title(language)] + distance(item.metres)).joined(separator: " · "))
                        .font(.subheadline.weight(.semibold)).foregroundStyle(LioTheme.jade)
                    if let intro = place.introShort(language) {
                        Text(intro).font(.subheadline).foregroundStyle(LioTheme.inkSecondary)
                            .multilineTextAlignment(.leading).fixedSize(horizontal: false, vertical: true)
                    }
                }
                .frame(maxWidth: .infinity, alignment: .leading)
                .contentShape(Rectangle())
            }
            .buttonStyle(.plain)
            .accessibilityIdentifier("lio.explore.open." + item.id)
            if let placePageAction {
                LioWishlistButton(language: language, identifier: "lio.explore.add." + item.id) {
                    placePageAction(place)
                }
            }
        }
        .padding(LioTheme.Spacing.md)
        .frame(maxWidth: .infinity, alignment: .leading)
        .lioCard(RoundedRectangle(cornerRadius: LioTheme.Radius.card))
    }

    private func distance(_ metres: Int?) -> [String] {
        guard let metres else { return [] }
        return [metres < 1000 ? "\(metres) m" : String(format: "%.1f km", Double(metres) / 1000)]
    }

    private func note(_ text: String, id: String) -> some View {
        Text(text)
            .foregroundStyle(LioTheme.inkSecondary)
            .multilineTextAlignment(.center)
            .frame(maxWidth: .infinity, minHeight: 80)
            .accessibilityIdentifier(id)
    }

    // MARK: Sight booking and the menu helper

    /// The tools Explore opens: shown only when this build has them and the router can open them.
    private var entries: some View {
        let shown = visibleTools
        let all: [(tool: LioTool, symbol: String, title: String, id: String)] = [
            (.attractionBooking, "ticket", language.text("Sight booking", "景点预约"), "lio.explore.booking"),
            (.menuOrder, "fork.knife", language.text("Order from a menu", "点餐"), "lio.explore.menu"),
        ]
        let tools = all.filter { shown.contains($0.tool) }
        return Group {
            if router?.toolsShown == true, !tools.isEmpty {
                VStack(spacing: LioTheme.Spacing.xs) {
                    ForEach(tools, id: \.id) { entry in
                        Button {
                            if let route = LioRoute(tool: entry.tool), router?.open(route) == true { dismiss() }
                        } label: {
                            Label(entry.title, systemImage: entry.symbol)
                        }
                        .buttonStyle(LioSecondaryButtonStyle())
                        .accessibilityIdentifier(entry.id)
                    }
                }
            }
        }
    }

    private var visibleTools: Set<LioTool> {
        var context = LioToolContext(language: language)
        context.taxiEntry = taxiEntry
        return Set(LioToolCatalog.visible(context.availability()))
    }

    // MARK: Loading

    private func locate() async {
        phase = .locating
        // P1-2: clear any stale previous-city address before re-locating, and resolve reverse geocoding
        // BEFORE updating `here` so `.task(id: searchTrigger)` never races with a nil or stale city.
        hereAddress = nil
        do {
            let location = try await service.currentLocation()
            try Task.checkCancellation()
            let resolvedAddress = try? await service.reverse(location.coordinate)
            try Task.checkCancellation()
            hereAddress = resolvedAddress
            here = location
        } catch is CancellationError {
            return
        } catch {
            failureKind = LioStateKind(failure: error)
            phase = .failed(error as? LioNearbyFailure ?? .unavailable)
        }
    }

    private func search() async {
        guard let query else {
            if here != nil { matches = []; resultQuery = nil; phase = .ready }
            return
        }
        phase = .searching
        do {
            let found = try await service.search(query)
            try Task.checkCancellation()
            guard query == self.query else { return }
            resultQuery = query
            camera = .automatic
            let confirmedCity = LioNearbyCityParser.confirmedCityKey(
                city: nil,
                address: hereAddress ?? here?.addressZH
            )
            matches = LioExploreGuide.intersect(found, with: catalog, kinds: kinds, confirmedCity: confirmedCity)
            phase = .ready
        } catch is CancellationError {
            return
        } catch {
            guard !Task.isCancelled, query == self.query else { return }
            matches = []
            failureKind = LioStateKind(failure: error)
            phase = .failed(error as? LioNearbyFailure ?? .unavailable)
        }
    }

    /// "Search another area": a wider circle first, then ask for the location again.
    private func searchAnotherArea() {
        if radius < 3000 { radius = 3000 } else { Task { await locate() } }
    }

    private func message(_ failure: LioNearbyFailure) -> String {
        switch failure {
        case .locationDenied: language.text("Allow location access to see places near you.", "请允许使用位置，才能查看你附近的地点。")
        case .signInRequired: language.text("Sign in again, then try again.", "请重新登录后重试。")
        case .notEnabled: language.text("Nearby isn’t available for this account yet.", "此账号暂未开通附近。")
        case .quotaExceeded: language.text("Nearby has reached its lookup limit for now. Try again later.", "附近的查找次数已达上限，请稍后再试。")
        case .rateLimited: language.text("Too many lookups right now. Try again later.", "查找太频繁，请稍后再试。")
        case .timedOut: language.text("This took too long. Try again.", "查找超时，请重试。")
        case .unavailable: language.text("Nearby isn’t available right now. Try again.", "附近暂时不可用，请重试。")
        case .consentNeeded: language.text("Use your location to see places around you.", "使用你的位置，才能显示周围的地点。")
        case .outsideMainland:
            language.text("Explore near me covers mainland China. Try Beijing or Shanghai in Nearby.",
                          "附近探索目前覆盖中国大陆，可在「附近」一键体验北京或上海。")
        }
    }
}
#endif
