#if os(iOS)
import SwiftUI

/// Native 8-language English business travel expense pack builder & exporter (SAP Concur / Expensify).
///
/// Compliance & privacy invariants:
/// - Fail-closed commercial gate (`isPackEnabled` defaults to `LioSurvivalBridgeFeature.isExpensePackEnabled()`, off).
/// - When `isPackEnabled == false`, strictly forbids writing CSV export files or displaying `ShareLink`
///   (in-memory sanitized preview only).
/// - Strict Apple 3.1.1 isolation: zero web pricing, web URLs, unconfigured StoreKit SKUs, or off-app steering on iOS.
/// - Never reads or writes global preference storage.
/// - Sanitized Concur / Expensify CSV files are written strictly to a `.completeFileProtection`,
///   `0o600`, backup-excluded temporary folder and deleted automatically on exit, error, clear, or regenerate.
public struct LioExpensePackView: View {
    public let language: LioLanguage
    public var isPackEnabled: Bool
    @State private var fileExporter: LioSurvivalExpenseFileExporter

    @State private var tripTitle: String
    @State private var targetCurrency: String = "USD"
    @State private var fxRateText: String = LioSurvivalExpensePackEngine.defaultReferenceFXRateText(for: "USD")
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
        fileExporter: LioSurvivalExpenseFileExporter? = nil
    ) {
        self.language = language
        self.isPackEnabled = isPackEnabled
        _fileExporter = State(initialValue: fileExporter ?? LioSurvivalExpenseFileExporter())
        let today = LioCachedFormatters.isoDayShanghai.withFormatter { $0.string(from: Date()) }
        _tripTitle = State(initialValue: LioSurvivalBridgeCopy.defaultTripTitle(language))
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
        .onChange(of: targetCurrency) { _, newCurrency in
            fxRateText = LioSurvivalExpensePackEngine.defaultReferenceFXRateText(for: newCurrency)
            cleanupTempFiles()
            generatedBundle = nil
        }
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

            ViewThatFits(in: .horizontal) {
                HStack(spacing: LioTheme.Spacing.xs) {
                    dateField
                    amountField
                }
                VStack(alignment: .leading, spacing: LioTheme.Spacing.xs) {
                    dateField
                    amountField
                }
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

            ViewThatFits(in: .horizontal) {
                HStack(spacing: LioTheme.Spacing.xs) {
                    merchantZHField
                    cityField
                }
                VStack(alignment: .leading, spacing: LioTheme.Spacing.xs) {
                    merchantZHField
                    cityField
                }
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

    private var dateField: some View {
        TextField("YYYY-MM-DD", text: $dateISO)
            .textFieldStyle(.roundedBorder)
            .accessibilityIdentifier("lio.survival.expense.date")
    }

    private var amountField: some View {
        TextField("¥ CNY", text: $amountCNYText)
            .keyboardType(.decimalPad)
            .textFieldStyle(.roundedBorder)
            .accessibilityIdentifier("lio.survival.expense.amount")
    }

    private var merchantZHField: some View {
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
    }

    private var cityField: some View {
        TextField(
            language.pick(en: "City", zh: "城市", fr: "Ville", ja: "都市", ru: "Город", es: "Ciudad", ko: "도시", de: "Stadt"),
            text: $cityText
        )
        .textFieldStyle(.roundedBorder)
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
                ViewThatFits(in: .horizontal) {
                    HStack(alignment: .top, spacing: LioTheme.Spacing.xs) {
                        recordDetailsBlock(for: item)
                        Spacer(minLength: LioTheme.Spacing.xs)
                        recordAmountsBlock(for: item, alignment: .trailing)
                        recordDeleteButton(for: item)
                    }
                    VStack(alignment: .leading, spacing: LioTheme.Spacing.xs) {
                        recordDetailsBlock(for: item)
                        HStack(alignment: .center, spacing: LioTheme.Spacing.xs) {
                            recordAmountsBlock(for: item, alignment: .leading)
                            Spacer(minLength: LioTheme.Spacing.xs)
                            recordDeleteButton(for: item)
                        }
                    }
                }
                .padding(LioTheme.Spacing.xs)
                .frame(maxWidth: .infinity, alignment: .leading)
                .background(LioTheme.surfaceSunken, in: RoundedRectangle(cornerRadius: LioTheme.Radius.small, style: .continuous))
            }
        }
        .padding(LioTheme.Spacing.md)
        .frame(maxWidth: .infinity, alignment: .leading)
        .lioCard(RoundedRectangle(cornerRadius: LioTheme.Radius.card, style: .continuous))
    }

    private func recordDetailsBlock(for item: LioTravelExpenseRecord) -> some View {
        VStack(alignment: .leading, spacing: 2) {
            Text(item.merchantZH.isEmpty ? item.merchantEN : "\(item.merchantEN) · \(item.merchantZH)")
                .font(.footnote.weight(.semibold))
                .fixedSize(horizontal: false, vertical: true)
            Text("\(item.dateISO) · \(item.kind.label(language)) · \(item.invoiceCategory.label(language))")
                .font(.caption2)
                .foregroundStyle(LioTheme.inkSecondary)
                .fixedSize(horizontal: false, vertical: true)
            Text("\(item.targetCurrency) @ \(String(format: "%.4f", item.fxRateCNYToTarget))")
                .font(.caption2.monospacedDigit())
                .foregroundStyle(LioTheme.inkSecondary)
                .fixedSize(horizontal: false, vertical: true)
        }
    }

    private func recordAmountsBlock(for item: LioTravelExpenseRecord, alignment: HorizontalAlignment) -> some View {
        VStack(alignment: alignment, spacing: 2) {
            Text(String(format: "¥%.2f", Double(item.amountCNYFen) / 100.0))
                .font(.footnote.weight(.semibold).monospacedDigit())
                .fixedSize(horizontal: false, vertical: true)
            if item.foreignCardFeeCNYFen > 0 {
                Text(String(format: "+¥%.2f (3%%)", Double(item.foreignCardFeeCNYFen) / 100.0))
                    .font(.caption2.monospacedDigit())
                    .foregroundStyle(LioTheme.vermilion)
                    .fixedSize(horizontal: false, vertical: true)
            }
        }
    }

    private func recordDeleteButton(for item: LioTravelExpenseRecord) -> some View {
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

    private var exportActionsCard: some View {
        VStack(alignment: .leading, spacing: LioTheme.Spacing.sm) {
            Button {
                generateSanitizedBundle()
            } label: {
                Label(
                    isPackEnabled
                        ? language.pick(
                            en: "Generate Sanitized Concur / Expensify CSV",
                            zh: "生成脱敏 Concur / Expensify 报销单",
                            fr: "Générer le CSV Concur / Expensify sans PII",
                            ja: "脱敏 Concur / Expensify CSV を作成",
                            ru: "Создать очищенный CSV Concur / Expensify",
                            es: "Generar CSV Concur / Expensify sin PII",
                            ko: "개인정보 제거 Concur / Expensify CSV 생성",
                            de: "Bereinigte Concur- / Expensify-CSV erstellen"
                        )
                        : language.pick(
                            en: "Preview Sanitized CSV (Local Only)",
                            zh: "仅本地预览脱敏 CSV（不写文件）",
                            fr: "Aperçu CSV local sans écriture",
                            ja: "ローカルCSVプレビュー（書出なし）",
                            ru: "Локальный предпросмотр CSV (без файла)",
                            es: "Vista previa CSV local (sin archivo)",
                            ko: "로컬 CSV 미리보기 (파일 미저장)",
                            de: "Lokale CSV-Vorschau (ohne Dateiausgabe)"
                        ),
                    systemImage: isPackEnabled ? "doc.badge.gearshape" : "eye"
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

                    if isPackEnabled, let concurFileURL, let expensifyFileURL {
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

    private func localizedMessage(for error: Error) -> String {
        if let packError = error as? LioTravelExpensePackError {
            switch packError {
            case .forbiddenPIIDetected:
                return LioSurvivalBridgeCopy.piiBlockedNotice(language)
            case .forbiddenIOSSteering:
                return language.pick(
                    en: "Blocked: remove web-checkout links or fee-comparison phrases.",
                    zh: "已拦截：请移除外部网页支付链接或费用引导内容。",
                    fr: "Bloqué : supprime les liens de paiement web ou mentions externes.",
                    ja: "ブロック：外部Web決済リンクや誘導文言を削除してください。",
                    ru: "Заблокировано: удали ссылки на веб-оплату или внешние призывы.",
                    es: "Bloqueado: elimina enlaces de pago web o menciones externas.",
                    ko: "차단됨: 외부 웹 결제 링크나 유도 문구를 삭제하세요.",
                    de: "Blockiert: Entferne Web-Zahlungslinks oder externe Kaufhinweise."
                )
            case .invalidDate:
                return language.pick(
                    en: "Use a valid YYYY-MM-DD date.",
                    zh: "请填写有效的 YYYY-MM-DD 日期。",
                    fr: "Utilise une date valide YYYY-MM-DD.",
                    ja: "有効な YYYY-MM-DD 日付を入力してください。",
                    ru: "Укажи корректную дату YYYY-MM-DD.",
                    es: "Usa una fecha válida YYYY-MM-DD.",
                    ko: "올바른 YYYY-MM-DD 날짜를 입력하세요.",
                    de: "Bitte gib ein gültiges Datum (YYYY-MM-DD) ein."
                )
            case .invalidAmount:
                return language.pick(
                    en: "Enter an English merchant name and a valid CNY amount.",
                    zh: "请填写商户英文名与有效的人民币金额。",
                    fr: "Saisis un nom de commerçant en anglais et un montant CNY valide.",
                    ja: "店舗英語名と有効な人民元金額を入力してください。",
                    ru: "Укажи название продавца на английском и корректную сумму в юанях.",
                    es: "Introduce el comercio en inglés y un importe válido en CNY.",
                    ko: "영문 가맹점명과 올바른 위안화 금액을 입력하세요.",
                    de: "Gib einen englischen Händlernamen und einen gültigen CNY-Betrag ein."
                )
            case .invalidFXRate:
                return language.pick(
                    en: "Enter a valid positive reference FX rate (1 CNY -> \(targetCurrency)).",
                    zh: "请填写有效的正数参考汇率（1 CNY 兑换 \(targetCurrency)）。",
                    fr: "Saisis un taux de change positif valide (1 CNY -> \(targetCurrency)).",
                    ja: "有効な正の参考為替レート（1 CNY -> \(targetCurrency)）を入力してください。",
                    ru: "Укажи положительный справочный курс (1 CNY -> \(targetCurrency)).",
                    es: "Introduce un tipo de cambio positivo válido (1 CNY -> \(targetCurrency)).",
                    ko: "유효한 양수 참고 환율(1 CNY -> \(targetCurrency))을 입력하세요.",
                    de: "Gib einen gültigen positiven Referenzkurs ein (1 CNY -> \(targetCurrency))."
                )
            case .currencyMismatch:
                return language.pick(
                    en: "All entries in one export must match the selected settlement currency (\(targetCurrency)).",
                    zh: "同一份报销单中的所有条目必须与当前结算币种（\(targetCurrency)）一致。",
                    fr: "Toutes les dépenses doivent utiliser la devise sélectionnée (\(targetCurrency)).",
                    ja: "同一パック内の全明細は選択した精算通貨（\(targetCurrency)）と一致させてください。",
                    ru: "Все записи в одном отчёте должны совпадать с выбранной валютой (\(targetCurrency)).",
                    es: "Todos los gastos deben coincidir con la divisa seleccionada (\(targetCurrency)).",
                    ko: "한 정산팩의 모든 항목은 선택한 정산 통화(\(targetCurrency))와 일치해야 합니다.",
                    de: "Alle Einträge müssen mit der gewählten Abrechnungswährung (\(targetCurrency)) übereinstimmen."
                )
            case .emptyEntries:
                return language.pick(
                    en: "Enter a trip title and add at least one expense entry.",
                    zh: "请填写行程标签并至少添加一笔报销记录。",
                    fr: "Saisis un titre de voyage et ajoute au moins une dépense.",
                    ja: "出張ラベルを入力し、経費明細を1件以上追加してください。",
                    ru: "Укажи название поездки и добавь хотя бы одну запись.",
                    es: "Introduce un título de viaje y añade al menos un gasto.",
                    ko: "출장 라벨을 입력하고 경비 항목을 1건 이상 추가하세요.",
                    de: "Gib einen Reisetitel ein und füge mindestens einen Posten hinzu."
                )
            case .packDisabled:
                return LioSurvivalBridgeCopy.expensePackFailClosedBanner(language)
            case .invalidExportFileName, .exportPathViolation:
                return language.pick(
                    en: "Blocked unsafe temporary export path.",
                    zh: "已拦截不安全的临时导出文件路径。",
                    fr: "Chemin d’export temporaire non autorisé.",
                    ja: "安全でない一時出力パスをブロックしました。",
                    ru: "Небезопасный путь временного файла заблокирован.",
                    es: "Se bloqueó una ruta de exportación temporal no segura.",
                    ko: "안전하지 않은 임시 내보내기 경로가 차단되었습니다.",
                    de: "Unsicherer temporärer Exportpfad wurde blockiert."
                )
            }
        }
        return language.pick(
            en: "Unable to create protected temporary export file. Unlock this device and try again.",
            zh: "暂时无法创建加密临时导出文件，请解锁设备后重试。",
            fr: "Impossible de créer le fichier temporaire protégé. Déverrouille l’appareil et réessaie.",
            ja: "保護された一時出力ファイルを作成できませんでした。端末のロックを解除して再試行してください。",
            ru: "Не удалось создать защищённый временный файл. Разблокируй устройство и повтори.",
            es: "No se pudo crear el archivo temporal protegido. Desbloquea el teléfono e inténtalo de nuevo.",
            ko: "보호된 임시 파일을 만들 수 없습니다. 기기 잠금을 해제하고 다시 시도하세요.",
            de: "Geschützte Temporärdatei konnte nicht erstellt werden. Entsperre das Gerät und versuche es erneut."
        )
    }

    private func addRecord() {
        let cleanEN = merchantEN.trimmingCharacters(in: .whitespacesAndNewlines)
        guard let majorCNY = LioSourcingNumberParser.parseNonNegativeDecimal(amountCNYText),
              majorCNY > 0,
              let fen = LioExpenseCurrencyFormat.minorUnits(major: majorCNY, currency: "CNY"),
              !cleanEN.isEmpty else {
            errorNotice = localizedMessage(for: LioTravelExpensePackError.invalidAmount)
            return
        }
        guard let parsedRate = LioSourcingNumberParser.parseNonNegativeDecimal(fxRateText),
              parsedRate.isFinite, parsedRate > 0 else {
            errorNotice = localizedMessage(for: LioTravelExpensePackError.invalidFXRate)
            return
        }
        let candidate = LioTravelExpenseRecord(
            dateISO: dateISO,
            merchantZH: merchantZH,
            merchantEN: cleanEN,
            kind: selectedKind,
            paymentMethod: selectedPayment,
            amountCNYFen: fen,
            fxRateCNYToTarget: parsedRate,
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
        } catch {
            errorNotice = localizedMessage(for: error)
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
            if isPackEnabled {
                let cURL = try fileExporter.writeProtectedCSV(bundle.concurCSV, fileName: "Go2China-Concur-Expense.csv")
                let eURL = try fileExporter.writeProtectedCSV(bundle.expensifyCSV, fileName: "Go2China-Expensify-Expense.csv")
                concurFileURL = cURL
                expensifyFileURL = eURL
            }
            generatedBundle = bundle
            errorNotice = nil
        } catch {
            cleanupTempFiles()
            generatedBundle = nil
            errorNotice = localizedMessage(for: error)
        }
    }

    private func cleanupTempFiles() {
        concurFileURL = nil
        expensifyFileURL = nil
        fileExporter.cleanupTemporaryExports()
    }
}
#endif
