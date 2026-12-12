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
            Text(language.text("Couldn’t load the map data.", "行程地图资料加载失败。"))
                .accessibilityIdentifier("lio.trip.recorded-map.unavailable")
        case .success(let places):
            let list = places.list(unavailable: unavailable)
            VStack(alignment: .leading, spacing: 8) {
                if !places.markers.isEmpty {
                    Button(expanded ? language.text("Hide map", "收起地图") : language.text("Show map", "在地图上看")) {
                        expanded.toggle()
                        unavailable = false
                    }
                    .frame(minHeight: 44)
                    .accessibilityIdentifier("lio.trip.recorded-map")
                    Text(language.text("Viewing the map sends its area to Apple.", "查看地图时，Apple 会收到地图显示区域。"))
                        .font(.footnote)
                    if expanded && !unavailable {
                        RecordedPlaceMap(places: places.markers, language: language, failed: { unavailable = true }, showsSourceDetails: false)
                            .frame(height: 320)
                        Link(language.text("Apple Maps legal information", "Apple 地图法律信息"),
                             destination: URL(string: "https://www.apple.com/legal/internet-services/maps/")!)
                            .frame(minHeight: 44)
                            .lioExternalLink()
                    }
                }
                if unavailable && !list.isEmpty {
                    Text(language.text("The map couldn’t load. You can still view the places below.",
                                       "地图加载失败，仍可查看下方地点。"))
                        .accessibilityIdentifier("lio.trip.recorded-map.unavailable")
                } else if !list.isEmpty {
                    Text(language.text("Places without coordinates", "暂无坐标的地点"))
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
