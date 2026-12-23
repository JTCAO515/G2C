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
                    Text(LioShopCopy.detectedBarcodesTitle(language))
                        .font(.subheadline.weight(.semibold))
                    ForEach(primaryAsset.detectedBarcodes, id: \.self) { code in
                        Text(code)
                            .font(.callout.monospaced())
                            .textSelection(.enabled)
                    }
                }
            } else {
                Text(LioShopCopy.noBarcodeFound(language))
                .font(.footnote)
                .foregroundStyle(LioTheme.inkSecondary)
            }
        }
    }

    private var ocrLinesSection: some View {
        VStack(alignment: .leading, spacing: LioTheme.Spacing.xs) {
            HStack {
                Text(LioShopCopy.detectedTextLinesTitle(language))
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
                                ? LioShopCopy.rescanText(language)
                                : LioShopCopy.scanSelection(language),
                            systemImage: "text.viewfinder"
                        )
                        .font(.caption.weight(.semibold))
                    }
                }
                .disabled(isScanningOCR)
                .accessibilityIdentifier("lio.scan.shop.ocr-rescan")
            }

            if draft.ocrLines.isEmpty {
                Text(LioShopCopy.noTextLinesDetected(language))
                .font(.footnote)
                .foregroundStyle(LioTheme.inkSecondary)
            } else {
                Text(LioShopCopy.tapOCRLineHint(language))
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
                                Text(LioShopCopy.applied(language))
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
                Text(LioShopCopy.itemCategory(language))
                    .font(.subheadline.weight(.semibold))
                Spacer()
                Picker(LioShopCopy.itemCategory(language), selection: $draft.spec.category) {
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
            Text(LioShopCopy.storeQuoteCNY(language))
                .font(.subheadline.weight(.semibold))
            TextField(
                LioShopCopy.storeQuotePlaceholder(language),
                text: $quotedPriceText
            )
            .keyboardType(.decimalPad)
            .padding(LioTheme.Spacing.sm)
            .background(LioTheme.surfaceSunken, in: RoundedRectangle(cornerRadius: LioTheme.Radius.small))
            .accessibilityIdentifier("lio.scan.shop.price")

            HStack {
                Text(LioShopCopy.referenceCurrency(language))
                    .font(.caption)
                    .foregroundStyle(LioTheme.inkSecondary)
                Spacer()
                Picker(LioShopCopy.referenceCurrency(language), selection: $draft.spec.displayCurrency) {
                    ForEach(LioCurrencyRates.Currency.allCases.filter { $0 != .cny }, id: \.self) { currency in
                        Text("\(currency.flag) \(currency.rawValue)").tag(currency)
                    }
                }
                .accessibilityIdentifier("lio.scan.shop.currency")
            }

            if let converted = draft.spec.formattedConvertedQuote(quotedPriceCNY: quotedPriceCNY, using: currencyRates),
               let currencyRates {
                Text(LioShopCopy.convertedQuote(converted, date: currencyRates.date, language: language))
                .font(.footnote.monospacedDigit())
                .foregroundStyle(LioTheme.inkSecondary)
                .accessibilityIdentifier("lio.scan.shop.converted")
            } else if quotedPriceCNY != nil && currencyRates == nil {
                Text(LioShopCopy.noOfflineRates(language))
                .font(.caption)
                .foregroundStyle(LioTheme.inkSecondary)
            }
        }
    }

    private var keywordsSection: some View {
        VStack(alignment: .leading, spacing: LioTheme.Spacing.xs) {
            Text(LioShopCopy.chineseSearchPhrases(language))
                .font(.subheadline.weight(.semibold))
            Text(LioShopKeywords.usageHint(language))
                .font(.caption)
                .foregroundStyle(LioTheme.inkSecondary)
                .fixedSize(horizontal: false, vertical: true)

            if keywords.isEmpty {
                Text(LioShopCopy.emptyKeywordsHint(language))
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
                                    ? LioShopCopy.copied(language)
                                    : LioShopCopy.copy(language),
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
            LioShopCopy.notesPlaceholder(language),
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
            Text(LioShopCopy.referenceSectionTitle(language))
                .font(.subheadline.weight(.semibold))
            Text(LioShopCopy.referenceSectionHint(language))
            .font(.caption)
            .foregroundStyle(LioTheme.inkSecondary)
            .fixedSize(horizontal: false, vertical: true)

            HStack(spacing: LioTheme.Spacing.xs) {
                comparisonThumb(
                    data: primaryAsset.jpegData,
                    label: LioShopCopy.inStoreLabel(language)
                )
                comparisonThumb(
                    data: draft.referenceImageData,
                    label: LioShopCopy.referenceLabel(language)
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
                            ? LioShopCopy.addReferenceScreenshot(language)
                            : LioShopCopy.changeScreenshot(language),
                        systemImage: "photo.badge.plus"
                    )
                }
                .buttonStyle(LioSecondaryButtonStyle(fullWidth: false))
                .accessibilityIdentifier("lio.scan.shop.reference-pick")

                if draft.referenceImageData != nil {
                    Button(LioShopCopy.remove(language)) {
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
                LioShopCopy.referencePricePlaceholder(language),
                text: $draft.spec.referencePriceText
            )
            .keyboardType(.decimalPad)
            .padding(LioTheme.Spacing.sm)
            .background(LioTheme.surfaceSunken, in: RoundedRectangle(cornerRadius: LioTheme.Radius.small))
            .accessibilityIdentifier("lio.scan.shop.reference-price")
        }
    }

    private func comparisonThumb(data: Data?, label: String) -> some View {
        LioShopComparisonThumb(data: data, label: label, language: language)
    }

    private var specChecklistSection: some View {
        VStack(alignment: .leading, spacing: LioTheme.Spacing.xs) {
            Text(LioShopCopy.specChecklistTitle(language))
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
            Text(LioShopCopy.termsAndTimingTitle(language))
                .font(.subheadline.weight(.semibold))

            triStateRow(
                label: LioShopCopy.taxIncluded(language),
                selection: $draft.spec.taxIncluded
            )
            triStateRow(
                label: LioShopCopy.internationalWarranty(language),
                selection: $draft.spec.internationalWarranty
            )
            triStateRow(
                label: LioShopCopy.officialInvoice(language),
                selection: $draft.spec.officialInvoiceAvailable
            )

            HStack {
                Text(LioShopCopy.departureDateReadOnly(language))
                    .font(.caption)
                    .foregroundStyle(LioTheme.inkSecondary)
                Spacer()
                Text(departureDay?.description ?? LioShopCopy.notSet(language))
                    .font(.caption.monospacedDigit())
                    .foregroundStyle(LioTheme.ink)
            }
            .accessibilityIdentifier("lio.scan.shop.departure-date")

            Toggle(
                LioShopCopy.checkArrivalToggle(language),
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
                    LioShopCopy.estimatedArrival(language),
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
                Text(LioShopCopy.objectiveCheckpoints(language))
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
                LioShopCopy.showInquiryCard(language),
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
                        referenceError = LioShopCopy.referenceLoadError(language)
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
                    referenceError = LioShopCopy.referenceLoadError(language)
                }
            }
        }
    }
}

/// Decodes thumbnail previews off the main thread and caches them across unrelated form edits.
private struct LioShopComparisonThumb: View {
    let data: Data?
    let label: String
    let language: LioLanguage
    @State private var decoded: UIImage?

    var body: some View {
        VStack(spacing: 4) {
            Group {
                if data != nil, let image = decoded {
                    Image(uiImage: image)
                        .resizable()
                        .scaledToFit()
                } else {
                    VStack(spacing: 4) {
                        Image(systemName: "photo")
                            .foregroundStyle(LioTheme.inkSecondary)
                        Text(LioShopCopy.noneSelected(language))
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
        .task(id: data) {
            decoded = nil
            guard let data else { return }
            let image = await LioAsyncImageDecode.decode(data, maxPixelSize: 720)
            guard !Task.isCancelled else { return }
            decoded = image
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
            content: LioShopInquiryCard.content(
                spec: spec,
                quotedPriceCNY: quotedPriceCNY,
                barcodes: barcodes,
                language: language
            ),
            title: LioShopCopy.inquirySheetTitle(language),
            identifierPrefix: "lio.scan.shop.card"
        ) {
            VStack(alignment: .leading, spacing: LioTheme.Spacing.xs) {
                Button {
                    openFaceToFace()
                } label: {
                    Label(
                        LioShopCopy.openFaceToFace(language),
                        systemImage: "person.2.wave.2"
                    )
                    .frame(maxWidth: .infinity)
                }
                .buttonStyle(LioSecondaryButtonStyle())
                .accessibilityIdentifier("lio.scan.shop.open-face-to-face")

                if faceToFaceUnavailable {
                    Text(LioShopCopy.faceToFaceUnavailable(language))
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
