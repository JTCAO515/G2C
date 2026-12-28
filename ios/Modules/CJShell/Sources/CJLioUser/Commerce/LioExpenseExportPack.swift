import CryptoKit
import Foundation

/// Fail-closed feature switch for the `$9.99` Go2China In-App Order Business Expense Pack (Concur/Expensify).
/// Exports Go2China verified in-app order receipts only (never reads or auto-imports personal Alipay/WeChat statements).
/// Mirrors backend env switch `CJ_COMMERCE_EXPENSE_PACK_ENABLED` and defaults strictly to `false`.
public enum LioExpenseExportPackFeature {
    public static let switchKey = "CJ_COMMERCE_EXPENSE_PACK_ENABLED"
    public static let sku = "g2c_expense_pack_en_v1"
    public static let priceUSDMinor = 999 // $9.99 one-time pack
    public static let nonTaxInvoiceDisclaimerEN = "Non-Tax-Invoice Summary · Exports Go2China in-app compliant order receipts only (no automatic personal Alipay/WeChat statement import). Not an official Chinese fapiao (非税务发票凭证)."

    public static func isEnabled(
        infoValue: Any? = Bundle.main.infoDictionary?[switchKey],
        envValue: String? = ProcessInfo.processInfo.environment[switchKey]
    ) -> Bool {
        let candidate: Any? = infoValue ?? envValue
        if let string = candidate as? String {
            let norm = string.trimmingCharacters(in: .whitespacesAndNewlines).lowercased()
            return norm == "on" || norm == "yes" || norm == "true" || norm == "1"
        }
        if let boolVal = candidate as? Bool {
            return boolVal
        }
        return false
    }
}

public enum LioExpenseExportError: Error, Equatable, Sendable {
    case packDisabled
    case emptyEntries
    case forbiddenPIIDetected
    case invalidAmount
    case unsupportedCurrencyConversion
}

/// ISO-4217 currency precision helper honoring zero-decimal currencies (`JPY`, `KRW`, `VND`).
public enum LioExpenseCurrencyFormat {
    public static let zeroDecimalCurrencies: Set<String> = ["JPY", "KRW", "VND"]

    public static func normalizedCode(_ raw: String) -> String {
        let code = raw.trimmingCharacters(in: .whitespacesAndNewlines).uppercased()
        return code.isEmpty ? "CNY" : code
    }

    public static func isZeroDecimal(_ currency: String) -> Bool {
        zeroDecimalCurrencies.contains(normalizedCode(currency))
    }

    public static func majorAmount(minor: Int, currency: String) -> Double {
        isZeroDecimal(currency) ? Double(minor) : Double(minor) / 100.0
    }

    public static func minorUnits(major: Double, currency: String) -> Int? {
        guard major.isFinite, major > 0, major <= 1_000_000 else { return nil }
        if isZeroDecimal(currency) {
            return Int(major.rounded())
        }
        return Int((major * 100.0).rounded())
    }

    public static func formatNumeric(major: Double, currency: String) -> String {
        if isZeroDecimal(currency) {
            return String(format: "%.0f", major.rounded())
        }
        return String(format: "%.2f", major)
    }

    public static func formatMinor(_ minor: Int, currency: String) -> String {
        let code = normalizedCode(currency)
        let major = majorAmount(minor: minor, currency: code)
        return "\(code) \(formatNumeric(major: major, currency: code))"
    }
}

/// Payment rail captured on a China travel receipt for corporate expense export.
public enum LioExpensePaymentRail: String, CaseIterable, Identifiable, Codable, Sendable {
    case alipayForeignCard = "alipay_foreign_card"
    case wechatForeignCard = "wechat_foreign_card"
    case hotelOrAirDirect = "direct_card"
    case rmbCash = "rmb_cash"

    public var id: String { rawValue }

    public var usesForeignCard3PctThreshold: Bool {
        self == .alipayForeignCard || self == .wechatForeignCard
    }

    func label(_ l: LioLanguage) -> String {
        switch self {
        case .alipayForeignCard:
            LioShowCardI18n.text(l, en: "Alipay (Foreign Card)", zh: "支付宝（外卡）", fr: "Alipay (Carte étrangère)", ja: "Alipay（海外カード）", ru: "Alipay (иностр. карта)", es: "Alipay (Tarjeta extranjera)", ko: "알리페이 (해외카드)")
        case .wechatForeignCard:
            LioShowCardI18n.text(l, en: "WeChat Pay (Foreign Card)", zh: "微信支付（外卡）", fr: "WeChat Pay (Carte étrangère)", ja: "WeChat Pay（海外カード）", ru: "WeChat Pay (иностр. карта)", es: "WeChat Pay (Tarjeta extranjera)", ko: "위챗페이 (해외카드)")
        case .hotelOrAirDirect:
            LioShowCardI18n.text(l, en: "Direct Card", zh: "实体外卡直刷", fr: "Carte directe", ja: "カード直接決済", ru: "Прямая оплата картой", es: "Tarjeta directa", ko: "카드 직접 결제")
        case .rmbCash:
            LioShowCardI18n.text(l, en: "RMB Cash", zh: "人民币现金", fr: "Espèces RMB", ja: "人民元現金", ru: "Наличные юани", es: "Efectivo RMB", ko: "위안화 현금")
        }
    }
}

/// Standard Concur / Expensify corporate expense category mapping.
public enum LioExpenseCategory: String, CaseIterable, Identifiable, Codable, Sendable {
    case meals = "Meals"
    case groundTransport = "Ground Transport"
    case lodging = "Lodging"
    case connectivity = "Connectivity / eSIM"
    case railAir = "Rail & Air"
    case misc = "Travel Misc"

    public var id: String { rawValue }
}

/// One receipt entry sanitized for corporate expense reporting (zero PII allowed, ISO-4217 multi-currency aware).
public struct LioExpenseLineItem: Identifiable, Equatable, Codable, Sendable {
    public let id: String
    public let dateISO: String
    public let merchantZH: String
    public let merchantEN: String
    public let category: LioExpenseCategory
    public let paymentRail: LioExpensePaymentRail
    /// Source currency code (ISO-4217, e.g. "CNY", "USD", "JPY").
    public let currency: String
    /// Exact integer minor units in `currency` (fen for CNY, cents for USD, whole yen for JPY).
    public let amountMinor: Int
    public let memo: String

    /// Backward-compatible CNY fen accessor (0 for non-CNY entries to prevent currency pollution).
    public var amountCNYFen: Int {
        currency == "CNY" ? amountMinor : 0
    }

    public init(
        id: String = UUID().uuidString,
        dateISO: String,
        merchantZH: String,
        merchantEN: String,
        category: LioExpenseCategory,
        paymentRail: LioExpensePaymentRail,
        currency: String = "CNY",
        amountMinor: Int,
        memo: String = ""
    ) {
        self.id = id
        self.dateISO = dateISO
        self.merchantZH = merchantZH
        self.merchantEN = merchantEN
        self.category = category
        self.paymentRail = paymentRail
        self.currency = LioExpenseCurrencyFormat.normalizedCode(currency)
        self.amountMinor = amountMinor
        self.memo = memo
    }

    /// Convenience initializer for CNY entries in fen.
    public init(
        id: String = UUID().uuidString,
        dateISO: String,
        merchantZH: String,
        merchantEN: String,
        category: LioExpenseCategory,
        paymentRail: LioExpensePaymentRail,
        amountCNYFen: Int,
        memo: String = ""
    ) {
        self.init(
            id: id,
            dateISO: dateISO,
            merchantZH: merchantZH,
            merchantEN: merchantEN,
            category: category,
            paymentRail: paymentRail,
            currency: "CNY",
            amountMinor: amountCNYFen,
            memo: memo
        )
    }

    /// 3% foreign-card fee automatically calculated strictly for CNY Alipay/WeChat single transactions > ¥200.
    public var foreignCardFeeCNYFen: Int {
        guard currency == "CNY",
              paymentRail.usesForeignCard3PctThreshold,
              amountMinor > LioForeignCardFeeCalculator.feeFreeThresholdFen else {
            return 0
        }
        return (amountMinor * LioForeignCardFeeCalculator.feeRateBasisPoints + 5_000) / 10_000
    }

    public var totalWithFeeMinor: Int {
        amountMinor + (currency == "CNY" ? foreignCardFeeCNYFen : 0)
    }

    public var totalWithFeeCNYFen: Int {
        currency == "CNY" ? totalWithFeeMinor : 0
    }

    /// Validates strictly that zero passport, card PAN, CVV, room number, or medical PII exists in any field.
    public func validateZeroPII() throws {
        guard amountMinor > 0 else { throw LioExpenseExportError.invalidAmount }
        for field in [dateISO, merchantZH, merchantEN, memo] where !field.isEmpty {
            if LioStrictPIIScanner.containsForbiddenPII(field) {
                throw LioExpenseExportError.forbiddenPIIDetected
            }
        }
    }
}

/// Generated corporate expense pack matching backend `backend/cj_api/commerce/receipts/expense_export.py`.
public struct LioBusinessExpensePackOutput: Equatable, Sendable {
    public let sku: String
    public let priceUSDMinor: Int
    public let tripLabel: String
    public let targetCurrency: String
    public let fxRateCNYToTarget: Double
    public let disclaimer: String
    public let itemCount: Int
    public let totalGrossCNYFen: Int
    public let totalForeignCardFeeCNYFen: Int
    public let totalTargetFormatted: String
    public let concurCSV: String
    public let expensifyCSV: String
    public let summaryTextEN: String
    public let sha256Hex: String
}

/// Deterministic Concur & Expensify CSV + English Summary generator (OWASP formula-injection safe, zero PII).
public enum LioBusinessExpensePackGenerator {
    private static let formulaLeadingChars: Set<Character> = ["=", "+", "-", "@", "\t", "\r"]

    /// Neutralizes OWASP spreadsheet CSV formula injection (`=`, `+`, `-`, `@`, `\t`, `\r`, `\n`),
    /// stripping Unicode format/zero-width scalars first and checking both raw leading controls
    /// and the first non-whitespace character across ALL Unicode whitespace (e.g. U+3000, spaces).
    public static func sanitizeCSVCell(_ raw: String) -> String {
        let strippedFormat = String(raw.unicodeScalars.filter { scalar in
            let cat = scalar.properties.generalCategory
            return cat != .format && !scalar.properties.isDefaultIgnorableCodePoint
        })
        let startsWithControlOrFormula: Bool = {
            guard let first = strippedFormat.first else { return false }
            return formulaLeadingChars.contains(first) || first == "\n"
        }()
        let flattenedScalars: [Unicode.Scalar] = strippedFormat.unicodeScalars.compactMap { scalar -> Unicode.Scalar? in
            switch scalar.value {
            case 0x0009, 0x000A, 0x000D: return " "
            default:
                return CharacterSet.controlCharacters.contains(scalar) ? nil : scalar
            }
        }
        let flattened = String(String.UnicodeScalarView(flattenedScalars))
        let firstNonWhitespace = flattened.drop(while: { $0.isWhitespace }).first
        let startsWithFormulaAfterWS = firstNonWhitespace.map { formulaLeadingChars.contains($0) } ?? false
        let neutralized = (startsWithControlOrFormula || startsWithFormulaAfterWS) ? ("'" + flattened) : flattened
        let escaped = neutralized.replacingOccurrences(of: "\"", with: "\"\"")
        if escaped.contains(",") || escaped.contains("\"") || escaped.contains("\n") || escaped.contains("\r") {
            return "\"\(escaped)\""
        }
        return escaped
    }

    public static func generate(
        tripLabel: String,
        entries: [LioExpenseLineItem],
        targetCurrency: String = "USD",
        fxRateCNYToTarget: Double = 0.138,
        requireFeatureEnabled: Bool = false,
        featureEnabled: Bool = LioExpenseExportPackFeature.isEnabled()
    ) throws -> LioBusinessExpensePackOutput {
        if requireFeatureEnabled && !featureEnabled {
            throw LioExpenseExportError.packDisabled
        }
        guard !entries.isEmpty else {
            throw LioExpenseExportError.emptyEntries
        }
        if LioStrictPIIScanner.containsForbiddenPII(tripLabel) {
            throw LioExpenseExportError.forbiddenPIIDetected
        }
        for entry in entries {
            try entry.validateZeroPII()
        }

        let currency = LioExpenseCurrencyFormat.normalizedCode(targetCurrency)
        let safeRate = (fxRateCNYToTarget.isFinite && fxRateCNYToTarget > 0) ? fxRateCNYToTarget : 0.138

        var concurRows: [String] = [
            "Transaction Date,Expense Type,Vendor (EN),Vendor (ZH),Payment Type,Original Amount,Original Currency,Foreign Card 3% Fee (CNY),Estimated (\(currency)),FX Reference,Comment,Notice",
        ]
        var expensifyRows: [String] = [
            "Timestamp,Merchant,Amount,Currency,Category,Tag,Comment,Reimbursable",
        ]

        var totalGrossCNYFen = 0
        var totalFeeCNYFen = 0
        var totalTargetMajor = 0.0
        var summaryLines: [String] = [
            "GO2CHINA IN-APP ORDER EXPENSE SUMMARY (\(LioExpenseExportPackFeature.sku))",
            LioExpenseExportPackFeature.nonTaxInvoiceDisclaimerEN,
            "Scope: Go2China in-app compliant order receipts only (does not auto-import personal Alipay/WeChat statements).",
            "Taxes & Fees Breakdown: Unknown (unless explicitly disclosed on the source order).",
            "Trip: \(tripLabel)",
            "Reference FX: 1 CNY = \(String(format: "%.4f", safeRate)) \(currency)",
            String(repeating: "-", count: 64),
        ]

        for entry in entries {
            let entryCurrency = entry.currency
            let totalOrigMinor = entry.totalWithFeeMinor
            let feeFen = entry.foreignCardFeeCNYFen
            if entryCurrency == "CNY" {
                totalGrossCNYFen += entry.amountMinor
                totalFeeCNYFen += feeFen
            }

            let origMajor = LioExpenseCurrencyFormat.majorAmount(minor: totalOrigMinor, currency: entryCurrency)
            let origAmountStr = LioExpenseCurrencyFormat.formatNumeric(major: origMajor, currency: entryCurrency)
            let feeStr = String(format: "%.2f", Double(feeFen) / 100.0)

            let targetMajor: Double
            let fxRefStr: String
            if entryCurrency == currency {
                // Exact native currency preservation: zero FX round-trip drift and zero 100x shrinkage!
                targetMajor = origMajor
                fxRefStr = "1 \(currency)=1 \(currency)"
            } else if entryCurrency == "CNY" {
                targetMajor = origMajor * safeRate
                fxRefStr = String(format: "1 CNY=%.4f %@", safeRate, currency)
            } else {
                throw LioExpenseExportError.unsupportedCurrencyConversion
            }

            let roundedTargetMajor = LioExpenseCurrencyFormat.isZeroDecimal(currency)
                ? targetMajor.rounded()
                : (targetMajor * 100.0).rounded() / 100.0
            totalTargetMajor += roundedTargetMajor
            let convertedStr = LioExpenseCurrencyFormat.formatNumeric(major: roundedTargetMajor, currency: currency)
            let merchantPair = entry.merchantZH.isEmpty ? entry.merchantEN : "\(entry.merchantEN) (\(entry.merchantZH))"
            let comment = [entry.memo, feeFen > 0 ? "Includes 3% foreign-card fee (>¥200)" : nil]
                .compactMap { $0 }
                .filter { !$0.isEmpty }
                .joined(separator: " | ")

            concurRows.append([
                entry.dateISO,
                entry.category.rawValue,
                entry.merchantEN,
                entry.merchantZH,
                entry.paymentRail.rawValue,
                origAmountStr,
                entryCurrency,
                feeStr,
                convertedStr,
                fxRefStr,
                comment,
                "Non-Tax-Invoice Summary",
            ].map(sanitizeCSVCell).joined(separator: ","))

            expensifyRows.append([
                entry.dateISO,
                merchantPair,
                convertedStr,
                currency,
                entry.category.rawValue,
                tripLabel,
                "\(comment) [Non-Tax-Invoice Summary]".trimmingCharacters(in: .whitespaces),
                "Yes",
            ].map(sanitizeCSVCell).joined(separator: ","))

            summaryLines.append("\(entry.dateISO) | \(entry.category.rawValue) | \(merchantPair) | \(entryCurrency) \(origAmountStr) -> \(currency) \(convertedStr)")
        }

        let totalTargetFormatted = "\(currency) \(LioExpenseCurrencyFormat.formatNumeric(major: totalTargetMajor, currency: currency))"
        summaryLines.append(String(repeating: "-", count: 64))
        summaryLines.append("TOTAL (\(entries.count) items): \(totalTargetFormatted) (CNY 3% card fees: ¥\(String(format: "%.2f", Double(totalFeeCNYFen) / 100.0)))")

        let concurCSV = concurRows.joined(separator: "\n") + "\n"
        let expensifyCSV = expensifyRows.joined(separator: "\n") + "\n"
        let summaryText = summaryLines.joined(separator: "\n") + "\n"
        let digest = SHA256.hash(data: Data((concurCSV + expensifyCSV).utf8))
            .map { String(format: "%02x", $0) }
            .joined()

        return LioBusinessExpensePackOutput(
            sku: LioExpenseExportPackFeature.sku,
            priceUSDMinor: LioExpenseExportPackFeature.priceUSDMinor,
            tripLabel: tripLabel,
            targetCurrency: currency,
            fxRateCNYToTarget: safeRate,
            disclaimer: LioExpenseExportPackFeature.nonTaxInvoiceDisclaimerEN,
            itemCount: entries.count,
            totalGrossCNYFen: totalGrossCNYFen,
            totalForeignCardFeeCNYFen: totalFeeCNYFen,
            totalTargetFormatted: totalTargetFormatted,
            concurCSV: concurCSV,
            expensifyCSV: expensifyCSV,
            summaryTextEN: summaryText,
            sha256Hex: digest
        )
    }

    /// Maps strictly confirmed, paid, non-refunded in-app Travel Wallet `LioWalletReceiptRecord` orders into expense items,
    /// preserving each receipt's exact ISO-4217 currency and minor units without mislabeling non-CNY amounts as CNY fen.
    static func lineItems(from receipts: [LioWalletReceiptRecord]) -> [LioExpenseLineItem] {
        let formatter = DateFormatter()
        formatter.calendar = Calendar(identifier: .gregorian)
        formatter.timeZone = TimeZone(identifier: "Asia/Shanghai")
        formatter.dateFormat = "yyyy-MM-dd"
        return receipts.compactMap { receipt in
            guard receipt.isPrivacySafe,
                  receipt.status == .confirmed,
                  receipt.refundedAmountMinor == 0,
                  receipt.grossAmountMinor > 0 else { return nil }
            return LioExpenseLineItem(
                id: receipt.orderID,
                dateISO: formatter.string(from: receipt.issuedAt),
                merchantZH: receipt.sellerName,
                merchantEN: receipt.title,
                category: .misc,
                paymentRail: .hotelOrAirDirect,
                currency: receipt.currency,
                amountMinor: receipt.grossAmountMinor,
                memo: "Go2China Order \(receipt.orderID)"
            )
        }
    }
}

/// Complete 7-language copy for the `$9.99` Go2China In-App Order Business Expense Export Pack.
enum LioExpensePackCopy {
    static func title(_ l: LioLanguage) -> String {
        LioShowCardI18n.text(
            l,
            en: "In-App Order Expense Pack (Concur / Expensify)",
            zh: "站内订单英文报销单（Concur / Expensify）",
            fr: "Pack frais commandes intégrées (Concur / Expensify)",
            ja: "アプリ内注文 英語精算パック（Concur / Expensify）",
            ru: "Отчёт по заказам в приложении (Concur / Expensify)",
            es: "Pack de gastos de pedidos en la app (Concur / Expensify)",
            ko: "앱 내 주문 영문 정산팩 (Concur / Expensify)"
        )
    }

    static func subtitle(_ l: LioLanguage) -> String {
        LioShowCardI18n.text(
            l,
            en: "Exports paid Go2China in-app compliant order receipts to English Concur/Expensify CSV + summary. Does not auto-import personal Alipay or WeChat Pay statements.",
            zh: "仅导出 Go2China 站内已支付合规订单凭证为 Concur / Expensify 英文报销 CSV 与汇总表，不自动读取或导入个人支付宝/微信账单流水。",
            fr: "Exporte uniquement vos commandes payées dans Go2China en CSV Concur/Expensify. N'importe pas automatiquement vos relevés personnels Alipay/WeChat.",
            ja: "Go2Chinaアプリ内の支払済み注文領収書のみを英語Concur/Expensify用CSVに変換します。個人のAlipay・WeChat明細は自動取込しません。",
            ru: "Экспортирует только оплаченные заказы Go2China в CSV Concur/Expensify. Личные выписки Alipay и WeChat Pay автоматически не импортируются.",
            es: "Exporta solo recibos de pedidos pagados dentro de Go2China a CSV Concur/Expensify. No importa automáticamente extractos personales de Alipay o WeChat.",
            ko: "Go2China 앱 내 결제 완료 주문 영수증만 영문 Concur/Expensify CSV로 내보냅니다. 개인 알리페이·위챗페이 거래 내역은 자동 연동되지 않습니다."
        )
    }

    static func disabledNotice(_ l: LioLanguage) -> String {
        LioShowCardI18n.text(
            l,
            en: "$9.99 Business Expense Pack checkout is currently closed in this build (fail-closed). You can preview sanitized exports of your in-app orders below.",
            zh: "$9.99 站内订单商旅报销单付费导出开关当前默认关闭（fail-closed）。您仍可在下方本地预览脱敏后的站内订单报销结构。",
            fr: "L'achat du pack à 9,99 $ est actuellement fermé (fail-closed). Vous pouvez prévisualiser l'export local de vos commandes ci-dessous.",
            ja: "$9.99 精算パックの決済機能は現在オフ（fail-closed）です。下でアプリ内注文のローカルプレビューを確認できます。",
            ru: "Покупка пакета за $9.99 отключена по умолчанию (fail-closed). Локальный предпросмотр заказов доступен ниже.",
            es: "La compra del pack de 9,99 $ está desactivada por defecto (fail-closed). Puedes previsualizar tus pedidos localmente abajo.",
            ko: "$9.99 정산팩 결제는 현재 기본 비활성화(fail-closed) 상태입니다. 아래에서 앱 내 주문 로컬 미리보기를 확인할 수 있습니다."
        )
    }

    static func nonTaxBanner(_ l: LioLanguage) -> String {
        LioShowCardI18n.text(
            l,
            en: "Non-Tax-Invoice Summary · In-app paid Go2China orders only (no personal Alipay/WeChat sync). Missing tax fields display Unknown. Zero PII included.",
            zh: "非税务发票凭证（Non-Tax-Invoice Summary）· 仅导出站内已支付合规订单（不读取个人支付宝/微信流水），缺税费项标注 Unknown，绝不含 PII。",
            fr: "Résumé hors facture fiscale · Commandes Go2China payées uniquement (sans synchro Alipay/WeChat). Taxes manquantes : Unknown. Zéro PII.",
            ja: "非税務発票サマリー · アプリ内支払済み注文のみ対象（個人Alipay/WeChat連携なし）。税額不明は Unknown 表示・個人情報ゼロ。",
            ru: "Не налоговый счёт · Только оплаченные заказы Go2China (без импорта личных выписок Alipay/WeChat). Неизвестный налог — Unknown. Без PII.",
            es: "Resumen sin validez fiscal · Solo pedidos pagados en Go2China (sin importar Alipay/WeChat). Impuestos faltantes: Unknown. Cero PII.",
            ko: "비세무 영수증 요약 · 앱 내 결제 완료 주문 전용(개인 알리페이/위챗 자동 연동 없음). 세액 미표기 시 Unknown 표시 · 개인정보 제로."
        )
    }

    static func addItemCTA(_ l: LioLanguage) -> String {
        LioShowCardI18n.text(l, en: "Add Self-Entered Trip Note (Optional)", zh: "手动补充一条行程费用备注（选填）", fr: "Ajouter une note de dépense manuelle (optionnel)", ja: "手入力の経費メモを追加（任意）", ru: "Добавить заметку о расходе вручную (необязательно)", es: "Añadir nota manual de gasto (opcional)", ko: "수동 경비 메모 추가 (선택)")
    }

    static func generatePackCTA(_ enabled: Bool, _ l: LioLanguage) -> String {
        if enabled {
            return LioShowCardI18n.text(
                l,
                en: "Generate Expense Pack ($9.99)",
                zh: "生成商旅报销单包（$9.99）",
                fr: "Générer le pack ($9,99)",
                ja: "精算パックを作成（$9.99）",
                ru: "Сформировать пакет ($9.99)",
                es: "Generar pack de gastos ($9,99)",
                ko: "경비 정산팩 생성 ($9.99)"
            )
        }
        return LioShowCardI18n.text(
            l,
            en: "Preview Sanitized CSV (Local)",
            zh: "本地预览脱敏 CSV 报销单",
            fr: "Aperçu CSV local sans PII",
            ja: "ローカルCSVプレビューを生成",
            ru: "Локальный предпросмотр CSV",
            es: "Vista previa CSV local",
            ko: "로컬 CSV 미리보기 생성"
        )
    }

    static func piiRejectedMessage(_ l: LioLanguage) -> String {
        LioShowCardI18n.text(
            l,
            en: "Blocked: remove passport numbers, card numbers, CVV, or hotel room numbers before exporting.",
            zh: "已拦截：请移除护照号、银行卡号、安全码或酒店房号后再导出。",
            fr: "Bloqué : supprimez tout numéro de passeport, carte, CVV ou chambre avant l'export.",
            ja: "ブロック：パスポート番号・カード番号・CVV・部屋番号を削除してから書き出してください。",
            ru: "Заблокировано: удалите номер паспорта, карты, CVV или комнаты перед экспортом.",
            es: "Bloqueado: elimina pasaporte, tarjeta, CVV o número de habitación antes de exportar.",
            ko: "차단됨: 여권번호, 카드번호, CVV 또는 객실 번호를 제거한 후 내보내세요."
        )
    }
}

#if os(iOS)
import SwiftUI

/// Interactive `$9.99` Alipay/WeChat -> Concur / Expensify Business Expense Pack view (strictly fail-closed).
struct LioExpenseExportPackView: View {
    let language: LioLanguage
    var isPackEnabled: Bool = LioExpenseExportPackFeature.isEnabled()
    var initialReceipts: [LioWalletReceiptRecord] = []

    @State private var tripLabel = "China Business Trip"
    @State private var entries: [LioExpenseLineItem]
    @State private var merchantZH = ""
    @State private var merchantEN = ""
    @State private var amountCNYText = ""
    @State private var selectedCategory: LioExpenseCategory = .meals
    @State private var selectedRail: LioExpensePaymentRail = .alipayForeignCard
    @State private var generatedPack: LioBusinessExpensePackOutput?
    @State private var errorMessage: String?

    init(
        language: LioLanguage,
        isPackEnabled: Bool = LioExpenseExportPackFeature.isEnabled(),
        initialReceipts: [LioWalletReceiptRecord] = []
    ) {
        self.language = language
        self.isPackEnabled = isPackEnabled
        self.initialReceipts = initialReceipts
        _entries = State(initialValue: LioBusinessExpensePackGenerator.lineItems(from: initialReceipts))
    }

    var body: some View {
        ScrollView {
            VStack(alignment: .leading, spacing: LioTheme.Spacing.md) {
                if !isPackEnabled {
                    Text(LioExpensePackCopy.disabledNotice(language))
                        .font(.caption.weight(.semibold))
                        .foregroundStyle(LioTheme.gold)
                        .fixedSize(horizontal: false, vertical: true)
                        .padding(LioTheme.Spacing.sm)
                        .frame(maxWidth: .infinity, alignment: .leading)
                        .lioCard(RoundedRectangle(cornerRadius: LioTheme.Radius.card, style: .continuous))
                        .accessibilityIdentifier("lio.expense-pack.disabled-banner")
                }

                Text(LioExpensePackCopy.nonTaxBanner(language))
                    .font(.caption)
                    .foregroundStyle(LioTheme.inkSecondary)
                    .fixedSize(horizontal: false, vertical: true)
                    .padding(LioTheme.Spacing.sm)
                    .frame(maxWidth: .infinity, alignment: .leading)
                    .lioCard(RoundedRectangle(cornerRadius: LioTheme.Radius.card, style: .continuous))
                    .accessibilityIdentifier("lio.expense-pack.disclaimer")

                addEntryCard
                entriesListCard
                if let errorMessage {
                    Text(errorMessage)
                        .font(.caption.weight(.semibold))
                        .foregroundStyle(LioTheme.vermilion)
                        .fixedSize(horizontal: false, vertical: true)
                }
                generateSection
            }
            .padding(LioTheme.Spacing.md)
            .frame(maxWidth: .infinity, alignment: .leading)
        }
        .foregroundStyle(LioTheme.ink)
        .tint(LioTheme.vermilion)
        .lioPageCanvas()
        .lioNavigationBarBackground()
        .navigationTitle(LioExpensePackCopy.title(language))
        .navigationBarTitleDisplayMode(.inline)
    }

    private var addEntryCard: some View {
        VStack(alignment: .leading, spacing: LioTheme.Spacing.sm) {
            Text(LioExpensePackCopy.subtitle(language))
                .font(.caption)
                .foregroundStyle(LioTheme.inkSecondary)
                .fixedSize(horizontal: false, vertical: true)

            TextField("Trip label (e.g. Shanghai Client Visit)", text: $tripLabel)
                .textFieldStyle(.roundedBorder)
                .accessibilityIdentifier("lio.expense-pack.trip-label")

            TextField("Merchant EN (e.g. DiDi Ride / Din Tai Fung)", text: $merchantEN)
                .textFieldStyle(.roundedBorder)
                .accessibilityIdentifier("lio.expense-pack.merchant-en")

            HStack(spacing: LioTheme.Spacing.xs) {
                TextField("商户中文名", text: $merchantZH)
                    .textFieldStyle(.roundedBorder)
                TextField("¥ CNY", text: $amountCNYText)
                    .keyboardType(.decimalPad)
                    .textFieldStyle(.roundedBorder)
                    .frame(maxWidth: 110)
                    .accessibilityIdentifier("lio.expense-pack.amount")
            }

            HStack(spacing: LioTheme.Spacing.xs) {
                Picker("Category", selection: $selectedCategory) {
                    ForEach(LioExpenseCategory.allCases) { cat in
                        Text(cat.rawValue).tag(cat)
                    }
                }
                .pickerStyle(.menu)
                Spacer()
                Picker("Rail", selection: $selectedRail) {
                    ForEach(LioExpensePaymentRail.allCases) { rail in
                        Text(rail.label(language)).tag(rail)
                    }
                }
                .pickerStyle(.menu)
            }

            Button {
                addEntry()
            } label: {
                Label(LioExpensePackCopy.addItemCTA(language), systemImage: "plus.circle")
                    .frame(maxWidth: .infinity, minHeight: 44)
            }
            .buttonStyle(LioSecondaryButtonStyle())
            .accessibilityIdentifier("lio.expense-pack.add")
        }
        .padding(LioTheme.Spacing.md)
        .frame(maxWidth: .infinity, alignment: .leading)
        .lioCard(RoundedRectangle(cornerRadius: LioTheme.Radius.card, style: .continuous))
    }

    @ViewBuilder
    private var entriesListCard: some View {
        if !entries.isEmpty {
            VStack(alignment: .leading, spacing: LioTheme.Spacing.xs) {
                ForEach(entries) { entry in
                    HStack {
                        VStack(alignment: .leading, spacing: 2) {
                            Text("\(entry.merchantEN) · \(entry.category.rawValue)")
                                .font(.footnote.weight(.semibold))
                            Text("\(entry.dateISO) · \(entry.paymentRail.label(language))")
                                .font(.caption2)
                                .foregroundStyle(LioTheme.inkSecondary)
                        }
                        Spacer()
                        VStack(alignment: .trailing, spacing: 2) {
                            Text(LioExpenseCurrencyFormat.formatMinor(entry.amountMinor, currency: entry.currency))
                                .font(.footnote.weight(.semibold).monospacedDigit())
                            if entry.foreignCardFeeCNYFen > 0 {
                                Text("+\(LioForeignCardFeeCalculator.formatCNY(fen: entry.foreignCardFeeCNYFen)) (3%)")
                                    .font(.caption2.monospacedDigit())
                                    .foregroundStyle(LioTheme.vermilion)
                            }
                        }
                    }
                    .padding(LioTheme.Spacing.xs)
                    .background(LioTheme.surfaceSunken, in: RoundedRectangle(cornerRadius: LioTheme.Radius.small))
                }
            }
            .padding(LioTheme.Spacing.md)
            .frame(maxWidth: .infinity, alignment: .leading)
            .lioCard(RoundedRectangle(cornerRadius: LioTheme.Radius.card, style: .continuous))
        }
    }

    private var generateSection: some View {
        VStack(alignment: .leading, spacing: LioTheme.Spacing.sm) {
            Button {
                do {
                    generatedPack = try LioBusinessExpensePackGenerator.generate(
                        tripLabel: tripLabel,
                        entries: entries,
                        requireFeatureEnabled: false,
                        featureEnabled: isPackEnabled
                    )
                    errorMessage = nil
                } catch LioExpenseExportError.forbiddenPIIDetected {
                    errorMessage = LioExpensePackCopy.piiRejectedMessage(language)
                    generatedPack = nil
                } catch {
                    errorMessage = LioExpensePackCopy.addItemCTA(language)
                    generatedPack = nil
                }
            } label: {
                Label(LioExpensePackCopy.generatePackCTA(isPackEnabled, language), systemImage: "doc.plaintext")
                    .frame(maxWidth: .infinity, minHeight: 44)
            }
            .buttonStyle(LioPrimaryButtonStyle())
            .disabled(entries.isEmpty)
            .accessibilityIdentifier("lio.expense-pack.generate")

            if let pack = generatedPack {
                VStack(alignment: .leading, spacing: LioTheme.Spacing.xs) {
                    Text(pack.summaryTextEN)
                        .font(.caption.monospaced())
                        .foregroundStyle(LioTheme.ink)
                        .textSelection(.enabled)
                        .padding(LioTheme.Spacing.xs)
                        .background(LioTheme.surfaceSunken, in: RoundedRectangle(cornerRadius: LioTheme.Radius.small))

                    if isPackEnabled {
                        HStack(spacing: LioTheme.Spacing.xs) {
                            ShareLink(item: pack.concurCSV) {
                                Label("Concur CSV", systemImage: "square.and.arrow.up")
                                    .frame(maxWidth: .infinity, minHeight: 44)
                            }
                            .buttonStyle(LioSecondaryButtonStyle())
                            .accessibilityIdentifier("lio.expense-pack.share-concur")

                            ShareLink(item: pack.expensifyCSV) {
                                Label("Expensify CSV", systemImage: "square.and.arrow.up")
                                    .frame(maxWidth: .infinity, minHeight: 44)
                            }
                            .buttonStyle(LioSecondaryButtonStyle())
                            .accessibilityIdentifier("lio.expense-pack.share-expensify")
                        }
                    }
                }
                .padding(LioTheme.Spacing.md)
                .frame(maxWidth: .infinity, alignment: .leading)
                .lioCard(RoundedRectangle(cornerRadius: LioTheme.Radius.card, style: .continuous))
            }
        }
    }

    private func addEntry() {
        guard let amount = Double(amountCNYText.replacingOccurrences(of: ",", with: ".")),
              let minor = LioExpenseCurrencyFormat.minorUnits(major: amount, currency: "CNY") else {
            return
        }
        let formatter = DateFormatter()
        formatter.calendar = Calendar(identifier: .gregorian)
        formatter.timeZone = TimeZone(identifier: "Asia/Shanghai")
        formatter.dateFormat = "yyyy-MM-dd"
        let item = LioExpenseLineItem(
            dateISO: formatter.string(from: .now),
            merchantZH: merchantZH.trimmingCharacters(in: .whitespacesAndNewlines),
            merchantEN: merchantEN.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty ? "China Merchant" : merchantEN.trimmingCharacters(in: .whitespacesAndNewlines),
            category: selectedCategory,
            paymentRail: selectedRail,
            currency: "CNY",
            amountMinor: minor
        )
        do {
            try item.validateZeroPII()
            entries.append(item)
            merchantZH = ""
            merchantEN = ""
            amountCNYText = ""
            errorMessage = nil
        } catch {
            errorMessage = LioExpensePackCopy.piiRejectedMessage(language)
        }
    }
}
#endif
