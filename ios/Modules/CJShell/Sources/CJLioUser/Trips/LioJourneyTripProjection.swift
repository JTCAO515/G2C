import CJTripClient
import Foundation

/// Resolves any city label, area, or plan title to a stable catalog city id (`shanghai`, `beijing`, ...).
/// Never fabricates a city when no known city matches.
enum LioTripsCityResolver {
    private static let streetSuffixesZH = ["路", "街", "道", "巷", "弄", "大道", "广场", "东路", "西路", "南路", "北路", "中路"]

    /// Extracts a city strictly from an address string using administrative prefix parsing first,
    /// so street names like "广州市越秀区北京路88号" resolve to `guangzhou` and "南京市鼓楼区上海路10号"
    /// resolve to `nanjing` instead of being hijacked by the street name (P1-1).
    static func cityID(fromAddress address: String?) -> String? {
        guard let raw = address?.trimmingCharacters(in: .whitespacesAndNewlines), !raw.isEmpty else {
            return nil
        }
        if let extracted = LioNearbyCityParser.extractCity(fromAddress: raw) {
            return extracted
        }
        if let taxiCity = LioTaxiCity.named(in: raw) {
            return taxiCity.rawValue
        }
        return nil
    }

    static func cityID(from text: String?) -> String? {
        guard let raw = text?.trimmingCharacters(in: .whitespacesAndNewlines), !raw.isEmpty else {
            return nil
        }
        let lower = raw.lowercased()
        // Direct id match against metro / picks catalog.
        if let city = LioMetroCity.allCases.first(where: { $0.id == lower }) {
            return city.id
        }
        if LioPicksCatalog.hasKnownCity(lower) {
            return lower
        }
        // Exact EN / ZH name match (with common "市" suffix stripped).
        let trimmedZH = raw.hasSuffix("市") && raw.count > 1 ? String(raw.dropLast()) : raw
        if let city = LioMetroCity.allCases.first(where: {
            $0.nameEN.lowercased() == lower || $0.nameZH == raw || $0.nameZH == trimmedZH
        }) {
            return city.id
        }
        // Administrative address prefix takes strict precedence over substring matching (P1-1).
        if let fromAdminAddress = LioNearbyCityParser.extractCity(fromAddress: raw) {
            return fromAdminAddress
        }
        // Composite titles like "Arrival in Shanghai" or "北京五日": ignore street names (e.g. "北京路",
        // "Shanghai Rd") and choose the earliest non-street match in the text rather than enum order.
        var bestMatch: (index: String.Index, id: String)?
        for city in LioMetroCity.allCases {
            if let range = firstNonStreetZHMatch(of: city.nameZH, in: raw) {
                if bestMatch == nil || range.lowerBound < bestMatch!.index {
                    bestMatch = (range.lowerBound, city.id)
                }
            }
            let escaped = NSRegularExpression.escapedPattern(for: city.nameEN.lowercased())
            let pattern = "\\b" + escaped + "\\b(?!\\s*(?:road|rd\\.?|street|st\\.?|avenue|ave\\.?|boulevard|blvd\\.?|lane|ln\\.?|way)\\b)"
            if let range = lower.range(of: pattern, options: .regularExpression) {
                if bestMatch == nil || range.lowerBound < bestMatch!.index {
                    bestMatch = (range.lowerBound, city.id)
                }
            }
        }
        return bestMatch?.id
    }

    private static func firstNonStreetZHMatch(of cityZH: String, in raw: String) -> Range<String.Index>? {
        var searchStart = raw.startIndex
        while searchStart < raw.endIndex,
              let range = raw.range(of: cityZH, range: searchStart..<raw.endIndex) {
            let tail = raw[range.upperBound...]
            let isStreetName = streetSuffixesZH.contains(where: { tail.hasPrefix($0) })
            if !isStreetName { return range }
            searchStart = range.upperBound
        }
        return nil
    }

    static func picksCityID(from text: String?) -> String? {
        guard let id = cityID(from: text), LioPicksCatalog.hasKnownCity(id) else { return nil }
        return id
    }

    static func displayName(for cityID: String?, fallback: String? = nil, language: LioLanguage) -> String? {
        if let cityID, let metro = LioMetroCity.named(cityID) {
            return metro.name(in: language)
        }
        if let cityID, let picksCity = LioPicksCatalog.city(id: cityID) {
            return language == .chinese ? picksCity.zh : picksCity.en
        }
        guard let trimmed = fallback?.trimmingCharacters(in: .whitespacesAndNewlines), !trimmed.isEmpty else {
            return nil
        }
        return trimmed
    }
}

/// Straight-line distance helper between two valid GCJ-02 coordinates.
/// Never invents driving durations: when a real route leg estimate exists, callers prefer that leg.
enum LioTripsDistanceEstimate {
    struct CoordinatePair: Equatable, Sendable {
        let fromLat: Double
        let fromLon: Double
        let toLat: Double
        let toLon: Double
    }

    static func isValid(lat: Double, lon: Double) -> Bool {
        lat.isFinite && lon.isFinite && (-90...90).contains(lat) && (-180...180).contains(lon)
    }

    static func straightLineKilometres(from: LioTaxiPlace.Coordinate?, to: LioTripCanvas.Coordinate?) -> Double? {
        guard let from, let to,
              from.referenceSystem == .gcj02,
              isValid(lat: from.latitude, lon: from.longitude),
              to.isValid else {
            return nil
        }
        return haversineKM(lat1: from.latitude, lon1: from.longitude, lat2: to.latitude, lon2: to.longitude)
    }

    static func straightLineKilometres(from: LioTaxiPlace.Coordinate?, to: LioItinerary.Point?) -> Double? {
        guard let to else { return nil }
        return straightLineKilometres(
            from: from,
            to: LioTripCanvas.Coordinate(latitude: to.latitude, longitude: to.longitude)
        )
    }

    static func haversineKM(lat1: Double, lon1: Double, lat2: Double, lon2: Double) -> Double {
        let earthRadiusKM = 6_371.0
        let dLat = (lat2 - lat1) * .pi / 180
        let dLon = (lon2 - lon1) * .pi / 180
        let rLat1 = lat1 * .pi / 180
        let rLat2 = lat2 * .pi / 180
        let a = sin(dLat / 2) * sin(dLat / 2)
            + cos(rLat1) * cos(rLat2) * sin(dLon / 2) * sin(dLon / 2)
        let c = 2 * atan2(sqrt(a), sqrt(max(0, 1 - a)))
        return earthRadiusKM * c
    }

    /// Honest distance label relative to the confirmed stay hotel (never claims driving minutes).
    static func fromHotelLabel(kilometres: Double, language: LioLanguage) -> String? {
        guard kilometres.isFinite, kilometres >= 0 else { return nil }
        if kilometres < 0.2 {
            return LioTripLocaleCopy.pick(
                language,
                en: "Near your hotel",
                zh: "就在酒店附近",
                fr: "Près de votre hôtel",
                ja: "ホテルのすぐ近く",
                ru: "Рядом с отелем",
                es: "Cerca de tu hotel",
                ko: "호텔 바로 근처",
                de: "In Hotelnähe"
            )
        }
        let rounded: String
        if kilometres < 10 {
            rounded = String(format: "%.1f", locale: Locale(identifier: "en_US_POSIX"), kilometres)
        } else {
            rounded = String(Int(kilometres.rounded()))
        }
        return LioTripLocaleCopy.pick(
            language,
            en: "~\(rounded) km straight-line from your hotel",
            zh: "距酒店直线约 \(rounded) 公里",
            fr: "~\(rounded) km à vol d’oiseau de l’hôtel",
            ja: "ホテルから直線で約 \(rounded) km",
            ru: "~\(rounded) км по прямой от отеля",
            es: "~\(rounded) km en línea recta de tu hotel",
            ko: "호텔에서 직선 약 \(rounded)km",
            de: "ca. \(rounded) km Luftlinie vom Hotel"
        )
    }
}

/// Accommodation resolved for a city inside Itinerary.
/// Strictly distinguishes confirmed user-reported `fixed_items` booking claims (never written to `structured.4`),
/// the account's confirmed stay hotel (`LioStayHotel` with optional stable `placeID`),
/// and unconfirmed plan lodging notes.
struct LioTripsHotelMatch: Equatable, Sendable {
    enum Source: Equatable, Sendable {
        case fixedItem(bookingStatus: LioTripsBookingClaim)
        case savedStayHotel
        case itinerarySuggestion
    }

    let id: String
    let placeID: String?
    let name: String
    let nameZH: String?
    let nameEN: String?
    let addressZH: String?
    let addressEN: String?
    let coordinate: LioTaxiPlace.Coordinate?
    let source: Source

    var isConfirmedBooking: Bool {
        if case .fixedItem(.booked) = source { return true }
        return false
    }

    var bookingStatus: LioTripsBookingClaim? {
        if case .fixedItem(let claim) = source { return claim }
        return nil
    }

    var canShowDriverCard: Bool {
        guard let zh = nameZH, !zh.isEmpty else { return false }
        return source != .itinerarySuggestion
    }

    /// Resolves the best hotel entry for one city segment without fabricating hotels or leaking bookings into `structured.4`.
    static func resolve(
        cityName: String?,
        isSingleCityTrip: Bool,
        fixedItems: [LioTripsFixedItemStatus],
        savedHotel: LioStayHotel?,
        itineraryHotels: [LioRichItinerary.Hotel],
        language: LioLanguage
    ) -> LioTripsHotelMatch? {
        let cityID = LioTripsCityResolver.cityID(from: cityName)

        // 1. Journey `NEEDS.fixed_items` hotel entries (source of booking_status claims per ADR-0014).
        let hotelFixedItems = fixedItems.filter { $0.kind == "hotel" && $0.bookingStatus != .cancelled }
        let matchedFixed = hotelFixedItems.first { item in
            guard !isSingleCityTrip, let cityID else { return isSingleCityTrip }
            return LioTripsCityResolver.cityID(from: item.description) == cityID
        }
        if let fixed = matchedFixed {
            let matchingSaved = savedHotel.flatMap { saved -> LioStayHotel? in
                if saved.place.nameZH == fixed.description || saved.place.nameEN == fixed.description
                    || fixed.description.contains(saved.place.nameZH)
                    || (!saved.place.nameEN.isEmpty && fixed.description.localizedCaseInsensitiveContains(saved.place.nameEN)) {
                    return saved
                }
                return nil
            }
            return LioTripsHotelMatch(
                id: "fixed.\(fixed.id)",
                placeID: matchingSaved?.placeID,
                name: fixed.description,
                nameZH: matchingSaved?.place.nameZH,
                nameEN: matchingSaved?.place.nameEN,
                addressZH: matchingSaved?.place.addressZH,
                addressEN: matchingSaved?.place.addressEN,
                coordinate: matchingSaved?.place.coordinate,
                source: .fixedItem(bookingStatus: fixed.bookingStatus)
            )
        }

        // 2. Confirmed stay hotel saved on this account (`LioReturnHotelModel`), strictly city-scoped
        //    so a previous city's hotel (e.g. Beijing) can NEVER auto-bind to another city (e.g. Shanghai),
        //    even when a single-segment canvas or single-city trip is rendered (P02).
        if let saved = savedHotel {
            let savedCityID = saved.resolvedCityKey
            let matchesCity: Bool
            if let cityID, let savedCityID {
                matchesCity = savedCityID == cityID
            } else if isSingleCityTrip, cityID == nil, savedCityID == nil {
                matchesCity = true
            } else {
                matchesCity = false
            }
            if matchesCity {
                return LioTripsHotelMatch(
                    id: saved.placeID ?? "saved.\(saved.place.nameZH)",
                    placeID: saved.placeID,
                    name: saved.place.name(in: language),
                    nameZH: saved.place.nameZH,
                    nameEN: saved.place.nameEN,
                    addressZH: saved.place.addressZH,
                    addressEN: saved.place.addressEN,
                    coordinate: saved.place.coordinate,
                    source: .savedStayHotel
                )
            }
        }

        // 3. Unconfirmed plan lodging suggestion (clearly marked as suggestion, never as booked).
        let matchedPlanHotel = itineraryHotels.first { hotel in
            if isSingleCityTrip { return true }
            guard let cityID else { return false }
            let hotelCity = LioTripsCityResolver.cityID(from: hotel.place.address)
                ?? LioTripsCityResolver.cityID(from: hotel.place.nameZH)
                ?? LioTripsCityResolver.cityID(from: hotel.place.nameEN)
            return hotelCity == cityID
        }
        if let hotel = matchedPlanHotel {
            let coord = hotel.place.point.map {
                LioTaxiPlace.Coordinate(latitude: $0.latitude, longitude: $0.longitude, referenceSystem: .gcj02)
            }
            return LioTripsHotelMatch(
                id: "plan.\(hotel.id)",
                placeID: nil,
                name: hotel.place.displayName(language),
                nameZH: hotel.place.nameZH.isEmpty ? nil : hotel.place.nameZH,
                nameEN: hotel.place.nameEN.isEmpty ? nil : hotel.place.nameEN,
                addressZH: hotel.place.address,
                addressEN: nil,
                coordinate: coord,
                source: .itinerarySuggestion
            )
        }
        return nil
    }
}

/// Up to 4 lightweight quick-access tools shown in Today's `Useful right now` bar.
/// Aligns with `trips-today.jpg` (`Ride`, `Metro`, `Show card`, `Talk` -> `Translate` Face to Face),
/// falling back gracefully only to tools actually routable in the current build.
struct LioTripsQuickToolItem: Identifiable, Equatable, Sendable {
    let id: String
    let tool: LioTool
    let symbol: String
    let title: String
    let route: LioRoute

    static func resolve(available: Set<LioTool>, language: LioLanguage, limit: Int = 4) -> [LioTripsQuickToolItem] {
        let candidates: [(id: String, tool: LioTool, symbol: String, title: String)] = [
            ("ride", .taxi, "car", LioTripsPhase2Copy.toolRide(language)),
            ("metro", .metro, "tram.fill", LioTripsPhase2Copy.toolMetro(language)),
            ("show-card", .showCards, "person.text.rectangle", LioTripsPhase2Copy.toolShowCard(language)),
            // Product conclusion: Talk is folded into Translate (Face to Face).
            ("talk", available.contains(.faceToFace) ? .faceToFace : .translation,
             "bubble.left.and.bubble.right", LioTripsPhase2Copy.toolTalk(language)),
            ("nearby", .nearby, "mappin.and.ellipse", LioTool.nearby.name(language)),
            ("scan", .scan, "viewfinder", LioTool.scan.name(language)),
            ("roadbook", .roadbook, "book.closed", LioTool.roadbook.name(language)),
        ]
        var seenTools = Set<LioTool>()
        var result: [LioTripsQuickToolItem] = []
        for candidate in candidates where available.contains(candidate.tool) && seenTools.insert(candidate.tool).inserted {
            guard let route = LioRoute(tool: candidate.tool) else { continue }
            result.append(LioTripsQuickToolItem(
                id: candidate.id,
                tool: candidate.tool,
                symbol: candidate.symbol,
                title: candidate.title,
                route: route
            ))
            if result.count == limit { break }
        }
        return result
    }
}

/// Today view projection strictly favoring `GET /v1/journey` as the single source of truth,
/// falling back honestly to local `LioTripHomeModel` / `LioPlanSummary` only when no journey data exists.
struct LioTripsTodayProjection: Equatable, Sendable {
    struct NextStop: Equatable, Sendable {
        let id: String?
        let nameZH: String
        let nameEN: String
        let time: String?
        let address: String?
        let hasCoordinate: Bool
        let distanceFromHotel: String?
        let legDescription: String?
        let legModeSymbol: String?
        let placeThumbKey: String?
        let driverRequestZH: String?
    }

    struct LaterStop: Identifiable, Equatable, Sendable {
        let id: String
        let time: String?
        let name: String
        let nameZH: String
        let nameEN: String
        let hasCoordinate: Bool
        let dayNumber: Int
    }

    let activeCityID: String?
    let activeCityName: String?
    let picksCityID: String?
    let todayDayNumber: Int?
    let nextStop: NextStop?
    let laterStops: [LaterStop]
    let totalRemainingToday: Int

    static func resolveCity(
        journeySnapshot: JourneyV1.Snapshot?,
        plan: LioPlanSummary?,
        profileCityID: String?,
        todayDayNumber: Int?,
        language: LioLanguage
    ) -> (id: String?, name: String?, picksID: String?) {
        // 1. Journey Trip's active day area (or first day area) leads when available.
        if let journeyPlan = journeySnapshot.flatMap(LioJourneyPlans.plan(of:)) {
            let preferredDay = todayDayNumber.flatMap { num in
                journeyPlan.itinerary.days.first { $0.number == num }
            } ?? journeyPlan.itinerary.days.first
            if let area = preferredDay?.area.trimmingCharacters(in: .whitespacesAndNewlines), !area.isEmpty {
                let id = LioTripsCityResolver.cityID(from: area)
                let name = LioTripsCityResolver.displayName(for: id, fallback: area, language: language)
                return (id, name, LioTripsCityResolver.picksCityID(from: id ?? area))
            }
            if let titleID = LioTripsCityResolver.cityID(from: journeyPlan.title) {
                let name = LioTripsCityResolver.displayName(for: titleID, fallback: nil, language: language)
                return (titleID, name, LioTripsCityResolver.picksCityID(from: titleID))
            }
        }
        // 2. Journey `facts.arrival.place` when known.
        if let factsData = journeySnapshot?.facts?.fieldsJSON,
           case .object(let root)? = try? JourneyV1.Value.json(factsData),
           case .object(let arrival)? = root["arrival"],
           case .object(let place)? = arrival["place"],
           case .string("known")? = place["state"],
           case .string(let placeText)? = place["value"],
           let id = LioTripsCityResolver.cityID(from: placeText) {
            return (id, LioTripsCityResolver.displayName(for: id, language: language),
                    LioTripsCityResolver.picksCityID(from: id))
        }
        // 3. Local plan day area / title.
        if let plan {
            let preferredDay = todayDayNumber.flatMap { num in
                plan.itinerary.days.first { $0.number == num }
            } ?? plan.itinerary.days.first
            if let area = preferredDay?.area.trimmingCharacters(in: .whitespacesAndNewlines), !area.isEmpty {
                let id = LioTripsCityResolver.cityID(from: area)
                return (id, LioTripsCityResolver.displayName(for: id, fallback: area, language: language),
                        LioTripsCityResolver.picksCityID(from: id ?? area))
            }
            if let titleID = LioTripsCityResolver.cityID(from: plan.title) {
                return (titleID, LioTripsCityResolver.displayName(for: titleID, language: language),
                        LioTripsCityResolver.picksCityID(from: titleID))
            }
        }
        // 4. Local profile city fallback.
        if let profileCityID, let metro = LioMetroCity.named(profileCityID) {
            return (metro.id, metro.name(in: language), LioTripsCityResolver.picksCityID(from: metro.id))
        }
        return (nil, nil, nil)
    }

    static func make(
        checklist: LioTripChecklist,
        journeySnapshot: JourneyV1.Snapshot?,
        profileCityID: String?,
        hotel: LioStayHotel?,
        language: LioLanguage
    ) -> LioTripsTodayProjection {
        let dayNumber: Int?
        switch checklist.phase {
        case .arrivalDay: dayNumber = 1
        case .inChina(let day), .departureDay(let day): dayNumber = day
        case .beforeTrip, .ended: dayNumber = nil
        }

        let selected = dayNumber.flatMap { number in
            LioTripChecklist.planDay(checklist.plan, number: number, today: checklist.today, arrival: checklist.arrival)
        }
        let city = resolveCity(
            journeySnapshot: journeySnapshot,
            plan: checklist.plan,
            profileCityID: profileCityID,
            todayDayNumber: selected?.number ?? dayNumber,
            language: language
        )

        guard let selected,
              let plan = checklist.plan,
              let itineraryDay = plan.itinerary.days.first(where: { $0.number == selected.number && $0.date == selected.date }) else {
            return LioTripsTodayProjection(
                activeCityID: city.id,
                activeCityName: city.name,
                picksCityID: city.picksID,
                todayDayNumber: selected?.number ?? dayNumber,
                nextStop: nil,
                laterStops: [],
                totalRemainingToday: 0
            )
        }

        guard case .today(_, let ref?, let remaining) = checklist.now else {
            return LioTripsTodayProjection(
                activeCityID: city.id,
                activeCityName: city.name,
                picksCityID: city.picksID,
                todayDayNumber: selected.number,
                nextStop: nil,
                laterStops: [],
                totalRemainingToday: 0
            )
        }

        let matchedIndex = selected.items.firstIndex {
            $0.label == ref.name && $0.labelEN == ref.nameEN && $0.startTime == ref.time
        }
        let nextItem = matchedIndex.map { selected.items[$0] }
        let matchedStop = nextItem.flatMap { item in itineraryDay.stops.first { $0.id == item.id } }
        let matchedStopIndex = matchedStop.flatMap { stop in itineraryDay.stops.firstIndex { $0.id == stop.id } }
        let leg = matchedStopIndex.flatMap { idx in idx > 0 ? itineraryDay.leg(after: idx - 1) : nil }

        let distanceText: String?
        let hotelCityMatchesToday: Bool = {
            guard let hotel else { return false }
            if let todayCity = city.id, let hotelCity = hotel.resolvedCityKey {
                return todayCity == hotelCity
            }
            return true
        }()
        if hotelCityMatchesToday,
           let km = LioTripsDistanceEstimate.straightLineKilometres(from: hotel?.place.coordinate, to: matchedStop?.place.point) {
            distanceText = LioTripsDistanceEstimate.fromHotelLabel(kilometres: km, language: language)
        } else {
            distanceText = nil
        }

        let legText: String?
        let legSymbol: String?
        if let leg, let estimate = leg.estimate {
            legText = leg.description(language)
            legSymbol = estimate.mode == .walking ? "figure.walk" : (estimate.mode == .transit ? "tram.fill" : "car.fill")
        } else {
            legText = nil
            legSymbol = nil
        }

        let names = LioTripHomeTypeRoles.nextStopNames(
            ref,
            placeZH: matchedStop?.place.nameZH,
            placeEN: matchedStop?.place.nameEN,
            language: language
        )
        let primaryZH = matchedStop?.place.nameZH.isEmpty == false ? matchedStop!.place.nameZH : names.title
        let primaryEN = matchedStop?.place.nameEN.isEmpty == false ? matchedStop!.place.nameEN : (names.subtitle ?? ref.nameEN ?? ref.name)
        let next = NextStop(
            id: matchedStop?.id,
            nameZH: primaryZH,
            nameEN: primaryEN,
            time: ref.time,
            address: matchedStop?.place.address,
            hasCoordinate: matchedStop?.place.point != nil,
            distanceFromHotel: distanceText,
            legDescription: legText,
            legModeSymbol: legSymbol,
            placeThumbKey: nil,
            driverRequestZH: matchedStop?.kind == .hotel ? LioStayHotel.driverRequestZH : nil
        )

        let laterSlice: ArraySlice<LioPlanSummary.Item>
        if let matchedIndex, matchedIndex + 1 < selected.items.count {
            laterSlice = selected.items[(matchedIndex + 1)...]
        } else {
            laterSlice = []
        }
        let laterStops: [LaterStop] = laterSlice.map { item in
            let stop = itineraryDay.stops.first { $0.id == item.id }
            let display = stop?.place.displayName(language) ?? item.label
            return LaterStop(
                id: item.id,
                time: item.startTime,
                name: display,
                nameZH: stop?.place.nameZH ?? item.label,
                nameEN: stop?.place.nameEN ?? item.labelEN ?? item.label,
                hasCoordinate: stop?.place.point != nil,
                dayNumber: selected.number
            )
        }

        return LioTripsTodayProjection(
            activeCityID: city.id,
            activeCityName: city.name,
            picksCityID: city.picksID,
            todayDayNumber: selected.number,
            nextStop: next,
            laterStops: laterStops,
            totalRemainingToday: remaining
        )
    }
}

/// Builds a city-grouped expansion index for Itinerary (`trips-itinerary.jpg`):
/// default expanded city is the city containing today's day (when active), else the first city.
enum LioTripsCityExpansion {
    static func defaultExpandedSegmentID(
        in canvas: LioTripCanvas,
        todayDayNumber: Int?
    ) -> String? {
        if let todayDayNumber {
            var running = 0
            for segment in canvas.segments {
                for _ in segment.days {
                    running += 1
                    if running == todayDayNumber {
                        return segment.id
                    }
                }
            }
        }
        return canvas.segments.first?.id
    }

    static func cityLabel(for segment: LioTripCanvas.Segment, fallbackCity: String?, language: LioLanguage) -> String {
        if let name = segment.name?.trimmingCharacters(in: .whitespacesAndNewlines), !name.isEmpty {
            let id = LioTripsCityResolver.cityID(from: name)
            return LioTripsCityResolver.displayName(for: id, fallback: name, language: language) ?? name
        }
        if let area = segment.days.first(where: { !$0.area.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty })?.area {
            let id = LioTripsCityResolver.cityID(from: area)
            return LioTripsCityResolver.displayName(for: id, fallback: area, language: language) ?? area
        }
        if let fallbackCity, !fallbackCity.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty {
            return fallbackCity
        }
        return LioTripsPhase2Copy.yourTrip(language)
    }
}

/// Single shared change model for device-import preview and submission (`T04` + `T05`).
/// Preview card and submission body always derive from this exact value so they never diverge.
struct LioJourneyDeviceImportPlan: Equatable, Sendable {
    let journeyID: String?
    let shownVersion: LioJourneyShownVersion?
    let summary: LioJourneyDeviceImportSummary
    let ops: [JourneyV1.Op]
    /// Non-missing arrival subfields (`time`, `timezone`, `place`) preserved untouched when filling
    /// only a missing arrival date via subfield delta merge.
    let preservedArrivalSubfields: [String]

    var isEmpty: Bool { summary.isEmpty && ops.isEmpty }
}

/// Constructs gentle device-import change plan, preview summary, and `JourneyV1.Op` list from local phone
/// stores (ADR-0014 §8, `T04`). Never runs automatically; only invoked when the traveler explicitly taps Agree
/// on `LioJourneyDeviceImportCard`.
enum LioJourneyDeviceImportBuilder {
    /// Builds one canonical change model shared by both the consent preview card and submission body (`T04`).
    /// Strictly distinguishes an omitted subfield key, an explicitly cleared (`missing`) value, and an
    /// undecided (`unknown`) value: only fills a missing arrival date and leaves existing `time`,
    /// `timezone`, and `place` untouched.
    static func plan(
        profile: LioTripProfile?,
        hotel: LioStayHotel?,
        snapshot: JourneyV1.Snapshot?
    ) -> LioJourneyDeviceImportPlan {
        let inspected = inspect(snapshot: snapshot)
        var ops: [JourneyV1.Op] = []
        var preservedArrivalSubfields: [String] = []

        let hasArrival = profile?.arrival != nil && inspected.arrivalDateIsMissing
        if let arrival = profile?.arrival, hasArrival {
            // T04: send ONLY the missing `date` subfield (omitting `time`/`timezone`/`place` as "not provided")
            // so the server's subfield delta merge keeps any existing time/timezone/airport/place intact.
            let delta = JourneyV1.Value.object([
                "date": .object(["state": .string("known"), "value": .string(arrival.description)]),
            ])
            ops.append(.setFact("arrival", delta))
            preservedArrivalSubfields = inspected.preservedArrivalSubfields
        }

        let missing = JourneyV1.Value.object(["state": .string("missing")])
        let emptyEvent = JourneyV1.Value.object([
            "date": missing, "time": missing, "timezone": missing, "place": missing,
        ])

        let flightValue = profile?.arrivalNumber.flatMap { $0.isEmpty ? nil : $0 }
        let hasFlight = flightValue != nil && !inspected.existingKinds.contains("flight")
        if let flight = flightValue, hasFlight {
            let item: JourneyV1.Value = .object([
                "item_id": .string("device-flight-\(flight.lowercased())"),
                "kind": .string("transport"),
                "description": .string(flight),
                "applies_to": .array([.string("self")]),
                "locked": missing,
                "booking_status": missing,
                "start": emptyEvent,
                "end": emptyEvent,
            ])
            ops.append(.fixedItemUpsert(item))
        }

        let hasHotel = hotel != nil && !inspected.existingKinds.contains("hotel")
        if let hotel, hasHotel {
            let cleanID = hotel.placeID.map { id in
                String(id.filter { $0.isASCII && ($0.isLetter || $0.isNumber || $0 == "_" || $0 == "-") }.prefix(64))
            }.flatMap { $0.isEmpty ? nil : $0 }
            let itemID = cleanID.map { "device-hotel-\($0)" } ?? "device-hotel-primary"
            let label = hotel.place.nameZH.isEmpty ? hotel.place.nameEN : hotel.place.nameZH
            let item: JourneyV1.Value = .object([
                "item_id": .string(itemID),
                "kind": .string("hotel"),
                "description": .string(label),
                "applies_to": .array([.string("self")]),
                "locked": missing,
                "booking_status": missing,
                "start": emptyEvent,
                "end": emptyEvent,
            ])
            ops.append(.fixedItemUpsert(item))
        }

        let summary = LioJourneyDeviceImportSummary(
            hasArrivalDate: hasArrival,
            hasFlight: hasFlight,
            hasHotel: hasHotel,
            hasPartySize: false
        )
        return LioJourneyDeviceImportPlan(
            journeyID: snapshot?.journey?.journeyID,
            shownVersion: LioJourneyShownVersion.from(snapshot),
            summary: summary,
            ops: ops,
            preservedArrivalSubfields: preservedArrivalSubfields
        )
    }

    static func summary(
        profile: LioTripProfile?,
        hotel: LioStayHotel?,
        snapshot: JourneyV1.Snapshot?
    ) -> LioJourneyDeviceImportSummary {
        plan(profile: profile, hotel: hotel, snapshot: snapshot).summary
    }

    static func ops(
        profile: LioTripProfile?,
        hotel: LioStayHotel?,
        snapshot: JourneyV1.Snapshot?
    ) -> [JourneyV1.Op] {
        plan(profile: profile, hotel: hotel, snapshot: snapshot).ops
    }

    private struct SnapshotInspection {
        var arrivalDateIsMissing: Bool
        var preservedArrivalSubfields: [String]
        var existingKinds: Set<String>
    }

    private static func inspect(snapshot: JourneyV1.Snapshot?) -> SnapshotInspection {
        var existingKinds = Set<String>()
        var arrivalDateIsMissing = true
        var preserved: [String] = []
        guard let data = snapshot?.facts?.fieldsJSON,
              case .object(let root)? = try? JourneyV1.Value.json(data) else {
            return SnapshotInspection(arrivalDateIsMissing: true, preservedArrivalSubfields: [], existingKinds: [])
        }
        if case .object(let arrival)? = root["arrival"] {
            if case .object(let date)? = arrival["date"],
               case .string(let state)? = date["state"],
               state != "missing" {
                // Do not overwrite an already known, explicitly unknown, or uncertain arrival date.
                arrivalDateIsMissing = false
            }
            for key in ["time", "timezone", "place"] {
                if case .object(let sub)? = arrival[key],
                   case .string(let state)? = sub["state"],
                   state != "missing" {
                    preserved.append(key)
                }
            }
        }
        if case .array(let items)? = root["fixed_items"] {
            for entry in items {
                guard case .object(let item) = entry,
                      case .string(let kind)? = item["kind"] else { continue }
                if kind == "transport" { existingKinds.insert("flight") }
                if kind == "hotel" { existingKinds.insert("hotel") }
            }
        }
        return SnapshotInspection(
            arrivalDateIsMissing: arrivalDateIsMissing,
            preservedArrivalSubfields: preserved,
            existingKinds: existingKinds
        )
    }
}

/// Complete 8-language copy helpers for Trips Phase 2 (`Today` + `Itinerary`).
enum LioTripsPhase2Copy {
    static func upNext(_ language: LioLanguage, time: String?) -> String {
        let base = LioTripLocaleCopy.pick(
            language,
            en: "UP NEXT",
            zh: "下一站",
            fr: "ENSUITE",
            ja: "次はここ",
            ru: "ДАЛЕЕ",
            es: "SIGUIENTE",
            ko: "다음 일정",
            de: "ALS NÄCHSTES"
        )
        guard let time = time?.trimmingCharacters(in: .whitespacesAndNewlines), !time.isEmpty else {
            return base
        }
        return "\(base) · \(time)"
    }

    static func letsGo(_ language: LioLanguage) -> String {
        LioTripLocaleCopy.pick(
            language,
            en: "Let’s go",
            zh: "出发",
            fr: "C’est parti",
            ja: "出発する",
            ru: "Поехали",
            es: "Vamos",
            ko: "출발하기",
            de: "Los geht’s"
        )
    }

    static func usefulRightNow(_ language: LioLanguage) -> String {
        LioTripLocaleCopy.pick(
            language,
            en: "Useful right now",
            zh: "此刻用得上",
            fr: "Utile maintenant",
            ja: "今すぐ使える",
            ru: "Полезно сейчас",
            es: "Útil ahora",
            ko: "지금 유용한 도구",
            de: "Jetzt hilfreich"
        )
    }

    static func allTools(_ language: LioLanguage) -> String {
        LioTripLocaleCopy.pick(
            language,
            en: "All tools",
            zh: "全部工具",
            fr: "Tous les outils",
            ja: "すべてのツール",
            ru: "Все инструменты",
            es: "Todas las herramientas",
            ko: "모든 도구",
            de: "Alle Tools"
        )
    }

    static func laterToday(_ language: LioLanguage) -> String {
        LioTripLocaleCopy.pick(
            language,
            en: "Later today",
            zh: "今天稍后",
            fr: "Plus tard aujourd’hui",
            ja: "この後の予定",
            ru: "Позже сегодня",
            es: "Más tarde hoy",
            ko: "오늘 이후 일정",
            de: "Später heute"
        )
    }

    static func picksInCity(_ city: String?, _ language: LioLanguage) -> String {
        guard let city = city?.trimmingCharacters(in: .whitespacesAndNewlines), !city.isEmpty else {
            return LioPicksCopy.picksTitle(language)
        }
        return LioTripLocaleCopy.pick(
            language,
            en: "Lio’s Picks in \(city)",
            zh: "Lio 精选 · \(city)",
            fr: "Sélection de Lio à \(city)",
            ja: "\(city)の Lio おすすめ",
            ru: "Выбор Lio: \(city)",
            es: "Selección de Lio en \(city)",
            ko: "\(city) Lio의 추천",
            de: "Lios Tipps in \(city)"
        )
    }

    static func adjustWithLio(_ language: LioLanguage) -> String {
        LioTripLocaleCopy.pick(
            language,
            en: "Adjust with Lio",
            zh: "和 Lio 调整行程",
            fr: "Ajuster avec Lio",
            ja: "Lio と調整する",
            ru: "Скорректировать с Lio",
            es: "Ajustar con Lio",
            ko: "Lio와 일정 조정",
            de: "Mit Lio anpassen"
        )
    }

    static func adjustDraftPrompt(city: String?, _ language: LioLanguage) -> String {
        if let city, !city.isEmpty {
            return LioTripLocaleCopy.pick(
                language,
                en: "Adjust my \(city) itinerary: ",
                zh: "帮我调整\(city)行程：",
                fr: "Ajuster mon itinéraire à \(city) : ",
                ja: "\(city)の旅程を調整したい：",
                ru: "Скорректируй маршрут по \(city): ",
                es: "Ajustar mi itinerario en \(city): ",
                ko: "\(city) 일정을 조정해줘: ",
                de: "Meinen Reiseplan für \(city) anpassen: "
            )
        }
        return LioTripLocaleCopy.pick(
            language,
            en: "Adjust my itinerary: ",
            zh: "帮我调整行程：",
            fr: "Ajuster mon itinéraire : ",
            ja: "旅程を調整したい：",
            ru: "Скорректируй мой маршрут: ",
            es: "Ajustar mi itinerario: ",
            ko: "내 일정을 조정해줘: ",
            de: "Meinen Reiseplan anpassen: "
        )
    }

    static func daysAndCities(days: Int, cities: Int, _ language: LioLanguage) -> String {
        let dayPart = LioTripLocaleCopy.days(days, language)
        guard cities > 0 else { return dayPart }
        let cityPart = LioTripLocaleCopy.plural(
            cities,
            language: language,
            en: LioPluralForms(one: "{count} city", other: "{count} cities"),
            zh: LioPluralForms(other: "{count} 座城市"),
            fr: LioPluralForms(one: "{count} ville", other: "{count} villes"),
            ja: LioPluralForms(other: "{count}都市"),
            ru: LioPluralForms(one: "{count} город", few: "{count} города", many: "{count} городов", other: "{count} города"),
            es: LioPluralForms(one: "{count} ciudad", other: "{count} ciudades"),
            ko: LioPluralForms(other: "{count}개 도시"),
            de: LioPluralForms(one: "{count} Stadt", other: "{count} Städte")
        )
        return "\(dayPart) · \(cityPart)"
    }

    static func topPriority(_ language: LioLanguage) -> String {
        LioTripLocaleCopy.pick(
            language,
            en: "TOP PRIORITY",
            zh: "最优先准备",
            fr: "PRIORITÉ N° 1",
            ja: "最優先の準備",
            ru: "ГЛАВНЫЙ ПРИОРИТЕТ",
            es: "PRIORIDAD PRINCIPAL",
            ko: "가장 먼저 준비",
            de: "TOP-PRIORITÄT"
        )
    }

    static func honestChecklistNote(_ language: LioLanguage) -> String {
        LioTripLocaleCopy.pick(
            language,
            en: "Ticks help you keep track only; they do not verify entry or payment eligibility.",
            zh: "勾选仅用于自己记录，不代表已确认入境资格或支付可用性。",
            fr: "Les coches servent uniquement de rappel et ne vérifient ni l’entrée ni les paiements.",
            ja: "チェックは自分用の記録で、入国資格や決済可否の確認にはなりません。",
            ru: "Отметки нужны только для себя и не подтверждают правила въезда или оплату.",
            es: "Las marcas son solo recordatorios y no verifican requisitos de entrada ni pagos.",
            ko: "체크는 개인 기록용이며 입국 자격이나 결제 가능 여부를 인증하지 않습니다.",
            de: "Häkchen dienen nur als eigene Erinnerung und bestätigen keine Einreise- oder Zahlungsberechtigung."
        )
    }

    static func noStayYet(_ city: String, _ language: LioLanguage) -> String {
        LioTripLocaleCopy.pick(
            language,
            en: "No stay saved for \(city) yet",
            zh: "暂未保存\(city)的住宿",
            fr: "Aucun hébergement enregistré à \(city)",
            ja: "\(city)の宿泊先はまだ未登録です",
            ru: "Жильё в \(city) пока не сохранено",
            es: "Aún no hay alojamiento guardado en \(city)",
            ko: "아직 저장된 \(city) 숙소가 없습니다",
            de: "Noch keine Unterkunft für \(city) gespeichert"
        )
    }

    static func browseHotels(_ language: LioLanguage) -> String {
        LioTripLocaleCopy.pick(
            language,
            en: "Browse picks",
            zh: "看精选酒店",
            fr: "Voir la sélection",
            ja: "おすすめを見る",
            ru: "Смотреть подборку",
            es: "Ver selección",
            ko: "추천 보기",
            de: "Tipps ansehen"
        )
    }

    static func planSuggestionLabel(_ language: LioLanguage) -> String {
        LioTripLocaleCopy.pick(
            language,
            en: "Suggested",
            zh: "参考住宿",
            fr: "Suggéré",
            ja: "候補",
            ru: "Рекомендация",
            es: "Sugerido",
            ko: "추천",
            de: "Vorschlag"
        )
    }

    static func savedOnPhoneLabel(_ language: LioLanguage) -> String {
        LioTripLocaleCopy.pick(
            language,
            en: "Saved",
            zh: "已保存",
            fr: "Enregistré",
            ja: "保存済み",
            ru: "Сохранено",
            es: "Guardado",
            ko: "저장됨",
            de: "Gespeichert"
        )
    }

    static func nothingLaterToday(_ language: LioLanguage) -> String {
        LioTripLocaleCopy.pick(
            language,
            en: "Nothing else scheduled for today.",
            zh: "今天没有其他安排了。",
            fr: "Rien d’autre de prévu aujourd’hui.",
            ja: "今日の予定はこれだけです。",
            ru: "Больше на сегодня ничего не запланировано.",
            es: "No hay nada más programado hoy.",
            ko: "오늘 남은 일정이 없습니다.",
            de: "Für heute ist nichts Weiteres geplant."
        )
    }

    static func toolRide(_ language: LioLanguage) -> String {
        LioTripLocaleCopy.pick(language, en: "Ride", zh: "打车", fr: "Trajet", ja: "配車", ru: "Такси", es: "Coche", ko: "택시", de: "Taxi")
    }

    static func toolMetro(_ language: LioLanguage) -> String {
        LioTripLocaleCopy.pick(language, en: "Metro", zh: "地铁", fr: "Métro", ja: "地下鉄", ru: "Метро", es: "Metro", ko: "지하철", de: "U-Bahn")
    }

    static func toolShowCard(_ language: LioLanguage) -> String {
        LioTripLocaleCopy.pick(language, en: "Show card", zh: "出示卡", fr: "Carte", ja: "見せるカード", ru: "Карточка", es: "Tarjeta", ko: "보여주기", de: "Zeigekarte")
    }

    static func toolTalk(_ language: LioLanguage) -> String {
        LioTripLocaleCopy.pick(language, en: "Translate", zh: "翻译", fr: "Traduire", ja: "翻訳", ru: "Перевод", es: "Traducir", ko: "번역", de: "Übersetzen")
    }

    static func todayBadge(_ language: LioLanguage) -> String {
        LioTripLocaleCopy.pick(language, en: "Today", zh: "今天", fr: "Aujourd’hui", ja: "今日", ru: "Сегодня", es: "Hoy", ko: "오늘", de: "Heute")
    }

    static func yourTrip(_ language: LioLanguage) -> String {
        LioTripLocaleCopy.pick(language, en: "My China trip", zh: "我的中国行程", fr: "Mon voyage en Chine", ja: "中国旅行", ru: "Моя поездка в Китай", es: "Mi viaje a China", ko: "내 중국 여행", de: "Meine Chinareise")
    }

    static func noFullPlanYet(_ language: LioLanguage) -> String {
        LioTripLocaleCopy.pick(
            language,
            en: "You can use everyday tools right away, even without a full itinerary.",
            zh: "即使还没有完整行程，也可以直接使用常用工具和求助。",
            fr: "Vous pouvez utiliser les outils du quotidien même sans itinéraire complet.",
            ja: "詳しい旅程がなくても、日常のツールをすぐ使えます。",
            ru: "Повседневные инструменты доступны сразу, даже без готового маршрута.",
            es: "Puedes usar las herramientas diarias de inmediato, incluso sin un itinerario completo.",
            ko: "전체 일정이 없어도 일상 도구를 바로 사용할 수 있습니다.",
            de: "Du kannst die Alltagstools sofort nutzen – auch ohne vollständigen Reiseplan."
        )
    }

    static func askAboutCity(_ city: String, _ language: LioLanguage) -> String {
        LioTripLocaleCopy.pick(
            language,
            en: "Ask Lio about \(city)",
            zh: "问 Lio 关于\(city)",
            fr: "Demander à Lio pour \(city)",
            ja: "\(city)について Lio に聞く",
            ru: "Спросить Lio о \(city)",
            es: "Preguntar a Lio sobre \(city)",
            ko: "\(city)에 대해 Lio에게 묻기",
            de: "Lio zu \(city) fragen"
        )
    }

    static func expandMap(_ language: LioLanguage) -> String {
        LioTripLocaleCopy.pick(
            language,
            en: "Expand map",
            zh: "展开地图",
            fr: "Agrandir la carte",
            ja: "地図を拡大",
            ru: "Открыть карту",
            es: "Ampliar mapa",
            ko: "지도 크게 보기",
            de: "Karte öffnen"
        )
    }

    static func dayRowHint(expanded: Bool, _ language: LioLanguage) -> String {
        if expanded {
            return LioTripLocaleCopy.pick(language, en: "Expanded", zh: "已展开", fr: "Déplié", ja: "展開中", ru: "Развёрнуто", es: "Desplegado", ko: "펼쳐짐", de: "Ausgeklappt")
        }
        return LioTripLocaleCopy.pick(language, en: "Collapsed", zh: "已收起", fr: "Replié", ja: "折りたたみ中", ru: "Свёрнуто", es: "Contraído", ko: "접힘", de: "Eingeklappt")
    }

    static func wantToGoCount(_ count: Int, _ language: LioLanguage) -> String {
        LioTripLocaleCopy.plural(
            count,
            language: language,
            en: LioPluralForms(one: "{count} want to go", other: "{count} want to go"),
            zh: LioPluralForms(other: "想去 {count} 个"),
            fr: LioPluralForms(one: "{count} envie", other: "{count} envies"),
            ja: LioPluralForms(other: "行きたい {count}件"),
            ru: LioPluralForms(one: "{count} желание", few: "{count} желания", many: "{count} желаний", other: "{count} желания"),
            es: LioPluralForms(one: "{count} lugar deseado", other: "{count} lugares deseados"),
            ko: LioPluralForms(other: "가고 싶은 곳 {count}개"),
            de: LioPluralForms(one: "{count} Wunschziel", other: "{count} Wunschziele")
        )
    }

    static func bookedCount(_ count: Int, _ language: LioLanguage) -> String {
        LioTripLocaleCopy.plural(
            count,
            language: language,
            en: LioPluralForms(one: "{count} booked", other: "{count} booked"),
            zh: LioPluralForms(other: "已预订 {count} 项"),
            fr: LioPluralForms(one: "{count} réservation", other: "{count} réservations"),
            ja: LioPluralForms(other: "予約済み {count}件"),
            ru: LioPluralForms(one: "{count} бронь", few: "{count} брони", many: "{count} броней", other: "{count} брони"),
            es: LioPluralForms(one: "{count} reservado", other: "{count} reservados"),
            ko: LioPluralForms(other: "예약됨 {count}건"),
            de: LioPluralForms(other: "{count} gebucht")
        )
    }

    static func readyChecklistTitle(_ language: LioLanguage) -> String {
        LioTripLocaleCopy.pick(
            language,
            en: "Departure checklist ticked",
            zh: "出发前清单已勾选完成",
            fr: "Liste de départ cochée",
            ja: "出発前チェックが完了",
            ru: "Список подготовки отмечен",
            es: "Lista de salida marcada",
            ko: "출발 전 체크리스트 완료",
            de: "Abflug-Checkliste abgehakt"
        )
    }

    static func removedFromTrip(_ language: LioLanguage) -> String {
        LioTripLocaleCopy.pick(
            language,
            en: "Removed from this trip.",
            zh: "已从当前行程移除。",
            fr: "Retiré de ce voyage.",
            ja: "この旅行から削除しました。",
            ru: "Удалено из этой поездки.",
            es: "Eliminado de este viaje.",
            ko: "이 여행에서 삭제했습니다.",
            de: "Aus dieser Reise entfernt."
        )
    }

    static func stillUpdating(_ language: LioLanguage) -> String {
        LioTripLocaleCopy.pick(
            language,
            en: "Still updating. It will refresh shortly.",
            zh: "还在更新中，稍后会刷新。",
            fr: "Mise à jour en cours. Actualisation imminente.",
            ja: "更新中です。まもなく反映されます。",
            ru: "Ещё обновляется. Скоро данные обновятся.",
            es: "Actualizando. Se refrescará en breve.",
            ko: "업데이트 중입니다. 곧 새로 고쳐집니다.",
            de: "Wird noch aktualisiert und gleich neu geladen."
        )
    }

    static func removeFailed(_ language: LioLanguage) -> String {
        LioTripLocaleCopy.pick(
            language,
            en: "Could not remove right now. Please try again.",
            zh: "暂时没能移除，请再试一次。",
            fr: "Impossible de retirer pour le moment. Réessayez.",
            ja: "現在は削除できません。もう一度お試しください。",
            ru: "Сейчас не удалось удалить. Попробуйте снова.",
            es: "No se pudo eliminar ahora. Inténtalo de nuevo.",
            ko: "지금은 삭제할 수 없습니다. 다시 시도해 주세요.",
            de: "Konnte gerade nicht entfernt werden. Bitte erneut versuchen."
        )
    }

    static func addStop(_ language: LioLanguage) -> String {
        LioTripLocaleCopy.pick(
            language,
            en: "Add a stop",
            zh: "添加地点",
            fr: "Ajouter une étape",
            ja: "スポットを追加",
            ru: "Добавить остановку",
            es: "Añadir parada",
            ko: "장소 추가",
            de: "Stopp hinzufügen"
        )
    }

    static func addStopToDay(_ day: Int, _ language: LioLanguage) -> String {
        LioTripLocaleCopy.pick(
            language,
            en: "Add a stop to day \(day)",
            zh: "为第 \(day) 天添加地点",
            fr: "Ajouter une étape au jour \(day)",
            ja: "\(day)日目にスポットを追加",
            ru: "Добавить остановку на день \(day)",
            es: "Añadir parada al día \(day)",
            ko: "\(day)일차에 장소 추가",
            de: "Stopp zu Tag \(day) hinzufügen"
        )
    }

    static func emptyDayDropHint(_ language: LioLanguage) -> String {
        LioTripLocaleCopy.pick(
            language,
            en: "Nothing planned yet. Drag a place here.",
            zh: "这一天还没有安排，把地点拖到这里。",
            fr: "Rien de prévu encore. Glissez un lieu ici.",
            ja: "まだ予定がありません。ここに場所をドラッグできます。",
            ru: "Пока ничего не запланировано. Перетащите сюда место.",
            es: "Aún no hay nada planeado. Arrastra un lugar aquí.",
            ko: "아직 일정이 없습니다. 장소를 여기로 끌어 놓으세요.",
            de: "Noch nichts geplant. Ziehe einen Ort hierher."
        )
    }

    static func openDay(_ language: LioLanguage) -> String {
        LioTripLocaleCopy.pick(
            language,
            en: "Open day",
            zh: "自由安排",
            fr: "Journée libre",
            ja: "自由行動",
            ru: "Свободный день",
            es: "Día libre",
            ko: "자유 일정",
            de: "Freier Tag"
        )
    }

    static func checkImportStatus(_ language: LioLanguage) -> String {
        LioTripLocaleCopy.pick(
            language,
            en: "Check status",
            zh: "检查进度",
            fr: "Vérifier l’état",
            ja: "状況を確認",
            ru: "Проверить статус",
            es: "Comprobar estado",
            ko: "상태 확인",
            de: "Status prüfen"
        )
    }
}
