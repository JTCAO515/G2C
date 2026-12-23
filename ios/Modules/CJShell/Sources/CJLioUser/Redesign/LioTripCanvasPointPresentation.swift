#if os(iOS)
import SwiftUI

private struct LioTripCanvasDraftActionKey: EnvironmentKey {
    static let defaultValue: (@MainActor (String) -> Void)? = nil
}

extension EnvironmentValues {
    var lioTripCanvasDraft: (@MainActor (String) -> Void)? {
        get { self[LioTripCanvasDraftActionKey.self] }
        set { self[LioTripCanvasDraftActionKey.self] = newValue }
    }
}

struct LioTripCanvasPointPresentation: View {
    let point: LioTripCanvas.Point
    let language: LioLanguage
    let thumbnail: Image?
    let stamped: Bool
    @Environment(\.dynamicTypeSize) private var typeSize

    private let thumbnailSize: CGFloat = 44

    var body: some View {
        HStack(alignment: .top, spacing: LioTheme.Spacing.sm) {
            if !typeSize.isAccessibilitySize { clock }
            if let glyph {
                LioGlyphBadge(glyph, size: .regular, tint: glyph == "行" ? .porcelain : .vermilion)
            }
            VStack(alignment: .leading, spacing: LioTheme.Spacing.xxs) {
                if typeSize.isAccessibilitySize { clock }
                HStack(alignment: .center, spacing: LioTheme.Spacing.xs) {
                    let name = point.nameZH.isEmpty ? point.name(language) : point.nameZH
                    Text(name)
                        .lioTypeface(.hanziStop)
                        .foregroundStyle(LioTheme.ink)
                        .fixedSize(horizontal: false, vertical: true)
                    if stamped { LioTripCanvasArrivalSeal(language: language) }
                }
                if language == .english, point.nameEN != point.nameZH, !point.nameEN.isEmpty, !point.nameZH.isEmpty {
                    Text(point.nameEN).lioTypeface(.meta).foregroundStyle(LioTheme.inkSecondary)
                }
                let kind = point.kind.title(language)
                if !kind.isEmpty { Text(kind).lioTypeface(.meta).foregroundStyle(LioTheme.inkSecondary) }
            }
            // #2694: the picture sits at the trailing edge, so names line up whether a row has one or not.
            if let thumbnail {
                Spacer(minLength: 0)
                thumbnail.resizable().scaledToFill()
                    .frame(width: thumbnailSize, height: thumbnailSize)
                    .clipShape(RoundedRectangle(cornerRadius: LioTheme.Radius.small))
                    .contentShape(RoundedRectangle(cornerRadius: LioTheme.Radius.small))
                    .allowsHitTesting(false)
                    .accessibilityHidden(true)
            }
        }
    }

    @ViewBuilder private var clock: some View {
        if let time = point.time {
            Text(time).lioTypeface(.timeMono).foregroundStyle(LioTheme.inkSecondary)
        }
    }

    private var glyph: Character? {
        switch point.kind {
        case .meal: "食"
        case .hotel: "住"
        case .transport: "行"
        case .sight: "游"
        case .freeTime: "娱"
        case .unspecified: nil
        }
    }

    /// Each illustration is an exact subject match from the R1 manifest. Generic food and neighbourhood
    /// illustrations do not stand in for an individual restaurant or stop.
    static func image(for point: LioTripCanvas.Point) -> Image? {
        #if DEBUG
        if ProcessInfo.processInfo.arguments.contains("--lio-trip-canvas-thumbnail-fixture"), point.id == "1a" {
            return LioRedesignAssets.image(id: "fixture.ra1.placeholder")
        }
        #endif
        let id: String
        switch (point.nameZH, point.nameEN) {
        case ("故宫", _), ("故宫博物院", _), (_, "The Palace Museum"), (_, "Forbidden City"): id = "idea.beijing.palace"
        case ("天坛", _), ("天坛公园", _), (_, "Temple of Heaven"): id = "idea.beijing.heaven"
        case ("798艺术区", _), (_, "798 Art District"): id = "idea.beijing.art"
        case ("外滩", _), (_, "The Bund"): id = "idea.shanghai.bund"
        case ("豫园", _), (_, "Yu Garden"): id = "idea.shanghai.garden"
        case ("武康路", _), (_, "Wukang Road"): id = "idea.shanghai.plane"
        case ("陆家嘴", _), (_, "Lujiazui"): id = "idea.shanghai.night"
        case ("陈家祠", _), (_, "Chen Clan Ancestral Hall"): id = "idea.guangzhou.chen"
        case ("沙面", _), (_, "Shamian Island"): id = "idea.guangzhou.shamian"
        case ("广州塔", _), (_, "Canton Tower"): id = "idea.guangzhou.tower"
        default: return nil
        }
        return LioRedesignAssets.image(id: id)
    }
}

struct LioTripCanvasArrivalSeal: View {
    let language: LioLanguage

    var body: some View {
        LioSeal("到此", style: .outline, size: .small, accessibilityLabel: LioTripCanvasCopy.arrived(language))
            .accessibilityIdentifier("lio.trip-canvas.arrived")
    }
}
#endif
