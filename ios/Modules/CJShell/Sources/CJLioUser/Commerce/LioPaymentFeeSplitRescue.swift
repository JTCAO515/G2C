import Foundation

/// Deterministic calculation for the Alipay / WeChat Pay foreign-card 3% fee threshold (> ¥200 CNY).
public struct LioForeignCardFeeCalculation: Equatable, Sendable {
    public let amountCNY: Double
    public let amountFen: Int
    public let exceedsThreshold: Bool
    public let singleChargeFeeFen: Int
    public let singleChargeTotalFen: Int
    /// Polite companion / separate-item split amounts (each <= ¥200.00) that incur 0% platform fee.
    public let suggestedSplitChunksFen: [Int]
    public let feeSavedBySplitFen: Int

    public var singleChargeFeeCNY: Double { Double(singleChargeFeeFen) / 100.0 }
    public var singleChargeTotalCNY: Double { Double(singleChargeTotalFen) / 100.0 }
    public var feeSavedBySplitCNY: Double { Double(feeSavedBySplitFen) / 100.0 }
    public var splitCount: Int { suggestedSplitChunksFen.count }
}

/// Pure deterministic ¥200 foreign-card 3% fee calculator and polite Chinese split ShowCard builder.
public enum LioForeignCardFeeCalculator {
    public static let feeFreeThresholdFen = 20_000 // ¥200.00
    public static let feeRateBasisPoints = 300     // 3.00%

    public static func calculate(amountCNY: Double) -> LioForeignCardFeeCalculation {
        let clamped = amountCNY.isFinite ? max(0, min(amountCNY, 100_000)) : 0
        let fen = Int((clamped * 100.0).rounded())
        let exceeds = fen > feeFreeThresholdFen
        let feeFen = exceeds ? (fen * feeRateBasisPoints + 5_000) / 10_000 : 0

        let chunks: [Int]
        if !exceeds {
            chunks = fen > 0 ? [fen] : []
        } else {
            let count = (fen + feeFreeThresholdFen - 1) / feeFreeThresholdFen
            let base = fen / count
            let remainder = fen % count
            chunks = (0..<count).map { idx in base + (idx < remainder ? 1 : 0) }
        }

        return LioForeignCardFeeCalculation(
            amountCNY: Double(fen) / 100.0,
            amountFen: fen,
            exceedsThreshold: exceeds,
            singleChargeFeeFen: feeFen,
            singleChargeTotalFen: fen + feeFen,
            suggestedSplitChunksFen: chunks,
            feeSavedBySplitFen: exceeds ? feeFen : 0
        )
    }

    public static func formatCNY(fen: Int) -> String {
        String(format: "¥%.2f", Double(fen) / 100.0)
    }

    /// 1-tap polite Chinese ShowCard asking the cashier whether travel companions / separate items can be billed under ¥200 each.
    static func politeSplitShowCard(for calc: LioForeignCardFeeCalculation, language: LioLanguage) -> LioShowCardContent {
        let splitSummaryZH: String
        if calc.exceedsThreshold && calc.splitCount >= 2 {
            let chunkList = calc.suggestedSplitChunksFen.map { formatCNY(fen: $0) }.joined(separator: " + ")
            splitSummaryZH = "总金额 \(formatCNY(fen: calc.amountFen))，如果方便，可以拆成 \(calc.splitCount) 笔支付吗？（\(chunkList)）"
        } else {
            splitSummaryZH = "如果单笔超过 ¥200，请问可以帮我们按人数或不同商品分开扫码付款吗？"
        }

        let gloss = language.pick(
            en: "Hello, we are using a foreign card (Alipay/WeChat adds a 3% fee on single charges over ¥200). Could we pay separately in smaller bills? Thank you!",
            zh: "您好，我们使用的是境外银行卡，单笔超过 ¥200 平台会收 3% 手续费。请问方便按人数或不同商品分开扫码付款吗？谢谢！",
            fr: "Bonjour, nous payons par carte étrangère (frais de 3 % au-delà de 200 ¥ par paiement). Pouvons-nous régler séparément ? Merci !",
            ja: "すみません、海外カード利用のため1回200元超で3%手数料がかかります。複数回に分けてお会計できますか？",
            ru: "Здравствуйте, мы платим иностранной картой (комиссия 3% при сумме свыше 200 ¥). Можно разделить оплату на несколько чеков?",
            es: "Hola, pagamos con tarjeta extranjera (3 % de comisión por pagos de más de 200 ¥). ¿Podemos pagar por separado? ¡Gracias!",
            ko: "안녕하세요, 해외 카드 결제 시 건당 200위안 초과하면 3% 수수료가 붙습니다. 나누어 결제할 수 있을까요? 감사합니다!",
            de: "Hallo, wir zahlen mit einer ausländischen Karte (ab 200 ¥ pro Zahlung fallen 3 % Gebühr an). Könnten wir in kleineren Teilbeträgen zahlen? Vielen Dank!"
        )

        return LioShowCardContent(
            leadZH: "您好，麻烦您一下：",
            mainZH: "我们用境外银行卡付款，单笔超过 200 元平台会收 3% 手续费，请问可以分开几笔扫码付款吗？",
            detailsZH: [splitSummaryZH, "非常感谢您的理解与帮忙！"],
            english: ["Foreign cards incur a 3% fee above ¥200 per charge. Could we split this into separate payments? Thank you!"],
            noteZH: "提示：若商家系统不支持拆单，请尊重门店规定。",
            noteEN: "Note: Some POS terminals cannot split bills; always respect merchant policy.",
            presentation: .general,
            gloss: [gloss],
            glossLanguage: language,
            noteLocalized: LioPaymentRescueCopy.merchantPolicyNote(language)
        )
    }
}

/// 4 high-frequency payment decline & Sesame Credit rescue scenarios for foreign travelers in China.
public enum LioPaymentDeclineScenario: String, CaseIterable, Identifiable, Sendable {
    case cardDeclinedIssuerRisk
    case alipayWechatLimitOrID
    case personalQRNotSupported
    case sesameCreditPowerBankBlocked

    public var id: String { rawValue }

    var symbol: String {
        switch self {
        case .cardDeclinedIssuerRisk: "exclamationmark.creditcard"
        case .alipayWechatLimitOrID: "person.badge.shield.checkmark"
        case .personalQRNotSupported: "qrcode"
        case .sesameCreditPowerBankBlocked: "bolt.batteryblock"
        }
    }

    func title(_ l: LioLanguage) -> String {
        switch self {
        case .cardDeclinedIssuerRisk:
            l.pick(
                en: "Card declined / bank fraud alert",
                zh: "刷卡被拒 / 境外发卡行风控拦截",
                fr: "Carte refusée / alerte fraude bancaire",
                ja: "カード決済拒否・発行銀行の不正検知",
                ru: "Отказ по карте / блокировка банка",
                es: "Tarjeta rechazada / alerta antifraude",
                ko: "카드 결제 거절 / 해외 은행 보안 차단",
                de: "Karte abgelehnt / Sicherheitswarnung der Bank"
            )
        case .alipayWechatLimitOrID:
            l.pick(
                en: "Wallet spending limit hit / passport unverified",
                zh: "触及单笔/年度限额或未完成护照实名",
                fr: "Plafond atteint / passeport non vérifié",
                ja: "利用上限超過・パスポート未認証",
                ru: "Достигнут лимит / паспорт не подтверждён",
                es: "Límite alcanzado / pasaporte sin verificar",
                ko: "결제 한도 초과 / 여권 미인증",
                de: "Wallet-Limit erreicht / Reisepass nicht bestätigt"
            )
        case .personalQRNotSupported:
            l.pick(
                en: "Personal QR code blocks foreign cards",
                zh: "个人收款码/转账不支持外卡付款",
                fr: "QR personnel refusant les cartes étrangères",
                ja: "個人QRコードで海外カード不可",
                ru: "Личный QR-код не принимает иностранные карты",
                es: "Código QR personal no acepta tarjeta extranjera",
                ko: "개인 송금 QR코드 해외 카드 결제 불가",
                de: "Privater QR-Code sperrt ausländische Karten"
            )
        case .sesameCreditPowerBankBlocked:
            l.pick(
                en: "Shared power bank / bike requires Sesame Credit",
                zh: "共享充电宝/单车提示需「芝麻信用」免押",
                fr: "Batterie / vélo partagé exigeant Sesame Credit",
                ja: "シェア充電器・自転車で芝麻信用を要求された",
                ru: "Аренда пауэрбанка/велосипеда требует Sesame Credit",
                es: "Batería / bici compartida exige Sesame Credit",
                ko: "공유 보조배터리·자전거 즈마신용(芝麻信用) 요구",
                de: "Leih-Powerbank / Leihrad verlangt Sesame Credit"
            )
        }
    }

    func fix(_ l: LioLanguage) -> String {
        switch self {
        case .cardDeclinedIssuerRisk:
            l.pick(
                en: "1) Check your home banking app for a 3DS approval push. 2) Switch immediately between Alipay and WeChat Pay. 3) Keep a second card from a different network (Visa vs Mastercard).",
                zh: "1) 查看境外银行 App 是否有 3DS 安全弹窗；2) 立即切换支付宝/微信另一渠道；3) 尽量同时绑定不同卡组织（Visa + Mastercard）备用。",
                fr: "1) Vérifiez la notification 3DS de votre banque. 2) Basculez entre Alipay et WeChat Pay. 3) Gardez une seconde carte d'un autre réseau (Visa/Mastercard).",
                ja: "1) 銀行アプリの3DS認証通知を確認 2) AlipayとWeChat Payを切替 3) 別ブランド（Visa/Mastercard）の予備カードを使用。",
                ru: "1) Проверьте 3DS-уведомление в банке. 2) Переключитесь между Alipay и WeChat Pay. 3) Держите запасную карту другой платёжной системы.",
                es: "1) Revisa la notificación 3DS de tu banco. 2) Cambia entre Alipay y WeChat Pay. 3) Usa una tarjeta secundaria de otra red (Visa/Mastercard).",
                ko: "1) 은행 앱의 3DS 승인 알림 확인 2) 알리페이↔위챗페이 즉시 전환 3) 다른 브랜드(Visa/Mastercard) 보조 카드 사용.",
                de: "1) Prüfe deine Banking-App auf eine 3DS-Freigabe. 2) Wechsle sofort zwischen Alipay und WeChat Pay. 3) Halte eine Zweitkarte eines anderen Netzwerks (Visa/Mastercard) bereit."
            )
        case .alipayWechatLimitOrID:
            l.pick(
                en: "Complete passport identity verification inside Alipay (Account → Identity Information) or WeChat Pay (Services → Wallet → ID Info) to unlock the full foreign-visitor annual limit.",
                zh: "在支付宝（我的→设置→账号与安全→身份信息）或微信支付（服务→钱包→身份信息）完成护照实名认证，即可提升外籍游客单笔与年度限额。",
                fr: "Complétez la vérification de passeport dans Alipay ou WeChat Pay pour débloquer le plafond annuel visiteur.",
                ja: "AlipayまたはWeChat Pay内でパスポート本人確認を完了すると、訪中旅行者向けの上限が引き上げられます。",
                ru: "Пройдите верификацию паспорта внутри Alipay или WeChat Pay для увеличения лимитов.",
                es: "Completa la verificación de pasaporte en Alipay o WeChat Pay para ampliar el límite anual.",
                ko: "알리페이 또는 위챗페이 내 여권 실명 인증을 완료하면 외국인 방문객 한도가 상향됩니다.",
                de: "Schließe die Pass-Identitätsprüfung in Alipay oder WeChat Pay ab, um das volle Jahreslimit für ausländische Besucher freizuschalten."
            )
        case .personalQRNotSupported:
            l.pick(
                en: "Small street stalls sometimes show a Personal Transfer QR instead of a Commercial Merchant QR. Ask if they have a store/business QR, switch to the other wallet, or pay small RMB cash.",
                zh: "部分路边小摊展示的是个人转账码而非商业收款码，外卡可能被拒。可询问是否有商户收款码，或使用随身零钱现金。",
                fr: "Certains stands affichent un QR personnel. Demandez un QR commerçant, essayez l'autre portefeuille ou payez en espèces RMB.",
                ja: "屋台などでは個人送金QRのため海外カード不可の場合があります。店舗用QRの有無を尋ねるか現金でお支払いください。",
                ru: "Уличные лавки иногда используют личный QR. Попросите коммерческий QR-код магазина или оплатите наличными юанями.",
                es: "Algunos puestos muestran un QR personal. Pide un QR comercial o paga con efectivo en RMB.",
                ko: "소규모 노점은 개인 송금 QR을 사용하는 경우가 있습니다. 가맹점 QR 여부를 묻거나 소액 현금으로 결제하세요.",
                de: "Kleine Stände zeigen oft einen privaten Überweisungs-QR-Code. Frage nach einem Geschäfts-QR-Code, wechsle die Wallet oder zahle kleine Beträge bar in RMB."
            )
        case .sesameCreditPowerBankBlocked:
            l.pick(
                en: "Deposit-free rental requires Mainland Sesame Credit. Choose the ¥99 refundable deposit option via Alipay card, ask the cafe for a wall outlet, or use Alipay Transport Code for metro/bus instead.",
                zh: "免押需中国大陆芝麻信用。可改选 ¥99 押金租借（归还后退回支付账户）、向店内借插座充电，或直接用支付宝乘车码坐地铁公交。",
                fr: "La location sans caution exige Sesame Credit. Choisissez l'option caution remboursable de 99 ¥ ou demandez une prise.",
                ja: "デポジット免除には芝麻信用が必要です。99元デポジット（返却後返金）を選ぶか店内のコンセントを利用してください。",
                ru: "Аренда без залога требует Sesame Credit. Выберите возвращаемый депозит 99 ¥ или попросите розетку в кафе.",
                es: "Sin depósito requiere Sesame Credit. Elige el depósito reembolsable de 99 ¥ o pide un enchufe en el local.",
                ko: "무보증 대여는 즈마신용이 필요합니다. ¥99 환불 보증금 옵션을 선택하거나 매장 콘센트를 이용하세요.",
                de: "Kautionsfreie Ausleihe erfordert Sesame Credit. Wähle die erstattbare Kaution von 99 ¥ per Alipay-Karte, frage nach einer Steckdose oder nutze den Alipay-ÖPNV-Code."
            )
        }
    }
}

/// Complete 8-language copy for ¥200 Fee Split & Decline Rescue Card.
enum LioPaymentRescueCopy {
    static func title(_ l: LioLanguage) -> String {
        l.pick(
            en: "¥200 3% Fee Split & Decline Rescue",
            zh: "¥200 外卡免 3% 拆单与拒付急救卡",
            fr: "Calcul frais 3 % (>200 ¥) & secours refus",
            ja: "¥200 3%手数料回避＆決済拒否レスキュー",
            ru: "Калькулятор 3% (>200 ¥) и помощь при отказе",
            es: "Ahorro 3 % (>200 ¥) y rescate de pago",
            ko: "¥200 3% 수수료 분할·결제 거절 응급 카드",
            de: "¥200-Gebührenrechner (3 %) & Ablehnungshilfe"
        )
    }

    static func feeFreeMessage(_ l: LioLanguage) -> String {
        l.pick(
            en: "≤ ¥200 · 0% foreign-card platform fee on Alipay & WeChat Pay.",
            zh: "单笔 ≤ ¥200 · 支付宝/微信外卡免收 3% 平台服务费。",
            fr: "≤ 200 ¥ · 0 % de frais de plateforme sur Alipay et WeChat Pay.",
            ja: "¥200以下 · Alipay / WeChat Payの3%手数料は無料です。",
            ru: "≤ 200 ¥ · Комиссия платформы 0% в Alipay и WeChat Pay.",
            es: "≤ 200 ¥ · 0 % de comisión de plataforma en Alipay y WeChat Pay.",
            ko: "¥200 이하 · 알리페이·위챗페이 해외카드 3% 수수료 면제.",
            de: "≤ 200 ¥ · 0 % Plattformgebühr für ausländische Karten in Alipay & WeChat Pay."
        )
    }

    private static func russianReceipts(_ count: Int) -> String {
        switch LioPluralCategory.integer(count, for: .russian) {
        case .one: "\(count) чек"
        case .few: "\(count) чека"
        default: "\(count) чеков"
        }
    }

    static func feeExceededMessage(feeText: String, chunksCount: Int, _ l: LioLanguage) -> String {
        switch l {
        case .english: "> ¥200 triggers a 3% fee (\(feeText)). Splitting into \(chunksCount) separate payments saves \(feeText)."
        case .chinese: "单笔超 ¥200 将收 3% 手续费（\(feeText)）。若拆为 \(chunksCount) 笔（每笔 ≤ ¥200）可省 \(feeText)。"
        case .french: "> 200 ¥ entraîne 3 % de frais (\(feeText)). Diviser en \(chunksCount) paiements économise \(feeText)."
        case .japanese: "¥200超のため3%手数料（\(feeText)）が発生。\(chunksCount)回に分けると \(feeText) 節約できます。"
        case .russian: "> 200 ¥ — комиссия 3% (\(feeText)). Разделение на \(russianReceipts(chunksCount)) сэкономит \(feeText)."
        case .spanish: "> 200 ¥ aplica 3 % de comisión (\(feeText)). Dividir en \(chunksCount) pagos ahorra \(feeText)."
        case .korean: "¥200 초과로 3% 수수료(\(feeText)) 발생. \(chunksCount)건으로 나누어 결제하면 \(feeText) 절약됩니다."
        case .german: "> 200 ¥ lösen 3 % Gebühr aus (\(feeText)). Aufteilen in \(chunksCount) Einzelzahlungen spart \(feeText)."
        }
    }

    static func showSplitCardCTA(_ l: LioLanguage) -> String {
        l.pick(
            en: "Show Polite Chinese Split Card",
            zh: "一键出示中英礼貌拆单卡",
            fr: "Montrer la carte polie de partage",
            ja: "丁寧な分割会計カードを見せる",
            ru: "Показать вежливую карточку разделения",
            es: "Mostrar tarjeta cortés de pago dividido",
            ko: "정중한 분할 결제 중국어 카드 보기",
            de: "Höfliche chinesische Aufteilungskarte zeigen"
        )
    }

    static func merchantPolicyNote(_ l: LioLanguage) -> String {
        l.pick(
            en: "Check the exact fee on your Alipay/WeChat payment screen; split only when purchasing separate items or paying with companions.",
            zh: "最终手续费以支付宝/微信付款页显示为准；仅限多人AA或不同商品分单时友好协商。",
            fr: "Vérifiez les frais sur l'écran Alipay/WeChat ; partagez uniquement pour des articles ou convives distincts.",
            ja: "最終手数料は決済画面で確認し、同行者との割り勘や別商品の精算時のみご相談ください。",
            ru: "Проверяйте итоговую комиссию на экране оплаты; делите чек только с попутчиками или на разные товары.",
            es: "Comprueba la comisión final en pantalla; divide solo para artículos distintos o acompañantes.",
            ko: "최종 수수료는 결제 화면을 확인하시고, 동행자 분할 결제 또는 별도 품목 결제 시에만 정중히 요청하세요.",
            de: "Prüfe die genaue Gebühr auf dem Alipay-/WeChat-Zahlungsbildschirm; nur bei getrennten Artikeln oder Mitreisenden aufteilen."
        )
    }
}

#if os(iOS)
import SwiftUI

/// Compact interactive ¥200 3% Fee Split Calculator & Decline Rescue card embedded in `LioPaymentReadinessView`.
struct LioPaymentFeeSplitRescueCard: View {
    let language: LioLanguage

    @State private var amountText = "360"
    @State private var showsSplitCard = false

    private var calculation: LioForeignCardFeeCalculation {
        let parsed = Double(amountText.replacingOccurrences(of: ",", with: ".")) ?? 0
        return LioForeignCardFeeCalculator.calculate(amountCNY: parsed)
    }

    var body: some View {
        let calc = calculation
        VStack(alignment: .leading, spacing: LioTheme.Spacing.sm) {
            Label(LioPaymentRescueCopy.title(language), systemImage: "yensign.circle.fill")
                .font(.headline)
                .accessibilityAddTraits(.isHeader)

            HStack(spacing: LioTheme.Spacing.sm) {
                Text("¥")
                    .font(.title3.weight(.bold))
                    .foregroundStyle(LioTheme.inkSecondary)
                TextField("360", text: $amountText)
                    .keyboardType(.decimalPad)
                    .textFieldStyle(.roundedBorder)
                    .accessibilityIdentifier("lio.payment.split.amount")
            }

            if calc.exceedsThreshold {
                let feeText = LioForeignCardFeeCalculator.formatCNY(fen: calc.singleChargeFeeFen)
                Text(LioPaymentRescueCopy.feeExceededMessage(feeText: feeText, chunksCount: calc.splitCount, language))
                    .font(.footnote.weight(.semibold))
                    .foregroundStyle(LioTheme.vermilion)
                    .fixedSize(horizontal: false, vertical: true)
                    .accessibilityIdentifier("lio.payment.split.verdict")

                Text(calc.suggestedSplitChunksFen.map { LioForeignCardFeeCalculator.formatCNY(fen: $0) }.joined(separator: "  +  "))
                    .font(.caption.weight(.bold).monospacedDigit())
                    .foregroundStyle(LioTheme.jade)
            } else {
                Text(LioPaymentRescueCopy.feeFreeMessage(language))
                    .font(.footnote.weight(.semibold))
                    .foregroundStyle(LioTheme.jade)
                    .fixedSize(horizontal: false, vertical: true)
                    .accessibilityIdentifier("lio.payment.split.verdict")
            }

            Button {
                showsSplitCard = true
            } label: {
                Label(LioPaymentRescueCopy.showSplitCardCTA(language), systemImage: "text.viewfinder")
                    .frame(maxWidth: .infinity, minHeight: 44)
            }
            .buttonStyle(LioPrimaryButtonStyle())
            .accessibilityIdentifier("lio.payment.split.show-card")

            Rectangle().fill(LioTheme.hairline).frame(height: LioTheme.outlineWidth)

            ForEach(LioPaymentDeclineScenario.allCases) { scenario in
                VStack(alignment: .leading, spacing: 2) {
                    Label(scenario.title(language), systemImage: scenario.symbol)
                        .font(.caption.weight(.bold))
                        .foregroundStyle(LioTheme.ink)
                    Text(scenario.fix(language))
                        .font(.caption2)
                        .foregroundStyle(LioTheme.inkSecondary)
                        .fixedSize(horizontal: false, vertical: true)
                }
                .padding(.vertical, 2)
            }
        }
        .padding(LioTheme.Spacing.md)
        .frame(maxWidth: .infinity, alignment: .leading)
        .lioCard(RoundedRectangle(cornerRadius: LioTheme.Radius.card, style: .continuous))
        .fullScreenCover(isPresented: $showsSplitCard) {
            LioShowCardSheet(
                language: language,
                content: LioForeignCardFeeCalculator.politeSplitShowCard(for: calc, language: language),
                title: LioPaymentRescueCopy.showSplitCardCTA(language),
                identifierPrefix: "lio.payment.split.card"
            )
        }
    }
}
#endif
