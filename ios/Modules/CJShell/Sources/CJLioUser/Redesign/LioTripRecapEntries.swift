#if os(iOS)
import SwiftUI

struct LioTodaysPageEntry: View {
    let language: LioLanguage
    let checklist: LioTripChecklist
    let now: Date
    let timeZone: TimeZone
    @Environment(\.lioPassportStamps) private var passport
    @State private var page: LioTodaysPageData?

    var body: some View {
        if LioTodaysPageData.isAvailable(phase: checklist.phase, at: now, in: timeZone) {
            Button {
                page = LioTodaysPageData(checklist: checklist, at: now, in: timeZone,
                                         arrivals: LioRecapArrivals.read(passport))
            } label: {
                Label(language.text("Today's page", "今天的一页"), systemImage: "doc.richtext")
                    .lioTypeface(.cardTitle)
                    .frame(minHeight: 44)
            }
            .buttonStyle(LioSecondaryButtonStyle())
            .accessibilityIdentifier("lio.trip-home.today-page")
            .sheet(item: $page) { LioTodaysPageView(page: $0, language: language) }
        }
    }
}

struct LioTripRecapEntry: View {
    let language: LioLanguage
    let checklist: LioTripChecklist
    let timeZone: TimeZone
    let ticks: LioTripTicks
    @Environment(\.lioPassportStamps) private var passport
    @State private var recap: LioTripRecapData?

    var body: some View {
        Button {
            recap = LioTripRecapData(checklist: checklist, timeZone: timeZone,
                                    arrivals: LioRecapArrivals.read(passport), ticks: ticks)
        } label: {
            Text(language.text("Look back", "看看这趟旅行"))
                .multilineTextAlignment(.center)
        }
        .buttonStyle(LioPrimaryButtonStyle())
        .accessibilityIdentifier("lio.trip-home.recap")
        .fullScreenCover(item: $recap) { LioTripRecapView(data: $0, language: language) }
    }
}

@MainActor private enum LioRecapArrivals {
    static func read(_ passport: LioPassportStamps?) -> [LioPassportStamps.Stamp]? {
        #if DEBUG
        if LioTripHomePreview.requested, [.evening, .ended].contains(LioTripHomePreview.scene) {
            let place = LioPassportPlaces.placeKey(city: "beijing", nameZH: "景山公园", nameEN: "Jingshan Park")
            if let place {
                return [.init(placeKey: place, city: "beijing",
                              arrivedAt: LioTripHomePreview.now(.evening).addingTimeInterval(-3600))]
            }
        }
        #endif
        // An unavailable passport yields no visit claims. The recap still uses the trip and its own ticks.
        guard let passport else { return [] }
        do { return try passport.load() } catch { return nil }
    }
}
#endif
