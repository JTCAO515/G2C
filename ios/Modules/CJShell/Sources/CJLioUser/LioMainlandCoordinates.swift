import Foundation

/// Mainland China coordinate utilities, GCJ-02 <-> WGS-84 conversion, and sample city presets
/// for travellers previewing China-focused tools from overseas (e.g., Cupertino).
public enum LioMainlandCoordinates {
    private static let earthSemiMajorAxis = 6_378_245.0
    private static let earthEccentricitySquared = 0.00669342162296594323

    private static let mainlandTimeZones: Set<String> = [
        "Asia/Shanghai",
        "Asia/Chongqing",
        "Asia/Harbin",
        "Asia/Urumqi",
        "Asia/Kashgar",
    ]

    /// Precise 16-vertex Hong Kong SAR exclusion polygon following the Shenzhen Bay / Shenzhen River /
    /// Mirs Bay boundary so Shenzhen (Futian, Luohu, Nanshan, Shekou) stays inside mainland China while
    /// Hong Kong Island, Kowloon, New Territories, and Lantau/HKIA are excluded.
    private static let hongKongPolygon: [(Double, Double)] = [
        (22.1400, 113.8350),
        (22.2800, 113.8350),
        (22.3600, 113.8600),
        (22.4150, 113.8850),
        (22.4450, 113.9180),
        (22.4820, 113.9650),
        (22.5080, 114.0200),
        (22.5130, 114.0600),
        (22.5230, 114.0950),
        (22.5260, 114.1180),
        (22.5480, 114.1650),
        (22.5480, 114.2250),
        (22.5200, 114.2900),
        (22.4850, 114.4350),
        (22.3500, 114.4500),
        (22.1400, 114.4400),
        (22.1400, 113.8350),
    ]

    /// Precise 10-vertex Macao SAR exclusion polygon following the Border Gate (south of Zhuhai Gongbei)
    /// and Shizimen Waterway (east of Zhuhai Hengqin) so Zhuhai stays inside mainland China while Macao
    /// Peninsula, Taipa, Cotai, Airport, and Coloane are excluded.
    private static let macaoPolygon: [(Double, Double)] = [
        (22.2145, 113.5330),
        (22.2145, 113.5600),
        (22.1950, 113.5680),
        (22.1650, 113.6020),
        (22.1060, 113.6000),
        (22.1060, 113.5470),
        (22.1550, 113.5470),
        (22.1780, 113.5470),
        (22.1820, 113.5270),
        (22.2050, 113.5290),
        (22.2145, 113.5330),
    ]

    /// Taiwan main island + Penghu, Kinmen, and Matsu exclusion polygons (keeping Xiamen and Fujian coast inside).
    private static let taiwanPolygons: [[(Double, Double)]] = [
        [
            (25.3200, 121.4500),
            (25.2500, 122.0500),
            (24.5000, 122.0500),
            (22.5000, 121.6500),
            (21.8500, 120.8500),
            (22.4000, 120.1500),
            (23.2000, 119.3500),
            (23.8000, 119.4500),
            (24.5500, 120.5500),
            (25.1800, 121.1800),
            (25.3200, 121.4500),
        ],
        [
            (24.5300, 118.2100),
            (24.5300, 118.4800),
            (24.3800, 118.4800),
            (24.3800, 118.2100),
            (24.5300, 118.2100),
        ],
        [
            (26.4000, 119.9000),
            (26.4000, 120.5500),
            (25.9200, 120.5500),
            (25.9200, 119.9000),
            (26.4000, 119.9000),
        ],
    ]

    private static func pointInPolygon(latitude: Double, longitude: Double, ring: [(Double, Double)]) -> Bool {
        guard ring.count >= 4 else { return false }
        var inside = false
        for i in 0..<(ring.count - 1) {
            let (y1, x1) = ring[i]
            let (y2, x2) = ring[i + 1]
            if (y1 > latitude) != (y2 > latitude),
               longitude < x1 + (x2 - x1) * (latitude - y1) / (y2 - y1) {
                inside.toggle()
            }
        }
        return inside
    }

    /// Mainland China geofence using precise Hong Kong, Macao, and Taiwan exclusion polygons so
    /// Shenzhen (Futian/Luohu/Nanshan/Shekou) and Zhuhai (Xiangzhou/Gongbei/Hengqin) stay inside
    /// while Hong Kong, Macao, Taiwan, and overseas regions return `false`.
    public static func isLikelyInMainlandChina(latitude: Double, longitude: Double) -> Bool {
        guard latitude.isFinite, longitude.isFinite else { return false }
        guard (18.0...53.6).contains(latitude), (73.4...135.1).contains(longitude) else {
            return false
        }
        if pointInPolygon(latitude: latitude, longitude: longitude, ring: hongKongPolygon) {
            return false
        }
        if pointInPolygon(latitude: latitude, longitude: longitude, ring: macaoPolygon) {
            return false
        }
        for polygon in taiwanPolygons where pointInPolygon(latitude: latitude, longitude: longitude, ring: polygon) {
            return false
        }
        return true
    }

    static func isLikelyInMainlandChina(_ coordinate: LioTaxiPlace.Coordinate) -> Bool {
        if coordinate.referenceSystem == .gcj02 {
            let wgs = gcj02ToWgs84(latitude: coordinate.latitude, longitude: coordinate.longitude)
            return isLikelyInMainlandChina(latitude: wgs.latitude, longitude: wgs.longitude)
        }
        return isLikelyInMainlandChina(latitude: coordinate.latitude, longitude: coordinate.longitude)
    }

    /// Converts WGS-84 to GCJ-02 inside mainland China; returns the input unchanged outside.
    public static func wgs84ToGcj02(latitude: Double, longitude: Double) -> (latitude: Double, longitude: Double) {
        guard isLikelyInMainlandChina(latitude: latitude, longitude: longitude) else {
            return (latitude, longitude)
        }
        let delta = gcjOffset(latitude: latitude, longitude: longitude)
        return (latitude + delta.dLat, longitude + delta.dLng)
    }

    /// High-precision iterative inverse converting GCJ-02 to WGS-84 (< 0.5 m error).
    public static func gcj02ToWgs84(latitude: Double, longitude: Double) -> (latitude: Double, longitude: Double) {
        guard isLikelyInMainlandChina(latitude: latitude, longitude: longitude) else {
            return (latitude, longitude)
        }
        var wgsLat = latitude
        var wgsLng = longitude
        for _ in 0..<5 {
            let delta = gcjOffset(latitude: wgsLat, longitude: wgsLng)
            let nextLat = latitude - delta.dLat
            let nextLng = longitude - delta.dLng
            if abs(nextLat - wgsLat) < 1e-8, abs(nextLng - wgsLng) < 1e-8 {
                wgsLat = nextLat
                wgsLng = nextLng
                break
            }
            wgsLat = nextLat
            wgsLng = nextLng
        }
        return (wgsLat, wgsLng)
    }

    /// Apple Maps serves GCJ-02 base tiles inside mainland China and WGS-84 tiles overseas.
    /// Convert GCJ-02 pins/polylines to WGS-84 when rendering on an overseas base map so
    /// markers never drift 300–700 m from roads and landmarks.
    public static func shouldDisplayWGS84(
        timeZoneIdentifier: String = TimeZone.current.identifier,
        userCoordinate: (latitude: Double, longitude: Double)? = nil,
        userCoordinateIsGCJ02: Bool = false
    ) -> Bool {
        if let userCoordinate {
            let check = userCoordinateIsGCJ02
                ? gcj02ToWgs84(latitude: userCoordinate.latitude, longitude: userCoordinate.longitude)
                : userCoordinate
            return !isLikelyInMainlandChina(latitude: check.latitude, longitude: check.longitude)
        }
        return !mainlandTimeZones.contains(timeZoneIdentifier)
    }

    public static func displayCoordinate(
        latitude: Double,
        longitude: Double,
        isGCJ02: Bool = true,
        useWGS84: Bool = shouldDisplayWGS84()
    ) -> (latitude: Double, longitude: Double) {
        guard isGCJ02, useWGS84 else { return (latitude, longitude) }
        return gcj02ToWgs84(latitude: latitude, longitude: longitude)
    }

    private static func gcjOffset(latitude: Double, longitude: Double) -> (dLat: Double, dLng: Double) {
        let x = longitude - 105.0
        let y = latitude - 35.0
        var dLat = transformLat(x: x, y: y)
        var dLng = transformLng(x: x, y: y)
        let radLat = latitude / 180.0 * .pi
        var magic = sin(radLat)
        magic = 1.0 - earthEccentricitySquared * magic * magic
        let sqrtMagic = sqrt(magic)
        dLat = (dLat * 180.0) / ((earthSemiMajorAxis * (1.0 - earthEccentricitySquared)) / (magic * sqrtMagic) * .pi)
        dLng = (dLng * 180.0) / (earthSemiMajorAxis / sqrtMagic * cos(radLat) * .pi)
        return (dLat, dLng)
    }

    private static func transformLat(x: Double, y: Double) -> Double {
        var result = -100.0 + 2.0 * x + 3.0 * y + 0.2 * y * y + 0.1 * x * y + 0.2 * sqrt(abs(x))
        result += (20.0 * sin(6.0 * x * .pi) + 20.0 * sin(2.0 * x * .pi)) * 2.0 / 3.0
        result += (20.0 * sin(y * .pi) + 40.0 * sin(y / 3.0 * .pi)) * 2.0 / 3.0
        result += (160.0 * sin(y / 12.0 * .pi) + 320.0 * sin(y * .pi / 30.0)) * 2.0 / 3.0
        return result
    }

    private static func transformLng(x: Double, y: Double) -> Double {
        var result = 300.0 + x + 2.0 * y + 0.1 * x * x + 0.1 * x * y + 0.1 * sqrt(abs(x))
        result += (20.0 * sin(6.0 * x * .pi) + 20.0 * sin(2.0 * x * .pi)) * 2.0 / 3.0
        result += (20.0 * sin(x * .pi) + 40.0 * sin(x / 3.0 * .pi)) * 2.0 / 3.0
        result += (150.0 * sin(x / 12.0 * .pi) + 300.0 * sin(x / 30.0 * .pi)) * 2.0 / 3.0
        return result
    }
}

/// One-tap sample cities offered when the device is currently located outside mainland China
/// (for overseas trip planning and App Store review from Cupertino).
enum LioMainlandPreviewCity: String, CaseIterable, Identifiable, Sendable {
    case beijing
    case shanghai

    var id: String { rawValue }

    func title(_ language: LioLanguage) -> String {
        switch self {
        case .beijing: language.text("Beijing · Wangfujing", "北京 · 王府井")
        case .shanghai: language.text("Shanghai · The Bund", "上海 · 外滩")
        }
    }

    func buttonTitle(_ language: LioLanguage) -> String {
        switch self {
        case .beijing: language.text("Preview Beijing", "体验北京")
        case .shanghai: language.text("Preview Shanghai", "体验上海")
        }
    }

    var addressZH: String {
        switch self {
        case .beijing: "北京市东城区王府井大街"
        case .shanghai: "上海市黄浦区中山东一路"
        }
    }

    var pickupPlace: LioTaxiPlace {
        switch self {
        case .beijing:
            LioTaxiPlace(
                nameZH: "王府井大街",
                nameEN: "Wangfujing Street",
                addressZH: "北京市东城区王府井大街",
                coordinate: .init(latitude: 39.9142, longitude: 116.4109, referenceSystem: .gcj02)
            )
        case .shanghai:
            LioTaxiPlace(
                nameZH: "外滩",
                nameEN: "The Bund",
                addressZH: "上海市黄浦区中山东一路",
                coordinate: .init(latitude: 31.2397, longitude: 121.4906, referenceSystem: .gcj02)
            )
        }
    }

    var sampleDestination: LioTaxiPlace {
        switch self {
        case .beijing:
            LioTaxiPlace(
                nameZH: "故宫博物院",
                nameEN: "The Palace Museum",
                addressZH: "北京市东城区景山前街4号",
                coordinate: .init(latitude: 39.9163, longitude: 116.3972, referenceSystem: .gcj02)
            )
        case .shanghai:
            LioTaxiPlace(
                nameZH: "豫园",
                nameEN: "Yu Garden",
                addressZH: "上海市黄浦区福佑路168号",
                coordinate: .init(latitude: 31.2272, longitude: 121.4921, referenceSystem: .gcj02)
            )
        }
    }
}
