import Foundation

/// #1789: what a map or social app shares (a link, or a few lines of text around one) turned into something the
/// taxi place search can look up. It reads only the text: short links such as `surl.amap.com` or
/// `maps.app.goo.gl` are never opened, so nothing leaves the device until the traveller searches.
///
/// Plain typing is not shared content: `read` returns nil for it and the search uses the text as typed.
/// Behind `G2CSharedPlaceEnabled` (G2C_SHARED_PLACE_ENABLED), off unless the build says YES.
enum LioSharedPlace {
    static let infoKey = "G2CSharedPlaceEnabled"
    static func enabled(infoValue: Any?) -> Bool { infoValue as? String == "YES" }

    static var enabledInBuild: Bool {
        if enabled(infoValue: Bundle.main.object(forInfoDictionaryKey: infoKey)) { return true }
        #if DEBUG
        return ProcessInfo.processInfo.arguments.contains("--lio-shared-place")
        #else
        return false
        #endif
    }

    enum Source: String, Sendable {
        case appleMaps, googleMaps, amap, baidu, dianping, xiaohongshu, other
    }

    struct Place: Equatable, Sendable {
        /// What to search for: the place name, or the address when the share carries no name.
        let name: String
        let address: String?
        let coordinate: LioTaxiPlace.Coordinate?
        let city: LioTaxiCity?
        let source: Source
    }

    enum Reading: Equatable, Sendable {
        case place(Place)
        /// A share with no name, address or coordinate in its text, e.g. a bare short link.
        case unreadable(Source)
    }

    static func read(_ shared: String) -> Reading? {
        let text = shared.trimmingCharacters(in: .whitespacesAndNewlines)
        let links = links(in: text)
        let tag = bracketTag(in: text)
        guard !links.isEmpty || tag != nil else { return nil }
        let source = links.lazy.map(source(of:)).first { $0 != .other } ?? tag.map(source(ofTag:)) ?? .other

        var fromLink = LinkFields()
        for link in links { fromLink.merge(fields(of: link)) }
        let fromText = textFields(removing: links, from: text)

        let name = clip(fromLink.name ?? fromText.name)
        let address = clip(fromLink.address ?? fromText.address)
        let coordinate = fromLink.coordinate
        // A coordinate alone cannot be searched: the relay looks places up by name.
        guard let query = name ?? address else { return .unreadable(source) }
        // D01: never auto-guess a city from coordinates (e.g. 120 km radius misclassifying Suzhou as Shanghai).
        // Only bind a city when it is explicitly named in the shared text or address.
        let city = [address, name, fromText.context].compactMap { $0 }.lazy.compactMap(LioTaxiCity.named(in:)).first
        return .place(Place(name: query, address: name == nil ? nil : address, coordinate: coordinate,
                            city: city, source: source))
    }

    /// Tight 35 km urban distance threshold used ONLY to decide whether a coordinate should bias ranking within
    /// an ALREADY explicitly confirmed `city` (excludes neighboring cities such as Suzhou ~85 km from Shanghai).
    private static let maximumBiasRadiusKM = 35.0

    /// Where to bias a search: the shared place, else the pickup, but only when within the chosen city's core area.
    static func searchBias(shared: LioTaxiPlace.Coordinate?, pickup: LioTaxiPlace.Coordinate?,
                           city: LioTaxiCity) -> LioTaxiPlace.Coordinate? {
        [shared, pickup].compactMap { $0 }.first { city.biasDistanceKilometres(to: $0) <= maximumBiasRadiusKM }
    }

    static func unreadableNotice(_ source: Source, language: LioLanguage) -> String {
        language.text("This link doesn’t include the place’s name. Copy the name from the app you shared from, or type it here.",
                      "这条链接里没有地点名称。请从分享来的 App 里复制地点名，或直接输入。")
    }

    // MARK: Links

    private static let linkPattern = try! NSRegularExpression(
        pattern: #"https?://[^\s，。！？；、“”‘’（）【】《》<>"'|]+"#, options: [.caseInsensitive])

    static func links(in text: String) -> [URL] {
        let range = NSRange(text.startIndex..., in: text)
        return linkPattern.matches(in: text, range: range).compactMap { match in
            guard let range = Range(match.range, in: text) else { return nil }
            var raw = String(text[range])
            while let last = raw.last, ".,;:!?)".contains(last) { raw.removeLast() }
            return URL(string: raw) ?? raw.addingPercentEncoding(withAllowedCharacters: .urlQueryAllowed).flatMap(URL.init(string:))
        }
    }

    private static func source(of url: URL) -> Source {
        let host = url.host?.lowercased() ?? ""
        func on(_ domain: String) -> Bool { host == domain || host.hasSuffix("." + domain) }
        if on("maps.apple.com") || on("maps.apple") { return .appleMaps }
        if on("goo.gl") || host.hasPrefix("maps.google.")
            || ((on("google.com") || on("google.cn")) && url.path.hasPrefix("/maps")) {
            return .googleMaps
        }
        if on("amap.com") || on("autonavi.com") { return .amap }
        if on("baidu.com") && (host.contains("map") || url.path.contains("map")) { return .baidu }
        if on("dianping.com") || on("dpurl.cn") { return .dianping }
        if on("xhslink.com") || on("xiaohongshu.com") { return .xiaohongshu }
        return .other
    }

    private static func source(ofTag tag: String) -> Source {
        if tag.contains("高德") { return .amap }
        if tag.contains("百度") { return .baidu }
        if tag.contains("大众点评") || tag.contains("美团") { return .dianping }
        if tag.contains("小红书") { return .xiaohongshu }
        return .other
    }

    private struct LinkFields {
        var name: String?
        var address: String?
        var coordinate: LioTaxiPlace.Coordinate?

        mutating func merge(_ other: LinkFields) {
            name = name ?? other.name
            address = address ?? other.address
            coordinate = coordinate ?? other.coordinate
        }
    }

    private static func fields(of url: URL) -> LinkFields {
        let items = URLComponents(url: url, resolvingAgainstBaseURL: false)?.queryItems ?? []
        func value(_ key: String) -> String? {
            items.first { $0.name == key }?.value.flatMap(clean)
        }
        switch source(of: url) {
        case .appleMaps:
            // maps.apple.com/?q=…&ll=lat,lng&address=…, or maps.apple.com/place?name=…&coordinate=lat,lng
            let point = (value("coordinate") ?? value("ll") ?? value("sll")).flatMap { pair($0, latitudeFirst: true) }
            let query = value("q").flatMap { pair($0, latitudeFirst: true) == nil ? $0 : nil }
            return LinkFields(name: value("name") ?? query, address: value("address"),
                              coordinate: point.map { coordinate($0, .gcj02) })
        case .googleMaps:
            // google.com/maps/place/<name>/@lat,lng,17z, /maps/search/<name>, or ?q=<name or lat,lng>
            let parts = url.pathComponents
            var name: String?
            if let index = parts.firstIndex(where: { $0 == "place" || $0 == "search" }), index + 1 < parts.count,
               !parts[index + 1].hasPrefix("@") {
                name = clean(parts[index + 1].replacingOccurrences(of: "+", with: " "))
            }
            var point = parts.first { $0.hasPrefix("@") }.flatMap { pair(String($0.dropFirst()), latitudeFirst: true) }
            if let q = value("q") {
                if let latLng = pair(q, latitudeFirst: true) { point = point ?? latLng } else { name = name ?? q }
            }
            if let name, pair(name, latitudeFirst: true) != nil { return LinkFields(coordinate: point.map { coordinate($0, .wgs84) }) }
            return LinkFields(name: name, coordinate: point.map { coordinate($0, .wgs84) })
        case .amap:
            // uri.amap.com/marker?position=lng,lat&name=… (AMap puts longitude first)
            let point = value("position").flatMap { pair($0, latitudeFirst: false) }
            return LinkFields(name: value("name"), address: value("address"),
                              coordinate: point.map { coordinate($0, .gcj02) })
        case .baidu, .dianping, .xiaohongshu, .other:
            // Baidu's own coordinates (BD-09) and the rest's short links carry nothing reliable to read.
            return LinkFields(name: value("name") ?? value("title"))
        }
    }

    private static func pair(_ text: String, latitudeFirst: Bool) -> (latitude: Double, longitude: Double)? {
        let numbers = text.split(separator: ",").prefix(2).map { Double($0.trimmingCharacters(in: .whitespaces)) }
        guard numbers.count == 2, let a = numbers[0], let b = numbers[1] else { return nil }
        let (latitude, longitude) = latitudeFirst ? (a, b) : (b, a)
        guard (-90...90).contains(latitude), (-180...180).contains(longitude), latitude != 0 || longitude != 0 else { return nil }
        return (latitude, longitude)
    }

    private static func coordinate(_ point: (latitude: Double, longitude: Double),
                                   _ system: LioTaxiPlace.Coordinate.ReferenceSystem) -> LioTaxiPlace.Coordinate {
        LioTaxiPlace.Coordinate(latitude: point.latitude, longitude: point.longitude, referenceSystem: system)
    }

    // MARK: Text around the link

    private static func bracketTag(in text: String) -> String? {
        guard let open = text.firstIndex(of: "【"), let close = text[open...].firstIndex(of: "】") else { return nil }
        let tag = String(text[text.index(after: open)..<close])
        return ["地图", "大众点评", "美团", "小红书"].contains(where: tag.contains) ? tag : nil
    }

    /// Phrases apps add around a share that are never the place.
    private static let boilerplate = [
        "复制本条信息", "复制这条信息", "复制该信息", "打开【", "打开App", "打开APP", "点击链接", "点击查看", "长按复制",
        "发布了一篇小红书笔记", "快来看吧", "查看精彩内容", "我在高德地图", "我在百度地图", "分享了一个位置", "分享给你",
        "Shared from", "Open in", "Check out this place", "View on Google Maps",
    ]

    /// Whole lines left over once the app's brackets are gone, e.g. 打开【小红书】App.
    private static let junk: Set<String> = ["打开", "App", "APP", "app", "查看", "Open", "View"]

    private static let addressHints = ["省", "市", "区", "县", "镇", "乡", "路", "街", "道", "巷", "胡同", "号", "弄",
                                       " Road", " Rd", " Street", " St,", " Avenue", " Ave", " District", " Lane", "China"]

    private static func textFields(removing links: [URL], from text: String)
        -> (name: String?, address: String?, context: String) {
        var rest = text
        for link in links { rest = rest.replacingOccurrences(of: link.absoluteString, with: "\n") }
        rest = rest.replacingOccurrences(of: #"https?://\S+"#, with: "\n", options: .regularExpression)
        if let tag = bracketTag(in: rest) { rest = rest.replacingOccurrences(of: "【\(tag)】", with: "\n") }

        var name: String?, address: String?
        var lines: [String] = []
        var pinned: String?  // a line marked 📍 names the place in social posts
        // Chinese apps separate fields with full-width commas; English addresses keep their ASCII commas.
        for raw in rest.components(separatedBy: CharacterSet(charactersIn: "\n\r，；|")) {
            var line = raw
            for label in ["地址：", "地址:", "Address:"] where line.contains(label) {
                address = address ?? clean(String(line[line.range(of: label)!.upperBound...]))
                line = String(line[..<line.range(of: label)!.lowerBound])
            }
            for label in ["名称：", "名称:", "位置：", "位置:"] where line.contains(label) {
                line = String(line[line.range(of: label)!.upperBound...])
            }
            guard let cleaned = clean(line), !boilerplate.contains(where: cleaned.contains), !junk.contains(cleaned),
                  !cleaned.hasPrefix("人均"), !cleaned.hasPrefix("¥"), cleaned.rangeOfCharacter(from: .letters) != nil,
                  cleaned.range(of: #"^(?=.*\d)[A-Za-z0-9]{6,}$"#, options: .regularExpression) == nil  // share codes
            else { continue }
            if raw.contains("📍"), pinned == nil { pinned = cleaned }
            lines.append(cleaned)
        }
        name = pinned
        for line in lines {
            if name == nil, !looksLikeAddress(line) { name = line; continue }
            if address == nil, looksLikeAddress(line) { address = line }
        }
        if name == nil, address == nil { address = lines.first }
        return (name, address, lines.joined(separator: "\n"))
    }

    private static func looksLikeAddress(_ line: String) -> Bool {
        line.rangeOfCharacter(from: .decimalDigits) != nil && addressHints.contains(where: line.contains)
            || line.hasSuffix("号") || line.contains("市") && line.contains("区")
    }

    /// Trims spaces, emoji and quote marks the apps wrap around names.
    private static func clean(_ text: String) -> String? {
        let kept = text.unicodeScalars.filter { !$0.properties.isEmojiPresentation && $0.value != 0xFE0F }
        let trimmed = String(String.UnicodeScalarView(kept))
            .trimmingCharacters(in: .whitespacesAndNewlines.union(CharacterSet(charactersIn: "\"“”「」『』《》:：-—·！!。？?")))
        return trimmed.isEmpty ? nil : trimmed
    }

    private static func clip(_ text: String?) -> String? {
        guard let text else { return nil }
        return text.count > LioTaxiSearchQuery.maximumLength ? String(text.prefix(LioTaxiSearchQuery.maximumLength)) : text
    }
}

extension LioTaxiCity {
    /// A supported city named in the text. Chinese addresses start with the city (广州市越秀区北京路 is in
    /// Guangzhou), English ones end with it (Beijing Road, Yuexiu, Guangzhou), so take the first Chinese match,
    /// else the last English one. A city name that is part of a street name (北京路, 成都北路, Nanjing Road)
    /// names no city: many cities have such streets.
    static func named(in text: String) -> LioTaxiCity? {
        func isStreet(_ rest: Substring) -> Bool {
            rest.range(of: #"^[东西南北中]?[路街道巷]"#, options: .regularExpression) != nil
                || rest.range(of: #"^\s*(east |west |south |north |middle )?(road|rd\b|street|st\b|avenue|ave\b|lane)"#,
                              options: [.regularExpression, .caseInsensitive]) != nil
        }
        func cityMentions(of name: String, in text: String) -> [String.Index] {
            var found: [String.Index] = [], from = text.startIndex
            while let range = text.range(of: name, range: from..<text.endIndex) {
                if !isStreet(text[range.upperBound...]) { found.append(range.lowerBound) }
                from = range.upperBound
            }
            return found
        }
        let chinese = allCases.compactMap { city in cityMentions(of: city.nameZH, in: text).first.map { (city, $0) } }
        if let earliest = chinese.min(by: { $0.1 < $1.1 }) { return earliest.0 }
        let lowered = text.lowercased()
        let english = allCases.compactMap { city -> (LioTaxiCity, String.Index)? in
            let names = [city.nameEN.lowercased(), city.nameEN.lowercased().replacingOccurrences(of: "'", with: "")]
            return names.compactMap { cityMentions(of: $0, in: lowered).last }.max().map { (city, $0) }
        }
        return english.max(by: { $0.1 < $1.1 })?.0
    }
}
