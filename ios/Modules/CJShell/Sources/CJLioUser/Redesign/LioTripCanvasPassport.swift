#if os(iOS)
import Foundation

struct LioTripCanvasStamp: Hashable {
    let city: String
    let placeKey: String

    init(city: String, placeKey: String) {
        self.city = city
        self.placeKey = placeKey
    }

    init?(point: LioTripCanvas.Point, city: String?) {
        let placeCity = point.placeID.flatMap { LioPlaceRepository.bundled.place(id: $0)?.city }
        guard let city = placeCity ?? city,
              let placeKey = LioPassportPlaces.placeKey(city: city, nameZH: point.nameZH,
                                                       nameEN: point.nameEN, placeID: point.placeID) else { return nil }
        self.init(city: city, placeKey: placeKey)
    }
}
#endif
