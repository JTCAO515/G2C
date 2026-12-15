import SwiftUI

/// #1996 / #1995: the "Map" page of the trip canvas. It draws the canvas through the replaceable map layer
/// (`LioTripMapLayer`; MapKit by default) and shows the name of the point that was tapped. The bubble card of a
/// place is another lane's work (#1992); until it is wired a tap highlights the point and names it.
struct LioTripCanvasMapView<Layer: LioTripMapLayer>: View {
    let canvas: LioTripCanvas
    let language: LioLanguage
    let layer: Layer
    @State private var selected: String?
    /// #2695: with `RDTripMapSheet` on, the full-screen map (opened on the tapped point, if any).
    @State private var fullScreen: FullScreen?

    private struct FullScreen: Identifiable { let id = UUID(); let selection: String? }
    private var sheetMap: Bool { LioRedesignFlags.current[.tripMapSheet] }

    private var input: LioTripMapInput { LioTripMapInput(canvas: canvas, language: language) }
    private var byDay: Bool { LioRedesignFlags.current[.placeImages] }

    /// The name of the point with `id` in `canvas`, or nil when there is no such point (or no selection).
    static func name(ofPoint id: String?, in canvas: LioTripCanvas, language: LioLanguage) -> String? {
        guard let id else { return nil }
        return canvas.segments.flatMap(\.days).flatMap(\.points).first { $0.id == id }?.name(language)
    }

    private var selectedName: String? { Self.name(ofPoint: selected, in: canvas, language: language) }

    private var initialDay: Int? {
        let days = canvas.segments.flatMap(\.days)
        return LioTripMapDays.initialDay(dates: days.map(\.date), numbers: days.indices.map { $0 + 1 },
                                         today: LioTripDay(date: .now))
    }

    var body: some View {
        let places = LioTripMapPlaces.from(canvas: canvas)
        VStack(alignment: .leading, spacing: LioTheme.Spacing.sm) {
            if byDay {
                // #2695: with `RDPlaceImages` on, one day at a time, starting on today.
                LioTripMapByDay(input: input, language: language, layer: layer, initialDay: initialDay, selected: $selected, places: places)
            } else {
                LioTripMapView(input: input, language: language, selectedPointID: selected, layer: layer, places: places) { selected = $0 }
            }
            #if os(iOS)
            if sheetMap, !places.isEmpty {
                Button { fullScreen = FullScreen(selection: nil) } label: {
                    Label(language.text("Open the full map", "全屏看地图"), systemImage: "arrow.up.left.and.arrow.down.right")
                }
                .buttonStyle(LioSecondaryButtonStyle())
                .accessibilityIdentifier("lio.trip-canvas.map-full")
            }
            #endif
            if !sheetMap, let selectedName {
                Text(selectedName)
                    .font(.headline).foregroundStyle(LioTheme.ink)
                    .accessibilityIdentifier("lio.trip-canvas.map-selected")
            }
        }
        #if os(iOS)
        .onChange(of: selected) { _, id in
            // With the sheet map, a tapped point opens its card there.
            guard sheetMap, let id else { return }
            fullScreen = FullScreen(selection: id)
            selected = nil
        }
        .fullScreenCover(item: $fullScreen) { item in
            LioTripMapFullScreen(input: input, places: places, language: language,
                                 layer: layer, initialDay: initialDay, initialSelection: item.selection)
                .environment(\.lioMapTemplateID, canvas.source == .template ? canvas.tripID : nil)
        }
        #endif
    }
}

#if os(iOS)
extension LioTripCanvasMapView where Layer == LioMapKitTripLayer {
    init(canvas: LioTripCanvas, language: LioLanguage) {
        self.init(canvas: canvas, language: language, layer: LioMapKitTripLayer())
    }
}
#endif
