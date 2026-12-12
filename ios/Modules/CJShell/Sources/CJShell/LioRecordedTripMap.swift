#if os(iOS)
import CJTripClient
import CJLioUser
import SwiftUI

/// User-facing controls over the existing read-only MapKit canvas.
public struct LioRecordedTripMap: View {
    private let places: Result<[TripPlaceProjection], any Error>
    private let language: ShellLanguage
    @State private var expanded = false
    @State private var unavailable = false

    public init(document: StructuredTripDocument, language: ShellLanguage) {
        places = Result { try TripPlaceProjection.read(from: document) }
        self.language = language
    }

    public var body: some View {
        switch places {
        case .failure:
            Text(language.text("Couldn’t load the map data.", "行程地图资料加载失败。"))
                .accessibilityIdentifier("lio.trip.recorded-map.unavailable")
        case .success(let places):
            let unplaced = places.filter { $0.markerCoordinate == nil }
            VStack(alignment: .leading, spacing: 8) {
                if places.count > unplaced.count {
                    Button(expanded ? language.text("Hide map", "收起地图") : language.text("Show map", "在地图上看")) {
                        expanded.toggle()
                        unavailable = false
                    }
                    .frame(minHeight: 44)
                    .accessibilityIdentifier("lio.trip.recorded-map")
                    Text(language.text("Viewing the map sends its area to Apple.", "查看地图时，Apple 会收到地图显示区域。"))
                        .font(.footnote)
                    if expanded && !unavailable {
                        RecordedPlaceMap(places: places, language: language, failed: { unavailable = true }, showsSourceDetails: false)
                            .frame(height: 320)
                        Link(language.text("Apple Maps legal information", "Apple 地图法律信息"),
                             destination: URL(string: "https://www.apple.com/legal/internet-services/maps/")!)
                            .frame(minHeight: 44)
                            .lioExternalLink()
                    }
                }
                if unavailable {
                    Text(language.text("The map couldn’t load. You can still view the places below.",
                                       "地图加载失败，仍可查看下方地点。"))
                        .accessibilityIdentifier("lio.trip.recorded-map.unavailable")
                } else if !unplaced.isEmpty {
                    Text(language.text("Places without coordinates", "暂无坐标的地点"))
                        .accessibilityAddTraits(.isHeader)
                }
                ForEach(unavailable ? places : unplaced) { place in
                    VStack(alignment: .leading, spacing: 2) {
                        Text(place.nameZH)
                        if let address = place.addressZH.value {
                            Text(address).font(.subheadline)
                        }
                    }
                    .accessibilityElement(children: .combine)
                }
            }
            .onChange(of: places.map(\.snapshotSHA256)) {
                expanded = false
                unavailable = false
            }
        }
    }
}
#endif
