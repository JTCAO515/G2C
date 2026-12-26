import Foundation
import os

/// The places the Stay and Explore tools offer (#2004, #2005): only what we have collected (the place library),
/// never a web-wide search. It adds to `LioPlace` (#1992) the few fields those tools sort and filter by and
/// `LioPlace` does not keep: tier, rank, hotel star and price band, whether the hotel serves foreign guests, and
/// the AMap id used to match a nearby search result with a place of ours.
///
/// Where the places come from:
/// 1. `LioPlaces.v1.json`, the App's slim copy of the reviewed library. In a release build this is all there is,
///    and until the library has reviewed entries it is empty, so every screen built on this has an empty state.
/// 2. Debug builds only: the development pack named by `--places-dev-pack <path>` (`LioDevPlacesPack`, unreviewed
///    candidates). Its places are marked as development data wherever they are shown.
struct LioPlaceCatalog: Sendable {
    /// Hotel price per night, the library's `price_band`.
    enum PriceBand: String, CaseIterable, Sendable {
        case under500 = "<500"
        case from500 = "500-1000"
        case from1000 = "1000-2000"
        case over2000 = ">2000"

        func title(_ language: LioLanguage) -> String {
            switch self {
            case .under500: language.text("Under ¥500", "¥500 以下")
            case .from500: language.text("¥500–1,000", "¥500–1000")
            case .from1000: language.text("¥1,000–2,000", "¥1000–2000")
            case .over2000: language.text("Over ¥2,000", "¥2000 以上")
            }
        }
    }

    struct Extras: Equatable, Sendable {
        /// `main` places come before `backup` ones.
        let isMainTier: Bool
        let rank: Int?
        /// Hotel star rating (1...5) when the library has one.
        let star: Int?
        let priceBand: PriceBand?
        /// `false` only when the library says the hotel does not serve foreign guests.
        let acceptsForeigners: Bool?
        let amapID: String?
    }

    struct Entry: Identifiable, Equatable, Sendable {
        let place: LioPlace
        let extras: Extras
        /// From the development pack: unreviewed, to be shown as development data.
        let isDevelopment: Bool
        var id: String { place.id }
    }

    let entries: [Entry]

    var isDevelopment: Bool { entries.contains { $0.isDevelopment } }
    var hotels: [Entry] { entries.filter { $0.place.category == .hotel } }

    /// The library places, then the development pack's places that the library does not already have.
    init(library: Data?, developmentPack: Data? = nil) {
        var seen = Set<String>()
        var entries: [Entry] = []
        for (data, isDevelopment) in [(library, false), (developmentPack, true)] {
            guard let data else { continue }
            for entry in Self.decodeEntries(in: data, isDevelopment: isDevelopment) where seen.insert(entry.id).inserted {
                entries.append(entry)
            }
        }
        self.entries = entries
    }

    init(entries: [Entry]) { self.entries = entries }

    /// Single-pass `JSONDecoder` decoding of both `LioPlace` and `Extras` from `data` (no second `JSONSerialization` pass).
    static func decodeEntries(in data: Data, isDevelopment: Bool = false) -> [Entry] {
        let decoder = JSONDecoder()
        let decoded: [DecodedRow]
        if let document = try? decoder.decode(DecodedDocument.self, from: data) {
            decoded = document.places.compactMap(\.value)
        } else if let bare = try? decoder.decode([Lossy<DecodedRow>].self, from: data) {
            decoded = bare.compactMap(\.value)
        } else {
            return []
        }
        var seen = Set<String>()
        var result: [Entry] = []
        result.reserveCapacity(decoded.count)
        for row in decoded where seen.insert(row.place.id).inserted {
            result.append(Entry(place: row.place, extras: row.extras, isDevelopment: isDevelopment))
        }
        return result
    }

    private struct DecodedDocument: Decodable {
        let places: [Lossy<DecodedRow>]
    }

    private struct DecodedRow: Decodable {
        private struct Key: CodingKey {
            let stringValue: String
            let intValue: Int? = nil
            init(_ value: String) { stringValue = value }
            init?(stringValue: String) { self.stringValue = stringValue }
            init?(intValue: Int) { nil }
        }

        private struct LocationAmap: Decodable {
            let amapID: String?
            init(from decoder: Decoder) throws {
                let c = try decoder.container(keyedBy: Key.self)
                amapID = try? c.decodeIfPresent(String.self, forKey: Key("amap_id"))
            }
        }

        let place: LioPlace
        let extras: Extras

        init(from decoder: Decoder) throws {
            let place = try LioPlace(from: decoder)
            let c = try decoder.container(keyedBy: Key.self)
            let tier = try? c.decodeIfPresent(String.self, forKey: Key("tier"))
            let rank = (try? c.decodeIfPresent(Int.self, forKey: Key("rank"))).flatMap { $0 > 0 ? $0 : nil }
            let star = (try? c.decodeIfPresent(Int.self, forKey: Key("star"))).flatMap { (1...5).contains($0) ? $0 : nil }
            let priceBand = (try? c.decodeIfPresent(String.self, forKey: Key("price_band"))).flatMap(PriceBand.init(rawValue:))
            let acceptsForeigners = try? c.decodeIfPresent(Bool.self, forKey: Key("accepts_foreigners"))
            let locationAmap = (try? c.decodeIfPresent(LocationAmap.self, forKey: Key("location")))?.amapID
            let topAmap = try? c.decodeIfPresent(String.self, forKey: Key("amap_id"))
            let amapID = [locationAmap, topAmap].lazy
                .compactMap { $0?.trimmingCharacters(in: .whitespacesAndNewlines) }
                .first { !$0.isEmpty }
            self.place = place
            self.extras = Extras(
                isMainTier: tier != "backup",
                rank: rank,
                star: star,
                priceBand: priceBand,
                acceptsForeigners: acceptsForeigners,
                amapID: amapID
            )
        }
    }

    func entry(id: String) -> Entry? { entries.first { $0.id == id } }

    /// A repository over these places, for the place page.
    var repository: LioPlaceRepository { LioPlaceRepository(catalog: self) }

    // MARK: Reading the extra fields

    /// Reads `tier`, `rank`, `star`, `price_band`, `accepts_foreigners` and the Amap id for each id (`location.amap_id`
    /// of a library entry or the dev pack, top-level `amap_id` of the App's slim copy). An
    /// entry or field that is missing or of another type just has no value; nothing here can make a file unreadable.
    static func extras(in data: Data) -> [String: Extras] {
        let object = try? JSONSerialization.jsonObject(with: data)
        let rows: [Any]
        if let document = object as? [String: Any], let places = document["places"] as? [Any] { rows = places }
        else if let bare = object as? [Any] { rows = bare }
        else { return [:] }
        var result: [String: Extras] = [:]
        for case let row as [String: Any] in rows {
            guard let id = row["id"] as? String, !id.isEmpty, result[id] == nil else { continue }
            let star = (row["star"] as? Int).flatMap { (1...5).contains($0) ? $0 : nil }
            let location = row["location"] as? [String: Any]
            let amapID = [location?["amap_id"], row["amap_id"]].lazy
                .compactMap { ($0 as? String)?.trimmingCharacters(in: .whitespacesAndNewlines) }.first { !$0.isEmpty }
            result[id] = Extras(
                isMainTier: (row["tier"] as? String) != "backup",
                rank: (row["rank"] as? Int).flatMap { $0 > 0 ? $0 : nil },
                star: star,
                priceBand: (row["price_band"] as? String).flatMap(PriceBand.init(rawValue:)),
                acceptsForeigners: row["accepts_foreigners"] as? Bool,
                amapID: amapID)
        }
        return result
    }

    // MARK: This build's catalog

    static let libraryResource = LioPlaceRepository.libraryResource

    /// The catalog this build shows: the single shared parsed `LioPlaces.v1.json`, plus in Debug builds the
    /// development pack when one was asked for.
    static let current: LioPlaceCatalog = {
        let baseEntries = LioBundledPlaces.entries
        #if DEBUG
        if let devData = developmentPackData() {
            var seen = Set(baseEntries.map(\.id))
            let extra = decodeEntries(in: devData, isDevelopment: true).filter { seen.insert($0.id).inserted }
            return LioPlaceCatalog(entries: baseEntries + extra)
        }
        #endif
        return LioPlaceCatalog(entries: baseEntries)
    }()

    #if DEBUG
    /// The pack's bytes, only when `LioDevPlacesPack` accepts it (right version, nothing marked as reviewed).
    static func developmentPackData(arguments: [String] = ProcessInfo.processInfo.arguments,
                                    environment: [String: String] = ProcessInfo.processInfo.environment) -> Data? {
        guard LioDevPlacesPack.load(arguments: arguments, environment: environment) != nil else { return nil }
        let path: String?
        if let at = arguments.firstIndex(of: LioDevPlacesPack.argument), at + 1 < arguments.count { path = arguments[at + 1] }
        else { path = environment[LioDevPlacesPack.environmentKey] }
        return path.flatMap { try? Data(contentsOf: URL(fileURLWithPath: $0)) }
    }
    #endif
}

extension LioPlaceCatalog.Extras {
    static let none = LioPlaceCatalog.Extras(isMainTier: true, rank: nil, star: nil, priceBand: nil,
                                             acceptsForeigners: nil, amapID: nil)
}

/// The tools built on the catalog (#2004, #2005) are off unless the build turns them on.
enum LioPlaceToolsFeature {
    static let infoKey = "G2CPlaceToolsEnabled"
    static func enabled(infoValue: Any?) -> Bool { infoValue as? String == "YES" }

    static var enabledInBuild: Bool {
        if enabled(infoValue: Bundle.main.object(forInfoDictionaryKey: infoKey)) { return true }
        #if DEBUG
        return ProcessInfo.processInfo.arguments.contains(LioDevPlacesPack.argument)
            || ProcessInfo.processInfo.arguments.contains("--lio-place-tools-preview")
        #else
        return false
        #endif
    }

    /// Decoupled Nearby catalog gate (`PR-W1-1`): drives `.nearby` (`LioExploreView` / `LioNearbyView`)
    /// without affecting `.convenience` (Nearby Essentials, gated only by `LioNearbyPlace.essentialsEnabled`).
    static var nearbyCatalogEnabled: Bool { enabledInBuild }

    /// Evaluates the Nearby catalog gate from explicit build info and debug arguments.
    static func nearbyCatalogEnabled(infoValue: Any?, arguments: [String] = []) -> Bool {
        if enabled(infoValue: infoValue) { return true }
        #if DEBUG
        return arguments.contains(LioDevPlacesPack.argument)
            || arguments.contains("--lio-place-tools-preview")
        #else
        return false
        #endif
    }

    /// Decoupled Stay card visibility (`PR-W1-1` / DEC-01): hidden once `Lio's Picks` is wired in Toolkit,
    /// moving Stay into `Lio's Picks → Hotels` while `go2china://tool/hotels?city=...` stays routable.
    static let standaloneStayCardShown = standaloneStayCardShown(picksInToolkit: true)

    static func standaloneStayCardShown(picksInToolkit: Bool) -> Bool {
        !picksInToolkit
    }

    /// JT-20261217-001 items 08-09: Stay and Nearby filter drawers, the Lio Recommended seal and Stay dates.
    /// Off unless the build turns it on; with it off the earlier chips and pages are unchanged.
    static let drawersInfoKey = "G2CPlaceDrawersEnabled"
    static var drawersInBuild: Bool {
        if enabled(infoValue: Bundle.main.object(forInfoDictionaryKey: drawersInfoKey)) { return true }
        #if DEBUG
        return ProcessInfo.processInfo.arguments.contains("--lio-place-drawers")
        #else
        return false
        #endif
    }
}

// MARK: - Stay (#2004)

/// The Stay tool's filters. A hotel with no value for a filter that is set is left out (a "500–1000" search should
/// not list hotels whose price we do not know).
struct LioStayFilter: Equatable, Sendable {
    struct City: Identifiable, Equatable, Sendable {
        let id: String
        let zh: String
        let en: String
    }

    /// The six cities the library covers, in the order the chips show them.
    static let cities: [City] = [
        City(id: "beijing", zh: "北京", en: "Beijing"), City(id: "shanghai", zh: "上海", en: "Shanghai"),
        City(id: "guangzhou", zh: "广州", en: "Guangzhou"), City(id: "shenzhen", zh: "深圳", en: "Shenzhen"),
        City(id: "chengdu", zh: "成都", en: "Chengdu"), City(id: "chongqing", zh: "重庆", en: "Chongqing"),
    ]

    var city: String?
    var band: LioPlaceCatalog.PriceBand?
    /// At least this many stars.
    var minimumStar: Int?

    var isFiltering: Bool { city != nil || band != nil || minimumStar != nil }

    /// Hotels that serve foreign guests and match, best first: main tier before backup, then library rank,
    /// then id so the order never jumps.
    func apply(to catalog: LioPlaceCatalog) -> [LioPlaceCatalog.Entry] {
        catalog.hotels.filter { entry in
            entry.extras.acceptsForeigners != false
                && (city == nil || entry.place.city == city)
                && (band == nil || entry.extras.priceBand == band)
                && (minimumStar == nil || (entry.extras.star ?? 0) >= minimumStar!)
        }
        .sorted { lhs, rhs in
            (lhs.extras.isMainTier ? 0 : 1, lhs.extras.rank ?? .max, lhs.id)
                < (rhs.extras.isMainTier ? 0 : 1, rhs.extras.rank ?? .max, rhs.id)
        }
    }

    /// Star filters only make sense when some hotel has a star rating.
    static func offersStars(in catalog: LioPlaceCatalog) -> Bool {
        catalog.hotels.contains { $0.extras.star != nil }
    }
}
