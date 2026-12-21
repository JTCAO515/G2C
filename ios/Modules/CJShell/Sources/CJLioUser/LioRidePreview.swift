import Foundation

struct LioRidePath: Equatable, Sendable {
    let points: [LioTripMapCoordinate]
    let seconds: Double
    let metres: Double

    /// All three values must come from one driving result.
    init?(points: [LioTripMapCoordinate], seconds: Double, metres: Double) {
        guard seconds.isFinite, seconds > 0, metres.isFinite, metres > 0,
              let start = points.first, points.contains(where: { !$0.isSamePlace(as: start) }) else { return nil }
        self.points = points
        self.seconds = seconds
        self.metres = metres
    }

    func summary(_ language: LioLanguage) -> String {
        let minutes = (seconds / 60).rounded(.up).formatted(.number.precision(.fractionLength(0)))
        let distance = metres < 1000
            ? metres.rounded(.up).formatted(.number.precision(.fractionLength(0))) + language.text(" m", " 米")
            : (metres / 1000).formatted(.number.precision(.fractionLength(1))) + language.text(" km", " 公里")
        return language.text("Drive · about \(minutes) min · \(distance)", "驾车约 \(minutes) 分钟 · \(distance)")
    }
}

typealias LioRideDirections = @MainActor @Sendable (LioTripMapCoordinate, LioTripMapCoordinate) async throws -> LioRidePath

@MainActor
struct LioRidePreview {
    struct Request {
        let id = UUID()
        let route: LioTaxiRoute
    }

    enum State: Equatable {
        case choosePickup, chooseDestination, loading, unavailable, ready(LioRidePath)

        func summary(_ language: LioLanguage) -> String {
            switch self {
            case .choosePickup: language.text("Choose a pickup point", "请选择起点")
            case .chooseDestination: language.text("Choose a destination", "请选择终点")
            case .loading: language.text("Finding a driving route…", "正在计算驾车路线…")
            case .unavailable: language.text("Driving route, time and distance unavailable", "驾车路线、时长和距离暂不可用")
            case .ready(let path): path.summary(language)
            }
        }
    }

    private(set) var revision = UUID()
    private var current: Request?
    private var started = false
    private(set) var skipped = false
    private var result: State = .loading

    mutating func retire() {
        revision = UUID()
        current = nil
        skipped = false
        result = .loading
    }

    mutating func skip() {
        retire()
        skipped = true
    }

    /// A preview choice belongs to just these two selections and this presentation.
    func approved(for endpoints: LioTaxiEndpoints) -> Request? {
        guard let current, matches(current, endpoints) else { return nil }
        return current
    }

    mutating func take(_ request: Request, endpoints: LioTaxiEndpoints, sessionCurrent: Bool) -> LioRideScene? {
        guard sessionCurrent, !started, approved(for: endpoints)?.id == request.id else { return nil }
        started = true
        return LioRideScene(endpoints: endpoints, state: .loading)
    }

    @discardableResult mutating func begin(_ route: LioTaxiRoute) -> Request {
        let request = Request(route: route)
        current = request
        skipped = false
        started = false
        result = .loading
        return request
    }

    private func matches(_ request: Request, _ endpoints: LioTaxiEndpoints) -> Bool {
        request.route.pickup.sameSelection(as: endpoints.pickup)
            && request.route.destination.sameSelection(as: endpoints.destination)
    }

    mutating func finish(_ request: Request, path: LioRidePath?, endpoints: LioTaxiEndpoints) {
        guard request.id == current?.id, matches(request, endpoints), case .loading = result else { return }
        result = path.map(State.ready) ?? .unavailable
    }

    func state(for endpoints: LioTaxiEndpoints) -> State {
        guard endpoints.pickup != nil else { return .choosePickup }
        guard endpoints.destination != nil else { return .chooseDestination }
        guard let current, matches(current, endpoints) else { return .loading }
        return result
    }
}

struct LioRideScene {
    let pickup: LioTripMapCoordinate?
    let destination: LioTripMapCoordinate?
    let line: [LioTripMapCoordinate]
    let region: LioTripMapRegion

    // Outside the projection's coverage a valid GPS fix may center the camera, never a GCJ-02 route.
    let cameraOnly: LioTaxiPlace.Coordinate?
    var centerLatitude: Double { cameraOnly?.latitude ?? region.centerLatitude }
    var centerLongitude: Double { cameraOnly?.longitude ?? region.centerLongitude }

    @MainActor func load(using driving: LioRideDirections) async throws -> LioRidePath {
        guard let pickup, let destination, !pickup.isSamePlace(as: destination)
        else { throw LioTaxiFailure.coordinateUnverified }
        return try await driving(pickup, destination)
    }

    @MainActor init(endpoints: LioTaxiEndpoints, state: LioRidePreview.State) {
        pickup = endpoints.pickup.flatMap { LioRideProjection.point($0.coordinate) }
        destination = endpoints.destination.flatMap { LioRideProjection.point($0.coordinate) }
        if case .ready(let path) = state { line = path.points } else { line = [] }
        if pickup == nil, let raw = endpoints.pickup?.coordinate, raw.referenceSystem == .wgs84,
           (-90...90).contains(raw.latitude), (-180...180).contains(raw.longitude) {
            cameraOnly = raw
        } else {
            cameraOnly = nil
        }
        // A prefilled destination cannot stand in for a missing pickup. Tian'anmen is camera-only.
        let center = LioTripMapCoordinate(latitude: 39.9087, longitude: 116.3975)!
        let fit = pickup == nil ? [center] : [pickup, destination].compactMap { $0 } + line
        region = LioTripMapRegion(covering: fit)!
    }
}
