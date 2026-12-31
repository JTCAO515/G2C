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
        case .official12306:
            language.pick(
                en: "12306 (China Railway)",
                zh: "12306 铁路官网",
                fr: "12306 (China Railway)",
                ja: "12306（中国鉄路公式）",
                ru: "12306 (Китайские ж/д)",
                es: "12306 (Ferrocarriles de China)",
                ko: "12306 (중국철도 공식)",
                de: "12306 (China Railway)"
            )
        case .officialVenue:
            language.pick(
                en: "Official channel",
                zh: "官方渠道",
                fr: "Canal officiel",
                ja: "公式チャネル",
                ru: "Официальный канал",
                es: "Canal oficial",
                ko: "공식 채널",
                de: "Offizieller Kanal"
            )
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
            return language.pick(
                en: "Official",
                zh: "官方渠道",
                fr: "Officiel",
                ja: "公式",
                ru: "Официально",
                es: "Oficial",
                ko: "공식",
                de: "Offiziell"
            )
        }
        return affiliateActive
            ? language.pick(
                en: "Partner · Affiliate",
                zh: "合作 · 推广",
                fr: "Partenaire · Affilié",
                ja: "提携・広告",
                ru: "Партнёр · Реклама",
                es: "Socio · Afiliado",
                ko: "제휴 · 광고",
                de: "Partner · Anzeige"
            )
            : language.pick(
                en: "Partner",
                zh: "合作",
                fr: "Partenaire",
                ja: "提携",
                ru: "Партнёр",
                es: "Socio",
                ko: "제휴",
                de: "Partner"
            )
    }

    func disclosure(_ language: LioLanguage) -> String {
        let name = partner.displayName(language)
        switch disclosureKind {
        case .official:
            return language.pick(
                en: "Official channel · Booking and payment happen directly on the official website.",
                zh: "官方渠道 · 预约和付款均在官方网站直接完成。",
                fr: "Canal officiel · La réservation et le paiement ont lieu directement sur le site officiel.",
                ja: "公式チャネル・予約と決済は公式サイト上で直接行われます。",
                ru: "Официальный канал · Бронирование и оплата проходят напрямую на официальном сайте.",
                es: "Canal oficial · La reserva y el pago se realizan directamente en el sitio web oficial.",
                ko: "공식 채널 · 예약과 결제는 공식 웹사이트에서 직접 진행됩니다.",
                de: "Offizieller Kanal · Buchung und Zahlung erfolgen direkt auf der offiziellen Website."
            )
        case .affiliateActive:
            return LioHotelResults.disclosure(language)
        case .affiliateInactive:
            return language.pick(
                en: "Partner · Opens \(name) in-app. No affiliate commission link is active yet.",
                zh: "合作渠道 · 应用内打开 \(name)。当前未启用分佣链接。",
                fr: "Partenaire · Ouvre \(name) dans l'app. Aucun lien de commission affilié actif.",
                ja: "提携チャネル・アプリ内で \(name) を開きます。紹介手数料リンクは有効ではありません。",
                ru: "Партнёр · Открывает \(name) в приложении. Партнёрская ссылка с комиссией не активна.",
                es: "Socio · Abre \(name) en la app. Aún no hay enlace de comisión de afiliado activo.",
                ko: "제휴 채널 · 앱 내에서 \(name)을(를) 엽니다. 제휴 수수료 링크는 활성화되지 않았습니다.",
                de: "Partner · Öffnet \(name) in der App. Derzeit ist kein Provisionslink aktiv."
            )
        case .serverRelayUnknown:
            return language.pick(
                en: "Booking and payment happen on \(name). If a partner commission applies, it will be disclosed.",
                zh: "预订与付款在 \(name) 完成；如启用合作推广将另行明示。",
                fr: "La réservation et le paiement ont lieu sur \(name). Si une commission partenaire s'applique, elle sera indiquée.",
                ja: "予約と決済は \(name) で行われます。提携プロモーションが適用される場合は別途明示します。",
                ru: "Бронирование и оплата проходят на \(name). Если применяется партнёрское вознаграждение, это будет указано отдельно.",
                es: "La reserva y el pago se realizan en \(name). Si aplica una comisión de socio, se indicará claramente.",
                ko: "예약과 결제는 \(name)에서 진행됩니다. 제휴 수수료가 적용되는 경우 별도로 안내됩니다.",
                de: "Buchung und Zahlung erfolgen auf \(name). Falls eine Partnerprovision anfällt, wird dies transparent angegeben."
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

    private static let tradToSimpMap: [Character: Character] = [
        "宮": "宫", "館": "馆", "陝": "陕", "歷": "历", "歴": "历", "東": "东", "廣": "广", "広": "广",
        "場": "场", "樓": "楼", "澤": "泽", "沢": "泽", "紀": "纪", "記": "记", "國": "国", "華": "华",
        "門": "门", "陽": "阳", "陰": "阴", "萬": "万", "壽": "寿", "園": "园", "臺": "台", "區": "区",
        "藝": "艺", "術": "术", "號": "号", "開": "开", "關": "关", "體": "体", "實": "实", "預": "预",
        "約": "约", "購": "购", "搶": "抢", "黃": "黄", "無": "无", "書": "书", "畫": "画", "廟": "庙",
        "廳": "厅", "專": "专", "會": "会", "長": "长", "進": "进", "運": "运", "這": "这", "個": "个",
        "為": "为", "與": "与", "來": "来", "從": "从", "後": "后", "裡": "里", "內": "内", "觀": "观",
        "覽": "览", "證": "证", "請": "请", "買": "买", "賣": "卖", "網": "网", "鐵": "铁", "務": "务",
        "經": "经", "線": "线",
    ]

    /// All 10 official-only attractions in Simplified/Traditional Chinese, Japanese, Korean, English,
    /// German, French, Spanish, and Russian (aligned 1:1 with backend `OFFICIAL_ONLY_RULES`).
    private static let officialOnlyKeywords: [String] = [
        // 1. Palace Museum / Forbidden City
        "故宫博物院", "故宫", "紫禁城",
        "palace museum", "forbidden city", "palacemuseum", "forbiddencity",
        "verbotene stadt", "palastmuseum peking", "palastmuseum",
        "cite interdite", "musee du palais", "ciudad prohibida", "museo del palacio",
        "запретный город", "дворец гугун", "гугун",
        "자금성", "고궁박물원", "고궁",
        // 2. National Museum of China
        "中国国家博物馆", "国家博物馆", "国博",
        "national museum of china", "china national museum", "beijing national museum",
        "chinesisches nationalmuseum", "nationalmuseum chinas",
        "musee national de chine", "museo nacional de china", "национальный музей китая",
        "중국국가박물관", "중국 국가박물관",
        // 3. Chairman Mao Memorial Hall
        "毛主席纪念堂", "毛泽东纪念堂", "毛主席纪念馆", "毛泽东纪念馆",
        "chairman mao memorial hall", "chairman mao memorial", "chairman mao mausoleum",
        "mao mausoleum", "mausoleum of mao zedong", "mao zedong memorial hall",
        "mausoleum mao zedongs", "mausolee de mao zedong", "mausoleo de mao zedong",
        "мавзолей мао цзэдуна", "마오쩌둥 기념당", "모주석 기념당",
        // 4. Tian'anmen Rostrum
        "天安门城楼", "天安门楼",
        "tiananmen rostrum", "tian'anmen rostrum", "tiananmen gate tower", "tian'anmen gate tower",
        "tiananmen-tor", "tribune am tiananmen", "tribune de tiananmen", "tribune de tian'anmen",
        "tribuna de tiananmen", "трибуна тяньаньмэнь", "천안문 성루", "톈안먼 성루",
        // 5. Tian'anmen Square
        "天安门广场", "天安门",
        "tiananmen square", "tian'anmen square", "tiananmen", "tian'anmen",
        "tiananmen-platz", "platz des himmlischen friedens",
        "place tiananmen", "place tian'anmen", "plaza de tiananmen",
        "площадь тяньаньмэнь", "천안문 광장", "톈안먼 광장",
        // 6. Prince Gong's Mansion
        "恭王府博物馆", "恭王府",
        "prince gong's mansion", "prince gong mansion", "prince kung's mansion",
        "prince gong's mansion museum", "prince kung's palace museum", "princegongmansion",
        "residenz des prinzen gong", "prinz-gong-palast",
        "residence du prince gong", "palais du prince gong",
        "mansion del principe gong", "дворец князя гуна",
        "공왕부", "공왕부 박물관",
        // 7. Shaanxi History Museum
        "陕西历史博物馆本馆", "陕西历史博物馆小寨馆", "陕西历史博物馆", "陕历博",
        "shaanxi history museum", "shaanxihistorymuseum",
        "shaanxi-geschichtsmuseum", "geschichtsmuseum shaanxi",
        "musee d'histoire du shaanxi", "museo de historia de shaanxi",
        "исторический музей шэньси", "산시역사박물관", "섬서역사박물관",
        // 8. Xi'an Beilin Museum
        "西安碑林博物馆", "西安碑林", "碑林博物馆", "碑林",
        "xi'an beilin museum", "xian beilin museum", "beilin museum", "beilinmuseum",
        "forest of stone steles", "forest of steles",
        "beilin-museum", "stelenwald-museum",
        "musee de la foret de steles", "museo del bosque de estelas",
        "музей бэйлинь", "лес стел", "시안 비림박물관", "비림박물관",
        // 9. Chengdu Museum
        "成都博物馆新馆", "成都市博物馆", "成都博物馆", "成博",
        "chengdu museum", "chengdumuseum", "chengdu-museum",
        "musee de chengdu", "museo de chengdu", "музей чэнду",
        "청두박물관", "청두 박물관",
        // 10. Shanghai Museum East
        "上海博物馆东馆", "上博东馆",
        "shanghai museum east", "shanghai museum east wing", "shanghaimuseumeast",
        "shanghai-museum ost", "musee de shanghai est", "museo de shanghai este",
        "шанхайский музей восточный корпус",
        "상하이박물관 동관", "상하이 박물관 동관",
    ]

    private static let officialOnlyExactKeywords: Set<String> = [
        "national museum",
        "the national museum",
        "suzhou museum",
        "苏州博物馆",
        "guangdong museum",
        "nanjing museum",
    ]

    private static let officialOnlyHosts: [String] = [
        "dpm.org.cn",
        "chnmuseum.cn",
        "tiananmenchenglou.com",
        "tamgw.beijing.gov.cn",
        "pgm.org.cn",
        "sxhm.com",
        "beilin-museum.com",
        "xablbwg.cn",
        "cdmuseum.com",
        "shanghaimuseum.net",
    ]

    private static let officialOnlySharedHostPrefixes: [(host: String, pathPrefix: String)] = [
        ("cpc.people.com.cn", "/gb/143527/143528"),
        ("english.beijing.gov.cn", "/latest/news/202409/t20240923_3903395.html"),
        ("shanghaimuseum.cn", "/mu/frontend/pg/service/visit-east"),
        ("www.shanghaimuseum.cn", "/mu/frontend/pg/service/visit-east"),
    ]

    private static let dynamicOfficialOnlyKeywords: [String] = {
        var out: [String] = []
        var seen = Set<String>()
        for rule in LioAttractionBookingRule.all where rule.officialOnly || !rule.partnerLinks {
            for candidate in [rule.nameZH, rule.nameEN] + rule.aliases {
                let norm = normalizeMatchText(candidate)
                guard !norm.isEmpty, !officialOnlyExactKeywords.contains(norm), seen.insert(norm).inserted else {
                    continue
                }
                out.append(candidate)
            }
        }
        return out
    }()

    private static let allOfficialOnlyKeywords: [String] = officialOnlyKeywords + dynamicOfficialOnlyKeywords

    private static let sharedOrGenericHosts: Set<String> = [
        "english.beijing.gov.cn", "cpc.people.com.cn", "www.gov.cn", "gov.cn",
        "shanghaimuseum.cn", "www.shanghaimuseum.cn",
        "szmuseum.com", "www.szmuseum.com",
        "hzzx.gov.cn", "www.hzzx.gov.cn",
        "xizang.gov.cn", "www.xizang.gov.cn", "wlt.xizang.gov.cn",
        "lijiang.cn", "www.lijiang.cn",
        "gz.gov.cn", "www.gz.gov.cn", "wglj.gz.gov.cn",
        "wtl.sz.gov.cn", "szft.gov.cn", "www.szft.gov.cn",
        "wwj.sc.gov.cn", "ehangzhou.gov.cn", "www.ehangzhou.gov.cn",
        "wglj.guilin.gov.cn", "hlj.news.cn",
        "glljsh.com", "www.glljsh.com",
        "wlt.hlj.gov.cn",
        "wlj.nanjing.gov.cn",
        "cq.gov.cn", "www.cq.gov.cn",
        "zschina.nanjing.gov.cn",
        "xinhuanet.com", "www.xinhuanet.com",
        "xhby.net", "www.xhby.net",
        "hznews.hangzhou.com.cn",
        "ctnews.com.cn", "www.ctnews.com.cn",
        "news.xmnn.cn", "xmnn.cn",
        "cq.cnr.cn", "cnr.cn", "www.cnr.cn",
        "m.tibetcti.com", "tibetcti.com",
    ]

    private static let allOfficialOnlySharedHostPrefixes: [(host: String, pathPrefix: String)] = {
        var out = officialOnlySharedHostPrefixes
        var seen = Set(out.map { "\($0.host)|\($0.pathPrefix)" })
        for rule in LioAttractionBookingRule.all where rule.officialOnly || !rule.partnerLinks {
            for u in [rule.officialChannel.url] + rule.sources {
                guard let raw = u.host?.lowercased(), !raw.isEmpty else { continue }
                let bare = raw.hasPrefix("www.") ? String(raw.dropFirst(4)) : raw
                guard sharedOrGenericHosts.contains(raw) || sharedOrGenericHosts.contains(bare) else {
                    continue
                }
                let lowerPath = u.path.lowercased()
                guard !lowerPath.isEmpty, lowerPath != "/" else { continue }
                for hVar in [raw, bare] {
                    let key = "\(hVar)|\(lowerPath)"
                    if seen.insert(key).inserted {
                        out.append((hVar, lowerPath))
                    }
                }
            }
        }
        return out
    }()

    private static let allOfficialOnlyHosts: [String] = {
        var hosts = Set(officialOnlyHosts)
        for rule in LioAttractionBookingRule.all where rule.officialOnly || !rule.partnerLinks {
            for u in [rule.officialChannel.url] + rule.sources {
                guard let raw = u.host?.lowercased(), !raw.isEmpty else { continue }
                let bare = raw.hasPrefix("www.") ? String(raw.dropFirst(4)) : raw
                if !sharedOrGenericHosts.contains(raw) && !sharedOrGenericHosts.contains(bare) {
                    hosts.insert(bare)
                }
            }
        }
        return Array(hosts).sorted()
    }()

    static func isOfficialOnlyVenue(id: String) -> Bool {
        officialOnlyVenueIDs.contains(normalizeMatchText(id))
    }

    static func isOfficialOnlyVenue(id: String, nameZH: String, nameEN: String) -> Bool {
        if isOfficialOnlyVenue(id: id) { return true }
        return matchesOfficialOnlyText(nameZH) || matchesOfficialOnlyText(nameEN)
    }

    private static func matchesOfficialOnlyText(_ raw: String) -> Bool {
        let forms = matchForms(raw)
        guard !forms.isEmpty else { return false }
        for form in forms {
            if officialOnlyExactKeywords.contains(form) {
                return true
            }
        }
        for kw in allOfficialOnlyKeywords {
            let normKW = normalizeMatchText(kw)
            let foldedKW = foldSeparators(normKW)
            let noAposKW = foldedKW.replacingOccurrences(of: "'", with: "")
            let compactKW = noAposKW.replacingOccurrences(of: " ", with: "")
            for cand in forms {
                if cand.contains(normKW)
                    || (!foldedKW.isEmpty && cand.contains(foldedKW))
                    || (!noAposKW.isEmpty && cand.contains(noAposKW))
                    || (compactKW.count >= 4 && cand.contains(compactKW)) {
                    return true
                }
            }
        }
        return false
    }

    private static func isOfficialOnlyURL(_ url: URL) -> Bool {
        let host = (url.host ?? "").lowercased()
        if allOfficialOnlyHosts.contains(where: { host == $0 || host.hasSuffix(".\($0)") }) {
            return true
        }
        guard let decodedPath = decodeToFixedPoint(url.path) else {
            return true // Fail-closed on excessively encoded URLs.
        }
        let lowerPath = decodedPath.lowercased()
        if allOfficialOnlySharedHostPrefixes.contains(where: { host == $0.host && lowerPath.hasPrefix($0.pathPrefix) }) {
            return true
        }
        let rawTarget = [url.path, url.query ?? "", url.fragment ?? ""].joined(separator: " ")
        guard let decodedRaw = decodeToFixedPoint(rawTarget) else {
            return true // Fail-closed on excessively encoded URLs.
        }
        let decoded = normalizeMatchText(decodedRaw)
        if allOfficialOnlyHosts.contains(where: { decoded.contains($0) }) {
            return true
        }
        if allOfficialOnlySharedHostPrefixes.contains(where: { decoded.contains($0.host) && decoded.contains($0.pathPrefix) }) {
            return true
        }
        return matchesOfficialOnlyText(decodedRaw)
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
              !rule.officialOnly,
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

    private static func decodeToFixedPoint(_ raw: String) -> String? {
        var current = raw
        for _ in 0..<8 {
            let plusReplaced = current.replacingOccurrences(of: "+", with: " ")
            guard let decoded = plusReplaced.removingPercentEncoding else {
                return nil
            }
            if decoded == current {
                return current
            }
            current = decoded
        }
        // Fail-closed if percent escapes remain after 8 rounds (blocks excessive multi-layer encoding bypass).
        if current.range(of: "%[0-9a-fA-F]{2}", options: .regularExpression) != nil {
            return nil
        }
        return current
    }

    private static func normalizeMatchText(_ raw: String) -> String {
        // 1. Strip invisible Unicode format / zero-width scalars (Cf, e.g. \u{200B}, \u{FEFF}, \u{2060}, \u{00AD}).
        var stripped = String()
        stripped.reserveCapacity(raw.count)
        for scalar in raw.unicodeScalars {
            if scalar.properties.generalCategory == .format || scalar.value == 0x00AD {
                continue
            }
            switch scalar.value {
            case 0x2018, 0x2019, 0x02BC, 0xFF07, 0x0060:
                stripped.append("'")
            default:
                stripped.unicodeScalars.append(scalar)
            }
        }
        // 2. NFKC compatibility normalization + Traditional-to-Simplified CJK folding.
        let nfkc = stripped.precomposedStringWithCompatibilityMapping
        var folded = String()
        folded.reserveCapacity(nfkc.count)
        for ch in nfkc {
            folded.append(tradToSimpMap[ch] ?? ch)
        }
        // 3. Strip combining diacritics (e.g. Cité -> Cite, Musée -> Musee, Tribüne -> Tribune).
        let decomposed = folded.decomposedStringWithCanonicalMapping
        var noDiacritics = String()
        noDiacritics.reserveCapacity(decomposed.count)
        for scalar in decomposed.unicodeScalars where scalar.properties.generalCategory != .nonspacingMark {
            noDiacritics.unicodeScalars.append(scalar)
        }
        return noDiacritics
            .lowercased()
            .split(whereSeparator: { $0.isWhitespace })
            .joined(separator: " ")
    }

    private static func foldSeparators(_ value: String) -> String {
        value
            .replacingOccurrences(of: "[()（）\\[\\]【】]", with: " ", options: .regularExpression)
            .replacingOccurrences(of: "[-_./+]+", with: " ", options: .regularExpression)
            .split(whereSeparator: { $0.isWhitespace })
            .joined(separator: " ")
    }

    private static func matchForms(_ raw: String) -> [String] {
        let base = normalizeMatchText(raw)
        guard !base.isEmpty else { return [] }
        var forms: [String] = [base]
        let unwrapped = base
            .replacingOccurrences(of: "[()（）\\[\\]【】]", with: "", options: .regularExpression)
            .split(whereSeparator: { $0.isWhitespace })
            .joined(separator: " ")
        if !unwrapped.isEmpty && !forms.contains(unwrapped) {
            forms.append(unwrapped)
        }
        let folded = foldSeparators(base)
        if !folded.isEmpty && !forms.contains(folded) {
            forms.append(folded)
        }
        let noApos = folded.replacingOccurrences(of: "'", with: "")
        if !noApos.isEmpty && !forms.contains(noApos) {
            forms.append(noApos)
        }
        let compact = noApos.replacingOccurrences(of: " ", with: "")
        if !compact.isEmpty && !forms.contains(compact) {
            forms.append(compact)
        }
        return forms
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
