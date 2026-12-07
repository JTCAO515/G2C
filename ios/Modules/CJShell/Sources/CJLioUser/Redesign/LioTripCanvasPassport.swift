import Foundation

struct LioTripCanvasStamp: Hashable {
    let city: String
    let placeKey: String

    init(city: String, placeKey: String) {
        self.city = city
        self.placeKey = placeKey
    }

    init?(point: LioTripCanvas.Point, in canvas: LioTripCanvas, dayID: String, templateCity: String?) {
        let segment = canvas.segments.first { $0.days.contains { $0.id == dayID } }
        let segmentCity = segment?.name.flatMap { name in
            LioMetroCity.allCases.first { $0.nameZH == name || $0.nameEN == name }?.id
        }
        let linkedPlace = point.placeID.flatMap { LioPlaceRepository.bundled.place(id: $0) }
        if let linkedPlace {
            let knownNames = [linkedPlace.nameZH, linkedPlace.nameEN] + linkedPlace.aliasesZH + linkedPlace.aliasesEN
            guard Self.namesMatch(point, knownNames: knownNames) else { return nil }
        }
        let explicitCity = linkedPlace?.city ?? segmentCity
        guard let city = explicitCity ?? templateCity,
              let placeKey = LioPassportPlaces.placeKey(city: city, nameZH: linkedPlace?.nameZH ?? point.nameZH,
                                                       nameEN: linkedPlace?.nameEN ?? point.nameEN,
                                                       placeID: point.placeID) else { return nil }
        if explicitCity == nil {
            // A canvas may collapse several cities into one unnamed segment. A template can only
            // supply the city of a stock stop that the passport lists for that city.
            guard canvas.source == .template, canvas.segments.count == 1,
                  let catalogCity = LioPassportPlaces.cities.first(where: { $0.id == city }),
                  let stop = catalogCity.stops.first(where: { $0.id == placeKey }),
                  Self.namesMatch(point, knownNames: [stop.nameZH, stop.nameEN]) else { return nil }
        }
        self.init(city: city, placeKey: placeKey)
    }

    private static func namesMatch(_ point: LioTripCanvas.Point, knownNames: [String]) -> Bool {
        let names = [point.nameZH, point.nameEN].map {
            $0.trimmingCharacters(in: .whitespacesAndNewlines).lowercased()
        }.filter { !$0.isEmpty }
        let known = Set(knownNames.map { $0.lowercased() })
        return !names.isEmpty && names.allSatisfy(known.contains)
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

    /// True once the store holds the stamp.
    @discardableResult
    mutating func mark(_ stamp: LioTripCanvasStamp, in store: LioPassportStamps) -> Bool {
        do {
            try store.markArrived(placeKey: stamp.placeKey, city: stamp.city)
            arrivals.insert(stamp)
            hasProblem = false
            return true
        } catch {
            hasProblem = true
            return false
        }
    }

    /// #2339: the arrival card for a stamp the store already holds; nil when it cannot be read back.
    func card(for stamp: LioTripCanvasStamp, nameZH: String, nameEN: String,
              in store: LioPassportStamps) -> LioArrivalStampCardData? {
        guard arrivals.contains(stamp), let stamps = try? store.load() else { return nil }
        return LioArrivalStampCardData(stamp: stamp, nameZH: nameZH, nameEN: nameEN, stamps: stamps)
    }
}
