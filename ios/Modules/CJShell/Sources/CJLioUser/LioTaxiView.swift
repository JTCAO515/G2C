import Foundation

#if os(iOS)
import SwiftUI
import UIKit

struct LioTaxiView: View {
    private typealias Action = LioTaxiRequestState.Action
    let language: LioLanguage
    let service: LioTaxiService
    let tripPlaces: [LioTaxiPlace]
    let recentStore: LioTaxiRecentPlaces?
    @State var destination: LioTaxiPlace?
    /// #1766: open the destination search at once, with this text in the search field (the Business section's cards).
    var opensDestinationPicker = false
    var initialSearch = ""
    @State private var openedPicker = false
    @State private var pickup = LioTaxiPickupState()
    @Environment(\.lioLocationConsent) private var locationConsent
    @Environment(\.lioConsentSessionIsCurrent) private var sessionIsCurrent
    @State private var recent: [LioTaxiPlace] = []
    @State private var fares: [LioTaxiFare] = []
    @State private var recentNotice: String?
    @State private var failure: RequestFailure?
    @State private var preview = LioRidePreview()
    @State private var requests = LioTaxiRequestState()
    @State private var sheet: Sheet?
    @State private var driverPlace: LioTaxiPlace?
    @State private var outsideMainlandNotice = false
    @State private var activePreviewCity: LioMainlandPreviewCity?
    @AppStorage("lio.taxi.seen-guide.v1") private var seenGuide = false
    @Environment(\.scenePhase) private var scenePhase
    @Environment(\.dynamicTypeSize) private var typeSize

    private enum Sheet: String, Identifiable {
        case destination, pickup, guide
        var id: Self { self }
    }

    private struct RequestFailure {
        let action: Action
        let message: String
        let kind: LioStateKind
    }

    private var endpoints: LioTaxiEndpoints {
        LioTaxiEndpoints(pickup: pickup.place, destination: pickup.destinationAllowed ? destination : nil,
                         candidates: tripPlaces)
    }

    private var route: LioTaxiRoute? { endpoints.route }

    private var requestPending: Bool { requests.current != nil }

    var body: some View {
        let read = pickup.pending
        ScrollView {
            VStack(alignment: .leading, spacing: 16) {
                if let driving = service.driving, sessionIsCurrent(), scenePhase != .background {
                    rideMap(driving)
                }
                routeCard
                if service.driving != nil, !seenGuide {
                    Button { sheet = .guide } label: {
                        Label(language.pick(
                            en: "How to use DiDi",
                            zh: "如何使用滴滴",
                            fr: "Comment utiliser DiDi",
                            ja: "DiDi の使い方",
                            ru: "Как пользоваться DiDi",
                            es: "Cómo usar DiDi",
                            ko: "디디(DiDi) 사용법",
                            de: "So nutzt du DiDi"
                        ), systemImage: "questionmark.circle")
                            .frame(minHeight: 44)
                    }
                    .accessibilityIdentifier("lio.taxi.guide.inline")
                }
                if sessionIsCurrent() {
                    pickupStatus
                } else {
                    Text(message(LioTaxiFailure.signInRequired))
                        .foregroundStyle(LioTheme.inkSecondary)
                        .accessibilityIdentifier("lio.taxi.pickup.session-expired")
                }
                if outsideMainlandNotice || activePreviewCity != nil {
                    mainlandPreviewBanner
                }
                if let recentNotice { Text(recentNotice).foregroundStyle(LioTheme.inkSecondary) }
                estimateCard
                if LioStateKind.redesignEnabled, let failure {
                    LioStateView(kind: failure.kind, title: failure.message, identifier: "lio.taxi.problem") {
                        retryRide(failure)
                    }
                    .lioCard(RoundedRectangle(cornerRadius: LioTheme.Radius.card))
                }
            }
            .padding(LioTheme.Spacing.md)
            // At accessibility sizes the pinned action bar can cover the destination on small phones.
            if typeSize.isAccessibilitySize { rideActions }
        }
        .safeAreaInset(edge: .bottom, spacing: 0) {
            if !typeSize.isAccessibilitySize { rideActions }
        }
        .lioPageCanvas()
        .foregroundStyle(LioTheme.ink)
        .tint(LioTheme.vermilion)
        .navigationTitle(language.pick(
            en: LioRideFeature.english("Ride"),
            zh: "打车",
            fr: "Taxi",
            ja: "配車",
            ru: "Такси",
            es: "Taxi",
            ko: "택시",
            de: "Taxi"
        ))
        .navigationBarTitleDisplayMode(.inline)
        .toolbar {
            ToolbarItem(placement: .topBarTrailing) {
                Button { sheet = .guide } label: {
                    Image(systemName: "questionmark.circle").foregroundStyle(LioTheme.ink)
                }
                    .accessibilityLabel(language.pick(
                        en: LioRideFeature.english("Ride guide"),
                        zh: "打车指南",
                        fr: "Guide taxi",
                        ja: "配車ガイド",
                        ru: "Гид по такси",
                        es: "Guía de taxi",
                        ko: "택시 안내",
                        de: "Taxi-Guide"
                    ))
            }
        }
        .task {
            if service.driving == nil && !seenGuide { sheet = .guide }
            else { openInitialDestination() }
            do {
                if let recentStore { recent = try recentStore.load() }
            } catch {
                recentNotice = language.pick(
                    en: "Recent places are unavailable.",
                    zh: "最近地点暂不可用。",
                    fr: "Les lieux récents sont indisponibles.",
                    ja: "最近の場所を利用できません。",
                    ru: "Недавние места недоступны.",
                    es: "Los lugares recientes no están disponibles.",
                    ko: "최근 장소를 불러올 수 없습니다.",
                    de: "Letzte Orte sind nicht verfügbar."
                )
            }
            if case .initial = pickup.phase { useCurrentLocation() }
        }
        .task(id: read?.id) {
            guard let read, pickup.pending?.id == read.id, !Task.isCancelled else { return }
            guard read.isCurrent() else { retireLocation(); return }
            let result: Result<LioTaxiPlace, any Error>
            do { result = .success(try await service.currentPickup()) }
            catch { result = .failure(error) }
            guard !Task.isCancelled else { return }
            if case .success(let located) = result,
               !LioMainlandCoordinates.isLikelyInMainlandChina(located.coordinate) {
                pickup.finish(read, result: .failure(LioTaxiFailure.outOfService), candidates: tripPlaces)
                if pickup.place.map({ !LioMainlandCoordinates.isLikelyInMainlandChina($0.coordinate) }) == true {
                    pickup.clearSelection()
                }
                outsideMainlandNotice = true
            } else {
                if case .success = result {
                    outsideMainlandNotice = false
                    activePreviewCity = nil
                }
                pickup.finish(read, result: result, candidates: tripPlaces)
            }
            if pickup.needsNewDestination {
                destination = nil
                driverPlace = nil
            }
        }
        .onChange(of: pickup.expired, initial: true) {
            if pickup.expired { retireLocation() }
        }
        .onChange(of: endpoints.expired, initial: true) {
            let current = endpoints
            guard current.expired else { return }
            retireRouteRequest()
            if current.pickup == nil, pickup.place != nil { pickup.clearSelection() }
            destination = current.destination
            driverPlace = current.driver(driverPlace)
        }
        .onDisappear {
            preview.retire()
            pickup.cancelPending(candidates: tripPlaces)
            requests.retire()
        }
        .onChange(of: scenePhase) { _, phase in
            if phase == .inactive { preview.retire() }
            if phase == .background {
                if pickup.usesLocation { retireLocation() }
                else { preview.retire(); requests.retire() }
            }
        }
        .task(id: requests.current?.id) {
            guard let operation = requests.current else { return }
            await perform(operation)
        }
        .sheet(item: $sheet, onDismiss: openInitialDestination) { shown in
            switch shown {
            case .destination, .pickup:
                NavigationStack {
                    LioTaxiPlacePicker(
                        language: language, destination: shown == .destination,
                        tripPlaces: tripPlaces, recent: recent, near: endpoints.pickup?.coordinate,
                        pickupAddress: endpoints.pickup?.addressZH,
                        search: service.search,
                        locating: read != nil,
                        useCurrentLocation: {
                            guard sheet == .pickup else { return }
                            sheet = nil
                            useCurrentLocation()
                        },
                        initialQuery: shown == .destination ? initialSearch : ""
                    ) { place in
                        guard sheet == shown, sessionIsCurrent(), place.usable(in: tripPlaces) else { return }
                        if shown == .destination {
                            if pickup.destinationUsesLocation || !place.sameSelection(as: destination) {
                                retireRouteRequest()
                                pickup.chooseDestination()
                                destination = place
                            }
                            record(place.independent)
                        } else {
                            retireRouteRequest()
                            outsideMainlandNotice = false
                            activePreviewCity = nil
                            pickup.choose(place)
                        }
                        sheet = nil
                    }
                }
            case .guide:
                guide
                    .onDisappear {
                        if shown == .guide { seenGuide = true }
                    }
            }
        }
        .fullScreenCover(item: Binding(get: { endpoints.driver(driverPlace) }, set: { driverPlace = $0 })) { place in
            if let current = endpoints.driver(place) {
                LioTaxiDriverCard(language: language, place: current)
            }
        }
    }

    @ViewBuilder private func rideMap(_ driving: @escaping LioRideDirections) -> some View {
        let selected = endpoints
        if let request = preview.approved(for: selected) {
            let state = preview.state(for: selected)
            LioRideMap(language: language, scene: LioRideScene(endpoints: selected, state: state), state: state)
                .id(request.id)
                .task(id: request.id) {
                    guard !Task.isCancelled, scenePhase == .active,
                          let scene = preview.take(request, endpoints: endpoints, sessionCurrent: sessionIsCurrent())
                    else { return }
                    let path: LioRidePath?
                    do {
                        path = try await scene.load(using: driving)
                    } catch {
                        path = nil
                    }
                    guard !Task.isCancelled, sessionIsCurrent(), scenePhase == .active else { return }
                    preview.finish(request, path: path, endpoints: endpoints)
                }
            Button(language.pick(
                en: "Close preview",
                zh: "关闭预览",
                fr: "Fermer l’aperçu",
                ja: "プレビューを閉じる",
                ru: "Закрыть предпросмотр",
                es: "Cerrar vista previa",
                ko: "미리보기 닫기",
                de: "Vorschau schließen"
            )) { preview.skip() }
                .frame(minHeight: 44)
                .accessibilityIdentifier("lio.ride.close-preview")
        } else if let route = selected.route {
            if preview.skipped {
                Button(language.pick(
                    en: "Preview route",
                    zh: "预览路线",
                    fr: "Aperçu de l’itinéraire",
                    ja: "ルートをプレビュー",
                    ru: "Показать маршрут",
                    es: "Ver ruta",
                    ko: "경로 미리보기",
                    de: "Route ansehen"
                )) { preview.retire() }
                    .frame(minHeight: 44)
                    .accessibilityIdentifier("lio.ride.reopen")
            } else {
                routeChoice(route, revision: preview.revision)
            }
        }
    }

    private func routeChoice(_ route: LioTaxiRoute, revision: UUID) -> some View {
        VStack(alignment: .leading, spacing: LioTheme.Spacing.sm) {
            Text(language.pick(
                en: "To preview a driving route, the app sends pickup and destination coordinates to Apple Maps, even if you picked them manually. If you use your current location, the pickup may be precise.",
                zh: "预览驾车路线时，App 会把上车点和目的地坐标发给 Apple 地图计算路线。手动选点也会发送。若使用当前位置，上车点可能是精确位置。",
                fr: "Pour afficher un aperçu du trajet, l’app envoie les coordonnées de départ et de destination à Plans d’Apple, même si vous les avez choisies manuellement. Si vous utilisez votre position actuelle, le point de départ peut être précis.",
                ja: "車ルートをプレビューするため、手動で選んだ場合も乗車地と目的地の座標を Apple マップへ送信します。現在地を使う場合、乗車地が正確な位置になることがあります。",
                ru: "Чтобы показать маршрут поездки, приложение отправляет координаты посадки и назначения в Карты Apple, даже если они выбраны вручную. При использовании текущего местоположения точка посадки может быть точной.",
                es: "Para previsualizar la ruta en coche, la app envía a Mapas de Apple las coordenadas de recogida y destino, aunque las hayas elegido manualmente. Si usas tu ubicación actual, la recogida puede ser precisa.",
                ko: "운전 경로를 미리 보기 위해 수동으로 선택한 경우에도 출발지와 목적지 좌표를 Apple 지도로 전송합니다. 현재 위치를 사용하면 출발지가 정확한 위치일 수 있습니다.",
                de: "Für die Routenvorschau sendet die App Abhol- und Zielkoordinaten an Apple Karten, auch bei manueller Auswahl. Wenn du deinen aktuellen Standort nutzt, kann der Abholpunkt genau sein."
            ))
                .font(.subheadline)
                .fixedSize(horizontal: false, vertical: true)
                .accessibilityIdentifier("lio.ride.disclosure")
            Button(language.pick(
                en: "Preview route",
                zh: "预览路线",
                fr: "Aperçu de l’itinéraire",
                ja: "ルートをプレビュー",
                ru: "Показать маршрут",
                es: "Ver ruta",
                ko: "경로 미리보기",
                de: "Route ansehen"
            )) {
                guard scenePhase == .active, sessionIsCurrent(), revision == preview.revision,
                      route.pickup.sameSelection(as: endpoints.pickup),
                      route.destination.sameSelection(as: endpoints.destination) else { return }
                preview.begin(route)
            }
            .buttonStyle(.borderedProminent)
            .frame(minHeight: 44)
            .accessibilityIdentifier("lio.ride.preview")
            Button(language.pick(
                en: "Skip",
                zh: "跳过",
                fr: "Ignorer",
                ja: "スキップ",
                ru: "Пропустить",
                es: "Omitir",
                ko: "건너뛰기",
                de: "Überspringen"
            )) { preview.skip() }
                .frame(minHeight: 44)
                .accessibilityIdentifier("lio.ride.skip")
        }
        .padding(LioTheme.Spacing.md)
        .lioCard(RoundedRectangle(cornerRadius: LioTheme.Radius.card))
    }

    private var routeCard: some View {
        HStack(alignment: .center, spacing: LioTheme.Spacing.sm) {
            if !typeSize.isAccessibilitySize {
                VStack(spacing: 0) {
                    Circle().fill(LioTheme.jade).frame(width: 10, height: 10)
                    Rectangle().fill(LioTheme.hairline).frame(width: 2).frame(maxHeight: .infinity)
                    Circle().fill(LioTheme.vermilion).frame(width: 10, height: 10)
                }
                .padding(.vertical, 18)
                .accessibilityHidden(true)
            }
            VStack(spacing: 0) {
                HStack(spacing: LioTheme.Spacing.sm) {
                    placeRow(language.pick(
                        en: "Pickup",
                        zh: "起点",
                        fr: "Départ",
                        ja: "乗車地",
                        ru: "Откуда",
                        es: "Recogida",
                        ko: "출발지",
                        de: "Abholort"
                    ), place: endpoints.pickup, identifier: "lio.taxi.pickup",
                             placeholder: pickup.pending == nil
                             ? language.pick(
                                 en: "Choose a pickup point",
                                 zh: "选择起点",
                                 fr: "Choisir un point de départ",
                                 ja: "乗車地を選択",
                                 ru: "Выберите точку посадки",
                                 es: "Elige un punto de recogida",
                                 ko: "출발지 선택",
                                 de: "Abholort wählen"
                             )
                             : language.pick(
                                 en: "Finding your location…",
                                 zh: "正在定位…",
                                 fr: "Localisation en cours…",
                                 ja: "現在地を取得中…",
                                 ru: "Определяем местоположение…",
                                 es: "Buscando tu ubicación…",
                                 ko: "현재 위치 찾는 중…",
                                 de: "Standort wird ermittelt…"
                             )) { sheet = .pickup }
                    pickupLocationButton
                }
                Divider().overlay(LioTheme.hairline)
                HStack(spacing: LioTheme.Spacing.sm) {
                    placeRow(language.pick(
                        en: "Destination",
                        zh: "终点",
                        fr: "Destination",
                        ja: "目的地",
                        ru: "Куда",
                        es: "Destino",
                        ko: "목적지",
                        de: "Ziel"
                    ), place: endpoints.destination, identifier: "lio.taxi.destination",
                             placeholder: language.pick(
                                 en: "Choose a destination",
                                 zh: "选择终点",
                                 fr: "Choisir une destination",
                                 ja: "目的地を選択",
                                 ru: "Выберите пункт назначения",
                                 es: "Elige un destino",
                                 ko: "목적지 선택",
                                 de: "Ziel wählen"
                             )) { sheet = .destination }
                    Button(action: swapPlaces) {
                        // R1 §2 (#2777): ink, not vermilion — swapping is not the page's primary action.
                        Image(systemName: "arrow.up.arrow.down")
                            .font(.body.weight(.semibold))
                            .foregroundStyle(LioTheme.ink)
                            // The glyph stays inside its 44pt circle at the largest text sizes.
                            .dynamicTypeSize(...DynamicTypeSize.xxxLarge)
                            .frame(width: 44, height: 44)
                            .background(LioTheme.surfaceSunken, in: Circle())
                    }
                    .buttonStyle(.plain)
                    .disabled(route == nil || requestPending)
                    .accessibilityLabel(language.pick(
                        en: "Swap pickup and destination",
                        zh: "互换起点和终点",
                        fr: "Inverser départ et destination",
                        ja: "乗車地と目的地を入れ替える",
                        ru: "Поменять местами откуда и куда",
                        es: "Intercambiar recogida y destino",
                        ko: "출발지와 목적지 바꾸기",
                        de: "Abholort und Ziel tauschen"
                    ))
                    .accessibilityIdentifier("lio.taxi.swap")
                }
            }
        }
        .padding(.horizontal, LioTheme.Spacing.md)
        .padding(.vertical, LioTheme.Spacing.xs)
        .lioCard(RoundedRectangle(cornerRadius: LioTheme.Radius.card))
    }

    private var pickupLocationButton: some View {
        let locating = pickup.pending != nil
        return LioTaxiLocationButton(language: language, locating: locating, action: useCurrentLocation) {
            ZStack {
                Circle().fill(LioTheme.jade.opacity(0.10)).frame(width: 36, height: 36)
                if locating {
                    ProgressView().controlSize(.small).tint(LioTheme.jade)
                } else {
                    Image(systemName: "location.fill")
                        .font(.system(size: 17, weight: .medium))
                        .foregroundStyle(LioTheme.jade)
                }
            }
            // Keep at least 44 pt after pixel alignment in tall, multiline pickup rows.
            .frame(width: 46, height: 46)
            .contentShape(Rectangle())
        }
        .buttonStyle(.plain)
        .accessibilityLabel(language.pick(
            en: "Use current location as pickup",
            zh: "用当前位置作为起点",
            fr: "Utiliser la position actuelle comme départ",
            ja: "現在地を乗車地にする",
            ru: "Использовать текущее место для посадки",
            es: "Usar ubicación actual como recogida",
            ko: "현재 위치를 출발지로 사용",
            de: "Aktuellen Standort als Abholort nutzen"
        ))
        .accessibilityValue(locating ? language.pick(
            en: "Finding your location…",
            zh: "正在定位…",
            fr: "Localisation en cours…",
            ja: "現在地を取得中…",
            ru: "Определяем местоположение…",
            es: "Buscando tu ubicación…",
            ko: "현재 위치 찾는 중…",
            de: "Standort wird ermittelt…"
        ) : "")
        .accessibilityIdentifier("lio.taxi.pickup.locate")
    }

    private func placeRow(_ title: String, place: LioTaxiPlace?, identifier: String, placeholder: String,
                          action: @escaping () -> Void) -> some View {
        Button(action: action) {
            HStack(spacing: 12) {
                VStack(alignment: .leading, spacing: 2) {
                    Text(title).font(.footnote).foregroundStyle(LioTheme.inkSecondary)
                    if let place, place.secondaryName(in: language) != nil {
                        // R1 §3 (#2777): the Chinese name on top in `hanziStop`, the English one under it in `meta`,
                        // so the line a driver or a sign shows is the one read first.
                        Text(place.nameZH).lioTypeface(.hanziStop, text: place.nameZH).foregroundStyle(LioTheme.ink)
                        Text(place.nameEN).lioTypeface(.meta).foregroundStyle(LioTheme.inkSecondary)
                            .lineLimit(typeSize.isAccessibilitySize ? nil : 1)
                    } else {
                        Text(place?.name(in: language) ?? placeholder)
                            .font(.headline)
                            .foregroundStyle(place == nil ? LioTheme.inkSecondary : LioTheme.ink)
                    }
                    if let address = place?.address(in: language) {
                        Text(address).font(.subheadline).foregroundStyle(LioTheme.inkSecondary)
                            .lineLimit(typeSize.isAccessibilitySize ? nil : 1)
                    }
                }
                Spacer(minLength: 0)
                Image(systemName: "chevron.forward").font(.footnote).foregroundStyle(LioTheme.inkSecondary)
                    .dynamicTypeSize(...DynamicTypeSize.xxxLarge)
                    .accessibilityHidden(true)
            }
            .frame(maxWidth: .infinity, minHeight: 64, alignment: .leading)
            .padding(.vertical, 6)
            .contentShape(Rectangle())
        }
        .buttonStyle(.plain)
        .accessibilityIdentifier(identifier)
    }

    private func swapPlaces() {
        guard let pickup = endpoints.pickup, let destination = endpoints.destination else { return }
        retireRouteRequest()
        self.pickup.swap(with: destination)
        self.destination = pickup
    }

    private var estimateCard: some View {
        VStack(alignment: .leading, spacing: LioTheme.Spacing.sm) {
            Text(language.pick(
                en: "Estimated fares",
                zh: "预估车费",
                fr: "Tarifs estimés",
                ja: "概算料金",
                ru: "Примерная стоимость",
                es: "Tarifas estimadas",
                ko: "예상 요금",
                de: "Geschätzte Fahrpreise"
            )).font(.headline).accessibilityAddTraits(.isHeader)
            ForEach(fares) { fare in
                HStack {
                    VStack(alignment: .leading, spacing: 2) {
                        Text(language == .chinese ? fare.nameZH : fare.nameEN)
                        if let secondary = fare.secondaryName(in: language) {
                            Text(secondary).font(.footnote).foregroundStyle(LioTheme.inkSecondary)
                        }
                    }
                    Spacer(minLength: 8)
                    Text(fare.priceDisplay).font(.headline).monospacedDigit()
                }
                .accessibilityElement(children: .combine)
            }
            if !fares.isEmpty {
                Text(language.pick(
                    en: "Final price is set by DiDi",
                    zh: "以滴滴实际价格为准",
                    fr: "Le prix final est fixé par DiDi",
                    ja: "最終料金は DiDi で確定します",
                    ru: "Итоговую цену устанавливает DiDi",
                    es: "El precio final lo fija DiDi",
                    ko: "최종 요금은 DiDi에서 결정됩니다",
                    de: "Der Endpreis wird von DiDi festgelegt"
                ))
                    .font(.footnote)
                    .foregroundStyle(LioTheme.inkSecondary)
            }
            Button(fares.isEmpty
                   ? language.pick(
                       en: "Get an estimate",
                       zh: "查看估价",
                       fr: "Estimer le tarif",
                       ja: "料金を見積もる",
                       ru: "Узнать цену",
                       es: "Calcular tarifa",
                       ko: "요금 예상 보기",
                       de: "Preis schätzen"
                   )
                   : language.pick(
                       en: "Update the estimate",
                       zh: "重新估价",
                       fr: "Actualiser l’estimation",
                       ja: "見積もりを更新",
                       ru: "Обновить расчёт",
                       es: "Actualizar tarifa",
                       ko: "예상 요금 새로고침",
                       de: "Schätzung aktualisieren"
                   )) { start(.estimate) }
                .buttonStyle(LioSecondaryButtonStyle())
                .accessibilityIdentifier("lio.taxi.estimate")
                .disabled(route == nil || requestPending)
        }
        .frame(maxWidth: .infinity, alignment: .leading)
        .padding(LioTheme.Spacing.md)
        .lioCard(RoundedRectangle(cornerRadius: LioTheme.Radius.card))
    }

    private var missingEndpoint: String {
        if pickup.needsNewDestination {
            return language.pick(
                en: "Choose a new destination after switching pickup.",
                zh: "起点已切换，请重新选择终点。",
                fr: "Choisissez une nouvelle destination après avoir changé le départ.",
                ja: "乗車地を変更したため、目的地を選び直してください。",
                ru: "После смены точки посадки выберите новый пункт назначения.",
                es: "Elige un nuevo destino después de cambiar la recogida.",
                ko: "출발지를 변경했습니다. 목적지를 다시 선택하세요.",
                de: "Wähle nach dem Ändern des Abholorts ein neues Ziel."
            )
        }
        if endpoints.destination == nil {
            return language.pick(
                en: "Choose a destination.",
                zh: "请选择终点。",
                fr: "Choisissez une destination.",
                ja: "目的地を選んでください。",
                ru: "Выберите пункт назначения.",
                es: "Elige un destino.",
                ko: "목적지를 선택하세요.",
                de: "Wähle ein Ziel."
            )
        }
        if pickup.pending != nil {
            return language.pick(
                en: "Waiting for your location…",
                zh: "正在等待定位…",
                fr: "En attente de votre position…",
                ja: "現在地を待っています…",
                ru: "Ожидание геолокации…",
                es: "Esperando tu ubicación…",
                ko: "위치 확인 대기 중…",
                de: "Warten auf deinen Standort…"
            )
        }
        return language.pick(
            en: "Choose a pickup point to continue.",
            zh: "请选择起点。",
            fr: "Choisissez un point de départ pour continuer.",
            ja: "続けるには乗車地を選んでください。",
            ru: "Выберите точку посадки, чтобы продолжить.",
            es: "Elige un punto de recogida para continuar.",
            ko: "계속하려면 출발지를 선택하세요.",
            de: "Wähle einen Abholort, um fortzufahren."
        )
    }

    private var rideActions: some View {
        VStack(alignment: .leading, spacing: LioTheme.Spacing.xs) {
            if requestPending {
                ProgressView(language.pick(
                    en: "Getting ride details…",
                    zh: "正在获取打车信息…",
                    fr: "Chargement des détails du trajet…",
                    ja: "配車情報を取得中…",
                    ru: "Загружаем данные о поездке…",
                    es: "Obteniendo detalles del trayecto…",
                    ko: "차량 호출 정보 불러오는 중…",
                    de: "Fahrtinfos werden geladen…"
                ))
            }
            if let failure, !LioStateKind.redesignEnabled {
                HStack {
                    Text(failure.message).font(.subheadline)
                    Spacer(minLength: 8)
                    retryRide(failure)
                }
            }
            if route == nil {
                Text(missingEndpoint)
                    .font(.footnote)
                    .foregroundStyle(LioTheme.inkSecondary)
                    .accessibilityIdentifier("lio.taxi.handoff-reason")
            }
            let actions = typeSize.isAccessibilitySize
                ? AnyLayout(VStackLayout(spacing: LioTheme.Spacing.xs))
                : AnyLayout(HStackLayout(spacing: LioTheme.Spacing.xs))
            actions {
                if let destination = endpoints.destination, destination.addressZH != nil {
                    Button(language.pick(
                        en: "Show the driver",
                        zh: "给司机看",
                        fr: "Montrer au chauffeur",
                        ja: "運転手に見せる",
                        ru: "Показать водителю",
                        es: "Mostrar al conductor",
                        ko: "기사님께 보여주기",
                        de: "Fahrer zeigen"
                    )) { driverPlace = destination }
                        .buttonStyle(LioSecondaryButtonStyle(fullWidth: typeSize.isAccessibilitySize))
                        .accessibilityIdentifier("lio.taxi.driver")
                }
                Button(language.pick(
                    en: "Open in DiDi",
                    zh: "在滴滴打开",
                    fr: "Ouvrir dans DiDi",
                    ja: "DiDi で開く",
                    ru: "Открыть в DiDi",
                    es: "Abrir en DiDi",
                    ko: "DiDi에서 열기",
                    de: "In DiDi öffnen"
                )) { start(.handoff) }
                    .buttonStyle(LioPrimaryButtonStyle())
                    .accessibilityIdentifier("lio.taxi.handoff")
                    .disabled(route == nil || requestPending)
            }
        }
        .padding(.horizontal, LioTheme.Spacing.md)
        .padding(.vertical, LioTheme.Spacing.sm)
        .background(LioTheme.paper)
        .overlay(alignment: .top) {
            Rectangle().fill(LioTheme.hairline).frame(height: LioTheme.outlineWidth).accessibilityHidden(true)
        }
    }

    private func record(_ place: LioTaxiPlace) {
        guard let recentStore else { return }
        do {
            recent = try recentStore.record(place)
            recentNotice = nil
        } catch {
            recentNotice = language.pick(
                en: "Couldn’t save to recent places.",
                zh: "暂时无法保存到最近地点。",
                fr: "Impossible d’enregistrer dans les lieux récents.",
                ja: "最近の場所に保存できませんでした。",
                ru: "Не удалось сохранить в недавние места.",
                es: "No se pudo guardar en lugares recientes.",
                ko: "최근 장소에 저장하지 못했습니다.",
                de: "Konnte nicht unter letzten Orten gespeichert werden."
            )
        }
    }

    private func start(_ action: Action) {
        guard let route else { return }
        requests.start(action, route: route)
    }

    private func openInitialDestination() {
        guard opensDestinationPicker, !openedPicker else { return }
        openedPicker = true
        sheet = .destination
    }

    @ViewBuilder private var pickupStatus: some View {
        switch pickup.phase {
        case .locating:
            Text(endpoints.destination == nil
                 ? language.pick(
                     en: "You can choose a destination now.",
                     zh: "可以直接选择终点。",
                     fr: "Vous pouvez déjà choisir une destination.",
                     ja: "先に目的地を選べます。",
                     ru: "Вы можете выбрать пункт назначения прямо сейчас.",
                     es: "Ya puedes elegir un destino.",
                     ko: "지금 바로 목적지를 선택할 수 있습니다.",
                     de: "Du kannst jetzt schon ein Ziel wählen."
                 )
                 : language.pick(
                     en: "You can also choose a pickup point manually.",
                     zh: "也可以手动选择起点。",
                     fr: "Vous pouvez aussi choisir un point de départ manuellement.",
                     ja: "乗車地を手動で選ぶこともできます。",
                     ru: "Вы также можете выбрать точку посадки вручную.",
                     es: "También puedes elegir un punto de recogida manualmente.",
                     ko: "출발지를 직접 선택할 수도 있습니다.",
                     de: "Du kannst auch manuell einen Abholort wählen."
                 ))
                .accessibilityIdentifier("lio.taxi.locating")
        case .needsConsent:
            Text(language.pick(
                en: "Choose a pickup point, or use your location.",
                zh: "请选择起点，或使用你的位置。",
                fr: "Choisissez un point de départ ou utilisez votre position.",
                ja: "乗車地を選ぶか、現在地を使用してください。",
                ru: "Выберите точку посадки или используйте вашу геолокацию.",
                es: "Elige un punto de recogida o usa tu ubicación.",
                ko: "출발지를 선택하거나 현재 위치를 사용하세요.",
                de: "Wähle einen Abholort oder nutze deinen Standort."
            ))
                .foregroundStyle(LioTheme.inkSecondary)
            LioLocationConsentButton(language: language, allowed: useCurrentLocation)
        case .unavailable, .empty:
            if case .unavailable(let previous) = pickup.phase {
                Text(previous == nil ? message(LioTaxiFailure.locationDenied)
                     : language.pick(
                         en: "Location unavailable. Your selected pickup is unchanged.",
                         zh: "定位不可用，已保留手选起点。",
                         fr: "Position indisponible. Votre point de départ choisi reste inchangé.",
                         ja: "位置情報を取得できません。選択済みの乗車地を維持します。",
                         ru: "Геолокация недоступна. Выбранная точка посадки сохранена.",
                         es: "Ubicación no disponible. Se mantiene tu punto de recogida.",
                         ko: "위치 정보를 사용할 수 없습니다. 선택한 출발지를 그대로 유지합니다.",
                         de: "Standort nicht verfügbar. Dein gewählter Abholort bleibt unverändert."
                     ))
                    .foregroundStyle(LioTheme.inkSecondary)
            }
            Button(action: useCurrentLocation) {
                Label(language.pick(
                    en: "Try location again",
                    zh: "重新定位",
                    fr: "Réessayer la localisation",
                    ja: "現在地を再取得",
                    ru: "Определить снова",
                    es: "Reintentar ubicación",
                    ko: "위치 다시 확인",
                    de: "Standort erneut prüfen"
                ), systemImage: "location")
                    .frame(minHeight: 44)
            }
            .accessibilityIdentifier("lio.taxi.pickup.retry")
        case .initial, .selected:
            EmptyView()
        }
    }

    private var mainlandPreviewBanner: some View {
        VStack(alignment: .leading, spacing: LioTheme.Spacing.xs) {
            if let city = activePreviewCity {
                Text(language.pick(
                    en: "Preview mode: \(city.title(language)). Switch cities or pick any address in China.",
                    zh: "体验模式：\(city.title(language))。可切换城市或手动选择中国大陆地点。",
                    fr: "Mode aperçu : \(city.title(language)). Changez de ville ou choisissez n’importe quelle adresse en Chine.",
                    ja: "体験モード：\(city.title(language))。都市を切り替えるか、中国本土の住所を選べます。",
                    ru: "Режим просмотра: \(city.title(language)). Переключите город или выберите любой адрес в Китае.",
                    es: "Modo de prueba: \(city.title(language)). Cambia de ciudad o elige cualquier dirección en China.",
                    ko: "체험 모드: \(city.title(language)). 도시를 바꾸거나 중국 본토 주소를 선택하세요.",
                    de: "Vorschaumodus: \(city.title(language)). Wechsle die Stadt oder wähle eine Adresse in China."
                ))
                    .font(.subheadline)
                    .foregroundStyle(LioTheme.ink)
                    .fixedSize(horizontal: false, vertical: true)
                    .accessibilityIdentifier("lio.taxi.preview.active")
            } else {
                Text(language.pick(
                    en: "DiDi rides cover mainland China. Switch to Beijing or Shanghai below to try fare estimates and the driver card.",
                    zh: "滴滴打车覆盖中国大陆。点击下方一键切换北京或上海体验模式，即可查看车费预估和司机出示卡。",
                    fr: "Les trajets DiDi couvrent la Chine continentale. Passez à Pékin ou Shanghai ci-dessous pour essayer les estimations et la carte chauffeur.",
                    ja: "DiDi 配車は中国本土に対応しています。下のボタンで北京または上海の体験モードに切り替えると、概算料金や運転手カードを試せます。",
                    ru: "Поездки DiDi работают в материковом Китае. Выберите ниже Пекин или Шанхай, чтобы попробовать расчёт цены и карточку для водителя.",
                    es: "Los trayectos en DiDi cubren China continental. Cambia abajo a Pekín o Shanghái para probar las estimaciones y la tarjeta para el conductor.",
                    ko: "DiDi 호출은 중국 본토를 지원합니다. 아래에서 베이징 또는 상하이 체험 모드로 전환해 예상 요금과 기사용 카드를 체험해 보세요.",
                    de: "DiDi-Fahrten gelten für Festlandchina. Wechsle unten zu Peking oder Shanghai, um Preisschätzungen und die Fahrerkarte zu testen."
                ))
                    .font(.subheadline)
                    .foregroundStyle(LioTheme.ink)
                    .fixedSize(horizontal: false, vertical: true)
                    .accessibilityIdentifier("lio.taxi.outside-mainland")
            }
            HStack(spacing: 8) {
                ForEach(LioMainlandPreviewCity.allCases) { city in
                    Button(city.buttonTitle(language)) {
                        applyPreviewCity(city)
                    }
                    .buttonStyle(.borderedProminent)
                    .tint(LioTheme.vermilion)
                    .frame(minHeight: 44)
                    .accessibilityIdentifier("lio.taxi.preview.\(city.rawValue)")
                }
            }
        }
        .padding(LioTheme.Spacing.md)
        .frame(maxWidth: .infinity, alignment: .leading)
        .lioCard(RoundedRectangle(cornerRadius: LioTheme.Radius.card))
    }

    private func applyPreviewCity(_ city: LioMainlandPreviewCity) {
        retireRouteRequest()
        pickup.choose(city.pickupPlace)
        pickup.chooseDestination()
        destination = city.sampleDestination
        activePreviewCity = city
        outsideMainlandNotice = false
    }

    private func useCurrentLocation() {
        guard scenePhase != .background,
              pickup.begin(consent: locationConsent, isCurrent: sessionIsCurrent) else { return }
        retireRouteRequest()
    }

    private func retireLocation() {
        retireRouteRequest()
        if pickup.invalidateLocation(consent: locationConsent, candidates: tripPlaces) {
            destination = nil
            driverPlace = nil
        }
    }

    private func retireRouteRequest() {
        preview.retire()
        requests.retire()
        failure = nil
        fares = []
    }

    private func isCurrent(_ operation: LioTaxiRequestState.Operation) -> Bool {
        !Task.isCancelled && endpoints.accepts(operation, in: requests)
    }

    private func perform(_ operation: LioTaxiRequestState.Operation) async {
        guard isCurrent(operation) else { return }
        failure = nil
        do {
            switch operation.action {
            case .estimate:
                let result = try await service.estimate(operation.route)
                guard isCurrent(operation) else { return }
                fares = result
            case .handoff:
                let link = try await service.rideLink(operation.route)
                guard isCurrent(operation) else { return }
                guard UIApplication.shared.applicationState == .active else {
                    requests.retire()
                    return
                }
                let opened = try await service.openRideLink(link)
                guard isCurrent(operation) else { return }
                // DiDi isn't installed: go straight to the App Store (#1451); other ways stay in the help sheet.
                if !opened { service.openAppStore() }
            }
        } catch is CancellationError {
            if isCurrent(operation) { requests.retire() }
            return
        } catch {
            guard isCurrent(operation) else { return }
            if (error as? LioTaxiFailure) == .outOfService {
                outsideMainlandNotice = true
            }
            failure = RequestFailure(action: operation.action, message: message(error), kind: .init(failure: error))
        }
        requests.retire()
    }

    private func retryRide(_ failure: RequestFailure) -> some View {
        Button(language.pick(
            en: "Try again",
            zh: "重试",
            fr: "Réessayer",
            ja: "もう一度試す",
            ru: "Повторить",
            es: "Reintentar",
            ko: "다시 시도",
            de: "Erneut versuchen"
        )) { start(failure.action) }
            .frame(minHeight: 44)
            .disabled(route == nil || requestPending)
    }

    private func message(_ error: Error) -> String {
        if LioToolOffline.matches(error) { return LioToolOffline.message(language) }
        return switch error as? LioTaxiFailure {
        case .locationDenied:
            language.pick(
                en: "Location is unavailable. Choose a pickup point.",
                zh: "无法使用定位，请手动选择起点。",
                fr: "Position indisponible. Choisissez un point de départ.",
                ja: "位置情報を利用できません。乗車地を手動で選んでください。",
                ru: "Геолокация недоступна. Выберите точку посадки вручную.",
                es: "La ubicación no está disponible. Elige un punto de recogida.",
                ko: "위치 정보를 사용할 수 없습니다. 출발지를 직접 선택하세요.",
                de: "Standort nicht verfügbar. Wähle einen Abholort."
            )
        case .outOfService:
            language.pick(
                en: "Rides aren’t available in this area.",
                zh: "这个区域暂不提供打车服务。",
                fr: "Les trajets ne sont pas disponibles dans cette zone.",
                ja: "このエリアでは配車サービスを利用できません。",
                ru: "Поездки недоступны в этом районе.",
                es: "No hay servicio de taxi en esta zona.",
                ko: "이 지역에서는 차량 호출을 이용할 수 없습니다.",
                de: "In diesem Gebiet sind keine Fahrten verfügbar."
            )
        case .rateLimited:
            language.pick(
                en: "Too many requests. Try again in a moment.",
                zh: "请求过于频繁，请稍后重试。",
                fr: "Trop de demandes. Réessayez dans un instant.",
                ja: "リクエストが集中しています。少し待ってから再度お試しください。",
                ru: "Слишком много обращений. Повторите чуть позже.",
                es: "Demasiadas peticiones. Inténtalo de nuevo en un momento.",
                ko: "요청이 너무 많습니다. 잠시 후 다시 시도하세요.",
                de: "Zu viele Anfragen. Bitte kurz warten und erneut versuchen."
            )
        case .quotaExceeded:
            language.pick(
                en: "You’ve reached today’s limit.",
                zh: "已达到今天的使用上限。",
                fr: "Vous avez atteint la limite du jour.",
                ja: "本日の利用上限に達しました。",
                ru: "Достигнут дневной лимит.",
                es: "Has alcanzado el límite diario.",
                ko: "오늘의 이용 한도에 도달했습니다.",
                de: "Du hast das heutige Limit erreicht."
            )
        case .coordinateUnverified:
            language.pick(
                en: "Choose a more specific pickup or destination.",
                zh: "请选择更具体的起点或终点。",
                fr: "Choisissez un point de départ ou une destination plus précis.",
                ja: "より具体的な乗車地または目的地を選んでください。",
                ru: "Выберите более точную точку посадки или назначения.",
                es: "Elige una recogida o un destino más preciso.",
                ko: "더 구체적인 출발지 또는 목적지를 선택하세요.",
                de: "Wähle einen genaueren Abholort oder ein genaueres Ziel."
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
                en: LioRideFeature.english("Ride isn’t available for this account."),
                zh: "此账号暂未开通打车。",
                fr: "Le service taxi n’est pas disponible pour ce compte.",
                ja: "このアカウントでは配車機能を利用できません。",
                ru: "Заказ такси недоступен для этого аккаунта.",
                es: "El servicio de taxi no está disponible para esta cuenta.",
                ko: "이 계정에서는 택시 기능을 이용할 수 없습니다.",
                de: "Die Taxifunktion ist für dieses Konto nicht verfügbar."
            )
        case .timedOut:
            language.pick(
                en: "DiDi took too long. Try again.",
                zh: "滴滴响应超时，请重试。",
                fr: "DiDi a mis trop de temps à répondre. Réessayez.",
                ja: "DiDi の応答がタイムアウトしました。もう一度お試しください。",
                ru: "DiDi не ответил вовремя. Попробуйте ещё раз.",
                es: "DiDi tardó demasiado. Inténtalo de nuevo.",
                ko: "DiDi 응답 시간이 초과되었습니다. 다시 시도하세요.",
                de: "DiDi hat zu lange geantwortet. Bitte erneut versuchen."
            )
        case .queryTooLong:
            language.pick(
                en: "Use a shorter name.",
                zh: "请输入更短的地点名称。",
                fr: "Utilisez un nom plus court.",
                ja: "もう少し短い名称を入力してください。",
                ru: "Введите более короткое название.",
                es: "Usa un nombre más corto.",
                ko: "더 짧은 이름을 입력하세요.",
                de: "Verwende einen kürzeren Namen."
            )
        case .unavailable, nil:
            language.pick(
                en: LioRideFeature.english("Ride details aren’t available right now. Try again."),
                zh: "暂时无法获取打车信息，请重试。",
                fr: "Les détails du trajet sont indisponibles pour le moment. Réessayez.",
                ja: "現在配車情報を取得できません。もう一度お試しください。",
                ru: "Данные о поездке сейчас недоступны. Попробуйте ещё раз.",
                es: "Los detalles del trayecto no están disponibles ahora. Inténtalo de nuevo.",
                ko: "지금은 차량 정보를 불러올 수 없습니다. 다시 시도해 주세요.",
                de: "Fahrtinfos sind gerade nicht verfügbar. Bitte erneut versuchen."
            )
        }
    }

    private var guide: some View {
        NavigationStack {
            ScrollView {
                VStack(alignment: .leading, spacing: LioTheme.Spacing.sm) {
                    LioStepCard(step: 1, symbol: "globe",
                                text: language.pick(
                                    en: "In DiDi settings, switch the app language to English.",
                                    zh: "在滴滴设置中把语言切换到英文。",
                                    fr: "Dans les réglages de DiDi, passez la langue de l’app en anglais.",
                                    ja: "DiDi の設定でアプリ言語を英語に切り替えます。",
                                    ru: "В настройках DiDi переключите язык приложения на английский.",
                                    es: "En los ajustes de DiDi, cambia el idioma de la app a inglés.",
                                    ko: "DiDi 설정에서 앱 언어를 영어로 전환하세요.",
                                    de: "Stelle in den DiDi-Einstellungen die App-Sprache auf Englisch um."
                                ))
                    LioStepCard(step: 2, symbol: "creditcard",
                                text: language.pick(
                                    en: "In DiDi payment settings, add your international card and check that it is accepted.",
                                    zh: "在滴滴的支付设置中添加境外银行卡，并确认是否可用。",
                                    fr: "Dans les paramètres de paiement DiDi, ajoutez votre carte internationale et vérifiez qu’elle est acceptée.",
                                    ja: "DiDi の支払い設定で国際カードを追加し、利用可能か確認してください。",
                                    ru: "В настройках оплаты DiDi добавьте международную карту и убедитесь, что она принимается.",
                                    es: "En los ajustes de pago de DiDi, añade tu tarjeta internacional y comprueba que se acepta.",
                                    ko: "DiDi 결제 설정에서 해외 카드를 추가하고 결제 가능한지 확인하세요.",
                                    de: "Füge in den DiDi-Zahlungseinstellungen deine internationale Karte hinzu und prüfe, ob sie akzeptiert wird."
                                ))
                    LioStepCard(step: 3, symbol: "app.badge",
                                text: language.pick(
                                    en: "In Alipay, search for the DiDi mini program and choose your ride there.",
                                    zh: "在支付宝搜索滴滴小程序，可在小程序里打车。",
                                    fr: "Dans Alipay, recherchez la mini-app DiDi et commandez votre course depuis celle-ci.",
                                    ja: "Alipay で DiDi ミニプログラムを検索し、そこから配車することもできます。",
                                    ru: "В Alipay найдите мини-приложение DiDi и выберите поездку там.",
                                    es: "En Alipay, busca el miniprograma de DiDi y pide tu coche desde allí.",
                                    ko: "알리페이(Alipay)에서 DiDi 미니프로그램을 검색해 차량을 호출할 수 있습니다.",
                                    de: "Suche in Alipay nach dem DiDi-Miniprogramm und buche deine Fahrt dort."
                                ))
                }
                .padding(LioTheme.Spacing.md)
            }
            .background(LioTheme.paper)
            .navigationTitle(language.pick(
                en: LioRideFeature.english("Ride guide"),
                zh: "打车指南",
                fr: "Guide taxi",
                ja: "配車ガイド",
                ru: "Гид по такси",
                es: "Guía de taxi",
                ko: "택시 안내",
                de: "Taxi-Guide"
            ))
            .navigationBarTitleDisplayMode(.inline)
            .toolbar {
                ToolbarItem(placement: .topBarTrailing) {
                    Button(language.pick(
                        en: "Done",
                        zh: "完成",
                        fr: "OK",
                        ja: "完了",
                        ru: "Готово",
                        es: "Listo",
                        ko: "완료",
                        de: "Fertig"
                    )) { sheet = nil }
                }
            }
        }
    }
}

/// Both shortcuts request consent before changing a manual pickup.
private struct LioTaxiLocationButton<Content: View>: View {
    let language: LioLanguage
    let locating: Bool
    let action: () -> Void
    @ViewBuilder let label: () -> Content
    @Environment(\.lioLocationConsent) private var locationConsent
    @Environment(\.lioConsentSessionIsCurrent) private var sessionIsCurrent
    @State private var asksForLocation = false

    var body: some View {
        Button {
            guard !locating, sessionIsCurrent() else { return }
            if locationConsent?.allowed == false { asksForLocation = true }
            else { action() }
        } label: {
            label()
        }
        .disabled(locating || !sessionIsCurrent())
        .sheet(isPresented: $asksForLocation) {
            if let locationConsent {
                LioLocationConsentSheet(language: language, allow: {
                    asksForLocation = false
                    if sessionIsCurrent(), locationConsent.allow() { action() }
                }, decline: { asksForLocation = false })
            }
        }
    }
}

private struct LioTaxiPlacePicker: View {
    let language: LioLanguage
    let destination: Bool
    let tripPlaces: [LioTaxiPlace]
    let recent: [LioTaxiPlace]
    let near: LioTaxiPlace.Coordinate?
    var pickupAddress: String? = nil
    let search: @MainActor (LioTaxiSearchQuery) async throws -> [LioTaxiPlace]
    let locating: Bool
    let useCurrentLocation: () -> Void
    var initialQuery = ""
    let select: (LioTaxiPlace) -> Void
    @Environment(\.dismiss) private var dismiss
    @State private var city: LioTaxiCity?
    @State private var lookup = LioTaxiPickerSearch()
    @State private var filled = false

    private var detectedUnsupportedCity: String? {
        guard city == nil, let key = LioNearbyCityParser.confirmedCityKey(city: nil, address: pickupAddress),
              LioTaxiCity(rawValue: key) == nil else { return nil }
        return LioTripsCityResolver.displayName(for: key, fallback: key, language: language)
    }

    private var searchPlaceholder: String {
        if let city {
            return language.pick(
                en: "Place name, e.g. \(city.exampleZH)",
                zh: "地点名，例如\(city.exampleZH)",
                fr: "Nom du lieu, ex. \(city.exampleZH)",
                ja: "場所名（例：\(city.exampleZH)）",
                ru: "Название места, напр. \(city.exampleZH)",
                es: "Nombre del lugar, p. ej. \(city.exampleZH)",
                ko: "장소명 (예: \(city.exampleZH))",
                de: "Ortsname, z. B. \(city.exampleZH)"
            )
        }
        return LioTaxiCityConfirmation.confirmCityPrompt(language)
    }

    var body: some View {
        let request = lookup.pending
        List {
            if !destination {
                Section {
                    LioTaxiLocationButton(language: language, locating: locating, action: useCurrentLocation) {
                        Label(language.pick(
                            en: "Current location",
                            zh: "当前位置",
                            fr: "Position actuelle",
                            ja: "現在地",
                            ru: "Текущее место",
                            es: "Ubicación actual",
                            ko: "현재 위치",
                            de: "Aktueller Standort"
                        ), systemImage: "location.fill")
                            .font(.headline)
                            .frame(minHeight: 44)
                    }
                    .accessibilityIdentifier("lio.taxi.pickup.current")
                }
            }
            Section {
                Picker(language.pick(
                    en: "City",
                    zh: "城市",
                    fr: "Ville",
                    ja: "都市",
                    ru: "Город",
                    es: "Ciudad",
                    ko: "도시",
                    de: "Stadt"
                ), selection: Binding(
                    get: { city },
                    set: { chosen in
                        city = chosen
                        lookup.clear()
                    }
                )) {
                    Text(LioTaxiCityConfirmation.chooseCityLabel(language)).tag(LioTaxiCity?.none)
                    ForEach(LioTaxiCity.allCases) { option in
                        Text(option.name(in: language)).tag(LioTaxiCity?.some(option))
                    }
                }
                .accessibilityIdentifier("lio.taxi.search-city")
                if let unsupported = detectedUnsupportedCity {
                    Text(LioTaxiCityConfirmation.unsupportedDetectedCityNotice(detectedCity: unsupported, language))
                        .font(.footnote)
                        .foregroundStyle(LioTheme.inkSecondary)
                        .fixedSize(horizontal: false, vertical: true)
                        .accessibilityIdentifier("lio.taxi.unsupported-city-notice")
                } else if city == nil {
                    Text(LioTaxiCityConfirmation.confirmCityPrompt(language))
                        .font(.footnote)
                        .foregroundStyle(LioTheme.inkSecondary)
                        .fixedSize(horizontal: false, vertical: true)
                        .accessibilityIdentifier("lio.taxi.confirm-city-notice")
                }
                TextField(searchPlaceholder,
                          text: Binding(get: { lookup.text }, set: { editQuery($0) }))
                    .submitLabel(.search)
                    .onSubmit(submit)
                    .accessibilityIdentifier("lio.taxi.search-field")
                Button(language.pick(
                    en: "Search",
                    zh: "搜索",
                    fr: "Rechercher",
                    ja: "検索",
                    ru: "Найти",
                    es: "Buscar",
                    ko: "검색",
                    de: "Suchen"
                ), action: submit)
                    .disabled(city == nil || lookup.text.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty || request != nil)
                // #1789: a place shared from a map or social app; LioSharedPlace reads it before searching.
                if LioSharedPlace.enabledInBuild {
                    HStack {
                        Text(language.pick(
                            en: "Shared a place from a map app? Paste it here.",
                            zh: "从地图 App 分享了地点？粘贴到这里。",
                            fr: "Un lieu partagé depuis une app de cartes ? Collez-le ici.",
                            ja: "地図アプリから共有した場所がありますか？ここに貼り付けてください。",
                            ru: "Поделились местом из карт? Вставьте его сюда.",
                            es: "¿Compartiste un lugar desde una app de mapas? Pégalo aquí.",
                            ko: "지도 앱에서 공유한 장소가 있나요? 여기에 붙여넣으세요.",
                            de: "Einen Ort aus einer Karten-App geteilt? Hier einfügen."
                        ))
                            .font(.subheadline).foregroundStyle(LioTheme.inkSecondary)
                        Spacer()
                        PasteButton(payloadType: String.self) { strings in
                            Task { @MainActor in
                                guard let shared = strings.first, lookup.pending == nil else { return }
                                editQuery(shared)
                                submit()
                            }
                        }
                        .labelStyle(.iconOnly)
                        .accessibilityIdentifier("lio.taxi.paste-share")
                    }
                }
                if request != nil {
                    ProgressView(language.pick(
                        en: "Searching…",
                        zh: "正在搜索…",
                        fr: "Recherche…",
                        ja: "検索中…",
                        ru: "Поиск…",
                        es: "Buscando…",
                        ko: "검색 중…",
                        de: "Suche läuft…"
                    ))
                }
                if let searchNotice = lookup.notice {
                    if LioStateKind.redesignEnabled {
                        LioStateView(kind: searchNotice.kind, title: searchNotice.text, identifier: "lio.taxi.search-notice")
                    } else {
                        Label(searchNotice.text, systemImage: "magnifyingglass")
                            .foregroundStyle(LioTheme.inkSecondary)
                            .accessibilityIdentifier("lio.taxi.search-notice")
                    }
                }
                rows(lookup.matches, identifier: "lio.taxi.search-row", searchID: lookup.resultID)
            } header: {
                Text(language.pick(
                    en: "Search for a place",
                    zh: "搜索地点",
                    fr: "Rechercher un lieu",
                    ja: "場所を検索",
                    ru: "Найти место",
                    es: "Buscar un lugar",
                    ko: "장소 검색",
                    de: "Ort suchen"
                ))
            }
            Section(language.pick(
                en: "My trip",
                zh: "我的行程",
                fr: "Mon voyage",
                ja: "マイ旅行",
                ru: "Моя поездка",
                es: "Mi viaje",
                ko: "내 여행",
                de: "Meine Reise"
            )) {
                if tripPlaces.isEmpty {
                    Text(language.pick(
                        en: "No places from your trip.",
                        zh: "当前行程暂无可选地点。",
                        fr: "Aucun lieu dans votre voyage.",
                        ja: "旅行に含まれる場所がありません。",
                        ru: "В вашей поездке пока нет мест.",
                        es: "No hay lugares en tu viaje.",
                        ko: "현재 여행에 등록된 장소가 없습니다.",
                        de: "Keine Orte aus deiner Reise."
                    ))
                }
                rows(tripPlaces, identifier: "lio.taxi.trip-row")
            }
            if destination {
                Section(language.pick(
                    en: "Recent",
                    zh: "最近",
                    fr: "Récents",
                    ja: "最近",
                    ru: "Недавние",
                    es: "Recientes",
                    ko: "최근",
                    de: "Zuletzt"
                )) {
                    if recent.isEmpty {
                        Text(language.pick(
                            en: "No recent destinations.",
                            zh: "暂无最近终点。",
                            fr: "Aucune destination récente.",
                            ja: "最近の目的地はありません。",
                            ru: "Нет недавних пунктов назначения.",
                            es: "No hay destinos recientes.",
                            ko: "최근 목적지가 없습니다.",
                            de: "Keine letzten Ziele."
                        ))
                    }
                    rows(recent, identifier: "lio.taxi.recent-row")
                }
            }
        }
        .lioPage()
        .onAppear {
            guard !filled else { return }
            filled = true
            if city == nil, let confirmed = LioTaxiCityConfirmation.confirmedFromAddress(pickupAddress) {
                city = confirmed
            }
            if lookup.text.isEmpty { editQuery(initialQuery) }
        }
        .navigationTitle(destination
                         ? language.pick(
                             en: "Choose a destination",
                             zh: "选择终点",
                             fr: "Choisir une destination",
                             ja: "目的地を選択",
                             ru: "Выберите пункт назначения",
                             es: "Elige un destino",
                             ko: "목적지 선택",
                             de: "Ziel wählen"
                         )
                         : language.pick(
                             en: "Choose a pickup point",
                             zh: "选择起点",
                             fr: "Choisir un point de départ",
                             ja: "乗車地を選択",
                             ru: "Выберите точку посадки",
                             es: "Elige un punto de recogida",
                             ko: "출발지 선택",
                             de: "Abholort wählen"
                         ))
        .navigationBarTitleDisplayMode(.inline)
        .toolbar {
            ToolbarItem(placement: .topBarTrailing) {
                Button(language.pick(
                    en: "Cancel",
                    zh: "取消",
                    fr: "Annuler",
                    ja: "キャンセル",
                    ru: "Отмена",
                    es: "Cancelar",
                    ko: "취소",
                    de: "Abbrechen"
                )) { dismiss() }
            }
        }
        .task(id: request?.id) {
            guard let request, lookup.pending?.id == request.id, !Task.isCancelled else { return }
            let result: Result<[LioTaxiPlace], any Error>
            do { result = .success(try await search(request.query)) }
            catch { result = .failure(error) }
            guard !Task.isCancelled else { return }
            lookup.finish(request, result: result, language: language)
        }
    }

    private func editQuery(_ text: String) {
        lookup.text = text
    }

    private func submit() {
        guard lookup.pending == nil else { return }
        var target = city, place: LioTaxiPlace.Coordinate?
        switch LioSharedPlace.enabledInBuild ? LioSharedPlace.read(lookup.text) : nil {
        case .place(let shared)?:
            editQuery(shared.name)
            if let named = shared.city { target = named; city = named }
            place = shared.coordinate
        case .unreadable(let source)?:
            lookup.unreadable(LioSharedPlace.unreadableNotice(source, language: language))
            return
        case nil:
            break
        }
        guard let confirmedCity = LioTaxiCityConfirmation.resolvedCity(explicitSelection: city, sharedCity: target) else {
            lookup.unreadable(LioTaxiCityConfirmation.confirmCityPrompt(language))
            return
        }
        let bias = LioSharedPlace.searchBias(shared: place, pickup: near, city: confirmedCity)
        if lookup.submit(city: confirmedCity, near: bias, english: language != .chinese) { city = confirmedCity }
    }

    private func rows(_ places: [LioTaxiPlace], identifier: String, searchID: UUID? = nil) -> some View {
        ForEach(places) { place in
            Button {
                if let searchID, lookup.resultID != searchID { return }
                select(place)
            } label: {
                VStack(alignment: .leading, spacing: 4) {
                    Text(place.name(in: language)).foregroundStyle(LioTheme.ink)
                    if let secondary = place.secondaryName(in: language) {
                        Text(secondary).font(.subheadline).foregroundStyle(LioTheme.inkSecondary)
                    }
                    if let address = place.address(in: language) {
                        Text(address).font(.subheadline).foregroundStyle(LioTheme.inkSecondary)
                    }
                }
                .frame(minHeight: 44)
            }
            .accessibilityIdentifier(identifier)
        }
    }
}

/// Full-screen Chinese name and address for a driver; also used by hotel search (#1510).
struct LioTaxiDriverCard: View {
    let language: LioLanguage
    let place: LioTaxiPlace

    var body: some View {
        LioDriverSign(language: language, nameZH: place.nameZH, nameEN: place.nameEN, addressZH: place.addressZH,
                      identifierPrefix: "lio.taxi.driver-card")
    }
}
#endif

/// Editing or changing city retires both the request and its visible output.
/// Identical queries submitted again must not accept a previous reply.
struct LioTaxiPickerSearch {
    struct Request {
        let id = UUID()
        let query: LioTaxiSearchQuery
    }

    var text = "" {
        didSet { if text != oldValue { clear() } }
    }
    private(set) var pending: Request?
    private(set) var matches: [LioTaxiPlace] = []
    private(set) var resultID: UUID?
    private(set) var notice: (kind: LioStateKind, text: String)?

    mutating func clear() {
        pending = nil
        matches = []
        resultID = nil
        notice = nil
    }

    mutating func unreadable(_ message: String) {
        clear()
        notice = (.empty, message)
    }

    @discardableResult
    mutating func submit(city: LioTaxiCity, near: LioTaxiPlace.Coordinate?, english: Bool) -> Bool {
        let query = LioTaxiSearchQuery(text: text, city: city, near: near, english: english)
        guard pending == nil, !query.text.isEmpty else { return false }
        clear()
        pending = Request(query: query)
        return true
    }

    mutating func finish(_ request: Request, result: Result<[LioTaxiPlace], any Error>, language: LioLanguage) {
        guard pending?.id == request.id else { return }
        pending = nil
        switch result {
        case .success(let places) where places.isEmpty:
            notice = (.empty, LioTaxiSearchNotice.noMatches(for: request.query, language: language))
        case .success(let places):
            matches = places
            resultID = request.id
        case .failure(is CancellationError):
            break
        case .failure(let error):
            notice = (.init(failure: error), LioTaxiSearchNotice.failure(error, language: language))
        }
    }
}
