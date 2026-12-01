import Foundation

/// Stamp slots come from the bundled popular routes. Their keys stay the same when a place library gains a match.
enum LioPassportPlaces {
    struct City: Identifiable, Sendable {
        let id: String
        let name: LioRoadbook.City
        let stops: [Stop]
    }

    struct Stop: Identifiable, Sendable {
        let id: String
        let nameZH: String
        let nameEN: String

        func name(_ language: LioLanguage) -> String { language.text(nameEN, nameZH) }
    }

    static let cities: [City] = LioRoadbookTemplates.all(.english).compactMap { roadbook in
        guard let id = LioPlanSummary(template: roadbook).templateCityID, let name = roadbook.city else { return nil }
        let stops = roadbook.itinerary.days.flatMap(\.stops).map { stop in
            Stop(id: "template:" + stop.id, nameZH: stop.place.nameZH, nameEN: stop.place.nameEN)
        }
        return City(id: id, name: name, stops: stops)
    }

    /// Shared by the passport, the canvas arrival action and recap. City is the catalogue id, such as `beijing`.
    static func placeKey(city: String, nameZH: String, nameEN: String, placeID: String? = nil) -> String? {
        let names = [normalized(nameZH), normalized(nameEN)].filter { !$0.isEmpty }
        if let stops = cities.first(where: { $0.id == city })?.stops {
            let matches = stops.filter {
                names.contains(normalized($0.nameZH)) || names.contains(normalized($0.nameEN))
            }
            if matches.count == 1 { return matches.first?.id }
        }
        if let placeID, !placeID.isEmpty { return "place:" + placeID }
        return names.first.map { "name:" + $0 }
    }

    private static func normalized(_ text: String) -> String {
        text.trimmingCharacters(in: .whitespacesAndNewlines).precomposedStringWithCanonicalMapping.lowercased()
    }
}
