import Foundation

/// Pure departure tax refund & "refund-upon-purchase" (即买即退) calculator (L0 trust infra).
/// Shop photo-comparison remains strictly zero-commission.
enum LioTaxRefundCalculator {
    static let minimumSameStoreSameDayCNY: Decimal = 200
    static let statutoryRefundRate: Decimal = Decimal(string: "0.11")!
    static let agencyServiceFeeRate: Decimal = Decimal(string: "0.02")!
    static let estimatedNetRate: Decimal = Decimal(string: "0.09")!

    enum Mode: String, CaseIterable, Identifiable, Sendable {
        case standardAirport
        case instantRefund

        var id: String { rawValue }

        func title(_ language: LioLanguage) -> String {
            switch self {
            case .standardAirport:
                language.pick(
                    en: "Airport refund",
                    zh: "机场离境退税",
                    fr: "Détaxe à l'aéroport",
                    ja: "空港での免税還付",
                    ru: "Возврат в аэропорту",
                    es: "Reembolso en aeropuerto",
                    ko: "공항 출국 환급",
                    de: "Erstattung am Flughafen"
                )
            case .instantRefund:
                language.pick(
                    en: "Instant refund",
                    zh: "即买即退",
                    fr: "Remboursement immédiat",
                    ja: "即時還付（即買即退）",
                    ru: "Мгновенный возврат",
                    es: "Reembolso instantáneo",
                    ko: "즉시 환급 (지마이 지투이)",
                    de: "Soforterstattung"
                )
            }
        }
    }

    struct Calculation: Equatable, Sendable {
        let spendCNY: Decimal
        let mode: Mode
        let meetsMinimum: Bool
        let grossRefundCNY: Decimal
        let estimatedFeeCNY: Decimal
        let estimatedNetRefundCNY: Decimal
        let shortfallToMinimumCNY: Decimal
    }

    static func calculate(spendCNY rawSpend: Decimal, mode: Mode) -> Calculation {
        let spend = rawSpend.isNaN || rawSpend <= 0 ? Decimal(0) : round2(rawSpend)
        let meets = spend >= minimumSameStoreSameDayCNY
        guard meets else {
            return Calculation(
                spendCNY: spend,
                mode: mode,
                meetsMinimum: false,
                grossRefundCNY: 0,
                estimatedFeeCNY: 0,
                estimatedNetRefundCNY: 0,
                shortfallToMinimumCNY: round2(minimumSameStoreSameDayCNY - spend)
            )
        }
        let gross = round2(spend * statutoryRefundRate)
        let fee = round2(spend * agencyServiceFeeRate)
        let net = max(Decimal(0), round2(gross - fee))
        return Calculation(
            spendCNY: spend,
            mode: mode,
            meetsMinimum: true,
            grossRefundCNY: gross,
            estimatedFeeCNY: fee,
            estimatedNetRefundCNY: net,
            shortfallToMinimumCNY: 0
        )
    }

    static func parseSpendCNY(_ raw: String) -> Decimal? {
        let trimmed = raw.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !trimmed.isEmpty, trimmed.count <= LioMenuSubtotal.maxPriceTextLength else {
            return nil
        }
        // Accept well-formed thousands commas (e.g. "1,000", "¥1,500.50", "CNY 12,345.67", "1,000元")
        // and strip them before delegating to `LioMenuSubtotal.parseCNYPrice`.
        let normalizedCommas = trimmed.replacingOccurrences(of: "，", with: ",")
        guard normalizedCommas.wholeMatch(of: #/(?i)(?:[¥￥]|(?:RMB|CNY)\s*)?(?:\d{1,3}(?:,\d{3})+(?:\.\d{1,2})?|\d+(?:\.\d{1,2})?)\s*元?/#) != nil else {
            return nil
        }
        return LioMenuSubtotal.parseCNYPrice(normalizedCommas.replacingOccurrences(of: ",", with: ""))
    }

    static func formatCNY(_ value: Decimal) -> String {
        let number = NSDecimalNumber(decimal: round2(value))
        return String(format: "¥%.2f", number.doubleValue)
    }

    private static func round2(_ value: Decimal) -> Decimal {
        var source = value
        var result = Decimal()
        NSDecimalRound(&result, &source, 2, .plain)
        return result
    }

    static func airportSteps(_ l: LioLanguage) -> [(step: Int, symbol: String, title: String, detail: String)] {
        [
            (
                1,
                "doc.text",
                l.pick(
                    en: "Ask for the Tax-Free form at checkout",
                    zh: "购物时索取离境退税申请单",
                    fr: "Demandez le bordereau de détaxe en caisse",
                    ja: "会計時に免税申請書を請求",
                    ru: "Попросите форму Tax-Free на кассе",
                    es: "Pide el formulario Tax-Free al pagar",
                    ko: "결제 시 면세 환급 신청서 요청",
                    de: "Tax-Free-Formular an der Kasse anfordern"
                ),
                l.pick(
                    en: "Bring your passport to a Tax-Free store and spend at least ¥200 in the same store on the same day. Keep the invoice (发票) and unused goods sealed.",
                    zh: "携护照在挂有退税标识的商店同店同日消费满 ¥200，保存发票并保持商品未拆封未使用。",
                    fr: "Présentez votre passeport dans un magasin Tax-Free et dépensez au moins ¥200 le même jour dans la même boutique. Gardez la facture (发票) et les articles scellés.",
                    ja: "免税店でパスポートを提示し、同日同店舗で¥200以上購入します。発票（发票）を保管し、商品は未開封・未使用のままにします。",
                    ru: "Возьмите паспорт в магазин Tax-Free и потратьте от ¥200 в том же магазине в тот же день. Сохраните счёт (发票) и не вскрывайте товары.",
                    es: "Lleva tu pasaporte a una tienda Tax-Free y gasta al menos ¥200 el mismo día en la misma tienda. Conserva la factura (发票) y los artículos sin abrir.",
                    ko: "여권을 지참해 면세 표시 매장에서 당일 동일 매장 ¥200 이상 구매하세요. 영수증(发票)을 보관하고 상품은 미개봉 상태로 유지하세요.",
                    de: "Nimm deinen Reisepass in ein Tax-Free-Geschäft mit und gib am selben Tag im selben Geschäft mindestens ¥200 aus. Bewahre die Rechnung (发票) auf und lasse die Ware unbenutzt versiegelt."
                )
            ),
            (
                2,
                "checkmark.seal",
                l.pick(
                    en: "Customs inspection BEFORE bag drop",
                    zh: "托运前先找海关查验盖章",
                    fr: "Contrôle douanier AVANT l'enregistrement des bagages",
                    ja: "手荷物預け入れ前に税関で確認・押印",
                    ru: "Таможенный досмотр ДО сдачи багажа",
                    es: "Inspección de aduanas ANTES de facturar",
                    ko: "수하물 위탁 전 세관 확인 및 날인",
                    de: "Zollprüfung VOR der Gepäckaufgabe"
                ),
                l.pick(
                    en: "Arrive early at the airport. Present your passport, Tax-Free form, invoice, and goods at Customs to get the official stamp before checking bags.",
                    zh: "请提前到达机场，在办理行李托运前携带护照、申请单、发票及未开封商品前往海关窗口验核盖章。",
                    fr: "Arrivez tôt à l'aéroport. Présentez passeport, bordereau Tax-Free, facture et articles à la douane pour obtenir le tampon avant d'enregistrer vos bagages.",
                    ja: "早めに空港へ到着し、荷物を預ける前にパスポート・申請書・発票・未開封商品を税関カウンターで提示し押印を受けます。",
                    ru: "Приезжайте в аэропорт заранее. До сдачи багажа предъявите на таможне паспорт, форму Tax-Free, счёт и товары для получения штампа.",
                    es: "Llega con tiempo al aeropuerto. Presenta pasaporte, formulario Tax-Free, factura y artículos en aduanas para el sello antes de facturar.",
                    ko: "공항에 일찍 도착해 수하물을 부치기 전 세관 창구에서 여권, 신청서, 영수증 및 미개봉 상품을 제시해 확인 도장을 받으세요.",
                    de: "Komme früh zum Flughafen. Zeige Reisepass, Tax-Free-Formular, Rechnung und versiegelte Ware vor der Gepäckaufgabe beim Zoll für den Stempel vor."
                )
            ),
            (
                3,
                "banknote",
                l.pick(
                    en: "Visit the refund counter after security",
                    zh: "过安检后前往退税代理窗口",
                    fr: "Passez au comptoir de détaxe après la sécurité",
                    ja: "保安検査後に還付カウンターへ",
                    ru: "Подойдите к стойке возврата после досмотра",
                    es: "Acude al mostrador de reembolso tras seguridad",
                    ko: "보안 검색 후 환급 창구 방문",
                    de: "Nach der Sicherheitskontrolle zum Erstattungsschalter"
                ),
                l.pick(
                    en: "Hand your Customs-stamped form to the tax refund counter inside the departure hall (or drop off the form if you used Instant Refund).",
                    zh: "持海关盖章后的申请单前往出发厅退税窗口办理入账；若已办理「即买即退」，按要求完成核验并解除信用卡预授权。",
                    fr: "Remettez le bordereau tamponné par la douane au comptoir de détaxe en salle d'embarquement (ou déposez-le en cas de remboursement immédiat).",
                    ja: "出発エリア内の免税還付カウンターに税関押印済みの申請書を提出します（即時還付利用時も所定の手続きを行います）。",
                    ru: "Передайте форму со штампом таможни на стойку Tax-Free в зоне вылета (или сдайте её при мгновенном возврате для снятия холда).",
                    es: "Entrega el formulario sellado por aduanas en el mostrador de reembolso de la zona de salidas (o deposítalo si usaste reembolso instantáneo).",
                    ko: "출국장 내 환급 창구에 세관 날인 신청서를 제출하세요(즉시 환급을 이용했다면 안내에 따라 확인 후 카드 사전승인을 해제합니다).",
                    de: "Gib das vom Zoll abgestempelte Formular im Abflugbereich am Erstattungsschalter ab (oder wirf es bei Soforterstattung zur Freigabe der Vorautorisierung ein)."
                )
            ),
            (
                4,
                "creditcard",
                l.pick(
                    en: "Receive refund (approx. 9% net)",
                    zh: "领取退税款（估算净到手约 9%）",
                    fr: "Recevez le remboursement (env. 9 % net)",
                    ja: "還付金を受け取る（実質約9%）",
                    ru: "Получите возврат (около 9% нетто)",
                    es: "Recibe el reembolso (aprox. 9 % neto)",
                    ko: "환급금 수령 (순 환급 약 9%)",
                    de: "Erstattung erhalten (ca. 9 % netto)"
                ),
                l.pick(
                    en: "Refunds typically return 11% minus roughly 2% agency handling fee (~9% net) to your card, Alipay, or cash within the counter's limit.",
                    zh: "标准档通常为 11% 退税率扣除约 2% 代理服务费，实际到手约 9%，具体比例与到账方式以窗口与小票为准。",
                    fr: "La détaxe standard est de 11 % moins environ 2 % de frais d'agence (~9 % net), versée sur carte, Alipay ou en espèces selon le plafond du comptoir.",
                    ja: "標準税率は11%から代理店手数料約2%を引いた実質約9%が、カード・Alipayまたは上限内の現金で還付されます。",
                    ru: "Обычно возвращают 11% за вычетом около 2% комиссии агентства (~9% на руки) на карту, Alipay или наличными в пределах лимита стойки.",
                    es: "Por lo general se devuelve el 11 % menos aprox. un 2 % de gestión (~9 % neto) a tu tarjeta, Alipay o en efectivo dentro del límite del mostrador.",
                    ko: "표준 세율은 11%에서 대행 수수료 약 2%를 제외한 순 약 9%이며 카드, Alipay 또는 창구 한도 내 현금으로 지급됩니다.",
                    de: "Üblich sind 11 % abzüglich ca. 2 % Bearbeitungsgebühr (~9 % netto) auf Karte, Alipay oder bar im Rahmen des Schalterlimits."
                )
            ),
        ]
    }
}

#if os(iOS)
import SwiftUI

/// 11% departure tax refund & instant refund calculator with airport customs step guide (L0 trust infra).
struct LioTaxRefundCalculatorView: View {
    let language: LioLanguage
    @State private var spendText = ""
    @State private var mode: LioTaxRefundCalculator.Mode = .standardAirport

    private var parsedSpend: Decimal {
        LioTaxRefundCalculator.parseSpendCNY(spendText) ?? 0
    }

    private var calculation: LioTaxRefundCalculator.Calculation {
        LioTaxRefundCalculator.calculate(spendCNY: parsedSpend, mode: mode)
    }

    var body: some View {
        ScrollView {
            VStack(alignment: .leading, spacing: LioTheme.Spacing.md) {
                inputCard
                resultCard
                stepsCard
                Text(language.pick(
                    en: "Zero-commission tool · Estimates only (11% standard VAT tier minus ~2% agency fee ≈ 9% net). Actual rate depends on product tax tier and the refund agency.",
                    zh: "零佣金实用工具 · 以上仅为估算（11% 标准退税率扣除约 2% 代理费 ≈ 实际到手约 9%）。实际金额以商品税率及机场退税窗口为准。",
                    fr: "Outil sans commission · Estimations uniquement (taux standard 11 % moins ~2 % de frais d'agence ≈ 9 % net). Le taux réel dépend de la catégorie et de l'agence.",
                    ja: "手数料ゼロの試算ツール・目安のみ（標準11%−代理店手数料約2%≒実質約9%）。実際の還付額は品目税率と窓口規定によります。",
                    ru: "Инструмент без комиссии · Только ориентировочный расчёт (11% минус ~2% комиссии агентства ≈ 9% нетто). Итог зависит от категории товара и агентства.",
                    es: "Herramienta sin comisión · Solo estimaciones (11 % estándar menos ~2 % de agencia ≈ 9 % neto). El importe real depende del producto y la agencia.",
                    ko: "수수료 없는 계산 도구 · 예상치 기준(표준 11% - 대행 수수료 약 2% ≈ 순 약 9%). 실제 금액은 품목 세율과 환급 창구 기준에 따릅니다.",
                    de: "Provisionsfreies Tool · Nur Schätzwerte (11 % Standardsatz minus ca. 2 % Agenturgebühr ≈ 9 % netto). Der tatsächliche Betrag hängt von Warengruppe und Schalter ab."
                ))
                .font(.footnote)
                .foregroundStyle(LioTheme.inkSecondary)
                .fixedSize(horizontal: false, vertical: true)
            }
            .padding(LioTheme.Spacing.md)
            .frame(maxWidth: .infinity, alignment: .leading)
        }
        .foregroundStyle(LioTheme.ink)
        .tint(LioTheme.vermilion)
        .lioPageCanvas()
        .lioNavigationBarBackground()
        .navigationTitle(language.pick(
            en: "Tax refund calculator",
            zh: "离境退税计算器",
            fr: "Calculateur de détaxe",
            ja: "免税還付計算機",
            ru: "Калькулятор Tax-Free",
            es: "Calculadora Tax-Free",
            ko: "출국 세금 환급 계산기",
            de: "Steuerrückerstattungsrechner"
        ))
        .navigationBarTitleDisplayMode(.inline)
    }

    private var inputCard: some View {
        VStack(alignment: .leading, spacing: LioTheme.Spacing.sm) {
            Text(language.pick(
                en: "Spend amount (same store, same day)",
                zh: "消费金额（同店同日）",
                fr: "Montant dépensé (même boutique, même jour)",
                ja: "購入金額（同店舗・同日）",
                ru: "Сумма покупок (один магазин, один день)",
                es: "Importe gastado (misma tienda, mismo día)",
                ko: "결제 금액 (동일 매장·당일)",
                de: "Einkaufsbetrag (selbes Geschäft, selber Tag)"
            ))
            .font(.subheadline.weight(.semibold))
            TextField(
                language.pick(
                    en: "e.g. 1000",
                    zh: "例如 1000",
                    fr: "ex. 1000",
                    ja: "例：1000",
                    ru: "напр. 1000",
                    es: "ej. 1000",
                    ko: "예: 1000",
                    de: "z. B. 1000"
                ),
                text: $spendText
            )
            .keyboardType(.decimalPad)
            .font(.title3.monospacedDigit())
            .padding(.horizontal, LioTheme.Spacing.sm)
            .frame(minHeight: 48)
            .background(LioTheme.surfaceSunken, in: RoundedRectangle(cornerRadius: LioTheme.Radius.small))
            .accessibilityIdentifier("lio.tax-refund.input")

            Picker(
                language.pick(
                    en: "Refund mode",
                    zh: "退税方式",
                    fr: "Mode de détaxe",
                    ja: "還付方式",
                    ru: "Способ возврата",
                    es: "Modo de reembolso",
                    ko: "환급 방식",
                    de: "Erstattungsart"
                ),
                selection: $mode
            ) {
                ForEach(LioTaxRefundCalculator.Mode.allCases) { option in
                    Text(option.title(language)).tag(option)
                }
            }
            .pickerStyle(.segmented)
            .accessibilityIdentifier("lio.tax-refund.mode")

            if mode == .instantRefund {
                Text(language.pick(
                    en: "Instant refund requires a credit card pre-authorization. You must still get Customs to stamp the form and keep goods unused before leaving China, or the refund is charged back.",
                    zh: "「即买即退」需使用信用卡预授权担保；离境时仍须保持商品未拆封并完成海关盖章核验，否则预授权金额会被扣回。",
                    fr: "Le remboursement immédiat exige une pré-autorisation par carte bancaire. Vous devez tout de même faire tamponner le bordereau en douane avec les articles intacts avant de quitter la Chine, sinon le montant est prélevé.",
                    ja: "即時還付にはクレジットカードの仮承認が必要です。出国前に商品未開封のまま税関の押印を受けない場合、還付額が請求されます。",
                    ru: "Мгновенный возврат требует преавторизации по кредитной карте. Перед выездом из Китая всё равно нужен штамп таможни на невскрытые товары, иначе сумма будет списана обратно.",
                    es: "El reembolso instantáneo requiere una preautorización con tarjeta de crédito. Aún debes sellar el formulario en aduanas con los artículos sin usar al salir de China, o se cobrará de nuevo.",
                    ko: "즉시 환급은 신용카드 사전승인이 필요합니다. 출국 전 상품을 미개봉 상태로 유지하고 세관 확인 도장을 받지 않으면 환급액이 다시 청구됩니다.",
                    de: "Die Soforterstattung erfordert eine Kreditkarten-Vorautorisierung. Vor der Ausreise aus China musst du das Formular trotzdem mit unbenutzter Ware vom Zoll abstempeln lassen, sonst wird der Betrag zurückbelastet."
                ))
                .font(.caption)
                .foregroundStyle(LioTheme.inkSecondary)
                .fixedSize(horizontal: false, vertical: true)
                .accessibilityIdentifier("lio.tax-refund.instant-note")
            }
        }
        .padding(LioTheme.Spacing.md)
        .frame(maxWidth: .infinity, alignment: .leading)
        .lioCard(RoundedRectangle(cornerRadius: LioTheme.Radius.card, style: .continuous))
    }

    private var resultCard: some View {
        let calc = calculation
        return VStack(alignment: .leading, spacing: LioTheme.Spacing.xs) {
            if !calc.meetsMinimum {
                Label(
                    language.pick(
                        en: "Below ¥200 minimum threshold",
                        zh: "未满 ¥200 同店同日门槛",
                        fr: "Sous le seuil minimum de ¥200",
                        ja: "最低条件 ¥200 未満",
                        ru: "Ниже минимума ¥200",
                        es: "Por debajo del mínimo de ¥200",
                        ko: "최소 기준 ¥200 미만",
                        de: "Unter dem Mindestbetrag von ¥200"
                    ),
                    systemImage: "info.circle"
                )
                .font(.headline)
                .foregroundStyle(LioTheme.inkSecondary)
                .accessibilityIdentifier("lio.tax-refund.below-min")
                let shortfall = LioTaxRefundCalculator.formatCNY(calc.shortfallToMinimumCNY)
                Text(language.pick(
                    en: "Spend at least \(shortfall) more in the same store on the same day to qualify.",
                    zh: "同店同日还需消费 \(shortfall) 才满足离境退税起点。",
                    fr: "Dépensez au moins \(shortfall) de plus dans la même boutique le même jour pour être éligible.",
                    ja: "同店舗・同日であと \(shortfall) 以上購入すると免税対象になります。",
                    ru: "Потратьте ещё минимум \(shortfall) в том же магазине в тот же день, чтобы оформить возврат.",
                    es: "Gasta al menos \(shortfall) más en la misma tienda el mismo día para cumplir el requisito.",
                    ko: "동일 매장·당일 \(shortfall) 이상 추가 결제해야 환급 기준을 충족합니다.",
                    de: "Gib am selben Tag im selben Geschäft mindestens \(shortfall) mehr aus, um Anspruch zu haben."
                ))
                .font(.footnote)
                .foregroundStyle(LioTheme.inkSecondary)
                .fixedSize(horizontal: false, vertical: true)
            } else {
                Text(language.pick(
                    en: "Estimated net refund (~9%)",
                    zh: "估算实际到手退税额（约 9%）",
                    fr: "Remboursement net estimé (~9 %)",
                    ja: "実質還付見込額（約9%）",
                    ru: "Ориентировочный возврат нетто (~9%)",
                    es: "Reembolso neto estimado (~9 %)",
                    ko: "예상 순 환급액 (약 9%)",
                    de: "Geschätzte Netto-Erstattung (~9 %)"
                ))
                .font(.caption.weight(.semibold))
                .foregroundStyle(LioTheme.inkSecondary)
                Text(LioTaxRefundCalculator.formatCNY(calc.estimatedNetRefundCNY))
                    .font(LioTheme.display(.largeTitle).weight(.bold).monospacedDigit())
                    .foregroundStyle(LioTheme.jade)
                    .accessibilityIdentifier("lio.tax-refund.net")

                Rectangle().fill(LioTheme.hairline).frame(height: LioTheme.outlineWidth)
                    .padding(.vertical, 2)

                breakdownRow(
                    language.pick(
                        en: "Gross tax refund (11%)",
                        zh: "退税率总额（11%）",
                        fr: "Détaxe brute (11 %)",
                        ja: "還付総額（11%）",
                        ru: "Валовый возврат (11%)",
                        es: "Reembolso bruto (11 %)",
                        ko: "총 환급액 (11%)",
                        de: "Brutto-Erstattung (11 %)"
                    ),
                    LioTaxRefundCalculator.formatCNY(calc.grossRefundCNY)
                )
                breakdownRow(
                    language.pick(
                        en: "Est. agency fee (~2%)",
                        zh: "估算代理服务费（约 2%）",
                        fr: "Frais d'agence est. (~2 %)",
                        ja: "代理店手数料目安（約2%）",
                        ru: "Комиссия агентства (~2%)",
                        es: "Comisión est. de agencia (~2 %)",
                        ko: "예상 대행 수수료 (약 2%)",
                        de: "Geschätzte Agenturgebühr (~2 %)"
                    ),
                    "-" + LioTaxRefundCalculator.formatCNY(calc.estimatedFeeCNY)
                )
                breakdownRow(
                    language.pick(
                        en: "Estimated net payout",
                        zh: "预估实际到手",
                        fr: "Montant net estimé",
                        ja: "実質受取見込額",
                        ru: "Оценка к получению",
                        es: "Importe neto estimado",
                        ko: "예상 실수령액",
                        de: "Geschätzte Auszahlung"
                    ),
                    LioTaxRefundCalculator.formatCNY(calc.estimatedNetRefundCNY)
                )
            }
        }
        .padding(LioTheme.Spacing.md)
        .frame(maxWidth: .infinity, alignment: .leading)
        .lioCard(RoundedRectangle(cornerRadius: LioTheme.Radius.card, style: .continuous))
    }

    private func breakdownRow(_ title: String, _ value: String) -> some View {
        HStack {
            Text(title).font(.subheadline).foregroundStyle(LioTheme.inkSecondary)
            Spacer(minLength: 8)
            Text(value).font(.subheadline.weight(.semibold).monospacedDigit()).foregroundStyle(LioTheme.ink)
        }
    }

    private var stepsCard: some View {
        VStack(alignment: .leading, spacing: LioTheme.Spacing.sm) {
            Text(language.pick(
                en: "Airport tax refund steps",
                zh: "离境机场退税流程",
                fr: "Étapes de détaxe à l'aéroport",
                ja: "出国空港での免税手順",
                ru: "Шаги возврата Tax-Free в аэропорту",
                es: "Pasos de Tax-Free en el aeropuerto",
                ko: "출국 공항 세금 환급 절차",
                de: "Tax-Free-Schritte am Flughafen"
            ))
                .font(.headline)
                .accessibilityAddTraits(.isHeader)
            ForEach(LioTaxRefundCalculator.airportSteps(language), id: \.step) { item in
                HStack(alignment: .top, spacing: LioTheme.Spacing.sm) {
                    Text("\(item.step)")
                        .font(.caption.weight(.bold))
                        .foregroundStyle(LioTheme.onVermilion)
                        .frame(width: 22, height: 22)
                        .background(LioTheme.vermilion, in: Circle())
                        .accessibilityHidden(true)
                    VStack(alignment: .leading, spacing: 2) {
                        Label(item.title, systemImage: item.symbol)
                            .font(.subheadline.weight(.semibold))
                            .fixedSize(horizontal: false, vertical: true)
                        Text(item.detail)
                            .font(.caption)
                            .foregroundStyle(LioTheme.inkSecondary)
                            .fixedSize(horizontal: false, vertical: true)
                    }
                }
            }
        }
        .padding(LioTheme.Spacing.md)
        .frame(maxWidth: .infinity, alignment: .leading)
        .lioCard(RoundedRectangle(cornerRadius: LioTheme.Radius.card, style: .continuous))
    }
}
#endif
