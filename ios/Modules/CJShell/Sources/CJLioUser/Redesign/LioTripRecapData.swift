import Foundation

struct LioRecapPlace: Equatable, Sendable {
    let name: LioTripText
    let visited: Bool

    func displayName(_ language: LioLanguage) -> String {
        let text = name.text(language)
        return text.isEmpty ? (name.zh.isEmpty ? name.en : name.zh) : text
    }
}

struct LioTodaysPageData: Equatable, Identifiable, Sendable {
    static let firstHour = 20
    static let maximumPlaces = 3

    let date: LioTripDay
    let day: Int
    let places: [LioRecapPlace]
    let stamps: Int
    let stampsUnavailable: Bool

    var id: LioTripDay { date }

    static func isAvailable(phase: LioTripPhase, at date: Date, in timeZone: TimeZone) -> Bool {
        dayNumber(phase) != nil && LioTripDay.gregorian(timeZone).component(.hour, from: date) >= firstHour
    }

    private static func dayNumber(_ phase: LioTripPhase) -> Int? {
        switch phase {
        case .inChina(let day), .departureDay(let day): day
        case .beforeTrip, .arrivalDay, .ended: nil
        }
    }

    init?(checklist: LioTripChecklist, at now: Date, in timeZone: TimeZone, arrivals: [LioPassportStamps.Stamp]?) {
        guard Self.isAvailable(phase: checklist.phase, at: now, in: timeZone),
              let day = Self.dayNumber(checklist.phase) else { return nil }
        self.day = day
        date = checklist.today
        stampsUnavailable = arrivals == nil
        let madeToday = (arrivals ?? []).filter { LioTripDay(date: $0.arrivedAt, timeZone: timeZone) == checklist.today }
        stamps = madeToday.count
        let richDay = checklist.schedule.first(where: \.isToday).flatMap { scheduled in
            checklist.plan?.itinerary.days.first { $0.number == scheduled.number }
        }
        let visited = LioRecapLocations.visited(arrivals: madeToday)
        let planned = LioRecapLocations.planned(in: richDay?.stops ?? [])
        var seen = Set<String>()
        places = Array((visited + planned).filter { seen.insert($0.name.zh.isEmpty ? $0.name.en : $0.name.zh).inserted }
            .prefix(Self.maximumPlaces))
    }
}

struct LioTripRecapData: Equatable, Identifiable, Sendable {
    enum Page: String, Equatable, Identifiable, Sendable {
        case cover, overview, visited, stamps, checkmarks, fromLio, export
        var id: Self { self }

        func title(_ language: LioLanguage) -> String {
            switch self {
            case .cover: language.text("Your China trip", "这趟中国之行")
            case .overview: language.text("The trip in numbers", "这趟旅行的数字")
            case .visited: language.text("Places you marked as visited", "你标记到过的地方")
            case .stamps: language.text("Stamps collected", "这趟集到的章")
            case .checkmarks: language.text("Things you checked off", "你勾完的事")
            case .fromLio: language.text("A word from Lio", "Lio 想说")
            case .export: language.text("Keep a page of your trip", "留一页旅行回忆")
            }
        }
    }

    let dates: ClosedRange<LioTripDay>
    let places: [LioRecapPlace]
    let stampCount: Int
    let stampsUnavailable: Bool
    let recordedCityCount: Int
    let checkedOff: Int

    var id: LioTripDay { dates.lowerBound }

    var dayCount: Int { dates.lowerBound.days(until: dates.upperBound) + 1 }

    var pages: [Page] {
        var pages: [Page] = [.cover, .overview]
        if !places.isEmpty { pages.append(.visited) }
        if stampCount > 0 { pages.append(.stamps) }
        if checkedOff > 0 { pages.append(.checkmarks) }
        pages += [.fromLio, .export]
        return pages
    }

    init?(checklist: LioTripChecklist, timeZone: TimeZone, arrivals: [LioPassportStamps.Stamp]?, ticks: LioTripTicks) {
        guard checklist.phase == .ended, let first = checklist.arrival, let last = checklist.lastDay else { return nil }
        dates = first...last
        stampsUnavailable = arrivals == nil
        let tripArrivals = (arrivals ?? []).filter { (first...last).contains(LioTripDay(date: $0.arrivedAt, timeZone: timeZone)) }
        stampCount = tripArrivals.count
        recordedCityCount = Set(tripArrivals.map(\.city)).count
        places = LioRecapLocations.visited(arrivals: tripArrivals)
        // The trip-home store retires these ticks with the trip. Its existing completed-arrival rows use separate keys.
        let arrivalCheckmarks = checklist.tasks.filter { $0.done == .followsArrival }.map(\.key)
        checkedOff = Set(ticks.done.keys).union(arrivalCheckmarks).count
    }
}

private enum LioRecapLocations {
    static func planned(in stops: [LioRichItinerary.Stop]) -> [LioRecapPlace] {
        stops.compactMap { stop in
            guard stop.kind != .hotel && stop.kind != .transport else { return nil }
            let place = stop.place
            if place.matched, !place.nameZH.isEmpty || !place.nameEN.isEmpty {
                return LioRecapPlace(name: .init(en: place.nameEN, zh: place.nameZH), visited: false)
            }
            // Older plans store the traveller's text as an unmatched label. Only use an exact,
            // unique bundled route match, and render that route's names instead of the label.
            let matches = LioPassportPlaces.cities.compactMap { city in
                let key = LioPassportPlaces.placeKey(city: city.id, nameZH: place.nameZH, nameEN: place.nameEN)
                return city.stops.first { $0.id == key }
            }
            guard matches.count == 1, let publicStop = matches.first else { return nil }
            return LioRecapPlace(name: .init(en: publicStop.nameEN, zh: publicStop.nameZH), visited: false)
        }
    }

    static func visited(arrivals: [LioPassportStamps.Stamp]) -> [LioRecapPlace] {
        arrivals.compactMap { stamp in
            let place = LioPassportPlaces.cities.first { $0.id == stamp.city }?.stops.first { $0.id == stamp.placeKey }
            if let place {
                return LioRecapPlace(name: .init(en: place.nameEN, zh: place.nameZH), visited: true)
            }
            let libraryPrefix = "place:"
            let places = LioPlaceRepository.bundled
            guard stamp.placeKey.hasPrefix(libraryPrefix),
                  let known = places.place(id: String(stamp.placeKey.dropFirst(libraryPrefix.count))),
                  known.city == stamp.city, known.category != .hotel, known.category != .hub,
                  !places.isDevelopmentData(known) else { return nil }
            return LioRecapPlace(name: .init(en: known.nameEN, zh: known.nameZH), visited: true)
        }
    }
}
