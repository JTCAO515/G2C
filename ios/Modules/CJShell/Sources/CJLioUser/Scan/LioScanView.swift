#if os(iOS)
import AVFoundation
import PhotosUI
import SwiftUI
import UIKit

/// Unified Scan view supporting `.askLio`, `.menu`, and `.shop` modes over one shared photo and crop.
struct LioScanView: View {
    let language: LioLanguage
    let dependencies: LioScanDependencies
    @Bindable var session: LioScanSession
    var embedded: Bool = false
    var isCurrent: @MainActor () -> Bool = { true }

    @Environment(\.lioConsent) private var consent
    @Environment(\.openURL) private var openURL
    @State private var photoPickerPresented = false
    @State private var pickerItem: PhotosPickerItem?
    @State private var cameraPresented = false
    @State private var cameraRequest: UUID?
    @State private var adoptionState = LioScanMediaAdoptionState()
    @State private var mediaError: LioScanFailure?
    @State private var sheetState = LioScanSheetState()
    @State private var shopOCRGate = LioShopOCRRequestGate()
    @State private var attemptedShopOCRAssetID: UUID?
    @State private var previewImage: UIImage?
    @State private var previewAssetID: UUID?
    @State private var previewDecodeFailed = false
    @State private var showsGiftWithoutPhoto = false
    @State private var showsTaxRefundSheet = false
    @State private var showsPowerBank3CSheet = false

    init(
        language: LioLanguage,
        session: LioScanSession,
        dependencies: LioScanDependencies,
        embedded: Bool = false,
        isCurrent: @escaping @MainActor () -> Bool = { true }
    ) {
        self.language = language
        self.session = session
        self.dependencies = dependencies
        self.embedded = embedded
        self.isCurrent = isCurrent
    }

    private var modeBinding: Binding<LioScanMode> {
        Binding(
            get: { session.mode },
            set: { session.switchMode(to: $0) }
        )
    }

    var body: some View {
        scanBodyWithLifecycle
            .modifier(LioScanChromeModifier(embedded: embedded, title: LioScanCopy.navigationTitle(language)))
    }

    private var scanBodyWithLifecycle: some View {
        ScrollView {
            VStack(alignment: .leading, spacing: LioTheme.Spacing.md) {
                modePicker
                if let asset = session.asset {
                    previewCard(asset)
                    modeWorkspace(asset)
                    powerBank3CShortcutCard
                } else {
                    captureCard
                    powerBank3CShortcutCard
                    if session.mode == .shop {
                        shopGiftShortcutCard
                        shopTaxRefundShortcutCard
                    }
                }
                if let notice = session.lastNotice ?? mediaError {
                    noticeBanner(notice.message(language), opensSettings: false)
                }
            }
            .padding(LioTheme.Spacing.md)
        }
        .foregroundStyle(LioTheme.ink)
        .tint(LioTheme.vermilion)
        .onAppear {
            refreshPermissionState()
            if !consent.allowsAIProcessing || !isCurrent() {
                revokeAndClear()
            } else {
                ensureShopOCRIfNeeded()
            }
        }
        .onChange(of: consent.allowsAIProcessing) { _, allowed in
            if !allowed { revokeAndClear() }
        }
        .onChange(of: session.mode) { _, nextMode in
            if nextMode == .shop {
                ensureShopOCRIfNeeded()
            } else {
                showsGiftWithoutPhoto = false
            }
        }
        .onChange(of: session.asset?.id) { _, newID in
            shopOCRGate.cancel()
            attemptedShopOCRAssetID = nil
            sheetState.handleAssetChange(newAssetID: newID)
            if newID != nil {
                showsGiftWithoutPhoto = false
            }
            if newID == nil {
                previewImage = nil
                previewAssetID = nil
                previewDecodeFailed = false
            }
            guard newID != nil else { return }
            let lines = session.asset?.recognizedTextLines ?? []
            session.updateDraft(for: .shop) {
                $0.shopDraft.ocrLines = LioShopOCR.classifyLines(lines)
            }
            if !lines.isEmpty {
                attemptedShopOCRAssetID = newID
            }
        }
        .task(id: session.asset?.id) {
            guard let asset = session.asset else {
                previewImage = nil
                previewAssetID = nil
                previewDecodeFailed = false
                return
            }
            if previewAssetID == asset.id, previewImage != nil || previewDecodeFailed { return }
            previewImage = nil
            previewAssetID = nil
            previewDecodeFailed = false
            let assetID = asset.id
            let decoded = await LioAsyncImageDecode.decode(asset.jpegData, maxPixelSize: 1200)
            guard !Task.isCancelled, session.asset?.id == assetID else { return }
            previewImage = decoded
            previewAssetID = assetID
            previewDecodeFailed = (decoded == nil)
        }
        .onDisappear {
            cameraRequest = nil
            if shopOCRGate.isScanning {
                attemptedShopOCRAssetID = nil
            }
            shopOCRGate.cancel()
            adoptionState.cancel()
        }
        .photosPicker(isPresented: $photoPickerPresented, selection: $pickerItem, matching: .images)
        .onChange(of: pickerItem) { _, item in
            guard let item else { return }
            pickerItem = nil
            guard isCurrent(), consent.allowsAIProcessing else { return }
            let request = adoptionState.begin()
            Task { await loadLibraryItem(item, request: request) }
        }
        .sheet(isPresented: $cameraPresented) {
            LioScanCameraPicker(isCurrent: { cameraPresented && isCurrent() && consent.allowsAIProcessing }) { data in
                cameraPresented = false
                guard let data, isCurrent(), consent.allowsAIProcessing else { return }
                let request = adoptionState.begin()
                Task { await adoptImageData(data, source: .camera, request: request) }
            }
            .ignoresSafeArea()
        }
        .sheet(isPresented: $sheetState.showsOrderCard) {
            if case .ready(_, .menu(let reading)) = session.states[.menu] {
                LioShowCardSheet(
                    language: language,
                    content: session.draft(for: .menu).menuOrder.card(in: reading, language: language).showCard,
                    title: LioScanCopy.orderCardTitle(language),
                    identifierPrefix: "lio.scan.menu.card"
                )
            }
        }
        .sheet(isPresented: $sheetState.showsShopInquiryCard) {
            if let asset = session.asset {
                let shop = session.draft(for: .shop)
                LioShopInquirySheet(
                    language: language,
                    spec: shop.shopDraft.spec,
                    quotedPriceCNY: shop.shopQuotedPriceCNY,
                    barcodes: asset.detectedBarcodes,
                    canOpenFaceToFace: dependencies.canOpenFaceToFace
                )
            }
        }
        .sheet(isPresented: $showsTaxRefundSheet) {
            NavigationStack {
                LioTaxRefundCalculatorView(language: language)
                    .toolbar {
                        ToolbarItem(placement: .cancellationAction) {
                            Button(
                                language.pick(
                                    en: "Done",
                                    zh: "完成",
                                    fr: "Terminé",
                                    ja: "完了",
                                    ru: "Готово",
                                    es: "Listo",
                                    ko: "완료",
                                    de: "Fertig"
                                )
                            ) { showsTaxRefundSheet = false }
                        }
                    }
            }
        }
        .sheet(isPresented: $showsPowerBank3CSheet) {
            NavigationStack {
                LioPowerBank3CScannerView(
                    language: language,
                    initialOCRLines: session.asset?.recognizedTextLines ?? []
                )
                .toolbar {
                    ToolbarItem(placement: .cancellationAction) {
                        Button(LioShowCardI18n.text(language, en: "Done", zh: "完成", fr: "Terminé", ja: "完了", ru: "Готово", es: "Listo", ko: "완료", de: "Fertig")) {
                            showsPowerBank3CSheet = false
                        }
                    }
                }
            }
        }
    }

    // MARK: - Mode picker

    private var modePicker: some View {
        Picker(LioScanCopy.modePickerLabel(language), selection: modeBinding) {
            ForEach(LioScanMode.allCases) { mode in
                Text(mode.title(language)).tag(mode)
            }
        }
        .pickerStyle(.segmented)
        .accessibilityIdentifier("lio.scan.mode")
    }

    // MARK: - Pre-capture

    private var captureCard: some View {
        VStack(alignment: .leading, spacing: LioTheme.Spacing.md) {
            Label(session.mode.title(language), systemImage: session.mode.symbolName)
                .font(.headline)
                .foregroundStyle(LioTheme.ink)
            Text(session.mode.preCaptureHint(language))
                .font(.subheadline)
                .foregroundStyle(LioTheme.inkSecondary)
                .fixedSize(horizontal: false, vertical: true)

            if let text = session.permissionState.noticeText(language) {
                noticeBanner(text, opensSettings: session.permissionState.opensSettings)
            }

            captureButtons
        }
        .padding(LioTheme.Spacing.md)
        .frame(maxWidth: .infinity, alignment: .leading)
        .lioCard(RoundedRectangle(cornerRadius: LioTheme.Radius.card))
    }

    @ViewBuilder
    private var captureButtons: some View {
        let libraryFirst = session.permissionState.prioritizesPhotoLibrary
        let cameraUnavailable = session.permissionState.isUnavailable
        VStack(spacing: LioTheme.Spacing.sm) {
            if libraryFirst {
                libraryButton(primary: true)
                if !cameraUnavailable {
                    cameraButton(primary: false)
                }
            } else {
                cameraButton(primary: true)
                libraryButton(primary: false)
            }
        }
    }

    @ViewBuilder
    private func cameraButton(primary: Bool) -> some View {
        let button = Button {
            requestCamera()
        } label: {
            Label(LioScanCopy.takePhoto(language), systemImage: "camera")
                .frame(maxWidth: .infinity)
        }
        .disabled(cameraRequest != nil || session.permissionState.isUnavailable)
        .accessibilityIdentifier("lio.scan.camera")
        if primary {
            button.buttonStyle(LioPrimaryButtonStyle())
        } else {
            button.buttonStyle(LioSecondaryButtonStyle())
        }
    }

    @ViewBuilder
    private func libraryButton(primary: Bool) -> some View {
        let button = Button {
            guard isCurrent(), consent.allowsAIProcessing else { return }
            mediaError = nil
            photoPickerPresented = true
        } label: {
            Label(LioScanCopy.chooseFromLibrary(language), systemImage: "photo.on.rectangle")
                .frame(maxWidth: .infinity)
        }
        .accessibilityIdentifier("lio.scan.library")
        if primary {
            button.buttonStyle(LioPrimaryButtonStyle())
        } else {
            button.buttonStyle(LioSecondaryButtonStyle())
        }
    }

    // MARK: - Preview & Crop

    private func previewCard(_ asset: LioScanAsset) -> some View {
        VStack(alignment: .leading, spacing: LioTheme.Spacing.sm) {
            Group {
                if previewAssetID == asset.id, let image = previewImage {
                    GeometryReader { proxy in
                        ZStack {
                            Image(uiImage: image)
                                .resizable()
                                .scaledToFit()
                                .frame(width: proxy.size.width, height: proxy.size.height)
                            if let crop = session.crop {
                                Rectangle()
                                    .stroke(LioTheme.vermilion, lineWidth: 2)
                                    .background(LioTheme.vermilion.opacity(0.08))
                                    .frame(
                                        width: proxy.size.width * crop.rect.width,
                                        height: proxy.size.height * crop.rect.height
                                    )
                                    .position(
                                        x: proxy.size.width * crop.rect.midX,
                                        y: proxy.size.height * crop.rect.midY
                                    )
                                    .allowsHitTesting(false)
                            }
                        }
                        .clipShape(RoundedRectangle(cornerRadius: LioTheme.Radius.small))
                    }
                } else if previewAssetID == asset.id, previewDecodeFailed {
                    Image(systemName: "photo")
                        .foregroundStyle(LioTheme.inkSecondary)
                        .frame(maxWidth: .infinity, maxHeight: .infinity)
                } else {
                    ProgressView()
                        .frame(maxWidth: .infinity, maxHeight: .infinity)
                }
            }
            .frame(height: 220)
            .background(LioTheme.surfaceSunken, in: RoundedRectangle(cornerRadius: LioTheme.Radius.small))

            HStack(spacing: LioTheme.Spacing.xs) {
                Button(session.crop == nil
                       ? LioScanCopy.selectCenter(language)
                       : LioScanCopy.useFullPhoto(language)) {
                    session.setCrop(session.crop == nil ? .centerFocus : nil)
                }
                .buttonStyle(LioSecondaryButtonStyle(fullWidth: false))
                .accessibilityIdentifier("lio.scan.crop-toggle")

                Spacer(minLength: 0)

                Button(LioScanCopy.replace(language)) {
                    adoptionState.cancel()
                    shopOCRGate.cancel()
                    attemptedShopOCRAssetID = nil
                    sheetState.dismissAll()
                    mediaError = nil
                    session.updateDraft(for: .shop) { $0.shopDraft.ocrLines = [] }
                    session.setAsset(nil)
                }
                .buttonStyle(LioSecondaryButtonStyle(fullWidth: false))
                .accessibilityIdentifier("lio.scan.replace")
            }
        }
        .padding(LioTheme.Spacing.sm)
        .lioCard(RoundedRectangle(cornerRadius: LioTheme.Radius.card))
    }

    // MARK: - Mode workspace

    @ViewBuilder
    private func modeWorkspace(_ asset: LioScanAsset) -> some View {
        VStack(alignment: .leading, spacing: LioTheme.Spacing.md) {
            switch session.mode {
            case .askLio:
                askWorkspace
            case .menu:
                menuWorkspace
            case .shop:
                shopWorkspace(asset)
            }
            if session.mode != .shop || session.draft(for: .shop).shopDraft.activeSubpanel != .gift {
                submitButton
                resultSection
            }
        }
        .padding(LioTheme.Spacing.md)
        .frame(maxWidth: .infinity, alignment: .leading)
        .lioCard(RoundedRectangle(cornerRadius: LioTheme.Radius.card))
    }

    private var askWorkspace: some View {
        VStack(alignment: .leading, spacing: LioTheme.Spacing.xs) {
            Text(LioScanCopy.askQuestionLabel(language))
                .font(.subheadline.weight(.semibold))
            TextField(
                LioScanCopy.askQuestionPlaceholder(language),
                text: draftBinding(\.askQuestion, for: .askLio),
                axis: .vertical
            )
            .lineLimit(1...4)
            .padding(LioTheme.Spacing.sm)
            .background(LioTheme.surfaceSunken, in: RoundedRectangle(cornerRadius: LioTheme.Radius.small))
            .accessibilityIdentifier("lio.scan.ask.input")
        }
    }

    private var menuWorkspace: some View {
        Text(LioScanCopy.menuModeHint(language))
            .font(.subheadline)
            .foregroundStyle(LioTheme.inkSecondary)
            .fixedSize(horizontal: false, vertical: true)
    }

    private func shopWorkspace(_ asset: LioScanAsset) -> some View {
        let subpanelBinding = Binding(
            get: { session.draft(for: .shop).shopDraft.activeSubpanel },
            set: { next in session.updateDraft(for: .shop) { $0.shopDraft.activeSubpanel = next } }
        )
        return VStack(alignment: .leading, spacing: LioTheme.Spacing.sm) {
            Picker(LioScanCopy.shopToolsLabel(language), selection: subpanelBinding) {
                ForEach(LioShopSubpanel.allCases) { panel in
                    Text(panel.title(language)).tag(panel)
                }
            }
            .pickerStyle(.segmented)
            .accessibilityIdentifier("lio.scan.shop.subpanel")

            if session.draft(for: .shop).shopDraft.activeSubpanel == .gift {
                LioShopGiftView(language: language, draft: shopDraftBinding)
            } else {
                LioShopCompareView(
                    language: language,
                    primaryAsset: asset,
                    crop: session.crop,
                    quotedPriceText: draftBinding(\.shopQuotedPriceText, for: .shop),
                    noteText: draftBinding(\.shopNote, for: .shop),
                    draft: shopDraftBinding,
                    currencyRates: dependencies.currencyRates,
                    departureDay: dependencies.departureDay,
                    isCurrent: isCurrent,
                    allowsAIProcessing: consent.allowsAIProcessing,
                    isScanningOCR: shopOCRGate.isScanning,
                    onRescanOCR: { rescanShopOCR(for: asset) },
                    onShowInquiryCard: { sheetState.showsShopInquiryCard = true }
                )
            }
            shopTaxRefundShortcutCard
        }
    }

    private var shopDraftBinding: Binding<LioShopDraft> {
        Binding(
            get: { session.draft(for: .shop).shopDraft },
            set: { next in session.updateDraft(for: .shop) { $0.shopDraft = next } }
        )
    }

    private var submitButton: some View {
        let loading: Bool = {
            if case .loading = session.currentState { return true }
            return false
        }()
        return Button {
            Task { await session.submitCurrent(using: dependencies) }
        } label: {
            if loading {
                ProgressView()
                    .tint(LioTheme.onVermilion)
                    .frame(maxWidth: .infinity)
            } else {
                Text(session.mode.primaryActionTitle(language))
                    .frame(maxWidth: .infinity)
            }
        }
        .buttonStyle(LioPrimaryButtonStyle())
        .disabled(loading)
        .accessibilityIdentifier("lio.scan.submit")
    }

    @ViewBuilder
    private var resultSection: some View {
        switch session.currentState {
        case .idle, .loading:
            EmptyView()
        case .failed(_, let failure):
            noticeBanner(failure.message(language), opensSettings: false)
        case .ready(_, .ask(let result)):
            VStack(alignment: .leading, spacing: LioTheme.Spacing.xs) {
                Text(result.summary)
                    .font(.body)
                    .textSelection(.enabled)
                ForEach(result.lines) { line in
                    VStack(alignment: .leading, spacing: 2) {
                        Text(line.original).font(.caption).foregroundStyle(LioTheme.inkSecondary)
                        Text(line.translated).font(.subheadline.weight(.medium))
                    }
                }
            }
            .accessibilityIdentifier("lio.scan.ask.result")
        case .ready(_, .menu(let reading)):
            menuResultSection(reading)
        case .ready(_, .shop(let summary)):
            VStack(alignment: .leading, spacing: 6) {
                if let quoted = summary.quotedPriceCNY {
                    Text(LioScanCopy.recordedQuote(LioMenuSubtotal.formatCNY(quoted), language: language))
                        .font(.subheadline.weight(.semibold))
                }
                if !summary.barcodes.isEmpty {
                    Text(LioScanCopy.barcodes(summary.barcodes.joined(separator: ", "), language: language))
                        .font(.footnote)
                        .foregroundStyle(LioTheme.inkSecondary)
                }
                if !summary.note.isEmpty {
                    Text(summary.note).font(.subheadline)
                }
                Text(LioScanCopy.shopLocalNoteOnly(language))
                    .font(.caption)
                    .foregroundStyle(LioTheme.inkSecondary)
            }
            .accessibilityIdentifier("lio.scan.shop.result")
        }
    }

    private func menuResultSection(_ reading: LioMenuReading) -> some View {
        let order = session.draft(for: .menu).menuOrder
        let subtotal = order.subtotal(in: reading)
        return VStack(alignment: .leading, spacing: LioTheme.Spacing.sm) {
            ForEach(reading.dishes) { dish in
                HStack(alignment: .top, spacing: LioTheme.Spacing.xs) {
                    VStack(alignment: .leading, spacing: 2) {
                        Text(dish.nameZH ?? LioScanCopy.unreadableDish(language))
                            .font(.subheadline.weight(.semibold))
                        let subtitle = language == .chinese ? dish.nameEN : dish.localizedName(language)
                        if !subtitle.isEmpty {
                            Text(subtitle).font(.caption).foregroundStyle(LioTheme.inkSecondary)
                        }
                        Text(dish.priceText ?? LioScanCopy.priceToConfirm(language))
                            .font(.caption.monospacedDigit())
                            .foregroundStyle(LioTheme.inkSecondary)
                    }
                    Spacer(minLength: 8)
                    if dish.isLegible {
                        HStack(spacing: 6) {
                            Button("-") { session.mutateMenuOrder { $0.remove(dish) } }
                                .frame(minWidth: 36, minHeight: 36)
                                .disabled(order.quantity(of: dish) == 0)
                            Text("\(order.quantity(of: dish))")
                                .font(.subheadline.monospacedDigit())
                            Button("+") { session.mutateMenuOrder { $0.add(dish) } }
                                .frame(minWidth: 36, minHeight: 36)
                                .disabled(order.quantity(of: dish) >= LioMenuOrder.maximumQuantity)
                        }
                        .buttonStyle(.bordered)
                    }
                }
            }
            if !order.isEmpty {
                Divider()
                HStack {
                    VStack(alignment: .leading, spacing: 2) {
                        Text(LioScanCopy.confirmableSubtotal(language))
                            .font(.caption)
                            .foregroundStyle(LioTheme.inkSecondary)
                        Text(subtotal.formattedSummary(language))
                            .font(.subheadline.weight(.semibold))
                            .accessibilityIdentifier("lio.scan.menu.subtotal")
                    }
                    Spacer(minLength: 8)
                    Button(LioScanCopy.showStaff(language)) { sheetState.showsOrderCard = true }
                        .buttonStyle(LioSecondaryButtonStyle(fullWidth: false))
                        .accessibilityIdentifier("lio.scan.menu.show-card")
                }
            }
        }
    }

    private func noticeBanner(_ text: String, opensSettings: Bool) -> some View {
        HStack(spacing: LioTheme.Spacing.xs) {
            Text(text)
                .font(.footnote)
                .fixedSize(horizontal: false, vertical: true)
            Spacer(minLength: 8)
            if opensSettings {
                Button(LioScanCopy.openSettings(language)) {
                    if let url = URL(string: UIApplication.openSettingsURLString) {
                        openURL(url)
                    }
                }
                .font(.footnote.weight(.semibold))
                .frame(minHeight: 44)
                .accessibilityIdentifier("lio.scan.open-settings")
            }
        }
        .padding(LioTheme.Spacing.sm)
        .background(LioTheme.surfaceSunken, in: RoundedRectangle(cornerRadius: LioTheme.Radius.small))
    }

    private func draftBinding(_ keyPath: WritableKeyPath<LioScanModeDraft, String>, for target: LioScanMode) -> Binding<String> {
        Binding(
            get: { session.draft(for: target)[keyPath: keyPath] },
            set: { value in session.updateDraft(for: target) { $0[keyPath: keyPath] = value } }
        )
    }

    // MARK: - Permissions & Media

    private func refreshPermissionState() {
        let raw = Self.mapAuthorization(AVCaptureDevice.authorizationStatus(for: .video))
        let state = LioScanPermissionState.resolve(
            hasCameraHardware: UIImagePickerController.isSourceTypeAvailable(.camera),
            hasUsageDescription: Bundle.main.object(forInfoDictionaryKey: "NSCameraUsageDescription") != nil,
            authorization: raw
        )
        session.updatePermissionState(state)
    }

    private var shopGiftShortcutCard: some View {
        VStack(alignment: .leading, spacing: LioTheme.Spacing.sm) {
            Button {
                showsGiftWithoutPhoto.toggle()
            } label: {
                HStack {
                    Label(LioShopSubpanel.gift.title(language), systemImage: "gift")
                        .font(.headline)
                        .foregroundStyle(LioTheme.ink)
                    Spacer()
                    Image(systemName: showsGiftWithoutPhoto ? "chevron.up" : "chevron.down")
                        .font(.caption.weight(.semibold))
                        .foregroundStyle(LioTheme.inkSecondary)
                        .accessibilityHidden(true)
                }
                .frame(minHeight: 44)
                .contentShape(Rectangle())
            }
            .buttonStyle(.plain)
            .accessibilityIdentifier("lio.scan.shop.gift.shortcut")

            if showsGiftWithoutPhoto {
                LioShopGiftView(language: language, draft: shopDraftBinding)
            }
        }
        .padding(LioTheme.Spacing.md)
        .frame(maxWidth: .infinity, alignment: .leading)
        .lioCard(RoundedRectangle(cornerRadius: LioTheme.Radius.card))
    }

    private var powerBank3CShortcutCard: some View {
        Button {
            showsPowerBank3CSheet = true
        } label: {
            HStack(spacing: LioTheme.Spacing.xs) {
                Label(
                    LioPowerBank3CCopy.title(language),
                    systemImage: "battery.100percent.bolt"
                )
                .font(.subheadline.weight(.semibold))
                .foregroundStyle(LioTheme.ink)
                .fixedSize(horizontal: false, vertical: true)
                Spacer(minLength: 8)
                Image(systemName: "chevron.right")
                    .font(.caption.weight(.semibold))
                    .foregroundStyle(LioTheme.inkSecondary)
                    .accessibilityHidden(true)
            }
            .frame(maxWidth: .infinity, minHeight: 44, alignment: .leading)
            .padding(LioTheme.Spacing.md)
            .lioCard(RoundedRectangle(cornerRadius: LioTheme.Radius.card))
            .contentShape(RoundedRectangle(cornerRadius: LioTheme.Radius.card))
        }
        .buttonStyle(.plain)
        .accessibilityIdentifier("lio.scan.powerbank-3c")
    }

    private var shopTaxRefundShortcutCard: some View {
        Button {
            showsTaxRefundSheet = true
        } label: {
            HStack(spacing: LioTheme.Spacing.xs) {
                Label(
                    language.pick(
                        en: "11% Departure tax refund calculator",
                        zh: "11% 离境即买即退计算器",
                        fr: "Calculateur de détaxe 11 % au départ",
                        ja: "出国時 11% 免税還付計算",
                        ru: "Калькулятор возврата 11% налога при вылете",
                        es: "Calculadora de devolución de impuestos del 11 %",
                        ko: "출국 시 11% 세금 환급 계산기",
                        de: "11 %-Steuerrückerstattungsrechner bei Ausreise"
                    ),
                    systemImage: "percent"
                )
                .font(.subheadline.weight(.semibold))
                .foregroundStyle(LioTheme.ink)
                .fixedSize(horizontal: false, vertical: true)
                Spacer(minLength: 8)
                Image(systemName: "chevron.right")
                    .font(.caption.weight(.semibold))
                    .foregroundStyle(LioTheme.inkSecondary)
                    .accessibilityHidden(true)
            }
            .frame(maxWidth: .infinity, minHeight: 44, alignment: .leading)
            .padding(LioTheme.Spacing.md)
            .lioCard(RoundedRectangle(cornerRadius: LioTheme.Radius.card))
            .contentShape(RoundedRectangle(cornerRadius: LioTheme.Radius.card))
        }
        .buttonStyle(.plain)
        .accessibilityIdentifier("lio.scan.shop.tax-refund")
    }

    private func revokeAndClear() {
        cameraPresented = false
        photoPickerPresented = false
        showsGiftWithoutPhoto = false
        sheetState.dismissAll()
        pickerItem = nil
        cameraRequest = nil
        shopOCRGate.cancel()
        attemptedShopOCRAssetID = nil
        adoptionState.retireAll(in: session)
        previewImage = nil
        previewAssetID = nil
        previewDecodeFailed = false
        mediaError = nil
    }

    private func requestCamera() {
        guard cameraRequest == nil, isCurrent(), consent.allowsAIProcessing else { return }
        refreshPermissionState()
        switch session.permissionState {
        case .authorized:
            mediaError = nil
            cameraPresented = true
        case .notDetermined:
            let request = UUID()
            cameraRequest = request
            mediaError = nil
            Task {
                defer { if cameraRequest == request { cameraRequest = nil } }
                let gate = LioMediaPermissionGate(isCurrent: {
                    cameraRequest == request && isCurrent() && consent.allowsAIProcessing
                })
                do {
                    let granted = try await gate.request {
                        await AVCaptureDevice.requestAccess(for: .video)
                    }
                    guard cameraRequest == request, isCurrent(), consent.allowsAIProcessing else { return }
                    let updated = Self.mapAuthorization(AVCaptureDevice.authorizationStatus(for: .video))
                    let resolved = LioScanPermissionState.afterRequest(granted: granted, updatedAuthorization: updated)
                    session.updatePermissionState(resolved)
                    if resolved == .authorized {
                        cameraPresented = true
                    }
                } catch is CancellationError {
                    return
                } catch {
                    guard cameraRequest == request, isCurrent() else { return }
                    session.updatePermissionState(.hardwareUnavailable)
                }
            }
        case .cameraDenied, .cameraRestricted, .hardwareUnavailable:
            return
        }
    }

    private func loadLibraryItem(_ item: PhotosPickerItem, request: UUID) async {
        do {
            guard let data = try await item.loadTransferable(type: Data.self) else {
                defer { adoptionState.complete(request) }
                guard adoptionState.accepts(request, isCurrent: isCurrent(), allowsAIProcessing: consent.allowsAIProcessing) else {
                    return
                }
                mediaError = .unreadableImage
                return
            }
            await adoptImageData(data, source: .photoLibrary, request: request)
        } catch {
            defer { adoptionState.complete(request) }
            guard adoptionState.accepts(request, isCurrent: isCurrent(), allowsAIProcessing: consent.allowsAIProcessing) else {
                return
            }
            mediaError = .unreadableImage
        }
    }

    private func adoptImageData(_ rawData: Data, source: LioScanAsset.Source, request: UUID) async {
        defer { adoptionState.complete(request) }
        do {
            let jpeg = try await LioTranslationImageEncoder.jpeg(from: rawData)
            guard adoptionState.accepts(request, isCurrent: isCurrent(), allowsAIProcessing: consent.allowsAIProcessing) else {
                return
            }
            let size = LioAsyncImageDecode.pixelSize(of: jpeg) ?? .zero
            let barcodes: [String]
            let recognizedLines: [String]
            if session.mode == .shop {
                let scanned = await LioShopOCR.scanLocally(
                    in: jpeg,
                    crop: nil,
                    detectBarcodes: dependencies.detectBarcodes,
                    recognizeText: dependencies.recognizeShopText
                )
                barcodes = scanned.barcodes
                recognizedLines = scanned.lines
            } else {
                barcodes = await dependencies.detectBarcodes(jpeg)
                recognizedLines = []
            }
            let asset = LioScanAsset(
                source: source,
                jpegData: jpeg,
                pixelSize: size,
                detectedBarcodes: barcodes,
                recognizedTextLines: recognizedLines
            )
            guard adoptionState.commit(
                request,
                asset: asset,
                to: session,
                isCurrent: isCurrent(),
                allowsAIProcessing: consent.allowsAIProcessing
            ) else {
                return
            }
            mediaError = nil
        } catch {
            guard adoptionState.accepts(request, isCurrent: isCurrent(), allowsAIProcessing: consent.allowsAIProcessing) else {
                return
            }
            mediaError = .unreadableImage
        }
    }

    private func ensureShopOCRIfNeeded() {
        guard isCurrent(),
              consent.allowsAIProcessing,
              session.mode == .shop,
              let asset = session.asset,
              session.draft(for: .shop).shopDraft.ocrLines.isEmpty else {
            return
        }
        if !asset.recognizedTextLines.isEmpty {
            attemptedShopOCRAssetID = asset.id
            session.updateDraft(for: .shop) {
                $0.shopDraft.ocrLines = LioShopOCR.classifyLines(asset.recognizedTextLines)
            }
        } else if attemptedShopOCRAssetID != asset.id, !shopOCRGate.isScanning {
            attemptedShopOCRAssetID = asset.id
            rescanShopOCR(for: asset)
        }
    }

    private func rescanShopOCR(for asset: LioScanAsset) {
        guard isCurrent(), consent.allowsAIProcessing, session.asset?.id == asset.id else { return }
        let expectedCrop = session.crop
        let request = shopOCRGate.begin()
        Task {
            let lines = await dependencies.recognizeShopText(asset.jpegData, expectedCrop)
            guard shopOCRGate.shouldCommit(
                request,
                isCurrent: isCurrent(),
                allowsAIProcessing: consent.allowsAIProcessing,
                assetMatches: session.asset?.id == asset.id,
                cropMatches: session.crop == expectedCrop
            ) else {
                return
            }
            attemptedShopOCRAssetID = asset.id
            session.updateDraft(for: .shop) {
                $0.shopDraft.ocrLines = LioShopOCR.classifyLines(lines)
            }
        }
    }

    private static func mapAuthorization(_ status: AVAuthorizationStatus) -> LioScanPermissionState.RawAuthorization {
        switch status {
        case .notDetermined: .notDetermined
        case .authorized: .authorized
        case .denied: .denied
        case .restricted: .restricted
        @unknown default: .unknown
        }
    }
}

private struct LioScanChromeModifier: ViewModifier {
    let embedded: Bool
    let title: String

    @ViewBuilder
    func body(content: Content) -> some View {
        if embedded {
            content
        } else {
            content
                .lioPageCanvas()
                .navigationTitle(title)
                .navigationBarTitleDisplayMode(.inline)
        }
    }
}

private struct LioScanCameraPicker: UIViewControllerRepresentable {
    let isCurrent: @MainActor () -> Bool
    let onCapture: (Data?) -> Void

    func makeCoordinator() -> Coordinator {
        Coordinator(isCurrent: isCurrent, onCapture: onCapture)
    }

    func makeUIViewController(context: Context) -> UIImagePickerController {
        let picker = UIImagePickerController()
        picker.sourceType = .camera
        picker.delegate = context.coordinator
        return picker
    }

    func updateUIViewController(_ uiViewController: UIImagePickerController, context: Context) {}

    @MainActor final class Coordinator: NSObject, UINavigationControllerDelegate, UIImagePickerControllerDelegate {
        let isCurrent: @MainActor () -> Bool
        let onCapture: (Data?) -> Void

        init(isCurrent: @escaping @MainActor () -> Bool, onCapture: @escaping (Data?) -> Void) {
            self.isCurrent = isCurrent
            self.onCapture = onCapture
        }

        func imagePickerController(
            _ picker: UIImagePickerController,
            didFinishPickingMediaWithInfo info: [UIImagePickerController.InfoKey: Any]
        ) {
            guard isCurrent() else { return }
            onCapture((info[.originalImage] as? UIImage)?.jpegData(compressionQuality: 0.95))
        }

        func imagePickerControllerDidCancel(_ picker: UIImagePickerController) {
            if isCurrent() { onCapture(nil) }
        }
    }
}
#endif
