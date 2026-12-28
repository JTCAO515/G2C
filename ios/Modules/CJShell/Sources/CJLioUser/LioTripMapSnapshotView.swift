import CoreGraphics
import Foundation
import os

/// Deterministic cache key for static `MKMapSnapshotter` thumbnails rendered inside scrolling `Trips → Today` cards.
/// Separating light/dark appearance and quantized dimensions keeps both color schemes crisp without cache thrash.
struct LioTripMapSnapshotKey: Hashable, Sendable {
    struct PinSignature: Hashable, Sendable {
        let number: Int
        let colorSlot: Int
        let latE5: Int
        let lngE5: Int
    }

    struct LineSignature: Hashable, Sendable {
        let colorSlot: Int
        let fromLatE5: Int
        let fromLngE5: Int
        let toLatE5: Int
        let toLngE5: Int
        let label: String?
    }

    let centerLatE5: Int
    let centerLngE5: Int
    let latSpanE5: Int
    let lngSpanE5: Int
    let widthPoints: Int
    let heightPoints: Int
    let scaleTenths: Int
    let isDark: Bool
    let useWGS84: Bool
    let pins: [PinSignature]
    let lines: [LineSignature]

    init(
        scene: LioTripMapScene,
        size: CGSize,
        scale: CGFloat,
        isDark: Bool,
        useWGS84: Bool = LioMainlandCoordinates.shouldDisplayWGS84()
    ) {
        let quantized = Self.quantizedSize(size)
        let fit = scene.fit
        centerLatE5 = Self.quantizeCoord(fit?.centerLatitude ?? 0)
        centerLngE5 = Self.quantizeCoord(fit?.centerLongitude ?? 0)
        latSpanE5 = Self.quantizeCoord(fit?.latitudeSpan ?? LioTripMapRegion.minimumSpan)
        lngSpanE5 = Self.quantizeCoord(fit?.longitudeSpan ?? LioTripMapRegion.minimumSpan)
        widthPoints = Int(quantized.width)
        heightPoints = Int(quantized.height)
        scaleTenths = max(10, Int((scale * 10).rounded()))
        self.isDark = isDark
        self.useWGS84 = useWGS84
        pins = scene.pins.map {
            PinSignature(
                number: $0.number,
                colorSlot: $0.colorSlot,
                latE5: Self.quantizeCoord($0.coordinate.latitude),
                lngE5: Self.quantizeCoord($0.coordinate.longitude)
            )
        }
        lines = scene.lines.map {
            LineSignature(
                colorSlot: $0.colorSlot,
                fromLatE5: Self.quantizeCoord($0.from.latitude),
                fromLngE5: Self.quantizeCoord($0.from.longitude),
                toLatE5: Self.quantizeCoord($0.to.latitude),
                toLngE5: Self.quantizeCoord($0.to.longitude),
                label: $0.label
            )
        }
    }

    var cacheString: String {
        var parts = [
            "\(centerLatE5),\(centerLngE5),\(latSpanE5),\(lngSpanE5)",
            "\(widthPoints)x\(heightPoints)@\(scaleTenths)",
            isDark ? "dark" : "light",
            useWGS84 ? "wgs84" : "gcj02",
        ]
        parts.append(pins.map { "\($0.number):\($0.colorSlot):\($0.latE5),\($0.lngE5)" }.joined(separator: ";"))
        parts.append(lines.map {
            "\($0.colorSlot):\($0.fromLatE5),\($0.fromLngE5)-\($0.toLatE5),\($0.toLngE5):\($0.label ?? "")"
        }.joined(separator: ";"))
        return parts.joined(separator: "|")
    }

    /// Quantizes layout size to 4pt buckets so minor sub-point layout changes reuse the cached snapshot.
    static func quantizedSize(_ size: CGSize) -> CGSize {
        let clampedW = max(120, min(1024, size.width.isFinite ? size.width : 358))
        let clampedH = max(80, min(600, size.height.isFinite ? size.height : 180))
        let qW = (clampedW / 4).rounded() * 4
        let qH = (clampedH / 4).rounded() * 4
        return CGSize(width: max(120, qW), height: max(80, qH))
    }

    private static func quantizeCoord(_ value: Double) -> Int {
        Int((value * 100_000).rounded())
    }
}

/// Lock-protected lifecycle state machine coordinating `MKMapSnapshotter.start(...)` and Swift task cancellation.
/// Guarantees:
/// - If cancelled before `beginStart()`, `beginStart()` returns `false` so `start()` is never invoked and the caller
///   resumes its continuation immediately with `nil`.
/// - `cancel()` returns `true` (meaning `snapshotter.cancel()` must be invoked) ONLY when `state == .started`.
/// - `canRenderOverlay()` / `finishIfActive()` re-check cancellation before and after off-main-thread drawing.
final class LioTripMapSnapshotLifecycle: @unchecked Sendable {
    enum State: Equatable, Sendable {
        case idle
        case started
        case cancelled
        case completed
    }

    private let lock = OSAllocatedUnfairLock<State>(initialState: .idle)

    var state: State {
        lock.withLock { $0 }
    }

    /// Transitions `.idle -> .started`. Returns `false` if already cancelled (caller must not call `start()`).
    func beginStart() -> Bool {
        lock.withLock { state in
            guard state == .idle else { return false }
            state = .started
            return true
        }
    }

    /// Transitions `.idle/.started -> .cancelled`. Returns `true` ONLY when transitioning from `.started`
    /// (signaling the caller to invoke `snapshotter.cancel()`).
    func cancel() -> Bool {
        lock.withLock { state in
            switch state {
            case .idle:
                state = .cancelled
                return false
            case .started:
                state = .cancelled
                return true
            case .cancelled, .completed:
                return false
            }
        }
    }

    /// Checks whether the snapshot is still active before performing CoreGraphics overlay drawing.
    func canRenderOverlay() -> Bool {
        lock.withLock { $0 == .started }
    }

    /// Transitions `.started -> .completed`. Returns `true` if still active, or `false` if cancelled mid-render.
    func finishIfActive() -> Bool {
        lock.withLock { state in
            guard state == .started else { return false }
            state = .completed
            return true
        }
    }
}

#if os(iOS)
import CoreLocation
@preconcurrency import MapKit
import SwiftUI
import UIKit

/// Thread-safe `NSCache`-backed cache for rendered `Trips → Today` map snapshots.
/// Automatically evicts under system memory pressure and never retains live `MKMapView` instances in scroll lists.
enum LioTripMapSnapshotCache {
    static let defaultCountLimit = 24
    static let defaultTotalCostLimit = 24 * 1024 * 1024

    private final class CacheStorage: @unchecked Sendable {
        let cache: NSCache<NSString, UIImage>
        init() {
            let cache = NSCache<NSString, UIImage>()
            cache.countLimit = LioTripMapSnapshotCache.defaultCountLimit
            cache.totalCostLimit = LioTripMapSnapshotCache.defaultTotalCostLimit
            self.cache = cache
        }
    }

    private static let storage = CacheStorage()

    static var countLimit: Int { storage.cache.countLimit }
    static var totalCostLimit: Int { storage.cache.totalCostLimit }

    static func image(for key: LioTripMapSnapshotKey) -> UIImage? {
        storage.cache.object(forKey: key.cacheString as NSString)
    }

    static func store(_ image: UIImage, for key: LioTripMapSnapshotKey) {
        storage.cache.setObject(image, forKey: key.cacheString as NSString, cost: imageByteCost(image))
    }

    static func removeAll() {
        storage.cache.removeAllObjects()
    }

    private static func imageByteCost(_ image: UIImage) -> Int {
        if let cgImage = image.cgImage {
            return max(1, cgImage.bytesPerRow * cgImage.height)
        }
        return max(1, Int(image.size.width * image.size.height * image.scale * image.scale * 4))
    }
}

/// Draws the app's route polylines, optional leg pills, and numbered day-color markers onto a static map snapshot,
/// visually matching `LioMapKitTripLayer` in both Light and Dark appearances.
enum LioTripMapSnapshotRenderer {
    static func displayCoordinate(
        latitude: Double,
        longitude: Double,
        useWGS84: Bool
    ) -> CLLocationCoordinate2D {
        let adjusted = LioMainlandCoordinates.displayCoordinate(
            latitude: latitude,
            longitude: longitude,
            isGCJ02: true,
            useWGS84: useWGS84
        )
        return CLLocationCoordinate2D(latitude: adjusted.latitude, longitude: adjusted.longitude)
    }

    static func snapshotOptions(
        for scene: LioTripMapScene,
        size: CGSize,
        scale: CGFloat,
        isDark: Bool,
        useWGS84: Bool = LioMainlandCoordinates.shouldDisplayWGS84()
    ) -> MKMapSnapshotter.Options {
        let options = MKMapSnapshotter.Options()
        if let fit = scene.fit {
            options.region = MKCoordinateRegion(
                center: displayCoordinate(latitude: fit.centerLatitude, longitude: fit.centerLongitude, useWGS84: useWGS84),
                span: MKCoordinateSpan(latitudeDelta: fit.latitudeSpan, longitudeDelta: fit.longitudeSpan)
            )
        }
        options.size = LioTripMapSnapshotKey.quantizedSize(size)
        options.scale = max(1, scale)
        options.mapType = .standard
        options.pointOfInterestFilter = .excludingAll
        options.traitCollection = UITraitCollection(userInterfaceStyle: isDark ? .dark : .light)
        return options
    }

    /// Resolved theme colors captured on `@MainActor` before off-main-thread snapshot compositing.
    struct ResolvedPalette: Sendable {
        let surface: UIColor
        let ink: UIColor
        let onPin: UIColor

        @MainActor static func resolve(isDark: Bool) -> ResolvedPalette {
            let traits = UITraitCollection(userInterfaceStyle: isDark ? .dark : .light)
            return ResolvedPalette(
                surface: UIColor(LioTheme.surface).resolvedColor(with: traits),
                ink: UIColor(LioTheme.ink).resolvedColor(with: traits),
                onPin: UIColor(LioTheme.onVermilion).resolvedColor(with: traits)
            )
        }
    }

    /// Renders `scene` markers and polylines on top of `baseImage` using `pointForCoordinate`.
    static func drawOverlay(
        on baseImage: UIImage,
        size: CGSize,
        scale: CGFloat,
        scene: LioTripMapScene,
        isDark: Bool,
        useWGS84: Bool = LioMainlandCoordinates.shouldDisplayWGS84(),
        palette: ResolvedPalette? = nil,
        pointForCoordinate: (CLLocationCoordinate2D) -> CGPoint
    ) -> UIImage {
        let format = UIGraphicsImageRendererFormat()
        format.scale = max(1, scale)
        format.opaque = true
        let renderer = UIGraphicsImageRenderer(size: size, format: format)
        let surfaceColor = palette?.surface ?? surfaceUIColor(isDark: isDark)
        let inkColor = palette?.ink ?? inkUIColor(isDark: isDark)
        let onPinColor = palette?.onPin ?? onPinUIColor(isDark: isDark)

        return renderer.image { context in
            let cg = context.cgContext
            baseImage.draw(in: CGRect(origin: .zero, size: size))

            // 1. Route polylines with surface casing matching `LioMapKitTripMap`.
            cg.setLineCap(.round)
            cg.setLineJoin(.round)
            for line in scene.lines {
                let from = pointForCoordinate(displayCoordinate(
                    latitude: line.from.latitude,
                    longitude: line.from.longitude,
                    useWGS84: useWGS84
                ))
                let to = pointForCoordinate(displayCoordinate(
                    latitude: line.to.latitude,
                    longitude: line.to.longitude,
                    useWGS84: useWGS84
                ))

                cg.setStrokeColor(surfaceColor.cgColor)
                cg.setLineWidth(7)
                cg.beginPath()
                cg.move(to: from)
                cg.addLine(to: to)
                cg.strokePath()

                cg.setStrokeColor(slotUIColor(slot: line.colorSlot, isDark: isDark).cgColor)
                cg.setLineWidth(4)
                cg.beginPath()
                cg.move(to: from)
                cg.addLine(to: to)
                cg.strokePath()
            }

            // 2. Segment labels (optional leg duration pills).
            let labelFont = UIFont.systemFont(ofSize: 11, weight: .medium)
            let labelAttributes: [NSAttributedString.Key: Any] = [
                .font: labelFont,
                .foregroundColor: inkColor,
            ]
            for line in scene.lines {
                guard let label = line.label, !label.isEmpty else { continue }
                let midpoint = pointForCoordinate(displayCoordinate(
                    latitude: line.midpoint.latitude,
                    longitude: line.midpoint.longitude,
                    useWGS84: useWGS84
                ))
                let text = label as NSString
                let textSize = text.size(withAttributes: labelAttributes)
                let pillSize = CGSize(width: textSize.width + 12, height: textSize.height + 6)
                let pillRect = CGRect(
                    x: midpoint.x - pillSize.width / 2,
                    y: midpoint.y - pillSize.height / 2,
                    width: pillSize.width,
                    height: pillSize.height
                )
                let pillPath = UIBezierPath(roundedRect: pillRect, cornerRadius: pillSize.height / 2)
                surfaceColor.setFill()
                pillPath.fill()
                slotUIColor(slot: line.colorSlot, isDark: isDark).setStroke()
                pillPath.lineWidth = 1.5
                pillPath.stroke()

                let textRect = CGRect(
                    x: pillRect.minX + 6,
                    y: pillRect.minY + 3,
                    width: textSize.width,
                    height: textSize.height
                )
                text.draw(in: textRect, withAttributes: labelAttributes)
            }

            // 3. Numbered circular markers matching `LioMapKitTripMap.marker`.
            let diameter: CGFloat = 28
            let numberFont = UIFont.systemFont(ofSize: 12, weight: .bold)
            let numberAttributes: [NSAttributedString.Key: Any] = [
                .font: numberFont,
                .foregroundColor: onPinColor,
            ]
            for pin in scene.pins {
                let center = pointForCoordinate(displayCoordinate(
                    latitude: pin.coordinate.latitude,
                    longitude: pin.coordinate.longitude,
                    useWGS84: useWGS84
                ))
                let circleRect = CGRect(
                    x: center.x - diameter / 2,
                    y: center.y - diameter / 2,
                    width: diameter,
                    height: diameter
                )
                let circlePath = UIBezierPath(ovalIn: circleRect)
                slotUIColor(slot: pin.colorSlot, isDark: isDark).setFill()
                circlePath.fill()
                surfaceColor.setStroke()
                circlePath.lineWidth = 2
                circlePath.stroke()

                let numberText = "\(pin.number)" as NSString
                let textSize = numberText.size(withAttributes: numberAttributes)
                let textRect = CGRect(
                    x: center.x - textSize.width / 2,
                    y: center.y - textSize.height / 2,
                    width: textSize.width,
                    height: textSize.height
                )
                numberText.draw(in: textRect, withAttributes: numberAttributes)
            }
        }
    }

    static func slotUIColor(slot: Int, isDark: Bool) -> UIColor {
        let entry = LioTripMapPalette.entries[LioTripMapPalette.normalized(slot)]
        return color(hex: isDark ? entry.dark : entry.light)
    }

    private static func surfaceUIColor(isDark: Bool) -> UIColor {
        let traits = UITraitCollection(userInterfaceStyle: isDark ? .dark : .light)
        return UIColor(LioTheme.surface).resolvedColor(with: traits)
    }

    private static func inkUIColor(isDark: Bool) -> UIColor {
        let traits = UITraitCollection(userInterfaceStyle: isDark ? .dark : .light)
        return UIColor(LioTheme.ink).resolvedColor(with: traits)
    }

    private static func onPinUIColor(isDark: Bool) -> UIColor {
        let traits = UITraitCollection(userInterfaceStyle: isDark ? .dark : .light)
        return UIColor(LioTheme.onVermilion).resolvedColor(with: traits)
    }

    private static func color(hex: UInt32) -> UIColor {
        UIColor(
            red: CGFloat((hex >> 16) & 0xFF) / 255.0,
            green: CGFloat((hex >> 8) & 0xFF) / 255.0,
            blue: CGFloat(hex & 0xFF) / 255.0,
            alpha: 1
        )
    }
}

/// Static, asynchronously cached `MKMapSnapshotter` preview for scrolling `Trips → Today` map cards.
/// Replaces the live `Map(...)` instance inside scroll containers while keeping the full interactive `Map`
/// on the dedicated Trips → Map tab and full-screen map sheet.
struct LioTripMapSnapshotView: View {
    let scene: LioTripMapScene
    var defaultHeight: CGFloat = 180

    @Environment(\.colorScheme) private var colorScheme
    @Environment(\.displayScale) private var displayScale
    @State private var measuredSize: CGSize = .zero
    @State private var renderedKey: LioTripMapSnapshotKey?
    @State private var snapshot: UIImage?

    /// Nil until `.onGeometryChange` reports the card's actual laid-out dimensions so no throwaway default-width
    /// `MKMapSnapshotter` request fires on frame 0 before real geometry arrives.
    private var snapshotKey: LioTripMapSnapshotKey? {
        guard measuredSize.width > 1, measuredSize.height > 1 else { return nil }
        return LioTripMapSnapshotKey(
            scene: scene,
            size: measuredSize,
            scale: displayScale,
            isDark: colorScheme == .dark,
            useWGS84: LioMainlandCoordinates.shouldDisplayWGS84()
        )
    }

    var body: some View {
        let key = snapshotKey
        let displayed = key.flatMap { LioTripMapSnapshotCache.image(for: $0) }
            ?? (key != nil && renderedKey == key ? snapshot : nil)
        ZStack {
            if let image = displayed {
                Image(uiImage: image)
                    .resizable()
                    .scaledToFill()
                    .frame(maxWidth: .infinity, maxHeight: .infinity)
                    .clipped()
            } else {
                placeholder
            }
        }
        .frame(maxWidth: .infinity, maxHeight: .infinity)
        .onGeometryChange(for: CGSize.self) { proxy in
            guard proxy.size.width > 1, proxy.size.height > 1 else { return .zero }
            return LioTripMapSnapshotKey.quantizedSize(proxy.size)
        } action: { newSize in
            guard newSize.width > 1, newSize.height > 1, newSize != measuredSize else { return }
            measuredSize = newSize
        }
        .task(id: key) {
            guard let key else { return }
            if let cached = LioTripMapSnapshotCache.image(for: key) {
                renderedKey = key
                snapshot = cached
                return
            }
            guard !scene.isEmpty else {
                renderedKey = nil
                snapshot = nil
                return
            }
            let rendered = await renderSnapshot(key: key)
            guard !Task.isCancelled, let rendered else { return }
            LioTripMapSnapshotCache.store(rendered, for: key)
            renderedKey = key
            snapshot = rendered
        }
    }

    private var placeholder: some View {
        ZStack {
            LinearGradient(
                colors: colorScheme == .dark
                    ? [Color(red: 0.14, green: 0.16, blue: 0.19), Color(red: 0.11, green: 0.13, blue: 0.16)]
                    : [Color(red: 0.93, green: 0.94, blue: 0.92), Color(red: 0.89, green: 0.91, blue: 0.89)],
                startPoint: .topLeading,
                endPoint: .bottomTrailing
            )
            Image(systemName: "map")
                .font(.title3.weight(.medium))
                .foregroundStyle(LioTheme.inkSecondary.opacity(0.45))
                .accessibilityHidden(true)
        }
    }

    private final class SnapshotterCancelHandle: @unchecked Sendable {
        let snapshotter: MKMapSnapshotter
        let lifecycle = LioTripMapSnapshotLifecycle()

        init(_ snapshotter: MKMapSnapshotter) {
            self.snapshotter = snapshotter
        }

        func beginStart() -> Bool { lifecycle.beginStart() }
        func canRenderOverlay() -> Bool { lifecycle.canRenderOverlay() }
        func finishIfActive() -> Bool { lifecycle.finishIfActive() }

        func cancel() {
            if lifecycle.cancel() {
                snapshotter.cancel()
            }
        }
    }

    private func renderSnapshot(key: LioTripMapSnapshotKey) async -> UIImage? {
        let targetSize = CGSize(width: key.widthPoints, height: key.heightPoints)
        let scale = CGFloat(key.scaleTenths) / 10.0
        let isDark = key.isDark
        let useWGS84 = key.useWGS84
        let palette = LioTripMapSnapshotRenderer.ResolvedPalette.resolve(isDark: isDark)
        let options = LioTripMapSnapshotRenderer.snapshotOptions(
            for: scene,
            size: targetSize,
            scale: scale,
            isDark: isDark,
            useWGS84: useWGS84
        )
        let snapshotter = MKMapSnapshotter(options: options)
        let handle = SnapshotterCancelHandle(snapshotter)
        let currentScene = scene
        return await withTaskCancellationHandler {
            await withCheckedContinuation { continuation in
                guard !Task.isCancelled, handle.beginStart() else {
                    handle.cancel()
                    continuation.resume(returning: nil)
                    return
                }
                snapshotter.start(with: DispatchQueue.global(qos: .userInitiated)) { result, _ in
                    guard handle.canRenderOverlay(), let result else {
                        _ = handle.finishIfActive()
                        continuation.resume(returning: nil)
                        return
                    }
                    let composite = LioTripMapSnapshotRenderer.drawOverlay(
                        on: result.image,
                        size: targetSize,
                        scale: scale,
                        scene: currentScene,
                        isDark: isDark,
                        useWGS84: useWGS84,
                        palette: palette,
                        pointForCoordinate: { result.point(for: $0) }
                    )
                    guard handle.finishIfActive() else {
                        continuation.resume(returning: nil)
                        return
                    }
                    continuation.resume(returning: composite)
                }
            }
        } onCancel: {
            handle.cancel()
        }
    }
}
#endif
