#if os(iOS)
import ImageIO
import PhotosUI
import SwiftUI
import Vision

/// Build 113-D (`#2969`): Native 8-language Super-App Survival Bridge, AI Lens Trio & Expense Pack hub.
///
/// Zero external paid APIs: all table-QR glossary matching, Vision OCR recognition (background downsampled
/// with EXIF orientation & cancellable task), GB 7718 allergen scanning, OTC literal label translation,
/// legitimate trade anchor matching, and CSV export execute 100% on-device.
public struct LioSurvivalBridgeView: View {
    public enum Tab: String, CaseIterable, Identifiable {
        case tableQRAllergy
        case aiLensTrio
        case expensePack

        public var id: String { rawValue }

        func title(_ language: LioLanguage) -> String {
            switch self {
            case .tableQRAllergy: LioSurvivalBridgeCopy.tabTableQR(language)
            case .aiLensTrio: LioSurvivalBridgeCopy.tabLensTrio(language)
            case .expensePack: LioSurvivalBridgeCopy.tabExpensePack(language)
            }
        }
    }

    private enum OnDeviceOCROutcome: Sendable {
        case recognized(String)
        case noTextFound
        case loadFailed
        case cancelled
    }

    private enum OCRTarget {
        case tableQR
        case lensTrio
    }

    private struct PresentedCard: Identifiable {
        let id = UUID()
        let title: String
        let content: LioShowCardContent
        let identifierPrefix: String
    }

    nonisolated private static let maxOCRImageBytes = 25 * 1024 * 1024
    nonisolated private static let maxOCRPixelSize = 2048

    public let language: LioLanguage
    public var isExpensePackEnabled: Bool

    @State private var selectedTab: Tab = .tableQRAllergy
    @State private var selectedQRCategory: LioTableQRCategory? = nil
    @State private var qrOCRText: String = ""
    @State private var qrPhotoItem: PhotosPickerItem?
    @State private var isScanningQR: Bool = false
    @State private var qrOCRStatusNotice: String?

    @State private var selectedAllergens: Set<LioFoodAllergen> = [.peanut]
    @State private var selectedDietary: Set<LioSurvivalDietaryPreference> = []

    @State private var selectedLensMode: LioLensTrioMode = .menuIngredients
    @State private var lensOCRText: String = ""
    @State private var lensPhotoItem: PhotosPickerItem?
    @State private var isScanningLens: Bool = false
    @State private var lensOCRStatusNotice: String?

    @State private var ocrTask: Task<Void, Never>?
    @State private var presentedCard: PresentedCard?

    public init(
        language: LioLanguage,
        initialTab: Tab = .tableQRAllergy,
        isExpensePackEnabled: Bool = LioSurvivalBridgeFeature.isExpensePackEnabled()
    ) {
        self.language = language
        self.isExpensePackEnabled = isExpensePackEnabled
        _selectedTab = State(initialValue: initialTab)
    }

    public var body: some View {
        VStack(spacing: 0) {
            tabBar
                .padding(.horizontal, LioTheme.Spacing.md)
                .padding(.vertical, LioTheme.Spacing.xs)

            switch selectedTab {
            case .tableQRAllergy:
                ScrollView {
                    VStack(alignment: .leading, spacing: LioTheme.Spacing.md) {
                        tableQRSection
                        allergenBrightFaceBuilderSection
                    }
                    .padding(LioTheme.Spacing.md)
                    .frame(maxWidth: .infinity, alignment: .leading)
                }
            case .aiLensTrio:
                ScrollView {
                    VStack(alignment: .leading, spacing: LioTheme.Spacing.md) {
                        aiLensTrioSection
                    }
                    .padding(LioTheme.Spacing.md)
                    .frame(maxWidth: .infinity, alignment: .leading)
                }
            case .expensePack:
                LioExpensePackView(
                    language: language,
                    isPackEnabled: isExpensePackEnabled
                )
            }
        }
        .background(LioTheme.paper)
        .foregroundStyle(LioTheme.ink)
        .tint(LioTheme.vermilion)
        .navigationTitle(LioSurvivalBridgeCopy.hubTitle(language))
        .navigationBarTitleDisplayMode(.inline)
        .lioHidesTabBar()
        .fullScreenCover(item: $presentedCard) { card in
            LioShowCardSheet(
                language: language,
                content: card.content,
                title: card.title,
                identifierPrefix: card.identifierPrefix
            )
        }
        .onChange(of: qrPhotoItem) { _, newItem in
            guard let newItem else { return }
            qrPhotoItem = nil
            startOnDeviceOCR(for: newItem, target: .tableQR)
        }
        .onChange(of: lensPhotoItem) { _, newItem in
            guard let newItem else { return }
            lensPhotoItem = nil
            startOnDeviceOCR(for: newItem, target: .lensTrio)
        }
        .onDisappear {
            ocrTask?.cancel()
            ocrTask = nil
            isScanningQR = false
            isScanningLens = false
        }
    }

    private var tabBar: some View {
        ScrollView(.horizontal, showsIndicators: false) {
            HStack(spacing: LioTheme.Spacing.xs) {
                ForEach(Tab.allCases) { tab in
                    let active = selectedTab == tab
                    Button {
                        selectedTab = tab
                    } label: {
                        Text(tab.title(language))
                            .font(.subheadline.weight(active ? .semibold : .medium))
                            .foregroundStyle(active ? LioTheme.onVermilion : LioTheme.ink)
                            .fixedSize(horizontal: false, vertical: true)
                            .padding(.horizontal, LioTheme.Spacing.sm)
                            .padding(.vertical, LioTheme.Spacing.xs)
                            .frame(minWidth: 44, minHeight: 44)
                            .background(active ? LioTheme.vermilion : LioTheme.surface, in: Capsule())
                            .overlay {
                                if !active {
                                    Capsule().stroke(LioTheme.hairline, lineWidth: LioTheme.outlineWidth)
                                }
                            }
                    }
                    .buttonStyle(.plain)
                    .accessibilityIdentifier("lio.survival.tab.\(tab.rawValue)")
                }
            }
        }
    }

    // MARK: - 1. Super-App Table-QR Screenshot Navigation

    private var tableQRSection: some View {
        let matchResult = LioSurvivalBridgeData.matchTableQRTerms(in: qrOCRText)
        let displayedGlossary: [LioTableQRGlossaryItem] = {
            if !qrOCRText.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty && !matchResult.rejectedForPII {
                return matchResult.matchedControls
            }
            if let cat = selectedQRCategory {
                return LioSurvivalBridgeData.tableQRGlossary.filter { $0.category == cat }
            }
            return LioSurvivalBridgeData.tableQRGlossary
        }()

        return VStack(alignment: .leading, spacing: LioTheme.Spacing.sm) {
            Text(
                language.pick(
                    en: "WeChat / Alipay Table-QR Ordering Navigator",
                    zh: "微信/支付宝桌码点餐截屏对照导航",
                    fr: "Guide QR de table WeChat / Alipay",
                    ja: "WeChat / Alipay 卓QR注文ナビ",
                    ru: "Навигатор QR-меню WeChat / Alipay",
                    es: "Guía QR de mesa WeChat / Alipay",
                    ko: "위챗·알리페이 테이블 QR 주문 가이드",
                    de: "WeChat- / Alipay-Tisch-QR-Wegweiser"
                )
            )
            .font(LioTheme.display(.title3).weight(.bold))
            .fixedSize(horizontal: false, vertical: true)

            ViewThatFits(in: .horizontal) {
                HStack(spacing: LioTheme.Spacing.xs) {
                    qrPhotoPickerButton
                    qrSampleButton
                }
                VStack(spacing: LioTheme.Spacing.xs) {
                    qrPhotoPickerButton
                    qrSampleButton
                }
            }

            if isScanningQR {
                ProgressView()
                    .frame(maxWidth: .infinity, alignment: .center)
                    .accessibilityIdentifier("lio.survival.qr.loading")
            }

            if let qrOCRStatusNotice {
                Text(qrOCRStatusNotice)
                    .font(.caption.weight(.semibold))
                    .foregroundStyle(LioTheme.gold)
                    .fixedSize(horizontal: false, vertical: true)
                    .accessibilityIdentifier("lio.survival.qr.ocr-status")
            }

            TextField(
                language.pick(
                    en: "Paste Chinese menu buttons or pick a screenshot from Photos (e.g. 堂食 免辣 结账)",
                    zh: "粘贴点餐页中文字段，或从相册选择截屏本机识别（如：堂食 免辣 少冰 下单）",
                    fr: "Colle des boutons chinois ou choisis une capture dans Photos (ex. 堂食 免辣)",
                    ja: "注文画面の中国語を貼り付け、または写真からスクショ認識（例：堂食 免辣）",
                    ru: "Вставь китайские кнопки или выбери скриншот из Фото (напр. 堂食 免辣)",
                    es: "Pega botones chinos o elige una captura de Fotos (ej. 堂食 免辣)",
                    ko: "주문 화면 중국어 붙여넣기 또는 앨범 스크린샷 인식 (예: 堂食 免辣)",
                    de: "Chinesische Schaltflächen einfügen oder Screenshot aus Fotos wählen (z. B. 堂食 免辣)"
                ),
                text: $qrOCRText,
                axis: .vertical
            )
            .lineLimit(2...4)
            .textFieldStyle(.roundedBorder)
            .accessibilityIdentifier("lio.survival.qr.input")

            if matchResult.rejectedForPII {
                Text(LioSurvivalBridgeCopy.piiBlockedNotice(language))
                    .font(.caption.weight(.semibold))
                    .foregroundStyle(LioTheme.vermilion)
                    .fixedSize(horizontal: false, vertical: true)
            } else if !qrOCRText.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty {
                Text(LioSurvivalBridgeCopy.matchedControlsCount(matchResult.matchedControls.count, language))
                    .font(.caption.weight(.semibold))
                    .foregroundStyle(LioTheme.jade)
                    .fixedSize(horizontal: false, vertical: true)
            }

            ScrollView(.horizontal, showsIndicators: false) {
                HStack(spacing: LioTheme.Spacing.xs) {
                    categoryFilterPill(nil, label: language.pick(en: "All", zh: "全部", fr: "Tous", ja: "すべて", ru: "Все", es: "Todo", ko: "전체", de: "Alle"))
                    ForEach(LioTableQRCategory.allCases) { category in
                        categoryFilterPill(category, label: category.title(language))
                    }
                }
            }

            VStack(alignment: .leading, spacing: LioTheme.Spacing.xs) {
                ForEach(displayedGlossary) { item in
                    VStack(alignment: .leading, spacing: LioTheme.Spacing.xxs) {
                        ViewThatFits(in: .horizontal) {
                            HStack(alignment: .firstTextBaseline, spacing: LioTheme.Spacing.xs) {
                                Text(item.zhLabel)
                                    .font(.headline)
                                    .foregroundStyle(LioTheme.vermilion)
                                Text(item.pinyin)
                                    .font(.caption)
                                    .foregroundStyle(LioTheme.inkSecondary)
                                Spacer()
                            }
                            VStack(alignment: .leading, spacing: 2) {
                                Text(item.zhLabel)
                                    .font(.headline)
                                    .foregroundStyle(LioTheme.vermilion)
                                Text(item.pinyin)
                                    .font(.caption)
                                    .foregroundStyle(LioTheme.inkSecondary)
                            }
                        }
                        Text(item.meaning.localized(language))
                            .font(.subheadline.weight(.semibold))
                            .fixedSize(horizontal: false, vertical: true)
                        Text(item.actionTip.localized(language))
                            .font(.caption)
                            .foregroundStyle(LioTheme.inkSecondary)
                            .fixedSize(horizontal: false, vertical: true)
                    }
                    .padding(LioTheme.Spacing.sm)
                    .frame(maxWidth: .infinity, alignment: .leading)
                    .background(LioTheme.surfaceSunken, in: RoundedRectangle(cornerRadius: LioTheme.Radius.small, style: .continuous))
                }
            }
        }
        .padding(LioTheme.Spacing.md)
        .frame(maxWidth: .infinity, alignment: .leading)
        .lioCard(RoundedRectangle(cornerRadius: LioTheme.Radius.card, style: .continuous))
    }

    private var qrPhotoPickerButton: some View {
        PhotosPicker(selection: $qrPhotoItem, matching: .images) {
            Label(LioSurvivalBridgeCopy.scanScreenshotButton(language), systemImage: "text.viewfinder")
                .fixedSize(horizontal: false, vertical: true)
                .frame(maxWidth: .infinity, minHeight: 44)
        }
        .buttonStyle(LioSecondaryButtonStyle())
        .accessibilityIdentifier("lio.survival.qr.photo-picker")
    }

    private var qrSampleButton: some View {
        Button {
            qrOCRStatusNotice = nil
            qrOCRText = LioSurvivalBridgeData.sampleTableQROCR
        } label: {
            Label(LioSurvivalBridgeCopy.loadSampleButton(language), systemImage: "sparkles")
                .fixedSize(horizontal: false, vertical: true)
                .frame(maxWidth: .infinity, minHeight: 44)
        }
        .buttonStyle(LioSecondaryButtonStyle())
        .accessibilityIdentifier("lio.survival.qr.sample")
    }

    private func categoryFilterPill(_ category: LioTableQRCategory?, label: String) -> some View {
        let selected = selectedQRCategory == category && qrOCRText.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty
        return Button {
            qrOCRText = ""
            qrOCRStatusNotice = nil
            selectedQRCategory = category
        } label: {
            Text(label)
                .font(.caption.weight(selected ? .semibold : .medium))
                .foregroundStyle(selected ? LioTheme.onVermilion : LioTheme.ink)
                .fixedSize(horizontal: false, vertical: true)
                .padding(.horizontal, LioTheme.Spacing.sm)
                .frame(minWidth: 44, minHeight: 44)
                .background(selected ? LioTheme.vermilion : LioTheme.surfaceSunken, in: Capsule())
        }
        .buttonStyle(.plain)
    }

    // MARK: - 2. 8-Lang -> Pure Simplified Chinese BrightFace Allergen & Dietary Ordering Card

    private var allergenBrightFaceBuilderSection: some View {
        let card = LioSurvivalBridgeData.buildBrightFaceAllergenCard(
            allergens: selectedAllergens,
            dietary: selectedDietary,
            language: language
        )
        return VStack(alignment: .leading, spacing: LioTheme.Spacing.sm) {
            Text(
                language.pick(
                    en: "8-Language -> Pure Chinese Allergy & Diet Card",
                    zh: "8 语转纯中文过敏/忌口大字点菜单",
                    fr: "Carte allergies & régime en chinois simplifié",
                    ja: "8言語→中国語大文字アレルギー注文カード",
                    ru: "Карточка аллергии и диеты на китайском",
                    es: "Tarjeta de alergias y dieta en chino",
                    ko: "8개 언어 → 중국어 큰 글씨 알레르기 주문 카드",
                    de: "8-Sprachen-Allergie- & Diätkarte auf Chinesisch"
                )
            )
            .font(LioTheme.display(.title3).weight(.bold))
            .fixedSize(horizontal: false, vertical: true)

            LazyVGrid(columns: [GridItem(.adaptive(minimum: 150), spacing: LioTheme.Spacing.xs)], spacing: LioTheme.Spacing.xs) {
                ForEach(LioFoodAllergen.allCases) { allergen in
                    let isOn = selectedAllergens.contains(allergen)
                    Button {
                        if isOn { selectedAllergens.remove(allergen) } else { selectedAllergens.insert(allergen) }
                    } label: {
                        Text(allergen.title(language))
                            .font(.caption.weight(isOn ? .semibold : .regular))
                            .foregroundStyle(isOn ? LioTheme.onVermilion : LioTheme.ink)
                            .multilineTextAlignment(.center)
                            .fixedSize(horizontal: false, vertical: true)
                            .padding(.horizontal, LioTheme.Spacing.xs)
                            .padding(.vertical, LioTheme.Spacing.xs)
                            .frame(maxWidth: .infinity, minHeight: 44)
                            .background(
                                isOn ? LioTheme.vermilion : LioTheme.surfaceSunken,
                                in: RoundedRectangle(cornerRadius: LioTheme.Radius.small, style: .continuous)
                            )
                    }
                    .buttonStyle(.plain)
                    .accessibilityIdentifier("lio.survival.allergen.\(allergen.rawValue)")
                }
            }

            LazyVGrid(columns: [GridItem(.adaptive(minimum: 150), spacing: LioTheme.Spacing.xs)], spacing: LioTheme.Spacing.xs) {
                ForEach(LioSurvivalDietaryPreference.allCases) { pref in
                    let isOn = selectedDietary.contains(pref)
                    Button {
                        if isOn { selectedDietary.remove(pref) } else { selectedDietary.insert(pref) }
                    } label: {
                        Text(pref.title(language))
                            .font(.caption.weight(isOn ? .semibold : .regular))
                            .foregroundStyle(isOn ? LioTheme.onVermilion : LioTheme.ink)
                            .multilineTextAlignment(.center)
                            .fixedSize(horizontal: false, vertical: true)
                            .padding(.horizontal, LioTheme.Spacing.xs)
                            .padding(.vertical, LioTheme.Spacing.xs)
                            .frame(maxWidth: .infinity, minHeight: 44)
                            .background(
                                isOn ? LioTheme.jade : LioTheme.surfaceSunken,
                                in: RoundedRectangle(cornerRadius: LioTheme.Radius.small, style: .continuous)
                            )
                    }
                    .buttonStyle(.plain)
                    .accessibilityIdentifier("lio.survival.diet.\(pref.rawValue)")
                }
            }

            if let card {
                VStack(alignment: .leading, spacing: LioTheme.Spacing.xs) {
                    Text(card.brightFaceZH)
                        .font(.headline)
                        .foregroundStyle(LioTheme.ink)
                        .fixedSize(horizontal: false, vertical: true)
                        .environment(\.locale, Locale(identifier: "zh-Hans"))
                    Text(card.crossContaminationDisclaimer)
                        .font(.caption)
                        .foregroundStyle(LioTheme.vermilion)
                        .fixedSize(horizontal: false, vertical: true)
                }
                .padding(LioTheme.Spacing.sm)
                .frame(maxWidth: .infinity, alignment: .leading)
                .background(LioTheme.surfaceSunken, in: RoundedRectangle(cornerRadius: LioTheme.Radius.small, style: .continuous))

                Button {
                    presentedCard = PresentedCard(
                        title: LioSurvivalBridgeCopy.tabTableQR(language),
                        content: card.showCardContent(language: language),
                        identifierPrefix: "lio.survival.allergy-card"
                    )
                } label: {
                    Label(LioSurvivalBridgeCopy.showBrightFaceButton(language), systemImage: "rectangle.portrait.and.arrow.right")
                        .fixedSize(horizontal: false, vertical: true)
                        .frame(maxWidth: .infinity, minHeight: 44)
                }
                .buttonStyle(LioPrimaryButtonStyle())
                .accessibilityIdentifier("lio.survival.allergy.show-brightface")
            }
        }
        .padding(LioTheme.Spacing.md)
        .frame(maxWidth: .infinity, alignment: .leading)
        .lioCard(RoundedRectangle(cornerRadius: LioTheme.Radius.card, style: .continuous))
    }

    // MARK: - 3. AI Lens Trio Offline Workbench

    private var aiLensTrioSection: some View {
        VStack(alignment: .leading, spacing: LioTheme.Spacing.md) {
            VStack(alignment: .leading, spacing: LioTheme.Spacing.sm) {
                Text(LioSurvivalBridgeCopy.tabLensTrio(language))
                    .font(LioTheme.display(.title3).weight(.bold))
                    .fixedSize(horizontal: false, vertical: true)

                ScrollView(.horizontal, showsIndicators: false) {
                    HStack(spacing: LioTheme.Spacing.xs) {
                        ForEach(LioLensTrioMode.allCases) { mode in
                            let active = selectedLensMode == mode
                            Button {
                                selectedLensMode = mode
                            } label: {
                                Label(mode.title(language), systemImage: mode.symbolName)
                                    .font(.caption.weight(active ? .semibold : .medium))
                                    .foregroundStyle(active ? LioTheme.onVermilion : LioTheme.ink)
                                    .fixedSize(horizontal: false, vertical: true)
                                    .padding(.horizontal, LioTheme.Spacing.sm)
                                    .frame(minWidth: 44, minHeight: 44)
                                    .background(active ? LioTheme.vermilion : LioTheme.surfaceSunken, in: Capsule())
                            }
                            .buttonStyle(.plain)
                            .accessibilityIdentifier("lio.survival.lens.mode.\(mode.rawValue)")
                        }
                    }
                }

                ViewThatFits(in: .horizontal) {
                    HStack(spacing: LioTheme.Spacing.xs) {
                        lensPhotoPickerButton
                        lensSampleButton
                    }
                    VStack(spacing: LioTheme.Spacing.xs) {
                        lensPhotoPickerButton
                        lensSampleButton
                    }
                }

                if isScanningLens {
                    ProgressView()
                        .frame(maxWidth: .infinity, alignment: .center)
                        .accessibilityIdentifier("lio.survival.lens.loading")
                }

                if let lensOCRStatusNotice {
                    Text(lensOCRStatusNotice)
                        .font(.caption.weight(.semibold))
                        .foregroundStyle(LioTheme.gold)
                        .fixedSize(horizontal: false, vertical: true)
                        .accessibilityIdentifier("lio.survival.lens.ocr-status")
                }

                TextField(
                    language.pick(
                        en: "Pick a photo from Photos for on-device OCR or paste Chinese label text here",
                        zh: "从相册选择照片本机识别，或直接粘贴菜单/药盒/特产文字",
                        fr: "Choisis une photo dans Photos (OCR local) ou colle du texte chinois ici",
                        ja: "写真から端末内OCR認識、またはメニュー・外箱・特産品テキストを入力",
                        ru: "Выбери фото из галереи (локальный OCR) или вставь текст на китайском",
                        es: "Elige una foto de Fotos (OCR local) o pega texto en chino aquí",
                        ko: "앨범에서 사진을 선택해 기기 내 OCR 인식하거나 중국어 문구를 붙여넣으세요",
                        de: "Foto aus deiner Mediathek für lokale OCR wählen oder chinesischen Text einfügen"
                    ),
                    text: $lensOCRText,
                    axis: .vertical
                )
                .lineLimit(3...6)
                .textFieldStyle(.roundedBorder)
                .accessibilityIdentifier("lio.survival.lens.input")
            }
            .padding(LioTheme.Spacing.md)
            .frame(maxWidth: .infinity, alignment: .leading)
            .lioCard(RoundedRectangle(cornerRadius: LioTheme.Radius.card, style: .continuous))

            switch selectedLensMode {
            case .menuIngredients:
                menuLensOutputCard
            case .otcPackaging:
                otcLensOutputCard
            case .tradeBargainAnchor:
                tradeLensOutputCard
            }
        }
    }

    private var lensPhotoPickerButton: some View {
        PhotosPicker(selection: $lensPhotoItem, matching: .images) {
            Label(LioSurvivalBridgeCopy.scanScreenshotButton(language), systemImage: "photo.on.rectangle.angled")
                .fixedSize(horizontal: false, vertical: true)
                .frame(maxWidth: .infinity, minHeight: 44)
        }
        .buttonStyle(LioSecondaryButtonStyle())
        .accessibilityIdentifier("lio.survival.lens.photo-picker")
    }

    private var lensSampleButton: some View {
        Button {
            lensOCRStatusNotice = nil
            switch selectedLensMode {
            case .menuIngredients: lensOCRText = LioSurvivalBridgeData.sampleMenuOCR
            case .otcPackaging: lensOCRText = LioSurvivalBridgeData.sampleOTCOCR
            case .tradeBargainAnchor: lensOCRText = LioSurvivalBridgeData.sampleTradeOCR
            }
        } label: {
            Label(LioSurvivalBridgeCopy.loadSampleButton(language), systemImage: "sparkles")
                .fixedSize(horizontal: false, vertical: true)
                .frame(maxWidth: .infinity, minHeight: 44)
        }
        .buttonStyle(LioSecondaryButtonStyle())
        .accessibilityIdentifier("lio.survival.lens.sample")
    }

    private var menuLensOutputCard: some View {
        let res = LioSurvivalBridgeData.analyzeMenuIngredients(ocrText: lensOCRText, language: language)
        return VStack(alignment: .leading, spacing: LioTheme.Spacing.sm) {
            Text(res.crossContaminationDisclaimer)
                .font(.caption.weight(.semibold))
                .foregroundStyle(LioTheme.vermilion)
                .fixedSize(horizontal: false, vertical: true)
                .padding(LioTheme.Spacing.sm)
                .frame(maxWidth: .infinity, alignment: .leading)
                .background(LioTheme.surfaceSunken, in: RoundedRectangle(cornerRadius: LioTheme.Radius.small, style: .continuous))
                .accessibilityIdentifier("lio.survival.lens.menu.cross-contamination")

            if res.blockedForPII {
                Text(LioSurvivalBridgeCopy.piiBlockedNotice(language))
                    .font(.caption.weight(.semibold))
                    .foregroundStyle(LioTheme.vermilion)
                    .fixedSize(horizontal: false, vertical: true)
            } else {
                ForEach(res.matches) { item in
                    VStack(alignment: .leading, spacing: LioTheme.Spacing.xxs) {
                        ViewThatFits(in: .horizontal) {
                            HStack {
                                Text(item.name.localized(language))
                                    .font(.subheadline.weight(.bold))
                                    .foregroundStyle(LioTheme.vermilion)
                                Spacer()
                                Text(item.gb7718Code)
                                    .font(.caption2.monospaced())
                                    .foregroundStyle(LioTheme.inkSecondary)
                            }
                            VStack(alignment: .leading, spacing: 2) {
                                Text(item.name.localized(language))
                                    .font(.subheadline.weight(.bold))
                                    .foregroundStyle(LioTheme.vermilion)
                                Text(item.gb7718Code)
                                    .font(.caption2.monospaced())
                                    .foregroundStyle(LioTheme.inkSecondary)
                            }
                        }
                        if !item.directMatches.isEmpty {
                            Text(item.directMatches.joined(separator: " · "))
                                .font(.caption.weight(.semibold))
                                .fixedSize(horizontal: false, vertical: true)
                        }
                        if !item.hiddenSauceMatches.isEmpty {
                            Text(item.hiddenSauceMatches.joined(separator: " · "))
                                .font(.caption)
                                .foregroundStyle(LioTheme.gold)
                                .fixedSize(horizontal: false, vertical: true)
                        }
                        Text(item.hiddenSauceNote.localized(language))
                            .font(.caption)
                            .foregroundStyle(LioTheme.inkSecondary)
                            .fixedSize(horizontal: false, vertical: true)
                    }
                    .padding(LioTheme.Spacing.sm)
                    .frame(maxWidth: .infinity, alignment: .leading)
                    .background(LioTheme.surfaceSunken, in: RoundedRectangle(cornerRadius: LioTheme.Radius.small, style: .continuous))
                }
            }
        }
        .padding(LioTheme.Spacing.md)
        .frame(maxWidth: .infinity, alignment: .leading)
        .lioCard(RoundedRectangle(cornerRadius: LioTheme.Radius.card, style: .continuous))
    }

    private var otcLensOutputCard: some View {
        let res = LioSurvivalBridgeData.analyzeOTCPackaging(ocrText: lensOCRText, language: language)
        return VStack(alignment: .leading, spacing: LioTheme.Spacing.sm) {
            VStack(alignment: .leading, spacing: LioTheme.Spacing.xxs) {
                Label(res.nonClinicalWarning, systemImage: "exclamationmark.triangle.fill")
                    .font(.caption.weight(.bold))
                    .foregroundStyle(LioTheme.vermilion)
                    .fixedSize(horizontal: false, vertical: true)
                if language != .chinese {
                    Text(res.nonClinicalWarningZH)
                        .font(.caption2.weight(.semibold))
                        .foregroundStyle(LioTheme.vermilion)
                        .fixedSize(horizontal: false, vertical: true)
                }
            }
            .padding(LioTheme.Spacing.sm)
            .frame(maxWidth: .infinity, alignment: .leading)
            .background(LioTheme.surface, in: RoundedRectangle(cornerRadius: LioTheme.Radius.small, style: .continuous))
            .overlay {
                RoundedRectangle(cornerRadius: LioTheme.Radius.small, style: .continuous)
                    .stroke(LioTheme.vermilion, lineWidth: 2)
            }
            .accessibilityIdentifier("lio.survival.lens.otc.red-box")

            Button {
                presentedCard = PresentedCard(
                    title: LioSurvivalBridgeCopy.showPharmacistCardButton(language),
                    content: res.pharmacistShowCardContent(language: language),
                    identifierPrefix: "lio.survival.lens.otc.pharmacist-card"
                )
            } label: {
                Label(
                    LioSurvivalBridgeCopy.showPharmacistCardButton(language),
                    systemImage: "rectangle.portrait.and.arrow.right"
                )
                .fixedSize(horizontal: false, vertical: true)
                .frame(maxWidth: .infinity, minHeight: 44)
            }
            .buttonStyle(LioPrimaryButtonStyle())
            .accessibilityIdentifier("lio.survival.lens.otc.pharmacist-card-button")

            if res.blockedForPII {
                Text(LioSurvivalBridgeCopy.piiBlockedNotice(language))
                    .font(.caption.weight(.semibold))
                    .foregroundStyle(LioTheme.vermilion)
                    .fixedSize(horizontal: false, vertical: true)
            } else if res.blockedForClinicalRedline {
                Text(LioSurvivalBridgeCopy.otcClinicalBlockedNotice(language))
                    .font(.caption.weight(.semibold))
                    .foregroundStyle(LioTheme.vermilion)
                    .fixedSize(horizontal: false, vertical: true)
            } else {
                ForEach(res.sections) { section in
                    VStack(alignment: .leading, spacing: 2) {
                        Text(section.label.localized(language))
                            .font(.caption.weight(.bold))
                            .foregroundStyle(LioTheme.porcelain)
                            .fixedSize(horizontal: false, vertical: true)
                        Text(section.matchedMarks.joined(separator: "\n"))
                            .font(.footnote)
                            .fixedSize(horizontal: false, vertical: true)
                    }
                    .padding(LioTheme.Spacing.sm)
                    .frame(maxWidth: .infinity, alignment: .leading)
                    .background(LioTheme.surfaceSunken, in: RoundedRectangle(cornerRadius: LioTheme.Radius.small, style: .continuous))
                }
                ForEach(res.physicalMarkHits) { hit in
                    ViewThatFits(in: .horizontal) {
                        HStack(alignment: .top) {
                            Text(hit.zh)
                                .font(.footnote.weight(.semibold))
                            Spacer()
                            Text(hit.localized.localized(language))
                                .font(.caption)
                                .foregroundStyle(LioTheme.inkSecondary)
                                .multilineTextAlignment(.trailing)
                                .fixedSize(horizontal: false, vertical: true)
                        }
                        VStack(alignment: .leading, spacing: 2) {
                            Text(hit.zh)
                                .font(.footnote.weight(.semibold))
                            Text(hit.localized.localized(language))
                                .font(.caption)
                                .foregroundStyle(LioTheme.inkSecondary)
                                .fixedSize(horizontal: false, vertical: true)
                        }
                    }
                    .padding(LioTheme.Spacing.xs)
                    .frame(maxWidth: .infinity, alignment: .leading)
                    .background(LioTheme.surfaceSunken, in: RoundedRectangle(cornerRadius: LioTheme.Radius.small, style: .continuous))
                }
            }
        }
        .padding(LioTheme.Spacing.md)
        .frame(maxWidth: .infinity, alignment: .leading)
        .lioCard(RoundedRectangle(cornerRadius: LioTheme.Radius.card, style: .continuous))
    }

    private var tradeLensOutputCard: some View {
        let res = LioSurvivalBridgeData.analyzeTradeBargainAnchor(inputText: lensOCRText, language: language)
        return VStack(alignment: .leading, spacing: LioTheme.Spacing.sm) {
            Text(res.disclaimer)
                .font(.caption)
                .foregroundStyle(LioTheme.inkSecondary)
                .fixedSize(horizontal: false, vertical: true)

            if res.blockedForPII {
                Text(LioSurvivalBridgeCopy.piiBlockedNotice(language))
                    .font(.caption.weight(.semibold))
                    .foregroundStyle(LioTheme.vermilion)
                    .fixedSize(horizontal: false, vertical: true)
            } else if res.counterfeitBlocked {
                Text(LioSurvivalBridgeCopy.counterfeitBlockedNotice(language))
                    .font(.caption.weight(.bold))
                    .foregroundStyle(LioTheme.vermilion)
                    .fixedSize(horizontal: false, vertical: true)
                    .padding(LioTheme.Spacing.sm)
                    .frame(maxWidth: .infinity, alignment: .leading)
                    .background(LioTheme.surfaceSunken, in: RoundedRectangle(cornerRadius: LioTheme.Radius.small, style: .continuous))
                    .accessibilityIdentifier("lio.survival.lens.trade.counterfeit-blocked")
            } else if res.kickbackBlocked {
                Text(LioSurvivalBridgeCopy.guideCommissionBlockedNotice(language))
                    .font(.caption.weight(.bold))
                    .foregroundStyle(LioTheme.vermilion)
                    .fixedSize(horizontal: false, vertical: true)
                    .padding(LioTheme.Spacing.sm)
                    .frame(maxWidth: .infinity, alignment: .leading)
                    .background(LioTheme.surfaceSunken, in: RoundedRectangle(cornerRadius: LioTheme.Radius.small, style: .continuous))
                    .accessibilityIdentifier("lio.survival.lens.trade.kickback-blocked")
            } else {
                ForEach(res.anchors) { anchor in
                    VStack(alignment: .leading, spacing: LioTheme.Spacing.xs) {
                        Text(anchor.title.localized(language))
                            .font(.subheadline.weight(.bold))
                            .fixedSize(horizontal: false, vertical: true)
                        Text(anchor.zhName)
                            .font(.caption)
                            .foregroundStyle(LioTheme.inkSecondary)
                            .fixedSize(horizontal: false, vertical: true)
                        Text("¥\(anchor.wholesaleMinCNY)–¥\(anchor.wholesaleMaxCNY) / ¥\(anchor.retailMinCNY)–¥\(anchor.retailMaxCNY)")
                            .font(.footnote.weight(.semibold).monospacedDigit())
                            .foregroundStyle(LioTheme.jade)
                        Text(anchor.qualityCheckpoints.localized(language))
                            .font(.caption)
                            .foregroundStyle(LioTheme.inkSecondary)
                            .fixedSize(horizontal: false, vertical: true)
                        Button {
                            presentedCard = PresentedCard(
                                title: anchor.title.localized(language),
                                content: anchor.showCardContent(language: language),
                                identifierPrefix: "lio.survival.trade-card.\(anchor.id)"
                            )
                        } label: {
                            Label(LioSurvivalBridgeCopy.showBrightFaceButton(language), systemImage: "rectangle.portrait.and.arrow.right")
                                .fixedSize(horizontal: false, vertical: true)
                                .frame(maxWidth: .infinity, minHeight: 44)
                        }
                        .buttonStyle(LioSecondaryButtonStyle())
                    }
                    .padding(LioTheme.Spacing.sm)
                    .frame(maxWidth: .infinity, alignment: .leading)
                    .background(LioTheme.surfaceSunken, in: RoundedRectangle(cornerRadius: LioTheme.Radius.small, style: .continuous))
                }
            }
        }
        .padding(LioTheme.Spacing.md)
        .frame(maxWidth: .infinity, alignment: .leading)
        .lioCard(RoundedRectangle(cornerRadius: LioTheme.Radius.card, style: .continuous))
    }

    // MARK: - Cancellable Background On-Device Apple Vision OCR (Downsampled + EXIF Orientation)

    private func startOnDeviceOCR(for item: PhotosPickerItem, target: OCRTarget) {
        ocrTask?.cancel()
        isScanningQR = (target == .tableQR)
        isScanningLens = (target == .lensTrio)
        switch target {
        case .tableQR:
            qrOCRStatusNotice = nil
        case .lensTrio:
            lensOCRStatusNotice = nil
        }
        let currentLanguage = language
        ocrTask = Task {
            let outcome = await Self.recognizeTextInBackground(from: item)
            guard !Task.isCancelled else { return }
            await MainActor.run {
                switch target {
                case .tableQR:
                    isScanningQR = false
                    switch outcome {
                    case .recognized(let text):
                        qrOCRText = text
                        qrOCRStatusNotice = nil
                    case .noTextFound:
                        qrOCRStatusNotice = LioSurvivalBridgeCopy.ocrNoTextFoundNotice(currentLanguage)
                    case .loadFailed:
                        qrOCRStatusNotice = LioSurvivalBridgeCopy.ocrLoadFailedNotice(currentLanguage)
                    case .cancelled:
                        break
                    }
                case .lensTrio:
                    isScanningLens = false
                    switch outcome {
                    case .recognized(let text):
                        lensOCRText = text
                        lensOCRStatusNotice = nil
                    case .noTextFound:
                        lensOCRStatusNotice = LioSurvivalBridgeCopy.ocrNoTextFoundNotice(currentLanguage)
                    case .loadFailed:
                        lensOCRStatusNotice = LioSurvivalBridgeCopy.ocrLoadFailedNotice(currentLanguage)
                    case .cancelled:
                        break
                    }
                }
            }
        }
    }

    private static func recognizeTextInBackground(from item: PhotosPickerItem) async -> OnDeviceOCROutcome {
        guard let rawData = try? await item.loadTransferable(type: Data.self),
              !rawData.isEmpty,
              rawData.count <= maxOCRImageBytes else {
            return Task.isCancelled ? .cancelled : .loadFailed
        }
        guard !Task.isCancelled else { return .cancelled }

        let pixelLimit = maxOCRPixelSize
        let worker = Task.detached(priority: .userInitiated) { () -> OnDeviceOCROutcome in
            guard !Task.isCancelled else { return .cancelled }
            guard let source = CGImageSourceCreateWithData(rawData as CFData, nil) else {
                return .loadFailed
            }
            let thumbOptions: [CFString: Any] = [
                kCGImageSourceCreateThumbnailFromImageAlways: true,
                kCGImageSourceCreateThumbnailWithTransform: true,
                kCGImageSourceThumbnailMaxPixelSize: pixelLimit,
                kCGImageSourceShouldCacheImmediately: false,
            ]
            guard let cgImage = CGImageSourceCreateThumbnailAtIndex(source, 0, thumbOptions as CFDictionary) else {
                return .loadFailed
            }
            guard !Task.isCancelled else { return .cancelled }

            let request = VNRecognizeTextRequest()
            request.recognitionLanguages = ["zh-Hans", "en-US"]
            request.recognitionLevel = .accurate
            request.usesLanguageCorrection = true
            let handler = VNImageRequestHandler(cgImage: cgImage, options: [:])
            do {
                try handler.perform([request])
            } catch {
                return Task.isCancelled ? .cancelled : .loadFailed
            }
            guard !Task.isCancelled else { return .cancelled }
            let joined = (request.results ?? [])
                .compactMap { $0.topCandidates(1).first?.string }
                .joined(separator: "\n")
                .trimmingCharacters(in: .whitespacesAndNewlines)
            return joined.isEmpty ? .noTextFound : .recognized(joined)
        }
        return await withTaskCancellationHandler {
            await worker.value
        } onCancel: {
            worker.cancel()
        }
    }
}
#endif
