#if os(iOS)
import SwiftUI

/// Renders stops from a received day. Animation is requested only by a day-specific progress signal.
struct LioChatTripStops: View {
    let day: LioRichItinerary.Day
    let language: LioLanguage
    var arriving = false

    var body: some View {
        let stops = Array(day.stops.prefix(4))
        VStack(alignment: .leading, spacing: LioTheme.Spacing.xs) {
            ForEach(Array(stops.enumerated()), id: \.element.id) { index, stop in
                row(stop)
                    .lioUnroll(index: index, total: stops.count, active: arriving)
            }
        }
        .padding(.leading, LioTheme.Spacing.sm)
        .overlay(alignment: .leading) {
            Capsule()
                .fill(LioTheme.hairline)
                .frame(width: LioTheme.outlineWidth)
                .lioUnroll(index: 0, total: stops.count, element: .line, active: arriving)
                .accessibilityHidden(true)
        }
    }

    private func row(_ stop: LioRichItinerary.Stop) -> some View {
        HStack(alignment: .firstTextBaseline, spacing: LioTheme.Spacing.xs) {
            if let time = stop.time {
                Text(verbatim: time)
                    .lioTypeface(.timeMono)
                    .foregroundStyle(LioTheme.inkSecondary)
            }
            if let glyph = glyph(for: stop.kind) {
                LioGlyphBadge(glyph, size: .compact)
            }
            VStack(alignment: .leading, spacing: LioTheme.Spacing.xxs) {
                Text(verbatim: stop.place.nameZH)
                    .lioTypeface(.hanziStop)
                    .foregroundStyle(LioTheme.ink)
                if language == .english, stop.place.nameEN != stop.place.nameZH {
                    Text(verbatim: stop.place.nameEN)
                        .lioTypeface(.meta)
                        .foregroundStyle(LioTheme.inkSecondary)
                }
            }
        }
        .accessibilityElement(children: .combine)
    }

    private func glyph(for kind: LioRichItinerary.Kind) -> Character? {
        switch kind {
        case .sight: "游"
        case .meal: "食"
        case .hotel: "住"
        case .transport: "行"
        case .freeTime: "娱"
        case .unspecified: nil
        }
    }
}
#endif
