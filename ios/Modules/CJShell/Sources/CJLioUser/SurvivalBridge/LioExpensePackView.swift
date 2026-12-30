#if os(iOS)
import SwiftUI

/// Native 8-language English business travel expense pack builder & exporter (SAP Concur / Expensify).
///
/// Compliance & privacy invariants:
/// - Fail-closed commercial gate (`isPackEnabled` defaults to `LioSurvivalBridgeFeature.isExpensePackEnabled()`, off).
/// - Strict Apple 3.1.1 isolation: zero web pricing, web URLs, or off-app steering on iOS.
/// - Never reads or writes global preference storage.
/// - Sanitized Concur / Expensify CSV files are written strictly to a `.completeFileProtection`,
///   backup-excluded temporary folder and deleted automatically on exit, clear, or regenerate.
public struct LioExpensePackView: View {
    public let language: LioLanguage
    public var isPackEnabled: Bool
    private let fileExporter: LioSurvivalExpenseFileExporter

    @State private var tripTitle: String = "China Business Trip"
    @State private var targetCurrency: String = "USD"
    @State private var fxRateText: String = "0.1389"
    @State private var dateISO: String
    @State private var merchantEN: String = ""
    @State private var merchantZH: String = ""
    @State private var amountCNYText: String = ""
    @State private var cityText: String = ""
    @State private var fxNoteText: String = ""
    @State private var memoText: String = ""
    @State private var selectedKind: LioTravelExpenseKind = .dining
    @State private var selectedPayment: LioTravelExpensePaymentMethod = .alipay
    @State private var selectedInvoice: LioTravelInvoiceCategory = .eFapiao
    @State private var foreignCardFeeApplied: Bool = true

    @State private var records: [LioTravelExpenseRecord] = []
    @State private var generatedBundle: LioTravelExpenseBundle?
    @State private var concurFileURL: URL?
    @State private var expensifyFileURL: URL?
    @State private var errorNotice: String?

    public init(
        language: LioLanguage,
        isPackEnabled: Bool = LioSurvivalBridgeFeature.isExpensePackEnabled(),
        initialRecords: [LioTravelExpenseRecord] = [],
        fileExporter: LioSurvivalExpenseFileExporter = LioSurvivalExpenseFileExporter()
    ) {
        self.language = language
        self.isPackEnabled = isPackEnabled
        self.fileExporter = fileExporter
        let today = LioCachedFormatters.isoDayShanghai.withFormatter { $0.string(from: Date()) }
        _dateISO = State(initialValue: today)
        _records = State(initialValue: initialRecords)
    }

    public var body: some View {
        ScrollView {
            VStack(alignment: .leading, spacing: LioTheme.Spacing.md) {
                if !isPackEnabled {
                    failClosedBanner
                }
                nonTaxComplianceBanner
                tripSettingsCard
                addRecordCard
                if !records.isEmpty {
                    recordsListCard
                }
                if let errorNotice {
                    Text(errorNotice)
                        .font(.footnote.weight(.semibold))
                        .foregroundStyle(LioTheme.vermilion)
                        .fixedSize(horizontal: false, vertical: true)
                        .padding(LioTheme.Spacing.sm)
                        .frame(maxWidth: .infinity, alignment: .leading)
                        .lioCard(RoundedRectangle(cornerRadius: LioTheme.Radius.small, style: .continuous))
                        .accessibilityIdentifier("lio.survival.expense.error")
                }
                exportActionsCard
            }
            .padding(LioTheme.Spacing.md)
            .frame(maxWidth: .infinity, alignment: .leading)
        }
        .foregroundStyle(LioTheme.ink)
        .tint(LioTheme.vermilion)
        .lioPageCanvas()
        .lioNavigationBarBackground()
        .navigationTitle(LioSurvivalBridgeCopy.expensePackTitle(language))
        .navigationBarTitleDisplayMode(.inline)
        .onDisappear {
            cleanupTempFiles()
        }
    }

    private var failClosedBanner: some View {
        HStack(alignment: .top, spacing: LioTheme.Spacing.xs) {
            Image(systemName: "lock.shield")
                .foregroundStyle(LioTheme.gold)
                .accessibilityHidden(true)
            Text(LioSurvivalBridgeCopy.expensePackFailClosedBanner(language))
                .font(.caption.weight(.semibold))
                .foregroundStyle(LioTheme.gold)
                .fixedSize(horizontal: false, vertical: true)
        }
        .padding(LioTheme.Spacing.sm)
        .frame(maxWidth: .infinity, alignment: .leading)
        .lioCard(RoundedRectangle(cornerRadius: LioTheme.Radius.card, style: .continuous))
        .accessibilityIdentifier("lio.survival.expense.fail-closed-banner")
    }

    private var nonTaxComplianceBanner: some View {
        HStack(alignment: .top, spacing: LioTheme.Spacing.xs) {
            Image(systemName: "checkmark.shield")
                .foregroundStyle(LioTheme.jade)
                .accessibilityHidden(true)
            Text(LioSurvivalBridgeCopy.expensePackNonTaxBanner(language))
                .font(.caption)
                .foregroundStyle(LioTheme.inkSecondary)
                .fixedSize(horizontal: false, vertical: true)
        }
        .padding(LioTheme.Spacing.sm)
        .frame(maxWidth: .infinity, alignment: .leading)
        .lioCard(RoundedRectangle(cornerRadius: LioTheme.Radius.card, style: .continuous))
        .accessibilityIdentifier("lio.survival.expense.compliance-banner")
    }

    private var tripSettingsCard: some View {
        VStack(alignment: .leading, spacing: LioTheme.Spacing.sm) {
            Text(
                language.pick(
                    en: "Trip & Settlement Currency",
                    zh: "行程标签与报销结算币种",
                    fr: "Voyage et devise de remboursement",
                    ja: "出張ラベル・精算通貨",
                    ru: "Поездка и валюта отчёта",
                    es: "Viaje y divisa de reembolso",
                    ko: "출장 라벨 및 정산 통화",
                    de: "Reise & Abrechnungswährung"
                )
            )
            .font(.headline)
            .fixedSize(horizontal: false, vertical: true)

            TextField(
                language.pick(
                    en: "Trip label (e.g. Shanghai Client Visit)",
                    zh: "行程标签（如：上海客户拜访）",
                    fr: "Nom du voyage (ex. Visite Shanghai)",
                    ja: "出張名（例：上海クライアント訪問）",
                    ru: "Название поездки (напр. Шанхай)",
                    es: "Etiqueta de viaje (ej. Visita Shanghái)",
                    ko: "출장 라벨 (예: 상하이 고객 방문)",
                    de: "Reisetitel (z. B. Kundenbesuch Shanghai)"
                ),
                text: $tripTitle
            )
            .textFieldStyle(.roundedBorder)
            .accessibilityIdentifier("lio.survival.expense.trip-title")

            ViewThatFits(in: .horizontal) {
                HStack(spacing: LioTheme.Spacing.sm) {
                    currencyPicker
                    fxRateField
                }
                VStack(alignment: .leading, spacing: LioTheme.Spacing.xs) {
                    currencyPicker
                    fxRateField
                }
            }
        }
        .padding(LioTheme.Spacing.md)
        .frame(maxWidth: .infinity, alignment: .leading)
        .lioCard(RoundedRectangle(cornerRadius: LioTheme.Radius.card, style: .continuous))
    }

    private var currencyPicker: some View {
        Picker(
            language.pick(
                en: "Currency",
                zh: "结算币种",
                fr: "Devise",
                ja: "精算通貨",
                ru: "Валюта",
                es: "Divisa",
                ko: "통화",
                de: "Währung"
            ),
            selection: $targetCurrency
        ) {
            ForEach(LioSurvivalExpensePackEngine.supportedTargetCurrencies, id: \.self) { code in
                Text(code).tag(code)
            }
        }
        .pickerStyle(.menu)
        .frame(minWidth: 44, minHeight: 44)
        .accessibilityIdentifier("lio.survival.expense.currency")
    }

    private var fxRateField: some View {
        TextField(
            language.pick(
                en: "Ref FX (1 CNY -> \(targetCurrency))",
                zh: "参考汇率（1 CNY -> \(targetCurrency)）",
                fr: "Taux réf. (1 CNY -> \(targetCurrency))",
                ja: "参考為替（1 CNY -> \(targetCurrency)）",
                ru: "Курс (1 CNY -> \(targetCurrency))",
                es: "Cambio ref. (1 CNY -> \(targetCurrency))",
                ko: "참고 환율 (1 CNY -> \(targetCurrency))",
                de: "Ref.-Kurs (1 CNY -> \(targetCurrency))"
            ),
            text: $fxRateText
        )
        .keyboardType(.decimalPad)
        .textFieldStyle(.roundedBorder)
        .accessibilityIdentifier("lio.survival.expense.fx-rate")
    }

    private var addRecordCard: some View {
        VStack(alignment: .leading, spacing: LioTheme.Spacing.sm) {
            Text(
                language.pick(
                    en: "Add Bilingual Expense Entry",
                    zh: "添加中英对照商旅费用条目",
                    fr: "Ajouter une dépense bilingue",
                    ja: "中英対照の経費明細を追加",
                    ru: "Добавить запись о расходе",
                    es: "Añadir gasto bilingüe",
                    ko: "중영 대조 경비 항목 추가",
                    de: "Zweisprachigen Spesenposten hinzufügen"
                )
            )
            .font(.headline)
            .fixedSize(horizontal: false, vertical: true)

            HStack(spacing: LioTheme.Spacing.xs) {
                TextField("YYYY-MM-DD", text: $dateISO)
                    .textFieldStyle(.roundedBorder)
                    .accessibilityIdentifier("lio.survival.expense.date")
                TextField("¥ CNY", text: $amountCNYText)
                    .keyboardType(.decimalPad)
                    .textFieldStyle(.roundedBorder)
                    .frame(maxWidth: 120)
                    .accessibilityIdentifier("lio.survival.expense.amount")
            }

            TextField(
                language.pick(
                    en: "Merchant EN (required, e.g. DiDi Ride)",
                    zh: "商户英文名（必填，如 DiDi Ride）",
                    fr: "Commerçant EN (requis, ex. DiDi Ride)",
                    ja: "店舗英語名（必須・例：DiDi Ride）",
                    ru: "Продавец EN (обязательно, напр. DiDi Ride)",
                    es: "Comercio EN (obligatorio, ej. DiDi Ride)",
                    ko: "가맹점 영문명 (필수, 예: DiDi Ride)",
                    de: "Händler EN (Pflicht, z. B. DiDi Ride)"
                ),
                text: $merchantEN
            )
            .textFieldStyle(.roundedBorder)
            .accessibilityIdentifier("lio.survival.expense.merchant-en")

            HStack(spacing: LioTheme.Spacing.xs) {
                TextField(
                    language.pick(
                        en: "Merchant ZH (e.g. 滴滴出行)",
                        zh: "商户中文名（如：滴滴出行）",
                        fr: "Commerçant ZH (ex. 滴滴出行)",
                        ja: "店舗中国語名（例：滴滴出行）",
                        ru: "Продавец ZH (напр. 滴滴出行)",
                        es: "Comercio ZH (ej. 滴滴出行)",
                        ko: "가맹점 중문명 (예: 滴滴出行)",
                        de: "Händler ZH (z. B. 滴滴出行)"
                    ),
                    text: $merchantZH
                )
                .textFieldStyle(.roundedBorder)

                TextField(
                    language.pick(
                        en: "City",
                        zh: "城市",
                        fr: "Ville",
                        ja: "都市",
                        ru: "Город",
                        es: "Ciudad",
                        ko: "도시",
                        de: "Stadt"
                    ),
                    text: $cityText
                )
                .textFieldStyle(.roundedBorder)
                .frame(maxWidth: 120)
            }

            ViewThatFits(in: .horizontal) {
                HStack(spacing: LioTheme.Spacing.xs) {
                    kindPicker
                    paymentPicker
                }
                VStack(alignment: .leading, spacing: LioTheme.Spacing.xs) {
                    kindPicker
                    paymentPicker
                }
            }

            Picker(
                language.pick(
                    en: "Fapiao / Voucher Type",
                    zh: "发票类别标注",
                    fr: "Type de facture",
                    ja: "発票区分",
                    ru: "Категория счёта",
                    es: "Tipo de factura",
                    ko: "영수증 유형",
                    de: "Belegkategorie"
                ),
                selection: $selectedInvoice
            ) {
                ForEach(LioTravelInvoiceCategory.allCases) { inv in
                    Text(inv.label(language)).tag(inv)
                }
            }
            .pickerStyle(.menu)
            .frame(minHeight: 44, alignment: .leading)
            .accessibilityIdentifier("lio.survival.expense.invoice-type")

            TextField(
                language.pick(
                    en: "FX / currency note (optional, no ID/card)",
                    zh: "参考汇率/币种备注（选填，勿填证件或卡号）",
                    fr: "Note taux / devise (optionnel, sans PII)",
                    ja: "為替・通貨メモ（任意・個人情報不可）",
                    ru: "Заметка о курсе (необязательно, без PII)",
                    es: "Nota de cambio/divisa (opcional, sin datos)",
                    ko: "환율·통화 메모 (선택 · 개인정보 금지)",
                    de: "Kurs-/Währungsnotiz (optional, ohne Ausweisdaten)"
                ),
                text: $fxNoteText
            )
            .textFieldStyle(.roundedBorder)
            .accessibilityIdentifier("lio.survival.expense.fx-note")

            TextField(
                language.pick(
                    en: "Business memo (optional)",
                    zh: "商务用途备注（选填）",
                    fr: "Note professionnelle (optionnel)",
                    ja: "用途メモ（任意）",
                    ru: "Комментарий (необязательно)",
                    es: "Nota de negocio (opcional)",
                    ko: "출장 용도 메모 (선택)",
                    de: "Geschäftsnotiz (optional)"
                ),
                text: $memoText
            )
            .textFieldStyle(.roundedBorder)
            .accessibilityIdentifier("lio.survival.expense.memo")

            Toggle(isOn: $foreignCardFeeApplied) {
                Text(
                    language.pick(
                        en: "Auto-calc 3% foreign-card fee (> ¥200 on Alipay/WeChat)",
                        zh: "自动计入外卡单笔超 ¥200 的 3% 手续费（支付宝/微信）",
                        fr: "Calcul auto frais 3 % carte étrangère (> 200 ¥)",
                        ja: "海外カード200元超の3%手数料を自動計上",
                        ru: "Учитывать комиссию 3 % (> 200 ¥ в Alipay/WeChat)",
                        es: "Calcular comisión del 3 % (> 200 ¥ en Alipay/WeChat)",
                        ko: "알리페이·위챗 200위안 초과 3% 수수료 자동 계산",
                        de: "3 % Auslandskartengebühr (> 200 ¥) automatisch einrechnen"
                    )
                )
                .font(.caption)
                .fixedSize(horizontal: false, vertical: true)
            }
            .frame(minHeight: 44)

            Button {
                addRecord()
            } label: {
                Label(
                    language.pick(
                        en: "Add Expense Entry",
                        zh: "添加到报销清单",
                        fr: "Ajouter à la liste",
                        ja: "経費リストに追加",
                        ru: "Добавить в список",
                        es: "Añadir al listado",
                        ko: "정산 목록에 추가",
                        de: "Zur Liste hinzufügen"
                    ),
                    systemImage: "plus.circle.fill"
                )
                .frame(maxWidth: .infinity, minHeight: 44)
            }
            .buttonStyle(LioSecondaryButtonStyle())
            .accessibilityIdentifier("lio.survival.expense.add-entry")
        }
        .padding(LioTheme.Spacing.md)
        .frame(maxWidth: .infinity, alignment: .leading)
        .lioCard(RoundedRectangle(cornerRadius: LioTheme.Radius.card, style: .continuous))
    }

    private var kindPicker: some View {
        Picker(
            language.pick(en: "Category", zh: "费用类别", fr: "Catégorie", ja: "費目", ru: "Категория", es: "Categoría", ko: "항목", de: "Kategorie"),
            selection: $selectedKind
        ) {
            ForEach(LioTravelExpenseKind.allCases) { kind in
                Text(kind.label(language)).tag(kind)
            }
        }
        .pickerStyle(.menu)
        .frame(minWidth: 44, minHeight: 44)
    }

    private var paymentPicker: some View {
        Picker(
            language.pick(en: "Method", zh: "支付渠道", fr: "Moyen", ja: "決済手段", ru: "Оплата", es: "Pago", ko: "결제 수단", de: "Zahlung"),
            selection: $selectedPayment
        ) {
            ForEach(LioTravelExpensePaymentMethod.allCases) { method in
                Text(method.label(language)).tag(method)
            }
        }
        .pickerStyle(.menu)
        .frame(minWidth: 44, minHeight: 44)
    }

    private var recordsListCard: some View {
        VStack(alignment: .leading, spacing: LioTheme.Spacing.xs) {
            Text(LioSurvivalBridgeCopy.expenseItemsCount(records.count, language))
                .font(.subheadline.weight(.semibold))
                .foregroundStyle(LioTheme.ink)
                .fixedSize(horizontal: false, vertical: true)

            ForEach(records) { item in
                HStack(alignment: .top, spacing: LioTheme.Spacing.xs) {
                    VStack(alignment: .leading, spacing: 2) {
                        Text(item.merchantZH.isEmpty ? item.merchantEN : "\(item.merchantEN) · \(item.merchantZH)")
                            .font(.footnote.weight(.semibold))
                            .fixedSize(horizontal: false, vertical: true)
                        Text("\(item.dateISO) · \(item.kind.label(language)) · \(item.invoiceCategory.label(language))")
                            .font(.caption2)
                            .foregroundStyle(LioTheme.inkSecondary)
                            .fixedSize(horizontal: false, vertical: true)
                    }
                    Spacer()
                    VStack(alignment: .trailing, spacing: 2) {
                        Text(String(format: "¥%.2f", Double(item.amountCNYFen) / 100.0))
                            .font(.footnote.weight(.semibold).monospacedDigit())
                        if item.foreignCardFeeCNYFen > 0 {
                            Text(String(format: "+¥%.2f (3%%)", Double(item.foreignCardFeeCNYFen) / 100.0))
                                .font(.caption2.monospacedDigit())
                                .foregroundStyle(LioTheme.vermilion)
                        }
                    }
                    Button(role: .destructive) {
                        records.removeAll { $0.id == item.id }
                        cleanupTempFiles()
                        generatedBundle = nil
                    } label: {
                        Image(systemName: "trash")
                            .frame(minWidth: 44, minHeight: 44)
                    }
                    .buttonStyle(.plain)
                    .foregroundStyle(LioTheme.vermilion)
                    .accessibilityLabel(
                        language.pick(
                            en: "Remove entry",
                            zh: "删除该条目",
                            fr: "Supprimer cette dépense",
                            ja: "この明細を削除",
                            ru: "Удалить запись",
                            es: "Eliminar gasto",
                            ko: "항목 삭제",
                            de: "Eintrag entfernen"
                        )
                    )
                }
                .padding(LioTheme.Spacing.xs)
                .background(LioTheme.surfaceSunken, in: RoundedRectangle(cornerRadius: LioTheme.Radius.small, style: .continuous))
            }
        }
        .padding(LioTheme.Spacing.md)
        .frame(maxWidth: .infinity, alignment: .leading)
        .lioCard(RoundedRectangle(cornerRadius: LioTheme.Radius.card, style: .continuous))
    }

    private var exportActionsCard: some View {
        VStack(alignment: .leading, spacing: LioTheme.Spacing.sm) {
            Button {
                generateSanitizedBundle()
            } label: {
                Label(
                    language.pick(
                        en: "Generate Sanitized Concur / Expensify CSV",
                        zh: "生成脱敏 Concur / Expensify 报销单",
                        fr: "Générer le CSV Concur / Expensify sans PII",
                        ja: "脱敏 Concur / Expensify CSV を作成",
                        ru: "Создать очищенный CSV Concur / Expensify",
                        es: "Generar CSV Concur / Expensify sin PII",
                        ko: "개인정보 제거 Concur / Expensify CSV 생성",
                        de: "Bereinigte Concur- / Expensify-CSV erstellen"
                    ),
                    systemImage: "doc.badge.gearshape"
                )
                .frame(maxWidth: .infinity, minHeight: 44)
            }
            .buttonStyle(LioPrimaryButtonStyle())
            .disabled(records.isEmpty)
            .accessibilityIdentifier("lio.survival.expense.generate")

            if let bundle = generatedBundle {
                VStack(alignment: .leading, spacing: LioTheme.Spacing.xs) {
                    Text("\(bundle.totalTargetFormatted) · \(LioSurvivalBridgeCopy.expenseItemsCount(bundle.entryCount, language))")
                        .font(.subheadline.weight(.bold).monospacedDigit())
                        .foregroundStyle(LioTheme.jade)
                        .fixedSize(horizontal: false, vertical: true)

                    Text(bundle.concurCSV)
                        .font(.caption2.monospaced())
                        .foregroundStyle(LioTheme.ink)
                        .textSelection(.enabled)
                        .fixedSize(horizontal: false, vertical: true)
                        .padding(LioTheme.Spacing.xs)
                        .frame(maxWidth: .infinity, alignment: .leading)
                        .background(LioTheme.surfaceSunken, in: RoundedRectangle(cornerRadius: LioTheme.Radius.small, style: .continuous))

                    if let concurFileURL, let expensifyFileURL {
                        ViewThatFits(in: .horizontal) {
                            HStack(spacing: LioTheme.Spacing.xs) {
                                shareConcurButton(concurFileURL)
                                shareExpensifyButton(expensifyFileURL)
                            }
                            VStack(spacing: LioTheme.Spacing.xs) {
                                shareConcurButton(concurFileURL)
                                shareExpensifyButton(expensifyFileURL)
                            }
                        }
                    }

                    Button {
                        cleanupTempFiles()
                        generatedBundle = nil
                    } label: {
                        Label(
                            language.pick(
                                en: "Wipe Temporary Export Files Now",
                                zh: "立即清理临时导出文件",
                                fr: "Effacer les fichiers temporaires maintenant",
                                ja: "一時出力ファイルを今すぐ削除",
                                ru: "Удалить временные файлы сейчас",
                                es: "Borrar archivos temporales ahora",
                                ko: "임시 내보내기 파일 지금 삭제",
                                de: "Temporäre Exportdateien jetzt löschen"
                            ),
                            systemImage: "trash.slash"
                        )
                        .frame(maxWidth: .infinity, minHeight: 44)
                    }
                    .buttonStyle(LioSecondaryButtonStyle())
                    .accessibilityIdentifier("lio.survival.expense.wipe-temp")
                }
            }
        }
        .padding(LioTheme.Spacing.md)
        .frame(maxWidth: .infinity, alignment: .leading)
        .lioCard(RoundedRectangle(cornerRadius: LioTheme.Radius.card, style: .continuous))
    }

    private func shareConcurButton(_ url: URL) -> some View {
        ShareLink(item: url) {
            Label("Concur CSV", systemImage: "square.and.arrow.up")
                .frame(maxWidth: .infinity, minHeight: 44)
                .minimumScaleFactor(0.85)
        }
        .buttonStyle(LioSecondaryButtonStyle())
        .accessibilityIdentifier("lio.survival.expense.share-concur")
    }

    private func shareExpensifyButton(_ url: URL) -> some View {
        ShareLink(item: url) {
            Label("Expensify CSV", systemImage: "square.and.arrow.up")
                .frame(maxWidth: .infinity, minHeight: 44)
                .minimumScaleFactor(0.85)
        }
        .buttonStyle(LioSecondaryButtonStyle())
        .accessibilityIdentifier("lio.survival.expense.share-expensify")
    }

    private func addRecord() {
        let cleanEN = merchantEN.trimmingCharacters(in: .whitespacesAndNewlines)
        guard let majorCNY = LioSourcingNumberParser.parseNonNegativeDecimal(amountCNYText),
              majorCNY > 0,
              let fen = LioExpenseCurrencyFormat.minorUnits(major: majorCNY, currency: "CNY"),
              !cleanEN.isEmpty else {
            errorNotice = language.pick(
                en: "Enter an English merchant name and a valid CNY amount.",
                zh: "请填写商户英文名与有效的人民币金额。",
                fr: "Saisis un nom de commerçant en anglais et un montant CNY valide.",
                ja: "店舗英語名と有効な人民元金額を入力してください。",
                ru: "Укажи название продавца на английском и корректную сумму в юанях.",
                es: "Introduce el comercio en inglés y un importe válido en CNY.",
                ko: "영문 가맹점명과 올바른 위안화 금액을 입력하세요.",
                de: "Gib einen englischen Händlernamen und einen gültigen CNY-Betrag ein."
            )
            return
        }
        let parsedRate = LioSourcingNumberParser.parseNonNegativeDecimal(fxRateText) ?? 0.1389
        let candidate = LioTravelExpenseRecord(
            dateISO: dateISO,
            merchantZH: merchantZH,
            merchantEN: cleanEN,
            kind: selectedKind,
            paymentMethod: selectedPayment,
            amountCNYFen: fen,
            fxRateCNYToTarget: parsedRate > 0 ? parsedRate : 0.1389,
            targetCurrency: targetCurrency,
            foreignCardFeeApplied: foreignCardFeeApplied,
            city: cityText,
            invoiceCategory: selectedInvoice,
            fxReferenceNote: fxNoteText,
            memo: memoText
        )
        do {
            try candidate.validate()
            records.append(candidate)
            merchantEN = ""
            merchantZH = ""
            amountCNYText = ""
            fxNoteText = ""
            memoText = ""
            errorNotice = nil
            cleanupTempFiles()
            generatedBundle = nil
        } catch LioTravelExpensePackError.forbiddenPIIDetected {
            errorNotice = LioSurvivalBridgeCopy.piiBlockedNotice(language)
        } catch LioTravelExpensePackError.invalidDate {
            errorNotice = language.pick(
                en: "Use a valid YYYY-MM-DD date.",
                zh: "请填写有效的 YYYY-MM-DD 日期。",
                fr: "Utilise une date valide YYYY-MM-DD.",
                ja: "有効な YYYY-MM-DD 日付を入力してください。",
                ru: "Укажи корректную дату YYYY-MM-DD.",
                es: "Usa una fecha válida YYYY-MM-DD.",
                ko: "올바른 YYYY-MM-DD 날짜를 입력하세요.",
                de: "Bitte gib ein gültiges Datum (YYYY-MM-DD) ein."
            )
        } catch {
            errorNotice = LioSurvivalBridgeCopy.piiBlockedNotice(language)
        }
    }

    private func generateSanitizedBundle() {
        cleanupTempFiles()
        do {
            let bundle = try LioSurvivalExpensePackEngine.generate(
                tripTitle: tripTitle,
                entries: records,
                targetCurrency: targetCurrency,
                requireFeatureEnabled: false,
                featureEnabled: isPackEnabled
            )
            let cURL = try fileExporter.writeProtectedCSV(bundle.concurCSV, fileName: "Go2China-Concur-Expense.csv")
            let eURL = try fileExporter.writeProtectedCSV(bundle.expensifyCSV, fileName: "Go2China-Expensify-Expense.csv")
            generatedBundle = bundle
            concurFileURL = cURL
            expensifyFileURL = eURL
            errorNotice = nil
        } catch LioTravelExpensePackError.forbiddenPIIDetected {
            errorNotice = LioSurvivalBridgeCopy.piiBlockedNotice(language)
            generatedBundle = nil
        } catch {
            errorNotice = language.pick(
                en: "Unable to create temporary export file. Unlock this device and try again.",
                zh: "暂时无法创建加密临时导出文件，请解锁设备后重试。",
                fr: "Impossible de créer le fichier temporaire protégé. Déverrouille l’appareil et réessaie.",
                ja: "一時出力ファイルを作成できませんでした。端末のロックを解除して再試行してください。",
                ru: "Не удалось создать защищённый временный файл. Разблокируй устройство и повтори.",
                es: "No se pudo crear el archivo temporal protegido. Desbloquea el teléfono e inténtalo de nuevo.",
                ko: "보호된 임시 파일을 만들 수 없습니다. 기기 잠금을 해제하고 다시 시도하세요.",
                de: "Geschützte Temporärdatei konnte nicht erstellt werden. Entsperre das Gerät und versuche es erneut."
            )
            generatedBundle = nil
        }
    }

    private func cleanupTempFiles() {
        concurFileURL = nil
        expensifyFileURL = nil
        fileExporter.cleanupTemporaryExports()
    }
}
#endif
