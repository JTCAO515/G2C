import Foundation
import SwiftUI

/// Master gate for Build 107 interactive commerce preview mode (Plan A).
/// Strictly fail-closed: returns `false` unless `Info.plist[G2CCommercePreviewModeEnabled] == "YES"`
/// (or a `DEBUG` UserDefaults override is explicitly set).
/// Removing `G2C_COMMERCE_PREVIEW_MODE_ENABLED` from `tooling/release/app_flags.json` cleanly disables
/// every preview banner, sample fixture, and placeholder service entry with zero residue.
enum LioCommercePreviewModeFeature {
    static let defaultsKey = "G2CCommercePreviewModeEnabled"
    static let infoKey = "G2CCommercePreviewModeEnabled"

    static func isEnabled(
        defaults: UserDefaults = .standard,
        info: [String: Any]? = Bundle.main.infoDictionary
    ) -> Bool {
        if LioAppStoreReleaseFeature.isAppStoreRelease(info: info) {
            return false
        }
        #if DEBUG
        if let override = defaults.object(forKey: defaultsKey) as? Bool {
            return override
        }
        #endif
        return info?[infoKey] as? String == "YES"
    }
}

/// Shared copy for Preview Mode banners and controls.
enum LioCommercePreviewCopy {
    static func bannerTitle(_ language: LioLanguage) -> String {
        language.pick(
            en: "Preview Mode · Simulated UI only, no real charge",
            zh: "预览演示模式 · 仅展示界面与交互，不产生真实扣款",
            fr: "Mode aperçu · Interface simulée uniquement, sans frais",
            ja: "プレビューモード・操作イメージのみ（課金なし）",
            ru: "Режим предпросмотра · Только демо-интерфейс, без списаний",
            es: "Modo vista previa · Solo interfaz simulada, sin cargos",
            ko: "미리보기 모드 · 시뮬레이션 화면 전용, 실제 청구 없음",
            de: "Vorschaumodus · Nur simulierte Oberfläche, keine Abbuchung"
        )
    }

    static func servicePreviewSubtitle(_ language: LioLanguage) -> String {
        language.pick(
            en: "API integration in progress · Interactive UI preview only",
            zh: "API 接入中 · 界面预览，不发起真实订单或扣款",
            fr: "Intégration API en cours · Aperçu interactif uniquement",
            ja: "API 連携準備中・インタラクティブ画面プレビューのみ",
            ru: "Идёт интеграция API · Только интерактивный предпросмотр",
            es: "Integración de API en curso · Solo vista previa interactiva",
            ko: "API 연동 진행 중 · 인터랙티브 UI 미리보기 전용",
            de: "API-Anbindung in Arbeit · Nur interaktive Vorschau"
        )
    }

    static func demoPlanBadge(_ language: LioLanguage) -> String {
        language.pick(
            en: "Preview plan",
            zh: "演示套餐",
            fr: "Forfait aperçu",
            ja: "デモプラン",
            ru: "Демо-тариф",
            es: "Plan de muestra",
            ko: "미리보기 요금제",
            de: "Vorschautarif"
        )
    }

    static func servicesSectionTitle(_ language: LioLanguage) -> String {
        language.pick(
            en: "China travel services (Preview)",
            zh: "旅华增值服务（预览）",
            fr: "Services voyage en Chine (Aperçu)",
            ja: "中国旅行サービス（プレビュー）",
            ru: "Туристические сервисы Китая (Предпросмотр)",
            es: "Servicios de viaje en China (Vista previa)",
            ko: "중국 여행 서비스 (미리보기)",
            de: "Reiseservices für China (Vorschau)"
        )
    }

    static func servicesSectionNote(_ language: LioLanguage) -> String {
        language.pick(
            en: "Planned services with interactive previews. API integration is in progress and no real orders are placed.",
            zh: "已规划的商业化服务交互占位预览。API 接入中，不产生真实下单或扣款。",
            fr: "Services prévus avec aperçus interactifs. L'intégration API est en cours et aucune commande réelle n'est passée.",
            ja: "提供予定サービスのインタラクティブプレビューです。API連携準備中のため実際の注文は発生しません。",
            ru: "Запланированные сервисы с интерактивным предпросмотром. Интеграция API в процессе, реальные заказы не оформляются.",
            es: "Servicios planificados con vistas previas interactivas. La integración API está en curso y no se realizan pedidos reales.",
            ko: "예정된 서비스의 인터랙티브 미리보기입니다. API 연동 중이며 실제 주문은 진행되지 않습니다.",
            de: "Geplante Services mit interaktiver Vorschau. Die API-Anbindung läuft noch und es werden keine echten Bestellungen ausgelöst."
        )
    }

    static func simulatedNotice(_ language: LioLanguage) -> String {
        language.pick(
            en: "Simulated confirmation only — no real booking or payment was made.",
            zh: "仅为本地模拟确认，未发起真实预订或扣款。",
            fr: "Confirmation simulée uniquement — aucune réservation ni paiement réel effectué.",
            ja: "シミュレーション確認のみです。実際の予約・決済は行われていません。",
            ru: "Только тестовое подтверждение — реальное бронирование и оплата не выполнялись.",
            es: "Solo confirmación simulada: no se realizó ninguna reserva ni pago real.",
            ko: "시뮬레이션 확인 화면이며 실제 예약이나 결제는 이루어지지 않았습니다.",
            de: "Nur simulierte Bestätigung – es erfolgte keine echte Buchung oder Zahlung."
        )
    }
}

#if os(iOS)
/// Clear bilingual banner displayed at the top of every preview surface.
struct LioCommercePreviewBanner: View {
    let language: LioLanguage
    var subtitle: String? = nil

    var body: some View {
        HStack(alignment: .top, spacing: LioTheme.Spacing.xs) {
            Image(systemName: "eye.circle.fill")
                .font(.subheadline.weight(.semibold))
                .foregroundStyle(LioTheme.gold)
                .accessibilityHidden(true)
            VStack(alignment: .leading, spacing: 2) {
                Text(verbatim: LioCommercePreviewCopy.bannerTitle(language))
                    .font(.caption.weight(.semibold))
                    .foregroundStyle(LioTheme.ink)
                    .fixedSize(horizontal: false, vertical: true)
                if let subtitle, !subtitle.isEmpty {
                    Text(verbatim: subtitle)
                        .font(.caption2)
                        .foregroundStyle(LioTheme.inkSecondary)
                        .fixedSize(horizontal: false, vertical: true)
                }
            }
        }
        .padding(.horizontal, LioTheme.Spacing.sm)
        .padding(.vertical, LioTheme.Spacing.xs)
        .frame(maxWidth: .infinity, alignment: .leading)
        .background(LioTheme.surfaceSunken, in: RoundedRectangle(cornerRadius: LioTheme.Radius.card, style: .continuous))
        .overlay {
            RoundedRectangle(cornerRadius: LioTheme.Radius.card, style: .continuous)
                .stroke(LioTheme.gold.opacity(0.45), lineWidth: LioTheme.outlineWidth)
                .allowsHitTesting(false)
                .accessibilityHidden(true)
        }
        .accessibilityElement(children: .combine)
        .accessibilityIdentifier("lio.commerce.preview-banner")
    }
}
#endif

// MARK: - Planned Toolkit Service Kinds (5 Interactive Previews)

enum LioPreviewServiceKind: String, CaseIterable, Identifiable, Sendable {
    case airportTransfer
    case luggageExpress
    case travelInsurance
    case pharmacyCard
    case diningDeposit

    var id: String { rawValue }

    var symbol: String {
        switch self {
        case .airportTransfer: "car.side.fill"
        case .luggageExpress: "suitcase.rolling.fill"
        case .travelInsurance: "shield.checkerboard"
        case .pharmacyCard: "cross.case.fill"
        case .diningDeposit: "fork.knife.circle.fill"
        }
    }

    var accessibilityID: String {
        switch self {
        case .airportTransfer: "lio.tools.preview.transfer"
        case .luggageExpress: "lio.tools.preview.luggage"
        case .travelInsurance: "lio.tools.preview.insurance"
        case .pharmacyCard: "lio.tools.preview.pharmacy"
        case .diningDeposit: "lio.tools.preview.dining"
        }
    }

    func title(_ language: LioLanguage) -> String {
        switch self {
        case .airportTransfer:
            language.pick(en: "Airport transfer", zh: "机场接送机", fr: "Transfert aéroport", ja: "空港送迎", ru: "Трансфер из аэропорта", es: "Traslado al aeropuerto", ko: "공항 픽업·샌딩", de: "Flughafentransfer")
        case .luggageExpress:
            language.pick(en: "Luggage express", zh: "顺丰行李寄送", fr: "Transport de bagages", ja: "手荷物配送", ru: "Экспресс-доставка багажа", es: "Envío de equipaje", ko: "수하물 특송", de: "Gepäck-Express")
        case .travelInsurance:
            language.pick(en: "Travel insurance", zh: "旅行保障险", fr: "Assurance voyage", ja: "旅行保険", ru: "Туристическая страховка", es: "Seguro de viaje", ko: "여행자 보험", de: "Reiseversicherung")
        case .pharmacyCard:
            language.pick(en: "Bilingual pharmacy card", zh: "双语用药安全卡", fr: "Carte pharmacie bilingue", ja: "二言語・薬局相談カード", ru: "Двуязычная карточка для аптеки", es: "Tarjeta bilingüe de farmacia", ko: "이중언어 약국 소통 카드", de: "Zweisprachige Apothekenkarte")
        case .diningDeposit:
            language.pick(en: "Dining & experience deposit", zh: "门店预约定金", fr: "Acompte restaurant & expérience", ja: "飲食・体験デポジット予約", ru: "Депозит на рестораны и впечатления", es: "Depósito en restaurantes y actividades", ko: "식당·체험 예약금", de: "Anzahlung für Restaurants & Erlebnisse")
        }
    }

    func subtitle(_ language: LioLanguage) -> String {
        switch self {
        case .airportTransfer:
            language.pick(en: "Pickup sign & cars (Preview)", zh: "车型对比与举牌卡预览", fr: "Pancarte et véhicules (Aperçu)", ja: "車種比較とお迎えボード", ru: "Табличка и авто (Предпросмотр)", es: "Cartel y vehículos (Vista previa)", ko: "차량 비교 및 픽업 피켓", de: "Abholschild & Fahrzeuge (Vorschau)")
        case .luggageExpress:
            language.pick(en: "Bag estimate & handoff", zh: "寄送估算与交接卡预览", fr: "Estimation bagages et remise", ja: "料金目安とフロント引継カード", ru: "Расчёт и карточка передачи", es: "Estimación y entrega en hotel", ko: "요금 예상 및 전달 카드", de: "Preisübersicht & Übergabekarte")
        case .travelInsurance:
            language.pick(en: "Plan tiers & coverage", zh: "保障档位与英文说明", fr: "Formules et garanties", ja: "プラン比較と補償内容", ru: "Тарифы и покрытие", es: "Planes y coberturas", ko: "플랜 및 보장 내역", de: "Tarife & Deckung")
        case .pharmacyCard:
            language.pick(en: "Symptom & allergy card", zh: "症状过敏双语出示卡", fr: "Carte symptômes et allergies", ja: "症状・アレルギー提示カード", ru: "Карточка симптомов и аллергий", es: "Tarjeta de síntomas y alergias", ko: "증상·알레르기 제시 카드", de: "Symptom- & Allergiekarte")
        case .diningDeposit:
            language.pick(en: "Slots & demo code", zh: "时段选择与核销券预览", fr: "Créneaux et code démo", ja: "時間帯選択とデモコード", ru: "Слоты и демо-код", es: "Horarios y código de muestra", ko: "시간대 선택 및 데모 코드", de: "Zeitfenster & Demo-Code")
        }
    }
}

// MARK: - Transfer Preview Models

enum LioPreviewAirport: String, CaseIterable, Identifiable, Sendable {
    case pvg = "PVG"
    case pek = "PEK"
    case pkx = "PKX"
    case can = "CAN"
    case szx = "SZX"

    var id: String { rawValue }

    var cityZH: String {
        switch self {
        case .pvg: "上海浦东国际机场"
        case .pek: "北京首都国际机场"
        case .pkx: "北京大兴国际机场"
        case .can: "广州白云国际机场"
        case .szx: "深圳宝安国际机场"
        }
    }

    func label(_ language: LioLanguage) -> String {
        switch self {
        case .pvg: language.pick(en: "PVG · Shanghai Pudong", zh: "PVG · 上海浦东", fr: "PVG · Shanghai Pudong", ja: "PVG · 上海浦東", ru: "PVG · Шанхай Пудун", es: "PVG · Shanghái Pudong", ko: "PVG · 상하이 푸둥", de: "PVG · Shanghai Pudong")
        case .pek: language.pick(en: "PEK · Beijing Capital", zh: "PEK · 北京首都", fr: "PEK · Pékin Capitale", ja: "PEK · 北京首都", ru: "PEK · Пекин Шоуду", es: "PEK · Pekín Capital", ko: "PEK · 베이징 서우두", de: "PEK · Peking Capital")
        case .pkx: language.pick(en: "PKX · Beijing Daxing", zh: "PKX · 北京大兴", fr: "PKX · Pékin Daxing", ja: "PKX · 北京大興", ru: "PKX · Пекин Дасин", es: "PKX · Pekín Daxing", ko: "PKX · 베이징 다싱", de: "PKX · Peking Daxing")
        case .can: language.pick(en: "CAN · Guangzhou Baiyun", zh: "CAN · 广州白云", fr: "CAN · Guangzhou Baiyun", ja: "CAN · 広州白雲", ru: "CAN · Гуанчжоу Байюнь", es: "CAN · Cantón Baiyun", ko: "CAN · 광저우 바이윈", de: "CAN · Guangzhou Baiyun")
        case .szx: language.pick(en: "SZX · Shenzhen Bao'an", zh: "SZX · 深圳宝安", fr: "SZX · Shenzhen Bao'an", ja: "SZX · 深セン宝安", ru: "SZX · Шэньчжэнь Баоань", es: "SZX · Shenzhen Bao'an", ko: "SZX · 선전 바오안", de: "SZX · Shenzhen Bao'an")
        }
    }
}

struct LioPreviewTransferVehicle: Identifiable, Equatable, Sendable {
    let id: String
    let nameEN: String
    let nameZH: String
    let seats: Int
    let bags: Int
    let sampleFareUSD: Int
    let noteEN: String
    let noteZH: String

    func name(_ language: LioLanguage) -> String {
        switch id {
        case "sedan":
            language.pick(en: nameEN, zh: nameZH, fr: "Berline confort", ja: "コンフォートセダン", ru: "Комфорт-седан", es: "Sedán confort", ko: "컴포트 세단", de: "Komfort-Limousine")
        case "mpv":
            language.pick(en: nameEN, zh: nameZH, fr: "Monospace affaires", ja: "ビジネス MPV（7人乗り）", ru: "Бизнес-минивэн", es: "Monovolumen ejecutivo", ko: "비즈니스 7인승 MPV", de: "Business-MPV")
        case "van":
            language.pick(en: nameEN, zh: nameZH, fr: "Grand van", ja: "大型バン", ru: "Большой микроавтобус", es: "Furgoneta grande", ko: "대형 밴", de: "Großer Van")
        default:
            language.pick(en: nameEN, zh: nameZH, fr: nameEN, ja: nameEN, ru: nameEN, es: nameEN, ko: nameEN, de: nameEN)
        }
    }

    func note(_ language: LioLanguage) -> String {
        switch id {
        case "sedan":
            language.pick(en: noteEN, zh: noteZH, fr: "Idéal pour 1 à 2 voyageurs avec bagages cabine.", ja: "機内持ち込み荷物のある1〜2名様に最適。", ru: "Оптимально для 1–2 путешественников с ручной кладью.", es: "Ideal para 1–2 viajeros con equipaje de mano.", ko: "기내 수하물을 가진 1~2인 여행객에게 적합합니다.", de: "Ideal für 1–2 Reisende mit Handgepäck.")
        case "mpv":
            language.pick(en: noteEN, zh: noteZH, fr: "Habitacle spacieux pour familles ou valises en soute.", ja: "ご家族や大型スーツケース複数個にゆとりのある車内。", ru: "Просторный салон для семьи или нескольких чемоданов.", es: "Cabina amplia para familias o maletas facturadas.", ko: "가족 여행이나 대형 수하물이 여러 개인 경우에 넉넉합니다.", de: "Geräumig für Familien oder mehrere große Koffer.")
        case "van":
            language.pick(en: noteEN, zh: noteZH, fr: "Volume supplémentaire pour groupes et bagages encombrants.", ja: "小グループやかさばる荷物に余裕の室内空間。", ru: "Дополнительное место для групп и крупного багажа.", es: "Espacio extra para grupos y equipaje voluminoso.", ko: "소규모 그룹과 부피가 큰 짐에 여유로운 공간입니다.", de: "Extra Platz für Gruppen und sperriges Gepäck.")
        default:
            language.pick(en: noteEN, zh: noteZH, fr: noteEN, ja: noteEN, ru: noteEN, es: noteEN, ko: noteEN, de: noteEN)
        }
    }
}

// MARK: - Luggage Express Preview Models

enum LioPreviewLuggageRoute: String, CaseIterable, Identifiable, Sendable {
    case airportToHotel
    case hotelToAirport
    case hotelToStation

    var id: String { rawValue }

    func title(_ language: LioLanguage) -> String {
        switch self {
        case .airportToHotel:
            language.pick(en: "Airport → Hotel", zh: "机场 → 酒店", fr: "Aéroport → Hôtel", ja: "空港 → ホテル", ru: "Аэропорт → Отель", es: "Aeropuerto → Hotel", ko: "공항 → 호텔", de: "Flughafen → Hotel")
        case .hotelToAirport:
            language.pick(en: "Hotel → Airport", zh: "酒店 → 机场", fr: "Hôtel → Aéroport", ja: "ホテル → 空港", ru: "Отель → Аэропорт", es: "Hotel → Aeropuerto", ko: "호텔 → 공항", de: "Hotel → Flughafen")
        case .hotelToStation:
            language.pick(en: "Hotel → High-speed station", zh: "酒店 → 高铁站", fr: "Hôtel → Gare TGV", ja: "ホテル → 高速鉄道駅", ru: "Отель → Вокзал ВСМ", es: "Hotel → Estación de tren", ko: "호텔 → 고속철도역", de: "Hotel → Hochgeschwindigkeitsbahnhof")
        }
    }

    var chineseSummary: String {
        switch self {
        case .airportToHotel: "机场柜台寄送至酒店前台"
        case .hotelToAirport: "酒店前台寄送至机场柜台"
        case .hotelToStation: "酒店前台寄送至高铁站柜台"
        }
    }

    var baseRateUSD: Int {
        switch self {
        case .airportToHotel, .hotelToAirport: 18
        case .hotelToStation: 15
        }
    }
}

enum LioPreviewLuggageSize: String, CaseIterable, Identifiable, Sendable {
    case cabin
    case checked
    case oversized

    var id: String { rawValue }

    func title(_ language: LioLanguage) -> String {
        switch self {
        case .cabin:
            language.pick(en: "Cabin (<=20\")", zh: "登机箱（20寸及以内）", fr: "Cabine (≤ 20\")", ja: "機内持込（20インチ以下）", ru: "Ручная кладь (≤ 20\")", es: "Cabina (≤ 20\")", ko: "기내용 (20인치 이하)", de: "Handgepäck (≤ 20\")")
        case .checked:
            language.pick(en: "Checked (24\"–28\")", zh: "托运箱（24–28寸）", fr: "Soute (24\"–28\")", ja: "預け入れ（24〜28インチ）", ru: "Багаж (24\"–28\")", es: "Facturada (24\"–28\")", ko: "위탁용 (24~28인치)", de: "Aufgabegepäck (24\"–28\")")
        case .oversized:
            language.pick(en: "Oversized (>28\")", zh: "大件行李（28寸以上）", fr: "Hors format (> 28\")", ja: "大型（28インチ超）", ru: "Негабаритный (> 28\")", es: "Sobredimensionada (> 28\")", ko: "대형 수하물 (28인치 초과)", de: "Übergröße (> 28\")")
        }
    }

    var surchargeUSD: Int {
        switch self {
        case .cabin: 0
        case .checked: 6
        case .oversized: 12
        }
    }
}

// MARK: - Insurance Preview Models

struct LioPreviewInsuranceTier: Identifiable, Equatable, Sendable {
    let id: String
    let nameEN: String
    let nameZH: String
    let dailyRateMinorUSD: Int
    let medicalLimitEN: String
    let medicalLimitZH: String
    let evacuationEN: String
    let evacuationZH: String
    let highlightsEN: [String]
    let highlightsZH: [String]

    func name(_ language: LioLanguage) -> String {
        switch id {
        case "essential":
            language.pick(en: nameEN, zh: nameZH, fr: "Essentiel", ja: "ベーシック", ru: "Базовый", es: "Esencial", ko: "기본형", de: "Basis")
        case "plus":
            language.pick(en: nameEN, zh: nameZH, fr: "Plus", ja: "プラス", ru: "Плюс", es: "Plus", ko: "플러스", de: "Plus")
        case "family":
            language.pick(en: nameEN, zh: nameZH, fr: "Famille", ja: "ファミリー", ru: "Семейный", es: "Familiar", ko: "패밀리", de: "Familie")
        default:
            language.pick(en: nameEN, zh: nameZH, fr: nameEN, ja: nameEN, ru: nameEN, es: nameEN, ko: nameEN, de: nameEN)
        }
    }

    func medicalLimit(_ language: LioLanguage) -> String {
        switch id {
        case "essential":
            language.pick(en: medicalLimitEN, zh: medicalLimitZH, fr: "50 000 USD soins d'urgence", ja: "緊急医療 USD 50,000", ru: "USD 50 000 экстренная медицина", es: "USD 50.000 urgencias médicas", ko: "응급 의료 USD 50,000", de: "50.000 USD Notfallmedizin")
        case "plus":
            language.pick(en: medicalLimitEN, zh: medicalLimitZH, fr: "150 000 USD soins d'urgence", ja: "緊急医療 USD 150,000", ru: "USD 150 000 экстренная медицина", es: "USD 150.000 urgencias médicas", ko: "응급 의료 USD 150,000", de: "150.000 USD Notfallmedizin")
        case "family":
            language.pick(en: medicalLimitEN, zh: medicalLimitZH, fr: "100 000 USD par voyageur", ja: "1名あたり USD 100,000", ru: "USD 100 000 на человека", es: "USD 100.000 por viajero", ko: "1인당 USD 100,000", de: "100.000 USD pro Reisendem")
        default:
            language.pick(en: medicalLimitEN, zh: medicalLimitZH, fr: medicalLimitEN, ja: medicalLimitEN, ru: medicalLimitEN, es: medicalLimitEN, ko: medicalLimitEN, de: medicalLimitEN)
        }
    }

    func evacuation(_ language: LioLanguage) -> String {
        switch id {
        case "essential":
            language.pick(en: evacuationEN, zh: evacuationZH, fr: "100 000 USD évacuation", ja: "緊急移送 USD 100,000", ru: "USD 100 000 эвакуация", es: "USD 100.000 evacuación", ko: "긴급 이송 USD 100,000", de: "100.000 USD Rücktransport")
        case "plus":
            language.pick(en: evacuationEN, zh: evacuationZH, fr: "300 000 USD évacuation", ja: "緊急移送 USD 300,000", ru: "USD 300 000 эвакуация", es: "USD 300.000 evacuación", ko: "긴급 이송 USD 300,000", de: "300.000 USD Rücktransport")
        case "family":
            language.pick(en: evacuationEN, zh: evacuationZH, fr: "250 000 USD évacuation", ja: "緊急移送 USD 250,000", ru: "USD 250 000 эвакуация", es: "USD 250.000 evacuación", ko: "긴급 이송 USD 250,000", de: "250.000 USD Rücktransport")
        default:
            language.pick(en: evacuationEN, zh: evacuationZH, fr: evacuationEN, ja: evacuationEN, ru: evacuationEN, es: evacuationEN, ko: evacuationEN, de: evacuationEN)
        }
    }

    func highlights(_ language: LioLanguage) -> [String] {
        switch (id, language) {
        case (_, .english): highlightsEN
        case (_, .chinese): highlightsZH
        case ("essential", .french): ["Prise en charge clinique et hôpital d'urgence", "Indemnité retard de voyage et bagages perdus", "Résumé de police en anglais inclus"]
        case ("essential", .japanese): ["救急外来・入院医療費を補償", "旅行遅延・手荷物紛失補償付き", "英語保険サマリー付き"]
        case ("essential", .russian): ["Экстренная клиника и госпитализация", "Компенсация задержки рейса и потери багажа", "Сводка полиса на английском"]
        case ("essential", .spanish): ["Cobertura de urgencias y hospitalización", "Compensación por retraso y pérdida de equipaje", "Resumen de póliza en inglés incluido"]
        case ("essential", .korean): ["응급 외래 및 입원 의료비 보장", "여행 지연 및 수하물 분실 보상", "영문 약관 요약서 포함"]
        case ("essential", .german): ["Notfallambulanz & Krankenhaus abgedeckt", "Erstattung bei Verspätung & Gepäckverlust", "Englische Policenübersicht inklusive"]
        case ("plus", .french): ["Assistance médicale multilingue 24h/24", "Protection annulation et interruption de voyage", "Guide des hôpitaux à facturation directe"]
        case ("plus", .japanese): ["24時間多言語医療サポート窓口", "旅行キャンセル・中断補償", "キャッシュレス対応病院ガイド"]
        case ("plus", .russian): ["Круглосуточная многоязычная медподдержка", "Защита от отмены и прерывания поездки", "Справочник клиник с прямой оплатой"]
        case ("plus", .spanish): ["Asistencia médica multilingüe 24/7", "Protección por cancelación e interrupción", "Guía de hospitales con facturación directa"]
        case ("plus", .korean): ["24/7 다국어 긴급 의료 지원", "여행 취소 및 중단 손실 보장", "직접 청구 가능 병원 안내"]
        case ("plus", .german): ["Mehrsprachige 24/7-Notfallhilfe", "Schutz bei Reiseabbruch & Stornierung", "Übersicht direkt abrechnender Kliniken"]
        case ("family", .french): ["Assistance pédiatrique et notes en anglais", "Indemnité achats de première nécessité bagages retardés", "Tarif journalier de démonstration flexible"]
        case ("family", .japanese): ["小児科受診サポート・英語メモ付き", "手荷物遅延時の必需品手当", "日数・人数に応じた柔軟な試算"]
        case ("family", .russian): ["Педиатрическая помощь и памятки на английском", "Компенсация при задержке багажа", "Гибкий расчёт по дням и участникам"]
        case ("family", .spanish): ["Asistencia pediátrica y notas en inglés", "Ayuda para artículos esenciales por equipaje retrasado", "Cálculo flexible por días y viajeros"]
        case ("family", .korean): ["소아 진료 지원 및 영문 안내", "수하물 지연 시 생필품 지원", "일수·인원별 유연한 데모 요금"]
        case ("family", .german): ["Kinderärztliche Hilfe & englische Hinweise", "Zuschuss bei verspätetem Gepäck", "Flexible Tagesberechnung pro Person"]
        default: highlightsEN
        }
    }

    func estimatedTotalMinorUSD(days: Int, travelers: Int) -> Int {
        dailyRateMinorUSD * max(1, days) * max(1, travelers)
    }

    func formattedTotalUSD(days: Int, travelers: Int) -> String {
        LioWalletReceiptRecord.formatMoney(minor: estimatedTotalMinorUSD(days: days, travelers: travelers), currency: "USD")
    }
}

// MARK: - Pharmacy Card Preview Models

enum LioPreviewPharmacySymptom: String, CaseIterable, Identifiable, Sendable {
    case cold
    case stomach
    case allergy
    case fever
    case motionSickness
    case pain

    var id: String { rawValue }

    var labelZH: String {
        switch self {
        case .cold: "感冒 / 鼻塞 / 咳嗽"
        case .stomach: "肠胃不适 / 腹泻"
        case .allergy: "皮肤或呼吸道过敏"
        case .fever: "发烧"
        case .motionSickness: "晕车 / 晕机"
        case .pain: "头痛 / 肌肉酸痛"
        }
    }

    func title(_ language: LioLanguage) -> String {
        switch self {
        case .cold:
            language.pick(en: "Cold / congestion", zh: "感冒 / 鼻塞 / 咳嗽", fr: "Rhume / congestion", ja: "風邪・鼻づまり・咳", ru: "Простуда / заложенность", es: "Resfriado / congestión", ko: "감기 / 코막힘 / 기침", de: "Erkältung / verstopfte Nase")
        case .stomach:
            language.pick(en: "Stomach / diarrhea", zh: "肠胃不适 / 腹泻", fr: "Estomac / diarrhée", ja: "胃腸の不調・下痢", ru: "Желудок / диарея", es: "Estómago / diarrea", ko: "배탈 / 설사", de: "Magen / Durchfall")
        case .allergy:
            language.pick(en: "Allergy", zh: "皮肤或呼吸道过敏", fr: "Allergie", ja: "皮膚・呼吸器アレルギー", ru: "Аллергия", es: "Alergia", ko: "알레르기", de: "Allergie")
        case .fever:
            language.pick(en: "Fever", zh: "发烧", fr: "Fièvre", ja: "発熱", ru: "Температура", es: "Fiebre", ko: "발열", de: "Fieber")
        case .motionSickness:
            language.pick(en: "Motion sickness", zh: "晕车 / 晕机", fr: "Mal des transports", ja: "乗り物酔い", ru: "Укачивание", es: "Mareo en viaje", ko: "멀미", de: "Reiseübelkeit")
        case .pain:
            language.pick(en: "Headache / pain", zh: "头痛 / 肌肉酸痛", fr: "Maux de tête / douleurs", ja: "頭痛・筋肉痛", ru: "Головная или мышечная боль", es: "Dolor de cabeza / muscular", ko: "두통 / 근육통", de: "Kopf- / Muskelschmerzen")
        }
    }
}

enum LioPreviewPharmacyAllergy: String, CaseIterable, Identifiable, Sendable {
    case penicillin
    case sulfa
    case aspirin
    case nsaids

    var id: String { rawValue }

    var labelZH: String {
        switch self {
        case .penicillin: "青霉素类"
        case .sulfa: "磺胺类"
        case .aspirin: "阿司匹林"
        case .nsaids: "布洛芬等非甾体抗炎药"
        }
    }

    func title(_ language: LioLanguage) -> String {
        switch self {
        case .penicillin:
            language.pick(en: "Penicillin", zh: "青霉素类", fr: "Pénicilline", ja: "ペニシリン系", ru: "Пенициллин", es: "Penicilina", ko: "페니실린 계열", de: "Penicillin")
        case .sulfa:
            language.pick(en: "Sulfa antibiotics", zh: "磺胺类", fr: "Sulfamides", ja: "サルファ剤", ru: "Сульфаниламиды", es: "Sulfamidas", ko: "설파제", de: "Sulfonamide")
        case .aspirin:
            language.pick(en: "Aspirin", zh: "阿司匹林", fr: "Aspirine", ja: "アスピリン", ru: "Аспирин", es: "Aspirina", ko: "아스피린", de: "Aspirin")
        case .nsaids:
            language.pick(en: "Ibuprofen / NSAIDs", zh: "布洛芬等非甾体抗炎药", fr: "Ibuprofène / AINS", ja: "イブプロフェン等 NSAIDs", ru: "Ибупрофен / НПВП", es: "Ibuprofeno / AINE", ko: "이부프로펜 등 소염진통제", de: "Ibuprofen / NSAR")
        }
    }
}

// MARK: - Dining & Experience Deposit Preview Models

struct LioPreviewDiningVenue: Identifiable, Equatable, Sendable {
    let id: String
    let nameEN: String
    let nameZH: String
    let cityEN: String
    let cityZH: String
    let categoryEN: String
    let categoryZH: String
    let depositPerGuestMinorUSD: Int
    let timeSlots: [String]
    let sampleVoucherCode: String

    func name(_ language: LioLanguage) -> String {
        switch id {
        case "SAMPLE-VENUE-TEA":
            language.pick(en: nameEN, zh: nameZH, fr: "Maison de thé traditionnelle (Exemple)", ja: "老舗茶館（サンプル）", ru: "Традиционная чайная (Пример)", es: "Casa de té tradicional (Muestra)", ko: "전통 찻집 (샘플)", de: "Traditionelles Teehaus (Beispiel)")
        case "SAMPLE-VENUE-DUCK":
            language.pick(en: nameEN, zh: nameZH, fr: "Canard laqué en cour (Exemple)", ja: "四合院の北京ダック店（サンプル）", ru: "Утка по-пекински во дворике (Пример)", es: "Pato laqueado en patio (Muestra)", ko: "사합원 베이징덕 (샘플)", de: "Hofhaus Pekingente (Beispiel)")
        case "SAMPLE-VENUE-CRAFT":
            language.pick(en: nameEN, zh: nameZH, fr: "Atelier soie & artisanat (Exemple)", ja: "絹・伝統工芸工房（サンプル）", ru: "Мастерская шёлка и ремёсел (Пример)", es: "Taller de seda y artesanía (Muestra)", ko: "실크·전통 공예 공방 (샘플)", de: "Seiden- & Kunsthandwerk-Workshop (Beispiel)")
        default:
            language.pick(en: nameEN, zh: nameZH, fr: nameEN, ja: nameEN, ru: nameEN, es: nameEN, ko: nameEN, de: nameEN)
        }
    }

    func city(_ language: LioLanguage) -> String {
        switch id {
        case "SAMPLE-VENUE-TEA":
            language.pick(en: cityEN, zh: cityZH, fr: "Shanghai", ja: "上海", ru: "Шанхай", es: "Shanghái", ko: "상하이", de: "Shanghai")
        case "SAMPLE-VENUE-DUCK":
            language.pick(en: cityEN, zh: cityZH, fr: "Pékin", ja: "北京", ru: "Пекин", es: "Pekín", ko: "베이징", de: "Peking")
        case "SAMPLE-VENUE-CRAFT":
            language.pick(en: cityEN, zh: cityZH, fr: "Hangzhou", ja: "杭州", ru: "Ханчжоу", es: "Hangzhou", ko: "항저우", de: "Hangzhou")
        default:
            language.pick(en: cityEN, zh: cityZH, fr: cityEN, ja: cityEN, ru: cityEN, es: cityEN, ko: cityEN, de: cityEN)
        }
    }

    func category(_ language: LioLanguage) -> String {
        switch id {
        case "SAMPLE-VENUE-TEA":
            language.pick(en: categoryEN, zh: categoryZH, fr: "Cérémonie du thé", ja: "茶芸体験", ru: "Чайная церемония", es: "Ceremonia del té", ko: "다도 체험", de: "Teezeremonie")
        case "SAMPLE-VENUE-DUCK":
            language.pick(en: categoryEN, zh: categoryZH, fr: "Gastronomie locale", ja: "名物料理", ru: "Фирменная кухня", es: "Gastronomía destacada", ko: "대표 미식", de: "Spezialitätenküche")
        case "SAMPLE-VENUE-CRAFT":
            language.pick(en: categoryEN, zh: categoryZH, fr: "Atelier local", ja: "文化ワークショップ", ru: "Ремесленный мастер-класс", es: "Taller cultural", ko: "로컬 공방 체험", de: "Kultur-Workshop")
        default:
            language.pick(en: categoryEN, zh: categoryZH, fr: categoryEN, ja: categoryEN, ru: categoryEN, es: categoryEN, ko: categoryEN, de: categoryEN)
        }
    }

    func formattedDeposit(guests: Int) -> String {
        LioWalletReceiptRecord.formatMoney(minor: depositPerGuestMinorUSD * max(1, guests), currency: "USD")
    }
}

// MARK: - Synthetic Zero-PII Preview Data Factory

enum LioCommercePreviewData {
    static let demoLPA = "LPA:1$demo.example.invalid$PREVIEW-CODE-0001"
    static let demoSampleOrderPrefix = "SAMPLE-"

    /// Synthetic eSIM plans spanning all 4 coverage zones. Never used when Preview Mode is off.
    static func demoESIMPlans(now: Date = .now) -> [LioESIMPlan] {
        let expires = now.addingTimeInterval(86_400 * 30)
        return [
            LioESIMPlan(
                id: "SAMPLE-ESIM-CN-3D",
                supplierName: "Demo Carrier (Preview)",
                coverage: .mainland,
                days: 3,
                gigabytes: 1,
                priceMinorUSD: 490,
                egressRegion: "HK",
                quotedAt: now,
                validUntil: expires,
                hotspotSupported: true,
                realNameRequired: false
            ),
            LioESIMPlan(
                id: "SAMPLE-ESIM-CN-7D",
                supplierName: "Demo Carrier (Preview)",
                coverage: .mainland,
                days: 7,
                gigabytes: 5,
                priceMinorUSD: 1190,
                egressRegion: "HK",
                quotedAt: now,
                validUntil: expires,
                hotspotSupported: true,
                realNameRequired: false
            ),
            LioESIMPlan(
                id: "SAMPLE-ESIM-CN-15D",
                supplierName: "Demo Carrier (Preview)",
                coverage: .mainland,
                days: 15,
                gigabytes: 10,
                priceMinorUSD: 1990,
                egressRegion: "HK",
                quotedAt: now,
                validUntil: expires,
                hotspotSupported: true,
                realNameRequired: false
            ),
            LioESIMPlan(
                id: "SAMPLE-ESIM-CN-30D",
                supplierName: "Demo Carrier (Preview)",
                coverage: .mainland,
                days: 30,
                gigabytes: 20,
                priceMinorUSD: 3290,
                egressRegion: "HK",
                quotedAt: now,
                validUntil: expires,
                hotspotSupported: true,
                realNameRequired: false
            ),
            LioESIMPlan(
                id: "SAMPLE-ESIM-HK-3D",
                supplierName: "Demo Carrier (Preview)",
                coverage: .hongKong,
                days: 3,
                gigabytes: 3,
                priceMinorUSD: 590,
                egressRegion: "HK",
                quotedAt: now,
                validUntil: expires,
                hotspotSupported: true,
                realNameRequired: false
            ),
            LioESIMPlan(
                id: "SAMPLE-ESIM-HK-7D",
                supplierName: "Demo Carrier (Preview)",
                coverage: .hongKong,
                days: 7,
                gigabytes: 10,
                priceMinorUSD: 1090,
                egressRegion: "HK",
                quotedAt: now,
                validUntil: expires,
                hotspotSupported: true,
                realNameRequired: false
            ),
            LioESIMPlan(
                id: "SAMPLE-ESIM-MO-3D",
                supplierName: "Demo Carrier (Preview)",
                coverage: .macao,
                days: 3,
                gigabytes: 3,
                priceMinorUSD: 650,
                egressRegion: "MO",
                quotedAt: now,
                validUntil: expires,
                hotspotSupported: true,
                realNameRequired: false
            ),
            LioESIMPlan(
                id: "SAMPLE-ESIM-MO-7D",
                supplierName: "Demo Carrier (Preview)",
                coverage: .macao,
                days: 7,
                gigabytes: 5,
                priceMinorUSD: 990,
                egressRegion: "MO",
                quotedAt: now,
                validUntil: expires,
                hotspotSupported: true,
                realNameRequired: false
            ),
            LioESIMPlan(
                id: "SAMPLE-ESIM-REG-7D",
                supplierName: "Demo Carrier (Preview)",
                coverage: .regional,
                days: 7,
                gigabytes: 5,
                priceMinorUSD: 1490,
                egressRegion: "HK",
                quotedAt: now,
                validUntil: expires,
                hotspotSupported: true,
                realNameRequired: false
            ),
            LioESIMPlan(
                id: "SAMPLE-ESIM-REG-15D",
                supplierName: "Demo Carrier (Preview)",
                coverage: .regional,
                days: 15,
                gigabytes: 15,
                priceMinorUSD: 2590,
                egressRegion: "HK",
                quotedAt: now,
                validUntil: expires,
                hotspotSupported: true,
                realNameRequired: false
            ),
        ]
    }

    static var demoHotelOffer: LioHotelOffer {
        LioHotelOffer(
            id: "SAMPLE-HOTEL-0001",
            nameZH: "示例和平饭店（演示）",
            nameEN: "Sample Heritage Hotel (Preview)",
            addressZH: "上海市黄浦区示例路10号",
            addressEN: "10 Sample Road, Huangpu, Shanghai",
            coordinate: .init(latitude: 31.2400, longitude: 121.4900, referenceSystem: .gcj02),
            rating: "4.8",
            price: .init(min: 680, max: 980, kind: .reference),
            metro: .init(nameZH: "示例地铁站", nameEN: "Sample Metro Station", meters: 320),
            foreignGuests: .accepted,
            booking: URL(string: "https://hotel.example.invalid/v1/tools/hotel/out/sample_preview_0001")!,
            verifiedSource: "Sample Desk Policy",
            verifiedDate: "2026-12-20"
        )
    }

    static func demoHotelL2Quote(for offer: LioHotelOffer, now: Date = .now) -> LioHotelL2Quote {
        LioHotelL2Quote(
            quoteID: "SAMPLE-QUOTE-0001",
            offerID: offer.id,
            hotelNameZH: offer.nameZH,
            hotelNameEN: offer.nameEN,
            roomSummary: "Deluxe King · Preview rate (non-billable)",
            checkIn: "2026-12-28",
            checkOut: "2026-12-30",
            nights: 2,
            guests: 2,
            currency: "USD",
            baseAmountMinor: 19600,
            taxesAndFeesMinor: 2940,
            extraAtPropertyMinor: 1500,
            extraAtPropertyNote: "Sample optional breakfast paid at front desk (demo only).",
            merchantOfRecord: "Sample Hotel Supplier (Preview)",
            sellerName: "Demo Travel Partner (Preview)",
            cancellationSummary: "Sample terms: free cancellation up to 48h before check-in. Preview only — no real booking.",
            quotedAt: now,
            expiresAt: now.addingTimeInterval(900),
            lateArrivalRisk: true,
            lateArrivalNoteRequired: false
        )
    }

    /// Complete 6-category synthetic wallet snapshot. Strictly zero PII and never persisted to disk.
    static func demoWalletSnapshot(now: Date = .now) -> LioTravelWalletSnapshot {
        let esim = LioWalletESIMVoucher(
            orderID: "SAMPLE-ESIM-0001",
            status: .confirmed,
            supplierName: "Demo Carrier (Preview)",
            coverageLabel: "Mainland China · 7 days · 5 GB (Preview)",
            lpaPayload: demoLPA,
            remainingDataMB: 3584,
            totalDataMB: 5120,
            expiresAt: now.addingTimeInterval(86_400 * 6),
            renewalAvailable: true
        )

        let hotel = LioWalletHotelConfirmation(
            orderID: "SAMPLE-HOTEL-0001",
            confirmationCode: "SAMPLE-HTL-01",
            status: .confirmed,
            hotelNameZH: "示例和平饭店（演示）",
            hotelNameEN: "Sample Heritage Hotel (Preview)",
            addressZH: "上海市黄浦区示例路10号",
            addressEN: "10 Sample Road, Huangpu, Shanghai",
            checkInDate: "2026-12-28",
            checkOutDate: "2026-12-30",
            merchantOfRecord: "Sample Hotel Supplier (Preview)",
            sellerName: "Demo Travel Partner (Preview)",
            foreignGuests: .verified(source: "Sample Desk Policy", date: "2026-12-20")
        )

        let pickup = LioWalletPickupCard(
            orderID: "SAMPLE-PICKUP-0001",
            status: .confirmed,
            signNameZH: "示例旅客（SAMPLE）",
            signNameEN: "SAMPLE TRAVELER",
            flightNumber: "SM0001",
            arrivalDate: "2026-12-28",
            arrivalLocalTime: "23:40",
            crossesMidnight: true,
            freeWaitMinutes: 90,
            nonCNContactMethod: "In-app demo chat",
            nonCNContactDetail: "Preview only · no driver assigned",
            support24x7EN: "SAMPLE-HELP-0001"
        )

        let waybill = LioWalletLuggageWaybill(
            orderID: "SAMPLE-BAG-0001",
            status: .confirmed,
            waybillNumber: "SAMPLE-SF-0001",
            carrierName: "SF Luggage Preview",
            originLabel: "Shanghai Pudong T2 Counter (Sample)",
            destinationLabel: "Sample Hotel Concierge Desk",
            pickupWindowLabel: "10:00-12:00",
            promisedDeliveryLabel: "2026-12-28 18:00",
            promisedDeliveryAt: now.addingTimeInterval(3600 * 6),
            hotelCheckoutAt: now.addingTimeInterval(3600 * 30),
            handoverNote: "Hand over at hotel concierge desk (preview only)."
        )

        let voucher = LioWalletMerchantVoucher(
            orderID: "SAMPLE-VOUCHER-0001",
            status: .confirmed,
            merchantNameZH: "示例老字号茶室（演示）",
            merchantNameEN: "Sample Heritage Teahouse (Preview)",
            sixDigitCode: "000107",
            paymentMode: .depositPaid,
            hasRedemptionRefundConflict: false,
            redemptionNote: "Demo voucher code only — not redeemable at any venue."
        )!

        let billingDoc = LioWalletReceiptRecord(
            orderID: "SAMPLE-DOC-0001",
            supplierOrderID: "SAMPLE-SUP-0001",
            clientRequestID: "SAMPLE-REQ-0001",
            categoryLabel: "Hotel (Preview)",
            title: "Sample Heritage Hotel (Preview)",
            status: .confirmed,
            grossAmountMinor: 22540,
            currency: "USD",
            merchantOfRecord: "Sample Hotel Supplier (Preview)",
            sellerName: "Demo Travel Partner (Preview)",
            legalEntity: "Sample Entity (HK)",
            issuedAt: now,
            refundedAmountMinor: 0,
            refundStatusNote: "Sample English billing record for preview only."
        )

        return LioTravelWalletSnapshot(
            esims: [esim],
            hotels: [hotel],
            pickups: [pickup],
            waybills: [waybill],
            merchantVouchers: [voucher],
            receipts: [billingDoc]
        )
    }

    static let transferVehicles: [LioPreviewTransferVehicle] = [
        LioPreviewTransferVehicle(
            id: "sedan",
            nameEN: "Comfort Sedan",
            nameZH: "舒适轿车",
            seats: 3,
            bags: 2,
            sampleFareUSD: 42,
            noteEN: "Best for 1–2 travelers with carry-ons.",
            noteZH: "适合 1–2 位旅客及少量随身行李。"
        ),
        LioPreviewTransferVehicle(
            id: "mpv",
            nameEN: "Business MPV",
            nameZH: "商务七座 MPV",
            seats: 6,
            bags: 4,
            sampleFareUSD: 68,
            noteEN: "Spacious cabin for families or checked luggage.",
            noteZH: "适合家庭出行或携带多件大件行李。"
        ),
        LioPreviewTransferVehicle(
            id: "van",
            nameEN: "Large Van",
            nameZH: "宽敞面包车",
            seats: 8,
            bags: 6,
            sampleFareUSD: 92,
            noteEN: "Extra headroom for groups and bulky gear.",
            noteZH: "适合小团队与大件随行物品。"
        ),
    ]

    static let insuranceTiers: [LioPreviewInsuranceTier] = [
        LioPreviewInsuranceTier(
            id: "essential",
            nameEN: "Essential",
            nameZH: "基础版",
            dailyRateMinorUSD: 390,
            medicalLimitEN: "USD 50,000 emergency medical",
            medicalLimitZH: "USD 50,000 紧急医疗",
            evacuationEN: "USD 100,000 evacuation",
            evacuationZH: "USD 100,000 紧急转运",
            highlightsEN: [
                "Emergency clinic & hospital coverage",
                "Trip delay & lost baggage allowance",
                "English policy summary included",
            ],
            highlightsZH: [
                "涵盖急诊与住院医疗费用",
                "包含行程延误与行李遗失保障",
                "附带英文保单摘要说明",
            ]
        ),
        LioPreviewInsuranceTier(
            id: "plus",
            nameEN: "Plus",
            nameZH: "尊享版",
            dailyRateMinorUSD: 690,
            medicalLimitEN: "USD 150,000 emergency medical",
            medicalLimitZH: "USD 150,000 紧急医疗",
            evacuationEN: "USD 300,000 evacuation",
            evacuationZH: "USD 300,000 紧急转运",
            highlightsEN: [
                "24/7 multilingual medical assistance line",
                "Trip cancellation & interruption protection",
                "Direct-bill hospital network guide",
            ],
            highlightsZH: [
                "24/7 多语种紧急救援协助",
                "涵盖行程取消与中断损失",
                "附带直付医院指引与英文保单说明",
            ]
        ),
        LioPreviewInsuranceTier(
            id: "family",
            nameEN: "Family",
            nameZH: "家庭版",
            dailyRateMinorUSD: 520,
            medicalLimitEN: "USD 100,000 per traveler",
            medicalLimitZH: "每人 USD 100,000 紧急医疗",
            evacuationEN: "USD 250,000 evacuation",
            evacuationZH: "USD 250,000 紧急转运",
            highlightsEN: [
                "Pediatric clinic assistance & English notes",
                "Delayed luggage essentials allowance",
                "Flexible per-day sample pricing",
            ],
            highlightsZH: [
                "包含儿童就医协助与英文说明",
                "含行李延误必需品津贴",
                "按天数与人数弹性试算演示价",
            ]
        ),
    ]

    static let diningVenues: [LioPreviewDiningVenue] = [
        LioPreviewDiningVenue(
            id: "SAMPLE-VENUE-TEA",
            nameEN: "Sample Heritage Teahouse",
            nameZH: "示例老字号茶室",
            cityEN: "Shanghai",
            cityZH: "上海",
            categoryEN: "Tea ceremony",
            categoryZH: "茶艺体验",
            depositPerGuestMinorUSD: 1500,
            timeSlots: ["14:00", "15:30", "17:00"],
            sampleVoucherCode: "000107"
        ),
        LioPreviewDiningVenue(
            id: "SAMPLE-VENUE-DUCK",
            nameEN: "Sample Courtyard Roast Duck",
            nameZH: "示例四合院烤鸭店",
            cityEN: "Beijing",
            cityZH: "北京",
            categoryEN: "Signature dining",
            categoryZH: "特色餐饮",
            depositPerGuestMinorUSD: 2000,
            timeSlots: ["12:00", "17:30", "19:30"],
            sampleVoucherCode: "000208"
        ),
        LioPreviewDiningVenue(
            id: "SAMPLE-VENUE-CRAFT",
            nameEN: "Sample Silk & Craft Workshop",
            nameZH: "示例手作体验工坊",
            cityEN: "Hangzhou",
            cityZH: "杭州",
            categoryEN: "Local workshop",
            categoryZH: "文化手作",
            depositPerGuestMinorUSD: 1200,
            timeSlots: ["10:00", "13:30", "16:00"],
            sampleVoucherCode: "000309"
        ),
    ]

    static func luggageEstimateUSD(
        route: LioPreviewLuggageRoute,
        size: LioPreviewLuggageSize,
        bags: Int
    ) -> Int {
        (route.baseRateUSD + size.surchargeUSD) * max(1, bags)
    }

    static func transferPickupCard(
        airport: LioPreviewAirport,
        flightNumber: String,
        travelerName: String,
        vehicle: LioPreviewTransferVehicle
    ) -> LioShowCardContent {
        let cleanFlight = flightNumber.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty
            ? "SM0001"
            : flightNumber.trimmingCharacters(in: .whitespacesAndNewlines).uppercased()
        let cleanName = travelerName.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty
            ? "SAMPLE TRAVELER"
            : travelerName.trimmingCharacters(in: .whitespacesAndNewlines)
        return LioShowCardContent(
            leadZH: "接机举牌 · 航班 \(cleanFlight)",
            mainZH: "示例旅客：\(cleanName)",
            detailsZH: [airport.cityZH, "示例车型：\(vehicle.nameZH)"],
            english: [cleanName, "Flight \(cleanFlight) · \(airport.rawValue) · \(vehicle.nameEN)"],
            noteZH: "预览演示举牌卡，非真实接机订单。",
            noteEN: "Preview pickup sign only — no real driver booking.",
            presentation: .driver
        )
    }

    static func luggageHandoverCard(
        route: LioPreviewLuggageRoute,
        size: LioPreviewLuggageSize,
        bags: Int
    ) -> LioShowCardContent {
        LioShowCardContent(
            leadZH: "行李寄送交接（演示）",
            mainZH: "您好，麻烦协助办理行李寄送",
            detailsZH: ["路线：\(route.chineseSummary)", "数量：\(max(1, bags)) 件 · 请放置于前台礼宾处"],
            english: [
                route.title(.english),
                "\(max(1, bags)) bag(s) · \(size.title(.english)) · concierge desk only",
            ],
            noteZH: "预览演示卡片：不含证件或房间信息。",
            noteEN: "Preview only — no ID details or private info shared.",
            presentation: .frontDesk
        )
    }

    /// Dual-track pharmacy card: strictly pure Chinese on the bright face + mandatory disclaimer.
    static func pharmacyShowCard(
        symptoms: Set<LioPreviewPharmacySymptom>,
        allergies: Set<LioPreviewPharmacyAllergy>,
        language: LioLanguage
    ) -> LioShowCardContent {
        let orderedSymptoms = LioPreviewPharmacySymptom.allCases.filter(symptoms.contains)
        let orderedAllergies = LioPreviewPharmacyAllergy.allCases.filter(allergies.contains)
        let symptomZH = orderedSymptoms.isEmpty
            ? "请帮我看看常见的旅行常备药"
            : "症状：\(orderedSymptoms.map(\.labelZH).joined(separator: "、"))"
        let allergyZH = orderedAllergies.isEmpty
            ? "目前无已知药物过敏"
            : "药物过敏：\(orderedAllergies.map(\.labelZH).joined(separator: "、"))"
        let symptomEN = orderedSymptoms.isEmpty
            ? "Looking for common travel pharmacy options"
            : "Symptoms: \(orderedSymptoms.map { $0.title(.english) }.joined(separator: ", "))"
        let allergyEN = orderedAllergies.isEmpty
            ? "No known drug allergies"
            : "Allergies: \(orderedAllergies.map { $0.title(.english) }.joined(separator: ", "))"
        let symptomLocalized: String = orderedSymptoms.isEmpty
            ? language.pick(
                en: "Looking for common travel pharmacy options",
                zh: "请帮我看看常见的旅行常备药",
                fr: "Je recherche des médicaments courants sans ordonnance pour le voyage",
                ja: "一般的な旅行用常備薬を探しています",
                ru: "Ищу обычные безрецептурные средства для поездки",
                es: "Busco medicamentos habituales sin receta para viaje",
                ko: "일반적인 여행 상비약을 찾고 있습니다",
                de: "Ich suche gängige rezeptfreie Reisemedikamente"
            )
            : language.pick(
                en: "Symptoms: \(orderedSymptoms.map { $0.title(.english) }.joined(separator: ", "))",
                zh: symptomZH,
                fr: "Symptômes : \(orderedSymptoms.map { $0.title(.french) }.joined(separator: ", "))",
                ja: "症状：\(orderedSymptoms.map { $0.title(.japanese) }.joined(separator: "、"))",
                ru: "Симптомы: \(orderedSymptoms.map { $0.title(.russian) }.joined(separator: ", "))",
                es: "Síntomas: \(orderedSymptoms.map { $0.title(.spanish) }.joined(separator: ", "))",
                ko: "증상: \(orderedSymptoms.map { $0.title(.korean) }.joined(separator: ", "))",
                de: "Symptome: \(orderedSymptoms.map { $0.title(.german) }.joined(separator: ", "))"
            )
        let allergyLocalized: String = orderedAllergies.isEmpty
            ? language.pick(
                en: "No known drug allergies",
                zh: "目前无已知药物过敏",
                fr: "Aucune allergie médicamenteuse connue",
                ja: "既知の薬物アレルギーなし",
                ru: "Известных лекарственных аллергий нет",
                es: "Sin alergias medicamentosas conocidas",
                ko: "알려진 약물 알레르기 없음",
                de: "Keine bekannten Arzneimittelallergien"
            )
            : language.pick(
                en: "Allergies: \(orderedAllergies.map { $0.title(.english) }.joined(separator: ", "))",
                zh: allergyZH,
                fr: "Allergies : \(orderedAllergies.map { $0.title(.french) }.joined(separator: ", "))",
                ja: "薬物アレルギー：\(orderedAllergies.map { $0.title(.japanese) }.joined(separator: "、"))",
                ru: "Аллергии: \(orderedAllergies.map { $0.title(.russian) }.joined(separator: ", "))",
                es: "Alergias: \(orderedAllergies.map { $0.title(.spanish) }.joined(separator: ", "))",
                ko: "약물 알레르기: \(orderedAllergies.map { $0.title(.korean) }.joined(separator: ", "))",
                de: "Allergien: \(orderedAllergies.map { $0.title(.german) }.joined(separator: ", "))"
            )
        return LioShowCardContent(
            leadZH: "药房沟通卡",
            mainZH: "您好，我想买非处方药",
            detailsZH: [symptomZH, allergyZH, "请告知用法、用量及注意事项"],
            english: [symptomEN, allergyEN, "Please explain dosage and precautions."],
            noteZH: LioShowCardContent.pharmacyNote(for: .chinese),
            noteEN: LioShowCardContent.pharmacyNote(for: .english),
            presentation: .general,
            gloss: [symptomLocalized, allergyLocalized],
            glossLanguage: language,
            noteLocalized: LioShowCardContent.pharmacyNote(for: language)
        )
    }
}
