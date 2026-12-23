#if os(iOS)
@preconcurrency import CoreLocation
import MapKit
import SwiftUI

/// #1996: the default `LioTripMapLayer`. Apple MapKit is only the background: the markers, lines and labels are
/// ours, drawn from the scene.
///
/// Coordinates are given to MapKit as they are (GCJ-02). Apple Maps' base map in mainland China is GCJ-02, so
/// no conversion is applied here or anywhere else (see LioTripMapModel.swift); the six-city real-device check
/// confirms it. Points of interest are off, so only our numbers mark places. Nothing here searches, routes or
/// calls a map service of ours: finding nearby places and taxis stay on AMap.
struct LioMapKitTripLayer: LioTripMapLayer {
    func content(scene: LioTripMapScene, selectedID: String?,
                 select: @escaping @MainActor (String) -> Void) -> some View {
        LioMapKitTripMap(scene: scene, selectedID: selectedID, select: select)
    }

    /// Full-viewport map mode used by Trips → Map: adds on-device locate support (respecting `locationConsent`
    /// with revision-token admission) and concise stop name pills when the pin count stays readable.
    func fullViewportContent(
        scene: LioTripMapScene,
        selectedID: String?,
        locateRequest: Int,
        locationConsent: LioLocationConsent?,
        onConsentNeeded: @escaping @MainActor () -> Void,
        onLocationDenied: @escaping @MainActor () -> Void,
        select: @escaping @MainActor (String) -> Void
    ) -> some View {
        LioMapKitTripMap(
            scene: scene,
            selectedID: selectedID,
            fullViewport: true,
            locateRequest: locateRequest,
            locationConsent: locationConsent,
            onConsentNeeded: onConsentNeeded,
            onLocationDenied: onLocationDenied,
            select: select
        )
    }
}

extension LioTripMapView where Layer == LioMapKitTripLayer {
    /// The trip map on MapKit.
    init(input: LioTripMapInput, language: LioLanguage, selectedPointID: String? = nil,
         mapHeight: CGFloat = Self.defaultMapHeight, onSelect: @escaping @MainActor (String) -> Void) {
        self.init(input: input, language: language, selectedPointID: selectedPointID, layer: LioMapKitTripLayer(),
                  mapHeight: mapHeight, onSelect: onSelect)
    }
}

private extension LioTripMapCoordinate {
    var location: CLLocationCoordinate2D { CLLocationCoordinate2D(latitude: latitude, longitude: longitude) }
}

/// On-device authorization helper for the Trips Map locate button. No coordinates leave the device.
@MainActor private final class LioTripMapLocator: NSObject, CLLocationManagerDelegate {
    private let manager = CLLocationManager()
    private var pendingToken: Int?
    private var pendingAuthorized: (@MainActor () -> Void)?
    private var pendingDenied: (@MainActor () -> Void)?

    override init() {
        super.init()
        manager.delegate = self
    }

    func request(
        token: Int?,
        onAuthorized: @escaping @MainActor () -> Void,
        onDenied: @escaping @MainActor () -> Void
    ) {
        switch manager.authorizationStatus {
        case .authorizedWhenInUse, .authorizedAlways:
            cancel()
            onAuthorized()
        case .notDetermined:
            pendingToken = token
            pendingAuthorized = onAuthorized
            pendingDenied = onDenied
            manager.requestWhenInUseAuthorization()
        case .denied, .restricted:
            cancel()
            onDenied()
        @unknown default:
            cancel()
            onDenied()
        }
    }

    func cancelIfStale(revision: Int?, allowed: Bool) {
        if LioTripsMapLocationGate.shouldCancelPending(
            pendingToken: pendingToken,
            currentRevision: revision,
            allowed: allowed
        ) {
            cancel()
        }
    }

    func cancel() {
        pendingToken = nil
        pendingAuthorized = nil
        pendingDenied = nil
    }

    nonisolated func locationManagerDidChangeAuthorization(_ manager: CLLocationManager) {
        Task { @MainActor [weak self] in
            guard let self else { return }
            let status = self.manager.authorizationStatus
            guard status != .notDetermined else { return }
            let authorized = self.pendingAuthorized
            let denied = self.pendingDenied
            self.cancel()
            if status == .authorizedWhenInUse || status == .authorizedAlways {
                authorized?()
            } else {
                denied?()
            }
        }
    }
}

private struct LioMapKitTripMap: View {
    let scene: LioTripMapScene
    let selectedID: String?
    var fullViewport = false
    var locateRequest = 0
    var locationConsent: LioLocationConsent? = nil
    var onConsentNeeded: (@MainActor () -> Void)? = nil
    var onLocationDenied: (@MainActor () -> Void)? = nil
    let select: @MainActor (String) -> Void
    @State private var position: MapCameraPosition
    @State private var showsUserLocation = false
    @State private var locator: LioTripMapLocator?
    @Environment(\.dynamicTypeSize) private var typeSize

    init(
        scene: LioTripMapScene,
        selectedID: String?,
        fullViewport: Bool = false,
        locateRequest: Int = 0,
        locationConsent: LioLocationConsent? = nil,
        onConsentNeeded: (@MainActor () -> Void)? = nil,
        onLocationDenied: (@MainActor () -> Void)? = nil,
        select: @escaping @MainActor (String) -> Void
    ) {
        self.scene = scene
        self.selectedID = selectedID
        self.fullViewport = fullViewport
        self.locateRequest = locateRequest
        self.locationConsent = locationConsent
        self.onConsentNeeded = onConsentNeeded
        self.onLocationDenied = onLocationDenied
        self.select = select
        _position = State(initialValue: Self.camera(for: scene))
    }

    private static func camera(for scene: LioTripMapScene) -> MapCameraPosition {
        guard let fit = scene.fit else { return .automatic }
        return .region(MKCoordinateRegion(
            center: CLLocationCoordinate2D(latitude: fit.centerLatitude, longitude: fit.centerLongitude),
            span: MKCoordinateSpan(latitudeDelta: fit.latitudeSpan, longitudeDelta: fit.longitudeSpan)))
    }

    private var showsPinCaptions: Bool {
        fullViewport && !typeSize.isAccessibilitySize
    }

    var body: some View {
        Map(position: $position) {
            if LioTripsMapLocationGate.showsUserDot(requested: showsUserLocation, consent: locationConsent) {
                UserAnnotation()
            }
            ForEach(scene.lines) { line in
                // A page-coloured casing under the day colour keeps the line readable on any base map.
                MapPolyline(coordinates: [line.from.location, line.to.location])
                    .stroke(LioTheme.surface, style: StrokeStyle(lineWidth: fullViewport ? 8 : 7, lineCap: .round))
                MapPolyline(coordinates: [line.from.location, line.to.location])
                    .stroke(
                        fullViewport ? LioTripsGlassPalette.plumFill : LioTripMapPalette.color(slot: line.colorSlot),
                        style: StrokeStyle(lineWidth: 4, lineCap: .round)
                    )
            }
            ForEach(scene.lines.filter { $0.label != nil }) { line in
                Annotation("", coordinate: line.midpoint.location, anchor: .center) {
                    segmentLabel(line)
                }
                .annotationTitles(.hidden)
            }
            ForEach(scene.pins) { pin in
                Annotation(pin.name, coordinate: pin.coordinate.location, anchor: .center) {
                    marker(pin)
                }
                .annotationTitles(.hidden)
            }
        }
        .mapStyle(.standard(elevation: .flat, pointsOfInterest: .excludingAll))
        .mapControls {
            if !fullViewport {
                MapCompass()
                MapScaleView()
            }
        }
        .onChange(of: scene.fit) { _, _ in position = Self.camera(for: scene) }
        .onChange(of: locateRequest) { _, next in
            guard next > 0 else { return }
            locateUser()
        }
        .onChange(of: locationConsent?.allowed ?? true) { _, allowed in
            guard !allowed else { return }
            locator?.cancel()
            if showsUserLocation {
                showsUserLocation = false
                position = Self.camera(for: scene)
            }
        }
        .onChange(of: locationConsent?.revision) { _, newRevision in
            locator?.cancelIfStale(revision: newRevision, allowed: locationConsent?.allowed ?? true)
        }
        .onDisappear {
            locator?.cancel()
        }
    }

    private func locateUser() {
        let token: Int?
        switch LioTripsMapLocationGate.decide(consent: locationConsent) {
        case .requestConsent:
            showsUserLocation = false
            locator?.cancel()
            onConsentNeeded?()
            return
        case .proceed(let allowedToken):
            token = allowedToken
        }
        let activeLocator = locator ?? LioTripMapLocator()
        if locator == nil { locator = activeLocator }
        activeLocator.request(token: token) {
            guard LioTripsMapLocationGate.admit(consent: locationConsent, token: token) else {
                showsUserLocation = false
                return
            }
            showsUserLocation = true
            position = .userLocation(fallback: Self.camera(for: scene))
        } onDenied: {
            showsUserLocation = false
            if let locationConsent, !locationConsent.allowed { return }
            onLocationDenied?()
        }
    }

    private func marker(_ pin: LioTripMapScene.Pin) -> some View {
        let selected = pin.id == selectedID
        let pinColor = fullViewport ? LioTripsGlassPalette.plumFill : LioTripMapPalette.color(slot: pin.colorSlot)
        let showCaption = showsPinCaptions && (scene.pins.count <= 8 || selected)
        return Button { select(pin.id) } label: {
            Text("\(pin.number)")
                .font(.caption.weight(.bold)).minimumScaleFactor(0.7).lineLimit(1)
                .foregroundStyle(fullViewport ? LioTripsGlassPalette.onPlum : LioTheme.onVermilion)
                .frame(minWidth: 28, minHeight: 28)
                .background(pinColor, in: Circle())
                .overlay(Circle().stroke(selected ? LioTheme.ink : LioTheme.surface, lineWidth: selected ? 3 : 2))
                .scaleEffect(selected ? 1.2 : 1)
                .frame(minWidth: 44, minHeight: 44)
                .overlay(alignment: .bottom) {
                    if showCaption {
                        Text(pin.name)
                            .font(.caption2.weight(.semibold))
                            .foregroundStyle(LioGlassPalette.selected)
                            .lineLimit(1)
                            .truncationMode(.tail)
                            .frame(maxWidth: 160)
                            .fixedSize(horizontal: false, vertical: true)
                            .padding(.horizontal, 7)
                            .padding(.vertical, 2)
                            .background(LioTripsGlassPalette.segmentSelectedFill.opacity(0.95), in: Capsule())
                            .shadow(color: LioGlassPalette.shadow, radius: LioTripsGlassPalette.captionShadowBlur, y: 1)
                            .offset(y: 16)
                            .allowsHitTesting(false)
                    }
                }
                .contentShape(Rectangle())
        }
        .buttonStyle(.plain)
        .accessibilityLabel(pin.accessibilityLabel)
        .accessibilityAddTraits(selected ? .isSelected : [])
        .accessibilityIdentifier("lio.tripmap.pin.\(pin.id)")
    }

    private func segmentLabel(_ line: LioTripMapScene.Line) -> some View {
        Text(line.label ?? "")
            .font(.caption2.weight(.medium)).foregroundStyle(LioTheme.ink)
            .padding(.horizontal, 6).padding(.vertical, 3)
            .background(LioTheme.surface, in: Capsule())
            .overlay(Capsule().stroke(
                fullViewport ? LioTripsGlassPalette.plumFill : LioTripMapPalette.color(slot: line.colorSlot),
                lineWidth: 1.5
            ))
            .allowsHitTesting(false)
            .accessibilityIdentifier("lio.tripmap.segment.\(line.key)")
    }
}
#endif
