import Foundation

/// Display copy only. The confirmed endpoints and their original coordinate systems stay intact.
/// Port of backend/cj_api/taxi_geography.py, with the same mainland mask and MIT notice in Resources/Ride.
enum LioRideProjection {
    private struct Mainland: Decodable {
        struct Vertex: Decodable {
            let x, y: Double
            init(from decoder: Decoder) throws {
                var point = try decoder.unkeyedContainer()
                x = try point.decode(Double.self)
                y = try point.decode(Double.self)
            }
        }
        let coordinates: [[[Vertex]]]

        func contains(_ x: Double, _ y: Double) -> Bool {
            func inside(_ ring: [Vertex]) -> Bool {
                var hit = false
                for (a, b) in zip(ring, ring.dropFirst()) where (a.y > y) != (b.y > y) {
                    if x < a.x + (b.x - a.x) * (y - a.y) / (b.y - a.y) { hit.toggle() }
                }
                return hit
            }
            return coordinates.contains { polygon in
                guard let outer = polygon.first else { return false }
                return inside(outer) && !polygon.dropFirst().contains(where: inside)
            }
        }
    }

    private static let mainland = Result {
        guard let url = Bundle.module.url(forResource: "mainland-wgs84", withExtension: "json", subdirectory: "Ride")
        else { throw LioTaxiFailure.coordinateUnverified }
        return try JSONDecoder().decode(Mainland.self, from: Data(contentsOf: url))
    }

    static func point(_ input: LioTaxiPlace.Coordinate) -> LioTripMapCoordinate? {
        let lat = input.latitude, lng = input.longitude
        if input.referenceSystem == .gcj02 {
            return LioTripMapCoordinate(latitude: lat, longitude: lng)
        }
        guard (72...136).contains(lng), (17...55).contains(lat),
              case .success(let region) = mainland, region.contains(lng, lat) else { return nil }
        let x = lng - 105, y = lat - 35
        let shared = 2.0 / 3 * (20 * sin(6 * x * .pi) + 20 * sin(2 * x * .pi))
        var dy = -100 + 2 * x + 3 * y + 0.2 * y * y + 0.1 * x * y + 0.2 * sqrt(abs(x))
        dy += shared + 2.0 / 3 * (20 * sin(y * .pi) + 40 * sin(y * .pi / 3))
        dy += 2.0 / 3 * (160 * sin(y * .pi / 12) + 320 * sin(y * .pi / 30))
        var dx = 300 + x + 2 * y + 0.1 * x * x + 0.1 * x * y + 0.1 * sqrt(abs(x))
        dx += shared + 2.0 / 3 * (20 * sin(x * .pi) + 40 * sin(x * .pi / 3))
        dx += 2.0 / 3 * (150 * sin(x * .pi / 12) + 300 * sin(x * .pi / 30))
        let radians = lat * .pi / 180
        let eccentricity = 0.006693421622965943
        let ellipsoid = 1 - eccentricity * sin(radians) * sin(radians)
        let radius = 6378245 / sqrt(ellipsoid)
        return LioTripMapCoordinate(latitude: lat + dy * ellipsoid / (radius * (1 - eccentricity)) * 180 / .pi,
                                    longitude: lng + dx / (radius * cos(radians)) * 180 / .pi)
    }
}
