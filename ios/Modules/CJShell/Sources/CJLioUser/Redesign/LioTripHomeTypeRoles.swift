import SwiftUI

/// #2692: the type roles the trip home's "Now" card and day-by-day rows use with `RDTripHome` on (spec 7.9).
enum LioTripHomeTypeRoles {
    /// True when `text` has a Chinese character: then it is set in the display face, else in the English roles.
    static func hasHanzi(_ text: String) -> Bool {
        text.unicodeScalars.contains { scalar in
            switch scalar.value {
            case 0x3400...0x4DBF, 0x4E00...0x9FFF, 0xF900...0xFAFF, 0x20000...0x2FA1F, 0x30000...0x323AF: true
            default: false
            }
        }
    }

    /// The title of a "Now" card state other than the next stop: `hanziTitle` for Chinese, `cardTitle` for English.
    static func nowTitle(_ text: String) -> LioTheme.Typeface { hasHanzi(text) ? .hanziTitle : .cardTitle }

    /// The next stop's big name: `hanziHero` for a Chinese name, `displayEN` (no Song face) for an English-only one.
    static func nextStop(_ name: String) -> LioTheme.Typeface { hasHanzi(name) ? .hanziHero : .displayEN }

    /// The next stop's names: the Chinese name on top (the stored label, else the place's Chinese name) with the
    /// English one under it in the English interface; with no Chinese name, the English name alone.
    static func nextStopNames(_ next: LioTripStopRef, placeZH: String?, placeEN: String?,
                              language: LioLanguage) -> (title: String, subtitle: String?) {
        let chinese = [next.name, placeZH ?? ""].first(where: hasHanzi)
        guard let chinese else { return (next.name, nil) }
        guard language == .english else { return (chinese, nil) }
        let english = [next.nameEN ?? "", next.name, placeEN ?? ""].first { !$0.isEmpty && !hasHanzi($0) }
        return (chinese, english)
    }

    /// The canvas points of plan day `number`, so the day-by-day rows use the trip canvas's row (time, kind glyph,
    /// name, English meta). Nil when the plan has no such day or its stops do not line up with `stops`; the home then
    /// keeps its plain rows.
    static func points(plan: LioPlanSummary, number: Int, stops: [LioTripStopRef]) -> [LioTripCanvas.Point]? {
        guard let index = plan.itinerary.days.firstIndex(where: { $0.number == number }) else { return nil }
        let days = LioTripCanvas(plan: plan).days
        // The canvas keeps the itinerary's days in order (up to its cap), so the same index is the same day.
        guard index < days.count else { return nil }
        let points = days[index].points
        return points.count == stops.count ? points : nil
    }
}

#if os(iOS)
/// One day's stops on the trip home in the trip canvas's row, at most `limit` of them.
struct LioTripHomeScheduleRows: View {
    let points: [LioTripCanvas.Point]
    let limit: Int
    let language: LioLanguage

    var body: some View {
        ForEach(points.prefix(limit)) { point in
            LioTripCanvasPointPresentation(point: point, language: language, thumbnail: nil, stamped: false)
                .accessibilityElement(children: .combine)
        }
    }
}
#endif
