#if os(iOS)
import MapKit
import SwiftUI
import UIKit

/// Nearby (#1421 item 5, #1428): places around the traveller from the Hong Kong NEARBY.1 relay,
/// on a map and in a list, with taxi, directions and a Chinese address card for each place.
struct LioNearbyService: Sendable {
    let currentLocation: @MainActor @Sendable () async throws -> LioTaxiPlace
    let search: @MainActor @Sendable (LioNearbyQuery) async throws -> [LioNearbyPOI]
    let reverse: @MainActor @Sendable (LioTaxiPlace.Coordinate) async throws -> String?
}

extension LioNearbyService {
    @MainActor static func internalBeta(relay: LioNearbyRelayClient) -> Self {
        LioNearbyService(currentLocation: {
            try relay.requireCurrentSession()
            do { return try await LioTaxiPickupLocation().pickup() }
            catch LioTaxiFailure.locationDenied { throw LioNearbyFailure.locationDenied }
        }, search: { query in
            try await relay.search(query)
        }, reverse: { center in
            try await relay.reverse(center)
        })
    }
}

private struct LioNearbyServiceKey: EnvironmentKey {
    static let defaultValue: LioNearbyService? = nil
}

extension EnvironmentValues {
    var lioNearbyService: LioNearbyService? {
        get { self[LioNearbyServiceKey.self] }
        set { self[LioNearbyServiceKey.self] = newValue }
    }
}

struct LioNearbyView: View {
    /// Which kinds of places the page offers (#1980). `.all` is the page as it was, with the switch between them.
    enum Group { case all, leisure, essentials }

    let language: LioLanguage
    let service: LioNearbyService
    private let group: Group
    @Environment(\.lioTaxiEntry) private var taxiEntry
    @State private var here: LioTaxiPlace?
    @State private var address: String?
    @State private var previewCity: LioMainlandPreviewCity?
    @State private var categories = Set(LioNearbyPlace.Category.leisure)
    /// Essentials are searched one kind at a time (luggage storage only on its own).
    @State private var essential: LioNearbyPlace.Category?
    private let essentialsEnabled = LioNearbyPlace.essentialsEnabled

    init(language: LioLanguage, service: LioNearbyService, group: Group = .all) {
        self.language = language
        self.service = service
        self.group = group
        _essential = State(initialValue: group == .essentials ? .atm : nil)
    }
    @State private var radius = 1000
    @State private var nearest = false
    private enum Panel { case kind, distance, sort }
    @State private var panel: Panel?
    @State private var resultQuery: LioNearbyQuery?
    @State private var matches: [LioNearbyPOI] = []
    private var places: [LioNearbyPOI] {
        phase == .ready && resultQuery == query ? matches : []
    }
    @State private var failureKind: LioStateKind = .error
    @State private var phase = LioNearbyPhase.locating
    @State private var selected: LioNearbyPOI?
    @State private var camera: MapCameraPosition = .automatic

    private var query: LioNearbyQuery? {
        here.map { LioNearbyQuery(center: $0.coordinate, categories: essential.map { [$0] } ?? categories,
                                  radius: radius, nearest: nearest) }
    }

    var body: some View {
        ScrollView {
            VStack(alignment: .leading, spacing: LioTheme.Spacing.sm) {
                locationRow
                filters
                map
                content
            }
            .padding(18)
        }
        .lioPageCanvas()
        .foregroundStyle(LioTheme.ink)
        .tint(LioTheme.vermilion)
        .navigationTitle(group == .essentials
                         ? language.pick(
                             en: "Nearby Essentials",
                             zh: "附近便利",
                             fr: "Essentiels à proximité",
                             ja: "周辺の便利スポット",
                             ru: "Полезное рядом",
                             es: "Básicos cerca",
                             ko: "주변 편의시설",
                             de: "Wichtiges in der Nähe"
                         )
                         : language.pick(
                             en: "Nearby",
                             zh: "附近",
                             fr: "À proximité",
                             ja: "周辺",
                             ru: "Рядом",
                             es: "Cerca",
                             ko: "주변",
                             de: "In der Nähe"
                         ))
        .navigationBarTitleDisplayMode(.inline)
        .task { await locate() }
        .task(id: query) { await search() }
        .navigationDestination(item: $selected) { place in
            LioNearbyPlaceView(language: language, place: place, taxiEntry: taxiEntry)
        }
    }

    private var locationRow: some View {
        HStack(spacing: 8) {
            Image(systemName: previewCity == nil ? "location.fill" : "map.fill")
                .foregroundStyle(LioTheme.vermilion)
                .accessibilityHidden(true)
            Text(previewCity.map {
                language.pick(
                    en: "Preview: \($0.title(language))",
                    zh: "体验模式：\($0.title(language))",
                    fr: "Aperçu : \($0.title(language))",
                    ja: "体験モード：\($0.title(language))",
                    ru: "Просмотр: \($0.title(language))",
                    es: "Prueba: \($0.title(language))",
                    ko: "체험 모드: \($0.title(language))",
                    de: "Vorschau: \($0.title(language))"
                )
            } ?? phase.locationLine(address: address ?? here?.addressZH, located: here != nil, language: language))
                .font(.subheadline)
                .foregroundStyle(LioTheme.inkSecondary)
                .lineLimit(2)
            Spacer(minLength: 8)
            Button {
                Task { await locate() }
            } label: {
                Image(systemName: "arrow.clockwise").frame(width: 44, height: 44)
            }
            .accessibilityLabel(language.pick(
                en: "Update location",
                zh: "重新定位",
                fr: "Actualiser la position",
                ja: "現在地を更新",
                ru: "Обновить местоположение",
                es: "Actualizar ubicación",
                ko: "위치 새로고침",
                de: "Standort aktualisieren"
            ))
            .accessibilityIdentifier("lio.nearby.relocate")
        }
        .accessibilityIdentifier("lio.nearby.location")
    }

    private var filters: some View {
        VStack(alignment: .leading, spacing: 8) {
            if essentialsEnabled && group == .all {
                Picker(language.pick(
                    en: "Kind of places",
                    zh: "地点类型",
                    fr: "Type de lieux",
                    ja: "スポット種別",
                    ru: "Тип мест",
                    es: "Tipo de lugares",
                    ko: "장소 유형",
                    de: "Art der Orte"
                ), selection: Binding(
                    get: { essential != nil },
                    set: { essentials in essential = essentials ? (essential ?? .atm) : nil })) {
                    Text(language.pick(
                        en: "Eat & explore",
                        zh: "吃喝玩逛",
                        fr: "Manger et explorer",
                        ja: "グルメ・観光",
                        ru: "Еда и прогулки",
                        es: "Comer y explorar",
                        ko: "맛집·둘러보기",
                        de: "Essen & Entdecken"
                    )).tag(false)
                    Text(LioNearbyPlace.convenienceTitle(language)).tag(true)
                }
                .pickerStyle(.segmented)
                .accessibilityIdentifier("lio.nearby.group")
            }
            if LioPlaceToolsFeature.drawersInBuild {
                let leisure = LioNearbyPlace.Category.leisure.filter { categories.contains($0) }
                let selected = essential.map { [$0] } ?? leisure
                let best = language.pick(
                    en: "Best",
                    zh: "推荐",
                    fr: "Recommandés",
                    ja: "おすすめ",
                    ru: "Лучшие",
                    es: "Destacados",
                    ko: "추천순",
                    de: "Empfohlen"
                )
                let closest = language.pick(
                    en: "Closest",
                    zh: "最近",
                    fr: "Les plus proches",
                    ja: "近い順",
                    ru: "Ближайшие",
                    es: "Más cercanos",
                    ko: "가까운순",
                    de: "Am nächsten"
                )
                LioPlaceDrawers(prefix: "lio.nearby.filters", options: [
                    (.kind, "kind", language.pick(
                        en: "Category",
                        zh: "分类",
                        fr: "Catégorie",
                        ja: "カテゴリ",
                        ru: "Категория",
                        es: "Categoría",
                        ko: "카테고리",
                        de: "Kategorie"
                    ),
                     selected.isEmpty ? language.pick(
                         en: "None",
                         zh: "未选择",
                         fr: "Aucune",
                         ja: "未選択",
                         ru: "Не выбрано",
                         es: "Ninguna",
                         ko: "선택 안 함",
                         de: "Keine"
                     ) :
                        selected.map { $0.title(language) }.joined(separator: " · ")),
                    (.distance, "distance", language.pick(
                        en: "Distance",
                        zh: "距离",
                        fr: "Distance",
                        ja: "距離",
                        ru: "Расстояние",
                        es: "Distancia",
                        ko: "거리",
                        de: "Entfernung"
                    ), distanceTitle(radius)),
                    (.sort, "sort", language.pick(
                        en: "Sort",
                        zh: "排序",
                        fr: "Trier",
                        ja: "並び替え",
                        ru: "Сортировка",
                        es: "Ordenar",
                        ko: "정렬",
                        de: "Sortierung"
                    ), nearest ? closest : best)
                ], open: $panel) { choice in
                    switch choice {
                    case .kind:
                        ScrollView(.horizontal, showsIndicators: false) {
                            HStack(spacing: 8) {
                                ForEach(essential == nil ? LioNearbyPlace.Category.leisure : LioNearbyPlace.Category.essentials,
                                        id: \.self) { category in
                                    let on = essential.map { $0 == category } ?? categories.contains(category)
                                    LioFilterChip(title: category.title(language), selected: on,
                                                  identifier: "lio.nearby.category." + category.rawValue) {
                                        if essential != nil { essential = category; panel = nil }
                                        else if on { categories.remove(category) } else { categories.insert(category) }
                                    }
                                }
                            }
                            .padding(.horizontal, LioTheme.outlineWidth)
                        }
                    case .distance:
                        ForEach(LioNearbyQuery.radii, id: \.self) { value in
                            LioFilterChip(title: distanceTitle(value), selected: radius == value,
                                          identifier: "lio.nearby.radius.\(value)") {
                                radius = value
                                panel = nil
                            }
                        }
                    case .sort:
                        LioFilterChip(title: best, selected: !nearest, identifier: "lio.nearby.sort.best") {
                            nearest = false
                            panel = nil
                        }
                        LioFilterChip(title: closest, selected: nearest, identifier: "lio.nearby.sort.closest") {
                            nearest = true
                            panel = nil
                        }
                    }
                }
            } else {
                ScrollView(.horizontal, showsIndicators: false) {
                    HStack(spacing: 8) {
                        ForEach(essential == nil ? LioNearbyPlace.Category.leisure : LioNearbyPlace.Category.essentials,
                                id: \.self) { category in
                            let on = essential.map { $0 == category } ?? categories.contains(category)
                            LioFilterChip(title: category.title(language), selected: on,
                                          identifier: "lio.nearby.category." + category.rawValue) {
                                if essential != nil { essential = category }
                                else if on { categories.remove(category) } else { categories.insert(category) }
                            }
                        }
                    }
                    .padding(.horizontal, LioTheme.outlineWidth)
                }
                // R1 (#2777): distance and order as the same chips instead of system-grey segmented controls, which are
                // not in the palette.
                ScrollView(.horizontal, showsIndicators: false) {
                    HStack(spacing: 8) {
                        ForEach(LioNearbyQuery.radii, id: \.self) { value in
                            LioFilterChip(title: value < 1000 ? "\(value) m" : "\(value / 1000) km", selected: radius == value,
                                          identifier: "lio.nearby.radius.\(value)") { radius = value }
                        }
                        Divider().frame(height: 24).accessibilityHidden(true)
                        LioFilterChip(title: language.pick(
                            en: "Best",
                            zh: "推荐",
                            fr: "Recommandés",
                            ja: "おすすめ",
                            ru: "Лучшие",
                            es: "Destacados",
                            ko: "추천순",
                            de: "Empfohlen"
                        ), selected: !nearest,
                                      identifier: "lio.nearby.sort.best") { nearest = false }
                        LioFilterChip(title: language.pick(
                            en: "Closest",
                            zh: "最近",
                            fr: "Les plus proches",
                            ja: "近い順",
                            ru: "Ближайшие",
                            es: "Más cercanos",
                            ko: "가까운순",
                            de: "Am nächsten"
                        ), selected: nearest,
                                      identifier: "lio.nearby.sort.closest") { nearest = true }
                    }
                    // The selected chip's outline sits on the scroll view's edge; keep it from being clipped.
                    .padding(.horizontal, LioTheme.outlineWidth)
                }
            }
        }
    }

    private func distanceTitle(_ value: Int) -> String {
        value < 1000 ? "\(value) m" : "\(value / 1000) km"
    }

    private var map: some View {
        let liveCoord: (latitude: Double, longitude: Double)? = (previewCity == nil)
            ? here.map { ($0.coordinate.latitude, $0.coordinate.longitude) }
            : nil
        let liveIsGCJ02 = (previewCity == nil) && (here?.coordinate.referenceSystem == .gcj02)
        let useWGS84 = LioMainlandCoordinates.shouldDisplayWGS84(
            userCoordinate: liveCoord,
            userCoordinateIsGCJ02: liveIsGCJ02
        )
        return Map(position: $camera) {
            if previewCity == nil {
                UserAnnotation()
            }
            ForEach(places) { place in
                let display = LioMainlandCoordinates.displayCoordinate(
                    latitude: place.coordinate.latitude,
                    longitude: place.coordinate.longitude,
                    isGCJ02: place.coordinate.referenceSystem == .gcj02,
                    useWGS84: useWGS84
                )
                Marker(place.name, systemImage: symbol(place.category),
                       coordinate: CLLocationCoordinate2D(latitude: display.latitude,
                                                          longitude: display.longitude))
                .tint(LioTheme.vermilion)
            }
        }
        .frame(height: 220)
        .clipShape(RoundedRectangle(cornerRadius: LioTheme.Radius.card))
        .overlay { RoundedRectangle(cornerRadius: LioTheme.Radius.card).stroke(LioTheme.hairline).allowsHitTesting(false) }
        .accessibilityLabel(language.pick(
            en: "Map of nearby places",
            zh: "附近地点地图",
            fr: "Carte des lieux à proximité",
            ja: "周辺スポットの地図",
            ru: "Карта мест поблизости",
            es: "Mapa de lugares cercanos",
            ko: "주변 장소 지도",
            de: "Karte der Orte in der Nähe"
        ))
        .accessibilityIdentifier("lio.nearby.map")
    }

    @ViewBuilder private var content: some View {
        switch phase == .ready && resultQuery != query ? .searching : phase {
        case .locating, .searching:
            ProgressView(phase == .locating
                         ? language.pick(
                             en: "Finding where you are…",
                             zh: "正在确定你的位置…",
                             fr: "Localisation en cours…",
                             ja: "現在地を確認中…",
                             ru: "Определяем ваше местоположение…",
                             es: "Buscando dónde estás…",
                             ko: "현재 위치를 찾는 중…",
                             de: "Standort wird ermittelt…"
                         )
                         : language.pick(
                             en: "Looking around…",
                             zh: "正在查找附近…",
                             fr: "Recherche aux alentours…",
                             ja: "周辺を探しています…",
                             ru: "Ищем места поблизости…",
                             es: "Buscando alrededor…",
                             ko: "주변을 찾는 중…",
                             de: "Umgebung wird durchsucht…"
                         ))
                .frame(maxWidth: .infinity, minHeight: 80)
        case .failed(let failure):
            if LioStateKind.redesignEnabled {
                LioStateView(kind: failureKind, title: message(failure), identifier: "lio.nearby.problem") {
                    nearbyRecovery(failure)
                }
                .lioCard(RoundedRectangle(cornerRadius: LioTheme.Radius.card))
            } else {
                VStack(alignment: .leading, spacing: 8) {
                    Text(message(failure)).accessibilityIdentifier("lio.nearby.problem")
                    nearbyRecovery(failure)
                }
                .padding(LioTheme.Spacing.md)
                .frame(maxWidth: .infinity, alignment: .leading)
                .lioCard(RoundedRectangle(cornerRadius: LioTheme.Radius.card))
            }
        case .ready:
            if let essential {
                // NEARBY.2 fixed wording: ATMs never claimed to take foreign cards; luggage found by name only.
                Text(essential.heading(language))
                    .font(.subheadline.weight(.semibold))
                    .foregroundStyle(LioTheme.inkSecondary)
                    .fixedSize(horizontal: false, vertical: true)
                    .accessibilityIdentifier("lio.nearby.essential-heading")
            }
            if places.isEmpty {
                let message = essential == nil && categories.isEmpty
                    ? language.pick(
                        en: "Choose at least one kind of place.",
                        zh: "请至少选择一类地点。",
                        fr: "Choisissez au moins un type de lieu.",
                        ja: "少なくとも1つのカテゴリを選択してください。",
                        ru: "Выберите хотя бы одну категорию мест.",
                        es: "Elige al menos un tipo de lugar.",
                        ko: "최소 한 가지 장소 유형을 선택하세요.",
                        de: "Wähle mindestens eine Kategorie aus."
                    )
                    : language.pick(
                        en: "Nothing found in this range. Try a larger distance.",
                        zh: "这个范围内没有找到，试试扩大范围。",
                        fr: "Rien trouvé dans ce rayon. Essayez une distance plus grande.",
                        ja: "この範囲では見つかりませんでした。距離を広げてお試しください。",
                        ru: "В этом радиусе ничего не найдено. Попробуйте увеличить расстояние.",
                        es: "No se encontró nada en este radio. Prueba con una distancia mayor.",
                        ko: "이 반경에서 찾지 못했습니다. 거리를 넓혀 보세요.",
                        de: "In diesem Umkreis nichts gefunden. Probiere eine größere Entfernung."
                    )
                if LioStateKind.redesignEnabled {
                    LioStateView(kind: .empty, title: message, identifier: "lio.nearby.empty")
                } else {
                    Text(message)
                        .foregroundStyle(LioTheme.inkSecondary)
                        .frame(maxWidth: .infinity, minHeight: 80)
                        .accessibilityIdentifier("lio.nearby.empty")
                }
            }
            ForEach(places) { place in
                Button { selected = place } label: { row(place) }
                    .buttonStyle(.plain)
                    .accessibilityIdentifier("lio.nearby.place")
            }
            Text(language.pick(
                en: "Places from Gaode (AMap)",
                zh: "地点信息来自高德",
                fr: "Lieux fournis par Gaode (AMap)",
                ja: "スポット情報提供：高徳地図（AMap）",
                ru: "Данные о местах: Gaode (AMap)",
                es: "Lugares de Gaode (AMap)",
                ko: "장소 정보 제공: 가오더 지도(AMap)",
                de: "Orte von Gaode (AMap)"
            ))
                .font(.footnote)
                .foregroundStyle(LioTheme.inkSecondary)
        }
    }

    @ViewBuilder private func nearbyRecovery(_ failure: LioNearbyFailure) -> some View {
        if failure == .outsideMainland {
            VStack(alignment: .leading, spacing: 8) {
                HStack(spacing: 8) {
                    ForEach(LioMainlandPreviewCity.allCases) { city in
                        Button(city.buttonTitle(language)) {
                            switchToPreviewCity(city)
                        }
                        .buttonStyle(.borderedProminent)
                        .tint(LioTheme.vermilion)
                        .frame(minHeight: 44)
                        .accessibilityIdentifier("lio.nearby.preview.\(city.rawValue)")
                    }
                }
                Button(language.pick(
                    en: "Try current location again",
                    zh: "重新检测定位",
                    fr: "Réessayer la position actuelle",
                    ja: "現在地を再確認",
                    ru: "Проверить геолокацию снова",
                    es: "Reintentar ubicación actual",
                    ko: "현재 위치 다시 확인",
                    de: "Aktuellen Standort erneut prüfen"
                )) {
                    Task { await locate() }
                }
                .frame(minHeight: 44)
            }
        } else {
            if failure == .consentNeeded {
                LioLocationConsentButton(language: language) { Task { await locate() } }
            }
            HStack {
                if failure == .locationDenied {
                    Button(language.pick(
                        en: "Open Settings",
                        zh: "打开设置",
                        fr: "Ouvrir Réglages",
                        ja: "設定を開く",
                        ru: "Открыть настройки",
                        es: "Abrir Ajustes",
                        ko: "설정 열기",
                        de: "Einstellungen öffnen"
                    )) {
                        if let url = URL(string: UIApplication.openSettingsURLString) { UIApplication.shared.open(url) }
                    }
                }
                Button(language.pick(
                    en: "Try again",
                    zh: "重试",
                    fr: "Réessayer",
                    ja: "もう一度試す",
                    ru: "Повторить",
                    es: "Reintentar",
                    ko: "다시 시도",
                    de: "Erneut versuchen"
                )) { Task { here == nil ? await locate() : await search() } }
            }
            .frame(minHeight: 44)
        }
    }

    private func switchToPreviewCity(_ city: LioMainlandPreviewCity) {
        previewCity = city
        here = city.pickupPlace
        address = city.addressZH
        matches = []
        resultQuery = nil
        phase = .searching
    }

    private func row(_ place: LioNearbyPOI) -> some View {
        HStack(alignment: .top, spacing: LioTheme.Spacing.sm) {
            Image(systemName: symbol(place.category))
                .foregroundStyle(LioTheme.vermilion)
                .frame(width: 36, height: 36)
                .background(LioTheme.surfaceSunken, in: RoundedRectangle(cornerRadius: LioTheme.Radius.small))
                .accessibilityHidden(true)
            VStack(alignment: .leading, spacing: 3) {
                Text(place.name).font(.headline)
                Text(details(place)).font(.footnote).foregroundStyle(LioTheme.inkSecondary)
                if let address = place.address {
                    Text(address).font(.footnote).foregroundStyle(LioTheme.inkSecondary).lineLimit(1)
                }
            }
            Spacer(minLength: 8)
            Image(systemName: "chevron.forward").font(.footnote).foregroundStyle(LioTheme.inkSecondary)
                .accessibilityHidden(true)
        }
        .padding(LioTheme.Spacing.sm)
        .frame(maxWidth: .infinity, minHeight: 60, alignment: .leading)
        .lioCard(RoundedRectangle(cornerRadius: LioTheme.Radius.card))
        .contentShape(RoundedRectangle(cornerRadius: LioTheme.Radius.card))
    }

    private func details(_ place: LioNearbyPOI) -> String {
        var parts = [String]()
        if let category = place.category { parts.append(category.title(language)) }
        if let meters = place.meters { parts.append(meters < 1000 ? "\(meters) m" : String(format: "%.1f km", Double(meters) / 1000)) }
        if let rating = place.rating { parts.append("★ " + rating) }
        if let cost = place.cost {
            parts.append(language.pick(
                en: "about ",
                zh: "人均",
                fr: "env. ",
                ja: "目安 ",
                ru: "около ",
                es: "unos ",
                ko: "평균 ",
                de: "ca. "
            ) + cost)
        }
        return parts.joined(separator: " · ")
    }

    private func symbol(_ category: LioNearbyPlace.Category?) -> String {
        switch category {
        case .food: "fork.knife"
        case .coffee: "cup.and.saucer.fill"
        case .sights: "camera.fill"
        case .shopping: "bag.fill"
        case .atm: "banknote"
        case .pharmacy: "cross.case.fill"
        case .toilet: "toilet.fill"
        case .luggage: "suitcase.fill"
        case .community: "building.2.fill"
        case nil: "mappin"
        }
    }

    private func locate() async {
        let previous = here
        let previousPhase = phase
        previewCity = nil
        phase = .locating
        do {
            let location = try await service.currentLocation()
            try Task.checkCancellation()
            guard LioMainlandCoordinates.isLikelyInMainlandChina(location.coordinate) else {
                here = nil
                address = nil
                matches = []
                failureKind = .empty
                phase = .failed(.outsideMainland)
                return
            }
            here = location
            if location.coordinate == previous?.coordinate {
                // Same spot: the search task keyed by the query does not rerun, and the address is unchanged.
                switch phase.afterRelocatingToSameSpot(before: previousPhase) {
                case .keep: break
                case .show(let restored): phase = restored
                case .searchAgain: await search()
                }
                return
            }
            address = try? await service.reverse(location.coordinate)
        } catch is CancellationError {
            return
        } catch {
            failureKind = LioStateKind(failure: error)
            phase = .failed(error as? LioNearbyFailure ?? .unavailable)
        }
    }

    private func search() async {
        guard let query else { return }
        phase = .searching
        do {
            let found = try await service.search(query)
            try Task.checkCancellation()
            guard query == self.query else { return }
            resultQuery = query
            matches = found
            phase = .ready
            camera = .automatic
        } catch is CancellationError {
            return
        } catch {
            guard !Task.isCancelled, query == self.query else { return }
            matches = []
            failureKind = LioStateKind(failure: error)
            phase = .failed(error as? LioNearbyFailure ?? .unavailable)
        }
    }

    private func message(_ failure: LioNearbyFailure) -> String {
        switch failure {
        case .locationDenied:
            language.pick(
                en: "Allow location access to see places near you.",
                zh: "请允许使用位置，才能查看你附近的地点。",
                fr: "Autorisez l’accès à la position pour voir les lieux proches.",
                ja: "周辺のスポットを表示するには位置情報へのアクセスを許可してください。",
                ru: "Разрешите доступ к геолокации, чтобы видеть места рядом.",
                es: "Permite el acceso a la ubicación para ver lugares cerca de ti.",
                ko: "주변 장소를 보려면 위치 접근을 허용해 주세요.",
                de: "Erlaube den Standortzugriff, um Orte in deiner Nähe zu sehen."
            )
        case .signInRequired:
            language.pick(
                en: "Sign in again, then try again.",
                zh: "请重新登录后重试。",
                fr: "Reconnectez-vous puis réessayez.",
                ja: "再ログインしてからもう一度お試しください。",
                ru: "Войдите снова и повторите попытку.",
                es: "Vuelve a iniciar sesión e inténtalo de nuevo.",
                ko: "다시 로그인한 뒤 시도해 주세요.",
                de: "Melde dich erneut an und versuche es noch einmal."
            )
        case .notEnabled:
            language.pick(
                en: "Nearby isn’t available for this account yet.",
                zh: "此账号暂未开通附近。",
                fr: "À proximité n’est pas encore disponible pour ce compte.",
                ja: "このアカウントでは周辺検索をまだ利用できません。",
                ru: "Раздел «Рядом» пока недоступен для этого аккаунта.",
                es: "Cerca aún no está disponible para esta cuenta.",
                ko: "이 계정에서는 아직 주변 기능을 이용할 수 없습니다.",
                de: "„In der Nähe“ ist für dieses Konto noch nicht verfügbar."
            )
        case .quotaExceeded:
            language.pick(
                en: "Nearby has reached its lookup limit for now. Try again later.",
                zh: "附近的查找次数已达上限，请稍后再试。",
                fr: "La limite de recherches à proximité est atteinte pour le moment. Réessayez plus tard.",
                ja: "周辺検索の上限に達しました。しばらくしてからお試しください。",
                ru: "Достигнут лимит поиска поблизости. Попробуйте позже.",
                es: "Se ha alcanzado el límite de búsquedas cercanas por ahora. Inténtalo más tarde.",
                ko: "주변 검색 한도에 도달했습니다. 잠시 후 다시 시도하세요.",
                de: "Das Suchlimit für Orte in der Nähe ist vorerst erreicht. Bitte später erneut versuchen."
            )
        case .rateLimited:
            language.pick(
                en: "Too many lookups right now. Try again later.",
                zh: "查找太频繁，请稍后再试。",
                fr: "Trop de recherches en ce moment. Réessayez plus tard.",
                ja: "検索が集中しています。しばらくしてからお試しください。",
                ru: "Слишком много поисков подряд. Попробуйте позже.",
                es: "Demasiadas búsquedas ahora mismo. Inténtalo más tarde.",
                ko: "검색이 너무 자주 요청되었습니다. 잠시 후 다시 시도하세요.",
                de: "Gerade zu viele Suchen. Bitte später erneut versuchen."
            )
        case .timedOut:
            language.pick(
                en: "This took too long. Try again.",
                zh: "查找超时，请重试。",
                fr: "L’opération a pris trop de temps. Réessayez.",
                ja: "処理がタイムアウトしました。もう一度お試しください。",
                ru: "Поиск занял слишком много времени. Попробуйте ещё раз.",
                es: "Tardó demasiado. Inténtalo de nuevo.",
                ko: "시간이 초과되었습니다. 다시 시도하세요.",
                de: "Das hat zu lange gedauert. Bitte erneut versuchen."
            )
        case .unavailable:
            failureKind == .offline ? LioToolOffline.message(language)
                : LioNearbyPlace.unavailableText(language, community: essential == .community)
        case .consentNeeded:
            language.pick(
                en: "Use your location to see places around you.",
                zh: "使用你的位置，才能显示周围的地点。",
                fr: "Utilisez votre position pour afficher les lieux autour de vous.",
                ja: "周辺のスポットを表示するには位置情報を使用してください。",
                ru: "Используйте геолокацию, чтобы видеть места вокруг вас.",
                es: "Usa tu ubicación para ver los lugares a tu alrededor.",
                ko: "주변 장소를 보려면 현재 위치를 사용하세요.",
                de: "Nutze deinen Standort, um Orte in deiner Umgebung zu sehen."
            )
        case .outsideMainland:
            language.pick(
                en: "Nearby places cover mainland China. Switch to Beijing or Shanghai below to explore.",
                zh: "附近地点目前覆盖中国大陆。点击下方一键切换北京或上海体验模式。",
                fr: "Les lieux à proximité couvrent la Chine continentale. Passez à Pékin ou Shanghai ci-dessous pour explorer.",
                ja: "周辺スポットは中国本土に対応しています。下のボタンで北京または上海の体験モードに切り替えてお試しください。",
                ru: "Места поблизости доступны в материковом Китае. Выберите ниже Пекин или Шанхай, чтобы посмотреть пример.",
                es: "Los lugares cercanos cubren China continental. Cambia abajo a Pekín o Shanghái para explorar.",
                ko: "주변 장소는 중국 본토를 지원합니다. 아래에서 베이징 또는 상하이 체험 모드로 전환해 둘러보세요.",
                de: "Orte in der Nähe gelten für Festlandchina. Wechsle unten zum Entdecken zu Peking oder Shanghai."
            )
        }
    }
}

/// One place: name, details, and the actions a traveller needs next.
struct LioNearbyPlaceView: View {
    let language: LioLanguage
    let place: LioNearbyPOI
    let taxiEntry: LioTaxiEntry?
    @State private var showsAddress = false
    @State private var directionsUnavailable = false

    var body: some View {
        ScrollView {
            VStack(alignment: .leading, spacing: LioTheme.Spacing.md) {
                VStack(alignment: .leading, spacing: 6) {
                    Text(place.name).font(LioTheme.display(.title2).weight(.bold))
                    if let address = place.address { Text(address).foregroundStyle(LioTheme.inkSecondary) }
                    if let hours = place.hours {
                        Label(hours, systemImage: "clock").font(.subheadline).foregroundStyle(LioTheme.inkSecondary)
                    }
                    HStack(spacing: 12) {
                        if let rating = place.rating { Label(rating, systemImage: "star.fill") }
                        if let cost = place.cost {
                            Text(language.pick(
                                en: "About \(cost) per person",
                                zh: "人均约 \(cost)",
                                fr: "Environ \(cost) par personne",
                                ja: "1人あたり約 \(cost)",
                                ru: "Около \(cost) на человека",
                                es: "Unos \(cost) por persona",
                                ko: "1인당 약 \(cost)",
                                de: "Ca. \(cost) pro Person"
                            ))
                        }
                    }
                    .font(.subheadline)
                    .foregroundStyle(LioTheme.inkSecondary)
                }
                if let taxiEntry {
                    NavigationLink {
                        LioTaxiView(language: language, service: taxiEntry.service, tripPlaces: taxiEntry.tripPlaces,
                                    recentStore: taxiEntry.recentStore, destination: place.taxiPlace)
                    } label: {
                        action(language.pick(
                            en: LioRideFeature.english("Ride here"),
                            zh: "打车去这里",
                            fr: "Y aller en taxi",
                            ja: "ここへ配車",
                            ru: "Поехать на такси",
                            es: "Ir en taxi",
                            ko: "택시로 이동",
                            de: "Mit Taxi dorthin"
                        ), symbol: "car.fill", prominent: true)
                    }
                    .buttonStyle(.plain)
                    .accessibilityIdentifier("lio.nearby.action.taxi")
                }
                Button(action: directions) {
                    action(language.pick(
                        en: "Directions in AMap",
                        zh: "用高德地图导航",
                        fr: "Itinéraire dans AMap",
                        ja: "AMap で経路案内",
                        ru: "Маршрут в AMap",
                        es: "Cómo llegar en AMap",
                        ko: "AMap으로 길찾기",
                        de: "Route in AMap"
                    ), symbol: "arrow.triangle.turn.up.right.diamond.fill")
                }
                .buttonStyle(.plain)
                .accessibilityIdentifier("lio.nearby.action.directions")
                if directionsUnavailable {
                    Text(language.pick(
                        en: "Install AMap or Apple Maps to get directions.",
                        zh: "请安装高德地图或苹果地图后再导航。",
                        fr: "Installez AMap ou Plans d’Apple pour obtenir un itinéraire.",
                        ja: "経路案内を使うには AMap または Apple マップをインストールしてください。",
                        ru: "Установите AMap или Карты Apple, чтобы построить маршрут.",
                        es: "Instala AMap o Mapas de Apple para obtener indicaciones.",
                        ko: "길찾기를 사용하려면 AMap 또는 Apple 지도를 설치하세요.",
                        de: "Installiere AMap oder Apple Karten für die Navigation."
                    ))
                        .font(.footnote).foregroundStyle(LioTheme.inkSecondary)
                }
                Button { showsAddress = true } label: {
                    action(language.pick(
                        en: "Show the address in Chinese",
                        zh: "出示中文地址",
                        fr: "Afficher l’adresse en chinois",
                        ja: "中国語の住所を表示",
                        ru: "Показать адрес на китайском",
                        es: "Mostrar la dirección en chino",
                        ko: "중국어 주소 보여주기",
                        de: "Adresse auf Chinesisch zeigen"
                    ), symbol: "text.bubble")
                }
                .buttonStyle(.plain)
                .accessibilityIdentifier("lio.nearby.action.address")
            }
            .frame(maxWidth: .infinity, alignment: .leading)
            .padding(18)
        }
        .lioPageCanvas()
        .foregroundStyle(LioTheme.ink)
        .navigationTitle(place.name)
        .navigationBarTitleDisplayMode(.inline)
        .fullScreenCover(isPresented: $showsAddress) {
            LioShowCardSheet(language: language,
                             content: .driver(nameZH: place.name, nameEN: nil, addressZH: place.address,
                                              requestZH: "请带我去这里。"),
                             title: language.pick(
                                 en: "Show the address",
                                 zh: "出示中文地址",
                                 fr: "Afficher l’adresse",
                                 ja: "住所を表示",
                                 ru: "Показать адрес",
                                 es: "Mostrar la dirección",
                                 ko: "주소 보여주기",
                                 de: "Adresse zeigen"
                             ), identifierPrefix: "lio.nearby.address")
        }
    }

    private func action(_ title: String, symbol: String, prominent: Bool = false) -> some View {
        Label(title, systemImage: symbol)
            .font(.headline)
            .foregroundStyle(prominent ? LioTheme.onVermilion : LioTheme.ink)
            .frame(maxWidth: .infinity, minHeight: 52)
            .background(prominent ? LioTheme.vermilion : LioTheme.surface,
                        in: RoundedRectangle(cornerRadius: LioTheme.Radius.card))
            .overlay {
                if !prominent {
                    RoundedRectangle(cornerRadius: LioTheme.Radius.card).stroke(LioTheme.hairline).allowsHitTesting(false)
                }
            }
    }

    /// AMap first (GCJ-02 coordinates, `dev=0`), then Apple Maps; nothing is sent to our servers.
    private func directions() {
        let urls = LioPlaceActions.directionURLs(latitude: place.coordinate.latitude,
                                                 longitude: place.coordinate.longitude, name: place.name)
        Task { @MainActor in
            for url in urls { if await UIApplication.shared.open(url) { return } }
            directionsUnavailable = true
        }
    }
}

#if DEBUG
extension LioNearbyService {
    static var previewFromArguments: LioNearbyService? {
        guard ProcessInfo.processInfo.arguments.contains("--lio-nearby-preview") else { return nil }
        let denied = ProcessInfo.processInfo.arguments.contains("--lio-nearby-preview-location-denied")
        let empty = ProcessInfo.processInfo.arguments.contains("--lio-nearby-preview-empty")
        let offline = ProcessInfo.processInfo.arguments.contains("--lio-nearby-preview-offline")
        return LioNearbyService(currentLocation: {
            if denied { throw LioNearbyFailure.locationDenied }
            return .init(nameZH: "王府井", nameEN: "Wangfujing", addressZH: "北京市东城区王府井大街",
                         coordinate: .init(latitude: 39.9110, longitude: 116.4102, referenceSystem: .wgs84))
        }, search: { query in
            if offline { throw URLError(.notConnectedToInternet) }
            if empty { return [] }
            let all: [LioNearbyPOI] = [
                .init(id: "1", name: "四季民福烤鸭店", address: "东华门大街", category: .food,
                      coordinate: .init(latitude: 39.9142, longitude: 116.4035, referenceSystem: .gcj02),
                      meters: 420, rating: "4.7", cost: "¥180", hours: "10:30-22:00", photo: nil),
                .init(id: "2", name: "街角咖啡", address: nil, category: .coffee,
                      coordinate: .init(latitude: 39.9100, longitude: 116.4120, referenceSystem: .gcj02),
                      meters: 260, rating: "4.5", cost: nil, hours: nil, photo: nil),
                .init(id: "3", name: "故宫博物院", address: "景山前街4号", category: .sights,
                      coordinate: .init(latitude: 39.9163, longitude: 116.3972, referenceSystem: .gcj02),
                      meters: 1250, rating: "4.9", cost: "¥60", hours: "08:30-17:00", photo: nil),
                .init(id: "4", name: "示例银行ATM(王府井)", address: "王府井大街", category: .atm,
                      coordinate: .init(latitude: 39.9125, longitude: 116.4108, referenceSystem: .gcj02),
                      meters: 150, rating: nil, cost: nil, hours: nil, photo: nil),
                .init(id: "5", name: "示例大药房", address: "金鱼胡同", category: .pharmacy,
                      coordinate: .init(latitude: 39.9131, longitude: 116.4117, referenceSystem: .gcj02),
                      meters: 310, rating: nil, cost: nil, hours: "08:00-22:00", photo: nil),
                .init(id: "6", name: "公共厕所(王府井步行街)", address: "王府井步行街", category: .toilet,
                      coordinate: .init(latitude: 39.9118, longitude: 116.4111, referenceSystem: .gcj02),
                      meters: 90, rating: nil, cost: nil, hours: nil, photo: nil),
                .init(id: "7", name: "示例行李寄存", address: "王府井大街", category: .luggage,
                      coordinate: .init(latitude: 39.9140, longitude: 116.4100, referenceSystem: .gcj02),
                      meters: 480, rating: nil, cost: nil, hours: nil, photo: nil),
                .init(id: "8", name: "示例社区服务中心", address: "东华门街道", category: .community,
                      coordinate: .init(latitude: 39.9135, longitude: 116.4090, referenceSystem: .gcj02),
                      meters: 380, rating: nil, cost: nil, hours: "09:00-17:00", photo: nil),
            ]
            let matching = all.filter { $0.category.map(query.categories.contains) ?? false && ($0.meters ?? 0) <= query.radius }
            return query.nearest ? matching.sorted { ($0.meters ?? .max) < ($1.meters ?? .max) } : matching
        }, reverse: { _ in "北京市东城区王府井大街" })
    }
}
#endif
#endif
