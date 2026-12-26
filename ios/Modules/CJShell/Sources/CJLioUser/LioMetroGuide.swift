import Foundation

/// A mainland city with a metro (#1421, #1450). The list is the bundled maps themselves; every listed city
/// opens straight into its interactive map.
struct LioMetroCity: Hashable, Identifiable, Sendable {
    let id: String
    let nameZH: String
    let nameEN: String
    let provinceZH: String

    var rawValue: String { id }

    func name(in language: LioLanguage) -> String { language.text(nameEN, nameZH) }

    /// The city's Chinese name, shown on its card in both languages so travellers can match signs.
    var nativeName: String { nameZH }

    var identifier: String { "lio.metro.city." + id }

    /// The bundled interactive map in `Resources/Metro`.
    var mapResource: String? { "LioMetroMap.\(id).v1" }

    /// Taxi place search covers only some cities; elsewhere the station sheet offers directions only.
    var taxiCity: LioTaxiCity? { LioTaxiCity(rawValue: id) }

    /// The card's second line: the Chinese name to match signs, or the province for Chinese readers.
    func detail(in language: LioLanguage) -> String { language == .english ? nameZH : provinceZH }
}

extension LioMetroCity {
    static let indexSchema = "lio.metro.cities.v1"
    static let indexResource = "LioMetroCities.v1"

    /// Every city in the bundled catalogue: the best-known first, then the rest by pinyin (JT 2026-11-25).
    static let allCases: [LioMetroCity] = catalogue()

    private static let byID: [String: LioMetroCity] = Dictionary(uniqueKeysWithValues: allCases.map { ($0.id, $0) })

    static func named(_ id: String) -> LioMetroCity? { byID[id] }

    /// The bundled lightweight city-header index (`Resources/Metro/LioMetroCities.v1.tsv`, ~1.5 KB).
    static var indexURL: URL? { Bundle.module.url(forResource: indexResource, withExtension: "tsv", subdirectory: "Metro") }

    /// The bundled source notice for the maps (`Resources/Metro/NOTICE.md`).
    static var noticeURL: URL? { Bundle.module.url(forResource: "NOTICE", withExtension: "md", subdirectory: "Metro") }

    static func cities(matching query: String = "") -> [LioMetroCity] {
        let text = query.trimmingCharacters(in: .whitespacesAndNewlines)
        return allCases.filter { city in
            text.isEmpty || city.nameZH.localizedStandardContains(text) || city.nameEN.localizedStandardContains(text)
                || city.provinceZH.localizedStandardContains(text) || city.id.localizedStandardContains(text)
        }
    }

    /// Reads the lightweight ~1.5 KB city-header index (`LioMetroCities.v1.tsv`) when its city IDs match the
    /// bundled `LioMetroMap.<city>.v1.json` filenames — avoiding 1.1 MB of synchronous JSON parsing at startup or
    /// tab switch. Falls back to scanning the individual map files if a map file was added or removed out-of-band.
    static func catalogue() -> [LioMetroCity] {
        let bundledIDs = mapFileIDs
        if let url = indexURL,
           let data = try? Data(contentsOf: url),
           let indexed = try? readIndex(data),
           !bundledIDs.isEmpty,
           Set(indexed.map(\.id)) == bundledIDs {
            return indexed
        }
        return catalogueFromMapFiles()
    }

    /// Full scan of every bundled `LioMetroMap.*.v1.json` file; used only as a fallback and by data-parity tests.
    static func catalogueFromMapFiles() -> [LioMetroCity] {
        let entries = mapFiles.compactMap { try? read(entry: Data(contentsOf: $0)) }
        // One entry per city: a second file naming the same city is ignored instead of crashing the list.
        let featured = Dictionary(entries.compactMap { entry in entry.featured.map { (entry.city.id, $0) } },
                                  uniquingKeysWith: { first, _ in first })
        var seen = Set<String>()
        return sorted(entries.map(\.city).filter { seen.insert($0.id).inserted }, featured: featured)
    }

    /// The bundled map files, one per city, in file-name order.
    static var mapFiles: [URL] {
        (Bundle.module.urls(forResourcesWithExtension: "json", subdirectory: "Metro") ?? [])
            .filter { $0.lastPathComponent.hasPrefix("LioMetroMap.") }
            .sorted { $0.lastPathComponent < $1.lastPathComponent }
    }

    /// City IDs inferred purely from bundled `LioMetroMap.<id>.v1.json` filenames (0 file reads).
    static var mapFileIDs: Set<String> {
        let prefix = "LioMetroMap."
        let suffix = ".v1.json"
        return Set(mapFiles.compactMap { url -> String? in
            let name = url.lastPathComponent
            guard name.hasPrefix(prefix), name.hasSuffix(suffix) else { return nil }
            let id = String(name.dropFirst(prefix.count).dropLast(suffix.count))
            return id.isEmpty ? nil : id
        })
    }

    /// Validates and decodes a lightweight `LioMetroCities.v1.tsv` city-header index.
    /// Format: first line `schema=lio.metro.cities.v1`, followed by `id\tnameZH\tnameEN\tprovinceZH\t[featured]`.
    static func readIndex(_ data: Data) throws -> [LioMetroCity] {
        guard let text = String(data: data, encoding: .utf8) else {
            throw LioMetroMapFailure.unreadable
        }
        let lines = text.split(whereSeparator: \.isNewline).map(String.init)
        guard let header = lines.first, header == "schema=\(indexSchema)", lines.count > 1 else {
            throw LioMetroMapFailure.invalid("city index")
        }
        var featured: [String: Int] = [:]
        var seen = Set<String>()
        var cities: [LioMetroCity] = []
        cities.reserveCapacity(lines.count - 1)
        for line in lines.dropFirst() {
            let fields = line.split(separator: "\t", omittingEmptySubsequences: false).map(String.init)
            guard fields.count == 5 else { throw LioMetroMapFailure.invalid("city entry") }
            let (id, nameZH, nameEN, provinceZH, rankText) = (fields[0], fields[1], fields[2], fields[3], fields[4])
            guard !id.isEmpty, !nameZH.isEmpty, !nameEN.isEmpty, !provinceZH.isEmpty else {
                throw LioMetroMapFailure.invalid("city entry")
            }
            if !rankText.isEmpty {
                guard let rank = Int(rankText), rank >= 1 else { throw LioMetroMapFailure.invalid("city entry") }
                if featured[id] == nil { featured[id] = rank }
            }
            if seen.insert(id).inserted {
                cities.append(.init(id: id, nameZH: nameZH, nameEN: nameEN, provinceZH: provinceZH))
            }
        }
        guard !cities.isEmpty else { throw LioMetroMapFailure.invalid("city index") }
        return sorted(cities, featured: featured)
    }

    private struct Header: Decodable {
        struct Info: Decodable {
            let nameZH, nameEN, provinceZH: String
            let featured: Int?
        }
        let city: String
        let cityInfo: Info
    }

    /// Checks one map file's city entry at the boundary: an id, names in both languages and the province.
    /// `featured` (optional) puts a well-known city near the top of the list.
    static func read(entry data: Data) throws -> (city: LioMetroCity, featured: Int?) {
        guard let header = try? JSONDecoder().decode(Header.self, from: data) else { throw LioMetroMapFailure.unreadable }
        let info = header.cityInfo
        guard !header.city.isEmpty, !info.nameZH.isEmpty, !info.nameEN.isEmpty, !info.provinceZH.isEmpty else {
            throw LioMetroMapFailure.invalid("city entry")
        }
        if let rank = info.featured, rank < 1 { throw LioMetroMapFailure.invalid("city entry") }
        return (.init(id: header.city, nameZH: info.nameZH, nameEN: info.nameEN, provinceZH: info.provinceZH), info.featured)
    }

    /// Featured cities by their rank, then every other city by pinyin (the file id is the city's pinyin).
    static func sorted(_ cities: [LioMetroCity], featured: [String: Int]) -> [LioMetroCity] {
        cities.sorted { (featured[$0.id] ?? .max, $0.id) < (featured[$1.id] ?? .max, $1.id) }
    }
}
