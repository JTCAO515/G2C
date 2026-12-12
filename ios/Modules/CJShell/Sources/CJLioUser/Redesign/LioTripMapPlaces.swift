import Foundation

/// #2695: what the full-screen trip map's sheet and place card show for one place: both names, where it sits in the
/// trip and what "Show the driver" and "Navigate" need. Built from the same days the map draws, so a pin's id finds
/// its place here.
struct LioTripMapPlace: Equatable, Identifiable, Sendable {
    let id: String
    let nameZH: String
    let nameEN: String
    /// The checked Chinese address, if any (only a matched place has one).
    let address: String?
    let latitude: Double?
    let longitude: Double?
    let day: Int
    let number: Int
    let time: String?

    /// The English name under the Chinese one, only when it says something else.
    var secondName: String? {
        let english = nameEN.trimmingCharacters(in: .whitespacesAndNewlines)
        return english.isEmpty || english == nameZH ? nil : english
    }

    /// "第 2 天 · 第 3 站" / "Day 2 · Stop 3".
    func position(_ language: LioLanguage) -> String {
        language.text("Day \(day) · Stop \(number)", "第 \(day) 天 · 第 \(number) 站")
    }

    var coordinate: LioTripMapCoordinate? {
        guard let latitude, let longitude else { return nil }
        return LioTripMapCoordinate(latitude: latitude, longitude: longitude)
    }
}

enum LioTripMapPlaces {
    /// The canvas's places, days numbered as `LioTripMapInput(canvas:)` numbers them.
    static func from(canvas: LioTripCanvas) -> [LioTripMapPlace] {
        canvas.segments.flatMap(\.days).enumerated().flatMap { dayIndex, day in
            day.points.enumerated().map { index, point in
                let position = point.coordinate.flatMap { $0.isValid ? $0 : nil }
                return LioTripMapPlace(id: point.id, nameZH: point.nameZH, nameEN: point.nameEN, address: point.address,
                                       latitude: position?.latitude, longitude: position?.longitude,
                                       day: dayIndex + 1, number: index + 1, time: point.time)
            }
        }
    }

    /// A saved plan's places, as `LioTripMapInput(itinerary:language:)` numbers them.
    static func from(itinerary: LioRichItinerary) -> [LioTripMapPlace] {
        itinerary.days.flatMap { day in
            day.stops.enumerated().map { index, stop in
                let point = stop.place.mapPoint
                return LioTripMapPlace(id: stop.id, nameZH: stop.place.nameZH, nameEN: stop.place.nameEN,
                                       address: stop.place.driverAddress, latitude: point?.latitude,
                                       longitude: point?.longitude, day: day.number, number: index + 1, time: stop.time)
            }
        }
    }

    /// The places of `day` in order, or every place for nil.
    static func places(_ places: [LioTripMapPlace], day: Int?) -> [LioTripMapPlace] {
        guard let day else { return places }
        return places.filter { $0.day == day }
    }

    /// What VoiceOver reads for a row: "第 1 天第 2 站，故宫博物院，The Palace Museum，09:45".
    static func spoken(_ place: LioTripMapPlace, language: LioLanguage) -> String {
        let stop = language.text("Day \(place.day), stop \(place.number)", "第 \(place.day) 天第 \(place.number) 站")
        return ([stop, place.nameZH, place.secondName, place.time, place.coordinate == nil ? place.address : nil].compactMap { $0 }).joined(separator: language.text(", ", "，"))
    }

    /// Directions in Apple Maps to a place with no position, found by its Chinese name and address. A "+" in them
    /// is encoded, which `URLComponents` leaves as is and Maps would read as a space.
    static func mapsSearchURL(_ place: LioTripMapPlace) -> URL? {
        var url = URLComponents()
        url.scheme = "https"
        url.host = "maps.apple.com"
        url.path = "/"
        url.queryItems = [URLQueryItem(name: "daddr", value: [place.nameZH, place.address].compactMap { $0 }.joined(separator: " "))]
        url.percentEncodedQuery = url.percentEncodedQuery?.replacingOccurrences(of: "+", with: "%2B")
        return url.url
    }

    /// The sheet's heading: "第 2 天 · 4 个地点" / "Day 2 · 4 places", or the whole trip for nil.
    static func heading(day: Int?, count: Int, language: LioLanguage) -> String {
        let places = language.text(count == 1 ? "1 place" : "\(count) places", "\(count) 个地点")
        guard let day else { return language.text("Every day · \(places)", "全部天数 · \(places)") }
        return language.text("Day \(day) · \(places)", "第 \(day) 天 · \(places)")
    }
}
