import Foundation
import Testing
@testable import CJLioUser

@MainActor struct LioRidePreviewTests {
    private let gps = LioTaxiPlace(nameZH: "合成定位", nameEN: "Fixture", addressZH: nil,
        coordinate: .init(latitude: 39.9028, longitude: 116.427, referenceSystem: .wgs84))
    private let station = LioTaxiPlace(nameZH: "合成车站", nameEN: "Station", addressZH: nil,
        coordinate: .init(latitude: 39.92, longitude: 116.41, referenceSystem: .gcj02))

    private func endpoints(_ pickup: LioTaxiPlace?, _ destination: LioTaxiPlace?) -> LioTaxiEndpoints {
        .init(pickup: pickup, destination: destination, candidates: [])
    }

    private func path() throws -> LioRidePath {
        let a = try #require(LioRideProjection.point(gps.coordinate))
        let b = try #require(LioTripMapCoordinate(latitude: 39.914, longitude: 116.43))
        let c = try #require(LioRideProjection.point(station.coordinate))
        return try #require(LioRidePath(points: [a, b, c], seconds: 781, metres: 3520))
    }

    @Test func manualAndLocationPreviewAreSeparateFromChoosingTheEndpoints() async throws {
        let expected = try path()
        var calls = 0
        let driving: LioRideDirections = { from, to in
            calls += 1
            #expect(from != to)
            return expected
        }
        var pickup = LioTaxiPickupState()
        pickup.begin(consent: nil, isCurrent: { true })
        pickup.finish(try #require(pickup.pending), result: .failure(LioTaxiFailure.locationDenied))
        pickup.choose(station)
        let manual = LioTaxiPlace(nameZH: "合成酒店", nameEN: "Hotel", addressZH: nil,
                                  coordinate: .init(latitude: 39.93, longitude: 116.43, referenceSystem: .gcj02))
        for pair in [endpoints(gps, station), endpoints(pickup.place, manual)] {
            var preview = LioRidePreview()
            let selected = try #require(pair.route)
            let before = calls
            #expect(preview.approved(for: pair) == nil)
            preview.skip()
            #expect(preview.skipped && preview.approved(for: pair) == nil)
            var handoff = LioTaxiRequestState()
            handoff.start(.handoff, route: selected)
            let operation = try #require(handoff.current)
            #expect(pair.accepts(operation, in: handoff))
            #expect(calls == before)
            preview.retire()
            let request = preview.begin(selected)
            let permit = preview.take(request, endpoints: pair, sessionCurrent: true)
            let scene = try #require(permit)
            #expect(scene.pickup == LioRideProjection.point(selected.pickup.coordinate))
            #expect(scene.destination == LioRideProjection.point(selected.destination.coordinate))
            let received = try await scene.load(using: driving)
            #expect(preview.take(request, endpoints: pair, sessionCurrent: true) == nil)
            #expect(calls == before + 1)
            preview.skip()
            preview.finish(request, path: received, endpoints: pair)
            #expect(preview.approved(for: pair) == nil && preview.state(for: pair) != .ready(received))
        }
    }

    @Test func changedEndpointsOrExpiredSessionCannotUseAPreviousChoice() throws {
        let original = endpoints(gps, station)
        let reversed = endpoints(station, gps)
        var preview = LioRidePreview()
        let request = preview.begin(try #require(original.route))
        #expect(preview.take(request, endpoints: reversed, sessionCurrent: true) == nil)
        #expect(preview.take(request, endpoints: original, sessionCurrent: false) == nil)
        preview.retire()
        #expect(preview.take(request, endpoints: original, sessionCurrent: true) == nil)
        #expect(preview.approved(for: original) == nil)
    }

    @Test func deniedAndPrefilledNeverCreatePickup() throws {
        var pickup = LioTaxiPickupState()
        pickup.begin(consent: nil, isCurrent: { true })
        let read = try #require(pickup.pending)
        pickup.finish(read, result: .failure(LioTaxiFailure.locationDenied))
        for destination in [nil, station] {
            let pair = endpoints(pickup.place, destination)
            let state = LioRidePreview().state(for: pair)
            let map = LioRideScene(endpoints: pair, state: state)
            #expect(state == .choosePickup && pair.route == nil)
            #expect(map.pickup == nil && map.line.isEmpty)
            #expect(map.centerLatitude == 39.9087 && map.centerLongitude == 116.3975)
        }
        pickup.choose(station)
        let manual = endpoints(pickup.place, nil)
        #expect(LioRidePreview().state(for: manual) == .chooseDestination)
        #expect(LioRideScene(endpoints: manual, state: .chooseDestination).centerLatitude == 39.92)
    }

    @Test func gpsCenterAndCoordinateSystemsMatchTaxiGeography() throws {
        var pickup = LioTaxiPickupState()
        let consent = LioLocationConsent(store: nil, isCurrent: { true })
        try #require(consent.allow())
        pickup.begin(consent: consent, isCurrent: { true })
        let read = try #require(pickup.pending)
        pickup.finish(read, result: .success(gps))
        let map = LioRideScene(endpoints: endpoints(pickup.place, nil), state: .chooseDestination)
        #expect(abs(map.centerLatitude - 39.904190459) < 1e-8)
        #expect(abs(map.centerLongitude - 116.433224322) < 1e-8)
        #expect(pickup.place?.coordinate == gps.coordinate)
        #expect(LioRideProjection.point(station.coordinate)?.longitude == 116.41)
        let other = try #require(LioRideProjection.point(.init(latitude: 31.24, longitude: 121.49, referenceSystem: .wgs84)))
        #expect(abs(other.latitude - 31.238015473) < 1e-8 && abs(other.longitude - 121.494468001) < 1e-8)
        #expect(LioRideProjection.point(.init(latitude: 22.28, longitude: 114.16, referenceSystem: .wgs84)) == nil)
        #expect(LioRideProjection.point(.init(latitude: .nan, longitude: 116, referenceSystem: .gcj02)) == nil)
        var preview = LioRidePreview()
        let request = preview.begin(try #require(endpoints(pickup.place, station).route))
        consent.withdraw()
        let revoked = endpoints(pickup.place, station)
        preview.finish(request, path: try path(), endpoints: revoked)
        #expect(preview.state(for: revoked) == .choosePickup)
    }

    @Test func outsideMainlandCentersOnTheFixWithoutMixingCoordinateSystems() async {
        let outside = LioTaxiPlace(nameZH: "合成定位", nameEN: "Fixture", addressZH: nil,
            coordinate: .init(latitude: 22.28, longitude: 114.16, referenceSystem: .wgs84))
        let map = LioRideScene(endpoints: endpoints(outside, station), state: .loading)
        #expect(map.centerLatitude == 22.28 && map.centerLongitude == 114.16)
        #expect(map.pickup == nil && map.line.isEmpty)
        await #expect(throws: LioTaxiFailure.coordinateUnverified) {
            try await map.load { _, _ in
                Issue.record("Unexpected directions request")
                throw LioTaxiFailure.unavailable
            }
        }
    }

    @Test func rerouteSwapLateSuccessAndFailureIncludingABA() throws {
        let ab = endpoints(gps, station), ba = endpoints(station, gps)
        let route = try #require(ab.route)
        let value = try path()
        var preview = LioRidePreview()
        let old = preview.begin(route)
        preview.finish(old, path: value, endpoints: ab)
        let ready = preview.state(for: ab)
        #expect(ready == .ready(value))
        #expect(ready.summary(.english).contains("14 min") && ready.summary(.chinese).contains("14 分钟"))
        #expect(ready.summary(.english).contains("km") && ready.summary(.chinese).contains("公里"))
        #expect(LioRideScene(endpoints: ab, state: ready).line == value.points)
        #expect(preview.state(for: ba) == .loading)
        let revision = preview.revision
        preview.retire()
        #expect(revision != preview.revision)
        #expect(LioRideScene(endpoints: ba, state: preview.state(for: ba)).line.isEmpty)
        let swap = preview.begin(try #require(ba.route))
        preview.retire()
        let latest = preview.begin(route)
        preview.finish(old, path: value, endpoints: ab)
        preview.finish(swap, path: nil, endpoints: ab)
        #expect(preview.state(for: ab) == .loading)
        preview.finish(latest, path: nil, endpoints: ab)
        preview.finish(old, path: value, endpoints: ab)
        #expect(preview.state(for: ab) == .unavailable)
        #expect(preview.state(for: ab).summary(.chinese).contains("不可用"))
        #expect(LioRideScene(endpoints: ab, state: preview.state(for: ab)).line.isEmpty)
    }

    @Test func addressAndTripBindingMatterEvenWhenCoordinatesMatch() throws {
        var linked = station
        let key = LioTaxiTripPlaces.Reference.Key(session: nil, owner: nil, journeyID: nil, localStore: UUID(),
                                                  tripID: "synthetic", version: 1, item: .stop("A"))
        linked.tripReference = .init(key: key, isCurrent: { _ in true })
        let selected = LioTaxiEndpoints(pickup: gps, destination: linked, candidates: [linked])
        var preview = LioRidePreview()
        let request = preview.begin(try #require(selected.route))
        let manual = endpoints(gps, station)
        preview.finish(request, path: try path(), endpoints: manual)
        #expect(preview.state(for: manual) == .loading)
        #expect(preview.state(for: selected) == .loading)
        let removed = endpoints(gps, linked)
        #expect(preview.state(for: removed) == .chooseDestination)
        let edited = LioTaxiPlace(nameZH: station.nameZH, nameEN: station.nameEN,
                                  addressZH: "新地址", coordinate: station.coordinate)
        let next = preview.begin(try #require(manual.route))
        preview.finish(next, path: try path(), endpoints: endpoints(gps, edited))
        #expect(preview.state(for: manual) == .loading)
    }

    @Test func syntheticDirectionsReceiveOnlyCompleteDistinctEndpoints() async throws {
        let expected = try path()
        let driving: LioRideDirections = { from, to in
            #expect(from == expected.points.first && to == expected.points.last)
            return expected
        }
        let ab = endpoints(gps, station)
        let map = LioRideScene(endpoints: ab, state: .loading)
        let result = try await map.load(using: driving)
        #expect(result == expected)
        for invalid in [endpoints(nil, station), endpoints(gps, nil), endpoints(station, station)] {
            let scene = LioRideScene(endpoints: invalid, state: .loading)
            await #expect(throws: LioTaxiFailure.coordinateUnverified) { try await scene.load(using: driving) }
        }
    }

    @Test func invalidMetricsOrMissingGeometryNeverProduceARoute() throws {
        let points = try path().points
        for bad in [0, -1, Double.nan, .infinity] {
            #expect(LioRidePath(points: points, seconds: bad, metres: 10) == nil)
            #expect(LioRidePath(points: points, seconds: 10, metres: bad) == nil)
        }
        for invalid in [[], [points[0]], [points[0], points[0]]] {
            #expect(LioRidePath(points: invalid, seconds: 10, metres: 10) == nil)
        }
    }

    @Test func oldRouteAndPlaceEncodingRemainIndependentOfMap() throws {
        let url = try #require(URL(string: "go2china://tool/taxi?destination=Station&lat=39.92&lng=116.41"))
        let route = try #require(LioRoute(url: url))
        #expect(route.tool == .taxi && route.tool.name(.english) == LioRideFeature.english("Ride"))
        #expect(route.tool.name(.chinese) == "打车" && route.tool.identifier == "lio.tools.taxi")
        #expect(LioTaxiPlace(route: route)?.coordinate == station.coordinate)
        let encoded = try JSONEncoder().encode(station)
        #expect(try JSONDecoder().decode(LioTaxiPlace.self, from: encoded) == station)
        #expect(LioTaxiService.preview().driving == nil)
    }
}
