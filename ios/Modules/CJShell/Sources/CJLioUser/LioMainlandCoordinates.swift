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

    /// Coarse mainland China geofence matching the backend (`in_mainland`), excluding Hong Kong,
    /// Macao, and Taiwan where mainland Gaode/DiDi lookups are out of service.
    public static func isLikelyInMainlandChina(latitude: Double, longitude: Double) -> Bool {
        guard latitude.isFinite, longitude.isFinite else { return false }
        guard (18.0...53.6).contains(latitude), (73.4...135.1).contains(longitude) else {
            return false
        }
        // Hong Kong SAR
        if (22.14...22.56).contains(latitude), (113.82...114.44).contains(longitude) {
            return false
        }
        // Macao SAR
        if (22.10...22.22).contains(latitude), (113.52...113.60).contains(longitude) {
            return false
        }
        // Taiwan
        if (21.85...25.35).contains(latitude), (119.30...122.05).contains(longitude) {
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
        userCoordinate: (latitude: Double, longitude: Double)? = nil
    ) -> Bool {
        if let userCoordinate {
            return !isLikelyInMainlandChina(latitude: userCoordinate.latitude, longitude: userCoordinate.longitude)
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
