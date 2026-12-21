import Foundation

struct LioStaySelection {
    enum Panel: CaseIterable { case city, budget, sort, filters }
    var panel: Panel?
    var filter = LioStayFilter()
    var byName = false
    var recommendedOnly = false
    var keyword = ""

    mutating func selectCity(_ city: String?) {
        filter.city = city
        panel = nil
    }

    var searchTerm: String { keyword.trimmingCharacters(in: .whitespacesAndNewlines) }

    func recommended(_ entry: LioPlaceCatalog.Entry) -> Bool {
        !entry.isDevelopment && entry.extras.isMainTier && entry.extras.acceptsForeigners == true
    }

    @MainActor func results(in catalog: LioPlaceCatalog, language: LioLanguage,
                            content: LioAppContent?) -> [LioPlaceCatalog.Entry] {
        let matches = results(in: catalog, language: language)
        guard !byName, let content else { return matches }
        return content.smartOrder(matches)
    }

    func results(in catalog: LioPlaceCatalog, language: LioLanguage) -> [LioPlaceCatalog.Entry] {
        let term = searchTerm
        let matches = filter.apply(to: catalog).filter { entry in
            let place = entry.place
            return (!recommendedOnly || recommended(entry))
                && (term.isEmpty || place.nameZH.localizedStandardContains(term)
                    || place.nameEN.localizedStandardContains(term))
        }
        guard byName else { return matches }
        return matches.sorted {
            $0.place.name(language).localizedStandardCompare($1.place.name(language)) == .orderedAscending
        }
    }
}

/// China-local calendar days. Rate presentation has identity only for this stay.
struct LioStayWindow {
    // Re-selecting an earlier interval must not restore that interval’s old presentation.
    private(set) var rateIdentity = UUID()
    private(set) var arrival: Date
    private(set) var departure: Date
    private static let calendar = LioHotelSearch.calendar

    init(today: Date = .now) {
        arrival = Self.calendar.startOfDay(for: today)
        departure = Self.calendar.date(byAdding: .day, value: 1, to: arrival)!
    }

    var departureRange: ClosedRange<Date> {
        let first = Self.calendar.date(byAdding: .day, value: 1, to: arrival)!
        let last = Self.calendar.date(byAdding: .day, value: LioHotelQuery.maximumNights, to: arrival)!
        return first...last
    }

    mutating func checkIn(_ date: Date) {
        let day = Self.calendar.startOfDay(for: date)
        guard day != arrival else { return }
        arrival = day
        rateIdentity = UUID()
        if !departureRange.contains(departure) { departure = departureRange.lowerBound }
    }

    mutating func checkOut(_ date: Date) {
        let day = Self.calendar.startOfDay(for: date)
        guard day != departure else { return }
        departure = day
        rateIdentity = UUID()
    }
}
