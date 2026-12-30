import CJMessageHTTP
import CJTripClient

/// The snapshot pins speak the source name. Apply the same public text policy before
/// either the pins or the list gets a place, and omit only the address if it fails.
struct LioRecordedMapContent {
    struct Row: Identifiable {
        let id: String
        let name: String
        let address: String?
        let hasMarker: Bool
    }

    let markers: [TripPlaceProjection]
    private let rows: [Row]

    init(_ places: [TripPlaceProjection]) {
        let visible = places.filter { LioPublicDisplay.permitsText($0.nameZH) }
        markers = visible.filter { $0.markerCoordinate != nil }
        rows = visible.map { place in
            Row(id: place.id, name: place.nameZH,
                address: place.addressZH.value.flatMap { LioPublicDisplay.permitsText($0) ? $0 : nil },
                hasMarker: place.markerCoordinate != nil)
        }
    }

    func list(unavailable: Bool) -> [Row] {
        unavailable ? rows : rows.filter { !$0.hasMarker }
    }
}

#if os(iOS)
import CJLioUser
import SwiftUI

/// User-facing controls over the existing read-only MapKit canvas.
public struct LioRecordedTripMap: View {
    private let places: Result<LioRecordedMapContent, any Error>
    private let language: ShellLanguage
    @State private var expanded = false
    @State private var unavailable = false

    public init(document: StructuredTripDocument, language: ShellLanguage) {
        places = Result { LioRecordedMapContent(try TripPlaceProjection.read(from: document)) }
        self.language = language
    }

    public var body: some View {
        switch places {
        case .failure:
            Text(language.pick(
                en: "Couldn’t load the map data.",
                zh: "行程地图资料加载失败。",
                fr: "Impossible de charger les données de la carte.",
                ja: "地図データを読み込めませんでした。",
                ru: "Не удалось загрузить данные карты.",
                es: "No se pudieron cargar los datos del mapa.",
                ko: "지도 데이터를 불러올 수 없습니다.",
                de: "Kartendaten konnten nicht geladen werden."
            ))
                .accessibilityIdentifier("lio.trip.recorded-map.unavailable")
        case .success(let places):
            let list = places.list(unavailable: unavailable)
            VStack(alignment: .leading, spacing: 8) {
                if !places.markers.isEmpty {
                    Button(expanded
                        ? language.pick(
                            en: "Hide map",
                            zh: "收起地图",
                            fr: "Masquer la carte",
                            ja: "地図を閉じる",
                            ru: "Скрыть карту",
                            es: "Ocultar mapa",
                            ko: "지도 숨기기",
                            de: "Karte ausblenden"
                        )
                        : language.pick(
                            en: "Show map",
                            zh: "在地图上看",
                            fr: "Afficher la carte",
                            ja: "地図で見る",
                            ru: "Показать карту",
                            es: "Ver en el mapa",
                            ko: "지도에서 보기",
                            de: "Auf Karte zeigen"
                        )) {
                        expanded.toggle()
                        unavailable = false
                    }
                    .frame(minHeight: 44)
                    .accessibilityIdentifier("lio.trip.recorded-map")
                    Text(language.pick(
                        en: "Viewing the map sends its area to Apple.",
                        zh: "查看地图时，Apple 会收到地图显示区域。",
                        fr: "Afficher la carte envoie la zone affichée à Apple.",
                        ja: "地図を表示すると、表示エリアの情報が Apple に送信されます。",
                        ru: "При просмотре карты её видимая область отправляется в Apple.",
                        es: "Ver el mapa envía el área visible a Apple.",
                        ko: "지도를 보면 표시된 영역이 Apple로 전송됩니다.",
                        de: "Beim Anzeigen der Karte wird der sichtbare Bereich an Apple gesendet."
                    ))
                        .font(.footnote)
                    if expanded && !unavailable {
                        RecordedPlaceMap(places: places.markers, language: language, failed: { unavailable = true }, showsSourceDetails: false)
                            .frame(height: 320)
                        Link(language.pick(
                            en: "Apple Maps legal information",
                            zh: "Apple 地图法律信息",
                            fr: "Mentions légales d’Apple Plans",
                            ja: "Apple マップの法的情報",
                            ru: "Правовая информация Apple Maps",
                            es: "Información legal de Apple Maps",
                            ko: "Apple 지도 법적 고지",
                            de: "Rechtliche Hinweise zu Apple Karten"
                        ),
                             destination: URL(string: "https://www.apple.com/legal/internet-services/maps/")!)
                            .frame(minHeight: 44)
                            .lioExternalLink()
                    }
                }
                if unavailable && !list.isEmpty {
                    Text(language.pick(
                        en: "The map couldn’t load. You can still view the places below.",
                        zh: "地图加载失败，仍可查看下方地点。",
                        fr: "La carte n’a pas pu se charger. Vous pouvez tout de même consulter les lieux ci-dessous.",
                        ja: "地図を読み込めませんでしたが、下のスポット一覧は確認できます。",
                        ru: "Карту не удалось загрузить. Вы всё равно можете посмотреть места ниже.",
                        es: "No se pudo cargar el mapa. Aún puedes ver los lugares abajo.",
                        ko: "지도를 불러올 수 없지만 아래 장소를 확인할 수 있습니다.",
                        de: "Die Karte konnte nicht geladen werden. Du kannst die Orte unten trotzdem ansehen."
                    ))
                        .accessibilityIdentifier("lio.trip.recorded-map.unavailable")
                } else if !list.isEmpty {
                    Text(language.pick(
                        en: "Places without coordinates",
                        zh: "暂无坐标的地点",
                        fr: "Lieux sans coordonnées",
                        ja: "座標のないスポット",
                        ru: "Места без координат",
                        es: "Lugares sin coordenadas",
                        ko: "좌표가 없는 장소",
                        de: "Orte ohne Koordinaten"
                    ))
                        .accessibilityAddTraits(.isHeader)
                }
                ForEach(list) { place in
                    VStack(alignment: .leading, spacing: 2) {
                        Text(place.name)
                        if let address = place.address {
                            Text(address).font(.subheadline)
                        }
                    }
                    .accessibilityElement(children: .combine)
                }
            }
            .onChange(of: places.markers.map(\.snapshotSHA256)) {
                expanded = false
                unavailable = false
            }
        }
    }
}
#endif
