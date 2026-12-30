#if os(iOS)
import SwiftUI

/// Native 8-language `#B02 China Care & Wellness Bridge` screen.
///
/// Free L0 offline administrative navigation tool:
/// 1. **Hospitals**: 6-city official public Grade-A Tertiary international windows (ADR-0018 neutral:
///    `officialOnly: true`, `partnerLinks: false`, 0% commission) + 120/12320/12345/12315 hotlines.
/// 2. **Escort Rules**: `GB/T 47801-2026` 12 permitted positive administrative duties vs. 7 prohibited redlines.
/// 3. **GOP & Prep**: Ephemeral in-memory (zero-PII, zero shared persistent storage) checklist for international commercial
///    insurance direct billing, e-invoices/record copying, checkup logistics, and non-clinical cultural wellness.
/// 4. **Show Cards**: 4 high-contrast BrightFace pure Simplified Chinese hospital front-desk cards (reusing
///    `LioShowCardSheet` / `LioShowCardBrightFace`, strictly single greeting & single thanks).
public struct LioCareBridgeView: View {
    public enum SectionTab: String, CaseIterable, Identifiable {
        case hospitals
        case escortRules
        case gopPrep
        case showCards

        public var id: String { rawValue }

        func title(_ language: LioLanguage) -> String {
            switch self {
            case .hospitals:
                language.pick(
                    en: "Public 3A",
                    zh: "公立三甲",
                    fr: "Hôpitaux 3A",
                    ja: "公立三甲",
                    ru: "Госбольницы",
                    es: "Hospitales",
                    ko: "공립 삼갑",
                    de: "3A-Kliniken"
                )
            case .escortRules:
                language.pick(
                    en: "Escort Rules",
                    zh: "陪诊边界",
                    fr: "Accompagnant",
                    ja: "付添基準",
                    ru: "Сопровождение",
                    es: "Acompañante",
                    ko: "동행 기준",
                    de: "Begleitung"
                )
            case .gopPrep:
                language.pick(
                    en: "GOP & Prep",
                    zh: "商保与准备",
                    fr: "GOP & Prép.",
                    ja: "GOP・準備",
                    ru: "GOP и чекап",
                    es: "GOP y prep.",
                    ko: "GOP·준비",
                    de: "GOP & Check"
                )
            case .showCards:
                language.pick(
                    en: "Show Cards",
                    zh: "前台出示卡",
                    fr: "Cartes accueil",
                    ja: "窓口カード",
                    ru: "Карточки",
                    es: "Tarjetas",
                    ko: "창구 카드",
                    de: "Zeigekarten"
                )
            }
        }
    }

    private struct PresentedCard: Identifiable {
        let id = UUID()
        let card: LioCareShowCard
    }

    let language: LioLanguage

    @Environment(\.dynamicTypeSize) private var typeSize
    @Environment(\.openURL) private var openURL

    @State private var selectedTab: SectionTab = .hospitals
    @State private var selectedCity: LioCareCity = .beijing
    /// Strictly ephemeral in-memory checklist ticks — zero PII uploaded, zero disk/shared persistence.
    @State private var checkedPrepIDs: Set<String> = []
    @State private var presentedCard: PresentedCard?

    public init(language: LioLanguage) {
        self.language = language
    }

    public var body: some View {
        VStack(spacing: 0) {
            tabBar
                .padding(.horizontal, LioTheme.Spacing.md)
                .padding(.vertical, LioTheme.Spacing.xs)
            ScrollView {
                VStack(alignment: .leading, spacing: LioTheme.Spacing.md) {
                    nonClinicalDisclaimerBanner
                    switch selectedTab {
                    case .hospitals:
                        hospitalsSection
                        hotlinesSection
                    case .escortRules:
                        escortRulesSection
                    case .gopPrep:
                        gopPrepSection
                    case .showCards:
                        showCardsSection
                    }
                    neutralityFooter
                }
                .padding(.horizontal, LioTheme.Spacing.md)
                .padding(.vertical, LioTheme.Spacing.md)
            }
        }
        .background(LioTheme.paper)
        .foregroundStyle(LioTheme.ink)
        .navigationTitle(LioCareBridgeData.entryTitle.text(language))
        .navigationBarTitleDisplayMode(.inline)
        .lioHidesTabBar()
        .fullScreenCover(item: $presentedCard) { item in
            LioShowCardSheet(
                language: language,
                content: item.card.showCardContent(language: language),
                title: item.card.title.text(language),
                identifierPrefix: "lio.care-bridge.card." + item.card.id
            )
        }
    }

    // MARK: - Section Tab Bar

    private var tabBar: some View {
        let cols = typeSize.isAccessibilitySize ? 2 : 4
        return LazyVGrid(
            columns: Array(repeating: GridItem(.flexible(), spacing: LioTheme.Spacing.xs), count: cols),
            spacing: LioTheme.Spacing.xs
        ) {
            ForEach(SectionTab.allCases) { tab in
                let isSelected = (tab == selectedTab)
                let label = tab.title(language)
                Button {
                    selectedTab = tab
                } label: {
                    Text(verbatim: label)
                        .font(.caption.weight(.semibold))
                        .foregroundStyle(isSelected ? LioTheme.onVermilion : LioTheme.ink)
                        .multilineTextAlignment(.center)
                        .fixedSize(horizontal: false, vertical: true)
                        .padding(.horizontal, LioTheme.Spacing.xs)
                        .padding(.vertical, LioTheme.Spacing.xs)
                        .frame(maxWidth: .infinity, minHeight: 44)
                        .background(
                            isSelected ? LioTheme.vermilion : LioTheme.surfaceSunken,
                            in: RoundedRectangle(cornerRadius: LioTheme.Radius.small, style: .continuous)
                        )
                }
                .buttonStyle(.plain)
                .accessibilityLabel(label)
                .accessibilityAddTraits(isSelected ? .isSelected : [])
                .accessibilityIdentifier("lio.care-bridge.tab." + tab.rawValue)
            }
        }
    }

    // MARK: - Non-Clinical Disclaimer + Quick 120 Bar

    private var nonClinicalDisclaimerBanner: some View {
        let actionLayout = typeSize.isAccessibilitySize
            ? AnyLayout(VStackLayout(alignment: .leading, spacing: LioTheme.Spacing.xs))
            : AnyLayout(HStackLayout(spacing: LioTheme.Spacing.xs))
        return VStack(alignment: .leading, spacing: LioTheme.Spacing.sm) {
            HStack(alignment: .top, spacing: LioTheme.Spacing.xs) {
                Image(systemName: "exclamationmark.shield.fill")
                    .foregroundStyle(LioTheme.vermilion)
                    .accessibilityHidden(true)
                Text(verbatim: LioCareBridgeData.nonClinicalDisclaimer.text(language))
                    .font(.caption.weight(.medium))
                    .foregroundStyle(LioTheme.ink)
                    .fixedSize(horizontal: false, vertical: true)
            }

            actionLayout {
                Button {
                    dialNumber("120")
                } label: {
                    Label(
                        language.pick(
                            en: "Emergency 120",
                            zh: "紧急拨打 120",
                            fr: "Urgence 120",
                            ja: "緊急通報 120",
                            ru: "Скорая 120",
                            es: "Urgencias 120",
                            ko: "응급 신고 120",
                            de: "Notruf 120"
                        ),
                        systemImage: "phone.fill"
                    )
                    .font(.caption.weight(.bold))
                    .foregroundStyle(LioTheme.onVermilion)
                    .fixedSize(horizontal: false, vertical: true)
                    .multilineTextAlignment(.leading)
                    .padding(.horizontal, LioTheme.Spacing.sm)
                    .padding(.vertical, LioTheme.Spacing.xs)
                    .frame(
                        maxWidth: typeSize.isAccessibilitySize ? .infinity : nil,
                        minHeight: 44,
                        alignment: typeSize.isAccessibilitySize ? .leading : .center
                    )
                    .background(
                        LioTheme.vermilion,
                        in: RoundedRectangle(cornerRadius: LioTheme.Radius.small, style: .continuous)
                    )
                }
                .buttonStyle(.plain)
                .accessibilityLabel(
                    language.pick(
                        en: "Call 120 medical emergency ambulance",
                        zh: "立即拨打 120 医疗急救电话",
                        fr: "Appeler l’ambulance médicale 120",
                        ja: "120番の医療救急車へ発信",
                        ru: "Позвонить в скорую помощь 120",
                        es: "Llamar a la ambulancia de urgencias 120",
                        ko: "120 의료 응급 구급대 전화 걸기",
                        de: "Medizinischen Notruf 120 anrufen"
                    )
                )
                .accessibilityIdentifier("lio.care-bridge.call-120")

                if let emergencyCard = LioCareBridgeData.showCards.last {
                    Button {
                        presentedCard = PresentedCard(card: emergencyCard)
                    } label: {
                        Label(
                            language.pick(
                                en: "120 Card",
                                zh: "120 求助卡",
                                fr: "Carte 120",
                                ja: "120 カード",
                                ru: "Карта 120",
                                es: "Tarjeta 120",
                                ko: "120 카드",
                                de: "120-Karte"
                            ),
                            systemImage: "rectangle.portrait.and.arrow.right"
                        )
                        .font(.caption.weight(.semibold))
                        .foregroundStyle(LioTheme.ink)
                        .fixedSize(horizontal: false, vertical: true)
                        .multilineTextAlignment(.leading)
                        .padding(.horizontal, LioTheme.Spacing.sm)
                        .padding(.vertical, LioTheme.Spacing.xs)
                        .frame(
                            maxWidth: typeSize.isAccessibilitySize ? .infinity : nil,
                            minHeight: 44,
                            alignment: typeSize.isAccessibilitySize ? .leading : .center
                        )
                        .background(
                            LioTheme.surface,
                            in: RoundedRectangle(cornerRadius: LioTheme.Radius.small, style: .continuous)
                        )
                        .overlay {
                            RoundedRectangle(cornerRadius: LioTheme.Radius.small, style: .continuous)
                                .stroke(LioTheme.hairline, lineWidth: LioTheme.outlineWidth)
                        }
                    }
                    .buttonStyle(.plain)
                    .accessibilityLabel(emergencyCard.title.text(language))
                    .accessibilityIdentifier("lio.care-bridge.quick-120-card")
                }
            }
        }
        .padding(LioTheme.Spacing.sm)
        .frame(maxWidth: .infinity, alignment: .leading)
        .background(
            LioTheme.surfaceSunken,
            in: RoundedRectangle(cornerRadius: LioTheme.Radius.small, style: .continuous)
        )
        .accessibilityIdentifier("lio.care-bridge.disclaimer")
    }

    // MARK: - Tab 1: 6-City Public Grade-A Tertiary Official Windows + Hotlines

    private var hospitalsSection: some View {
        let cityCols = typeSize.isAccessibilitySize ? 2 : 3
        let activeHospitals = LioCareBridgeData.hospitals(for: selectedCity)
        return VStack(alignment: .leading, spacing: LioTheme.Spacing.sm) {
            HStack(spacing: LioTheme.Spacing.xs) {
                Image(systemName: "building.columns.fill")
                    .foregroundStyle(LioTheme.jade)
                    .accessibilityHidden(true)
                Text(verbatim: LioCareBridgeData.adr0018Badge.text(language))
                    .font(.caption.weight(.bold))
                    .foregroundStyle(LioTheme.jade)
                    .fixedSize(horizontal: false, vertical: true)
            }
            .padding(.horizontal, LioTheme.Spacing.sm)
            .padding(.vertical, LioTheme.Spacing.xs)
            .background(LioTheme.surfaceSunken, in: Capsule())
            .accessibilityIdentifier("lio.care-bridge.adr0018-badge")

            LazyVGrid(
                columns: Array(repeating: GridItem(.flexible(), spacing: LioTheme.Spacing.xs), count: cityCols),
                spacing: LioTheme.Spacing.xs
            ) {
                ForEach(LioCareCity.allCases) { city in
                    let isSelected = (city == selectedCity)
                    let title = city.title(language)
                    Button {
                        selectedCity = city
                    } label: {
                        Text(verbatim: title)
                            .font(.subheadline.weight(.semibold))
                            .foregroundStyle(isSelected ? LioTheme.onVermilion : LioTheme.ink)
                            .multilineTextAlignment(.center)
                            .fixedSize(horizontal: false, vertical: true)
                            .padding(.horizontal, LioTheme.Spacing.xs)
                            .frame(maxWidth: .infinity, minHeight: 44)
                            .background(
                                isSelected ? LioTheme.vermilion : LioTheme.surfaceSunken,
                                in: RoundedRectangle(cornerRadius: LioTheme.Radius.small, style: .continuous)
                            )
                    }
                    .buttonStyle(.plain)
                    .accessibilityLabel(title)
                    .accessibilityAddTraits(isSelected ? .isSelected : [])
                    .accessibilityIdentifier("lio.care-bridge.city." + city.rawValue)
                }
            }

            Text(verbatim: selectedCity.tagline(language))
                .font(.footnote)
                .foregroundStyle(LioTheme.inkSecondary)
                .fixedSize(horizontal: false, vertical: true)

            ForEach(activeHospitals) { hospital in
                hospitalCard(hospital)
            }
        }
    }

    private func hospitalCard(_ hospital: LioCareHospitalWindow) -> some View {
        let badgeLayout = typeSize.isAccessibilitySize
            ? AnyLayout(VStackLayout(alignment: .leading, spacing: LioTheme.Spacing.xs))
            : AnyLayout(HStackLayout(spacing: LioTheme.Spacing.xs))
        let officialHost = URL(string: hospital.officialURL)?.host ?? hospital.officialURL
        return VStack(alignment: .leading, spacing: LioTheme.Spacing.xs) {
            Text(verbatim: hospital.name.text(language))
                .font(.headline.weight(.bold))
                .foregroundStyle(LioTheme.ink)
                .fixedSize(horizontal: false, vertical: true)
                .accessibilityAddTraits(.isHeader)

            if language != .chinese {
                Text(verbatim: hospital.nameZH)
                    .font(.caption.weight(.medium))
                    .foregroundStyle(LioTheme.inkSecondary)
                    .fixedSize(horizontal: false, vertical: true)
            }

            badgeLayout {
                badgePill(
                    text: language.pick(
                        en: "Official Public",
                        zh: "公立三甲官方",
                        fr: "Public officiel",
                        ja: "公立公式",
                        ru: "Госбольница",
                        es: "Público oficial",
                        ko: "공립 공식",
                        de: "Staatlich offiziell"
                    ),
                    tint: LioTheme.jade
                )
                if hospital.directBillingDesk {
                    badgePill(
                        text: language.pick(
                            en: "GOP Desk",
                            zh: "商保直付窗",
                            fr: "Guichet GOP",
                            ja: "商保窓口",
                            ru: "Окно GOP",
                            es: "Ventanilla GOP",
                            ko: "상업보험 창구",
                            de: "GOP-Schalter"
                        ),
                        tint: LioTheme.porcelain
                    )
                }
            }

            VStack(alignment: .leading, spacing: LioTheme.Spacing.xxs) {
                Text(verbatim: hospital.addressZH)
                    .font(.footnote.weight(.semibold))
                    .foregroundStyle(LioTheme.ink)
                    .fixedSize(horizontal: false, vertical: true)
                Text(verbatim: hospital.addressEN)
                    .font(.caption)
                    .foregroundStyle(LioTheme.inkSecondary)
                    .fixedSize(horizontal: false, vertical: true)
            }

            if !hospital.phones.isEmpty {
                VStack(alignment: .leading, spacing: LioTheme.Spacing.xxs) {
                    ForEach(hospital.phones, id: \.self) { phone in
                        Button {
                            dialNumber(phone)
                        } label: {
                            HStack(spacing: LioTheme.Spacing.xs) {
                                Image(systemName: "phone.fill")
                                    .font(.caption.weight(.semibold))
                                    .foregroundStyle(LioTheme.porcelain)
                                    .accessibilityHidden(true)
                                Text(verbatim: phone)
                                    .font(.subheadline.weight(.semibold))
                                    .monospacedDigit()
                                    .foregroundStyle(LioTheme.porcelain)
                                Spacer(minLength: 0)
                            }
                            .padding(.horizontal, LioTheme.Spacing.sm)
                            .frame(maxWidth: .infinity, minHeight: 44, alignment: .leading)
                            .background(
                                LioTheme.surfaceSunken,
                                in: RoundedRectangle(cornerRadius: LioTheme.Radius.small, style: .continuous)
                            )
                        }
                        .buttonStyle(.plain)
                        .accessibilityLabel(
                            language.pick(
                                en: "Call \(hospital.name.en) at \(phone)",
                                zh: "拨打\(hospital.nameZH)电话 \(phone)",
                                fr: "Appeler \(hospital.name.fr) au \(phone)",
                                ja: "\(hospital.name.ja)（\(phone)）へ発信",
                                ru: "Позвонить в \(hospital.name.ru): \(phone)",
                                es: "Llamar a \(hospital.name.es) al \(phone)",
                                ko: "\(hospital.name.ko) 전화 \(phone) 걸기",
                                de: "\(hospital.name.de) unter \(phone) anrufen"
                            )
                        )
                    }
                }
            }

            if let email = hospital.officialEmail {
                Text(verbatim: email)
                    .font(.caption.weight(.medium))
                    .foregroundStyle(LioTheme.porcelain)
                    .textSelection(.enabled)
            }

            if let officialURL = URL(string: hospital.officialURL),
               officialURL.scheme == "https",
               !LioCareComplianceGuard.containsForbiddenIOSSteering(hospital.officialURL, surface: "ios")
            {
                let portalTitle = language.pick(
                    en: "Official Website: \(officialHost)",
                    zh: "官方网址：\(officialHost)",
                    fr: "Site officiel : \(officialHost)",
                    ja: "公式サイト：\(officialHost)",
                    ru: "Официальный сайт: \(officialHost)",
                    es: "Sitio oficial: \(officialHost)",
                    ko: "공식 웹사이트: \(officialHost)",
                    de: "Offizielle Website: \(officialHost)"
                )
                Button {
                    openURL(officialURL)
                } label: {
                    Label(portalTitle, systemImage: "globe")
                        .font(.footnote.weight(.semibold))
                        .foregroundStyle(LioTheme.porcelain)
                        .fixedSize(horizontal: false, vertical: true)
                        .multilineTextAlignment(.leading)
                        .padding(.horizontal, LioTheme.Spacing.sm)
                        .padding(.vertical, LioTheme.Spacing.xs)
                        .frame(maxWidth: .infinity, minHeight: 44, alignment: .leading)
                        .background(
                            LioTheme.surfaceSunken,
                            in: RoundedRectangle(cornerRadius: LioTheme.Radius.small, style: .continuous)
                        )
                }
                .buttonStyle(.plain)
                .accessibilityLabel(
                    language.pick(
                        en: "Open official public hospital website for \(hospital.name.en): \(officialHost)",
                        zh: "打开\(hospital.nameZH)官方公开网站 \(officialHost)",
                        fr: "Ouvrir le site officiel de \(hospital.name.fr) : \(officialHost)",
                        ja: "\(hospital.name.ja)の公式サイト（\(officialHost)）を開く",
                        ru: "Открыть официальный сайт \(hospital.name.ru): \(officialHost)",
                        es: "Abrir sitio oficial de \(hospital.name.es): \(officialHost)",
                        ko: "\(hospital.name.ko) 공식 웹사이트 열기: \(officialHost)",
                        de: "Offizielle Website von \(hospital.name.de) öffnen: \(officialHost)"
                    )
                )
                .accessibilityIdentifier("lio.care-bridge.hospital-url." + hospital.id)
            }

            Text(verbatim: hospital.bookingNote.text(language))
                .font(.footnote)
                .foregroundStyle(LioTheme.ink)
                .fixedSize(horizontal: false, vertical: true)

            Text(verbatim: hospital.gopNote.text(language))
                .font(.caption)
                .foregroundStyle(LioTheme.inkSecondary)
                .fixedSize(horizontal: false, vertical: true)

            HStack(alignment: .top, spacing: LioTheme.Spacing.xs) {
                Image(systemName: "info.circle.fill")
                    .font(.caption)
                    .foregroundStyle(LioTheme.gold)
                    .accessibilityHidden(true)
                Text(verbatim: hospital.warning.text(language))
                    .font(.caption)
                    .foregroundStyle(LioTheme.ink)
                    .fixedSize(horizontal: false, vertical: true)
            }
            .padding(LioTheme.Spacing.xs)
            .frame(maxWidth: .infinity, alignment: .leading)
            .background(
                LioTheme.surfaceSunken,
                in: RoundedRectangle(cornerRadius: LioTheme.Radius.small, style: .continuous)
            )

            if let firstCard = LioCareBridgeData.showCards.first {
                Button {
                    presentedCard = PresentedCard(card: firstCard)
                } label: {
                    Label(
                        language.pick(
                            en: "Open Passport Front-Desk Card",
                            zh: "出示外籍护照建档挂号卡",
                            fr: "Ouvrir la carte passeport accueil",
                            ja: "パスポート受付カードを開く",
                            ru: "Открыть карточку регистрации",
                            es: "Abrir tarjeta de pasaporte",
                            ko: "여권 접수 카드 열기",
                            de: "Pass-Anmeldekarte öffnen"
                        ),
                        systemImage: "rectangle.portrait.and.arrow.right"
                    )
                    .font(.footnote.weight(.semibold))
                    .foregroundStyle(LioTheme.onVermilion)
                    .fixedSize(horizontal: false, vertical: true)
                    .multilineTextAlignment(.leading)
                    .frame(maxWidth: .infinity, minHeight: 44)
                    .padding(.horizontal, LioTheme.Spacing.sm)
                    .padding(.vertical, LioTheme.Spacing.xs)
                    .background(
                        LioTheme.vermilion,
                        in: RoundedRectangle(cornerRadius: LioTheme.Radius.small, style: .continuous)
                    )
                }
                .buttonStyle(.plain)
                .accessibilityLabel(firstCard.title.text(language))
            }
        }
        .padding(LioTheme.Spacing.md)
        .frame(maxWidth: .infinity, alignment: .leading)
        .lioCard(RoundedRectangle(cornerRadius: LioTheme.Radius.card, style: .continuous))
        .accessibilityIdentifier("lio.care-bridge.hospital." + hospital.id)
    }

    private func badgePill(text: String, tint: Color) -> some View {
        Text(verbatim: text)
            .font(.caption2.weight(.bold))
            .foregroundStyle(tint)
            .fixedSize(horizontal: false, vertical: true)
            .padding(.horizontal, LioTheme.Spacing.xs)
            .padding(.vertical, LioTheme.Spacing.xxs)
            .background(LioTheme.surfaceSunken, in: Capsule())
    }

    private var hotlinesSection: some View {
        let rowLayout = typeSize.isAccessibilitySize
            ? AnyLayout(VStackLayout(alignment: .leading, spacing: LioTheme.Spacing.xs))
            : AnyLayout(HStackLayout(alignment: .center, spacing: LioTheme.Spacing.xs))
        return VStack(alignment: .leading, spacing: LioTheme.Spacing.xs) {
            Text(
                language.pick(
                    en: "Emergency & Public Hotlines",
                    zh: "急救与公开行政热线分流",
                    fr: "Urgences & lignes publiques",
                    ja: "救急・公的ホットライン案内",
                    ru: "Экстренные и городские линии",
                    es: "Urgencias y líneas públicas",
                    ko: "응급·공공 행정 핫라인",
                    de: "Notruf & öffentliche Hotlines"
                )
            )
            .font(.headline.weight(.bold))
            .foregroundStyle(LioTheme.ink)
            .accessibilityAddTraits(.isHeader)

            ForEach(LioCareBridgeData.hotlines) { hotline in
                VStack(alignment: .leading, spacing: LioTheme.Spacing.xxs) {
                    rowLayout {
                        Text(verbatim: hotline.title.text(language))
                            .font(.subheadline.weight(.bold))
                            .foregroundStyle(hotline.isEmergency ? LioTheme.vermilion : LioTheme.ink)
                            .fixedSize(horizontal: false, vertical: true)
                        if !typeSize.isAccessibilitySize {
                            Spacer(minLength: LioTheme.Spacing.xs)
                        }
                        Button {
                            dialNumber(hotline.number)
                        } label: {
                            Text(verbatim: hotline.number)
                                .font(.caption.weight(.bold))
                                .monospacedDigit()
                                .foregroundStyle(hotline.isEmergency ? LioTheme.onVermilion : LioTheme.porcelain)
                                .fixedSize(horizontal: false, vertical: true)
                                .padding(.horizontal, LioTheme.Spacing.sm)
                                .padding(.vertical, LioTheme.Spacing.xs)
                                .frame(minWidth: 56, minHeight: 44)
                                .background(
                                    hotline.isEmergency ? LioTheme.vermilion : LioTheme.surfaceSunken,
                                    in: Capsule()
                                )
                        }
                        .buttonStyle(.plain)
                        .accessibilityLabel(hotline.title.text(language))
                        .accessibilityIdentifier("lio.care-bridge.hotline." + hotline.number)
                    }
                    Text(verbatim: hotline.purpose.text(language))
                        .font(.footnote)
                        .foregroundStyle(LioTheme.ink)
                        .fixedSize(horizontal: false, vertical: true)
                    Text(verbatim: hotline.dialTip.text(language))
                        .font(.caption)
                        .foregroundStyle(LioTheme.inkSecondary)
                        .fixedSize(horizontal: false, vertical: true)
                }
                .padding(LioTheme.Spacing.sm)
                .frame(maxWidth: .infinity, alignment: .leading)
                .lioCard(RoundedRectangle(cornerRadius: LioTheme.Radius.small, style: .continuous))
            }
        }
    }

    // MARK: - Tab 2: GB/T 47801-2026 Escort Boundaries

    private var escortRulesSection: some View {
        VStack(alignment: .leading, spacing: LioTheme.Spacing.md) {
            VStack(alignment: .leading, spacing: LioTheme.Spacing.xs) {
                Text(verbatim: "GB/T 47801-2026")
                    .font(.headline.weight(.bold))
                    .foregroundStyle(LioTheme.porcelain)
                    .accessibilityAddTraits(.isHeader)
                Text(verbatim: LioCareBridgeData.peizhenHeader.text(language))
                    .font(.footnote)
                    .foregroundStyle(LioTheme.ink)
                    .fixedSize(horizontal: false, vertical: true)
            }
            .padding(LioTheme.Spacing.md)
            .frame(maxWidth: .infinity, alignment: .leading)
            .lioCard(RoundedRectangle(cornerRadius: LioTheme.Radius.card, style: .continuous))

            VStack(alignment: .leading, spacing: LioTheme.Spacing.xs) {
                Text(
                    language.pick(
                        en: "Permitted Administrative Duties (12)",
                        zh: "合规行政正面清单（12 项）",
                        fr: "Tâches administratives autorisées (12)",
                        ja: "許可される行政サポート（12項目）",
                        ru: "Разрешённая административная помощь (12)",
                        es: "Tareas administrativas permitidas (12)",
                        ko: "허용되는 행정 지원 범위 (12항목)",
                        de: "Erlaubte Verwaltungsaufgaben (12)"
                    )
                )
                .font(.headline.weight(.bold))
                .foregroundStyle(LioTheme.jade)
                .accessibilityAddTraits(.isHeader)

                ForEach(LioCareBridgeData.peizhenPositiveRules) { rule in
                    peizhenRuleRow(rule)
                }
            }

            VStack(alignment: .leading, spacing: LioTheme.Spacing.xs) {
                Text(
                    language.pick(
                        en: "Strictly Prohibited Clinical & Legal Redlines (7)",
                        zh: "绝对禁止越界的临床与法律红线（7 项）",
                        fr: "Interdictions cliniques & légales absolues (7)",
                        ja: "厳禁の臨床・法的レッドライン（7項目）",
                        ru: "Строго запрещённые клинические границы (7)",
                        es: "Líneas rojas clínicas y legales prohibidas (7)",
                        ko: "절대 금지 임상·법적 레드라인 (7항목)",
                        de: "Streng verbotene klinische Grenzen (7)"
                    )
                )
                .font(.headline.weight(.bold))
                .foregroundStyle(LioTheme.vermilion)
                .accessibilityAddTraits(.isHeader)

                ForEach(LioCareBridgeData.peizhenNegativeRules) { rule in
                    peizhenRuleRow(rule)
                }
            }
        }
    }

    private func peizhenRuleRow(_ rule: LioCarePeizhenRule) -> some View {
        let accent = rule.isAllowed ? LioTheme.jade : LioTheme.vermilion
        let symbol = rule.isAllowed ? "checkmark.circle.fill" : "xmark.octagon.fill"
        return HStack(alignment: .top, spacing: LioTheme.Spacing.sm) {
            Image(systemName: symbol)
                .foregroundStyle(accent)
                .accessibilityHidden(true)
            VStack(alignment: .leading, spacing: LioTheme.Spacing.xxs) {
                Text(verbatim: "\(rule.number). \(rule.title.text(language))")
                    .font(.subheadline.weight(.semibold))
                    .foregroundStyle(LioTheme.ink)
                    .fixedSize(horizontal: false, vertical: true)
                Text(verbatim: rule.detail.text(language))
                    .font(.caption)
                    .foregroundStyle(LioTheme.inkSecondary)
                    .fixedSize(horizontal: false, vertical: true)
            }
        }
        .padding(LioTheme.Spacing.sm)
        .frame(maxWidth: .infinity, alignment: .leading)
        .lioCard(RoundedRectangle(cornerRadius: LioTheme.Radius.small, style: .continuous))
    }

    // MARK: - Tab 3: Ephemeral In-Memory GOP, Checkup & Cultural Wellness Checklist

    private var gopPrepSection: some View {
        let total = LioCareBridgeData.prepItems.count
        let done = checkedPrepIDs.count
        let headerLayout = typeSize.isAccessibilitySize
            ? AnyLayout(VStackLayout(alignment: .leading, spacing: LioTheme.Spacing.xs))
            : AnyLayout(HStackLayout(alignment: .center, spacing: LioTheme.Spacing.xs))
        return VStack(alignment: .leading, spacing: LioTheme.Spacing.md) {
            VStack(alignment: .leading, spacing: LioTheme.Spacing.xs) {
                headerLayout {
                    Text(
                        language.pick(
                            en: "Checklist progress: \(done)/\(total)",
                            zh: "行政准备清单进度：\(done)/\(total)",
                            fr: "Avancement : \(done)/\(total)",
                            ja: "行政準備チェック：\(done)/\(total)",
                            ru: "Прогресс проверки: \(done)/\(total)",
                            es: "Progreso de lista: \(done)/\(total)",
                            ko: "행정 준비 진행률: \(done)/\(total)",
                            de: "Checklisten-Fortschritt: \(done)/\(total)"
                        )
                    )
                    .font(.subheadline.weight(.bold))
                    .monospacedDigit()
                    .foregroundStyle(LioTheme.ink)
                    .fixedSize(horizontal: false, vertical: true)
                    if !typeSize.isAccessibilitySize {
                        Spacer(minLength: LioTheme.Spacing.xs)
                    }
                    if !checkedPrepIDs.isEmpty {
                        Button {
                            checkedPrepIDs.removeAll()
                        } label: {
                            Text(
                                language.pick(
                                    en: "Reset",
                                    zh: "重置",
                                    fr: "Réinit.",
                                    ja: "リセット",
                                    ru: "Сброс",
                                    es: "Reiniciar",
                                    ko: "초기화",
                                    de: "Zurücksetzen"
                                )
                            )
                            .font(.caption.weight(.semibold))
                            .foregroundStyle(LioTheme.vermilion)
                            .fixedSize(horizontal: false, vertical: true)
                            .padding(.horizontal, LioTheme.Spacing.sm)
                            .frame(minWidth: 44, minHeight: 44)
                        }
                        .buttonStyle(.plain)
                        .accessibilityLabel(
                            language.pick(
                                en: "Reset checklist ticks",
                                zh: "重置清单勾选",
                                fr: "Réinitialiser la liste",
                                ja: "チェックリストをリセット",
                                ru: "Сбросить отметки списка",
                                es: "Reiniciar casillas de la lista",
                                ko: "체크리스트 선택 초기화",
                                de: "Checklisten-Haken zurücksetzen"
                            )
                        )
                    }
                }
                Text(verbatim: LioCareBridgeData.zeroPiiNotice.text(language))
                    .font(.caption)
                    .foregroundStyle(LioTheme.inkSecondary)
                    .fixedSize(horizontal: false, vertical: true)
            }
            .padding(LioTheme.Spacing.sm)
            .frame(maxWidth: .infinity, alignment: .leading)
            .background(
                LioTheme.surfaceSunken,
                in: RoundedRectangle(cornerRadius: LioTheme.Radius.small, style: .continuous)
            )

            ForEach(LioCarePrepCategory.allCases) { category in
                let items = LioCareBridgeData.prepItems.filter { $0.category == category }
                if !items.isEmpty {
                    VStack(alignment: .leading, spacing: LioTheme.Spacing.xs) {
                        Text(verbatim: category.title(language))
                            .font(.headline.weight(.bold))
                            .foregroundStyle(LioTheme.ink)
                            .accessibilityAddTraits(.isHeader)
                        ForEach(items) { item in
                            prepChecklistRow(item)
                        }
                    }
                }
            }
        }
    }

    private func prepChecklistRow(_ item: LioCarePrepItem) -> some View {
        let isChecked = checkedPrepIDs.contains(item.id)
        let title = item.title.text(language)
        return Button {
            if isChecked {
                checkedPrepIDs.remove(item.id)
            } else {
                checkedPrepIDs.insert(item.id)
            }
        } label: {
            HStack(alignment: .top, spacing: LioTheme.Spacing.sm) {
                Image(systemName: isChecked ? "checkmark.square.fill" : "square")
                    .font(.title3)
                    .foregroundStyle(isChecked ? LioTheme.jade : LioTheme.inkSecondary)
                    .frame(width: 28, height: 28)
                    .accessibilityHidden(true)
                VStack(alignment: .leading, spacing: LioTheme.Spacing.xxs) {
                    Text(verbatim: title)
                        .font(.subheadline.weight(.semibold))
                        .foregroundStyle(LioTheme.ink)
                        .fixedSize(horizontal: false, vertical: true)
                    Text(verbatim: item.detail.text(language))
                        .font(.caption)
                        .foregroundStyle(LioTheme.inkSecondary)
                        .fixedSize(horizontal: false, vertical: true)
                }
                Spacer(minLength: 0)
            }
            .padding(LioTheme.Spacing.sm)
            .frame(maxWidth: .infinity, minHeight: 48, alignment: .leading)
            .lioCard(RoundedRectangle(cornerRadius: LioTheme.Radius.small, style: .continuous))
        }
        .buttonStyle(.plain)
        .accessibilityLabel(title)
        .accessibilityValue(
            isChecked
                ? language.pick(en: "Checked", zh: "已勾选", fr: "Coché", ja: "確認済み", ru: "Отмечено", es: "Marcado", ko: "확인됨", de: "Abgehakt")
                : language.pick(en: "Unchecked", zh: "未勾选", fr: "Non coché", ja: "未確認", ru: "Не отмечено", es: "Sin marcar", ko: "미확인", de: "Offen")
        )
        .accessibilityIdentifier("lio.care-bridge.prep." + item.id)
    }

    // MARK: - Tab 4: 4 High-Contrast BrightFace Pure Simplified Chinese ShowCards

    private var showCardsSection: some View {
        VStack(alignment: .leading, spacing: LioTheme.Spacing.sm) {
            Text(
                language.pick(
                    en: "Hospital Front-Desk BrightFace Cards (Pure Simplified Chinese)",
                    zh: "医院前台高对比纯简体中文出示卡（4 张）",
                    fr: "Cartes plein écran en chinois simplifié (4 cartes)",
                    ja: "病院窓口用 高コントラスト簡体字カード（4枚）",
                    ru: "Контрастные карточки для регистратуры (китайский, 4 шт.)",
                    es: "Tarjetas en chino simplificado para ventanilla (4)",
                    ko: "병원 창구용 고대비 중국어 간체 카드 (4장)",
                    de: "Kontraststarke Schalterkarten auf Chinesisch (4)"
                )
            )
            .font(.headline.weight(.bold))
            .foregroundStyle(LioTheme.ink)
            .fixedSize(horizontal: false, vertical: true)
            .accessibilityAddTraits(.isHeader)

            ForEach(LioCareBridgeData.showCards) { card in
                VStack(alignment: .leading, spacing: LioTheme.Spacing.xs) {
                    Text(verbatim: card.title.text(language))
                        .font(.subheadline.weight(.bold))
                        .foregroundStyle(LioTheme.ink)
                        .fixedSize(horizontal: false, vertical: true)
                    Text(verbatim: card.subtitle.text(language))
                        .font(.caption)
                        .foregroundStyle(LioTheme.inkSecondary)
                        .fixedSize(horizontal: false, vertical: true)
                    Text(verbatim: card.mainZH)
                        .font(.headline.weight(.bold))
                        .foregroundStyle(LioTheme.ink)
                        .fixedSize(horizontal: false, vertical: true)
                        .padding(LioTheme.Spacing.sm)
                        .frame(maxWidth: .infinity, alignment: .leading)
                        .background(
                            LioTheme.surfaceSunken,
                            in: RoundedRectangle(cornerRadius: LioTheme.Radius.small, style: .continuous)
                        )
                    Button {
                        presentedCard = PresentedCard(card: card)
                    } label: {
                        Label(
                            language.pick(
                                en: "Show Full Screen (BrightFace)",
                                zh: "全屏高亮出示给窗口",
                                fr: "Afficher en plein écran",
                                ja: "全画面で窓口に見せる",
                                ru: "Показать на весь экран",
                                es: "Mostrar en pantalla completa",
                                ko: "전체 화면으로 보여주기",
                                de: "Im Vollbild zeigen"
                            ),
                            systemImage: "arrow.up.left.and.arrow.down.right"
                        )
                        .font(.subheadline.weight(.bold))
                        .foregroundStyle(LioTheme.onVermilion)
                        .fixedSize(horizontal: false, vertical: true)
                        .multilineTextAlignment(.leading)
                        .frame(maxWidth: .infinity, minHeight: 46)
                        .padding(.horizontal, LioTheme.Spacing.sm)
                        .padding(.vertical, LioTheme.Spacing.xs)
                        .background(
                            LioTheme.vermilion,
                            in: RoundedRectangle(cornerRadius: LioTheme.Radius.small, style: .continuous)
                        )
                    }
                    .buttonStyle(.plain)
                    .accessibilityLabel(card.title.text(language))
                    .accessibilityIdentifier("lio.care-bridge.open-card." + card.id)
                }
                .padding(LioTheme.Spacing.md)
                .frame(maxWidth: .infinity, alignment: .leading)
                .lioCard(RoundedRectangle(cornerRadius: LioTheme.Radius.card, style: .continuous))
            }
        }
    }

    // MARK: - Footer & Helpers

    private var neutralityFooter: some View {
        Text(verbatim: LioCareBridgeData.adr0018Notice.text(language))
            .font(.caption)
            .foregroundStyle(LioTheme.inkSecondary)
            .fixedSize(horizontal: false, vertical: true)
            .padding(LioTheme.Spacing.sm)
            .frame(maxWidth: .infinity, alignment: .leading)
            .background(
                LioTheme.surfaceSunken,
                in: RoundedRectangle(cornerRadius: LioTheme.Radius.small, style: .continuous)
            )
            .accessibilityIdentifier("lio.care-bridge.neutrality-footer")
    }

    private func dialNumber(_ raw: String) {
        let digits = raw.filter { $0.isNumber || $0 == "+" }
        guard !digits.isEmpty, let url = URL(string: "tel://\(digits)") else { return }
        openURL(url)
    }
}
#endif
