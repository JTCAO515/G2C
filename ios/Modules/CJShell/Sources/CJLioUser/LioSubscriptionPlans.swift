import Foundation

/// ADR-0006 (2026-12-28 revision) Non-Renewing Trip Pass catalog + Business Annual membership.
///
/// Compliance invariants:
/// - In-app digital Trip Passes use Apple StoreKit 2 IAP exclusively (Apple 3.1.1).
/// - Member physical-service perks ($5 eSIM + $8 airport pickup) apply ONLY to external
///   physical/real-world service orders (Apple 3.1.3(e)) and are never billed inside IAP.
/// - P0 emergency help is always free across every tier; memory is never auto-deleted on expiry.
public enum LioSubscriptionPlans {
    /// Scoped 7-language helper local to Trip Pass UI (zero edits to B110-7 core language tables).
    static func localize(
        _ language: LioLanguage,
        en: String,
        zh: String,
        ja: String,
        ko: String,
        fr: String,
        es: String,
        ru: String
    ) -> String {
        switch language.bcp47.prefix(2) {
        case "zh": return zh
        case "ja": return ja
        case "ko": return ko
        case "fr": return fr
        case "es": return es
        case "ru": return ru
        default: return en
        }
    }

    public enum BillingKind: String, Equatable, Sendable {
        case nonRenewing = "non_renewing"
        case autoRenewableYearly = "auto_renewable_yearly"

        public func label(_ language: LioLanguage) -> String {
            switch self {
            case .nonRenewing:
                return LioSubscriptionPlans.localize(
                    language,
                    en: "One-time pass · No auto-renewal",
                    zh: "一次性通行证 · 不自动续费",
                    ja: "買い切りパス・自動更新なし",
                    ko: "일회성 패스 · 자동 갱신 없음",
                    fr: "Pass unique · Sans renouvellement",
                    es: "Pase único · Sin renovación automática",
                    ru: "Разовый пропуск · Без автопродления"
                )
            case .autoRenewableYearly:
                return LioSubscriptionPlans.localize(
                    language,
                    en: "Renews yearly · Cancel anytime",
                    zh: "按年自动续期 · 随时可取消",
                    ja: "年額自動更新・いつでも解約可能",
                    ko: "연간 자동 갱신 · 언제든 해지 가능",
                    fr: "Renouvellement annuel · Annulable",
                    es: "Renovación anual · Cancela cuando quieras",
                    ru: "Годовая подписка · Отмена в любой момент"
                )
            }
        }

        public func unitSuffix(_ language: LioLanguage) -> String {
            switch self {
            case .nonRenewing:
                return LioSubscriptionPlans.localize(
                    language,
                    en: "one-time",
                    zh: "一次性",
                    ja: "買い切り",
                    ko: "일회성",
                    fr: "unique",
                    es: "pago único",
                    ru: "разово"
                )
            case .autoRenewableYearly:
                return LioSubscriptionPlans.localize(
                    language,
                    en: "/ year",
                    zh: "/ 年",
                    ja: "/ 年",
                    ko: "/ 년",
                    fr: "/ an",
                    es: "/ año",
                    ru: "/ год"
                )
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

        public func localizedName(_ language: LioLanguage) -> String {
            switch skuID {
            case "pass_sprint_7d":
                return LioSubscriptionPlans.localize(language, en: nameEN, zh: nameZH, ja: "7日間スプリントパス", ko: "7일 스프린트 패스", fr: "Pass Sprint 7 jours", es: "Pase Sprint 7 días", ru: "Спринт-пропуск 7 дн.")
            case "pass_explorer_14d":
                return LioSubscriptionPlans.localize(language, en: nameEN, zh: nameZH, ja: "14日間エクスプローラーパス", ko: "14일 익스플로러 패스", fr: "Pass Explorer 14 jours", es: "Pase Explorer 14 días", ru: "Пропуск Explorer 14 дн.")
            case "pass_explorer_30d":
                return LioSubscriptionPlans.localize(language, en: nameEN, zh: nameZH, ja: "30日間エクスプローラーパス", ko: "30일 익스플로러 패스", fr: "Pass Explorer 30 jours", es: "Pase Explorer 30 días", ru: "Пропуск Explorer 30 дн.")
            case "pass_duo_14d":
                return LioSubscriptionPlans.localize(language, en: nameEN, zh: nameZH, ja: "デュオ14日間パス", ko: "듀오 14일 패스", fr: "Pass Duo 14 jours", es: "Pase Dúo 14 días", ru: "Пропуск Duo 14 дн.")
            case "pass_guardian_14d":
                return LioSubscriptionPlans.localize(language, en: nameEN, zh: nameZH, ja: "ガーディアンVIPパス", ko: "가디언 VIP 패스", fr: "Pass Guardian VIP", es: "Pase Guardian VIP", ru: "Пропуск Guardian VIP")
            default:
                return LioSubscriptionPlans.localize(language, en: nameEN, zh: nameZH, ja: "中国ビジネス年パス", ko: "중국 비즈니스 연간 패스", fr: "Pass Business Annuel", es: "Pase Business Anual", ru: "Бизнес-пропуск на год")
            }
        }

        public func durationLabel(_ language: LioLanguage) -> String {
            if durationDays == 365 {
                return LioSubscriptionPlans.localize(language, en: "1 year", zh: "1 年", ja: "1年間", ko: "1년", fr: "1 an", es: "1 año", ru: "1 год")
            }
            if seatCount > 1 {
                return LioSubscriptionPlans.localize(
                    language,
                    en: "\(durationDays) days · \(seatCount) travelers",
                    zh: "\(durationDays) 天 · \(seatCount) 人同行",
                    ja: "\(durationDays)日間・\(seatCount)名様",
                    ko: "\(durationDays)일 · \(seatCount)인",
                    fr: "\(durationDays) jours · \(seatCount) voyageurs",
                    es: "\(durationDays) días · \(seatCount) viajeros",
                    ru: "\(durationDays) дн. · \(seatCount) путешественника"
                )
            }
            return LioSubscriptionPlans.localize(
                language,
                en: "\(durationDays) days",
                zh: "\(durationDays) 天",
                ja: "\(durationDays)日間",
                ko: "\(durationDays)일",
                fr: "\(durationDays) jours",
                es: "\(durationDays) días",
                ru: "\(durationDays) дн."
            )
        }

        public func physicalPerksSummary(_ language: LioLanguage) -> String {
            if esimCouponCount > 1 {
                return LioSubscriptionPlans.localize(
                    language,
                    en: "Unlocks member travel perks: 2 × $5 off eSIM + $8 off airport pickup",
                    zh: "解锁会员实体旅行券：2 张 eSIM 立减 $5 + 接机立减 $8",
                    ja: "会員特典：eSIM $5割引×2 + 空港送迎 $8割引",
                    ko: "회원 혜택: eSIM $5 할인×2 + 공항 픽업 $8 할인",
                    fr: "Avantages membres : 2 × 5 $ sur eSIM + 8 $ sur transfert",
                    es: "Ventajas: 2 × $5 en eSIM + $8 en traslado aeropuerto",
                    ru: "Бонусы: 2 × $5 на eSIM + $8 на трансфер"
                )
            }
            return LioSubscriptionPlans.localize(
                language,
                en: "Unlocks member travel perks: $5 off eSIM + $8 off airport pickup",
                zh: "解锁会员实体旅行券：eSIM 立减 $5 + 接机立减 $8",
                ja: "会員特典：eSIM $5割引 + 空港送迎 $8割引",
                ko: "회원 혜택: eSIM $5 할인 + 공항 픽업 $8 할인",
                fr: "Avantages membres : 5 $ sur eSIM + 8 $ sur transfert",
                es: "Ventajas: $5 en eSIM + $8 en traslado aeropuerto",
                ru: "Бонусы: $5 на eSIM + $8 на трансфер"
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
