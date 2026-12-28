import Foundation

/// ADR-0006 (2026-12-28 revision) Non-Renewing Trip Pass catalog + Business Annual membership.
///
/// Compliance invariants:
/// - In-app digital Trip Passes use Apple StoreKit 2 IAP exclusively (Apple 3.1.1).
/// - Member physical-service perks ($5 eSIM + $8 airport pickup) apply ONLY to external
///   physical/real-world service orders (Apple 3.1.3(e)) and are never billed inside IAP.
/// - P0 emergency help is always free across every tier; memory is never auto-deleted on expiry.
public enum LioSubscriptionPlans {
    public enum BillingKind: String, Equatable, Sendable {
        case nonRenewing = "non_renewing"
        case autoRenewableYearly = "auto_renewable_yearly"

        public func label(_ language: LioLanguage) -> String {
            switch self {
            case .nonRenewing:
                return language.text("One-time pass · No auto-renewal", "一次性通行证 · 不自动续费")
            case .autoRenewableYearly:
                return language.text("Renews yearly · Cancel anytime", "按年自动续期 · 随时可取消")
            }
        }

        public func unitSuffix(_ language: LioLanguage) -> String {
            switch self {
            case .nonRenewing:
                return language.text("one-time", "一次性")
            case .autoRenewableYearly:
                return language.text("/ year", "/ 年")
            }
        }
    }

    public struct Plan: Identifiable, Equatable, Sendable {
        public let id: String
        public let skuID: String
        public let appleProductID: String
        public let nameEN: String
        public let nameZH: String
        public let subtitleEN: String
        public let subtitleZH: String
        /// Reference price in US cents (live localized price is loaded from StoreKit 2 `Product.displayPrice`).
        public let priceUSCents: Int
        public let durationDays: Int
        public let seatCount: Int
        public let tierRank: Int
        public let billingKind: BillingKind
        public let highlighted: Bool
        /// External physical-service perks unlocked on activation (Apple 3.1.3(e) isolated).
        public let esimCouponUSDCents: Int
        public let transferCouponUSDCents: Int
        public let esimCouponCount: Int

        public var priceText: String {
            "$" + String(format: "%.2f", Double(priceUSCents) / 100.0)
        }

        public var isAutoRenewable: Bool {
            billingKind == .autoRenewableYearly
        }

        public func durationLabel(_ language: LioLanguage) -> String {
            if durationDays == 365 {
                return language.text("1 year", "1 年")
            }
            if seatCount > 1 {
                return language.text("\(durationDays) days · \(seatCount) travelers", "\(durationDays) 天 · \(seatCount) 人同行")
            }
            return language.text("\(durationDays) days", "\(durationDays) 天")
        }

        public func physicalPerksSummary(_ language: LioLanguage) -> String {
            if esimCouponCount > 1 {
                return language.text(
                    "Unlocks member travel perks: 2 × $5 off eSIM + $8 off airport pickup",
                    "解锁会员实体旅行券：2 张 eSIM 立减 $5 + 接机立减 $8"
                )
            }
            return language.text(
                "Unlocks member travel perks: $5 off eSIM + $8 off airport pickup",
                "解锁会员实体旅行券：eSIM 立减 $5 + 接机立减 $8"
            )
        }
    }

    public struct Benefit: Identifiable, Equatable, Sendable {
        public enum Value: Equatable, Sendable {
            case included
            case excluded
            case text(en: String, zh: String)
        }

        public let id: String
        public let en: String
        public let zh: String
        /// One value per plan in `plans` order (6 items).
        public let values: [Value]
    }

    public static let plans: [Plan] = [
        .init(
            id: "sprint7d",
            skuID: "pass_sprint_7d",
            appleProductID: "space.go2china.app.pass.sprint7d",
            nameEN: "7-Day Sprint Pass",
            nameZH: "7天短途通行证",
            subtitleEN: "240h transit or short city break",
            subtitleZH: "240小时过境或短途出行",
            priceUSCents: 1199,
            durationDays: 7,
            seatCount: 1,
            tierRank: 10,
            billingKind: .nonRenewing,
            highlighted: false,
            esimCouponUSDCents: 500,
            transferCouponUSDCents: 800,
            esimCouponCount: 1
        ),
        .init(
            id: "explorer14d",
            skuID: "pass_explorer_14d",
            appleProductID: "space.go2china.app.pass.explorer14d",
            nameEN: "14-Day Explorer Pass",
            nameZH: "14天主力畅游证",
            subtitleEN: "Best fit for classic 10–14 day China routes",
            subtitleZH: "最适合 10–14 天经典多城中国游",
            priceUSCents: 1999,
            durationDays: 14,
            seatCount: 1,
            tierRank: 20,
            billingKind: .nonRenewing,
            highlighted: true,
            esimCouponUSDCents: 500,
            transferCouponUSDCents: 800,
            esimCouponCount: 1
        ),
        .init(
            id: "explorer30d",
            skuID: "pass_explorer_30d",
            appleProductID: "space.go2china.app.pass.explorer30d",
            nameEN: "30-Day Explorer Pass",
            nameZH: "30天深度畅游证",
            subtitleEN: "Extended 30-day visa-free China adventure",
            subtitleZH: "30天免签深度多城自由行",
            priceUSCents: 2999,
            durationDays: 30,
            seatCount: 1,
            tierRank: 30,
            billingKind: .nonRenewing,
            highlighted: false,
            esimCouponUSDCents: 500,
            transferCouponUSDCents: 800,
            esimCouponCount: 1
        ),
        .init(
            id: "duo14d",
            skuID: "pass_duo_14d",
            appleProductID: "space.go2china.app.pass.duo14d",
            nameEN: "Duo 14-Day Pass",
            nameZH: "双人14天同行证",
            subtitleEN: "2 travelers · shared itinerary, private memory",
            subtitleZH: "2位旅伴共享行程、各自保留独立记忆",
            priceUSCents: 3499,
            durationDays: 14,
            seatCount: 2,
            tierRank: 35,
            billingKind: .nonRenewing,
            highlighted: false,
            esimCouponUSDCents: 500,
            transferCouponUSDCents: 800,
            esimCouponCount: 2
        ),
        .init(
            id: "guardian14d",
            skuID: "pass_guardian_14d",
            appleProductID: "space.go2china.app.pass.guardian14d",
            nameEN: "Guardian VIP Pass",
            nameZH: "14天尊享守护证",
            subtitleEN: "Priority 24/7 human remote support & disruption help",
            subtitleZH: "全天候优先人工远程协助与延误协调",
            priceUSCents: 4999,
            durationDays: 14,
            seatCount: 1,
            tierRank: 40,
            billingKind: .nonRenewing,
            highlighted: false,
            esimCouponUSDCents: 500,
            transferCouponUSDCents: 800,
            esimCouponCount: 1
        ),
        .init(
            id: "businessAnnual",
            skuID: "pass_business_annual",
            appleProductID: "space.go2china.app.pass.business_annual",
            nameEN: "China Business Annual",
            nameZH: "商旅年卡",
            subtitleEN: "Multiple China trips per year + expense summaries",
            subtitleZH: "全年多次来华商旅与英文报销清单",
            priceUSCents: 5999,
            durationDays: 365,
            seatCount: 1,
            tierRank: 50,
            billingKind: .autoRenewableYearly,
            highlighted: false,
            esimCouponUSDCents: 500,
            transferCouponUSDCents: 800,
            esimCouponCount: 1
        ),
    ]

    public static var allAppleProductIDs: [String] {
        plans.map(\.appleProductID)
    }

    public static func plan(forAppleProductID productID: String) -> Plan? {
        plans.first { $0.appleProductID == productID }
    }

    public static func plan(forSKU skuID: String) -> Plan? {
        plans.first { $0.skuID == skuID || $0.id == skuID }
    }

    /// "High limit (fair use)" rather than "unlimited" (ADR-0006 & #1452).
    private static let highLimit = Benefit.Value.text(en: "High limit", zh: "高额度")

    public static let benefits: [Benefit] = [
        .init(
            id: "chat",
            en: "Lio planning & chat",
            zh: "Lio 规划与对话",
            values: [highLimit, highLimit, highLimit, highLimit, highLimit, highLimit]
        ),
        .init(
            id: "translate",
            en: "Menu, photo & voice translation",
            zh: "菜单、拍照与语音翻译",
            values: [.included, .included, .included, .included, .included, .included]
        ),
        .init(
            id: "memory",
            en: "Full travel memory",
            zh: "完整跨日长记忆",
            values: [.included, .included, .included, .included, .included, .included]
        ),
        .init(
            id: "remoteHelp",
            en: "Remote bilingual assist",
            zh: "轻量双语远程协助",
            values: [
                .text(en: "1×", zh: "1 次"),
                .text(en: "2×", zh: "2 次"),
                .text(en: "3×", zh: "3 次"),
                .text(en: "3×", zh: "3 次"),
                .text(en: "5× 24/7", zh: "5 次全天候"),
                .text(en: "8× / yr", zh: "每年 8 次"),
            ]
        ),
        .init(
            id: "expense",
            en: "English expense export",
            zh: "英文商旅报销清单",
            values: [.excluded, .included, .included, .included, .included, .included]
        ),
        .init(
            id: "travelPerks",
            en: "External eSIM & pickup perks",
            zh: "实体 eSIM 与接机立减券",
            values: [
                .text(en: "$5+$8", zh: "$5+$8"),
                .text(en: "$5+$8", zh: "$5+$8"),
                .text(en: "$5+$8", zh: "$5+$8"),
                .text(en: "2×$5+$8", zh: "2×$5+$8"),
                .text(en: "$5+$8", zh: "$5+$8"),
                .text(en: "$5+$8", zh: "$5+$8"),
            ]
        ),
    ]
}
