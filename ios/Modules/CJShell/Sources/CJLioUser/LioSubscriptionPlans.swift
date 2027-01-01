import Foundation

/// ADR-0006 (2026-12-28 revision) Non-Renewing Trip Pass catalog + Business Annual membership.
///
/// Compliance invariants:
/// - In-app digital Trip Passes use Apple StoreKit 2 IAP exclusively (Apple 3.1.1).
/// - Member physical-service perks ($5 eSIM + $8 airport pickup) apply ONLY to external
///   physical/real-world service orders (Apple 3.1.3(e)) and are never billed inside IAP.
/// - P0 emergency help is always free across every tier; memory is never auto-deleted on expiry.
public enum LioSubscriptionPlans {
    /// Exhaustive 8-language helper covering `en / zh / ja / ko / fr / es / ru / de`.
    static func localize(
        _ language: LioLanguage,
        en: String,
        zh: String,
        ja: String,
        ko: String,
        fr: String,
        es: String,
        ru: String,
        de: String
    ) -> String {
        language.pick(en: en, zh: zh, fr: fr, ja: ja, ru: ru, es: es, ko: ko, de: de)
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
                    ru: "Разовый пропуск · Без автопродления",
                    de: "Einmalpass · Keine automatische Verlängerung"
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
                    ru: "Годовая подписка · Отмена в любой момент",
                    de: "Jährliche Verlängerung · Jederzeit kündbar"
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
                    ru: "разово",
                    de: "einmalig"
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
                    ru: "/ год",
                    de: "/ Jahr"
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
        /// Included Call Lio voice minutes granted by this Trip Pass tier (Spec §3.3 / Migration 0088).
        public let includedVoiceMinutes: Int

        public var priceText: String {
            "$" + String(format: "%.2f", Double(priceUSCents) / 100.0)
        }

        public var isAutoRenewable: Bool {
            billingKind == .autoRenewableYearly
        }

        public func localizedName(_ language: LioLanguage) -> String {
            switch skuID {
            case "pass_sprint_7d":
                return LioSubscriptionPlans.localize(
                    language, en: nameEN, zh: nameZH, ja: "7日間スプリントパス", ko: "7일 스프린트 패스",
                    fr: "Pass Sprint 7 jours", es: "Pase Sprint 7 días", ru: "Спринт-пропуск 7 дн.", de: "7-Tage-Sprint-Pass"
                )
            case "pass_explorer_14d":
                return LioSubscriptionPlans.localize(
                    language, en: nameEN, zh: nameZH, ja: "14日間エクスプローラーパス", ko: "14일 익스플로러 패스",
                    fr: "Pass Explorer 14 jours", es: "Pase Explorer 14 días", ru: "Пропуск Explorer 14 дн.", de: "14-Tage-Explorer-Pass"
                )
            case "pass_explorer_30d":
                return LioSubscriptionPlans.localize(
                    language, en: nameEN, zh: nameZH, ja: "30日間エクスプローラーパス", ko: "30일 익스플로러 패스",
                    fr: "Pass Explorer 30 jours", es: "Pase Explorer 30 días", ru: "Пропуск Explorer 30 дн.", de: "30-Tage-Explorer-Pass"
                )
            case "pass_duo_14d":
                return LioSubscriptionPlans.localize(
                    language, en: nameEN, zh: nameZH, ja: "デュオ14日間パス", ko: "듀오 14일 패스",
                    fr: "Pass Duo 14 jours", es: "Pase Dúo 14 días", ru: "Пропуск Duo 14 дн.", de: "Duo 14-Tage-Pass"
                )
            case "pass_guardian_14d":
                return LioSubscriptionPlans.localize(
                    language, en: nameEN, zh: nameZH, ja: "ガーディアンVIPパス", ko: "가디언 VIP 패스",
                    fr: "Pass Guardian VIP", es: "Pase Guardian VIP", ru: "Пропуск Guardian VIP", de: "Guardian VIP-Pass"
                )
            default:
                return LioSubscriptionPlans.localize(
                    language, en: nameEN, zh: nameZH, ja: "中国ビジネス年パス", ko: "중국 비즈니스 연간 패스",
                    fr: "Pass Business Annuel", es: "Pase Business Anual", ru: "Бизнес-пропуск на год", de: "China Business Jahrespass"
                )
            }
        }

        public func localizedSubtitle(_ language: LioLanguage) -> String {
            switch skuID {
            case "pass_sprint_7d":
                return LioSubscriptionPlans.localize(
                    language, en: subtitleEN, zh: subtitleZH,
                    ja: "240時間トランジットや短期滞在に", ko: "240시간 환승 또는 단기 여행",
                    fr: "Transit 240 h ou court séjour", es: "Tránsito 240 h o escapada corta",
                    ru: "Транзит 240 ч или короткая поездка", de: "240-Std.-Transit oder kurzer Städtetrip"
                )
            case "pass_explorer_14d":
                return LioSubscriptionPlans.localize(
                    language, en: subtitleEN, zh: subtitleZH,
                    ja: "定番の10〜14日間中国周遊に最適", ko: "10–14일 중국 다도시 여행에 최적",
                    fr: "Idéal pour un itinéraire classique de 10–14 jours", es: "Ideal para rutas clásicas de 10–14 días",
                    ru: "Оптимально для маршрута по Китаю на 10–14 дней", de: "Ideal für klassische 10–14-tägige Chinareisen"
                )
            case "pass_explorer_30d":
                return LioSubscriptionPlans.localize(
                    language, en: subtitleEN, zh: subtitleZH,
                    ja: "30日間ビザ免除のじっくり中国旅に", ko: "30일 무비자 장기 자유여행용",
                    fr: "Séjour prolongé jusqu'à 30 jours sans visa", es: "Aventura extendida de 30 días sin visa",
                    ru: "Глубокое путешествие до 30 дней без визы", de: "Ausgedehnte 30-tägige visumfreie Chinareise"
                )
            case "pass_duo_14d":
                return LioSubscriptionPlans.localize(
                    language, en: subtitleEN, zh: subtitleZH,
                    ja: "2名様・旅程共有＋個別メモリ保持", ko: "2인 동행 · 일정 공유, 개별 메모리",
                    fr: "2 voyageurs · itinéraire partagé, mémoire privée", es: "2 viajeros · itinerario compartido, memoria privada",
                    ru: "2 путешественника · общий маршрут, личная память", de: "2 Reisende · gemeinsamer Plan, privater Speicher"
                )
            case "pass_guardian_14d":
                return LioSubscriptionPlans.localize(
                    language, en: subtitleEN, zh: subtitleZH,
                    ja: "24時間優先の有人リモートサポート", ko: "24시간 우선 원격 지원 및 지연 대응",
                    fr: "Assistance humaine prioritaire 24h/24", es: "Soporte humano prioritario 24/7",
                    ru: "Приоритетная поддержка 24/7 при сбоях", de: "Bevorzugter 24/7-Remote-Support & Hilfe bei Störungen"
                )
            default:
                return LioSubscriptionPlans.localize(
                    language, en: subtitleEN, zh: subtitleZH,
                    ja: "年複数回の中国出張＋英語経費レポート", ko: "연간 다회 출장 + 영문 경비 내역서",
                    fr: "Voyages d'affaires multiples + relevés de frais", es: "Múltiples viajes de negocios + informes de gastos",
                    ru: "Несколько деловых поездок в год + отчёты расходов", de: "Mehrere Chinareisen pro Jahr + englische Spesenberichte"
                )
            }
        }

        public func durationLabel(_ language: LioLanguage) -> String {
            if durationDays == 365 {
                return LioSubscriptionPlans.localize(
                    language, en: "1 year", zh: "1 年", ja: "1年間", ko: "1년",
                    fr: "1 an", es: "1 año", ru: "1 год", de: "1 Jahr"
                )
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
                    ru: "\(durationDays) дн. · \(seatCount) путешественника",
                    de: "\(durationDays) Tage · \(seatCount) Reisende"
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
                ru: "\(durationDays) дн.",
                de: "\(durationDays) Tage"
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
                    ru: "Бонусы: 2 × $5 на eSIM + $8 на трансфер",
                    de: "Mitgliedervorteile: 2 × 5 $ Rabatt auf eSIM + 8 $ auf Flughafentransfer"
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
                ru: "Бонусы: $5 на eSIM + $8 на трансфер",
                de: "Mitgliedervorteile: 5 $ Rabatt auf eSIM + 8 $ auf Flughafentransfer"
            )
        }
    }

    public struct Benefit: Identifiable, Equatable, Sendable {
        public enum Value: Equatable, Sendable {
            case included
            case excluded
            case text(en: String, zh: String)

            public func localized(_ language: LioLanguage) -> String {
                switch self {
                case .included:
                    return LioSubscriptionPlans.localize(
                        language, en: "Included", zh: "包含", ja: "含まれる", ko: "포함",
                        fr: "Inclus", es: "Incluido", ru: "Включено", de: "Enthalten"
                    )
                case .excluded:
                    return LioSubscriptionPlans.localize(
                        language, en: "Not included", zh: "不包含", ja: "対象外", ko: "미포함",
                        fr: "Non inclus", es: "No incluido", ru: "Не включено", de: "Nicht enthalten"
                    )
                case .text(let en, let zh):
                    switch en {
                    case "High limit":
                        return LioSubscriptionPlans.localize(
                            language, en: en, zh: zh, ja: "高上限", ko: "고한도",
                            fr: "Plafond élevé", es: "Límite alto", ru: "Высокий лимит", de: "Hohes Limit"
                        )
                    case "5× 24/7":
                        return LioSubscriptionPlans.localize(
                            language, en: en, zh: zh, ja: "5回 24時間", ko: "5회 24시간",
                            fr: "5× 24h/24", es: "5× 24/7", ru: "5× 24/7", de: "5× 24/7"
                        )
                    case "8× / yr":
                        return LioSubscriptionPlans.localize(
                            language, en: en, zh: zh, ja: "年8回", ko: "연 8회",
                            fr: "8× / an", es: "8× / año", ru: "8× / год", de: "8× / Jahr"
                        )
                    default:
                        return language == .chinese ? zh : en
                    }
                }
            }
        }

        public let id: String
        public let en: String
        public let zh: String
        /// One value per plan in `plans` order (6 items).
        public let values: [Value]

        public func localizedTitle(_ language: LioLanguage) -> String {
            switch id {
            case "chat":
                return LioSubscriptionPlans.localize(
                    language, en: en, zh: zh, ja: "Lioプラン作成・チャット", ko: "Lio 일정 계획 및 대화",
                    fr: "Planification et chat Lio", es: "Planificación y chat Lio", ru: "Планирование и чат Lio", de: "Lio-Planung & Chat"
                )
            case "translate":
                return LioSubscriptionPlans.localize(
                    language, en: en, zh: zh, ja: "メニュー・写真・音声翻訳", ko: "메뉴·사진·음성 번역",
                    fr: "Traduction menu, photo et voix", es: "Traducción de menú, foto y voz", ru: "Перевод меню, фото и голоса", de: "Menü-, Foto- & Sprachübersetzung"
                )
            case "memory":
                return LioSubscriptionPlans.localize(
                    language, en: en, zh: zh, ja: "旅程の長期メモリ", ko: "장기 여행 메모리",
                    fr: "Mémoire de voyage complète", es: "Memoria completa del viaje", ru: "Полная память поездки", de: "Vollständiger Reisespeicher"
                )
            case "remoteHelp":
                return LioSubscriptionPlans.localize(
                    language, en: en, zh: zh, ja: "バイリンガル遠隔サポート", ko: "이중언어 원격 지원",
                    fr: "Aide bilingue à distance", es: "Asistencia bilingüe remota", ru: "Удалённая двуязычная помощь", de: "Zweisprachige Fernhilfe"
                )
            case "expense":
                return LioSubscriptionPlans.localize(
                    language, en: en, zh: zh, ja: "英語経費レポート出力", ko: "영문 경비 내역서 내보내기",
                    fr: "Export de frais en anglais", es: "Exportación de gastos en inglés", ru: "Экспорт расходов на английском", de: "Englischer Spesenexport"
                )
            default:
                return LioSubscriptionPlans.localize(
                    language, en: en, zh: zh, ja: "eSIM・空港送迎特典", ko: "eSIM·공항 픽업 혜택",
                    fr: "Avantages eSIM et transfert", es: "Ventajas eSIM y traslado", ru: "Бонусы eSIM и трансфер", de: "Externe eSIM- & Transfervorteile"
                )
            }
        }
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
            esimCouponCount: 1,
            includedVoiceMinutes: 30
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
            esimCouponCount: 1,
            includedVoiceMinutes: 60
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
            esimCouponCount: 1,
            includedVoiceMinutes: 120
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
            esimCouponCount: 2,
            includedVoiceMinutes: 120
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
            esimCouponCount: 1,
            includedVoiceMinutes: 200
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
            esimCouponCount: 1,
            includedVoiceMinutes: 200
        ),
    ]

    /// Build 115 / RT-11 StoreKit 2 consumable Call Lio Voice Top-Up Pack (never expires per Apple 3.1.1, no auto-renewal, zero boundless claims).
    public struct VoicePack: Identifiable, Equatable, Hashable, Sendable {
        public let id: String
        public let skuID: String
        public let appleProductID: String
        public let minutes: Int
        public let priceUSCents: Int
        public let validityDays: Int?
        public let highlighted: Bool

        public var neverExpires: Bool { validityDays == nil }

        public var seconds: Int { minutes * 60 }

        public var priceText: String {
            "$" + String(format: "%.2f", Double(priceUSCents) / 100.0)
        }

        public func localizedName(_ language: LioLanguage) -> String {
            if minutes == 30 {
                return LioSubscriptionPlans.localize(
                    language,
                    en: "Voice Pack 30 (+30 min)",
                    zh: "语音时长加购包 30 分钟",
                    ja: "音声パック 30（+30分）",
                    ko: "음성 팩 30 (+30분)",
                    fr: "Pack vocal 30 (+30 min)",
                    es: "Paquete de voz 30 (+30 min)",
                    ru: "Пакет минут 30 (+30 мин)",
                    de: "Sprachpaket 30 (+30 Min.)"
                )
            }
            return LioSubscriptionPlans.localize(
                language,
                en: "Voice Pack 120 (+120 min)",
                zh: "语音时长加购包 120 分钟",
                ja: "音声パック 120（+120分）",
                ko: "음성 팩 120 (+120분)",
                fr: "Pack vocal 120 (+120 min)",
                es: "Paquete de voz 120 (+120 min)",
                ru: "Пакет минут 120 (+120 мин)",
                de: "Sprachpaket 120 (+120 Min.)"
            )
        }

        public func localizedSubtitle(_ language: LioLanguage) -> String {
            if minutes == 30 {
                return LioSubscriptionPlans.localize(
                    language,
                    en: "One-time consumable top-up for Call Lio real-time voice · Never expires · No auto-renewal",
                    zh: "一次性消耗型语音时长加购包 · 永不过期 · 不自动续费",
                    ja: "Call Lio 用の買い切り音声チャージ・有効期限なし・自動更新なし",
                    ko: "Call Lio 실시간 음성용 일회성 충전 팩 · 유효기간 없음 · 자동 갱신 없음",
                    fr: "Recharge vocale ponctuelle Call Lio · Sans expiration · Sans renouvellement",
                    es: "Recarga consumible única para Call Lio · Sin caducidad · Sin renovación",
                    ru: "Разовое пополнение минут для Call Lio · Без срока действия · Без автопродления",
                    de: "Einmaliges Verbrauchspaket für Call Lio · Kein Ablaufdatum · Keine Verlängerung"
                )
            }
            return LioSubscriptionPlans.localize(
                language,
                en: "Best value one-time top-up for multi-city Call Lio voice help · Never expires · No auto-renewal",
                zh: "高性价比多城旅途语音加购包 · 永不过期 · 不自动续费",
                ja: "多都市旅行に最適な買い切り音声パック・有効期限なし・自動更新なし",
                ko: "다도시 여행에 알맞은 대용량 일회성 음성 팩 · 유효기간 없음 · 자동 갱신 없음",
                fr: "Meilleure valeur pour plusieurs villes avec Call Lio · Sans expiration · Sans renouvellement",
                es: "Mejor valor para viajes por varias ciudades · Sin caducidad · Sin renovación",
                ru: "Выгодный пакет минут для маршрута по Китаю · Без срока действия · Без автопродления",
                de: "Bestes Preis-Leistungs-Verhältnis für mehrere Städte · Kein Ablaufdatum · Keine Verlängerung"
            )
        }

        public func validityLabel(_ language: LioLanguage) -> String {
            LioSubscriptionPlans.localize(
                language,
                en: "Never expires · Consumable top-up",
                zh: "永不过期 · 一次性加购包",
                ja: "有効期限なし・消費型チャージ",
                ko: "유효기간 없음 · 소모성 충전 팩",
                fr: "Sans expiration · Recharge consommable",
                es: "Sin caducidad · Recarga consumible",
                ru: "Без срока действия · Разовый пакет",
                de: "Kein Ablaufdatum · Verbrauchspaket"
            )
        }
    }

    public static let voicePacks: [VoicePack] = [
        .init(
            id: "voice_pack_30m",
            skuID: "iap_topup_30m",
            appleProductID: "g2c.voice.pack.30m",
            minutes: 30,
            priceUSCents: 499,
            validityDays: nil,
            highlighted: false
        ),
        .init(
            id: "voice_pack_120m",
            skuID: "iap_topup_120m",
            appleProductID: "g2c.voice.pack.120m",
            minutes: 120,
            priceUSCents: 1499,
            validityDays: nil,
            highlighted: true
        ),
    ]

    public static var allAppleProductIDs: [String] {
        plans.map(\.appleProductID)
    }

    public static var allVoicePackProductIDs: [String] {
        voicePacks.map(\.appleProductID)
    }

    public static var allStoreKitProductIDs: [String] {
        allAppleProductIDs + allVoicePackProductIDs
    }

    public static func voicePack(forAppleProductID productID: String) -> VoicePack? {
        voicePacks.first { $0.appleProductID == productID }
    }

    public static func voicePack(forID id: String) -> VoicePack? {
        voicePacks.first { $0.id == id || $0.skuID == id || $0.appleProductID == id }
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
