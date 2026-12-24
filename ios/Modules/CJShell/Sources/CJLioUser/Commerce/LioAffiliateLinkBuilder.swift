import CryptoKit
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
    enum DisclosureKind: Equatable, Sendable {
        case official
        case affiliateActive
        case affiliateInactive
        case serverRelayUnknown
    }

    let url: URL
    let partner: LioAffiliatePartner
    let affiliateActive: Bool
    let isOfficial: Bool
    let subID: String?
    let disclosureKind: DisclosureKind

    init(
        url: URL,
        partner: LioAffiliatePartner,
        affiliateActive: Bool,
        isOfficial: Bool,
        subID: String?,
        disclosureKind: DisclosureKind? = nil
    ) {
        self.url = url
        self.partner = partner
        self.affiliateActive = affiliateActive
        self.isOfficial = isOfficial
        self.subID = subID
        self.disclosureKind = disclosureKind ?? (
            isOfficial ? .official : (affiliateActive ? .affiliateActive : .affiliateInactive)
        )
    }

    func badgeText(_ language: LioLanguage) -> String {
        if isOfficial {
            return language.text("Official", "官方渠道")
        }
        return affiliateActive
            ? language.text("Partner · Affiliate", "合作 · 推广")
            : language.text("Partner", "合作")
    }

    func disclosure(_ language: LioLanguage) -> String {
        let name = partner.displayName(language)
        switch disclosureKind {
        case .official:
            return language.text(
                "Official channel · Booking and payment happen directly on the official website.",
                "官方渠道 · 预约和付款均在官方网站直接完成。"
            )
        case .affiliateActive:
            return LioHotelResults.disclosure(language)
        case .affiliateInactive:
            return language.text(
                "Partner · Opens \(name) in-app. No affiliate commission link is active yet.",
                "合作渠道 · 应用内打开 \(name)。当前未启用分佣链接。"
            )
        case .serverRelayUnknown:
            return language.text(
                "Booking and payment happen on \(name). If a partner commission applies, it will be disclosed.",
                "预订与付款在 \(name) 完成；如启用合作推广将另行明示。"
            )
        }
    }
}

/// Controlled L1 affiliate link builder (ADR-0018).
/// Guarantees:
/// - Strict `officialOnly` whitelist blocks partner/affiliate links for Palace Museum, National Museum,
///   Mao Mausoleum, Tian'anmen, and Shaanxi History Museum (including common abbreviations and URL text).
/// - Safe downgrade to unmodified public URLs (`affiliateActive = false`) when affiliate IDs are unconfigured.
/// - Anonymous 32-char lowercase hex SHA-256 `sub_id` aligned with backend Wave C1 (`_validate_sub_id`).
/// - Query parameter names aligned with `backend/cj_api/commerce/affiliate/links.py`.
enum LioAffiliateLinkBuilder {
    static let officialOnlyVenueIDs: Set<String> = Set(LioAttractionPartner.officialOnly)

    private static let officialOnlyKeywordsZH: [String] = [
        "故宫博物院", "故宫", "紫禁城",
        "中国国家博物馆", "国家博物馆", "国博",
        "毛主席纪念堂",
        "天安门城楼", "天安门广场", "天安门",
        "陕西历史博物馆", "陕历博",
    ]

    private static let officialOnlyKeywordsEN: [String] = [
        "palace museum", "forbidden city",
        "national museum of china",
        "chairman mao memorial", "mao mausoleum",
        "tiananmen rostrum", "tian'anmen rostrum",
        "tiananmen square", "tian'anmen square",
        "tiananmen", "tian'anmen",
        "shaanxi history museum",
    ]

    private static let officialOnlyHosts: [String] = [
        "dpm.org.cn", "chnmuseum.cn", "tiananmenchenglou.com", "sxhm.com",
    ]

    static func isOfficialOnlyVenue(id: String) -> Bool {
        officialOnlyVenueIDs.contains(id.trimmingCharacters(in: .whitespacesAndNewlines).lowercased())
    }

    static func isOfficialOnlyVenue(id: String, nameZH: String, nameEN: String) -> Bool {
        if isOfficialOnlyVenue(id: id) { return true }
        let zh = nameZH.trimmingCharacters(in: .whitespacesAndNewlines)
        let en = nameEN.trimmingCharacters(in: .whitespacesAndNewlines).lowercased()
        let foldedEN = foldSeparators(en)
        if !zh.isEmpty, officialOnlyKeywordsZH.contains(where: { zh.contains($0) }) {
            return true
        }
        if !en.isEmpty, officialOnlyKeywordsEN.contains(where: { kw in
            en.contains(kw) || foldedEN.contains(foldSeparators(kw))
        }) {
            return true
        }
        return false
    }

    private static func isOfficialOnlyURL(_ url: URL) -> Bool {
        let host = (url.host ?? "").lowercased()
        if officialOnlyHosts.contains(where: { host == $0 || host.hasSuffix(".\($0)") }) {
            return true
        }
        let rawTarget = [url.path, url.query ?? "", url.fragment ?? ""].joined(separator: " ")
        let decoded = decodeToFixedPoint(rawTarget).lowercased()
        let folded = foldSeparators(decoded)
        if officialOnlyHosts.contains(where: { decoded.contains($0) }) {
            return true
        }
        if officialOnlyKeywordsZH.contains(where: { decoded.contains($0) }) {
            return true
        }
        return officialOnlyKeywordsEN.contains { kw in
            decoded.contains(kw) || folded.contains(foldSeparators(kw))
        }
    }

    static func isValidSubID(_ value: String) -> Bool {
        (16...64).contains(value.count) && value.unicodeScalars.allSatisfy { scalar in
            (scalar.value >= 0x30 && scalar.value <= 0x39) || (scalar.value >= 0x61 && scalar.value <= 0x66)
        }
    }

    /// Generates an anonymous 32-char lowercase hex SHA-256 `sub_id` digest (16-64 lowercase hex, zero PII),
    /// matching backend `cj_api.commerce.affiliate.links.make_anonymous_sub_id` and `_validate_sub_id`.
    static func anonymousSubID(channel: String, placement: String, nonce: String? = nil) -> String {
        let cleanChannel = sanitizeToken(channel)
        let cleanPlacement = sanitizeToken(placement)
        let entropy = nonce.map(sanitizeToken).flatMap { $0.isEmpty ? nil : $0 } ?? UUID().uuidString.lowercased()
        let payload = "\(cleanChannel):\(cleanPlacement):\(entropy)"
        let digest = SHA256.hash(data: Data(payload.utf8))
        return String(digest.map { String(format: "%02x", $0) }.joined().prefix(32))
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
        if !partner.isOfficial,
           (isOfficialOnlyVenue(id: venueID ?? "", nameZH: venueNameZH, nameEN: venueNameEN)
            || isOfficialOnlyURL(baseURL)) {
            return nil
        }

        // Official channels never carry affiliate tags or sub_ids.
        if partner.isOfficial {
            return LioAffiliateLinkResult(
                url: baseURL,
                partner: partner,
                affiliateActive: false,
                isOfficial: true,
                subID: nil,
                disclosureKind: .official
            )
        }

        // Server-side relay hotel hand-off handles stay untouched so opaque handles never break verification.
        if baseURL.path.hasPrefix(LioHotelSearchWire.handoffPath) {
            return LioAffiliateLinkResult(
                url: baseURL,
                partner: partner,
                affiliateActive: false,
                isOfficial: false,
                subID: nil,
                disclosureKind: .serverRelayUnknown
            )
        }

        guard let spec = affiliateParamSpec(for: partner, config: config),
              var components = URLComponents(url: baseURL, resolvingAgainstBaseURL: false) else {
            return LioAffiliateLinkResult(
                url: stripReservedParams(from: baseURL, partner: partner),
                partner: partner,
                affiliateActive: false,
                isOfficial: false,
                subID: nil,
                disclosureKind: .affiliateInactive
            )
        }

        let normalizedSubID = subID?.trimmingCharacters(in: .whitespacesAndNewlines).lowercased()
        let safeSubID = normalizedSubID.flatMap { isValidSubID($0) ? $0 : nil }
        let attributionValue = safeSubID ?? spec.fallbackSubIDValue
        var items = components.queryItems ?? []
        let reservedNames = Set([spec.idParam.lowercased(), spec.subIDParam.lowercased(), "sub_id"])
        items.removeAll { reservedNames.contains($0.name.lowercased()) }
        items.append(URLQueryItem(name: spec.idParam, value: spec.idValue))
        if let attributionValue {
            items.append(URLQueryItem(name: spec.subIDParam, value: attributionValue))
        }
        components.queryItems = items

        guard let updatedURL = components.url else {
            return LioAffiliateLinkResult(
                url: baseURL,
                partner: partner,
                affiliateActive: false,
                isOfficial: false,
                subID: nil,
                disclosureKind: .affiliateInactive
            )
        }
        return LioAffiliateLinkResult(
            url: updatedURL,
            partner: partner,
            affiliateActive: true,
            isOfficial: false,
            subID: safeSubID,
            disclosureKind: .affiliateActive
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
        affiliateAlreadyServerSide: Bool? = nil,
        config: LioAffiliateConfig = .fromBundle(),
        subID: String? = nil
    ) -> LioAffiliateLinkResult? {
        if url.path.hasPrefix(LioHotelSearchWire.handoffPath) {
            guard LioInAppSafariValidation.isAllowedURL(url) else { return nil }
            let kind: LioAffiliateLinkResult.DisclosureKind = switch affiliateAlreadyServerSide {
            case true: .affiliateActive
            case false: .affiliateInactive
            case nil: .serverRelayUnknown
            }
            return LioAffiliateLinkResult(
                url: url,
                partner: .tripCom,
                affiliateActive: affiliateAlreadyServerSide == true,
                isOfficial: false,
                subID: nil,
                disclosureKind: kind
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
            ?? LioAffiliateLinkResult(
                url: base,
                partner: .wise,
                affiliateActive: false,
                isOfficial: false,
                subID: nil,
                disclosureKind: .affiliateInactive
            )
    }

    private struct AffiliateParamSpec {
        let idParam: String
        let idValue: String
        let subIDParam: String
        let fallbackSubIDValue: String?
    }

    /// Mirrors `PARTNER_SPECS` in `backend/cj_api/commerce/affiliate/links.py`.
    private static func affiliateParamSpec(
        for partner: LioAffiliatePartner,
        config: LioAffiliateConfig
    ) -> AffiliateParamSpec? {
        switch partner {
        case .tripCom:
            if let allianceID = config.tripComAllianceID {
                // Backend assigns attribution identifier to `SID` for Trip.com.
                return AffiliateParamSpec(
                    idParam: "Allianceid",
                    idValue: allianceID,
                    subIDParam: "SID",
                    fallbackSubIDValue: config.tripComSID
                )
            }
            if let marker = config.travelpayoutsMarker {
                return AffiliateParamSpec(idParam: "marker", idValue: marker, subIDParam: "sub_id", fallbackSubIDValue: nil)
            }
            return nil
        case .klook:
            if let aid = config.klookAID {
                return AffiliateParamSpec(idParam: "aid", idValue: aid, subIDParam: "sub_id", fallbackSubIDValue: nil)
            }
            if let marker = config.travelpayoutsMarker {
                return AffiliateParamSpec(idParam: "marker", idValue: marker, subIDParam: "sub_id", fallbackSubIDValue: nil)
            }
            return nil
        case .viator:
            if let pid = config.viatorPID {
                return AffiliateParamSpec(idParam: "pid", idValue: pid, subIDParam: "mcid", fallbackSubIDValue: nil)
            }
            if let marker = config.travelpayoutsMarker {
                return AffiliateParamSpec(idParam: "marker", idValue: marker, subIDParam: "sub_id", fallbackSubIDValue: nil)
            }
            return nil
        case .twelveGo:
            if let agent = config.twelveGoAgentID {
                return AffiliateParamSpec(idParam: "z", idValue: agent, subIDParam: "sub_id", fallbackSubIDValue: nil)
            }
            if let marker = config.travelpayoutsMarker {
                return AffiliateParamSpec(idParam: "marker", idValue: marker, subIDParam: "sub_id", fallbackSubIDValue: nil)
            }
            return nil
        case .wise:
            if let code = config.wisePartnerCode {
                return AffiliateParamSpec(idParam: "utm_source", idValue: code, subIDParam: "utm_content", fallbackSubIDValue: nil)
            }
            return nil
        case .bounce:
            if let id = config.bouncePartnerID {
                return AffiliateParamSpec(idParam: "ref", idValue: id, subIDParam: "sub_id", fallbackSubIDValue: nil)
            }
            return nil
        case .official12306, .officialVenue:
            return nil
        }
    }

    private static func stripReservedParams(from url: URL, partner: LioAffiliatePartner) -> URL {
        let reserved: Set<String> = switch partner {
        case .tripCom: ["allianceid", "sid", "marker", "sub_id"]
        case .klook: ["aid", "marker", "sub_id"]
        case .viator: ["pid", "mcid", "marker", "sub_id"]
        case .twelveGo: ["z", "marker", "sub_id"]
        case .wise: ["utm_source", "utm_content", "partner", "sub_id"]
        case .bounce: ["ref", "partner", "sub_id"]
        case .official12306, .officialVenue: []
        }
        guard !reserved.isEmpty,
              var components = URLComponents(url: url, resolvingAgainstBaseURL: false),
              let existing = components.queryItems,
              existing.contains(where: { reserved.contains($0.name.lowercased()) }) else {
            return url
        }
        let filtered = existing.filter { !reserved.contains($0.name.lowercased()) }
        components.queryItems = filtered.isEmpty ? nil : filtered
        return components.url ?? url
    }

    private static func decodeToFixedPoint(_ raw: String) -> String {
        var current = raw
        for _ in 0..<6 {
            let plusReplaced = current.replacingOccurrences(of: "+", with: " ")
            guard let decoded = plusReplaced.removingPercentEncoding, decoded != current else {
                return current
            }
            current = decoded
        }
        return current
    }

    private static func foldSeparators(_ value: String) -> String {
        value
            .replacingOccurrences(of: "[-_./+]+", with: " ", options: .regularExpression)
            .split(whereSeparator: { $0.isWhitespace })
            .joined(separator: " ")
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
