#if DEBUG
import Foundation

/// Explicit acceptance fixture only. Never change the normal catalog's library-first rule.
enum LioStayCandidatePreview {
    static func load(arguments: [String] = ProcessInfo.processInfo.arguments) -> LioPlaceCatalog? {
        guard let pack = LioDevPlacesPack.load(arguments: arguments, environment: [:]),
              let library = LioPlaceRepository.resource(LioPlaceCatalog.libraryResource) else { return nil }
        let baseline = LioPlaceCatalog(library: library)
        guard !baseline.hotels.isEmpty else { return nil }
        let preview = LioPlaceCatalog(library: nil, developmentPack: pack.data)
        let cities = Set(LioStayFilter.cities.map(\.id))
        let hotels = preview.hotels
        let byCity = Dictionary(grouping: hotels, by: { $0.place.city })
        let ids = Set(hotels.map(\.id))
        guard pack.places.count == 60, hotels.count == 60,
              cities.allSatisfy({ byCity[$0]?.count == 10 }) else { return nil }
        for entry in baseline.entries {
            let original = entry.place
            if original.category == .hotel, let city = original.city, cities.contains(city) {
                guard let replacement = preview.entry(id: entry.id),
                      replacement.place.city == city, replacement.place.nameZH == original.nameZH,
                      replacement.place.nameEN == original.nameEN,
                      replacement.extras.acceptsForeigners == entry.extras.acceptsForeigners else { return nil }
            } else if ids.contains(entry.id) {
                return nil
            }
        }
        return LioPlaceCatalog(entries: baseline.entries.filter { !ids.contains($0.id) } + hotels)
    }
}
#endif
