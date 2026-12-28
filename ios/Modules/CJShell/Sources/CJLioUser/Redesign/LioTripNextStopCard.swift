#if os(iOS)
import SwiftUI

struct LioTripNextStopCard: View {
    let next: LioTripStopRef
    let list: LioTripChecklist
    let day: Int
    let now: Date
    let timeZone: TimeZone
    let showCards: Bool
    let language: LioLanguage
    let seeToday: () -> Void
    @State private var showsDriver = false

    var body: some View {
        let route = LioTripNextStopRoute(next: next, list: list, day: day)
        let driver = showCards ? route.stop.flatMap { LioTripPublicShowCardSanitizer.makeNextStopDriverContent(stop: $0) } : nil
        VStack(alignment: .leading, spacing: LioTheme.Spacing.sm) {
            Text(LioTripNowCopy.kicker(time: next.time,
                                      departureIn: route.departureIn(time: next.time, now: now, timeZone: timeZone),
                                      language: language))
                .lioTypeface(.kicker)
                .foregroundStyle(LioTheme.inkSecondary)
                .accessibilityAddTraits(.isHeader)
            // #2692: Chinese name in the display face on top, English under it; an English-only name is not set in Song.
            let names = LioTripHomeTypeRoles.nextStopNames(next, placeZH: route.stop?.place.nameZH,
                                                           placeEN: route.stop?.place.nameEN, language: language)
            Text(names.title)
                .lioTypeface(LioTripHomeTypeRoles.nextStop(names.title), text: names.title)
                .dynamicTypeSize(...DynamicTypeSize.large)
                .foregroundStyle(LioTheme.ink)
                .fixedSize(horizontal: false, vertical: true)
            if let name = names.subtitle {
                Text(name).lioTypeface(.secondary).foregroundStyle(LioTheme.inkSecondary)
            }
            if let leg = route.leg, leg.estimate != nil {
                HStack(spacing: LioTheme.Spacing.xs) {
                    LioGlyphBadge("行", size: .regular, tint: .porcelain)
                    Text(leg.description(language)).lioTypeface(.secondary).foregroundStyle(LioTheme.inkSecondary)
                }
            }
            if driver != nil {
                Button(LioTripNowCopy.driver(language)) { showsDriver = true }
                    .buttonStyle(LioPrimaryButtonStyle())
                    .accessibilityIdentifier("lio.trip-home.now.next-driver")
            }
            Button(LioTripNowCopy.today(language), action: seeToday)
                .buttonStyle(LioSecondaryButtonStyle())
                .accessibilityIdentifier("lio.trip-home.now.today")
        }
        .fullScreenCover(isPresented: $showsDriver) {
            if let driver {
                LioShowCardSheet(language: language, content: driver, title: LioTripNowCopy.driver(language),
                                 identifierPrefix: "lio.trip-home.now.next-driver-card")
            } else {
                LioTripSafeShowCardFallbackSheet(language: language)
            }
        }
    }
}

/// Display-only metadata from the same saved day the existing checklist selected.
private struct LioTripNextStopRoute {
    let stop: LioRichItinerary.Stop?
    let leg: LioRichItinerary.Leg?

    init(next: LioTripStopRef, list: LioTripChecklist, day: Int) {
        guard let selected = LioTripChecklist.planDay(list.plan, number: day, today: list.today, arrival: list.arrival),
              let item = selected.items.first(where: { $0.label == next.name && $0.labelEN == next.nameEN && $0.startTime == next.time }),
              let itineraryDay = list.plan?.itinerary.days.first(where: { $0.number == selected.number && $0.date == selected.date }),
              let index = itineraryDay.stops.firstIndex(where: { $0.id == item.id }) else {
            stop = nil
            leg = nil
            return
        }
        stop = itineraryDay.stops[index]
        leg = index > 0 ? itineraryDay.leg(after: index - 1) : nil
    }

    func departureIn(time: String?, now: Date, timeZone: TimeZone) -> Int? {
        guard let estimate = leg?.estimate, let time else { return nil }
        let fields = time.split(separator: ":", omittingEmptySubsequences: false)
        guard fields.count >= 2, let hour = Int(fields[0]), let minute = Int(fields[1]),
              (0..<24).contains(hour), (0..<60).contains(minute) else { return nil }
        let clock = LioTripDay.gregorian(timeZone).dateComponents([.hour, .minute], from: now)
        guard let currentHour = clock.hour, let currentMinute = clock.minute else { return nil }
        let minutesUntilStop = Double(hour * 60 + minute - currentHour * 60 - currentMinute)
        return minutesUntilStop > estimate.seconds / 60 ? Int(minutesUntilStop - ceil(estimate.seconds / 60)) : 0
    }
}
#endif
