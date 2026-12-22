#if os(iOS)
import PhotosUI
import SwiftUI
import UIKit

/// Local-only Shop comparison workspace mounted inside `LioScanView.shopWorkspace`.
/// Compliance:
/// - Zero third-party shopping/comparison/image-search API calls or automatic external redirects.
/// - Optional 2nd screenshot is picked via `PhotosPicker`, displayed on device only, and never uploaded.
/// - No authenticity verdicts or appraisals; missing specs are never marked as the same item.
struct LioShopCompareView: View {
    let language: LioLanguage
    let primaryAsset: LioScanAsset
    let crop: LioScanCrop?
    @Binding var quotedPriceText: String
    @Binding var noteText: String
    @Binding var draft: LioShopDraft
    let currencyRates: LioCurrencyRates?
    let departureDay: LioArrivalDay?
    let isCurrent: @MainActor () -> Bool
    let allowsAIProcessing: Bool
    let isScanningOCR: Bool
    let onRescanOCR: () -> Void
    let onShowInquiryCard: () -> Void

    @State private var referencePickerPresented = false
    @State private var referencePickerItem: PhotosPickerItem?
    @State private var referenceAdoptionID: UUID?
    @State private var referenceError: String?
    @State private var copiedKeyword: String?

    private var quotedPriceCNY: Decimal? {
        LioMenuSubtotal.parseCNYPrice(quotedPriceText)
    }

    private var outcome: LioShopCompareOutcome {
        LioShopCompareOutcome.evaluate(
            draft.spec,
            quotedPriceCNY: quotedPriceCNY,
            departureDay: departureDay
        )
    }

    private var keywords: [String] {
        LioShopKeywords.generate(from: draft.spec, barcodes: primaryAsset.detectedBarcodes)
    }

    var body: some View {
        VStack(alignment: .leading, spacing: LioTheme.Spacing.md) {
            if draft.activeSubpanel == .details {
                barcodeSection
                ocrLinesSection
                categoryAndSpecSection
                priceAndCurrencySection
                keywordsSection
                noteSection
            } else {
                referenceScreenshotSection
                specChecklistSection
                termsAndTimingSection
                outcomeCard
                inquiryButton
            }
        }
        .photosPicker(isPresented: $referencePickerPresented, selection: $referencePickerItem, matching: .images)
        .onChange(of: referencePickerItem) { _, item in
            guard let item else { return }
            referencePickerItem = nil
            guard isCurrent(), allowsAIProcessing else { return }
            let request = UUID()
            referenceAdoptionID = request
            referenceError = nil
            Task { await loadReferenceScreenshot(item, request: request) }
        }
        .onChange(of: allowsAIProcessing) { _, allowed in
            if !allowed { retireReferencePicker() }
        }
        .onDisappear {
            referenceAdoptionID = nil
            referencePickerItem = nil
        }
    }

    // MARK: - Details subpanel

    private var barcodeSection: some View {
        Group {
            if !primaryAsset.detectedBarcodes.isEmpty {
                VStack(alignment: .leading, spacing: 4) {
                    Text(language.text("Detected barcodes (on device)", "本机识别到的条码"))
                        .font(.subheadline.weight(.semibold))
                    ForEach(primaryAsset.detectedBarcodes, id: \.self) { code in
                        Text(code)
                            .font(.callout.monospaced())
                            .textSelection(.enabled)
                    }
                }
            } else {
                Text(language.text(
                    "No barcode found on device. You can still enter specs and the store quote below.",
                    "本机未识别到条码，仍可在下方填写规格与店内报价。"
                ))
                .font(.footnote)
                .foregroundStyle(LioTheme.inkSecondary)
            }
        }
    }

    private var ocrLinesSection: some View {
        VStack(alignment: .leading, spacing: LioTheme.Spacing.xs) {
            HStack {
                Text(language.text("Detected text lines (unconfirmed)", "本机识别文字（未确认）"))
                    .font(.subheadline.weight(.semibold))
                Spacer(minLength: 8)
                Button {
                    onRescanOCR()
                } label: {
                    if isScanningOCR {
                        ProgressView().scaleEffect(0.8)
                    } else {
                        Label(
                            crop == nil
                                ? language.text("Rescan text", "重新识字")
                                : language.text("Scan selection", "识别选区"),
                            systemImage: "text.viewfinder"
                        )
                        .font(.caption.weight(.semibold))
                    }
                }
                .disabled(isScanningOCR)
                .accessibilityIdentifier("lio.scan.shop.ocr-rescan")
            }

            if draft.ocrLines.isEmpty {
                Text(language.text(
                    "No text lines detected yet. You can type the specs directly below.",
                    "暂未识别到文字行，可在下方直接输入规格。"
                ))
                .font(.footnote)
                .foregroundStyle(LioTheme.inkSecondary)
            } else {
                Text(language.text(
                    "Tap a line to fill a field, then edit if needed. Recognized text isn’t confirmed automatically.",
                    "点选文字行填入对应规格并按需修正；识别文字不会自动视为已确认。"
                ))
                .font(.caption)
                .foregroundStyle(LioTheme.inkSecondary)

                ForEach(draft.ocrLines) { line in
                    VStack(alignment: .leading, spacing: 6) {
                        HStack(alignment: .top, spacing: 6) {
                            Text(line.text)
                                .font(.footnote)
                                .foregroundStyle(LioTheme.ink)
                                .fixedSize(horizontal: false, vertical: true)
                            Spacer(minLength: 4)
                            if line.isConfirmed {
                                Text(language.text("Applied", "已填入"))
                                    .font(.caption2.weight(.semibold))
                                    .foregroundStyle(LioTheme.jade)
                            }
                        }
                        ScrollView(.horizontal, showsIndicators: false) {
                            HStack(spacing: 6) {
                                ForEach(LioShopSpecKey.allCases) { key in
                                    Button {
                                        draft.applyOCRLine(line, to: key)
                                    } label: {
                                        Text(key.title(language))
                                            .font(.caption2.weight(line.suggestedField == key ? .bold : .regular))
                                            .padding(.horizontal, 8)
                                            .padding(.vertical, 5)
                                            .background(
                                                line.suggestedField == key ? LioTheme.porcelain.opacity(0.14) : LioTheme.surface,
                                                in: Capsule()
                                            )
                                            .overlay {
                                                Capsule().stroke(LioTheme.hairline, lineWidth: 1)
                                            }
                                    }
                                    .buttonStyle(.plain)
                                    .accessibilityIdentifier("lio.scan.shop.ocr-apply.\(line.id).\(key.rawValue)")
                                }
                            }
                        }
                    }
                    .padding(LioTheme.Spacing.xs)
                    .background(LioTheme.surfaceSunken, in: RoundedRectangle(cornerRadius: LioTheme.Radius.small))
                }
            }
        }
    }

    private var categoryAndSpecSection: some View {
        VStack(alignment: .leading, spacing: LioTheme.Spacing.xs) {
            HStack {
                Text(language.text("Item category", "商品类别"))
                    .font(.subheadline.weight(.semibold))
                Spacer()
                Picker(language.text("Item category", "商品类别"), selection: $draft.spec.category) {
                    ForEach(LioShopCategory.allCases) { category in
                        Text(category.title(language)).tag(category)
                    }
                }
                .accessibilityIdentifier("lio.scan.shop.category")
            }

            ForEach(LioShopSpecKey.allCases) { key in
                VStack(alignment: .leading, spacing: 2) {
                    Text(key.title(language))
                        .font(.caption)
                        .foregroundStyle(LioTheme.inkSecondary)
                    TextField(
                        key.placeholder(language),
                        text: Binding(
                            get: { draft.spec.value(for: key) },
                            set: { draft.spec.setValue($0, for: key, trimWhitespace: false) }
                        )
                    )
                    .padding(LioTheme.Spacing.xs)
                    .background(LioTheme.surfaceSunken, in: RoundedRectangle(cornerRadius: LioTheme.Radius.small))
                    .accessibilityIdentifier("lio.scan.shop.spec.\(key.rawValue)")
                }
            }
        }
    }

    private var priceAndCurrencySection: some View {
        VStack(alignment: .leading, spacing: LioTheme.Spacing.xs) {
            Text(language.text("Store quote (CNY)", "店内报价（人民币）"))
                .font(.subheadline.weight(.semibold))
            TextField(
                language.text("Store quote in CNY (e.g. ¥128)", "店内报价（元，如 ¥128）"),
                text: $quotedPriceText
            )
            .keyboardType(.decimalPad)
            .padding(LioTheme.Spacing.sm)
            .background(LioTheme.surfaceSunken, in: RoundedRectangle(cornerRadius: LioTheme.Radius.small))
            .accessibilityIdentifier("lio.scan.shop.price")

            HStack {
                Text(language.text("Reference currency", "折算币种"))
                    .font(.caption)
                    .foregroundStyle(LioTheme.inkSecondary)
                Spacer()
                Picker(language.text("Reference currency", "折算币种"), selection: $draft.spec.displayCurrency) {
                    ForEach(LioCurrencyRates.Currency.allCases.filter { $0 != .cny }, id: \.self) { currency in
                        Text("\(currency.flag) \(currency.rawValue)").tag(currency)
                    }
                }
                .accessibilityIdentifier("lio.scan.shop.currency")
            }

            if let converted = draft.spec.formattedConvertedQuote(quotedPriceCNY: quotedPriceCNY, using: currencyRates),
               let currencyRates {
                Text(language.text(
                    "≈ \(converted) (ECB \(currencyRates.date), reference only)",
                    "≈ \(converted)（参考汇率 \(currencyRates.date)）"
                ))
                .font(.footnote.monospacedDigit())
                .foregroundStyle(LioTheme.inkSecondary)
                .accessibilityIdentifier("lio.scan.shop.converted")
            } else if quotedPriceCNY != nil && currencyRates == nil {
                Text(language.text(
                    "No exchange-rate snapshot loaded offline. Open Currency Converter when online for reference rates.",
                    "当前未加载汇率快照；联网后可在汇率换算工具中查看参考汇率。"
                ))
                .font(.caption)
                .foregroundStyle(LioTheme.inkSecondary)
            }
        }
    }

    private var keywordsSection: some View {
        VStack(alignment: .leading, spacing: LioTheme.Spacing.xs) {
            Text(language.text("Chinese search phrases", "中文检索词"))
                .font(.subheadline.weight(.semibold))
            Text(LioShopKeywords.usageHint(language))
                .font(.caption)
                .foregroundStyle(LioTheme.inkSecondary)
                .fixedSize(horizontal: false, vertical: true)

            if keywords.isEmpty {
                Text(language.text(
                    "Fill in brand, model, or barcode above to build copyable Chinese phrases.",
                    "在上方填入品牌、型号或条码后可生成一键复制的中文检索词。"
                ))
                .font(.footnote)
                .foregroundStyle(LioTheme.inkSecondary)
            } else {
                ForEach(Array(keywords.enumerated()), id: \.element) { index, keyword in
                    HStack(spacing: LioTheme.Spacing.xs) {
                        Text(keyword)
                            .font(.subheadline)
                            .foregroundStyle(LioTheme.ink)
                            .textSelection(.enabled)
                        Spacer(minLength: 8)
                        Button {
                            UIPasteboard.general.string = keyword
                            copiedKeyword = keyword
                        } label: {
                            Label(
                                copiedKeyword == keyword
                                    ? language.text("Copied", "已复制")
                                    : language.text("Copy", "复制"),
                                systemImage: copiedKeyword == keyword ? "checkmark" : "doc.on.doc"
                            )
                            .font(.caption.weight(.semibold))
                        }
                        .buttonStyle(.bordered)
                        .accessibilityIdentifier("lio.scan.shop.keyword-copy.\(index)")
                    }
                    .padding(LioTheme.Spacing.xs)
                    .background(LioTheme.surfaceSunken, in: RoundedRectangle(cornerRadius: LioTheme.Radius.small))
                }
            }
        }
    }

    private var noteSection: some View {
        TextField(
            language.text("Notes (model, size, accessories)", "备注（型号、容量、配件）"),
            text: $noteText,
            axis: .vertical
        )
        .lineLimit(1...3)
        .padding(LioTheme.Spacing.sm)
        .background(LioTheme.surfaceSunken, in: RoundedRectangle(cornerRadius: LioTheme.Radius.small))
        .accessibilityIdentifier("lio.scan.shop.note")
    }

    // MARK: - Compare subpanel

    private var referenceScreenshotSection: some View {
        VStack(alignment: .leading, spacing: LioTheme.Spacing.xs) {
            Text(language.text("Side-by-side reference screenshot", "参考截图对照（仅本机）"))
                .font(.subheadline.weight(.semibold))
            Text(language.text(
                "Pick a 2nd online screenshot to compare locally side by side. It is kept in memory only and never uploaded.",
                "可从相册选取第 2 张线上参考截图进行本机并排对照；仅保存在内存中，绝不自动上传。"
            ))
            .font(.caption)
            .foregroundStyle(LioTheme.inkSecondary)
            .fixedSize(horizontal: false, vertical: true)

            HStack(spacing: LioTheme.Spacing.xs) {
                comparisonThumb(
                    data: primaryAsset.jpegData,
                    label: language.text("In store", "店内拍摄")
                )
                comparisonThumb(
                    data: draft.referenceImageData,
                    label: language.text("Reference", "参考截图")
                )
            }

            HStack(spacing: LioTheme.Spacing.xs) {
                Button {
                    guard isCurrent(), allowsAIProcessing else { return }
                    referenceError = nil
                    referencePickerPresented = true
                } label: {
                    Label(
                        draft.referenceImageData == nil
                            ? language.text("Add reference screenshot", "选择参考截图")
                            : language.text("Change screenshot", "更换参考截图"),
                        systemImage: "photo.badge.plus"
                    )
                }
                .buttonStyle(LioSecondaryButtonStyle(fullWidth: false))
                .accessibilityIdentifier("lio.scan.shop.reference-pick")

                if draft.referenceImageData != nil {
                    Button(language.text("Remove", "移除")) {
                        retireReferencePicker()
                        draft.referenceImageData = nil
                    }
                    .buttonStyle(LioSecondaryButtonStyle(fullWidth: false))
                    .accessibilityIdentifier("lio.scan.shop.reference-clear")
                }
            }

            if let referenceError {
                Text(referenceError)
                    .font(.caption)
                    .foregroundStyle(LioTheme.danger)
            }

            TextField(
                language.text("Reference sample price in CNY (optional)", "参考样本价（元，选填）"),
                text: $draft.spec.referencePriceText
            )
            .keyboardType(.decimalPad)
            .padding(LioTheme.Spacing.sm)
            .background(LioTheme.surfaceSunken, in: RoundedRectangle(cornerRadius: LioTheme.Radius.small))
            .accessibilityIdentifier("lio.scan.shop.reference-price")
        }
    }

    private func comparisonThumb(data: Data?, label: String) -> some View {
        VStack(spacing: 4) {
            Group {
                if let data, let image = UIImage(data: data) {
                    Image(uiImage: image)
                        .resizable()
                        .scaledToFit()
                } else {
                    VStack(spacing: 4) {
                        Image(systemName: "photo")
                            .foregroundStyle(LioTheme.inkSecondary)
                        Text(language.text("None", "未选"))
                            .font(.caption2)
                            .foregroundStyle(LioTheme.inkSecondary)
                    }
                }
            }
            .frame(maxWidth: .infinity)
            .frame(height: 110)
            .background(LioTheme.surfaceSunken, in: RoundedRectangle(cornerRadius: LioTheme.Radius.small))
            .clipShape(RoundedRectangle(cornerRadius: LioTheme.Radius.small))

            Text(label)
                .font(.caption2)
                .foregroundStyle(LioTheme.inkSecondary)
        }
    }

    private var specChecklistSection: some View {
        VStack(alignment: .leading, spacing: LioTheme.Spacing.xs) {
            Text(language.text("Check each spec against screenshot 2", "逐项核对规格"))
                .font(.subheadline.weight(.semibold))
            ForEach(LioShopSpecKey.allCases) { key in
                VStack(alignment: .leading, spacing: 4) {
                    HStack {
                        Text(key.title(language))
                            .font(.caption.weight(.semibold))
                        let current = LioShopKeywords.sanitizeField(draft.spec.value(for: key), maxLength: 64)
                        if !current.isEmpty {
                            Text("· \(current)")
                                .font(.caption)
                                .foregroundStyle(LioTheme.inkSecondary)
                                .lineLimit(1)
                        }
                    }
                    Picker(
                        key.title(language),
                        selection: Binding(
                            get: { draft.spec.match(for: key) },
                            set: { draft.spec.setMatch($0, for: key) }
                        )
                    ) {
                        ForEach(LioShopSpecMatch.allCases) { state in
                            Text(state.title(language)).tag(state)
                        }
                    }
                    .pickerStyle(.segmented)
                    .accessibilityIdentifier("lio.scan.shop.match.\(key.rawValue)")
                }
            }
        }
    }

    private var termsAndTimingSection: some View {
        VStack(alignment: .leading, spacing: LioTheme.Spacing.xs) {
            Text(language.text("Store terms & departure timing", "税费、保修与离境时间"))
                .font(.subheadline.weight(.semibold))

            triStateRow(
                label: language.text("Tax included", "是否含税"),
                selection: $draft.spec.taxIncluded
            )
            triStateRow(
                label: language.text("International warranty", "国际保修"),
                selection: $draft.spec.internationalWarranty
            )
            triStateRow(
                label: language.text("Official invoice", "官方小票 / 发票"),
                selection: $draft.spec.officialInvoiceAvailable
            )

            HStack {
                Text(language.text("Departure date (read-only)", "离境日期（只读）"))
                    .font(.caption)
                    .foregroundStyle(LioTheme.inkSecondary)
                Spacer()
                Text(departureDay?.description ?? language.text("Not set", "未设置"))
                    .font(.caption.monospacedDigit())
                    .foregroundStyle(LioTheme.ink)
            }
            .accessibilityIdentifier("lio.scan.shop.departure-date")

            Toggle(
                language.text("Check an estimated arrival date", "核对预计收货日期"),
                isOn: Binding(
                    get: { draft.spec.estimatedArrivalDay != nil },
                    set: { enabled in
                        if enabled {
                            if draft.spec.estimatedArrivalDay == nil {
                                draft.spec.estimatedArrivalDay = departureDay ?? LioArrivalDay(date: .now)
                            }
                        } else {
                            draft.spec.estimatedArrivalDay = nil
                        }
                    }
                )
            )
            .font(.caption)

            if let arrivalDay = draft.spec.estimatedArrivalDay {
                DatePicker(
                    language.text("Estimated arrival", "预计收货"),
                    selection: Binding(
                        get: { arrivalDay.pickerDate() },
                        set: { draft.spec.estimatedArrivalDay = LioArrivalDay(picked: $0) }
                    ),
                    displayedComponents: .date
                )
                .font(.caption)
                .accessibilityIdentifier("lio.scan.shop.arrival-picker")
            }
        }
    }

    private func triStateRow(label: String, selection: Binding<LioShopTriState>) -> some View {
        HStack {
            Text(label)
                .font(.caption)
                .foregroundStyle(LioTheme.inkSecondary)
            Spacer()
            Picker(label, selection: selection) {
                ForEach(LioShopTriState.allCases) { state in
                    Text(state.title(language)).tag(state)
                }
            }
            .pickerStyle(.menu)
        }
    }

    private var outcomeCard: some View {
        let currentOutcome = outcome
        let accent: Color = {
            switch currentOutcome.verdict {
            case .sameSpecCandidate: LioTheme.jade
            case .similarOnly: LioTheme.gold
            case .insufficientInfo: LioTheme.inkSecondary
            }
        }()
        return VStack(alignment: .leading, spacing: LioTheme.Spacing.xs) {
            Text(currentOutcome.verdictTitle(language))
                .font(.subheadline.weight(.bold))
                .foregroundStyle(accent)
                .accessibilityIdentifier("lio.scan.shop.verdict")
            Text(currentOutcome.verdictSummary(language))
                .font(.footnote)
                .foregroundStyle(LioTheme.ink)
                .fixedSize(horizontal: false, vertical: true)

            if let priceComparison = currentOutcome.priceComparison {
                Divider()
                Text(priceComparison.message(language))
                    .font(.footnote)
                    .foregroundStyle(LioTheme.ink)
                    .fixedSize(horizontal: false, vertical: true)
                    .accessibilityIdentifier("lio.scan.shop.price-diff")
            }

            Divider()
            Text(currentOutcome.departureCheck.message(language))
                .font(.footnote)
                .foregroundStyle(currentOutcome.departureCheck.isTimely ? LioTheme.jade : LioTheme.inkSecondary)
                .fixedSize(horizontal: false, vertical: true)
                .accessibilityIdentifier("lio.scan.shop.departure-check")

            let checkpoints = currentOutcome.authenticityCheckpoints(language)
            if !checkpoints.isEmpty {
                Divider()
                Text(language.text("Objective checkpoints", "客观核对提示"))
                    .font(.caption.weight(.semibold))
                    .foregroundStyle(LioTheme.inkSecondary)
                ForEach(checkpoints, id: \.self) { point in
                    Text("• \(point)")
                        .font(.caption)
                        .foregroundStyle(LioTheme.inkSecondary)
                        .fixedSize(horizontal: false, vertical: true)
                }
            }
        }
        .padding(LioTheme.Spacing.sm)
        .frame(maxWidth: .infinity, alignment: .leading)
        .background(LioTheme.surfaceSunken, in: RoundedRectangle(cornerRadius: LioTheme.Radius.small))
        .accessibilityIdentifier("lio.scan.shop.outcome")
    }

    private var inquiryButton: some View {
        Button {
            onShowInquiryCard()
        } label: {
            Label(
                language.text("Show staff inquiry card", "生成店员询价卡"),
                systemImage: "person.text.rectangle"
            )
            .frame(maxWidth: .infinity)
        }
        .buttonStyle(LioSecondaryButtonStyle())
        .accessibilityIdentifier("lio.scan.shop.inquiry-card")
    }

    // MARK: - Reference screenshot loader (local memory only)

    private func retireReferencePicker() {
        referencePickerPresented = false
        referencePickerItem = nil
        referenceAdoptionID = nil
        referenceError = nil
    }

    private func loadReferenceScreenshot(_ item: PhotosPickerItem, request: UUID) async {
        do {
            guard let raw = try await item.loadTransferable(type: Data.self) else {
                if referenceAdoptionID == request {
                    referenceAdoptionID = nil
                    if isCurrent(), allowsAIProcessing {
                        referenceError = language.text("Couldn’t load that screenshot.", "无法加载该截图，请换一张重试。")
                    }
                }
                return
            }
            let jpeg = try await LioTranslationImageEncoder.jpeg(from: raw)
            guard referenceAdoptionID == request, isCurrent(), allowsAIProcessing else { return }
            referenceAdoptionID = nil
            draft.referenceImageData = jpeg
            referenceError = nil
        } catch {
            if referenceAdoptionID == request {
                referenceAdoptionID = nil
                if isCurrent(), allowsAIProcessing {
                    referenceError = language.text("Couldn’t load that screenshot.", "无法加载该截图，请换一张重试。")
                }
            }
        }
    }
}

/// Large-Chinese staff inquiry sheet reusing `LioShowCardSheet`, with an optional route jump to Face to Face.
struct LioShopInquirySheet: View {
    let language: LioLanguage
    let spec: LioShopItemSpec
    let quotedPriceCNY: Decimal?
    let barcodes: [String]
    var canOpenFaceToFace: @MainActor () -> Bool = { LioFaceToFaceFeature.enabledInBuild }
    var onOpenFaceToFace: (@MainActor () -> Bool)? = nil

    @Environment(\.dismiss) private var dismiss
    @Environment(LioRouter.self) private var router: LioRouter?
    @State private var faceToFaceUnavailable = false

    var body: some View {
        LioShowCardSheet(
            language: language,
            content: LioShopInquiryCard.content(spec: spec, quotedPriceCNY: quotedPriceCNY, barcodes: barcodes),
            title: language.text("Ask store staff", "店员询价卡"),
            identifierPrefix: "lio.scan.shop.card"
        ) {
            VStack(alignment: .leading, spacing: LioTheme.Spacing.xs) {
                Button {
                    openFaceToFace()
                } label: {
                    Label(
                        language.text("Open Face to Face", "跳转面对面翻译"),
                        systemImage: "person.2.wave.2"
                    )
                    .frame(maxWidth: .infinity)
                }
                .buttonStyle(LioSecondaryButtonStyle())
                .accessibilityIdentifier("lio.scan.shop.open-face-to-face")

                if faceToFaceUnavailable {
                    Text(language.text(
                        "Face to Face isn’t available in this build.",
                        "当前版本暂未开启面对面翻译。"
                    ))
                    .font(.caption)
                    .foregroundStyle(LioTheme.inkSecondary)
                }
            }
        }
    }

    private func openFaceToFace() {
        let opened = LioShopFaceToFaceAction.perform(canOpen: canOpenFaceToFace) {
            if let onOpenFaceToFace {
                return onOpenFaceToFace()
            }
            guard let router, let route = LioRoute(tool: .faceToFace) else {
                return false
            }
            return router.open(route)
        }
        guard opened else {
            faceToFaceUnavailable = true
            return
        }
        faceToFaceUnavailable = false
        dismiss()
    }
}
#endif
