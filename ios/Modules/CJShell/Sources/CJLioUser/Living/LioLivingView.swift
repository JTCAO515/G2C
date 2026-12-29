#if os(iOS)
import SwiftUI
import UIKit

/// Always-available offline local tool entry tile mounted inside `LioMeHomePage` (Build 112-B / `#B04 G2C Living`).
/// Provides on-device 30-day newcomer checklists, 12-point lease review, daily Chinese reply templates, and local 183-day tracking.
struct LioLivingEntryTile: View {
    let language: LioLanguage

    var body: some View {
        let title = LioLivingData.entryTitle.text(language)
        let subtitle = LioLivingData.entrySubtitle.text(language)
        HStack(spacing: LioTheme.Spacing.sm) {
            LioMeRowIcon("house.and.flag")
            VStack(alignment: .leading, spacing: LioTheme.Spacing.xxs) {
                Text(verbatim: title)
                    .font(.headline)
                    .foregroundStyle(LioTheme.ink)
                Text(verbatim: subtitle)
                    .font(.footnote)
                    .foregroundStyle(LioTheme.inkSecondary)
            }
            .multilineTextAlignment(.leading)
            .fixedSize(horizontal: false, vertical: true)
            Spacer(minLength: LioTheme.Spacing.xs)
            Image(systemName: "chevron.forward")
                .font(.footnote.weight(.semibold))
                .foregroundStyle(LioGlassPalette.muted)
                .accessibilityHidden(true)
        }
        .padding(.horizontal, LioTheme.Spacing.md)
        .padding(.vertical, LioTheme.Spacing.sm)
        .frame(maxWidth: .infinity, minHeight: 60, alignment: .leading)
        .meGlassCard()
        .contentShape(Rectangle())
        .accessibilityElement(children: .ignore)
        .accessibilityLabel("\(title), \(subtitle)")
        .accessibilityAddTraits(.isButton)
        .accessibilityIdentifier("lio.me.living")
    }
}

/// Build 112-B (`#B04 G2C Living`): Native 8-language Long-Term China Living OS workbench.
///
/// Four focused tabs:
/// 1. **30-Day Setup**: 8-city newcomer checklist + pure-Chinese Landlord 24h Police Registration BrightFace card.
/// 2. **Lease Check**: 12-item Chinese lease red-flag checklist + polite Chinese BrightFace cards + non-legal disclaimer.
/// 3. **Daily Replies**: High-EQ pure Chinese reply templates (CaiNiao/Fengchao, property, landlord, courier) with 1-tap copy.
/// 4. **183d & Permit**: Local-only Z/X/Q/S residence permit renewal countdown (30d lead) & 183-day stay tracker (zero PII upload).
public struct LioLivingView: View {
    public enum SectionTab: String, CaseIterable, Identifiable {
        case onboarding
        case lease
        case messages
        case residence

        public var id: String { rawValue }

        func title(_ language: LioLanguage) -> String {
            switch self {
            case .onboarding:
                language.pick(
                    en: "30-Day Setup",
                    zh: "30天安家",
                    fr: "Installation",
                    ja: "30日準備",
                    ru: "Переезд",
                    es: "Inicio 30 d",
                    ko: "30일 정착",
                    de: "30-Tage-Start"
                )
            case .lease:
                language.pick(
                    en: "Lease Check",
                    zh: "租房避坑",
                    fr: "Bail (12)",
                    ja: "賃貸確認",
                    ru: "Аренда (12)",
                    es: "Contrato",
                    ko: "임대 점검",
                    de: "Miet-Check"
                )
            case .messages:
                language.pick(
                    en: "Daily Replies",
                    zh: "日常消息桥",
                    fr: "Réponses",
                    ja: "日常返信",
                    ru: "Шаблоны",
                    es: "Respuestas",
                    ko: "일상 답장",
                    de: "Antworten"
                )
            case .residence:
                language.pick(
                    en: "183d & Permit",
                    zh: "183天/续签",
                    fr: "183 j & Permis",
                    ja: "183日・更新",
                    ru: "183 дн. / ВНЖ",
                    es: "183 d / Permiso",
                    ko: "183일·거류",
                    de: "183 T. & Titel"
                )
            }
        }
    }

    private struct StorageBindKey: Equatable {
        let directory: URL?
        let sessionAvailable: Bool
    }

    let language: LioLanguage
    private let explicitStore: LioLivingStore?

    @Environment(\.lioMessageDirectory) private var messageDirectory
    @Environment(\.lioMeSession) private var session
    @State private var internalStore = LioLivingStore()
    @State private var selectedTab: SectionTab = .onboarding
    @State private var selectedMessageCategory: LioLivingMessageCategory = .parcel
    @State private var copiedTemplateID: String?
    @State private var copyResetTask: Task<Void, Never>?
    @State private var presentedShowCard: PresentedShowCard?
    @State private var showingAddStaySheet = false
    @State private var showingPermitEditor = false
    @State private var confirmingClearLocalData = false

    private struct PresentedShowCard: Identifiable {
        let id = UUID()
        let title: String
        let content: LioShowCardContent
        let identifierPrefix: String
    }

    private var store: LioLivingStore {
        explicitStore ?? internalStore
    }

    private var boundStorageDirectory: URL? {
        guard let messageDirectory else { return nil }
        return LioLivingStore.storageDirectory(inMessageDirectory: messageDirectory)
    }

    private var storageBindKey: StorageBindKey {
        StorageBindKey(
            directory: boundStorageDirectory?.standardizedFileURL,
            sessionAvailable: session?.available != false
        )
    }

    public init(language: LioLanguage, store: LioLivingStore? = nil) {
        self.language = language
        self.explicitStore = store
    }

    public var body: some View {
        VStack(spacing: 0) {
            tabBar
                .padding(.horizontal, LioTheme.Spacing.md)
                .padding(.vertical, LioTheme.Spacing.xs)
            ScrollView {
                VStack(alignment: .leading, spacing: LioTheme.Spacing.md) {
                    switch selectedTab {
                    case .onboarding:
                        onboardingSection
                    case .lease:
                        leaseSection
                    case .messages:
                        messagesSection
                    case .residence:
                        residenceSection
                    }
                    honestComplianceFooter
                }
                .padding(LioTheme.Spacing.md)
            }
        }
        .background(LioTheme.paper)
        .foregroundStyle(LioTheme.ink)
        .navigationTitle(LioLivingData.entryTitle.text(language))
        .navigationBarTitleDisplayMode(.inline)
        .lioHidesTabBar()
        .task(id: storageBindKey) {
            guard explicitStore == nil else { return }
            if !storageBindKey.sessionAvailable {
                internalStore.unbindAndClearMemory()
            } else {
                // Never fall back to global `UserDefaults.standard` when no account directory is bound.
                internalStore.bind(
                    directory: boundStorageDirectory,
                    sessionAvailable: true,
                    allowDefaultsFallback: false
                )
            }
        }
        .onChange(of: session) { _, next in
            if next?.available == false {
                store.unbindAndClearMemory()
            }
        }
        .onDisappear {
            copyResetTask?.cancel()
            copyResetTask = nil
        }
        .fullScreenCover(item: $presentedShowCard) { item in
            LioShowCardSheet(
                language: language,
                content: item.content,
                title: item.title,
                identifierPrefix: item.identifierPrefix
            )
        }
        .sheet(isPresented: $showingAddStaySheet) {
            LioLivingAddStaySheet(language: language) { entry, exit in
                _ = store.addStayInterval(entryDay: entry, exitDay: exit)
            }
        }
        .sheet(isPresented: $showingPermitEditor) {
            LioLivingPermitEditorSheet(
                language: language,
                initialType: store.state.permitType,
                initialExpiry: store.state.permitExpiryDay
            ) { type, expiry in
                store.updatePermit(type: type, expiryDay: expiry)
            }
        }
        .confirmationDialog(
            language.pick(
                en: "Clear all local Living records on this phone?",
                zh: "清空本机全部长期生活本地记录？",
                fr: "Effacer toutes vos données Living sur ce téléphone ?",
                ja: "この端末の長期生活データをすべて消去しますか？",
                ru: "Удалить все локальные записи Living с этого телефона?",
                es: "¿Borrar todos los registros locales de Living en este teléfono?",
                ko: "이 기기에 저장된 장기 거주 기록을 모두 지울까요?",
                de: "Alle lokalen Living-Daten auf diesem Gerät löschen?"
            ),
            isPresented: $confirmingClearLocalData,
            titleVisibility: .visible
        ) {
            Button(
                language.pick(
                    en: "Clear local data",
                    zh: "清空本机记录",
                    fr: "Effacer les données locales",
                    ja: "ローカルデータを消去",
                    ru: "Очистить локальные данные",
                    es: "Borrar datos locales",
                    ko: "로컬 데이터 지우기",
                    de: "Lokale Daten löschen"
                ),
                role: .destructive
            ) {
                store.clearAll()
            }
        }
    }

    private func triggerCopiedFeedback(for id: String, text: String) {
        UIPasteboard.general.string = text
        copiedTemplateID = id
        copyResetTask?.cancel()
        copyResetTask = Task { @MainActor in
            try? await Task.sleep(for: .seconds(2))
            guard !Task.isCancelled else { return }
            if copiedTemplateID == id {
                copiedTemplateID = nil
            }
        }
    }

    private func formatDay(_ day: LioLivingDay) -> String {
        LioCachedFormatters.formatMediumDate(day.pickerDate(), localeIdentifier: language.bcp47)
    }

    // MARK: - Top Tab Bar

    private var tabBar: some View {
        ScrollView(.horizontal, showsIndicators: false) {
            HStack(spacing: LioTheme.Spacing.xs) {
                ForEach(SectionTab.allCases) { tab in
                    let isSelected = selectedTab == tab
                    Button {
                        selectedTab = tab
                    } label: {
                        Text(verbatim: tab.title(language))
                            .font(.subheadline.weight(isSelected ? .semibold : .medium))
                            .foregroundStyle(isSelected ? LioTheme.onVermilion : LioTheme.ink)
                            .padding(.horizontal, LioTheme.Spacing.sm)
                            .padding(.vertical, LioTheme.Spacing.xs)
                            .background(
                                isSelected ? LioTheme.vermilion : LioTheme.surface,
                                in: Capsule()
                            )
                            .overlay {
                                if !isSelected {
                                    Capsule().stroke(LioTheme.hairline, lineWidth: 1)
                                }
                            }
                    }
                    .buttonStyle(.plain)
                    .frame(minHeight: 44)
                    .accessibilityIdentifier("lio.living.tab.\(tab.rawValue)")
                }
            }
        }
    }

    // MARK: - Tab 1: 30-Day Newcomer Onboarding OS (8 Cities)

    private var onboardingSection: some View {
        let city = store.state.selectedCity
        let steps = LioLivingData.onboardingSteps(for: city)
        let doneCount = steps.filter { store.state.completedStepIDs.contains($0.id) }.count

        return VStack(alignment: .leading, spacing: LioTheme.Spacing.md) {
            ScrollView(.horizontal, showsIndicators: false) {
                HStack(spacing: LioTheme.Spacing.xs) {
                    ForEach(LioLivingCity.allCases) { option in
                        let isSelected = option == city
                        Button {
                            store.selectCity(option)
                        } label: {
                            Text(verbatim: option.title(language))
                                .font(.subheadline.weight(isSelected ? .semibold : .regular))
                                .foregroundStyle(isSelected ? LioTheme.onVermilion : LioTheme.ink)
                                .padding(.horizontal, LioTheme.Spacing.sm)
                                .padding(.vertical, LioTheme.Spacing.xs)
                                .background(
                                    isSelected ? LioTheme.porcelain : LioTheme.surface,
                                    in: Capsule()
                                )
                                .overlay {
                                    if !isSelected {
                                        Capsule().stroke(LioTheme.hairline, lineWidth: 1)
                                    }
                                }
                        }
                        .buttonStyle(.plain)
                        .frame(minHeight: 44)
                        .accessibilityIdentifier("lio.living.city.\(option.rawValue)")
                    }
                }
            }

            VStack(alignment: .leading, spacing: LioTheme.Spacing.xs) {
                HStack(alignment: .firstTextBaseline) {
                    Text(verbatim: city.title(language))
                        .font(.title3.weight(.bold))
                        .foregroundStyle(LioTheme.ink)
                    Spacer()
                    Text(verbatim: "\(doneCount) / \(steps.count)")
                        .font(.subheadline.weight(.semibold))
                        .monospacedDigit()
                        .foregroundStyle(LioTheme.jade)
                }
                Text(verbatim: city.tagline(language))
                    .font(.subheadline)
                    .foregroundStyle(LioTheme.inkSecondary)
                    .fixedSize(horizontal: false, vertical: true)
                ProgressView(value: Double(doneCount), total: Double(max(steps.count, 1)))
                    .tint(LioTheme.jade)
            }
            .padding(LioTheme.Spacing.md)
            .frame(maxWidth: .infinity, alignment: .leading)
            .background(LioTheme.surface, in: RoundedRectangle(cornerRadius: LioTheme.Radius.card, style: .continuous))
            .overlay {
                RoundedRectangle(cornerRadius: LioTheme.Radius.card, style: .continuous)
                    .stroke(LioTheme.hairline, lineWidth: 1)
            }

            if city.highlightsShortStayWorkNotice {
                HStack(alignment: .top, spacing: LioTheme.Spacing.xs) {
                    Image(systemName: "info.circle.fill")
                        .foregroundStyle(LioTheme.gold)
                        .accessibilityHidden(true)
                    Text(verbatim: LioLivingData.honestNomadNotice.text(language))
                        .font(.footnote)
                        .foregroundStyle(LioTheme.ink)
                        .fixedSize(horizontal: false, vertical: true)
                }
                .padding(LioTheme.Spacing.sm)
                .frame(maxWidth: .infinity, alignment: .leading)
                .background(LioTheme.surfaceSunken, in: RoundedRectangle(cornerRadius: LioTheme.Radius.small, style: .continuous))
            }

            ForEach(steps) { step in
                let isDone = store.state.completedStepIDs.contains(step.id)
                VStack(alignment: .leading, spacing: LioTheme.Spacing.sm) {
                    Button {
                        store.toggleOnboardingStep(step.id)
                    } label: {
                        HStack(alignment: .top, spacing: LioTheme.Spacing.sm) {
                            Image(systemName: isDone ? "checkmark.circle.fill" : "circle")
                                .font(.title3)
                                .foregroundStyle(isDone ? LioTheme.jade : LioTheme.inkSecondary)
                                .accessibilityHidden(true)
                            VStack(alignment: .leading, spacing: LioTheme.Spacing.xxs) {
                                HStack(spacing: LioTheme.Spacing.xs) {
                                    Text(verbatim: step.category.badge(language))
                                        .font(.caption.weight(.semibold))
                                        .foregroundStyle(LioTheme.porcelain)
                                        .padding(.horizontal, LioTheme.Spacing.xs)
                                        .padding(.vertical, LioTheme.Spacing.xxs)
                                        .background(LioTheme.surfaceSunken, in: Capsule())
                                }
                                Text(verbatim: step.title.text(language))
                                    .font(.headline)
                                    .foregroundStyle(LioTheme.ink)
                                    .strikethrough(isDone, color: LioTheme.inkSecondary)
                                Text(verbatim: step.detail.text(language))
                                    .font(.subheadline)
                                    .foregroundStyle(LioTheme.inkSecondary)
                                Text(verbatim: step.tip.text(language))
                                    .font(.footnote)
                                    .foregroundStyle(LioTheme.ink)
                                    .padding(LioTheme.Spacing.xs)
                                    .frame(maxWidth: .infinity, alignment: .leading)
                                    .background(LioTheme.surfaceSunken, in: RoundedRectangle(cornerRadius: LioTheme.Radius.small, style: .continuous))
                            }
                            .multilineTextAlignment(.leading)
                            .fixedSize(horizontal: false, vertical: true)
                            .frame(maxWidth: .infinity, alignment: .leading)
                        }
                        .contentShape(Rectangle())
                    }
                    .buttonStyle(.plain)
                    .accessibilityIdentifier("lio.living.step.\(step.id)")

                    if step.showsLandlordRegistrationCard {
                        Button {
                            presentedShowCard = PresentedShowCard(
                                title: language.pick(
                                    en: "Landlord 24h Registration Card",
                                    zh: "房东 24h 住宿登记协作卡",
                                    fr: "Carte bailleur (24 h)",
                                    ja: "大家向け24時間宿泊登録カード",
                                    ru: "Карточка для хозяина (24 ч)",
                                    es: "Tarjeta para propietario (24 h)",
                                    ko: "집주인 24시간 숙박 등록 카드",
                                    de: "Vermieter-Karte (24-Std.-Meldung)"
                                ),
                                content: LioLivingData.landlordRegistrationShowCard(language: language),
                                identifierPrefix: "lio.living.landlord-card"
                            )
                        } label: {
                            HStack(spacing: LioTheme.Spacing.xs) {
                                Image(systemName: "rectangle.portrait.on.rectangle.portrait")
                                Text(verbatim: language.pick(
                                    en: "Show Chinese Landlord Card",
                                    zh: "亮给房东看（纯中文协作卡）",
                                    fr: "Montrer la carte chinoise au bailleur",
                                    ja: "大家さんへ純中国語カードを見せる",
                                    ru: "Показать карточку хозяину (кит.)",
                                    es: "Mostrar tarjeta en chino al propietario",
                                    ko: "집주인에게 순수 중국어 카드 보여주기",
                                    de: "Chinesische Vermieter-Karte zeigen"
                                ))
                                .font(.subheadline.weight(.semibold))
                            }
                            .foregroundStyle(LioTheme.onVermilion)
                            .padding(.horizontal, LioTheme.Spacing.md)
                            .padding(.vertical, LioTheme.Spacing.xs)
                            .frame(maxWidth: .infinity, minHeight: 44)
                            .background(LioTheme.vermilion, in: RoundedRectangle(cornerRadius: LioTheme.Radius.small, style: .continuous))
                        }
                        .buttonStyle(.plain)
                        .accessibilityIdentifier("lio.living.show-landlord-card")
                    }
                }
                .padding(LioTheme.Spacing.md)
                .frame(maxWidth: .infinity, alignment: .leading)
                .background(LioTheme.surface, in: RoundedRectangle(cornerRadius: LioTheme.Radius.card, style: .continuous))
                .overlay {
                    RoundedRectangle(cornerRadius: LioTheme.Radius.card, style: .continuous)
                        .stroke(LioTheme.hairline, lineWidth: 1)
                }
            }
        }
    }

    // MARK: - Tab 2: 12-Item Chinese Lease Red-Flag Checklist

    private var leaseSection: some View {
        let clauses = LioLivingData.leaseClauses
        let checkedCount = clauses.filter { store.state.checkedLeaseClauseIDs.contains($0.id) }.count

        return VStack(alignment: .leading, spacing: LioTheme.Spacing.md) {
            VStack(alignment: .leading, spacing: LioTheme.Spacing.xs) {
                HStack(spacing: LioTheme.Spacing.xs) {
                    Image(systemName: "exclamationmark.shield.fill")
                        .foregroundStyle(LioTheme.vermilion)
                        .accessibilityHidden(true)
                    Text(verbatim: language.pick(
                        en: "12-Point Chinese Lease Red-Flag Checklist",
                        zh: "中文租房合同 12 项红旗避坑核对表",
                        fr: "Liste des 12 points d’alerte du bail chinois",
                        ja: "中国賃貸契約・12項目リスクチェック表",
                        ru: "Чек-лист 12 рисков китайского договора аренды",
                        es: "12 puntos clave de alerta en contratos chinos",
                        ko: "중국 임대차 계약 12가지 핵심 위험 점검표",
                        de: "12-Punkte-Warnsignal-Check für chinesische Mietverträge"
                    ))
                    .font(.headline)
                    .foregroundStyle(LioTheme.ink)
                    .fixedSize(horizontal: false, vertical: true)
                }
                Text(verbatim: LioLivingData.leaseDisclaimerFull.text(language))
                    .font(.footnote)
                    .foregroundStyle(LioTheme.inkSecondary)
                    .fixedSize(horizontal: false, vertical: true)
                HStack {
                    Text(verbatim: language.pick(
                        en: "Reviewed",
                        zh: "已逐项核对",
                        fr: "Vérifiés",
                        ja: "確認済み",
                        ru: "Проверено",
                        es: "Revisados",
                        ko: "점검 완료",
                        de: "Geprüft"
                    ))
                    .font(.subheadline.weight(.medium))
                    Spacer()
                    Text(verbatim: "\(checkedCount) / \(clauses.count)")
                        .font(.subheadline.weight(.semibold))
                        .monospacedDigit()
                        .foregroundStyle(LioTheme.jade)
                }
                ProgressView(value: Double(checkedCount), total: Double(clauses.count))
                    .tint(LioTheme.jade)
            }
            .padding(LioTheme.Spacing.md)
            .frame(maxWidth: .infinity, alignment: .leading)
            .background(LioTheme.surface, in: RoundedRectangle(cornerRadius: LioTheme.Radius.card, style: .continuous))
            .overlay {
                RoundedRectangle(cornerRadius: LioTheme.Radius.card, style: .continuous)
                    .stroke(LioTheme.hairline, lineWidth: 1)
            }

            ForEach(clauses) { clause in
                let isChecked = store.state.checkedLeaseClauseIDs.contains(clause.id)
                let copyID = "lease.\(clause.id)"
                let isCopied = copiedTemplateID == copyID

                VStack(alignment: .leading, spacing: LioTheme.Spacing.sm) {
                    Button {
                        store.toggleLeaseClause(clause.id)
                    } label: {
                        HStack(alignment: .top, spacing: LioTheme.Spacing.sm) {
                            Image(systemName: isChecked ? "checkmark.square.fill" : "square")
                                .font(.title3)
                                .foregroundStyle(isChecked ? LioTheme.jade : LioTheme.inkSecondary)
                                .accessibilityHidden(true)
                            VStack(alignment: .leading, spacing: LioTheme.Spacing.xxs) {
                                Text(verbatim: clause.title.text(language))
                                    .font(.headline)
                                    .foregroundStyle(LioTheme.ink)
                                Text(verbatim: clause.redFlag.text(language))
                                    .font(.footnote.weight(.medium))
                                    .foregroundStyle(LioTheme.vermilion)
                                Text(verbatim: clause.checkAction.text(language))
                                    .font(.subheadline)
                                    .foregroundStyle(LioTheme.inkSecondary)
                            }
                            .multilineTextAlignment(.leading)
                            .fixedSize(horizontal: false, vertical: true)
                            .frame(maxWidth: .infinity, alignment: .leading)
                        }
                        .contentShape(Rectangle())
                    }
                    .buttonStyle(.plain)
                    .accessibilityIdentifier("lio.living.lease.\(clause.id)")

                    ViewThatFits(in: .horizontal) {
                        HStack(spacing: LioTheme.Spacing.xs) {
                            leaseShowCardButton(for: clause)
                            leaseCopyButton(for: clause, copyID: copyID, isCopied: isCopied)
                        }
                        VStack(alignment: .leading, spacing: LioTheme.Spacing.xs) {
                            leaseShowCardButton(for: clause)
                            leaseCopyButton(for: clause, copyID: copyID, isCopied: isCopied)
                        }
                    }
                }
                .padding(LioTheme.Spacing.md)
                .frame(maxWidth: .infinity, alignment: .leading)
                .background(LioTheme.surface, in: RoundedRectangle(cornerRadius: LioTheme.Radius.card, style: .continuous))
                .overlay {
                    RoundedRectangle(cornerRadius: LioTheme.Radius.card, style: .continuous)
                        .stroke(LioTheme.hairline, lineWidth: 1)
                }
            }
        }
    }

    private func leaseShowCardButton(for clause: LioLivingLeaseClause) -> some View {
        Button {
            presentedShowCard = PresentedShowCard(
                title: clause.title.text(language),
                content: clause.showCard(language: language),
                identifierPrefix: "lio.living.lease-card.\(clause.id)"
            )
        } label: {
            Label(
                language.pick(
                    en: "Show Chinese Card",
                    zh: "亮中文沟通卡",
                    fr: "Carte chinoise",
                    ja: "中国語カード",
                    ru: "Карточка (кит.)",
                    es: "Tarjeta china",
                    ko: "중국어 카드",
                    de: "Chinesische Karte"
                ),
                systemImage: "rectangle.portrait.on.rectangle.portrait"
            )
            .font(.footnote.weight(.semibold))
            .foregroundStyle(LioTheme.onVermilion)
            .padding(.horizontal, LioTheme.Spacing.sm)
            .padding(.vertical, LioTheme.Spacing.xs)
            .frame(minHeight: 44)
            .background(LioTheme.vermilion, in: RoundedRectangle(cornerRadius: LioTheme.Radius.small, style: .continuous))
        }
        .buttonStyle(.plain)
    }

    private func leaseCopyButton(for clause: LioLivingLeaseClause, copyID: String, isCopied: Bool) -> some View {
        Button {
            triggerCopiedFeedback(for: copyID, text: "您好，\(clause.politeMainZH)")
        } label: {
            Label(
                isCopied ? copiedLabel : copyChineseLabel,
                systemImage: isCopied ? "checkmark" : "doc.on.doc"
            )
            .font(.footnote.weight(.semibold))
            .foregroundStyle(LioTheme.ink)
            .padding(.horizontal, LioTheme.Spacing.sm)
            .padding(.vertical, LioTheme.Spacing.xs)
            .frame(minHeight: 44)
            .background(LioTheme.surfaceSunken, in: RoundedRectangle(cornerRadius: LioTheme.Radius.small, style: .continuous))
        }
        .buttonStyle(.plain)
    }

    // MARK: - Tab 3: China Daily High-Frequency Message Bridge

    private var messagesSection: some View {
        let templates = LioLivingData.messageTemplates.filter { $0.category == selectedMessageCategory }

        return VStack(alignment: .leading, spacing: LioTheme.Spacing.md) {
            ScrollView(.horizontal, showsIndicators: false) {
                HStack(spacing: LioTheme.Spacing.xs) {
                    ForEach(LioLivingMessageCategory.allCases) { category in
                        let isSelected = category == selectedMessageCategory
                        Button {
                            selectedMessageCategory = category
                        } label: {
                            HStack(spacing: LioTheme.Spacing.xxs) {
                                Image(systemName: category.symbol)
                                    .font(.caption)
                                Text(verbatim: category.title(language))
                                    .font(.subheadline.weight(isSelected ? .semibold : .regular))
                            }
                            .foregroundStyle(isSelected ? LioTheme.onVermilion : LioTheme.ink)
                            .padding(.horizontal, LioTheme.Spacing.sm)
                            .padding(.vertical, LioTheme.Spacing.xs)
                            .background(
                                isSelected ? LioTheme.porcelain : LioTheme.surface,
                                in: Capsule()
                            )
                            .overlay {
                                if !isSelected {
                                    Capsule().stroke(LioTheme.hairline, lineWidth: 1)
                                }
                            }
                        }
                        .buttonStyle(.plain)
                        .frame(minHeight: 44)
                        .accessibilityIdentifier("lio.living.msg-cat.\(category.rawValue)")
                    }
                }
            }

            ForEach(templates) { item in
                let isCopied = copiedTemplateID == item.id
                VStack(alignment: .leading, spacing: LioTheme.Spacing.sm) {
                    Text(verbatim: item.title.text(language))
                        .font(.headline)
                        .foregroundStyle(LioTheme.ink)
                        .fixedSize(horizontal: false, vertical: true)
                    Text(verbatim: item.scenario.text(language))
                        .font(.footnote)
                        .foregroundStyle(LioTheme.inkSecondary)
                        .fixedSize(horizontal: false, vertical: true)

                    VStack(alignment: .leading, spacing: LioTheme.Spacing.xxs) {
                        Text(verbatim: item.chineseReply)
                            .font(.body.weight(.medium))
                            .foregroundStyle(LioTheme.ink)
                            .textSelection(.enabled)
                        if language != .chinese {
                            Text(verbatim: item.gloss.text(language))
                                .font(.footnote)
                                .foregroundStyle(LioTheme.inkSecondary)
                        }
                    }
                    .fixedSize(horizontal: false, vertical: true)
                    .padding(LioTheme.Spacing.sm)
                    .frame(maxWidth: .infinity, alignment: .leading)
                    .background(LioTheme.surfaceSunken, in: RoundedRectangle(cornerRadius: LioTheme.Radius.small, style: .continuous))

                    HStack(spacing: LioTheme.Spacing.xs) {
                        Button {
                            triggerCopiedFeedback(for: item.id, text: item.chineseReply)
                        } label: {
                            Label(
                                isCopied ? copiedLabel : copyChineseLabel,
                                systemImage: isCopied ? "checkmark" : "doc.on.doc"
                            )
                            .font(.subheadline.weight(.semibold))
                            .foregroundStyle(LioTheme.onVermilion)
                            .padding(.horizontal, LioTheme.Spacing.md)
                            .padding(.vertical, LioTheme.Spacing.xs)
                            .frame(maxWidth: .infinity, minHeight: 44)
                            .background(LioTheme.vermilion, in: RoundedRectangle(cornerRadius: LioTheme.Radius.small, style: .continuous))
                        }
                        .buttonStyle(.plain)
                        .accessibilityIdentifier("lio.living.copy.\(item.id)")

                        Button {
                            presentedShowCard = PresentedShowCard(
                                title: item.title.text(language),
                                content: item.showCard(language: language),
                                identifierPrefix: "lio.living.msg-card.\(item.id)"
                            )
                        } label: {
                            Image(systemName: "rectangle.portrait.on.rectangle.portrait")
                                .font(.body.weight(.semibold))
                                .foregroundStyle(LioTheme.ink)
                                .frame(width: 44, height: 44)
                                .background(LioTheme.surfaceSunken, in: RoundedRectangle(cornerRadius: LioTheme.Radius.small, style: .continuous))
                        }
                        .buttonStyle(.plain)
                        .accessibilityLabel(language.pick(
                            en: "Show full-screen Chinese card",
                            zh: "全屏展示中文卡",
                            fr: "Afficher la carte en plein écran",
                            ja: "中国語カードを全画面表示",
                            ru: "Показать карточку на весь экран",
                            es: "Mostrar tarjeta a pantalla completa",
                            ko: "중국어 카드 전체 화면 보기",
                            de: "Chinesische Karte im Vollbild zeigen"
                        ))
                    }
                }
                .padding(LioTheme.Spacing.md)
                .frame(maxWidth: .infinity, alignment: .leading)
                .background(LioTheme.surface, in: RoundedRectangle(cornerRadius: LioTheme.Radius.card, style: .continuous))
                .overlay {
                    RoundedRectangle(cornerRadius: LioTheme.Radius.card, style: .continuous)
                        .stroke(LioTheme.hairline, lineWidth: 1)
                }
            }
        }
    }

    // MARK: - Tab 4: Residence Permit Renewal (30d Lead) / Visa-Free Exit Countdown & 183-Day Calendar

    private var residenceSection: some View {
        let today = LioLivingDay(date: .now)
        let tax = LioLivingResidenceCalculator.compute183Days(
            intervals: store.state.stayIntervals,
            calendarYear: store.state.selectedTaxYear,
            today: today
        )
        let permitStatus: LioLivingPermitStatus? = store.state.permitExpiryDay.map { expiry in
            LioLivingResidenceCalculator.computePermitRenewal(
                permitType: store.state.permitType,
                expiryDay: expiry,
                today: today
            )
        }
        let isPermit = store.state.permitType.isResidencePermit

        return VStack(alignment: .leading, spacing: LioTheme.Spacing.md) {
            // Card 1: Z/X/Q/S Residence Permit Renewal OR 30-Day Visa-Free Exit Countdown
            VStack(alignment: .leading, spacing: LioTheme.Spacing.sm) {
                HStack(alignment: .top) {
                    Text(verbatim: isPermit
                        ? language.pick(
                            en: "Residence Permit Renewal (30-Day Rule)",
                            zh: "居留许可续签追踪（提前 30 天）",
                            fr: "Renouvellement du permis (préavis 30 j)",
                            ja: "居留許可の更新管理（30日前ルール）",
                            ru: "Продление ВНЖ (за 30 дней)",
                            es: "Renovación de residencia (30 días antes)",
                            ko: "거류허가 연장 추적 (30일 전 신청)",
                            de: "Aufenthaltstitel-Verlängerung (30-Tage-Regel)"
                        )
                        : language.pick(
                            en: "30-Day Visa-Free Exit Countdown",
                            zh: "30 天免签按期离境倒计时",
                            fr: "Décompte de sortie sans visa (30 j)",
                            ja: "30日ビザ免除の出国カウントダウン",
                            ru: "Отсчёт выезда по безвизу 30 дн.",
                            es: "Cuenta atrás de salida sin visado (30 d)",
                            ko: "30일 무비자 출국 기한 카운트다운",
                            de: "30-Tage-Visumfrei-Ausreisecountdown"
                        )
                    )
                    .font(.headline)
                    .fixedSize(horizontal: false, vertical: true)
                    Spacer(minLength: LioTheme.Spacing.xs)
                    Button {
                        showingPermitEditor = true
                    } label: {
                        Text(verbatim: language.pick(
                            en: "Set", zh: "设置", fr: "Régler", ja: "設定",
                            ru: "Задать", es: "Ajustar", ko: "설정", de: "Festlegen"
                        ))
                        .font(.subheadline.weight(.semibold))
                        .foregroundStyle(LioTheme.vermilion)
                        .frame(minWidth: 44, minHeight: 44)
                        .contentShape(Rectangle())
                    }
                    .buttonStyle(.plain)
                    .accessibilityIdentifier("lio.living.permit.edit")
                }

                Text(verbatim: store.state.permitType.title(language))
                    .font(.subheadline.weight(.medium))
                    .foregroundStyle(LioTheme.porcelain)
                    .fixedSize(horizontal: false, vertical: true)

                if let status = permitStatus {
                    VStack(alignment: .leading, spacing: LioTheme.Spacing.xxs) {
                        Text(verbatim: permitStatusHeadline(status))
                            .font(.title3.weight(.bold))
                            .foregroundStyle(status.isExpired || status.urgency == .urgent ? LioTheme.vermilion : LioTheme.ink)
                            .fixedSize(horizontal: false, vertical: true)

                        if let applyBy = status.recommendedApplyBy {
                            Text(verbatim: "\(expiryLabel): \(formatDay(status.expiryDay)) · \(applyByLabel): \(formatDay(applyBy))")
                                .font(.footnote)
                                .monospacedDigit()
                                .foregroundStyle(LioTheme.inkSecondary)
                                .fixedSize(horizontal: false, vertical: true)
                        } else {
                            Text(verbatim: "\(exitDeadlineLabel): \(formatDay(status.expiryDay))")
                                .font(.footnote)
                                .monospacedDigit()
                                .foregroundStyle(LioTheme.inkSecondary)
                                .fixedSize(horizontal: false, vertical: true)
                            Text(verbatim: visaFreeNonRenewableNote)
                                .font(.footnote)
                                .foregroundStyle(LioTheme.gold)
                                .fixedSize(horizontal: false, vertical: true)
                        }
                    }
                } else {
                    Text(verbatim: isPermit
                        ? language.pick(
                            en: "Tap Set to enter your Z/X/Q/S expiry date locally and track the 30-day advance renewal window.",
                            zh: "点击「设置」在本地录入 Z/X/Q/S 居留许可到期日，自动追踪提前 30 天续签窗口。",
                            fr: "Touchez Régler pour saisir votre date d’expiration Z/X/Q/S localement (rappel 30 j).",
                            ja: "「設定」からZ/X/Q/Sの満了日を端末内に入力し、30日前の更新時期を確認できます。",
                            ru: "Нажмите «Задать», чтобы указать срок ВНЖ Z/X/Q/S локально и отслеживать окно 30 дней.",
                            es: "Toca Ajustar para guardar localmente el vencimiento Z/X/Q/S y seguir el aviso de 30 días.",
                            ko: "‘설정’에서 Z/X/Q/S 만료일을 기기에 입력해 30일 전 연장 기간을 추적하세요.",
                            de: "Tippe auf Festlegen, um das Ablaufdatum deines Z/X/Q/S-Titels lokal für die 30-Tage-Frist zu speichern."
                        )
                        : visaFreeNonRenewableNote
                    )
                    .font(.subheadline)
                    .foregroundStyle(LioTheme.inkSecondary)
                    .fixedSize(horizontal: false, vertical: true)
                }
            }
            .padding(LioTheme.Spacing.md)
            .frame(maxWidth: .infinity, alignment: .leading)
            .background(LioTheme.surface, in: RoundedRectangle(cornerRadius: LioTheme.Radius.card, style: .continuous))
            .overlay {
                RoundedRectangle(cornerRadius: LioTheme.Radius.card, style: .continuous)
                    .stroke(LioTheme.hairline, lineWidth: 1)
            }

            // Card 2: 183-Day Calendar-Year Cumulative Stay Tracker
            VStack(alignment: .leading, spacing: LioTheme.Spacing.sm) {
                HStack(alignment: .center) {
                    Text(verbatim: language.pick(
                        en: "183-Day Tax Calendar (\(String(tax.calendarYear)))",
                        zh: "183 天税务停留日历（\(tax.calendarYear) 年）",
                        fr: "Calendrier fiscal 183 j (\(String(tax.calendarYear)))",
                        ja: "183日税務滞在カレンダー（\(tax.calendarYear)年）",
                        ru: "Налоговый календарь 183 дн. (\(String(tax.calendarYear)))",
                        es: "Calendario fiscal 183 días (\(String(tax.calendarYear)))",
                        ko: "183일 세무 체류 달력 (\(tax.calendarYear)년)",
                        de: "183-Tage-Steuerkalender (\(String(tax.calendarYear)))"
                    ))
                    .font(.headline)
                    .fixedSize(horizontal: false, vertical: true)
                    Spacer(minLength: LioTheme.Spacing.xs)
                    HStack(spacing: LioTheme.Spacing.xxs) {
                        Button {
                            store.setTaxYear(store.state.selectedTaxYear - 1)
                        } label: {
                            Image(systemName: "chevron.left")
                                .frame(minWidth: 44, minHeight: 44)
                                .contentShape(Rectangle())
                        }
                        .buttonStyle(.plain)
                        .accessibilityLabel(language.pick(
                            en: "Previous year",
                            zh: "上一年",
                            fr: "Année précédente",
                            ja: "前年",
                            ru: "Предыдущий год",
                            es: "Año anterior",
                            ko: "이전 연도",
                            de: "Vorheriges Jahr"
                        ))
                        .accessibilityIdentifier("lio.living.year.prev")

                        Button {
                            store.setTaxYear(store.state.selectedTaxYear + 1)
                        } label: {
                            Image(systemName: "chevron.right")
                                .frame(minWidth: 44, minHeight: 44)
                                .contentShape(Rectangle())
                        }
                        .buttonStyle(.plain)
                        .accessibilityLabel(language.pick(
                            en: "Next year",
                            zh: "下一年",
                            fr: "Année suivante",
                            ja: "翌年",
                            ru: "Следующий год",
                            es: "Año siguiente",
                            ko: "다음 연도",
                            de: "Nächstes Jahr"
                        ))
                        .accessibilityIdentifier("lio.living.year.next")
                    }
                }

                ViewThatFits(in: .horizontal) {
                    HStack(alignment: .firstTextBaseline) {
                        taxCounterNumber(tax)
                        Spacer()
                        taxStatusBadge(tax)
                    }
                    VStack(alignment: .leading, spacing: LioTheme.Spacing.xxs) {
                        taxCounterNumber(tax)
                        taxStatusBadge(tax)
                    }
                }

                ProgressView(value: Double(min(tax.cumulativeDays, 183)), total: 183.0)
                    .tint(tax.reached183 ? LioTheme.vermilion : LioTheme.porcelain)

                Text(verbatim: countingBasisCaption(tax))
                    .font(.caption)
                    .monospacedDigit()
                    .foregroundStyle(LioTheme.inkSecondary)
                    .fixedSize(horizontal: false, vertical: true)

                if let projected = tax.projected183Day {
                    let formattedProjected = formatDay(projected)
                    Text(verbatim: language.pick(
                        en: "At continuous stay, Day 183 falls on \(formattedProjected).",
                        zh: "如持续在华，第 183 天预计落在 \(formattedProjected)。",
                        fr: "En séjour continu, le 183e jour tombe le \(formattedProjected).",
                        ja: "このまま連続滞在すると、183日目は \(formattedProjected) です。",
                        ru: "При непрерывном пребывании 183-й день — \(formattedProjected).",
                        es: "Con estancia continua, el día 183 será el \(formattedProjected).",
                        ko: "계속 체류할 경우 183일째는 \(formattedProjected)입니다.",
                        de: "Bei durchgehendem Aufenthalt fällt Tag 183 auf den \(formattedProjected)."
                    ))
                    .font(.footnote)
                    .monospacedDigit()
                    .foregroundStyle(LioTheme.inkSecondary)
                    .fixedSize(horizontal: false, vertical: true)
                }

                Button {
                    showingAddStaySheet = true
                } label: {
                    Label(
                        language.pick(
                            en: "Add Stay Interval",
                            zh: "添加在华停留区间",
                            fr: "Ajouter un séjour",
                            ja: "滞在期間を追加",
                            ru: "Добавить пребывание",
                            es: "Añadir estancia",
                            ko: "체류 기간 추가",
                            de: "Aufenthalt hinzufügen"
                        ),
                        systemImage: "plus.circle.fill"
                    )
                    .font(.subheadline.weight(.semibold))
                    .foregroundStyle(LioTheme.onVermilion)
                    .frame(maxWidth: .infinity, minHeight: 44)
                    .background(LioTheme.vermilion, in: RoundedRectangle(cornerRadius: LioTheme.Radius.small, style: .continuous))
                }
                .buttonStyle(.plain)
                .accessibilityIdentifier("lio.living.stay.add")

                if !store.state.stayIntervals.isEmpty {
                    ForEach(store.state.stayIntervals) { interval in
                        let startText = formatDay(interval.entryDay)
                        let endText = interval.exitDay.map(formatDay) ?? presentLabel
                        HStack(spacing: LioTheme.Spacing.xs) {
                            Text(verbatim: "\(startText) → \(endText)")
                                .font(.subheadline)
                                .monospacedDigit()
                                .foregroundStyle(LioTheme.ink)
                                .fixedSize(horizontal: false, vertical: true)
                                .frame(maxWidth: .infinity, alignment: .leading)
                            Button(role: .destructive) {
                                store.removeStayInterval(id: interval.id)
                            } label: {
                                Image(systemName: "trash")
                                    .foregroundStyle(LioTheme.vermilion)
                                    .frame(minWidth: 44, minHeight: 44)
                                    .contentShape(Rectangle())
                            }
                            .buttonStyle(.plain)
                            .accessibilityLabel(language.pick(
                                en: "Delete stay \(startText) to \(endText)",
                                zh: "删除停留区间 \(startText) 至 \(endText)",
                                fr: "Supprimer le séjour du \(startText) au \(endText)",
                                ja: "滞在期間 \(startText)〜\(endText) を削除",
                                ru: "Удалить пребывание \(startText) — \(endText)",
                                es: "Eliminar estancia del \(startText) al \(endText)",
                                ko: "체류 기간 \(startText)~\(endText) 삭제",
                                de: "Aufenthalt \(startText) bis \(endText) löschen"
                            ))
                        }
                        .padding(.horizontal, LioTheme.Spacing.sm)
                        .padding(.vertical, LioTheme.Spacing.xxs)
                        .background(LioTheme.surfaceSunken, in: RoundedRectangle(cornerRadius: LioTheme.Radius.small, style: .continuous))
                    }
                }
            }
            .padding(LioTheme.Spacing.md)
            .frame(maxWidth: .infinity, alignment: .leading)
            .background(LioTheme.surface, in: RoundedRectangle(cornerRadius: LioTheme.Radius.card, style: .continuous))
            .overlay {
                RoundedRectangle(cornerRadius: LioTheme.Radius.card, style: .continuous)
                    .stroke(LioTheme.hairline, lineWidth: 1)
            }

            Button {
                confirmingClearLocalData = true
            } label: {
                Label(
                    language.pick(
                        en: "Clear all local Living data",
                        zh: "清空本机全部长期生活记录",
                        fr: "Effacer toutes les données locales Living",
                        ja: "この端末の長期生活データを消去",
                        ru: "Очистить все локальные данные Living",
                        es: "Borrar todos los datos locales de Living",
                        ko: "이 기기의 장기 거주 기록 모두 지우기",
                        de: "Alle lokalen Living-Daten löschen"
                    ),
                    systemImage: "trash"
                )
                .font(.subheadline.weight(.medium))
                .foregroundStyle(LioTheme.vermilion)
                .frame(maxWidth: .infinity, minHeight: 44)
                .background(LioTheme.surface, in: RoundedRectangle(cornerRadius: LioTheme.Radius.small, style: .continuous))
                .overlay {
                    RoundedRectangle(cornerRadius: LioTheme.Radius.small, style: .continuous)
                        .stroke(LioTheme.hairline, lineWidth: 1)
                }
            }
            .buttonStyle(.plain)
            .accessibilityIdentifier("lio.living.clear-local")
        }
    }

    private func taxCounterNumber(_ tax: LioLivingTaxSummary) -> some View {
        HStack(alignment: .firstTextBaseline, spacing: LioTheme.Spacing.xxs) {
            Text(verbatim: "\(tax.cumulativeDays)")
                .font(.largeTitle.weight(.bold))
                .monospacedDigit()
                .foregroundStyle(tax.reached183 ? LioTheme.vermilion : LioTheme.ink)
            Text(verbatim: "/ 183")
                .font(.title3.weight(.semibold))
                .monospacedDigit()
                .foregroundStyle(LioTheme.inkSecondary)
        }
    }

    private func taxStatusBadge(_ tax: LioLivingTaxSummary) -> some View {
        Text(verbatim: taxStatusSummary(tax))
            .font(.footnote.weight(.semibold))
            .foregroundStyle(tax.reached183 ? LioTheme.vermilion : LioTheme.jade)
            .fixedSize(horizontal: false, vertical: true)
    }

    // MARK: - Honest Compliance Footer

    private var honestComplianceFooter: some View {
        VStack(alignment: .leading, spacing: LioTheme.Spacing.xs) {
            Text(verbatim: LioLivingData.honestNomadNotice.text(language))
                .font(.footnote)
                .foregroundStyle(LioTheme.inkSecondary)
            Text(verbatim: LioLivingData.nonTaxDisclaimer.text(language))
                .font(.footnote)
                .foregroundStyle(LioTheme.inkSecondary)
        }
        .fixedSize(horizontal: false, vertical: true)
        .padding(LioTheme.Spacing.md)
        .frame(maxWidth: .infinity, alignment: .leading)
        .background(LioTheme.surfaceSunken, in: RoundedRectangle(cornerRadius: LioTheme.Radius.card, style: .continuous))
        .accessibilityIdentifier("lio.living.compliance-footer")
    }

    // MARK: - Localized Helpers

    private var copyChineseLabel: String {
        language.pick(
            en: "Copy Chinese",
            zh: "一键复制中文",
            fr: "Copier le chinois",
            ja: "中国語をコピー",
            ru: "Копировать (кит.)",
            es: "Copiar chino",
            ko: "중국어 복사",
            de: "Chinesisch kopieren"
        )
    }

    private var copiedLabel: String {
        language.pick(
            en: "Copied",
            zh: "已复制",
            fr: "Copié",
            ja: "コピー済み",
            ru: "Скопировано",
            es: "Copiado",
            ko: "복사됨",
            de: "Kopiert"
        )
    }

    private var expiryLabel: String {
        language.pick(en: "Expiry", zh: "到期日", fr: "Expiration", ja: "満了日", ru: "Истекает", es: "Vence", ko: "만료일", de: "Ablauf")
    }

    private var exitDeadlineLabel: String {
        language.pick(
            en: "Exit deadline",
            zh: "最晚离境日",
            fr: "Date limite de sortie",
            ja: "最終出国日",
            ru: "Крайний выезд",
            es: "Fecha límite de salida",
            ko: "최종 출국일",
            de: "Späteste Ausreise"
        )
    }

    private var applyByLabel: String {
        language.pick(en: "Apply by", zh: "建议续签日", fr: "Déposer avant", ja: "更新目安", ru: "Подать до", es: "Solicitar antes", ko: "신청 권장일", de: "Beantragen bis")
    }

    private var presentLabel: String {
        language.pick(en: "Present", zh: "至今", fr: "En cours", ja: "現在", ru: "Сейчас", es: "Actual", ko: "현재", de: "Aktuell")
    }

    private var visaFreeNonRenewableNote: String {
        language.pick(
            en: "Visa-free stays must exit on time and cannot be renewed directly as a Z/X/Q/S residence permit.",
            zh: "免签停留期满须按期离境，不可直接按 Z/X/Q/S 居留许可续签。",
            fr: "Le séjour sans visa impose une sortie à temps et ne se renouvelle pas comme un permis de résidence.",
            ja: "ビザ免除滞在は期限内に必ず出国が必要で、居留許可のように直接更新はできません。",
            ru: "По окончании безвизового срока нужен выезд; продлить его напрямую как ВНЖ нельзя.",
            es: "La estancia sin visado exige salir a tiempo y no puede renovarse directamente como permiso de residencia.",
            ko: "무비자 체류는 만료 전 출국이 필수이며 거류허가처럼 직접 연장할 수 없습니다.",
            de: "Visumfreie Aufenthalte erfordern pünktliche Ausreise und lassen sich nicht direkt wie ein Aufenthaltstitel verlängern."
        )
    }

    private func countingBasisCaption(_ tax: LioLivingTaxSummary) -> String {
        let full = tax.full24hInteriorDays
        return language.pick(
            en: "Conservative count includes entry/exit days (full-24h reference: \(full)d).",
            zh: "保守口径含出入境当日（满 24 小时参考：\(full) 天）。",
            fr: "Décompte prudent jours d’entrée/sortie inclus (réf. 24 h pleines : \(full) j).",
            ja: "安全側カウント（出入国日含む／満24時間参考：\(full)日）。",
            ru: "Осторожный счёт включая дни въезда/выезда (полных 24 ч: \(full) дн.).",
            es: "Cálculo prudente con días de entrada/salida (ref. 24 h completas: \(full) d).",
            ko: "입출국일 포함 보수적 계산 (만 24시간 참고: \(full)일).",
            de: "Konservative Zählung inkl. Ein-/Ausreisetage (volle 24-Std.-Ref.: \(full) T.)."
        )
    }

    private func permitStatusHeadline(_ status: LioLivingPermitStatus) -> String {
        if !status.permitType.isResidencePermit {
            if status.isExpired {
                let over = abs(status.daysRemaining)
                return language.pick(
                    en: "Visa-free stay passed by \(over)d — check Exit-Entry immediately",
                    zh: "免签期限已超 \(over) 天 · 请立即确认出入境状态",
                    fr: "Séjour sans visa dépassé de \(over) j — vérifiez immédiatement",
                    ja: "ビザ免除期限を\(over)日超過 · 直ちに出入国管理局へ確認",
                    ru: "Безвизовый срок превышен на \(over) дн. — обратитесь в миграционную службу",
                    es: "Plazo sin visado excedido en \(over) d — consulta inmigración ya",
                    ko: "무비자 기한 \(over)일 초과 · 즉시 출입국 당국 확인",
                    de: "Visumfrei-Frist um \(over) T. überschritten — Behörde sofort prüfen"
                )
            }
            if status.daysRemaining == 0 {
                return language.pick(
                    en: "Last visa-free day — depart today",
                    zh: "今天是免签最晚离境日",
                    fr: "Dernier jour sans visa — sortie aujourd’hui",
                    ja: "本日がビザ免除の最終出国日です",
                    ru: "Последний день безвиза — выезд сегодня",
                    es: "Último día sin visado — sal hoy",
                    ko: "오늘이 무비자 최종 출국일입니다",
                    de: "Letzter visumfreier Tag — heute ausreisen"
                )
            }
            if status.daysRemaining <= 7 {
                return language.pick(
                    en: "\(status.daysRemaining)d left to exit — plan departure",
                    zh: "仅剩 \(status.daysRemaining) 天须按期离境",
                    fr: "Plus que \(status.daysRemaining) j avant sortie — préparez le départ",
                    ja: "出国期限まで残り\(status.daysRemaining)日 · 出国準備を",
                    ru: "До выезда \(status.daysRemaining) дн. — планируйте отъезд",
                    es: "Quedan \(status.daysRemaining) d para salir — prepara tu salida",
                    ko: "출국 기한 \(status.daysRemaining)일 남음 · 출국 준비",
                    de: "Noch \(status.daysRemaining) T. bis Ausreise — Abreise planen"
                )
            }
            return language.pick(
                en: "\(status.daysRemaining) days left before exit deadline",
                zh: "距离免签最晚离境日还剩 \(status.daysRemaining) 天",
                fr: "\(status.daysRemaining) jours avant la date limite de sortie",
                ja: "最終出国日まであと\(status.daysRemaining)日",
                ru: "До крайнего выезда \(status.daysRemaining) дн.",
                es: "Faltan \(status.daysRemaining) días para salir",
                ko: "최종 출국일까지 \(status.daysRemaining)일 남음",
                de: "Noch \(status.daysRemaining) Tage bis zur Ausreisefrist"
            )
        }

        if status.isExpired {
            let over = abs(status.daysRemaining)
            return language.pick(
                en: "Expired \(over)d ago — check Exit-Entry",
                zh: "已过期 \(over) 天 · 请立即确认出入境状态",
                fr: "Expiré depuis \(over) j — vérifiez auprès des autorités",
                ja: "\(over)日超過 · 出入国管理局へ確認してください",
                ru: "Истёк \(over) дн. назад — проверьте статус",
                es: "Vencido hace \(over) d — consulta inmigración",
                ko: "\(over)일 만료 경과 · 출입국 당국 확인",
                de: "Seit \(over) T. abgelaufen — Behörde prüfen"
            )
        }
        if status.isRenewalWindowOpen {
            return language.pick(
                en: "\(status.daysRemaining)d left — 30-day renewal window open",
                zh: "仅剩 \(status.daysRemaining) 天 · 已进入提前 30 天续签窗口",
                fr: "\(status.daysRemaining) j restants — fenêtre 30 j ouverte",
                ja: "残り\(status.daysRemaining)日 · 30日前更新期間に入りました",
                ru: "Осталось \(status.daysRemaining) дн. — окно продления открыто",
                es: "Quedan \(status.daysRemaining) d — ventana de 30 d abierta",
                ko: "\(status.daysRemaining)일 남음 · 30일 전 연장 기간 진입",
                de: "Noch \(status.daysRemaining) T. — 30-Tage-Frist offen"
            )
        }
        return language.pick(
            en: "\(status.daysRemaining) days until expiry",
            zh: "距离到期还有 \(status.daysRemaining) 天",
            fr: "\(status.daysRemaining) jours avant expiration",
            ja: "満了まであと\(status.daysRemaining)日",
            ru: "До окончания \(status.daysRemaining) дн.",
            es: "Faltan \(status.daysRemaining) días para vencer",
            ko: "만료까지 \(status.daysRemaining)일 남음",
            de: "Noch \(status.daysRemaining) Tage bis Ablauf"
        )
    }

    private func taxStatusSummary(_ tax: LioLivingTaxSummary) -> String {
        if tax.reached183 {
            return language.pick(
                en: "183-day mark reached",
                zh: "已达 183 天参考线",
                fr: "Seuil 183 j atteint",
                ja: "183日ライン到達",
                ru: "Порог 183 дн. достигнут",
                es: "Límite 183 d alcanzado",
                ko: "183일 기준 도달",
                de: "183-Tage-Marke erreicht"
            )
        }
        return language.pick(
            en: "\(tax.daysRemainingBefore183)d before 183",
            zh: "距 183 天还差 \(tax.daysRemainingBefore183) 天",
            fr: "\(tax.daysRemainingBefore183) j avant 183",
            ja: "183日まであと\(tax.daysRemainingBefore183)日",
            ru: "До 183 дн.: \(tax.daysRemainingBefore183)",
            es: "Faltan \(tax.daysRemainingBefore183) d para 183",
            ko: "183일까지 \(tax.daysRemainingBefore183)일",
            de: "Noch \(tax.daysRemainingBefore183) T. bis 183"
        )
    }
}

// MARK: - Local Editor Sheets

private struct LioLivingPermitEditorSheet: View {
    let language: LioLanguage
    let onSave: (LioLivingPermitType, LioLivingDay?) -> Void

    @Environment(\.dismiss) private var dismiss
    @State private var permitType: LioLivingPermitType
    @State private var hasExpiry: Bool
    @State private var expiryDate: Date

    init(
        language: LioLanguage,
        initialType: LioLivingPermitType,
        initialExpiry: LioLivingDay?,
        onSave: @escaping (LioLivingPermitType, LioLivingDay?) -> Void
    ) {
        self.language = language
        self.onSave = onSave
        _permitType = State(initialValue: initialType)
        _hasExpiry = State(initialValue: initialExpiry != nil)
        let defaultDay = initialExpiry ?? LioLivingDay(date: .now).adding(days: 90)
        _expiryDate = State(initialValue: defaultDay.pickerDate())
    }

    var body: some View {
        NavigationStack {
            Form {
                Picker(
                    language.pick(en: "Permit Type", zh: "居留类型", fr: "Type de permis", ja: "許可種別", ru: "Тип ВНЖ", es: "Tipo de permiso", ko: "허가 유형", de: "Aufenthaltstyp"),
                    selection: $permitType
                ) {
                    ForEach(LioLivingPermitType.allCases) { type in
                        Text(verbatim: type.title(language)).tag(type)
                    }
                }
                Toggle(
                    permitType.isResidencePermit
                        ? language.pick(en: "Track expiry date", zh: "记录到期日期", fr: "Suivre l’expiration", ja: "満了日を記録", ru: "Отслеживать срок", es: "Seguir vencimiento", ko: "만료일 추적", de: "Ablaufdatum verfolgen")
                        : language.pick(en: "Track exit deadline", zh: "记录最晚离境日", fr: "Suivre la date limite de sortie", ja: "最終出国日を記録", ru: "Отслеживать дату выезда", es: "Seguir fecha límite de salida", ko: "최종 출국일 추적", de: "Ausreisefrist verfolgen"),
                    isOn: $hasExpiry
                )
                if hasExpiry {
                    DatePicker(
                        permitType.isResidencePermit
                            ? language.pick(en: "Expiry date", zh: "到期日期", fr: "Date d’expiration", ja: "満了日", ru: "Дата окончания", es: "Fecha de vencimiento", ko: "만료일", de: "Ablaufdatum")
                            : language.pick(en: "Exit deadline", zh: "最晚离境日", fr: "Date limite de sortie", ja: "最終出国日", ru: "Крайний выезд", es: "Fecha límite de salida", ko: "최종 출국일", de: "Späteste Ausreise"),
                        selection: $expiryDate,
                        displayedComponents: .date
                    )
                    .environment(\.locale, language.locale)
                }
            }
            .navigationTitle(language.pick(en: "Residence Permit", zh: "居留许可设置", fr: "Permis de résidence", ja: "居留許可設定", ru: "Вид на жительство", es: "Permiso de residencia", ko: "거류허가 설정", de: "Aufenthaltstitel"))
            .navigationBarTitleDisplayMode(.inline)
            .toolbar {
                ToolbarItem(placement: .cancellationAction) {
                    Button(LioMePagesCopy.cancel(language)) { dismiss() }
                }
                ToolbarItem(placement: .confirmationAction) {
                    Button(LioMePagesCopy.save(language)) {
                        onSave(permitType, hasExpiry ? LioLivingDay(picked: expiryDate) : nil)
                        dismiss()
                    }
                }
            }
        }
        .tint(LioTheme.vermilion)
    }
}

private struct LioLivingAddStaySheet: View {
    let language: LioLanguage
    let onAdd: (LioLivingDay, LioLivingDay?) -> Void

    @Environment(\.dismiss) private var dismiss
    @State private var entryDate = LioLivingDay(date: .now).pickerDate()
    @State private var currentlyInChina = true
    @State private var exitDate = LioLivingDay(date: .now).pickerDate()

    var body: some View {
        NavigationStack {
            Form {
                DatePicker(
                    language.pick(en: "Entry date", zh: "入境日期", fr: "Date d’entrée", ja: "入国日", ru: "Дата въезда", es: "Fecha de entrada", ko: "입국일", de: "Einreisedatum"),
                    selection: $entryDate,
                    displayedComponents: .date
                )
                .environment(\.locale, language.locale)
                .onChange(of: entryDate) { _, next in
                    if exitDate < next {
                        exitDate = next
                    }
                }
                Toggle(
                    language.pick(en: "Currently in Mainland China", zh: "目前仍在境内", fr: "Actuellement en Chine", ja: "現在も中国に滞在中", ru: "Сейчас нахожусь в Китае", es: "Actualmente en China", ko: "현재 중국 체류 중", de: "Derzeit in China"),
                    isOn: $currentlyInChina
                )
                if !currentlyInChina {
                    DatePicker(
                        language.pick(en: "Exit date", zh: "离境日期", fr: "Date de sortie", ja: "出国日", ru: "Дата выезда", es: "Fecha de salida", ko: "출국일", de: "Ausreisedatum"),
                        selection: $exitDate,
                        in: entryDate...,
                        displayedComponents: .date
                    )
                    .environment(\.locale, language.locale)
                }
            }
            .navigationTitle(language.pick(en: "Add Stay Interval", zh: "添加停留区间", fr: "Ajouter un séjour", ja: "滞在期間を追加", ru: "Добавить пребывание", es: "Añadir estancia", ko: "체류 기간 추가", de: "Aufenthalt hinzufügen"))
            .navigationBarTitleDisplayMode(.inline)
            .toolbar {
                ToolbarItem(placement: .cancellationAction) {
                    Button(LioMePagesCopy.cancel(language)) { dismiss() }
                }
                ToolbarItem(placement: .confirmationAction) {
                    Button(LioMePagesCopy.save(language)) {
                        let entry = LioLivingDay(picked: entryDate)
                        let exit = currentlyInChina ? nil : max(entry, LioLivingDay(picked: exitDate))
                        onAdd(entry, exit)
                        dismiss()
                    }
                }
            }
        }
        .tint(LioTheme.vermilion)
    }
}
#endif
