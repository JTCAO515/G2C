import SwiftUI

/// #2695: the trip map one day at a time (audit C1, C2). With `RDPlaceImages` on, the day chips filter the map: one
/// day draws only its points and lines and zooms to them; "All" draws every day without leg labels, which only
/// crowd the city centre there. In a day, a leg label is kept only when its line is long enough on screen for the
/// label to sit clear of the two numbered markers at its ends.
extension LioTripMapInput {
    /// Only day `number`, or every day for nil. Unknown days give an empty input.
    func days(only number: Int?) -> LioTripMapInput {
        guard let number else { return self }
        return LioTripMapInput(days: days.filter { $0.number == number })
    }

    /// The same days with no leg labels.
    var withoutLegLabels: LioTripMapInput {
        LioTripMapInput(days: days.map { day in
            Day(number: day.number, colorSlot: day.colorSlot, points: day.points,
                segments: day.segments.map { Segment(fromID: $0.fromID, toID: $0.toID, label: nil) })
        })
    }

    /// A leg's line has to cover this share of the visible span (the larger of its two sides) for its label to
    /// clear the markers: about 110 pt (a 28 pt marker and a "Transit 25 min" capsule) on a 360 pt map.
    static let labelShareOfSpan = 0.3

    /// Leg labels removed where the line between the two points is too short, at the zoom that fits all the
    /// points of the input, for the label to stay off the markers.
    var labelsClearOfMarkers: LioTripMapInput {
        let all = days.flatMap(\.points).compactMap(\.coordinate)
        guard let fit = LioTripMapRegion(covering: all) else { return self }
        let span = max(fit.latitudeSpan, fit.longitudeSpan)
        return LioTripMapInput(days: days.map { day in
            let positions = Dictionary(day.points.compactMap { point in point.coordinate.map { (point.id, $0) } },
                                       uniquingKeysWith: { first, _ in first })
            return Day(number: day.number, colorSlot: day.colorSlot, points: day.points, segments: day.segments.map { leg in
                guard let from = positions[leg.fromID], let to = positions[leg.toID] else { return leg }
                let length = max(abs(from.latitude - to.latitude), abs(from.longitude - to.longitude))
                return length >= span * Self.labelShareOfSpan ? leg : Segment(fromID: leg.fromID, toID: leg.toID, label: nil)
            })
        })
    }

    /// What the map draws for the chosen day (nil: all days).
    func shown(day: Int?) -> LioTripMapInput {
        day == nil ? withoutLegLabels : days(only: day).labelsClearOfMarkers
    }
}

enum LioTripMapDays {
    /// `day` while it still has something on the map (`days`); nil (every day) once it has not.
    static func shown(_ day: Int?, in days: [Int]) -> Int? { day.flatMap { days.contains($0) ? $0 : nil } }

    /// The day the map opens on: the dated day that is today, day 1 before the trip or for an undated trip, and
    /// every day (nil) once every dated day has passed. `dates` are the days' "yyyy-MM-dd" dates in day order.
    static func initialDay(dates: [String?], numbers: [Int], today: LioTripDay) -> Int? {
        guard let first = numbers.first else { return nil }
        let dated = zip(numbers, dates).compactMap { number, text in text.flatMap(LioTripDay.init).map { (number, $0) } }
        if let match = dated.first(where: { $0.1 == today }) { return match.0 }
        if let last = dated.map(\.1).max(), last < today { return nil }
        return first
    }
}

/// #2695: the day chips and the map of the chosen day. It opens on `initialDay` when that day has something on the
/// map, else on every day. With no point on the map at all it is the plain map page (its empty state and list). A chosen
/// day that later has nothing on the map (deleted, or its places lost their locations) falls back to every day.
struct LioTripMapByDay<Layer: LioTripMapLayer>: View {
    let input: LioTripMapInput
    let language: LioLanguage
    let layer: Layer
    var initialDay: Int?
    @Binding var selected: String?
    var places: [LioTripMapPlace] = []
    @State private var day: Int?
    @State private var started = false
    @Environment(\.dynamicTypeSize) private var typeSize

    private var legend: [LioTripMapScene.Legend] { LioTripMapScene(input, language: language).legend }

    /// At accessibility text sizes a leg label is wider than the spacing `labelShareOfSpan` assumes, so none is drawn.
    private func onMap(_ input: LioTripMapInput) -> LioTripMapInput {
        typeSize.isAccessibilitySize ? input.withoutLegLabels : input
    }

    var body: some View {
        let legend = legend
        let days = legend.map(\.dayNumber)
        let shown = LioTripMapDays.shown(day, in: days)
        VStack(alignment: .leading, spacing: LioTheme.Spacing.md) {
            if legend.isEmpty {
                LioTripMapView(input: input, language: language, selectedPointID: selected, layer: layer, places: places) { selected = $0 }
            } else {
                LioTripMapDayPicker(legend: legend, language: language,
                                    selected: Binding(get: { shown }, set: { day = $0; selected = nil }))
                LioTripMapView(input: onMap(input.shown(day: shown)), language: language, selectedPointID: selected, layer: layer,
                               showsLegend: false, places: places) { selected = $0 }
            }
        }
        // Starts on `initialDay` once there is something on the map (the points may arrive after the page opens).
        .task(id: days) {
            guard !started, !days.isEmpty else { return }
            started = true
            day = LioTripMapDays.shown(initialDay, in: days)
        }
    }
}

/// The day chips above the trip map: "All" and one chip per day that has a point on the map, each in its day colour.
struct LioTripMapDayPicker: View {
    let legend: [LioTripMapScene.Legend]
    let language: LioLanguage
    @Binding var selected: Int?
    @Environment(\.colorScheme) private var colorScheme

    var body: some View {
        ScrollView(.horizontal, showsIndicators: false) {
            HStack(spacing: LioTheme.Spacing.xs) {
                chip(nil, title: language.text("All", "全部"), slot: nil)
                ForEach(legend) { entry in
                    chip(entry.dayNumber, title: language.text("Day \(entry.dayNumber)", "第 \(entry.dayNumber) 天"),
                         slot: entry.colorSlot)
                }
            }
            .padding(.vertical, 2)
        }
        .accessibilityIdentifier("lio.tripmap.days")
    }

    private func chip(_ day: Int?, title: String, slot: Int?) -> some View {
        let isSelected = selected == day
        return Button { selected = day } label: {
            HStack(spacing: 6) {
                if let slot {
                    Circle().fill(LioTripMapPalette.color(slot: slot)).frame(width: 10, height: 10).accessibilityHidden(true)
                }
                Text(title).lioTypeface(.meta).foregroundStyle(LioTheme.ink)
            }
            .padding(.horizontal, LioTheme.Spacing.sm).padding(.vertical, 6)
            .frame(minHeight: 36)
            .background(isSelected ? LioTheme.wash(colorScheme) : LioTheme.surface, in: Capsule())
            .overlay(Capsule().stroke(isSelected ? LioTheme.vermilion : LioTheme.hairline, lineWidth: LioTheme.outlineWidth))
            // 44pt touch target around the 36pt chip.
            .frame(minHeight: 44)
            .contentShape(Rectangle())
        }
        .buttonStyle(.plain)
        .accessibilityAddTraits(isSelected ? .isSelected : [])
        .accessibilityIdentifier(day.map { "lio.tripmap.day.\($0)" } ?? "lio.tripmap.day.all")
    }
}
