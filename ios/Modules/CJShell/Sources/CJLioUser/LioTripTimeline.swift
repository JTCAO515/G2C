#if os(iOS)
import SwiftUI
import CJRunClient

struct LioTripListCard: View {
    let title: String
    let itinerary: LioItinerary?
    let language: LioLanguage
    var calendar: LioItinerary.CalendarState? = nil
    var dayCount: Int? = nil

    var body: some View {
        HStack(alignment: .top, spacing: 16) {
            VStack(alignment: .leading, spacing: 10) {
                Text(title)
                    .font(LioTheme.display(.title3))
                    .foregroundStyle(LioTheme.ink)
                    .fixedSize(horizontal: false, vertical: true)
                if let itinerary {
                    LioTripCalendarLabel(calendar: itinerary.calendar, language: language)
                    if let first = itinerary.days.first?.date, let last = itinerary.days.last?.date {
                        Text(first == last ? first : "\(first) – \(last)")
                            .font(.subheadline)
                    }
                    let days = itinerary.days.count
                    let stops = itinerary.days.reduce(0) { $0 + $1.stops.count }
                    Text(language.text(englishItineraryCount(days: days, stops: stops), "\(days) 天 · \(stops) 项安排"))
                        .font(.subheadline)
                } else {
                    LioTripCalendarLabel(calendar: calendar, language: language)
                    if let dayCount {
                        Text(language.text(dayCount == 1 ? "1 day" : "\(dayCount) days", "\(dayCount) 天"))
                            .font(.subheadline)
                    }
                }
            }
            Spacer(minLength: 0)
            Image(systemName: "chevron.right")
                .accessibilityHidden(true)
        }
        .foregroundStyle(LioTheme.inkSecondary)
        .padding(20)
        .frame(maxWidth: .infinity, minHeight: 72, alignment: .leading)
        .lioCard(RoundedRectangle(cornerRadius: LioTheme.Radius.card))
        .contentShape(RoundedRectangle(cornerRadius: LioTheme.Radius.card))
    }
}

struct LioTripTimeline: View {
    let itinerary: LioItinerary
    let language: LioLanguage
    @State private var selectedDay: Int?
    @State private var focusedStop: String?
    @State private var mapUnavailable = false
    @State private var selectedTaxiPlace: LioTaxiPlace?
    @Environment(\.lioTaxiEntry) private var taxiEntry
    @ScaledMetric(relativeTo: .footnote) private var numberBadge: CGFloat = 28

    private var taxiPlaces: [LioTaxiPlace] {
        var seen = Set<LioTaxiPlace.ID>()
        return itinerary.days.flatMap { $0.stops.compactMap(\.taxiDestination) }
            .filter { seen.insert($0.id).inserted }
    }
    @Environment(\.accessibilityReduceMotion) private var reduceMotion
    @Environment(\.self) private var environment
    private var ink: Color { Color(LioTheme.ink.resolve(in: environment)) }

    private var day: LioItinerary.Day? {
        itinerary.days.first { $0.number == selectedDay } ?? itinerary.days.first
    }

    var body: some View {
        VStack(alignment: .leading, spacing: 20) {
            LioTripCalendarLabel(calendar: itinerary.calendar, language: language)
            if let day {
                let focusedName = day.stops.first { $0.id == focusedStop }?.name
                if day.stops.contains(where: { $0.point != nil }) {
                    VStack(alignment: .leading, spacing: 8) {
                        LioRouteMap(day: day, focusedStop: focusedStop,
                                    failed: { mapUnavailable = true }, loaded: { mapUnavailable = false })
                            .frame(height: 220)
                            .clipShape(RoundedRectangle(cornerRadius: LioTheme.Radius.card))
                            .accessibilityIdentifier("lio.trip.route-map")
                            .accessibilityLabel(language.text("Trip map", "行程地图"))
                            .accessibilityValue(focusedName ?? "")
                            .accessibilityAddTraits(.isImage)
                        if mapUnavailable {
                            Text(language.text("Map unavailable", "暂时无法显示地图"))
                                .accessibilityIdentifier("lio.trip.route-map.unavailable")
                                .foregroundStyle(LioTheme.inkSecondary)
                        }
                        Text(language.text("Viewing the map sends its area to Apple.", "查看地图时，Apple 会收到地图显示区域。"))
                            .font(.footnote)
                            .foregroundStyle(LioTheme.inkSecondary)
                        Link(destination: URL(string: "https://www.apple.com/legal/internet-services/maps/")!) {
                            RunReadableText(text: language.text("Apple Maps legal information", "Apple 地图法律信息"),
                                            style: .footnote, color: LioTheme.porcelain)
                                .frame(maxWidth: .infinity, minHeight: 44, alignment: .leading)
                                .contentShape(Rectangle())
                        }
                        .lioExternalLink()
                    }
                }
                ScrollView(.horizontal) {
                    HStack(spacing: 8) {
                        ForEach(itinerary.days) { choice in
                            let title = dayTitle(choice, language, calendar: itinerary.calendar)
                            Button {
                                selectedDay = choice.number
                                focusedStop = nil
                                mapUnavailable = false
                            } label: {
                                RunReadableText(text: title, style: .subheadlineSemibold, color: ink)
                                    .fixedSize()
                                    .padding(.horizontal, 16)
                                    .frame(minHeight: 44)
                                    .background(day.number == choice.number ? LioTheme.surfaceSunken : LioTheme.surface,
                                                in: Capsule())
                                    .overlay { Capsule().stroke(LioTheme.hairline, lineWidth: 1) }
                            }
                            .buttonStyle(.plain)
                            .accessibilityLabel(title)
                            .accessibilityAddTraits(day.number == choice.number ? [.isSelected] : [])
                            .accessibilityIdentifier("lio.trip.select-day.\(choice.number)")
                        }
                    }
                    .padding(.vertical, 2)
                }
                .scrollIndicators(.hidden)
                Text(dayTitle(day, language, calendar: itinerary.calendar))
                    .font(LioTheme.display(.title2))
                    .accessibilityAddTraits(.isHeader)
                if day.stops.isEmpty {
                    Text(language.text("No plans for this day yet.", "这一天还没有安排。"))
                        .foregroundStyle(LioTheme.inkSecondary)
                        .accessibilityIdentifier("lio.trip.day.empty")
                }
                VStack(alignment: .leading, spacing: 0) {
                    ForEach(Array(day.stops.enumerated()), id: \.element.id) { index, stop in
                        timelineStop(stop, number: index + 1, last: index == day.stops.count - 1)
                    }
                }
            }
        }
        .foregroundStyle(LioTheme.ink)
        .animation(LioTheme.Motion.animation(LioTheme.Motion.change, reduceMotion: reduceMotion), value: selectedDay)
        .sheet(item: $selectedTaxiPlace) { place in
            if let taxiEntry {
                NavigationStack {
                    LioTaxiView(language: language, service: taxiEntry.service, tripPlaces: taxiPlaces,
                               recentStore: taxiEntry.recentStore, destination: place)
                }
            }
        }
    }

    private func timelineStop(_ stop: LioItinerary.Stop, number: Int, last: Bool) -> some View {
        HStack(alignment: .top, spacing: 12) {
            VStack(spacing: 0) {
                Text("\(number)")
                    .font(.footnote.weight(.semibold))
                    .foregroundStyle(LioTheme.onVermilion)
                    .frame(width: numberBadge, height: numberBadge)
                    .background(LioTheme.vermilion, in: Circle())
                if !last { Rectangle().fill(LioTheme.hairline).frame(width: 1).frame(maxHeight: .infinity) }
            }
            .accessibilityHidden(true)
            VStack(alignment: .leading, spacing: 6) {
                let ending = stop.endingText(language)
                if let start = stop.time {
                    Text(ending.isEmpty ? start : "\(start)–\(ending)")
                        .font(.subheadline)
                        .foregroundStyle(LioTheme.inkSecondary)
                } else if !ending.isEmpty {
                    Text(language.text("Until \(ending)", "至 \(ending)"))
                        .font(.subheadline)
                        .foregroundStyle(LioTheme.inkSecondary)
                }
                if stop.point != nil {
                    Button { focusedStop = stop.id } label: {
                        RunReadableText(text: stop.name, style: .bodyMedium, color: ink)
                            .multilineTextAlignment(.leading)
                            .frame(maxWidth: .infinity, minHeight: 44, alignment: .leading)
                            .contentShape(Rectangle())
                    }
                    .buttonStyle(.plain)
                    .accessibilityIdentifier("lio.trip.focus.\(stop.id)")
                } else {
                    RunReadableText(text: stop.name, style: .bodyMedium, color: ink)
                }
                if stop.fixed == true {
                    Label(language.text("Fixed plan", "固定安排"), systemImage: "lock.fill")
                        .font(.subheadline)
                        .foregroundStyle(LioTheme.jade)
                }
                if let destination = stop.taxiDestination, taxiEntry != nil {
                    Button { selectedTaxiPlace = destination } label: {
                        Label(language.ride("Ride here", "打车去这里"), systemImage: "car")
                            .frame(minHeight: 44)
                    }
                    .accessibilityIdentifier("lio.trip.taxi.\(stop.id)")
                }
            }
            .padding(.bottom, last ? 0 : 24)
        }
        .fixedSize(horizontal: false, vertical: true)
    }
}

#endif
