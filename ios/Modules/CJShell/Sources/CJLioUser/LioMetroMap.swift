import Foundation

/// Interactive metro map (#1450 item 2). Lines, station order, interchanges and the Chinese and
/// English station names come from each operator's own published data; the file records where and
/// when they were checked. Positions are schematic (drawn by station order), never geographic.
struct LioMetroMap: Equatable, Sendable {
    struct Source: Equatable, Sendable {
        let operatorZH: String
        let operatorEN: String
        let urls: [URL]
        /// `yyyy-MM-dd`, the day the data was last compared with the operator's site.
        let checkedOn: String
        /// Where the English names come from when the operator publishes none (#1450, JT 2026-11-25:
        /// find English first, then pinyin).
        let english: English?
        /// The map layout a city's file was drawn from when it is not the operator's own (#1450, JT
        /// 2026-11-25: AMap's network maps, made into our own bundled maps).
        let provider: Provider?

        struct Provider: Equatable, Sendable {
            let nameZH: String
            let nameEN: String
        }

        struct English: Equatable, Sendable {
            let nameZH: String
            let nameEN: String
            let url: URL
        }

        func name(in language: LioLanguage) -> String { language.text(operatorEN, operatorZH) }
    }

    struct Line: Equatable, Identifiable, Sendable {
        let id: String
        let nameZH: String
        let nameEN: String
        /// `#RRGGBB`, the operator's own line colour.
        let color: String
        /// A loop line runs from its last station back to its first.
        let loop: Bool
        /// Station IDs in running order; a branch is its own segment sharing the junction station.
        let segments: [[String]]

        func name(in language: LioLanguage) -> String { language.text(nameEN, nameZH) }

        /// Neighbouring station pairs, including the closing pair of a loop.
        var edges: [(String, String)] {
            segments.flatMap { segment in
                let ids = loop && segments.count == 1 ? segment + [segment[0]] : segment
                return Array(zip(ids, ids.dropFirst()))
            }
        }

        var rgb: (red: Double, green: Double, blue: Double) {
            let value = Int(color.dropFirst(), radix: 16) ?? 0
            return (Double((value >> 16) & 0xFF) / 255, Double((value >> 8) & 0xFF) / 255, Double(value & 0xFF) / 255)
        }
    }

    struct Station: Equatable, Identifiable, Hashable, Sendable {
        let id: String
        let nameZH: String
        let nameEN: String
        /// Schematic position in map units, inside the map's canvas.
        let x: Double
        let y: Double
        /// Every line that stops here, in the order the file lists the lines.
        let lines: [String]
        /// Where the station really is (GCJ-02, AMap's station point), for searching its surroundings.
        /// Missing for the few stations AMap's network data does not have yet.
        var geo: LioTaxiPlace.Coordinate? = nil

        var isInterchange: Bool { lines.count > 1 }

        func name(in language: LioLanguage) -> String { language.text(nameEN, nameZH) }
    }

    /// A river or other water drawn behind the lines (#1450 look). Schematic: it follows the
    /// drawing through points between stations on its two banks, not the real shoreline.
    struct Water: Equatable, Sendable {
        let nameZH: String
        let nameEN: String
        let points: [(x: Double, y: Double)]

        func name(in language: LioLanguage) -> String { language.text(nameEN, nameZH) }

        static func == (lhs: Self, rhs: Self) -> Bool {
            lhs.nameZH == rhs.nameZH && lhs.nameEN == rhs.nameEN
                && lhs.points.map(\.x) == rhs.points.map(\.x) && lhs.points.map(\.y) == rhs.points.map(\.y)
        }
    }

    let city: LioMetroCity
    let source: Source
    let width: Double
    let height: Double
    let lines: [Line]
    let stations: [Station]
    let water: [Water]
    private let stationIndex: [String: Int]
    private let lineIndex: [String: Int]

    func station(_ id: String) -> Station? { stationIndex[id].map { stations[$0] } }
    func line(_ id: String) -> Line? { lineIndex[id].map { lines[$0] } }
    func lines(at station: Station) -> [Line] { station.lines.compactMap(line) }

    /// The station closest to a point in map units, if one lies within `radius`.
    func station(nearX x: Double, y: Double, radius: Double) -> Station? {
        var best: (Station, Double)?
        for station in stations {
            let distance = hypot(station.x - x, station.y - y)
            if distance <= radius, distance < (best?.1 ?? .infinity) { best = (station, distance) }
        }
        return best?.0
    }

    /// Stations whose Chinese or English name contains the query, interchanges first.
    func stations(matching query: String) -> [Station] {
        let text = query.trimmingCharacters(in: .whitespacesAndNewlines)
        let found = text.isEmpty ? stations : stations.filter {
            $0.nameZH.localizedStandardContains(text) || $0.nameEN.localizedStandardContains(text)
        }
        return found.sorted { ($0.isInterchange ? 0 : 1, $0.nameEN) < ($1.isInterchange ? 0 : 1, $1.nameEN) }
    }

    /// What a traveller types into a map or taxi app to find this station.
    func searchName(for station: Station) -> String { station.nameZH + "地铁站" }
}

enum LioMetroMapFailure: Error, Equatable {
    case missing
    case unreadable
    case invalid(String)
}

extension LioMetroMap {
    static let schema = "lio.metro.v1"

    private final class CacheBox: NSObject {
        let map: LioMetroMap
        init(_ map: LioMetroMap) { self.map = map }
    }

    private final class BundledCacheStorage: @unchecked Sendable {
        let cache: NSCache<NSString, CacheBox>
        init() {
            let cache = NSCache<NSString, CacheBox>()
            cache.countLimit = 12
            self.cache = cache
        }
    }

    private static let bundledCache = BundledCacheStorage()

    static func cachedBundled(_ city: LioMetroCity) -> LioMetroMap? {
        guard let cached = bundledCache.cache.object(forKey: city.id as NSString)?.map,
              cached.city == city else {
            return nil
        }
        return cached
    }

    static func clearBundledCache() {
        bundledCache.cache.removeAllObjects()
    }

    static func bundled(_ city: LioMetroCity) throws -> LioMetroMap {
        if let cached = cachedBundled(city) { return cached }
        guard let name = city.mapResource,
              let url = Bundle.module.url(forResource: name, withExtension: "json", subdirectory: "Metro") else {
            throw LioMetroMapFailure.missing
        }
        let decoded = try read(Data(contentsOf: url), city: city)
        bundledCache.cache.setObject(CacheBox(decoded), forKey: city.id as NSString)
        return decoded
    }

    private struct File: Decodable {
        struct Source: Decodable {
            let operatorZH, operatorEN: String
            let urls: [String]
            let checkedOn: String
            let englishZH, englishEN, englishURL: String?
            let providerZH, providerEN: String?
        }
        struct Canvas: Decodable { let width, height: Double }
        struct Line: Decodable {
            let id, nameZH, nameEN, color: String
            let loop: Bool
            let segments: [[String]]
        }
        struct Station: Decodable {
            let id, nameZH, nameEN: String
            let x, y: Double
            let geo: [Double]?
            let lines: [String]
        }
        let schema: String
        let city: String
        let source: Source
        struct Water: Decodable { let nameZH, nameEN: String; let points: [[Double]] }
        let canvas: Canvas
        let lines: [Line]
        let stations: [Station]
        let water: [Water]?
    }

    /// Decodes and checks a map file: every line has stations, names exist in both languages,
    /// colours are valid, and a station's lines agree with the lines that list it.
    static func read(_ data: Data, city: LioMetroCity) throws -> LioMetroMap {
        guard let file = try? JSONDecoder().decode(File.self, from: data) else { throw LioMetroMapFailure.unreadable }
        guard file.schema == schema else { throw LioMetroMapFailure.invalid("schema") }
        guard file.city == city.id else { throw LioMetroMapFailure.invalid("city") }
        let urls = file.source.urls.compactMap(URL.init(string:))
        guard !file.source.operatorZH.isEmpty, !file.source.operatorEN.isEmpty, !urls.isEmpty,
              urls.count == file.source.urls.count, urls.allSatisfy({ $0.scheme == "https" && $0.host != nil }),
              isDay(file.source.checkedOn) else { throw LioMetroMapFailure.invalid("source") }
        let english: Source.English?
        switch (file.source.englishZH, file.source.englishEN, file.source.englishURL.flatMap(URL.init(string:))) {
        case (nil, nil, nil) where file.source.englishURL == nil:
            english = nil
        case let (zh?, en?, url?) where !zh.isEmpty && !en.isEmpty && url.scheme == "https" && url.host != nil:
            english = .init(nameZH: zh, nameEN: en, url: url)
        default:
            throw LioMetroMapFailure.invalid("source")
        }
        let provider: Source.Provider?
        switch (file.source.providerZH, file.source.providerEN) {
        case (nil, nil): provider = nil
        case let (zh?, en?) where !zh.isEmpty && !en.isEmpty: provider = .init(nameZH: zh, nameEN: en)
        default: throw LioMetroMapFailure.invalid("source")
        }
        guard file.canvas.width > 0, file.canvas.height > 0, !file.lines.isEmpty, !file.stations.isEmpty else {
            throw LioMetroMapFailure.invalid("empty")
        }
        let stationIDs = file.stations.map(\.id), lineIDs = file.lines.map(\.id)
        guard Set(stationIDs).count == stationIDs.count else { throw LioMetroMapFailure.invalid("duplicate station") }
        guard Set(lineIDs).count == lineIDs.count else { throw LioMetroMapFailure.invalid("duplicate line") }
        let known = Set(stationIDs)
        var listed: [String: [String]] = [:]
        for line in file.lines {
            guard !line.nameZH.isEmpty, !line.nameEN.isEmpty, isColor(line.color), !line.segments.isEmpty,
                  line.segments.allSatisfy({ $0.count >= 2 && $0.allSatisfy(known.contains) }) else {
                throw LioMetroMapFailure.invalid("line \(line.id)")
            }
            for id in Set(line.segments.joined()) { listed[id, default: []].append(line.id) }
        }
        for station in file.stations {
            guard !station.nameZH.trimmingCharacters(in: .whitespaces).isEmpty,
                  !station.nameEN.trimmingCharacters(in: .whitespaces).isEmpty,
                  (0...file.canvas.width).contains(station.x), (0...file.canvas.height).contains(station.y) else {
                throw LioMetroMapFailure.invalid("station \(station.id)")
            }
            guard station.lines == (listed[station.id] ?? []) else {
                throw LioMetroMapFailure.invalid("station lines \(station.id)")
            }
            // A position is [longitude, latitude] inside mainland China's range, or absent.
            if let geo = station.geo {
                guard geo.count == 2, (73.0...136.0).contains(geo[0]), (3.0...54.0).contains(geo[1]) else {
                    throw LioMetroMapFailure.invalid("station position \(station.id)")
                }
            }
        }
        let names = file.stations.map(\.nameZH)
        guard Set(names).count == names.count else { throw LioMetroMapFailure.invalid("duplicate name") }
        let water = try (file.water ?? []).map { item -> Water in
            guard !item.nameZH.trimmingCharacters(in: .whitespaces).isEmpty,
                  !item.nameEN.trimmingCharacters(in: .whitespaces).isEmpty, item.points.count >= 2,
                  item.points.allSatisfy({ $0.count == 2 && (0...file.canvas.width).contains($0[0])
                      && (0...file.canvas.height).contains($0[1]) }) else {
                throw LioMetroMapFailure.invalid("water \(item.nameZH)")
            }
            return Water(nameZH: item.nameZH, nameEN: item.nameEN, points: item.points.map { ($0[0], $0[1]) })
        }

        let stations = file.stations.map {
            Station(id: $0.id, nameZH: $0.nameZH, nameEN: $0.nameEN, x: $0.x, y: $0.y, lines: $0.lines,
                    geo: $0.geo.map { .init(latitude: $0[1], longitude: $0[0], referenceSystem: .gcj02) })
        }
        let lines = file.lines.map {
            Line(id: $0.id, nameZH: $0.nameZH, nameEN: $0.nameEN, color: $0.color, loop: $0.loop, segments: $0.segments)
        }
        return LioMetroMap(
            city: city,
            source: .init(operatorZH: file.source.operatorZH, operatorEN: file.source.operatorEN, urls: urls,
                          checkedOn: file.source.checkedOn, english: english, provider: provider),
            width: file.canvas.width, height: file.canvas.height, lines: lines, stations: stations, water: water,
            stationIndex: Dictionary(uniqueKeysWithValues: stations.enumerated().map { ($1.id, $0) }),
            lineIndex: Dictionary(uniqueKeysWithValues: lines.enumerated().map { ($1.id, $0) })
        )
    }

    static func isColor(_ value: String) -> Bool {
        value.count == 7 && value.first == "#" && value.dropFirst().allSatisfy(\.isHexDigit)
    }

    private static func isDay(_ value: String) -> Bool { day(value) != nil }

    private static func day(_ value: String) -> Date? {
        LioCachedFormatters.isoDayShanghai.withFormatter { $0.date(from: value) }
    }

    /// "Source: Beijing Subway official site, checked 24 Nov 2026" in the reader's language.
    func sourceLine(in language: LioLanguage) -> String {
        let parts = source.checkedOn.split(separator: "-").compactMap { Int($0) }
        let checked: String
        if parts.count == 3 {
            let months = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]
            checked = language.text("\(parts[2]) \(months[parts[1] - 1]) \(parts[0])", "\(parts[0])年\(parts[1])月\(parts[2])日")
        } else {
            checked = source.checkedOn
        }
        let english = source.english.map {
            language.text(" English names: \($0.nameEN).", "英文站名：\($0.nameZH)。")
        } ?? ""
        if let provider = source.provider {
            return language.text(
                "Lines and stations: based on \(provider.nameEN), checked \(checked).\(english) Schematic, not to scale.",
                "线路与站点：参考\(provider.nameZH)，核对于\(checked)。\(english)示意图，不按比例。"
            )
        }
        return language.text(
            "Lines and stations: \(source.operatorEN) official website, checked \(checked).\(english) Schematic, not to scale.",
            "线路与站点：\(source.operatorZH)官网，核对于\(checked)。\(english)示意图，不按比例。"
        )
    }
}

/// What the station sheet does with a station: pick the taxi destination and build map links.
enum LioMetroStationAction {
    /// Prefer a result named after the station; otherwise the search's own first answer.
    static func bestPlace(_ places: [LioTaxiPlace], for station: LioMetroMap.Station) -> LioTaxiPlace? {
        places.first { $0.nameZH.contains(station.nameZH) && $0.nameZH.contains("站") }
            ?? places.first { $0.nameZH.contains(station.nameZH) }
            ?? places.first
    }

    /// AMap searches by name (no coordinates are bundled); Apple Maps is the fallback.
    static func directionURLs(cityZH: String, name: String) -> [URL] {
        var amap = URLComponents(string: "iosamap://poi")!
        amap.queryItems = [.init(name: "sourceApplication", value: "Go2China"), .init(name: "name", value: cityZH + name),
                           .init(name: "dev", value: "0")]
        var apple = URLComponents(string: "https://maps.apple.com/")!
        apple.queryItems = [.init(name: "q", value: cityZH + name)]
        return [amap.url, apple.url].compactMap { $0 }
    }
}

/// Zoom and pan of the map on screen (#1450). The view commits a viewport only when a gesture
/// ends or a zoom button is pressed; a live pinch or drag is drawn on top of it, so a gesture the
/// system cancels simply disappears instead of leaving stale state for the next one.
struct LioMetroViewport: Equatable {
    static let maximumZoom: CGFloat = 12

    var zoom: CGFloat = 1
    /// Offset of the map's centre from the view's centre, in points.
    var pan: CGSize = .zero

    /// Zoom by `magnification` about `anchor` (an offset from the view's centre), keeping the
    /// point under the fingers where it is. Zoom stays between the whole map and `maximumZoom`.
    func pinched(by magnification: CGFloat, about anchor: CGPoint) -> Self {
        let newZoom = min(max(zoom * magnification, 1), Self.maximumZoom)
        let ratio = newZoom / zoom
        return Self(zoom: newZoom, pan: CGSize(width: anchor.x - (anchor.x - pan.width) * ratio,
                                               height: anchor.y - (anchor.y - pan.height) * ratio))
    }

    func dragged(by translation: CGSize) -> Self {
        Self(zoom: zoom, pan: CGSize(width: pan.width + translation.width, height: pan.height + translation.height))
    }

    /// What is on screen while gestures are live: the drag first, then the pinch about its anchor.
    func showing(magnification: CGFloat?, anchor: CGPoint, drag: CGSize) -> Self {
        let moved = dragged(by: drag)
        return magnification.map { moved.pinched(by: $0, about: anchor) } ?? moved
    }

    /// The viewport to keep when a pinch ends while a drag may still be live, chosen so the
    /// picture does not move: drawing it with that drag gives what was just on screen.
    func endingPinch(by magnification: CGFloat, about anchor: CGPoint, liveDrag: CGSize) -> Self {
        let shown = showing(magnification: magnification, anchor: anchor, drag: liveDrag)
        return shown.dragged(by: CGSize(width: -liveDrag.width, height: -liveDrag.height))
    }

    /// Keep at least a quarter of the view covered by the map. `content` is the map's size in
    /// points at zoom 1 (fitted to the view).
    func clamped(content: CGSize, view: CGSize) -> Self {
        let limitX = max(0, (content.width * zoom - view.width) / 2) + view.width * 0.25
        let limitY = max(0, (content.height * zoom - view.height) / 2) + view.height * 0.25
        return Self(zoom: zoom, pan: CGSize(width: min(max(pan.width, -limitX), limitX),
                                            height: min(max(pan.height, -limitY), limitY)))
    }
}

// MARK: Opening view (#2008)

extension LioMetroMap {
    /// Where the map opens: the centre of the city at a readable size, rather than the whole network squeezed to
    /// a phone (C5 advice: a first-time visitor needs the central stations legible; "Whole map" is one tap away).
    struct Focus: Equatable, Sendable {
        let x: Double
        let y: Double
        let zoom: Double
    }

    /// Networks with fewer stations than this fit a phone whole and open that way.
    static let centreFocusMinimumStations = 80
    static let centreFocusZoom = 2.6

    /// Stations whose middle is "the centre" for the best-known cities (C5, 2026-11-27): Beijing inside the
    /// Line 2 ring, Shanghai People's Square to Lujiazui, Guangzhou around the Pearl River, Shenzhen Futian to
    /// Luohu, Chengdu Tianfu Square, Chongqing Jiefangbei to Liangluhou. Other cities use their densest
    /// cluster of interchanges.
    static let centreStations: [String: [String]] = [
        "beijing": ["西直门", "东直门", "崇文门", "宣武门"],
        "shanghai": ["人民广场", "陆家嘴"],
        "guangzhou": ["体育西路", "珠江新城", "公园前", "昌岗"],
        "shenzhen": ["福田", "老街", "购物公园", "会展中心"],
        "chengdu": ["天府广场"],
        "chongqing": ["两路口", "较场口", "小什字"],
    ]

    /// `nil` for a small network, which opens whole.
    var centreFocus: Focus? {
        guard stations.count >= Self.centreFocusMinimumStations else { return nil }
        let named = (Self.centreStations[city.id] ?? []).compactMap { name in stations.first { $0.nameZH == name } }
        if !named.isEmpty {
            return Focus(x: named.map(\.x).reduce(0, +) / Double(named.count),
                         y: named.map(\.y).reduce(0, +) / Double(named.count), zoom: Self.centreFocusZoom)
        }
        let interchanges = stations.filter(\.isInterchange)
        guard !interchanges.isEmpty else { return nil }
        let reach = max(width, height) * 0.15
        // Count each interchange's neighbours once (the view asks on every draw), then take the busiest.
        let crowd = interchanges.map { station in
            interchanges.reduce(0) { $0 + (hypot($1.x - station.x, $1.y - station.y) <= reach ? 1 : 0) }
        }
        let densest = crowd.indices.max { crowd[$0] < crowd[$1] }.map { interchanges[$0] }
        return densest.map { Focus(x: $0.x, y: $0.y, zoom: Self.centreFocusZoom) }
    }
}

#if canImport(CoreGraphics)
import CoreGraphics

extension LioMetroViewport {
    /// The viewport that puts `focus` in the middle of a view, zoomed as the focus asks.
    static func opening(on focus: LioMetroMap.Focus, map: LioMetroMap, view: CGSize) -> Self {
        let fit = min(view.width / map.width, view.height / map.height)
        guard fit.isFinite, fit > 0 else { return Self() }
        let zoom = min(max(CGFloat(focus.zoom), 1), maximumZoom)
        let unclamped = Self(zoom: zoom, pan: CGSize(width: -(focus.x - map.width / 2) * fit * zoom,
                                                     height: -(focus.y - map.height / 2) * fit * zoom))
        return unclamped.clamped(content: CGSize(width: map.width * fit, height: map.height * fit), view: view)
    }
}
#endif
