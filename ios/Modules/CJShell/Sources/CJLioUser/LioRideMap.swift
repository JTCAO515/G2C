#if os(iOS)
import MapKit
import SwiftUI

private extension LioTripMapCoordinate {
    var location: CLLocationCoordinate2D { .init(latitude: latitude, longitude: longitude) }
}

struct LioRideMap: View {
    let language: LioLanguage
    let scene: LioRideScene
    let state: LioRidePreview.State

    var body: some View {
        VStack(alignment: .leading, spacing: LioTheme.Spacing.sm) {
            Label(state.summary(language), systemImage: "car.fill")
                .font(.subheadline.weight(.semibold)).monospacedDigit()
                .padding(.horizontal, LioTheme.Spacing.md)
                .padding(.top, LioTheme.Spacing.sm)
                .accessibilityIdentifier("lio.taxi.route.summary")
            Map(position: .constant(camera), interactionModes: []) {
                if !scene.line.isEmpty {
                    MapPolyline(coordinates: scene.line.map(\.location))
                        .stroke(LioTheme.surface, style: StrokeStyle(lineWidth: 7, lineCap: .round))
                    MapPolyline(coordinates: scene.line.map(\.location))
                        .stroke(LioTheme.vermilion, style: StrokeStyle(lineWidth: 4, lineCap: .round))
                }
                if let point = scene.pickup {
                    Marker(language.text("Pickup", "起点"), coordinate: point.location).tint(LioTheme.jade)
                }
                if let point = scene.destination {
                    Marker(language.text("Destination", "终点"), coordinate: point.location).tint(LioTheme.vermilion)
                }
            }
            .mapStyle(.standard(elevation: .flat, pointsOfInterest: .excludingAll))
            .frame(height: 184)
            .accessibilityIdentifier("lio.taxi.route.map")
        }
        .clipShape(RoundedRectangle(cornerRadius: LioTheme.Radius.card))
        .lioCard(RoundedRectangle(cornerRadius: LioTheme.Radius.card))
    }

    private var camera: MapCameraPosition {
        let fit = scene.region
        return .region(MKCoordinateRegion(
            center: .init(latitude: scene.centerLatitude, longitude: scene.centerLongitude),
            span: .init(latitudeDelta: fit.latitudeSpan, longitudeDelta: fit.longitudeSpan)))
    }
}

/// Driving route from Apple Maps. Only built when the Ride switch is on; the synthetic test provider never calls it.
@MainActor
enum LioRideMapKit {
    static func provider(_ relay: LioTaxiRelayClient) -> LioRideDirections {
        { from, to in
            try relay.requireCurrentSession()
            let path = try await driving(from: from, to: to)
            try relay.requireCurrentSession()
            return path
        }
    }

    private static func driving(from: LioTripMapCoordinate, to: LioTripMapCoordinate) async throws -> LioRidePath {
        let request = MKDirections.Request()
        request.source = MKMapItem(placemark: MKPlacemark(coordinate: from.location))
        request.destination = MKMapItem(placemark: MKPlacemark(coordinate: to.location))
        request.transportType = .automobile
        let directions = MKDirections(request: request)
        try Task.checkCancellation()
        let response = try await directions.calculate()
        try Task.checkCancellation()
        guard let route = response.routes.first, route.transportType == .automobile else {
            throw LioTaxiFailure.unavailable
        }
        let polyline = route.polyline
        guard polyline.pointCount > 0 else { throw LioTaxiFailure.unavailable }
        var coordinates = [CLLocationCoordinate2D](repeating: .init(), count: polyline.pointCount)
        polyline.getCoordinates(&coordinates, range: NSRange(location: 0, length: coordinates.count))
        let points = try coordinates.map { c in
            guard let point = LioTripMapCoordinate(latitude: c.latitude, longitude: c.longitude)
            else { throw LioTaxiFailure.coordinateUnverified }
            return point
        }
        guard let path = LioRidePath(points: points, seconds: route.expectedTravelTime, metres: route.distance)
        else { throw LioTaxiFailure.unavailable }
        return path
    }
}
#endif
