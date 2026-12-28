import Foundation
#if os(iOS)
import CJMessageHTTP
#endif

/// A place returned by the Hong Kong NEARBY.1 relay (Gaode around search). Coordinates are GCJ-02.
struct LioNearbyPOI: Identifiable, Hashable, Sendable {
    let id: String
    let name: String
    let address: String?
    /// Explicit administrative city name reported by the relay when present (D01).
    let city: String?
    let category: LioNearbyPlace.Category?
    let coordinate: LioTaxiPlace.Coordinate
    let meters: Int?
    let rating: String?
    let cost: String?
    let hours: String?
    let photo: URL?

    init(
        id: String,
        name: String,
        address: String?,
        city: String? = nil,
        category: LioNearbyPlace.Category?,
        coordinate: LioTaxiPlace.Coordinate,
        meters: Int?,
        rating: String?,
        cost: String?,
        hours: String?,
        photo: URL?
    ) {
        self.id = id
        self.name = name
        self.address = address
        self.city = city
        self.category = category
        self.coordinate = coordinate
        self.meters = meters
        self.rating = rating
        self.cost = cost
        self.hours = hours
        self.photo = photo
    }

    /// Confirmed canonical city key parsed strictly from explicit `city` or administrative prefix of `address` (D01).
    /// Never guesses a city from coordinates or street names (such as "上海路" or "北京路").
    var confirmedCityKey: String? {
        LioNearbyCityParser.confirmedCityKey(city: city, address: address)
    }

    /// Gaode type codes: 0505 coffee and tea houses, 05 food, 11 scenic spots, 06 shopping;
    /// 1603 ATMs, 090601 pharmacies, 2003 public toilets. Luggage storage has no code: it is found by name.
    static func category(typeCode: String) -> LioNearbyPlace.Category? {
        if typeCode.hasPrefix("1603") { return .atm }
        if typeCode.hasPrefix("090601") { return .pharmacy }
        if typeCode.hasPrefix("2003") { return .toilet }
        if typeCode.hasPrefix("0505") { return .coffee }
        if typeCode.hasPrefix("05") { return .food }
        if typeCode.hasPrefix("11") { return .sights }
        if typeCode.hasPrefix("06") { return .shopping }
        return nil
    }

    var taxiPlace: LioTaxiPlace {
        LioTaxiPlace(nameZH: name, nameEN: name, addressZH: address, coordinate: coordinate)
    }
}

struct LioNearbyQuery: Equatable, Sendable {
    static let radii = [500, 1000, 3000]

    let center: LioTaxiPlace.Coordinate
    let categories: Set<LioNearbyPlace.Category>
    let radius: Int
    let nearest: Bool
}

enum LioNearbyFailure: Error, Equatable {
    case locationDenied, signInRequired, notEnabled, quotaExceeded, rateLimited, timedOut, unavailable
    /// #1748: the in-app location choice has not been made (or was turned off).
    case consentNeeded
    /// Device or requested coordinate is outside mainland China (e.g., Cupertino review).
    case outsideMainland
}

enum LioNearbyWire {
    private static let version = "NEARBY.1"
    /// NEARBY.2 adds the essentials. Leisure searches stay on NEARBY.1, which the relay keeps accepting unchanged.
    private static let essentialsVersion = "NEARBY.2"

    static func version(for categories: Set<LioNearbyPlace.Category>) -> String {
        categories.contains(where: \.isEssential) ? essentialsVersion : version
    }

    private struct Center: Encodable {
        let lat: Double
        let lng: Double
        let coordinateSystem: String

        enum CodingKeys: String, CodingKey { case lat, lng, coordinateSystem = "coordinate_system" }

        init(_ point: LioTaxiPlace.Coordinate) throws {
            guard (-90...90).contains(point.latitude), (-180...180).contains(point.longitude) else {
                throw LioNearbyFailure.unavailable
            }
            lat = point.latitude
            lng = point.longitude
            coordinateSystem = point.referenceSystem == .wgs84 ? "WGS-84" : "GCJ-02"
        }
    }

    private struct SearchRequest: Encodable {
        let version: String
        let requestID: String
        let center: Center
        let categories: [String]
        let radiusM: Int
        let sort: String

        enum CodingKeys: String, CodingKey {
            case version, requestID = "request_id", center, categories, radiusM = "radius_m", sort
        }
    }

    private struct ReverseRequest: Encodable {
        let version: String
        let requestID: String
        let center: Center

        enum CodingKeys: String, CodingKey { case version, requestID = "request_id", center }
    }

    private struct Item: Decodable {
        let id: String
        let nameZh: String
        let addressZh: String?
        let city: String?
        let cityZh: String?
        let cityName: String?
        let typeCode: String
        let lat: Double
        let lng: Double
        let coordinateSystem: String
        let distanceM: Int?
        let rating: String?
        let costCny: String?
        let openingHours: String?
        let photoUrl: String?

        enum CodingKeys: String, CodingKey {
            case id, nameZh, addressZh, city, cityZh, cityName, typeCode, lat, lng, coordinateSystem, distanceM, rating, costCny,
                 openingHours, photoUrl
        }

        init(from decoder: Decoder) throws {
            let row = try decoder.container(keyedBy: CodingKeys.self)
            id = try row.decode(String.self, forKey: .id)
            nameZh = try row.decode(String.self, forKey: .nameZh)
            addressZh = try row.decodeIfPresent(String.self, forKey: .addressZh)
            city = try? row.decodeIfPresent(String.self, forKey: .city)
            cityZh = try? row.decodeIfPresent(String.self, forKey: .cityZh)
            cityName = try? row.decodeIfPresent(String.self, forKey: .cityName)
            typeCode = try row.decode(String.self, forKey: .typeCode)
            lat = try row.decode(Double.self, forKey: .lat)
            lng = try row.decode(Double.self, forKey: .lng)
            coordinateSystem = try row.decode(String.self, forKey: .coordinateSystem)
            // Optional display fields never invalidate a place; an unexpected type is simply left out.
            distanceM = try? row.decodeIfPresent(Int.self, forKey: .distanceM)
            rating = try? row.decodeIfPresent(String.self, forKey: .rating)
            costCny = try? row.decodeIfPresent(String.self, forKey: .costCny)
            openingHours = try? row.decodeIfPresent(String.self, forKey: .openingHours)
            photoUrl = try? row.decodeIfPresent(String.self, forKey: .photoUrl)
        }
    }

    private struct SearchReply: Decodable {
        let version: String
        let source: String
        let status: String?
        let error: String?
        let items: [Item]
    }

    private struct ReverseReply: Decodable {
        let version: String
        let source: String
        let status: String?
        let error: String?
        let addressZh: String?
    }

    private struct ErrorBody: Decodable { let error: String }

    private static var decoder: JSONDecoder {
        let decoder = JSONDecoder()
        decoder.keyDecodingStrategy = .convertFromSnakeCase
        return decoder
    }

    private static var encoder: JSONEncoder {
        let encoder = JSONEncoder()
        encoder.outputFormatting = .sortedKeys
        return encoder
    }

    static func encodeSearch(_ query: LioNearbyQuery, requestID: UUID) throws -> Data {
        guard LioNearbyQuery.radii.contains(query.radius), !query.categories.isEmpty, query.categories.count <= 4,
              // Luggage storage and community services are searched by name and only on their own.
              !query.categories.contains(where: \.isSearchedByName) || query.categories.count == 1 else {
            throw LioNearbyFailure.unavailable
        }
        let ordered = LioNearbyPlace.Category.allCases.filter(query.categories.contains).map(\.rawValue)
        return try encoder.encode(SearchRequest(version: version(for: query.categories), requestID: requestID.uuidString.lowercased(),
                                                center: Center(query.center), categories: ordered,
                                                radiusM: query.radius, sort: query.nearest ? "distance" : "relevance"))
    }

    static func encodeReverse(_ center: LioTaxiPlace.Coordinate, requestID: UUID) throws -> Data {
        try encoder.encode(ReverseRequest(version: version, requestID: requestID.uuidString.lowercased(),
                                          center: Center(center)))
    }

    /// `requested` groups the results: an essentials search (one kind at a time) labels every place with that kind,
    /// since luggage storage is found by name and its places carry their own type codes; leisure kinds are told
    /// apart by type code as before.
    static func readPlaces(_ data: Data, requested: Set<LioNearbyPlace.Category> = Set(LioNearbyPlace.Category.leisure)) throws -> [LioNearbyPOI] {
        let reply = try decoder.decode(SearchReply.self, from: data)
        if reply.status == "outside_mainland" || reply.error == "outside_mainland" {
            throw LioNearbyFailure.outsideMainland
        }
        guard reply.version == version(for: requested), reply.source == "Gaode" else { throw LioNearbyFailure.unavailable }
        let only = requested.count == 1 ? requested.first.flatMap { $0.isEssential ? $0 : nil } : nil
        return try reply.items.map { item in
            let name = item.nameZh.trimmingCharacters(in: .whitespacesAndNewlines)
            guard !item.id.isEmpty, !name.isEmpty, item.coordinateSystem == "GCJ-02",
                  (-90...90).contains(item.lat), (-180...180).contains(item.lng) else {
                throw LioNearbyFailure.unavailable
            }
            let explicitCity = nonEmpty(item.cityZh) ?? nonEmpty(item.cityName) ?? nonEmpty(item.city)
            return LioNearbyPOI(
                id: item.id, name: name, address: nonEmpty(item.addressZh),
                city: explicitCity,
                category: only ?? LioNearbyPOI.category(typeCode: item.typeCode),
                coordinate: .init(latitude: item.lat, longitude: item.lng, referenceSystem: .gcj02),
                meters: item.distanceM.flatMap { $0 >= 0 ? $0 : nil },
                rating: nonEmpty(item.rating), cost: nonEmpty(item.costCny).map { "¥" + $0 },
                hours: nonEmpty(item.openingHours), photo: trustedPhoto(item.photoUrl))
        }
    }

    static func readAddress(_ data: Data) throws -> String? {
        let reply = try decoder.decode(ReverseReply.self, from: data)
        if reply.status == "outside_mainland" || reply.error == "outside_mainland" {
            throw LioNearbyFailure.outsideMainland
        }
        guard reply.version == version, reply.source == "Gaode" else { throw LioNearbyFailure.unavailable }
        return nonEmpty(reply.addressZh)
    }

    static func failure(status: Int, body: Data) -> LioNearbyFailure {
        let code = (try? decoder.decode(ErrorBody.self, from: body))?.error
        return switch (status, code) {
        case (401, _): .signInRequired
        case (403, "not_enabled"): .notEnabled
        case (422, "outside_mainland"): .outsideMainland
        case (429, "quota_exceeded"): .quotaExceeded
        case (429, _): .rateLimited
        case (504, _): .timedOut
        default: .unavailable
        }
    }

    private static func nonEmpty(_ value: String?) -> String? {
        guard let value = value?.trimmingCharacters(in: .whitespacesAndNewlines), !value.isEmpty else { return nil }
        return value
    }

    /// The relay already limits photos to Gaode hosts; the app checks again before loading one.
    private static func trustedPhoto(_ value: String?) -> URL? {
        guard let value, let url = URL(string: value), url.scheme == "https", let host = url.host,
              host.hasSuffix(".autonavi.com") || host.hasSuffix(".amap.com"), url.user == nil else { return nil }
        return url
    }
}

/// Strictly parses confirmed Chinese / English administrative city identifiers from explicit city names
/// or address prefixes without guessing from coordinates or matching street names (e.g. "北京路", "上海路") (D01).
enum LioNearbyCityParser {
    private static let provincePrefixRegex = try! NSRegularExpression(
        pattern: #"^(?:中国)?[\p{Han}]{2,6}(?:省|自治区|特别行政区)"#
    )
    private static let leadingCityRegex = try! NSRegularExpression(
        pattern: #"^([\p{Han}]{2,6})(?:市|自治州|地区|盟)"#
    )
    private static let nonCityPrefixes: Set<String> = [
        "超市", "夜市", "早市", "菜市", "农贸", "花鸟", "建材", "海鲜", "水果", "批发", "交易", "旧货", "二手",
    ]

    /// Returns a normalized confirmed city key (matching `LioPlace.city` slugs like `"beijing"`, `"shanghai"`,
    /// `"qingdao"`, `"suzhou"`, or the exact Chinese city name for non-catalog cities), or `nil` when no
    /// administrative city is explicitly stated.
    static func confirmedCityKey(city: String?, address: String?) -> String? {
        if let city = cleaned(city), let normalized = normalizeExplicitCityToken(city) {
            return normalized
        }
        if let address = cleaned(address), let parsed = extractCity(fromAddress: address) {
            return parsed
        }
        return nil
    }

    /// Normalizes a standalone city token (e.g. `"青岛市"`, `"Qingdao"`, `"beijing"`, `"日照市"`).
    static func normalizeExplicitCityToken(_ raw: String) -> String? {
        guard let text = cleaned(raw) else { return nil }
        if let known = exactCatalogCityID(text) { return known }
        let stripped = text.hasSuffix("市") && text.count > 1 ? String(text.dropLast()) : text
        if let known = exactCatalogCityID(stripped) { return known }
        return stripped.lowercased()
    }

    /// Extracts an administrative city ONLY from the province/city prefix of a Chinese address or
    /// trailing city component of an English address — never from street names like "北京路".
    static func extractCity(fromAddress address: String) -> String? {
        guard let trimmed = cleaned(address) else { return nil }
        var rest = trimmed
        let fullRange = NSRange(rest.startIndex..., in: rest)
        if let provMatch = provincePrefixRegex.firstMatch(in: rest, range: fullRange),
           let range = Range(provMatch.range, in: rest) {
            rest = String(rest[range.upperBound...]).trimmingCharacters(in: .whitespacesAndNewlines)
        }
        let restRange = NSRange(rest.startIndex..., in: rest)
        if let cityMatch = leadingCityRegex.firstMatch(in: rest, range: restRange),
           cityMatch.numberOfRanges >= 2,
           let tokenRange = Range(cityMatch.range(at: 1), in: rest) {
            let candidate = String(rest[tokenRange])
            let fullToken = (Range(cityMatch.range, in: rest)).map { String(rest[$0]) } ?? candidate
            if !nonCityPrefixes.contains(candidate), !nonCityPrefixes.contains(fullToken),
               !candidate.hasSuffix("区"), !candidate.hasSuffix("县"), !candidate.hasSuffix("路"), !candidate.hasSuffix("街") {
                return normalizeExplicitCityToken(candidate)
            }
        }
        // English comma-separated address (e.g. "1 Qinyu Rd, Shinan, Qingdao, China"):
        // check segments from the end, skipping country/postal/street tokens.
        let segments = trimmed.split(separator: ",").map { $0.trimmingCharacters(in: .whitespacesAndNewlines) }
        if segments.count >= 2 {
            for segment in segments.reversed() {
                let lower = segment.lowercased()
                if lower == "china" || lower == "p.r. china" || lower == "prc" || lower.allSatisfy(\.isNumber) {
                    continue
                }
                if let known = exactCatalogCityID(segment) { return known }
            }
        }
        return nil
    }

    private static func exactCatalogCityID(_ text: String) -> String? {
        let lower = text.lowercased()
        let strippedZH = text.hasSuffix("市") && text.count > 1 ? String(text.dropLast()) : text
        if let metro = LioMetroCity.allCases.first(where: {
            $0.id == lower || $0.nameEN.lowercased() == lower || $0.nameZH == text || $0.nameZH == strippedZH
        }) {
            return metro.id
        }
        if LioPicksCatalog.hasKnownCity(lower) { return lower }
        if let pick = LioStayFilter.cities.first(where: {
            $0.en.lowercased() == lower || $0.zh == text || $0.zh == strippedZH
        }) {
            return pick.id
        }
        return nil
    }

    private static func cleaned(_ value: String?) -> String? {
        guard let trimmed = value?.trimmingCharacters(in: .whitespacesAndNewlines), !trimmed.isEmpty else {
            return nil
        }
        return trimmed
    }
}

@MainActor public struct LioNearbyRelayClient {
    typealias Exchange = @MainActor (URLRequest) async throws -> (Data, URLResponse)
    private enum Operation: String { case search, reverse }

    private let baseURL: URL
    private let isCurrent: @MainActor () -> Bool
    private let bearer: @MainActor () -> String?
    private let newRequestID: @MainActor () -> UUID
    private let exchange: Exchange

    init(baseURL: URL, isCurrent: @escaping @MainActor () -> Bool, bearer: @escaping @MainActor () -> String?,
         newRequestID: @escaping @MainActor () -> UUID = { UUID() }, exchange: @escaping Exchange) {
        self.baseURL = baseURL
        self.isCurrent = isCurrent
        self.bearer = bearer
        self.newRequestID = newRequestID
        self.exchange = exchange
    }

    var permitsLocalAccess: Bool { isCurrent() }

    func requireCurrentSession() throws {
        guard isCurrent() else { throw CancellationError() }
        try Task.checkCancellation()
    }

    func search(_ query: LioNearbyQuery) async throws -> [LioNearbyPOI] {
        guard !query.categories.isEmpty else { return [] }
        let body = try LioNearbyWire.encodeSearch(query, requestID: newRequestID())
        return try LioNearbyWire.readPlaces(try await post(.search, body: body), requested: query.categories)
    }

    func reverse(_ center: LioTaxiPlace.Coordinate) async throws -> String? {
        let body = try LioNearbyWire.encodeReverse(center, requestID: newRequestID())
        return try LioNearbyWire.readAddress(try await post(.reverse, body: body))
    }

    /// Metro station surroundings (METRO-NEARBY.1, #1450): the same signed-in relay and limits, its own route.
    func metroNearby(_ body: Data) async throws -> Data {
        try await send(to: baseURL.appending(path: "v1/tools/metro/nearby"), body: body)
    }

    private func post(_ operation: Operation, body: Data) async throws -> Data {
        try await send(to: baseURL.appending(path: "v1/tools/nearby").appending(path: operation.rawValue), body: body)
    }

    private func send(to url: URL, body: Data) async throws -> Data {
        try Task.checkCancellation()
        guard isCurrent(), let token = bearer(), !token.isEmpty else { throw LioNearbyFailure.signInRequired }
        var request = URLRequest(url: url, timeoutInterval: 30)
        request.httpMethod = "POST"
        request.setValue("application/json", forHTTPHeaderField: "Content-Type")
        request.setValue("Bearer " + token, forHTTPHeaderField: "Authorization")
        request.httpBody = body

        let data: Data
        let response: URLResponse
        do {
            (data, response) = try await exchange(request)
        } catch {
            try requireCurrentSession()
            if (error as? URLError)?.code == .timedOut { throw LioNearbyFailure.timedOut }
            throw error
        }
        try requireCurrentSession()
        guard let http = response as? HTTPURLResponse, http.url == url else { throw LioNearbyFailure.unavailable }
        guard http.statusCode == 200 else { throw LioNearbyWire.failure(status: http.statusCode, body: data) }
        return data
    }
}

#if os(iOS)
extension LioNearbyRelayClient {
    /// Internal testers only, when the build enables Nearby (`G2CNearbyEnabled`); the relay decides per account.
    public static func internalBeta(endpoint: MessageEndpoint, isCurrent: @escaping @MainActor () -> Bool,
                                    bearer: @escaping @MainActor () -> String?) -> LioNearbyRelayClient? {
        guard endpoint.allowsDemoBetaActivation,
              Bundle.main.object(forInfoDictionaryKey: "G2CNearbyEnabled") as? String == "YES" else { return nil }
        return LioNearbyRelayClient(baseURL: endpoint.url, isCurrent: isCurrent, bearer: bearer) { request in
            let policy = URLSessionConfiguration.ephemeral
            policy.timeoutIntervalForResource = 30
            policy.urlCache = nil
            policy.httpCookieStorage = nil
            policy.urlCredentialStorage = nil
            let delegate = LioRelayNoRedirect(bodyLength: 0, uploadFinished: nil)
            let session = URLSession(configuration: policy, delegate: delegate, delegateQueue: nil)
            defer { session.invalidateAndCancel() }
            let (stream, response) = try await session.bytes(for: request)
            let limit = endpoint.maximumResponseBytes
            guard response.expectedContentLength <= limit else { throw LioNearbyFailure.unavailable }
            var body = Data()
            for try await byte in stream {
                guard body.count < limit else { throw LioNearbyFailure.unavailable }
                body.append(byte)
            }
            return (body, response)
        }
    }
}
#endif
