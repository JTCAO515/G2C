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
                language.text("Airport refund", "机场离境退税")
            case .instantRefund:
                language.text("Instant refund", "即买即退")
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
                l.text("Ask for the Tax-Free form at checkout", "购物时索取离境退税申请单"),
                l.text(
                    "Bring your passport to a Tax-Free store and spend at least ¥200 in the same store on the same day. Keep the invoice (发票) and unused goods sealed.",
                    "携护照在挂有退税标识的商店同店同日消费满 ¥200，保存发票并保持商品未拆封未使用。"
                )
            ),
            (
                2,
                "checkmark.seal",
                l.text("Customs inspection BEFORE bag drop", "托运前先找海关查验盖章"),
                l.text(
                    "Arrive early at the airport. Present your passport, Tax-Free form, invoice, and goods at Customs to get the official stamp before checking bags.",
                    "请提前到达机场，在办理行李托运前携带护照、申请单、发票及未开封商品前往海关窗口验核盖章。"
                )
            ),
            (
                3,
                "banknote",
                l.text("Visit the refund counter after security", "过安检后前往退税代理窗口"),
                l.text(
                    "Hand your Customs-stamped form to the tax refund counter inside the departure hall (or drop off the form if you used Instant Refund).",
                    "持海关盖章后的申请单前往出发厅退税窗口办理入账；若已办理「即买即退」，按要求完成核验并解除信用卡预授权。"
                )
            ),
            (
                4,
                "creditcard",
                l.text("Receive refund (approx. 9% net)", "领取退税款（估算净到手约 9%）"),
                l.text(
                    "Refunds typically return 11% minus roughly 2% agency handling fee (~9% net) to your card, Alipay, or cash within the counter's limit.",
                    "标准档通常为 11% 退税率扣除约 2% 代理服务费，实际到手约 9%，具体比例与到账方式以窗口与小票为准。"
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
                Text(language.text(
                    "Zero-commission tool · Estimates only (11% standard VAT tier minus ~2% agency fee ≈ 9% net). Actual rate depends on product tax tier and the refund agency.",
                    "零佣金实用工具 · 以上仅为估算（11% 标准退税率扣除约 2% 代理费 ≈ 实际到手约 9%）。实际金额以商品税率及机场退税窗口为准。"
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
        .navigationTitle(language.text("Tax refund calculator", "离境退税计算器"))
        .navigationBarTitleDisplayMode(.inline)
    }

    private var inputCard: some View {
        VStack(alignment: .leading, spacing: LioTheme.Spacing.sm) {
            Text(language.text("Spend amount (same store, same day)", "消费金额（同店同日）"))
                .font(.subheadline.weight(.semibold))
            TextField(language.text("e.g. 1000", "例如 1000"), text: $spendText)
                .keyboardType(.decimalPad)
                .font(.title3.monospacedDigit())
                .padding(.horizontal, LioTheme.Spacing.sm)
                .frame(minHeight: 48)
                .background(LioTheme.surfaceSunken, in: RoundedRectangle(cornerRadius: LioTheme.Radius.small))
                .accessibilityIdentifier("lio.tax-refund.input")

            Picker(language.text("Refund mode", "退税方式"), selection: $mode) {
                ForEach(LioTaxRefundCalculator.Mode.allCases) { option in
                    Text(option.title(language)).tag(option)
                }
            }
            .pickerStyle(.segmented)
            .accessibilityIdentifier("lio.tax-refund.mode")

            if mode == .instantRefund {
                Text(language.text(
                    "Instant refund requires a credit card pre-authorization. You must still get Customs to stamp the form and keep goods unused before leaving China, or the refund is charged back.",
                    "「即买即退」需使用信用卡预授权担保；离境时仍须保持商品未拆封并完成海关盖章核验，否则预授权金额会被扣回。"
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
                    language.text("Below ¥200 minimum threshold", "未满 ¥200 同店同日门槛"),
                    systemImage: "info.circle"
                )
                .font(.headline)
                .foregroundStyle(LioTheme.inkSecondary)
                .accessibilityIdentifier("lio.tax-refund.below-min")
                Text(language.text(
                    "Spend at least \(LioTaxRefundCalculator.formatCNY(calc.shortfallToMinimumCNY)) more in the same store on the same day to qualify.",
                    "同店同日还需消费 \(LioTaxRefundCalculator.formatCNY(calc.shortfallToMinimumCNY)) 才满足离境退税起点。"
                ))
                .font(.footnote)
                .foregroundStyle(LioTheme.inkSecondary)
                .fixedSize(horizontal: false, vertical: true)
            } else {
                Text(language.text("Estimated net refund (~9%)", "估算实际到手退税额（约 9%）"))
                    .font(.caption.weight(.semibold))
                    .foregroundStyle(LioTheme.inkSecondary)
                Text(LioTaxRefundCalculator.formatCNY(calc.estimatedNetRefundCNY))
                    .font(LioTheme.display(.largeTitle).weight(.bold).monospacedDigit())
                    .foregroundStyle(LioTheme.jade)
                    .accessibilityIdentifier("lio.tax-refund.net")

                Rectangle().fill(LioTheme.hairline).frame(height: LioTheme.outlineWidth)
                    .padding(.vertical, 2)

                breakdownRow(
                    language.text("Gross tax refund (11%)", "退税率总额（11%）"),
                    LioTaxRefundCalculator.formatCNY(calc.grossRefundCNY)
                )
                breakdownRow(
                    language.text("Est. agency fee (~2%)", "估算代理服务费（约 2%）"),
                    "-" + LioTaxRefundCalculator.formatCNY(calc.estimatedFeeCNY)
                )
                breakdownRow(
                    language.text("Estimated net payout", "预估实际到手"),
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
            Text(language.text("Airport tax refund steps", "离境机场退税流程"))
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
