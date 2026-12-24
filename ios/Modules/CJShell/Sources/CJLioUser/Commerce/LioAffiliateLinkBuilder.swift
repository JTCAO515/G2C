import Foundation

/// Supported L1 link partners and official channels (ADR-0018).
enum LioAffiliatePartner: String, CaseIterable, Sendable {
    case tripCom
    case klook
    case viator
    case twelveGo
    case wise
    case bounce
    case official12306
    case officialVenue

    var isOfficial: Bool {
        switch self {
        case .official12306, .officialVenue: true
        case .tripCom, .klook, .viator, .twelveGo, .wise, .bounce: false
        }
    }

    func displayName(_ language: LioLanguage) -> String {
        switch self {
        case .tripCom: "Trip.com"
        case .klook: "Klook"
        case .viator: "Viator"
        case .twelveGo: "12Go"
        case .wise: "Wise"
        case .bounce: "Bounce"
        case .official12306: language.text("12306 (China Railway)", "12306 铁路官网")
        case .officialVenue: language.text("Official channel", "官方渠道")
        }
    }
}

/// Optional affiliate identifiers injected via Info.plist or configuration. All default to `nil` (fail-closed:
/// links downgrade safely to unmodified public URLs with `affiliateActive = false`).
struct LioAffiliateConfig: Equatable, Sendable {
    var tripComAllianceID: String?
    var tripComSID: String?
    var klookAID: String?
    var viatorPID: String?
    var travelpayoutsMarker: String?
    var twelveGoAgentID: String?
    var wisePartnerCode: String?
    var bouncePartnerID: String?

    static let disabled = LioAffiliateConfig()

    init(
        tripComAllianceID: String? = nil,
        tripComSID: String? = nil,
        klookAID: String? = nil,
        viatorPID: String? = nil,
        travelpayoutsMarker: String? = nil,
        twelveGoAgentID: String? = nil,
        wisePartnerCode: String? = nil,
        bouncePartnerID: String? = nil
    ) {
        self.tripComAllianceID = Self.clean(tripComAllianceID)
        self.tripComSID = Self.clean(tripComSID)
        self.klookAID = Self.clean(klookAID)
        self.viatorPID = Self.clean(viatorPID)
        self.travelpayoutsMarker = Self.clean(travelpayoutsMarker)
        self.twelveGoAgentID = Self.clean(twelveGoAgentID)
        self.wisePartnerCode = Self.clean(wisePartnerCode)
        self.bouncePartnerID = Self.clean(bouncePartnerID)
    }

    static func fromBundle(info: [String: Any]? = Bundle.main.infoDictionary) -> LioAffiliateConfig {
        guard let info else { return .disabled }
        return LioAffiliateConfig(
            tripComAllianceID: info["G2CAffiliateTripComAllianceID"] as? String,
            tripComSID: info["G2CAffiliateTripComSID"] as? String,
            klookAID: info["G2CAffiliateKlookAID"] as? String,
            viatorPID: info["G2CAffiliateViatorPID"] as? String,
            travelpayoutsMarker: info["G2CAffiliateTravelpayoutsMarker"] as? String,
            twelveGoAgentID: info["G2CAffiliateTwelveGoAgentID"] as? String,
            wisePartnerCode: info["G2CAffiliateWiseCode"] as? String,
            bouncePartnerID: info["G2CAffiliateBounceID"] as? String
        )
    }

    private static func clean(_ value: String?) -> String? {
        guard let trimmed = value?.trimmingCharacters(in: .whitespacesAndNewlines),
              !trimmed.isEmpty,
              trimmed.count <= 64,
              trimmed.unicodeScalars.allSatisfy({
                  $0.isASCII && (CharacterSet.alphanumerics.contains($0) || $0 == "_" || $0 == "-")
              }) else {
            return nil
        }
        return trimmed
    }
}

/// Output of `LioAffiliateLinkBuilder`, indicating explicitly whether affiliate tracking is active.
struct LioAffiliateLinkResult: Equatable, Sendable {
    let url: URL
    let partner: LioAffiliatePartner
    let affiliateActive: Bool
    let isOfficial: Bool
    let subID: String?

    func badgeText(_ language: LioLanguage) -> String {
        if isOfficial {
            return language.text("Official", "官方渠道")
        }
        return affiliateActive
            ? language.text("Partner · Affiliate", "合作 · 推广")
            : language.text("Partner", "合作")
    }

    func disclosure(_ language: LioLanguage) -> String {
        if isOfficial {
            return language.text(
                "Official channel · Booking and payment happen directly on the official website.",
                "官方渠道 · 预约和付款均在官方网站直接完成。"
            )
        }
        if affiliateActive {
            return LioHotelResults.disclosure(language)
        }
        let name = partner.displayName(language)
        return language.text(
            "Partner · Opens \(name) in-app. No affiliate commission link is active yet.",
            "合作渠道 · 应用内打开 \(name)。当前未启用分佣链接。"
        )
    }
}

/// Controlled L1 affiliate link builder (ADR-0018).
/// Guarantees:
/// - Strict `officialOnly` whitelist blocks partner/affiliate links for Palace Museum, National Museum,
///   Mao Mausoleum, Tian'anmen, and Shaanxi History Museum.
/// - Safe downgrade to unmodified public URLs (`affiliateActive = false`) when affiliate IDs are unconfigured.
/// - Anonymous `sub_id` containing zero PII.
enum LioAffiliateLinkBuilder {
    static let officialOnlyVenueIDs: Set<String> = Set(LioAttractionPartner.officialOnly)

    private static let officialOnlyNamesZH: Set<String> = [
        "故宫", "故宫博物院", "中国国家博物馆", "国家博物馆",
        "毛主席纪念堂", "天安门城楼", "天安门广场", "陕西历史博物馆",
    ]

    private static let officialOnlyNamesEN: Set<String> = [
        "palace museum", "the palace museum", "forbidden city", "the forbidden city",
        "national museum of china", "chairman mao memorial hall", "mao mausoleum",
        "tiananmen rostrum", "tian'anmen rostrum", "tiananmen square", "tian'anmen square",
        "shaanxi history museum",
    ]

    static func isOfficialOnlyVenue(id: String) -> Bool {
        officialOnlyVenueIDs.contains(id.trimmingCharacters(in: .whitespacesAndNewlines).lowercased())
    }

    static func isOfficialOnlyVenue(id: String, nameZH: String, nameEN: String) -> Bool {
        if isOfficialOnlyVenue(id: id) { return true }
        let zh = nameZH.trimmingCharacters(in: .whitespacesAndNewlines)
        let en = nameEN.trimmingCharacters(in: .whitespacesAndNewlines).lowercased()
        return officialOnlyNamesZH.contains(zh) || officialOnlyNamesEN.contains(en)
    }

    /// Generates an anonymous, zero-PII attribution `sub_id` token restricted to `[a-z0-9_-]`.
    static func anonymousSubID(channel: String, placement: String, nonce: String? = nil) -> String {
        let parts = ["g2c", sanitizeToken(channel), sanitizeToken(placement), nonce.map(sanitizeToken)]
            .compactMap { $0 }
            .filter { !$0.isEmpty }
        let joined = parts.joined(separator: "_")
        return String(joined.prefix(64))
    }

    static func build(
        baseURL: URL,
        partner: LioAffiliatePartner,
        venueID: String? = nil,
        venueNameZH: String = "",
        venueNameEN: String = "",
        subID: String? = nil,
        config: LioAffiliateConfig = .fromBundle()
    ) -> LioAffiliateLinkResult? {
        guard LioInAppSafariValidation.isAllowedURL(baseURL) else { return nil }

        // Hard lock: officialOnly venues never receive partner or affiliate links.
        if let venueID, !partner.isOfficial, isOfficialOnlyVenue(id: venueID, nameZH: venueNameZH, nameEN: venueNameEN) {
            return nil
        }
        if !partner.isOfficial, (!venueNameZH.isEmpty || !venueNameEN.isEmpty),
           isOfficialOnlyVenue(id: venueID ?? "", nameZH: venueNameZH, nameEN: venueNameEN) {
            return nil
        }

        // Official channels never carry affiliate tags or sub_ids.
        if partner.isOfficial {
            return LioAffiliateLinkResult(
                url: baseURL,
                partner: partner,
                affiliateActive: false,
                isOfficial: true,
                subID: nil
            )
        }

        // Server-side relay hotel hand-off handles stay untouched so opaque handles never break verification.
        if baseURL.path.hasPrefix(LioHotelSearchWire.handoffPath) {
            return LioAffiliateLinkResult(
                url: baseURL,
                partner: partner,
                affiliateActive: false,
                isOfficial: false,
                subID: nil
            )
        }

        let partnerItems = affiliateQueryItems(for: partner, config: config)
        guard !partnerItems.isEmpty,
              var components = URLComponents(url: baseURL, resolvingAgainstBaseURL: false) else {
            return LioAffiliateLinkResult(
                url: baseURL,
                partner: partner,
                affiliateActive: false,
                isOfficial: false,
                subID: nil
            )
        }

        let safeSubID = subID.map(sanitizeToken).flatMap { $0.isEmpty ? nil : String($0.prefix(64)) }
        var items = components.queryItems ?? []
        let reservedNames = Set(partnerItems.map { $0.name.lowercased() } + ["sub_id"])
        items.removeAll { reservedNames.contains($0.name.lowercased()) }
        items.append(contentsOf: partnerItems)
        if let safeSubID {
            items.append(URLQueryItem(name: "sub_id", value: safeSubID))
        }
        components.queryItems = items

        guard let updatedURL = components.url else {
            return LioAffiliateLinkResult(
                url: baseURL,
                partner: partner,
                affiliateActive: false,
                isOfficial: false,
                subID: nil
            )
        }
        return LioAffiliateLinkResult(
            url: updatedURL,
            partner: partner,
            affiliateActive: true,
            isOfficial: false,
            subID: safeSubID
        )
    }

    static func buildAttractionLink(
        for rule: LioAttractionBookingRule,
        link: LioAttractionPartner.Link,
        config: LioAffiliateConfig = .fromBundle(),
        subID: String? = nil
    ) -> LioAffiliateLinkResult? {
        guard rule.partnerLinks,
              !isOfficialOnlyVenue(id: rule.id, nameZH: rule.nameZH, nameEN: rule.nameEN) else {
            return nil
        }
        let partner: LioAffiliatePartner = link.partner == .tripCom ? .tripCom : .klook
        let token = subID ?? anonymousSubID(channel: "attraction", placement: rule.id)
        return build(
            baseURL: link.url,
            partner: partner,
            venueID: rule.id,
            venueNameZH: rule.nameZH,
            venueNameEN: rule.nameEN,
            subID: token,
            config: config
        )
    }

    static func buildTransportLink(
        _ link: LioTransportBookingLink,
        mode: LioTransportMode,
        config: LioAffiliateConfig = .fromBundle(),
        subID: String? = nil
    ) -> LioAffiliateLinkResult? {
        let partner: LioAffiliatePartner = switch link.provider {
        case .railway12306: .official12306
        case .tripCom: .tripCom
        }
        let token = subID ?? anonymousSubID(channel: "transport", placement: mode.rawValue)
        return build(baseURL: link.url, partner: partner, subID: token, config: config)
    }

    static func buildHotelLink(
        url: URL,
        affiliateAlreadyServerSide: Bool = false,
        config: LioAffiliateConfig = .fromBundle(),
        subID: String? = nil
    ) -> LioAffiliateLinkResult? {
        if url.path.hasPrefix(LioHotelSearchWire.handoffPath) {
            guard LioInAppSafariValidation.isAllowedURL(url) else { return nil }
            return LioAffiliateLinkResult(
                url: url,
                partner: .tripCom,
                affiliateActive: affiliateAlreadyServerSide,
                isOfficial: false,
                subID: nil
            )
        }
        let token = subID ?? anonymousSubID(channel: "hotel", placement: "search")
        return build(baseURL: url, partner: .tripCom, subID: token, config: config)
    }

    static func buildWiseURL(
        config: LioAffiliateConfig = .fromBundle(),
        subID: String? = nil
    ) -> LioAffiliateLinkResult {
        let base = URL(string: "https://wise.com/")!
        let token = subID ?? anonymousSubID(channel: "payment", placement: "wise")
        return build(baseURL: base, partner: .wise, subID: token, config: config)
            ?? LioAffiliateLinkResult(url: base, partner: .wise, affiliateActive: false, isOfficial: false, subID: nil)
    }

    private static func affiliateQueryItems(
        for partner: LioAffiliatePartner,
        config: LioAffiliateConfig
    ) -> [URLQueryItem] {
        switch partner {
        case .tripCom:
            if let allianceID = config.tripComAllianceID {
                var items = [URLQueryItem(name: "Allianceid", value: allianceID)]
                if let sid = config.tripComSID {
                    items.append(URLQueryItem(name: "SID", value: sid))
                }
                return items
            }
            if let marker = config.travelpayoutsMarker {
                return [URLQueryItem(name: "marker", value: marker)]
            }
            return []
        case .klook:
            if let aid = config.klookAID {
                return [URLQueryItem(name: "aid", value: aid)]
            }
            if let marker = config.travelpayoutsMarker {
                return [URLQueryItem(name: "marker", value: marker)]
            }
            return []
        case .viator:
            if let pid = config.viatorPID {
                return [URLQueryItem(name: "pid", value: pid)]
            }
            if let marker = config.travelpayoutsMarker {
                return [URLQueryItem(name: "marker", value: marker)]
            }
            return []
        case .twelveGo:
            if let agent = config.twelveGoAgentID {
                return [URLQueryItem(name: "z", value: agent)]
            }
            if let marker = config.travelpayoutsMarker {
                return [URLQueryItem(name: "marker", value: marker)]
            }
            return []
        case .wise:
            if let code = config.wisePartnerCode {
                return [URLQueryItem(name: "partner", value: code)]
            }
            return []
        case .bounce:
            if let id = config.bouncePartnerID {
                return [URLQueryItem(name: "partner", value: id)]
            }
            return []
        case .official12306, .officialVenue:
            return []
        }
    }

    private static func sanitizeToken(_ raw: String) -> String {
        let lower = raw.trimmingCharacters(in: .whitespacesAndNewlines).lowercased()
        let allowed = lower.unicodeScalars.map { scalar -> Character in
            if scalar.isASCII && (CharacterSet.alphanumerics.contains(scalar) || scalar == "-" || scalar == "_") {
                return Character(scalar)
            }
            return "_"
        }
        return String(allowed)
            .replacingOccurrences(of: "__+", with: "_", options: .regularExpression)
            .trimmingCharacters(in: CharacterSet(charactersIn: "_-"))
    }
}
