import SwiftUI

/// #2691: the "today" map on the trip home (JT 12-09: the home is today, the trip and the map). It reads the trip
/// home's own plan and day (`LioTripChecklist.schedule`): today in China, day 1 before the trip, nothing after it.
/// Only stops whose place has a map point are drawn (`LioTripMapInput(plan:)`); a day with none shows no card.
struct LioTodayMap: Equatable, Sendable {
    let dayNumber: Int
    /// False before the trip, or in China when the plan has no day for today (the card then names the day).
    let isToday: Bool
    /// Today's day only, with its stops numbered as in the plan.
    let today: LioTripMapInput
    /// Every day of the plan, for the full-screen map's "whole trip".
    let wholeTrip: LioTripMapInput
    /// #2826: the plan's places for the full-screen map's sheet and place card, numbered as `wholeTrip` numbers them.
    let places: [LioTripMapPlace]
    let placedCount: Int

    init?(list: LioTripChecklist, language: LioLanguage) {
        guard let plan = list.plan, let day = list.schedule.first else { return nil }
        let whole = LioTripMapInput(plan: plan, language: language)
        guard let input = whole.days.first(where: { $0.number == day.number }) else { return nil }
        let placed = input.points.filter { $0.coordinate != nil }.count
        guard placed > 0 else { return nil }
        dayNumber = day.number
        isToday = day.isToday
        today = LioTripMapInput(days: [input])
        wholeTrip = whole
        places = LioTripMapPlaces.from(itinerary: plan.itinerary)
        placedCount = placed
    }

    /// #2826: with the trip map sheet on too (#2695), the card opens the same full-screen map as the trip canvas, on
    /// this day; with only the today map on it keeps its own map page (#2691).
    static func opensSheet(_ flags: LioRedesignFlags = .current) -> Bool {
        flags[.todayMap] && flags[.tripMapSheet]
    }

    func title(_ language: LioLanguage) -> String {
        isToday ? language.text("Today's map", "今天的地图")
            : language.text("Day \(dayNumber) map", "第 \(dayNumber) 天的地图")
    }

    func accessibilityLabel(_ language: LioLanguage) -> String {
        let places = language.text(placedCount == 1 ? "1 place" : "\(placedCount) places", "\(placedCount) 个地点")
        return language.text("\(title(language)), \(places)", "\(title(language))，\(places)")
    }
}

/// Whether the trip home itself is what the traveler sees: nothing pushed, no sheet, no full-screen cover over it.
/// The arrival-day welcome plays only then (`LioTripHeroHeader`). #2871: the today map's full-screen sheet (#2826)
/// covers the home without pushing a page, so it counts too.
enum LioTripHomeVisibility {
    static func isVisible(pushed: Bool, sheet: Bool, medicalCard: Bool, confirmsEnd: Bool, todayMapFullScreen: Bool) -> Bool {
        !pushed && !sheet && !medicalCard && !confirmsEnd && !todayMapFullScreen
    }
}

#if os(iOS)
/// The card under "Now": a small, still map of the day with its numbered stops and the lines between them. The map
/// itself is hidden from VoiceOver and takes no touches; the whole card is one button that opens the full map.
struct LioTodayMapCard: View {
    let map: LioTodayMap
    let language: LioLanguage
    /// #2871: owned by the trip home, so it knows the map covers it (`isHomeVisible`).
    @Binding var fullScreen: Bool
    let open: () -> Void
    @ScaledMetric(relativeTo: .body) private var mapHeight: CGFloat = 168

    var body: some View {
        Button {
            if LioTodayMap.opensSheet() { fullScreen = true } else { open() }
        } label: {
            VStack(alignment: .leading, spacing: LioTheme.Spacing.sm) {
                HStack(alignment: .firstTextBaseline) {
                    Text(map.title(language))
                        .lioTypeface(.cardTitle)
                        .foregroundStyle(LioTheme.ink)
                    Spacer(minLength: LioTheme.Spacing.sm)
                    Image(systemName: "arrow.up.left.and.arrow.down.right")
                        .font(.subheadline)
                        .foregroundStyle(LioTheme.inkSecondary)
                }
                let height = min(mapHeight, 240)
                LioTripMapSnapshotView(
                    scene: LioTripMapScene(map.today, language: language),
                    defaultHeight: height
                )
                .frame(height: height)
                .clipShape(RoundedRectangle(cornerRadius: LioTheme.Radius.small))
                .allowsHitTesting(false)
                .accessibilityHidden(true)
            }
            .padding(LioTheme.Spacing.md)
            .frame(maxWidth: .infinity, alignment: .leading)
            .contentShape(Rectangle())
            .lioCard(RoundedRectangle(cornerRadius: LioTheme.Radius.card))
        }
        .buttonStyle(.plain)
        .accessibilityElement(children: .ignore)
        .accessibilityLabel(map.accessibilityLabel(language))
        .accessibilityAddTraits(.isButton)
        .accessibilityIdentifier("lio.trip-home.today-map")
        .fullScreenCover(isPresented: $fullScreen) {
            LioTripMapFullScreen(input: map.wholeTrip, places: map.places, language: language,
                                 layer: LioMapKitTripLayer(), initialDay: map.dayNumber)
        }
    }
}

/// The full map the card opens: the day first, the whole trip one tap away; a tapped stop is named under the map.
struct LioTodayMapScreen: View {
    let map: LioTodayMap
    let language: LioLanguage
    @State private var wholeTrip = false
    @State private var selected: String?

    private var input: LioTripMapInput { wholeTrip ? map.wholeTrip : map.today }

    private var selectedName: String? {
        guard let selected else { return nil }
        return input.days.flatMap(\.points).first { $0.id == selected }?.name
    }

    var body: some View {
        ScrollView {
            VStack(alignment: .leading, spacing: LioTheme.Spacing.md) {
                Picker(language.text("Show", "显示"), selection: $wholeTrip) {
                    Text(map.isToday ? language.text("Today", "今天") : language.text("Day \(map.dayNumber)", "第 \(map.dayNumber) 天"))
                        .tag(false)
                    Text(language.text("Whole trip", "整趟行程")).tag(true)
                }
                .pickerStyle(.segmented)
                .accessibilityIdentifier("lio.today-map.days")
                LioTripMapView(input: input, language: language, selectedPointID: selected, layer: LioMapKitTripLayer(),
                               mapHeight: 460, places: map.places) { selected = $0 }
                if let selectedName {
                    Text(selectedName)
                        .lioTypeface(.cardTitle).foregroundStyle(LioTheme.ink)
                        .accessibilityIdentifier("lio.today-map.selected")
                }
            }
            .padding(LioTheme.Spacing.md)
        }
        .onChange(of: wholeTrip) { selected = nil }
        .lioPage()
        .lioNavigationBarBackground()
        .navigationTitle(map.title(language))
        .navigationBarTitleDisplayMode(.inline)
    }
}
#endif

#if DEBUG
extension LioTodayMap {
    /// `--lio-today-map-fixture`: the preview plan with Beijing map points, as a matched popular route would have.
    static var previewRequested: Bool { ProcessInfo.processInfo.arguments.contains("--lio-today-map-fixture") }

    static func previewPlan(_ plan: LioPlanSummary) -> LioPlanSummary {
        let points: [String: (Double, Double)] = [
            "1a": (39.9147, 116.4109), "2a": (39.9163, 116.3972), "2b": (39.9254, 116.3967), "2c": (39.9372, 116.4033),
            "3a": (40.4319, 116.5704), "4a": (39.9051, 116.4013), "4b": (39.8822, 116.4066), "5a": (39.9999, 116.2755),
        ]
        let itinerary = plan.itinerary
        let days = itinerary.days.map { day in
            LioRichItinerary.Day(number: day.number, date: day.date, theme: day.theme, area: day.area, stops: day.stops.map { stop in
                let point = points[stop.id].map { LioItinerary.Point(latitude: $0.0, longitude: $0.1) }
                return LioRichItinerary.Stop(id: stop.id, kind: stop.kind, text: stop.text, time: stop.time,
                                             place: .init(nameZH: stop.place.nameZH, nameEN: stop.place.nameEN,
                                                          address: stop.place.address, matched: point != nil, point: point),
                                             note: stop.note, tip: stop.tip, fixed: stop.fixed)
            }, legs: day.legs)
        }
        return LioPlanSummary(tripID: plan.tripID, tripVersion: plan.tripVersion, source: plan.source, startDate: plan.startDate,
                              itinerary: LioRichItinerary(title: itinerary.title, undated: itinerary.undated, days: days,
                                                          lodgingArea: itinerary.lodgingArea, hotels: itinerary.hotels))
    }
}
#endif
