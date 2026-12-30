#if os(iOS)
import PhotosUI
import SwiftUI
import UIKit
import Vision

/// Build 113-D (`#2969`): Native 8-language Super-App Survival Bridge, AI Lens Trio & Expense Pack hub.
///
/// Zero external paid APIs: all table-QR glossary matching, Vision OCR recognition, GB 7718 allergen scanning,
/// OTC literal label translation, legitimate trade anchor matching, and CSV export execute 100% on-device.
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

    private struct PresentedCard: Identifiable {
        let id = UUID()
        let title: String
        let content: LioShowCardContent
        let identifierPrefix: String
    }

    public let language: LioLanguage
    public var isExpensePackEnabled: Bool

    @State private var selectedTab: Tab = .tableQRAllergy
    @State private var selectedQRCategory: LioTableQRCategory? = nil
    @State private var qrOCRText: String = ""
    @State private var qrPhotoItem: PhotosPickerItem?

    @State private var selectedAllergens: Set<LioFoodAllergen> = [.peanut]
    @State private var selectedDietary: Set<LioSurvivalDietaryPreference> = []

    @State private var selectedLensMode: LioLensTrioMode = .menuIngredients
    @State private var lensOCRText: String = ""
    @State private var lensPhotoItem: PhotosPickerItem?
    @State private var isScanningImage: Bool = false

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
            Task { await recognizeOnDeviceText(from: newItem) { recognized in qrOCRText = recognized } }
        }
        .onChange(of: lensPhotoItem) { _, newItem in
            guard let newItem else { return }
            Task { await recognizeOnDeviceText(from: newItem) { recognized in lensOCRText = recognized } }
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
                            .lineLimit(2)
                            .minimumScaleFactor(0.85)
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

            TextField(
                language.pick(
                    en: "Paste Chinese menu buttons or scan a screenshot (e.g. 堂食 免辣 结账)",
                    zh: "粘贴点餐页中文字段或本机识别截屏（如：堂食 免辣 少冰 下单）",
                    fr: "Colle des boutons chinois ou scanne une capture (ex. 堂食 免辣)",
                    ja: "注文画面の中国語を貼り付け、またはスクショ認識（例：堂食 免辣）",
                    ru: "Вставь китайские кнопки или выбери скриншот (напр. 堂食 免辣)",
                    es: "Pega botones chinos o escanea una captura (ej. 堂食 免辣)",
                    ko: "주문 화면 중국어 붙여넣기 또는 스크린샷 인식 (예: 堂食 免辣)",
                    de: "Chinesische Schaltflächen einfügen oder Screenshot lokal erkennen (z. B. 堂食 免辣)"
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
                .lineLimit(2)
                .minimumScaleFactor(0.85)
                .frame(maxWidth: .infinity, minHeight: 44)
        }
        .buttonStyle(LioSecondaryButtonStyle())
        .accessibilityIdentifier("lio.survival.qr.photo-picker")
    }

    private var qrSampleButton: some View {
        Button {
            qrOCRText = LioSurvivalBridgeData.sampleTableQROCR
        } label: {
            Label(LioSurvivalBridgeCopy.loadSampleButton(language), systemImage: "sparkles")
                .lineLimit(2)
                .minimumScaleFactor(0.85)
                .frame(maxWidth: .infinity, minHeight: 44)
        }
        .buttonStyle(LioSecondaryButtonStyle())
        .accessibilityIdentifier("lio.survival.qr.sample")
    }

    private func categoryFilterPill(_ category: LioTableQRCategory?, label: String) -> some View {
        let selected = selectedQRCategory == category && qrOCRText.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty
        return Button {
            qrOCRText = ""
            selectedQRCategory = category
        } label: {
            Text(label)
                .font(.caption.weight(selected ? .semibold : .medium))
                .foregroundStyle(selected ? LioTheme.onVermilion : LioTheme.ink)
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

            LazyVGrid(columns: [GridItem(.adaptive(minimum: 130), spacing: LioTheme.Spacing.xs)], spacing: LioTheme.Spacing.xs) {
                ForEach(LioFoodAllergen.allCases) { allergen in
                    let isOn = selectedAllergens.contains(allergen)
                    Button {
                        if isOn { selectedAllergens.remove(allergen) } else { selectedAllergens.insert(allergen) }
                    } label: {
                        Text(allergen.title(language))
                            .font(.caption.weight(isOn ? .semibold : .regular))
                            .foregroundStyle(isOn ? LioTheme.onVermilion : LioTheme.ink)
                            .multilineTextAlignment(.center)
                            .lineLimit(2)
                            .minimumScaleFactor(0.85)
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

            LazyVGrid(columns: [GridItem(.adaptive(minimum: 130), spacing: LioTheme.Spacing.xs)], spacing: LioTheme.Spacing.xs) {
                ForEach(LioSurvivalDietaryPreference.allCases) { pref in
                    let isOn = selectedDietary.contains(pref)
                    Button {
                        if isOn { selectedDietary.remove(pref) } else { selectedDietary.insert(pref) }
                    } label: {
                        Text(pref.title(language))
                            .font(.caption.weight(isOn ? .semibold : .regular))
                            .foregroundStyle(isOn ? LioTheme.onVermilion : LioTheme.ink)
                            .multilineTextAlignment(.center)
                            .lineLimit(2)
                            .minimumScaleFactor(0.85)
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
                        .lineLimit(2)
                        .minimumScaleFactor(0.85)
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
                                    .lineLimit(2)
                                    .minimumScaleFactor(0.85)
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

                if isScanningImage {
                    ProgressView()
                        .frame(maxWidth: .infinity, alignment: .center)
                }

                TextField(
                    language.pick(
                        en: "Scan photo on-device or paste Chinese label text here",
                        zh: "本机拍照/选图识别，或直接粘贴菜单/药盒/特产文字",
                        fr: "Scanne une photo ou colle du texte chinois ici",
                        ja: "端末内で写真認識、または中国語テキストを入力",
                        ru: "Распознай фото на устройстве или вставь текст на китайском",
                        es: "Escanea una foto o pega texto en chino aquí",
                        ko: "기기 내 사진 인식 또는 중국어 문구 붙여넣기",
                        de: "Foto lokal erkennen oder chinesischen Text hier einfügen"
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
            Label(LioSurvivalBridgeCopy.scanScreenshotButton(language), systemImage: "camera.viewfinder")
                .lineLimit(2)
                .minimumScaleFactor(0.85)
                .frame(maxWidth: .infinity, minHeight: 44)
        }
        .buttonStyle(LioSecondaryButtonStyle())
        .accessibilityIdentifier("lio.survival.lens.photo-picker")
    }

    private var lensSampleButton: some View {
        Button {
            switch selectedLensMode {
            case .menuIngredients: lensOCRText = LioSurvivalBridgeData.sampleMenuOCR
            case .otcPackaging: lensOCRText = LioSurvivalBridgeData.sampleOTCOCR
            case .tradeBargainAnchor: lensOCRText = LioSurvivalBridgeData.sampleTradeOCR
            }
        } label: {
            Label(LioSurvivalBridgeCopy.loadSampleButton(language), systemImage: "sparkles")
                .lineLimit(2)
                .minimumScaleFactor(0.85)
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
                        HStack {
                            Text(item.name.localized(language))
                                .font(.subheadline.weight(.bold))
                                .foregroundStyle(LioTheme.vermilion)
                            Spacer()
                            Text(item.gb7718Code)
                                .font(.caption2.monospaced())
                                .foregroundStyle(LioTheme.inkSecondary)
                        }
                        if !item.directMatches.isEmpty {
                            Text(item.directMatches.joined(separator: " · "))
                                .font(.caption.weight(.semibold))
                        }
                        if !item.hiddenSauceMatches.isEmpty {
                            Text(item.hiddenSauceMatches.joined(separator: " · "))
                                .font(.caption)
                                .foregroundStyle(LioTheme.gold)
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
                        Text(section.rawZHLines.joined(separator: "\n"))
                            .font(.footnote)
                            .fixedSize(horizontal: false, vertical: true)
                    }
                    .padding(LioTheme.Spacing.sm)
                    .frame(maxWidth: .infinity, alignment: .leading)
                    .background(LioTheme.surfaceSunken, in: RoundedRectangle(cornerRadius: LioTheme.Radius.small, style: .continuous))
                }
                ForEach(res.glossaryHits) { hit in
                    HStack(alignment: .top) {
                        Text(hit.zh)
                            .font(.footnote.weight(.semibold))
                        Spacer()
                        Text(hit.enLiteral)
                            .font(.caption)
                            .foregroundStyle(LioTheme.inkSecondary)
                            .multilineTextAlignment(.trailing)
                            .fixedSize(horizontal: false, vertical: true)
                    }
                    .padding(LioTheme.Spacing.xs)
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
            } else {
                ForEach(res.anchors) { anchor in
                    VStack(alignment: .leading, spacing: LioTheme.Spacing.xs) {
                        Text(anchor.title.localized(language))
                            .font(.subheadline.weight(.bold))
                            .fixedSize(horizontal: false, vertical: true)
                        Text(anchor.zhName)
                            .font(.caption)
                            .foregroundStyle(LioTheme.inkSecondary)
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
                                .lineLimit(2)
                                .minimumScaleFactor(0.85)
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

    // MARK: - On-Device Apple Vision OCR (100% Offline, Zero Paid External API)

    private func recognizeOnDeviceText(from item: PhotosPickerItem, onComplete: @escaping @MainActor (String) -> Void) async {
        isScanningImage = true
        defer { isScanningImage = false }
        guard let rawData = try? await item.loadTransferable(type: Data.self),
              let uiImage = UIImage(data: rawData),
              let cgImage = uiImage.cgImage else {
            return
        }
        let recognized = await Task.detached(priority: .userInitiated) { () -> String in
            let request = VNRecognizeTextRequest()
            request.recognitionLanguages = ["zh-Hans", "en-US"]
            request.recognitionLevel = .accurate
            request.usesLanguageCorrection = true
            let handler = VNImageRequestHandler(cgImage: cgImage, options: [:])
            try? handler.perform([request])
            let observations = request.results ?? []
            return observations
                .compactMap { $0.topCandidates(1).first?.string }
                .joined(separator: "\n")
        }.value
        await MainActor.run {
            onComplete(recognized)
        }
    }
}
#endif
