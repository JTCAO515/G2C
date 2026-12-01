#if os(iOS)
import Foundation

struct LioTripCanvasStamp: Hashable {
    let city: String
    let placeKey: String

    init(city: String, placeKey: String) {
        self.city = city
        self.placeKey = placeKey
    }

    init?(point: LioTripCanvas.Point, in canvas: LioTripCanvas, dayID: String, tripCity: String?) {
        let segment = canvas.segments.first { $0.days.contains { $0.id == dayID } }
        let segmentCity = segment?.name.flatMap { name in
            LioMetroCity.allCases.first { $0.nameZH == name || $0.nameEN == name }?.id
        }
        let city = segmentCity ?? (canvas.segments.count == 1 ? tripCity : nil)
        let placeCity = point.placeID.flatMap { LioPlaceRepository.bundled.place(id: $0)?.city }
        guard let city = placeCity ?? city,
              let placeKey = LioPassportPlaces.placeKey(city: city, nameZH: point.nameZH,
                                                       nameEN: point.nameEN, placeID: point.placeID) else { return nil }
        self.init(city: city, placeKey: placeKey)
    }
}

/// One screen's readback of the shared account stamps. Only a successful store write shows a new seal.
@MainActor
struct LioTripCanvasPassport {
    private(set) var arrivals: Set<LioTripCanvasStamp> = []
    private(set) var hasProblem = false

    mutating func load(_ store: LioPassportStamps?) {
        guard let store else {
            arrivals = []
            hasProblem = false
            return
        }
        do {
            arrivals = Set(try store.load().map { LioTripCanvasStamp(city: $0.city, placeKey: $0.placeKey) })
            hasProblem = false
        } catch {
            arrivals = []
            hasProblem = true
        }
    }

    mutating func mark(_ stamp: LioTripCanvasStamp, in store: LioPassportStamps) {
        do {
            try store.markArrived(placeKey: stamp.placeKey, city: stamp.city)
            arrivals.insert(stamp)
            hasProblem = false
        } catch {
            hasProblem = true
        }
    }
}
#endif
