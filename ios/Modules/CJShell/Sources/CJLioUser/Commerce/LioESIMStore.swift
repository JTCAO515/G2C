import Foundation
#if os(iOS)
import CoreImage
import CoreImage.CIFilterBuiltins
import UIKit
#endif

/// Feature gate for the native eSIM store (ADR-0018 Wave C2b).
/// Defaults to `false` (fail-closed): displays info guide & compatibility self-check mode only.
enum LioESIMFeature {
    static let defaultsKey = "G2CCommerceESIMEnabled"
    static let infoKey = "G2CCommerceESIMEnabled"

    static func isEnabled(
        defaults: UserDefaults = .standard,
        info: [String: Any]? = Bundle.main.infoDictionary
    ) -> Bool {
        #if DEBUG
        if let override = defaults.object(forKey: defaultsKey) as? Bool {
            return override
        }
        #endif
        return info?[infoKey] as? String == "YES"
    }
}

enum LioESIMCoverage: String, CaseIterable, Identifiable, Sendable {
    case mainland
    case hongKong
    case macao
    case regional

    var id: String { rawValue }

    func title(_ language: LioLanguage) -> String {
        switch self {
        case .mainland:
            language.pick(
                en: "Mainland China",
                zh: "中国大陆",
                fr: "Chine continentale",
                ja: "中国本土",
                ru: "Материковый Китай",
                es: "China continental",
                ko: "중국 본토",
                de: "Festlandchina"
            )
        case .hongKong:
            language.pick(
                en: "Hong Kong",
                zh: "香港",
                fr: "Hong Kong",
                ja: "香港",
                ru: "Гонконг",
                es: "Hong Kong",
                ko: "홍콩",
                de: "Hongkong"
            )
        case .macao:
            language.pick(
                en: "Macao",
                zh: "澳门",
                fr: "Macao",
                ja: "マカオ",
                ru: "Макао",
                es: "Macao",
                ko: "마카오",
                de: "Macau"
            )
        case .regional:
            language.pick(
                en: "Mainland China, Hong Kong & Macao",
                zh: "中国大陆、香港及澳门",
                fr: "Chine continentale, Hong Kong et Macao",
                ja: "中国本土・香港・マカオ",
                ru: "Материковый Китай, Гонконг и Макао",
                es: "China continental, Hong Kong y Macao",
                ko: "중국 본토·홍콩·마카오",
                de: "Festlandchina, Hongkong & Macau"
            )
        }
    }
}

/// A real supplier quote passed into `LioESIMStoreView`. Never constructed from fabricated placeholder prices.
struct LioESIMPlan: Identifiable, Equatable, Sendable {
    let id: String
    let supplierName: String
    let coverage: LioESIMCoverage
    let days: Int
    let gigabytes: Int
    let priceMinorUSD: Int
    let egressRegion: String?
    let quotedAt: Date
    let validUntil: Date
    let hotspotSupported: Bool
    let realNameRequired: Bool

    func isExpired(at now: Date) -> Bool {
        now >= validUntil
    }

    var formattedPriceUSD: String {
        let dollars = priceMinorUSD / 100
        let cents = abs(priceMinorUSD % 100)
        return String(format: "USD %d.%02d", dollars, cents)
    }
}

/// Deterministic plan selection helper for real supplier quotes.
enum LioESIMStoreLogic {
    static func availablePlans(
        for coverage: LioESIMCoverage,
        from plans: [LioESIMPlan],
        now: Date = .now
    ) -> [LioESIMPlan] {
        plans
            .filter { $0.coverage == coverage && !$0.isExpired(at: now) && $0.priceMinorUSD > 0 && $0.days > 0 }
            .sorted { lhs, rhs in
                if lhs.days != rhs.days { return lhs.days < rhs.days }
                if lhs.priceMinorUSD != rhs.priceMinorUSD { return lhs.priceMinorUSD < rhs.priceMinorUSD }
                return lhs.gigabytes < rhs.gigabytes
            }
    }

    static func recommendedPlanID(
        for tripDays: Int,
        coverage: LioESIMCoverage,
        plans: [LioESIMPlan],
        now: Date = .now
    ) -> String? {
        let candidates = availablePlans(for: coverage, from: plans, now: now)
        guard !candidates.isEmpty else { return nil }
        let targetDays = max(tripDays, 1)
        if let fit = candidates.first(where: { $0.days >= targetDays }) {
            return fit.id
        }
        return candidates.last?.id
    }
}

/// Mandatory 3-item pre-purchase compatibility checklist (all must be confirmed before checkout is enabled).
struct LioESIMPreflightChecklist: Equatable, Sendable {
    var hardwareSupportsESIM: Bool = false
    var notMainlandDualPhysicalSIMOnly: Bool = false
    var carrierUnlocked: Bool = false

    var canProceedToCheckout: Bool {
        hardwareSupportsESIM && notMainlandDualPhysicalSIMOnly && carrierUnlocked
    }

    var completedCount: Int {
        [hardwareSupportsESIM, notMainlandDualPhysicalSIMOnly, carrierUnlocked].filter { $0 }.count
    }

    static let totalCount = 3

    func missingTitles(_ language: LioLanguage) -> [String] {
        var missing: [String] = []
        if !hardwareSupportsESIM {
            missing.append(LioESIMCopy.checkHardwareTitle(language))
        }
        if !notMainlandDualPhysicalSIMOnly {
            missing.append(LioESIMCopy.checkMainlandTitle(language))
        }
        if !carrierUnlocked {
            missing.append(LioESIMCopy.checkUnlockedTitle(language))
        }
        return missing
    }
}

/// Pure LPA parser, iOS 17.4+ Apple Universal Install URL generator, and offline QR code renderer.
enum LioESIMInstallHelper {
    struct LPAPayload: Equatable, Sendable {
        let rawLPA: String
        let smdpAddress: String
        let activationCode: String
        let confirmationCode: String?
    }

    static func parseLPA(_ raw: String) -> LPAPayload? {
        let trimmed = raw.trimmingCharacters(in: .whitespacesAndNewlines)
        guard trimmed.hasPrefix("LPA:1$") else { return nil }
        guard trimmed.unicodeScalars.allSatisfy({
            $0.isASCII && $0.value > 0x20 && $0.value < 0x7F
        }) else {
            return nil
        }

        let remainder = trimmed.dropFirst("LPA:1$".count)
        let parts = remainder.split(separator: "$", omittingEmptySubsequences: false).map(String.init)
        guard (2...4).contains(parts.count) else { return nil }

        let smdp = parts[0]
        let activation = parts[1]
        guard isValidSMDPAddress(smdp), isValidLPAToken(activation, required: true) else { return nil }

        if parts.count >= 3 && !isValidLPAToken(parts[2], required: false) {
            return nil
        }
        if parts.count >= 4 && !isValidLPAToken(parts[3], required: false) {
            return nil
        }

        let confirmation: String? = (parts.count >= 4 && !parts[3].isEmpty) ? parts[3] : nil
        return LPAPayload(
            rawLPA: trimmed,
            smdpAddress: smdp,
            activationCode: activation,
            confirmationCode: confirmation
        )
    }

    /// Generates `https://esimsetup.apple.com/esim_qrcode_provisioning?carddata=LPA:1$...` for iOS 17.4+.
    /// Strictly returns `nil` when `lpa` does not satisfy `LPA:1$<SM-DP+>$<ActivationCode>` rules.
    static func appleUniversalInstallURL(lpa: String) -> URL? {
        guard let parsed = parseLPA(lpa) else { return nil }
        var components = URLComponents()
        components.scheme = "https"
        components.host = "esimsetup.apple.com"
        components.path = "/esim_qrcode_provisioning"
        components.queryItems = [URLQueryItem(name: "carddata", value: parsed.rawLPA)]
        return components.url
    }

    private static func isValidSMDPAddress(_ host: String) -> Bool {
        guard !host.isEmpty, host.count <= 253, host.contains("."),
              !host.hasPrefix("."), !host.hasSuffix("."), !host.contains("..") else {
            return false
        }
        let labels = host.split(separator: ".", omittingEmptySubsequences: false)
        guard labels.count >= 2 else { return false }
        for label in labels {
            guard !label.isEmpty, label.count <= 63,
                  !label.hasPrefix("-"), !label.hasSuffix("-") else {
                return false
            }
            guard label.unicodeScalars.allSatisfy({
                $0.isASCII && (CharacterSet.alphanumerics.contains($0) || $0 == "-")
            }) else {
                return false
            }
        }
        // Reject numeric-only fake domains (e.g. "123.456"); DNS TLDs contain ASCII letters.
        guard let tld = labels.last, tld.unicodeScalars.contains(where: {
            ($0.value >= 0x41 && $0.value <= 0x5A) || ($0.value >= 0x61 && $0.value <= 0x7A)
        }) else {
            return false
        }
        return true
    }

    private static func isValidLPAToken(_ token: String, required: Bool) -> Bool {
        if token.isEmpty { return !required }
        guard token.count <= 128 else { return false }
        return token.unicodeScalars.allSatisfy { scalar in
            scalar.isASCII && scalar.value > 0x20 && scalar.value < 0x7F
                && scalar != "?" && scalar != "#" && scalar != "&" && scalar != "$"
        }
    }

    #if os(iOS)
    /// Renders an offline QR code image for a validated LPA payload via CoreImage.
    static func qrCodeImage(for lpa: String, scale: CGFloat = 8) -> UIImage? {
        guard let parsed = parseLPA(lpa),
              let data = parsed.rawLPA.data(using: .utf8) else {
            return nil
        }
        let filter = CIFilter.qrCodeGenerator()
        filter.message = data
        filter.correctionLevel = "M"
        guard let output = filter.outputImage else { return nil }
        let scaled = output.transformed(by: CGAffineTransform(scaleX: scale, y: scale))
        let context = CIContext()
        guard let cgImage = context.createCGImage(scaled, from: scaled.extent) else { return nil }
        return UIImage(cgImage: cgImage)
    }
    #endif
}

/// Compliant copy for the native eSIM store (strictly avoids any prohibited connectivity terminology).
enum LioESIMCopy {
    static let forbiddenComplianceTerms: [String] = [
        // Chinese
        "翻墙", "科学上网", "梯子", "穿墙", "破网",
        // English
        "vpn", "bypass gfw", "gfw", "great firewall", "firewall bypass", "unblock", "circumvent",
        // French
        "contourner", "pare-feu", "contournement", "débloquer",
        // Japanese
        "壁越え", "グレートファイアウォール", "規制回避", "ブロック解除",
        // Russian
        "обход", "блокировк", "великий файрвол", "обходить",
        // Spanish
        "evadir", "cortafuegos", "gran cortafuegos", "desbloquear",
        // Korean
        "우회", "방화벽 우회", "만리방화벽", "차단 해제",
        // German
        "zensur", "firewall umgehen", "mauer umgehen", "sperre umgehen", "entsperren",
    ]

    static func pageTitle(_ l: LioLanguage) -> String {
        l.pick(
            en: "eSIM",
            zh: "上网卡",
            fr: "eSIM",
            ja: "eSIM",
            ru: "eSIM",
            es: "eSIM",
            ko: "eSIM",
            de: "eSIM"
        )
    }

    static func infoModeBadge(_ l: LioLanguage) -> String {
        l.pick(
            en: "Info guide · Checkout not enabled",
            zh: "信息指引 · 站内购买未开启",
            fr: "Guide d'info · Achat intégré désactivé",
            ja: "案内ガイド・アプリ内購入は無効",
            ru: "Справка · Покупка в приложении отключена",
            es: "Guía informativa · Compra en app desactivada",
            ko: "안내 가이드 · 앱 내 결제 미지원",
            de: "Info-Leitfaden · In-App-Kauf deaktiviert"
        )
    }

    static func infoModeBody(_ l: LioLanguage) -> String {
        l.pick(
            en: "In-app eSIM checkout is turned off in this version. You can still complete the compatibility check, read setup steps, or generate an install link for an eSIM you already own.",
            zh: "当前版本未开启站内 eSIM 购买。你仍可先完成机型兼容性自检、查看安装指引，或为你已购的 eSIM 生成一键安装链接。",
            fr: "L'achat d'eSIM intégré est désactivé dans cette version. Vous pouvez toutefois vérifier la compatibilité de votre appareil, lire les étapes d'installation ou créer un lien pour une eSIM déjà achetée.",
            ja: "このバージョンではアプリ内でのeSIM購入は無効です。端末の対応チェック、設定手順の確認、またはお持ちのeSIMのインストールリンク作成は利用できます。",
            ru: "Покупка eSIM в приложении отключена в этой версии. Вы всё равно можете проверить совместимость устройства, изучить шаги установки или создать ссылку для уже купленной eSIM.",
            es: "La compra de eSIM dentro de la app está desactivada en esta versión. Aún puedes comprobar la compatibilidad, leer los pasos de instalación o generar un enlace para una eSIM que ya tengas.",
            ko: "이 버전에서는 앱 내 eSIM 결제가 비활성화되어 있습니다. 기기 호환성 자가 점검, 설치 단계 확인 및 보유 중인 eSIM 설치 링크 생성은 계속 이용할 수 있습니다.",
            de: "Der In-App-Kauf von eSIMs ist in dieser Version deaktiviert. Du kannst dennoch die Gerätekompatibilität prüfen, die Einrichtungsschritte lesen oder einen Installationslink für eine bereits gekaufte eSIM erstellen."
        )
    }

    static func noLiveQuotesBody(_ l: LioLanguage) -> String {
        l.pick(
            en: "No live supplier quotes are available right now. Prices are never estimated or simulated.",
            zh: "当前暂无实时供应商报价，我们不会展示虚构或模拟价格。",
            fr: "Aucun tarif fournisseur en direct n'est disponible pour le moment. Les prix ne sont jamais estimés ni simulés.",
            ja: "現在、提携通信事業者のリアルタイム見積もりはありません。価格は推測や模擬表示を行いません。",
            ru: "Сейчас нет актуальных предложений от поставщиков. Цены никогда не оцениваются и не моделируются.",
            es: "No hay tarifas de proveedores en tiempo real ahora mismo. Los precios nunca se estiman ni se simulan.",
            ko: "현재 실시간 공급사 요금 정보가 없습니다. 가격은 임의로 추정하거나 가상으로 표시하지 않습니다.",
            de: "Derzeit sind keine Live-Anbieterpreise verfügbar. Preise werden niemals geschätzt oder simuliert."
        )
    }

    static func preflightHeading(_ l: LioLanguage) -> String {
        l.pick(
            en: "Before you buy (3 required checks)",
            zh: "购前必查（3 项全部确认）",
            fr: "Avant d'acheter (3 vérifications requises)",
            ja: "購入前の必須チェック（3項目）",
            ru: "Перед покупкой (3 обязательные проверки)",
            es: "Antes de comprar (3 comprobaciones obligatorias)",
            ko: "구매 전 필수 확인 (3가지)",
            de: "Vor dem Kauf (3 Pflichtprüfungen)"
        )
    }

    static func checkHardwareTitle(_ l: LioLanguage) -> String {
        l.pick(
            en: "My iPhone hardware supports eSIM",
            zh: "我的 iPhone 硬件支持 eSIM",
            fr: "Mon iPhone prend en charge l'eSIM",
            ja: "使用中のiPhoneはeSIMに対応している",
            ru: "Мой iPhone аппаратно поддерживает eSIM",
            es: "El hardware de mi iPhone admite eSIM",
            ko: "내 iPhone 하드웨어가 eSIM을 지원함",
            de: "Mein iPhone unterstützt eSIM hardwareseitig"
        )
    }

    static func checkHardwareDetail(_ l: LioLanguage) -> String {
        l.pick(
            en: "iPhone XS, XR or newer models generally include eSIM hardware. Verify under Settings → Cellular.",
            zh: "通常为 iPhone XS / XR 及更新机型。可在「设置 → 蜂窝网络」确认是否有添加 eSIM 选项。",
            fr: "Les iPhone XS, XR ou plus récents disposent en général de l'eSIM. Vérifiez dans Réglages → Données cellulaires.",
            ja: "通常 iPhone XS / XR 以降の機種が対応しています。「設定 → モバイル通信」で eSIM 追加項目の有無を確認してください。",
            ru: "Модели iPhone XS, XR и новее обычно поддерживают eSIM. Проверьте в «Настройки → Сотовая связь».",
            es: "Los modelos iPhone XS, XR o posteriores suelen incluir eSIM. Compruébalo en Ajustes → Datos móviles.",
            ko: "보통 iPhone XS, XR 이상 모델이 eSIM을 지원합니다. 「설정 → 셀룰러」에서 eSIM 추가 메뉴를 확인하세요.",
            de: "iPhone XS, XR und neuere Modelle bieten meist eSIM-Hardware. Prüfe unter Einstellungen → Mobilfunk."
        )
    }

    static func checkMainlandTitle(_ l: LioLanguage) -> String {
        l.pick(
            en: "Not a mainland China dual physical-SIM-only model",
            zh: "非中国大陆双实体 SIM 无 eSIM 机型",
            fr: "Pas un modèle Chine continentale à double SIM physique uniquement",
            ja: "中国本土向けデュアル物理SIM専用モデルではない",
            ru: "Не модель для материкового Китая только с двумя физическими SIM",
            es: "No es un modelo de China continental solo con doble SIM física",
            ko: "중국 본토용 듀얼 물리 SIM 전용 모델이 아님",
            de: "Kein Modell aus Festlandchina mit reiner Dual-SIM-Karte"
        )
    }

    static func checkMainlandDetail(_ l: LioLanguage) -> String {
        l.pick(
            en: "Most iPhones sold in mainland China have dual physical SIM trays and do not support eSIM profiles.",
            zh: "中国大陆发售的大多数 iPhone 机型为双实体卡槽，不支持添加 eSIM。",
            fr: "La plupart des iPhone vendus en Chine continentale ont deux emplacements SIM physiques et ne prennent pas en charge les profils eSIM.",
            ja: "中国本土で販売された多くのiPhoneは物理SIMカード2枚仕様で、eSIMプロファイルを追加できません。",
            ru: "Большинство iPhone, проданных в материковом Китае, имеют слот на две физические SIM и не поддерживают eSIM.",
            es: "La mayoría de los iPhone vendidos en China continental tienen doble bandeja SIM física y no admiten perfiles eSIM.",
            ko: "중국 본토에서 출시된 대부분의 iPhone은 듀얼 물리 SIM 슬롯 방식이며 eSIM 프로필을 지원하지 않습니다.",
            de: "Die meisten in Festlandchina verkauften iPhones haben zwei physische SIM-Slots und unterstützen keine eSIM-Profile."
        )
    }

    static func checkUnlockedTitle(_ l: LioLanguage) -> String {
        l.pick(
            en: "My iPhone is carrier-unlocked",
            zh: "手机未锁定运营商（Carrier Unlocked）",
            fr: "Mon iPhone est désimlocké",
            ja: "使用中のiPhoneはSIMフリー（ロックなし）",
            ru: "Мой iPhone без привязки к оператору",
            es: "Mi iPhone es libre de operador",
            ko: "내 iPhone은 통신사 잠금이 해제되어 있음",
            de: "Mein iPhone hat keinen SIM-Lock"
        )
    }

    static func checkUnlockedDetail(_ l: LioLanguage) -> String {
        l.pick(
            en: "Check Settings → General → About → Carrier Lock. It should read \"No SIM restrictions\".",
            zh: "在「设置 → 通用 → 关于本机 → 运营商锁」确认显示「无 SIM 卡限制」。",
            fr: "Allez dans Réglages → Général → Informations → Verrouillage opérateur. Il doit indiquer « Aucune restriction SIM ».",
            ja: "「設定 → 一般 → 情報 → SIMロック」で「SIMロックなし」と表示されることを確認してください。",
            ru: "Откройте «Настройки → Основные → Об этом устройстве → Привязка к оператору». Должно быть указано «SIM без ограничений».",
            es: "Abre Ajustes → General → Información → Bloqueo de operador. Debe indicar «Sin restricciones de SIM».",
            ko: "「설정 → 일반 → 정보 → 이동통신사 잠금」에서 「SIM 제한 없음」으로 표시되는지 확인하세요.",
            de: "Prüfe Einstellungen → Allgemein → Info → Netzbetreiber-Sperre. Dort muss „Keine SIM-Beschränkungen“ stehen."
        )
    }

    static func installHeading(_ l: LioLanguage) -> String {
        l.pick(
            en: "Install an eSIM",
            zh: "安装 eSIM",
            fr: "Installer une eSIM",
            ja: "eSIMをインストール",
            ru: "Установка eSIM",
            es: "Instalar una eSIM",
            ko: "eSIM 설치",
            de: "eSIM installieren"
        )
    }

    static func oneTapInstallLabel(_ l: LioLanguage) -> String {
        l.pick(
            en: "One-tap install (iOS 17.4+)",
            zh: "一键安装（iOS 17.4+）",
            fr: "Installation en un geste (iOS 17.4+)",
            ja: "ワンタップインストール（iOS 17.4+）",
            ru: "Установка в одно касание (iOS 17.4+)",
            es: "Instalación en un toque (iOS 17.4+)",
            ko: "원탭 설치 (iOS 17.4+)",
            de: "Installation mit einem Tipp (iOS 17.4+)"
        )
    }

    static func manualFallbackHeading(_ l: LioLanguage) -> String {
        l.pick(
            en: "Manual SM-DP+ & Activation Code",
            zh: "手工 SM-DP+ 与激活码兜底",
            fr: "Saisie manuelle SM-DP+ et code d'activation",
            ja: "手動入力用 SM-DP+・アクティベーションコード",
            ru: "Ручной ввод SM-DP+ и кода активации",
            es: "SM-DP+ y código de activación manuales",
            ko: "수동 SM-DP+ 및 활성화 코드",
            de: "Manuelle SM-DP+-Adresse & Aktivierungscode"
        )
    }

    private static func localizedRoamingRegion(_ region: String, _ l: LioLanguage) -> String {
        switch region.trimmingCharacters(in: .whitespacesAndNewlines).uppercased() {
        case "HK":
            l.pick(en: "HK", zh: "中国香港", fr: "HK", ja: "香港", ru: "Гонконг", es: "HK", ko: "홍콩", de: "HK")
        case "MO":
            l.pick(en: "MO", zh: "中国澳门", fr: "MO", ja: "マカオ", ru: "Макао", es: "MO", ko: "마카오", de: "MO")
        case "SG":
            l.pick(en: "SG", zh: "新加坡", fr: "SG", ja: "シンガポール", ru: "Сингапур", es: "SG", ko: "싱가포르", de: "SG")
        default:
            region
        }
    }

    static func egressNote(region: String, _ l: LioLanguage) -> String {
        let displayRegion = localizedRoamingRegion(region, l)
        return l.pick(
            en: "International roaming carrier (\(displayRegion))",
            zh: "国际漫游网络（\(displayRegion)）",
            fr: "Opérateur d'itinérance internationale (\(displayRegion))",
            ja: "国際ローミング通信事業者（\(displayRegion)）",
            ru: "Международный роуминг-оператор (\(displayRegion))",
            es: "Operador de itinerancia internacional (\(displayRegion))",
            ko: "국제 로밍 통신사 (\(displayRegion))",
            de: "Internationaler Roaming-Anbieter (\(displayRegion))"
        )
    }

    static func dataPolicyNote(_ l: LioLanguage) -> String {
        l.pick(
            en: "Check hotspot support, activation timing, and carrier coverage terms on the plan before ordering.",
            zh: "下单前请核对套餐的热点支持、激活时间与覆盖条款。",
            fr: "Vérifiez le partage de connexion, le délai d'activation et la couverture opérateur du forfait avant de commander.",
            ja: "注文前にプランのテザリング対応、開通タイミング、対象エリア規約を確認してください。",
            ru: "Перед заказом проверьте поддержку режима модема, время активации и условия покрытия оператора.",
            es: "Comprueba la compatibilidad con punto de acceso, el momento de activación y la cobertura del plan antes de pedir.",
            ko: "주문 전 요금제의 핫스팟 지원 여부, 개통 시점 및 통신사 커버리지 약관을 확인하세요.",
            de: "Prüfe vor der Bestellung Hotspot-Unterstützung, Aktivierungszeitpunkt und Netzabdeckung des Tarifs."
        )
    }

    static func guideSteps(_ l: LioLanguage) -> [(symbol: String, title: String, detail: String)] {
        [
            (
                "iphone",
                l.pick(
                    en: "Check compatibility",
                    zh: "核对设备兼容性",
                    fr: "Vérifier la compatibilité",
                    ja: "端末の対応を確認",
                    ru: "Проверьте совместимость",
                    es: "Comprueba la compatibilidad",
                    ko: "기기 호환성 확인",
                    de: "Kompatibilität prüfen"
                ),
                l.pick(
                    en: "Confirm your iPhone model and sales region support eSIM and show \"No SIM restrictions\".",
                    zh: "确认你的 iPhone 机型与销售地区支持 eSIM，且运营商锁显示「无 SIM 卡限制」。",
                    fr: "Confirmez que votre modèle d'iPhone et sa région de vente prennent en charge l'eSIM et affichent « Aucune restriction SIM ».",
                    ja: "iPhoneの機種と販売地域がeSIM対応であり、「SIMロックなし」と表示されることを確認してください。",
                    ru: "Убедитесь, что модель и регион продажи iPhone поддерживают eSIM, а в настройках указано «SIM без ограничений».",
                    es: "Confirma que tu modelo de iPhone y su región de venta admiten eSIM y muestran «Sin restricciones de SIM».",
                    ko: "iPhone 모델과 출시 지역이 eSIM을 지원하고 「SIM 제한 없음」으로 표시되는지 확인하세요.",
                    de: "Prüfe, ob dein iPhone-Modell und seine Verkaufsregion eSIM unterstützen und „Keine SIM-Beschränkungen“ anzeigen."
                )
            ),
            (
                "wifi",
                l.pick(
                    en: "Install over Wi-Fi before departure",
                    zh: "出发前连接 Wi-Fi 安装",
                    fr: "Installer en Wi-Fi avant le départ",
                    ja: "出発前にWi-Fi接続でインストール",
                    ru: "Установите по Wi-Fi до вылета",
                    es: "Instálala con Wi-Fi antes de viajar",
                    ko: "출발 전 Wi-Fi 환경에서 설치",
                    de: "Vor Abreise im WLAN installieren"
                ),
                l.pick(
                    en: "Use iOS 17.4+ one-tap install or scan the QR code under Settings → Cellular → Add eSIM.",
                    zh: "使用 iOS 17.4+ 一键安装，或在「设置 → 蜂窝网络 → 添加 eSIM」扫描二维码。",
                    fr: "Utilisez l'installation en un geste iOS 17.4+ ou scannez le code QR dans Réglages → Données cellulaires → Ajouter une eSIM.",
                    ja: "iOS 17.4+ のワンタップインストールを使うか、「設定 → モバイル通信 → eSIMを追加」からQRコードを読み取ります。",
                    ru: "Используйте установку в одно касание (iOS 17.4+) или отсканируйте QR-код в «Настройки → Сотовая связь → Добавить eSIM».",
                    es: "Usa la instalación en un toque de iOS 17.4+ o escanea el código QR en Ajustes → Datos móviles → Añadir eSIM.",
                    ko: "iOS 17.4+ 원탭 설치를 사용하거나 「설정 → 셀룰러 → eSIM 추가」에서 QR 코드를 스캔하세요.",
                    de: "Nutze die Ein-Tipp-Installation (iOS 17.4+) oder scanne den QR-Code unter Einstellungen → Mobilfunk → eSIM hinzufügen."
                )
            ),
            (
                "antenna.radiowaves.left.and.right",
                l.pick(
                    en: "Select your travel data line",
                    zh: "切换旅行数据线路",
                    fr: "Choisir la ligne de données de voyage",
                    ja: "旅行用データ回線を選択",
                    ru: "Выберите линию данных для поездки",
                    es: "Selecciona tu línea de datos de viaje",
                    ko: "여행용 데이터 회선 선택",
                    de: "Reise-Datenleitung auswählen"
                ),
                l.pick(
                    en: "Set the eSIM as your Cellular Data line on arrival and enable data roaming as instructed by your carrier.",
                    zh: "抵达后将 eSIM 设为蜂窝数据卡，并按运营商说明开启数据漫游。",
                    fr: "Définissez l'eSIM comme ligne de données cellulaires à l'arrivée et activez l'itinérance des données selon les instructions de votre opérateur.",
                    ja: "到着後、eSIMをモバイルデータ通信回線に設定し、通信事業者の案内に従ってデータローミングをオンにします。",
                    ru: "По прилёте выберите eSIM для сотовых данных и включите роуминг данных по инструкции оператора.",
                    es: "Configura la eSIM como línea de datos móviles al llegar y activa la itinerancia según las indicaciones del operador.",
                    ko: "도착 후 eSIM을 셀룰러 데이터 회선으로 지정하고 통신사 안내에 따라 데이터 로밍을 켜세요.",
                    de: "Wähle nach der Ankunft die eSIM als Leitung für mobile Daten aus und aktiviere Datenroaming gemäß Anbieterhinweis."
                )
            ),
            (
                "key.horizontal",
                l.pick(
                    en: "Keep manual codes offline",
                    zh: "离线保存手工参数",
                    fr: "Conserver les codes manuels hors ligne",
                    ja: "手動設定コードをオフライン保存",
                    ru: "Сохраните ручные коды офлайн",
                    es: "Guarda los códigos manuales sin conexión",
                    ko: "수동 설정 코드 오프라인 보관",
                    de: "Manuelle Codes offline sichern"
                ),
                l.pick(
                    en: "Save the SM-DP+ address and Activation Code before flying in case you cannot scan the QR code.",
                    zh: "出发前保存 SM-DP+ 地址和激活码，便于无法扫码时手工录入。",
                    fr: "Enregistrez l'adresse SM-DP+ et le code d'activation avant le vol au cas où vous ne pourriez pas scanner le code QR.",
                    ja: "QRコードを読み取れない場合に備え、搭乗前に SM-DP+ アドレスとアクティベーションコードを保存しておきましょう。",
                    ru: "Сохраните адрес SM-DP+ и код активации до вылета на случай, если не удастся отсканировать QR-код.",
                    es: "Guarda la dirección SM-DP+ y el código de activación antes de volar por si no puedes escanear el código QR.",
                    ko: "QR 코드를 스캔할 수 없는 상황에 대비해 비행 전 SM-DP+ 주소와 활성화 코드를 저장해 두세요.",
                    de: "Speichere die SM-DP+-Adresse und den Aktivierungscode vor dem Abflug, falls du den QR-Code nicht scannen kannst."
                )
            ),
        ]
    }

    /// Every user-facing string collected across all 8 languages for automated compliance checks in unit tests.
    static var allComplianceAuditStrings: [String] {
        var strings: [String] = []
        for lang in LioLanguage.allCases {
            strings.append(contentsOf: [
                pageTitle(lang),
                infoModeBadge(lang),
                infoModeBody(lang),
                noLiveQuotesBody(lang),
                preflightHeading(lang),
                checkHardwareTitle(lang),
                checkHardwareDetail(lang),
                checkMainlandTitle(lang),
                checkMainlandDetail(lang),
                checkUnlockedTitle(lang),
                checkUnlockedDetail(lang),
                installHeading(lang),
                oneTapInstallLabel(lang),
                manualFallbackHeading(lang),
                egressNote(region: "HK", lang),
                dataPolicyNote(lang),
            ])
            for step in guideSteps(lang) {
                strings.append(step.title)
                strings.append(step.detail)
            }
            for coverage in LioESIMCoverage.allCases {
                strings.append(coverage.title(lang))
            }
        }
        return strings
    }
}
