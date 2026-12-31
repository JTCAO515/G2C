import Foundation

/// Third-party ticket links for a sight (#1593; M4 items 11 and 17, JT 2026-11-25). Until the affiliate
/// credentials are handed over these are plain public search pages with no affiliate ID, and only the
/// sight's public English name goes into the link, when the user taps it. Booking and payment happen on
/// the partner's site.
enum LioAttractionPartner: Sendable, Equatable {
    case tripCom, klook

    struct Link: Sendable, Equatable {
        let partner: LioAttractionPartner
        let url: URL
    }

    /// Venues that stay on their official channels (aligned 1:1 with all 30 `partner_links: false`
    /// venues in `attraction_booking_rules.v1.json` and backend `OFFICIAL_ONLY_RULES`), whatever the rule table says.
    static let officialOnly = [
        "beijing.palace-museum",
        "beijing.national-museum",
        "beijing.mao-mausoleum",
        "beijing.tiananmen-rostrum",
        "beijing.tiananmen-square",
        "beijing.prince-gong-mansion",
        "xian.shaanxi-history-museum",
        "xian.beilin-museum",
        "chengdu.museum",
        "shanghai.museum-east",
        "suzhou.suzhou-museum-main",
        "deyang.sanxingdui-museum",
        "nanjing.nanjing-museum",
        "nanjing.sun-yat-sen-mausoleum",
        "nanjing.nanjing-massacre-memorial",
        "xiamen.gulangyu-ferry",
        "xiamen.xiamen-university",
        "hangzhou.lingyin-feilaifeng",
        "hangzhou.liangzhu-archaeological-ruins",
        "hangzhou.zhejiang-provincial-museum",
        "wuhan.hubei-provincial-museum",
        "changsha.hunan-museum",
        "dunhuang.mogao-caves",
        "lhasa.potala-palace",
        "beijing.lama-temple",
        "shanghai.astronomy-museum",
        "guangzhou.guangdong-museum",
        "zhengzhou.henan-museum",
        "lijiang.jade-dragon-snow-mountain-cableway",
        "chongqing.three-gorges-museum",
        "guangzhou.nanyue-king-museum",
        "guangzhou.chen-clan-ancestral-hall",
        "shenzhen.shenzhen-museum",
        "shenzhen.mocape",
        "chengdu.sichuan-museum",
        "hangzhou.china-national-silk-museum",
        "guilin.elephant-trunk-hill",
        "harbin.unit-731-museum",
        "macau.grand-prix-museum",
        "beijing.china-science-technology-museum",
        "chengdu.wuhou-shrine",
        "nanjing.presidential-palace",
    ]

    /// True once links carry an affiliate ID (server-side hand-off); the #225 disclosure follows it.
    static let affiliateLinks = false

    /// Search words that find the ticket listing better than the formal English name.
    private static let searchTerms = [
        "xian.qin-mausoleum-museum": "Terracotta Warriors",
        "chengdu.panda-base": "Chengdu Panda Base",
        "shanghai.museum-peoples-square": "Shanghai Museum",
    ]

    func name(_ language: LioLanguage) -> String {
        switch self {
        case .tripCom: "Trip.com"
        case .klook: "Klook"
        }
    }

    static func links(for rule: LioAttractionBookingRule) -> [Link] {
        guard rule.partnerLinks, !rule.officialOnly, !officialOnly.contains(rule.id) else { return [] }
        let term = searchTerms[rule.id] ?? rule.nameEN
        // Each partner's own public search page; the parameter name comes from the address itself.
        let searches: [(LioAttractionPartner, String)] = [
            (.tripCom, "https://www.trip.com/things-to-do/list?keyword="),
            (.klook, "https://www.klook.com/search/result/?query="),
        ]
        return searches.compactMap { partner, address in
            guard var components = URLComponents(string: address),
                  let name = components.queryItems?.first?.name else { return nil }
            components.queryItems = [URLQueryItem(name: name, value: term)]
            return components.url.map { Link(partner: partner, url: $0) }
        }
    }

    /// Where booking and payment happen: only the official channel when no third-party link is offered.
    static func paymentNote(_ language: LioLanguage, for rule: LioAttractionBookingRule) -> String {
        links(for: rule).isEmpty
            ? language.text("Booking and payment happen on the official channel; Go2China does not sell tickets.",
                            "预约和付款都在官方渠道完成，Go2China 不售票。")
            : language.text("Booking and payment happen on the official channel or the ticket site; Go2China does not sell tickets.",
                            "预约和付款在官方渠道或票务网站完成，Go2China 不售票。")
    }

    static func disclosure(_ language: LioLanguage, affiliate: Bool = affiliateLinks) -> String? {
        affiliate ? LioHotelResults.disclosure(language) : nil
    }

    /// L1-attributed partner links via `LioAffiliateLinkBuilder`.
    /// Enforces `officialOnly` strictly and downgrades to plain public URLs (`affiliateActive = false`)
    /// when no affiliate ID is configured.
    static func affiliateLinks(
        for rule: LioAttractionBookingRule,
        config: LioAffiliateConfig = .fromBundle(),
        subID: String? = nil
    ) -> [LioAffiliateLinkResult] {
        guard rule.partnerLinks, !rule.officialOnly, !officialOnly.contains(rule.id) else { return [] }
        return links(for: rule).compactMap { link in
            LioAffiliateLinkBuilder.buildAttractionLink(for: rule, link: link, config: config, subID: subID)
        }
    }
}
