#if os(iOS)
import CJRunClient
import SwiftUI

private struct LioCloseMemoryKey: EnvironmentKey {
    static let defaultValue: (@MainActor () -> Void)? = nil
}

public extension EnvironmentValues {
    /// Set when the memory page is presented from Me; the page shows Done on its root and calls this.
    var lioCloseMemory: (@MainActor () -> Void)? {
        get { self[LioCloseMemoryKey.self] }
        set { self[LioCloseMemoryKey.self] = newValue }
    }
}

struct LioMeView: View {
    let language: LioLanguage
    let memory: AnyView?
    let pages: LioMePages?
    @State private var showingMemory = false
    @Environment(LioMeAvatarModel.self) private var setupAvatar: LioMeAvatarModel?
    @State private var localAvatar = LioMeAvatarModel()
    private var avatar: LioMeAvatarModel { setupAvatar ?? localAvatar }
    @Environment(\.lioAvatarClient) private var avatarClient
    @Environment(\.lioMeSession) private var session
    /// #2010: the memory item a trip canvas's label asked for; the memory page shows it when it is still saved.
    @State private var memoryItem: String?
    @State private var copiedProblemNotes = false
    @State private var sealTrigger = 0
    @Environment(\.accessibilityReduceMotion) private var reduceMotion
    @Environment(LioRouter.self) private var router: LioRouter?
    @Environment(\.lioLocationConsent) private var locationConsent
    @Environment(\.lioChatReviewConsent) private var chatReviewConsent
    @Environment(\.lioConsent) private var consent
    @Environment(\.lioOpenOfflineEmergencyCard) private var openOfflineEmergencyCard

    var body: some View {
        Group {
            if let pages = LioMePages.rebuilt(pages, language: language) {
                LioMeHomePage(avatar: avatar, language: language, pages: pages, memoryPage: memory)
            } else {
                current
            }
        }
        .task(id: session?.available == false ? nil : avatarClient?.sessionID) {
            guard session?.available != false else { return }
            await avatar.load(avatarClient)
        }
    }

    private var current: some View {
        NavigationStack {
            LioSettingsScrollPage {
                VStack(alignment: .leading, spacing: LioTheme.Spacing.xs) {
                    header
                    if avatar.notice != nil { LioAvatarStatus(language: language, model: avatar) }
                }
                .padding(.horizontal, LioTheme.Spacing.xs)
                LioSettingsGroupCard {
                    // The memory page owns its NavigationStack (it was a tab root), so it is presented on its
                    // own instead of being pushed into this stack: no stack inside a stack (#1458 review).
                    Button { showingMemory = true } label: {
                        row(language.text("My memory", "我的记忆"), symbol: "bookmark.fill", prominent: true,
                            detail: language.text("What Lio remembers about you", "Lio 记住的你的偏好"),
                            trailingChevron: true)
                    }
                    .buttonStyle(.plain)
                    .accessibilityIdentifier("lio.me.memory")
                    // #1747: AI processing, on or off.
                    if let consent {
                        LioSettingsRowDivider()
                        NavigationLink {
                            LioPrivacyView(language: language, consent: consent)
                        } label: {
                            row(LioConsentCopy.privacyTitle(language), symbol: "lock.shield",
                                detail: consent.aiProcessing ? language.text("AI processing is on", "AI 处理已开启")
                                                             : language.text("AI processing is off", "AI 处理已关闭"),
                                trailingChevron: true)
                        }
                        .buttonStyle(.plain)
                        .accessibilityIdentifier("lio.me.privacy")
                    }
                    // #2790: where no consent record is kept (previews), Me → Privacy holds only the chat review choice.
                    if consent == nil, let chatReviewConsent {
                        LioSettingsRowDivider()
                        NavigationLink {
                            LioChatReviewPrivacyView(language: language, consent: chatReviewConsent)
                        } label: {
                            row(LioConsentCopy.privacyTitle(language), symbol: "lock.shield",
                                detail: LioChatReviewConsentCopy.settingTitle(language),
                                trailingChevron: true)
                        }
                        .buttonStyle(.plain)
                        .accessibilityIdentifier("lio.me.privacy")
                    }
                    // #1748: where the in-app location choice is turned off (or on again).
                    if let locationConsent {
                        LioSettingsRowDivider()
                        NavigationLink {
                            LioLocationSettingsView(language: language, consent: locationConsent)
                        } label: {
                            row(language.text("Location", "位置"), symbol: "location",
                                detail: locationConsent.withdrawalIssue != nil ? language.text("Review location settings", "请检查位置设置")
                                    : locationConsent.allowed ? LioLocationConsentCopy.meRowOn(language)
                                                                : language.text("Off", "已关闭"),
                                trailingChevron: true)
                        }
                        .buttonStyle(.plain)
                        .accessibilityIdentifier("lio.me.location")
                    }
                }
                if LioRedesignFlags.current[.share] {
                    inviteSection
                }
                LioSettingsGroupCard {
                    LioSectionHeader(language.text("Help and feedback", "帮助与反馈"))
                } content: {
                    VStack(alignment: .leading, spacing: 4) {
                        Text(language.text("Report a problem", "反馈问题"))
                            .font(.body)
                            .foregroundStyle(LioTheme.ink)
                            .multilineTextAlignment(.leading)
                            .fixedSize(horizontal: false, vertical: true)
                        Text(language.text("Share a screenshot, the copied issue record and the time by email to admin@go2china.space.",
                                           "请将截图、复制的问题记录和发生时间发送邮件至 admin@go2china.space。"))
                            .font(.subheadline)
                            .foregroundStyle(LioTheme.inkSecondary)
                            .multilineTextAlignment(.leading)
                            .fixedSize(horizontal: false, vertical: true)
                        // R1 (#2782): the record the text mentions can be copied here; it only reads the notes
                        // already kept on this device, nothing is sent.
                        if !LioDiagnosticLog.shared.entries.isEmpty {
                            Button {
                                UIPasteboard.general.string = LioDiagnosticLog.shared.text(language)
                                withAnimation(LioMemoryCapsuleMotion.animation(reduceMotion: reduceMotion)) {
                                    copiedProblemNotes = true
                                }
                                sealTrigger += 1
                            } label: {
                                Text(copiedProblemNotes ? language.text("Copied", "已复制")
                                                        : language.text("Copy issue record", "复制问题记录"))
                                    .foregroundStyle(LioTheme.ink)
                                    .multilineTextAlignment(.leading)
                                    .fixedSize(horizontal: false, vertical: true)
                                    .frame(maxWidth: .infinity, minHeight: 44, alignment: .leading)
                                    .contentShape(Rectangle())
                            }
                            .buttonStyle(.plain)
                            .accessibilityIdentifier("lio.me.copy-problem-notes")
                        }
                    }
                    .padding(.vertical, 4)
                    .frame(maxWidth: .infinity, alignment: .leading)
                }
                if LioAppStoreReleaseFeature.showsTripPassStore() {
                    tripPassEntry
                }
                if LioAppStoreReleaseFeature.showsPlaceholderSubscription() {
                    previews
                }
            }
            .navigationTitle(language.text("Me", "我的"))
            .lioNavigationBarBackground(alwaysVisible: false)
            .lioSealCelebration(
                trigger: sealTrigger,
                text: language.text("已定", "已定"),
                sub: "COPIED",
                accessibilityLabel: language.text("Copied", "已复制")
            )
        }
        .tint(LioTheme.vermilion)
        .sheet(isPresented: $showingMemory, onDismiss: { memoryItem = nil }) { memorySheet }
        .onChange(of: router?.memoryRequest, initial: true) { _, request in
            guard let request, let router else { return }
            memoryItem = request.itemID
            showingMemory = true
            router.memoryRequest = nil
        }
    }

    private var tripPassEntry: some View {
        LioSettingsGroupCard {
            LioSectionHeader(language.pick(
                en: "Trip Pass",
                zh: "出行通行证",
                fr: "Trip Pass",
                ja: "Trip Pass",
                ru: "Trip Pass",
                es: "Trip Pass",
                ko: "Trip Pass",
                de: "Trip Pass"
            ))
        } content: {
            NavigationLink {
                LioSubscriptionView(language: language)
            } label: {
                row(
                    language.pick(
                        en: "Go2China Trip Pass",
                        zh: "Go2China 通行证",
                        fr: "Go2China Trip Pass",
                        ja: "Go2China Trip Pass",
                        ru: "Go2China Trip Pass",
                        es: "Go2China Trip Pass",
                        ko: "Go2China 트립 패스",
                        de: "Go2China Trip Pass"
                    ),
                    symbol: "sparkles",
                    detail: language.pick(
                        en: "Non-renewing 7–30 day passes via App Store",
                        zh: "非自动续期 7–30 天出行通行证 · App Store 购买",
                        fr: "Pass 7–30 jours sans renouvellement via App Store",
                        ja: "自動更新なし 7〜30日間パス（App Store）",
                        ru: "Разовые пропуска на 7–30 дней в App Store",
                        es: "Pases de 7–30 días sin renovación vía App Store",
                        ko: "자동 갱신 없는 7–30일 패스 · App Store 결제",
                        de: "Einmalpässe für 7–30 Tage im App Store (ohne Abo)"
                    ),
                    trailingChevron: true
                )
            }
            .buttonStyle(.plain)
            .accessibilityIdentifier("lio.me.subscription")
        }
    }

    private var previews: some View {
        LioSettingsGroupCard {
            LioSectionHeader(language.text("Previews", "功能预览"))
        } content: {
            NavigationLink {
                LioProfilePreview(language: language)
            } label: {
                row(language.text("Profile", "个人信息"), symbol: "person.text.rectangle",
                    detail: language.text("Read-only preview", "仅供预览，暂不能编辑"),
                    trailingChevron: true)
            }
            .buttonStyle(.plain)
            .accessibilityIdentifier("lio.me.profile")
        }
    }

    private var inviteSection: some View {
        LioSettingsGroupCard {
            LioArrivalInviteEntry(language: language, trailingChevron: true)
                .buttonStyle(.plain)
        }
    }

    /// The memory page keeps its own NavigationStack and puts Done in its own navigation bar (via
    /// `lioCloseMemory`), so nothing covers its back or keyboard Done buttons (#1489 follow-up).
    @ViewBuilder private var memorySheet: some View {
        if let memory {
            memory.environment(\.lioCloseMemory) { showingMemory = false }
                .environment(\.lioOpenMemoryItem, memoryItem)
        } else {
            NavigationStack {
                unavailable
                    .toolbar {
                        ToolbarItem(placement: .confirmationAction) {
                            Button { showingMemory = false } label: {
                                RunReadableText(text: language.text("Done", "完成"), color: LioTheme.vermilion)
                                    .fixedSize()
                                    .frame(minHeight: 44)
                            }
                            .accessibilityLabel(language.text("Done", "完成"))
                            .accessibilityIdentifier("lio.me.memory.done")
                        }
                    }
            }
            .tint(LioTheme.vermilion)
        }
    }

    private var header: some View {
        HStack(spacing: LioTheme.Spacing.sm) {
            LioMeAvatarSlot(language: language, model: avatar) {
                Text("G")
                    .font(LioTheme.display(.title).weight(.bold))
                    .foregroundStyle(LioTheme.onVermilion)
                    .frame(width: 60, height: 60)
                    .background(LioTheme.vermilion, in: Circle())
                    .accessibilityHidden(true)
            }
            VStack(alignment: .leading, spacing: 4) {
                Text(language.text("Traveller", "旅行者"))
                    .font(LioTheme.display(.title2).weight(.semibold))
                    .foregroundStyle(LioTheme.ink)
                    .fixedSize(horizontal: false, vertical: true)
                if LioAppStoreReleaseFeature.showsBetaChrome() {
                    Text(language.text("Internal tester", "内部测试账号"))
                        .font(.footnote.weight(.medium))
                        .foregroundStyle(LioTheme.jade)
                        .padding(.horizontal, 10).padding(.vertical, 4)
                        // Jade text on the plain surface keeps WCAG AA contrast; a tinted fill fell just short.
                        // A continuous rounded card keeps capsule styling at default sizes without clipping wrapped AX5 lines.
                        .background(LioTheme.surface, in: RoundedRectangle(cornerRadius: LioTheme.Radius.card, style: .continuous))
                        .overlay {
                            RoundedRectangle(cornerRadius: LioTheme.Radius.card, style: .continuous)
                                .stroke(LioTheme.jade.opacity(0.5), lineWidth: 1)
                        }
                        .fixedSize(horizontal: false, vertical: true)
                }
            }
            Spacer(minLength: 0)
            if let openOfflineEmergencyCard {
                Button {
                    openOfflineEmergencyCard()
                } label: {
                    Image(systemName: "sos.circle")
                        .font(.system(size: 20, weight: .regular))
                        .foregroundStyle(LioGlassPalette.sos)
                        .frame(width: 44, height: 44)
                        .contentShape(Circle())
                }
                .buttonStyle(.plain)
                .lioFloatingSurface(Circle(), interactive: true, style: .clear)
                .accessibilityLabel(LioV4FocusCopy.emergencyTitle(language))
                .accessibilityHint(LioV4FocusCopy.emergencyHelpAccessibilityHint(language))
                .accessibilityIdentifier("lio.v4.me.sos")
            }
        }
        .padding(.vertical, LioTheme.Spacing.sm)
    }

    private var unavailable: some View {
        Text(language.text("Nothing saved yet.", "还没有记住的内容。"))
            .foregroundStyle(LioTheme.inkSecondary)
            .frame(maxWidth: .infinity, maxHeight: .infinity)
            .lioPageCanvas()
    }

    private func row(_ title: String, symbol: String, prominent: Bool = false,
                     detail: String, trailingChevron: Bool = false) -> some View {
        HStack(spacing: 12) {
            LioMeRowIcon(symbol)
            VStack(alignment: .leading, spacing: 2) {
                Text(title)
                    .font(prominent ? .headline : .body)
                    .foregroundStyle(LioTheme.ink)
                Text(detail)
                    .font(.subheadline)
                    .foregroundStyle(LioTheme.inkSecondary)
            }
            .multilineTextAlignment(.leading)
            .fixedSize(horizontal: false, vertical: true)
            .frame(maxWidth: .infinity, alignment: .leading)
            if trailingChevron {
                Image(systemName: "chevron.forward")
                    .font(.footnote.weight(.semibold))
                    .foregroundStyle(LioTheme.inkSecondary)
                    .accessibilityHidden(true)
            }
        }
        .padding(.vertical, 4)
        .frame(maxWidth: .infinity, minHeight: 52, alignment: .leading)
        .contentShape(Rectangle())
    }
}

/// Profile page proposal: fields gathered from saved memory, editable later.
private struct LioProfilePreview: View {
    let language: LioLanguage

    var body: some View {
        List {
            Section {
                field(language.text("What Lio calls you", "称呼"), language.text("Not set", "未设置"))
                field(language.text("Home country", "常住国家"), language.text("Not set", "未设置"))
                field(language.text("Languages", "语言"), language.text("English", "中文"))
                field(language.text("Food and travel style", "饮食与出行偏好"),
                      language.text("From your memory", "来自「我的记忆」"))
            } footer: {
                Text(language.text("Lio fills these in from what you tell it. You can change or clear them any time.",
                                   "Lio 会根据你说过的内容整理这些信息，你可以随时修改或清除。"))
                    .foregroundStyle(LioTheme.ink)
            }
            .lioRow()
        }
        .lioPage()
        .navigationTitle(language.text("Profile", "个人信息"))
        .navigationBarTitleDisplayMode(.inline)
    }

    private func field(_ title: String, _ value: String) -> some View {
        HStack {
            Text(title)
            Spacer(minLength: 8)
            Text(value).foregroundStyle(LioTheme.inkSecondary)
        }
        .frame(minHeight: 44)
    }
}

/// StoreKit 2 Trip Pass store (ADR-0006 2026-12-28 revision): real Apple IAP for digital passes,
/// strictly separated from external physical-service perks (Apple 3.1.1 & 3.1.3(e)).
struct LioSubscriptionView: View {
    let language: LioLanguage
    @State private var store: LioTripPassStore
    private let ownsStoreLifecycle: Bool

    init(language: LioLanguage, store: LioTripPassStore? = nil) {
        self.language = language
        if let customStore = store {
            _store = State(initialValue: customStore)
            self.ownsStoreLifecycle = true
        } else {
            _store = State(initialValue: LioTripPassStore.shared)
            self.ownsStoreLifecycle = false
        }
    }

    var body: some View {
        ScrollView {
            VStack(alignment: .leading, spacing: LioTheme.Spacing.md) {
                headerBanner
                if let active = store.activeEntitlement {
                    activePassCard(active)
                }
                if store.catalogAvailability == .offlineOrSandboxFallback {
                    offlineBanner
                }
                if let noticeText = store.noticeMessage(language) {
                    Text(noticeText)
                        .font(.subheadline)
                        .foregroundStyle(LioTheme.ink)
                        .padding(LioTheme.Spacing.sm)
                        .frame(maxWidth: .infinity, alignment: .leading)
                        .lioCard(RoundedRectangle(cornerRadius: LioTheme.Radius.card, style: .continuous))
                        .accessibilityIdentifier("lio.subscription.notice")
                }
                ForEach(LioSubscriptionPlans.plans) { plan in
                    planCard(plan)
                }
                restoreRow
                comparison
                guaranteesCard
            }
            .padding(18)
        }
        .lioPageCanvas()
        .navigationTitle(language.pick(
            en: "Go2China Trip Pass",
            zh: "Go2China 通行证",
            fr: "Go2China Trip Pass",
            ja: "Go2China Trip Pass",
            ru: "Go2China Trip Pass",
            es: "Go2China Trip Pass",
            ko: "Go2China 트립 패스",
            de: "Go2China Trip Pass"
        ))
        .navigationBarTitleDisplayMode(.inline)
        .task {
            store.startObservingTransactions()
            await store.loadCatalogAndEntitlements()
        }
        .onDisappear {
            if ownsStoreLifecycle {
                store.stopObservingTransactions()
            }
        }
    }

    private var headerBanner: some View {
        VStack(alignment: .leading, spacing: LioTheme.Spacing.xs) {
            Text(language.pick(
                en: "Pay once for your China trip — 7 to 30 day passes never auto-renew. Only China Business Annual renews yearly.",
                zh: "按趟付费、安心出行：7–30 天通行证到期不自动续费；仅商旅年卡按年续期。",
                fr: "Payez une seule fois pour votre séjour : les pass 7–30 jours ne se renouvellent pas automatiquement. Seul le Pass Business Annuel est renouvelable.",
                ja: "旅行ごとの1回払い：7〜30日間パスは自動更新されません。ビジネス年パスのみ年額自動更新です。",
                ru: "Оплата один раз за поездку: пропуска на 7–30 дней не продлеваются автоматически. Автопродление только у годового бизнес-пропуска.",
                es: "Paga una vez por tu viaje: los pases de 7 a 30 días nunca se renuevan solos. Solo el Pase Business Anual se renueva al año.",
                ko: "여행마다 한 번만 결제하세요. 7–30일 패스는 자동 갱신되지 않으며 비즈니스 연간 패스만 매년 갱신됩니다.",
                de: "Einmal zahlen für deine Chinareise: Pässe für 7 bis 30 Tage verlängern sich nie automatisch. Nur der China Business Jahrespass verlängert sich jährlich."
            ))
            .font(.subheadline)
            .foregroundStyle(LioTheme.inkSecondary)
            Text(language.pick(
                en: "Emergency P0 safety help is always free, and your saved memory is never deleted when a pass expires.",
                zh: "P0 紧急安全协助永久免费；通行证到期后你的记忆永远不会被系统删除。",
                fr: "L'aide d'urgence P0 reste toujours gratuite et votre mémoire enregistrée n'est jamais supprimée à l'expiration.",
                ja: "緊急P0安全サポートは常に無料。パス期限切れでも保存メモリは削除されません。",
                ru: "Экстренная помощь P0 всегда бесплатна, а сохранённая память не удаляется после окончания пропуска.",
                es: "La ayuda de emergencia P0 es siempre gratuita y tu memoria guardada nunca se borra al vencer un pase.",
                ko: "긴급 P0 안전 지원은 항상 무료이며 패스가 만료되어도 저장된 메모리는 삭제되지 않습니다.",
                de: "Notfallhilfe (P0) ist immer kostenlos, und dein gespeicherter Verlauf wird bei Ablauf eines Passes niemals gelöscht."
            ))
            .font(.footnote)
            .foregroundStyle(LioTheme.jade)
        }
    }

    private func activePassCard(_ entitlement: LioTripPassEntitlementState) -> some View {
        VStack(alignment: .leading, spacing: LioTheme.Spacing.xs) {
            HStack {
                Text(language.pick(
                    en: "Active Pass",
                    zh: "当前有效通行证",
                    fr: "Pass actif",
                    ja: "有効なパス",
                    ru: "Активный пропуск",
                    es: "Pase activo",
                    ko: "활성 패스",
                    de: "Aktiver Pass"
                ))
                    .font(.caption.weight(.semibold))
                    .foregroundStyle(LioTheme.jade)
                Spacer(minLength: 8)
                let expiry = entitlement.formattedExpiryDate(language: language)
                Text(language.pick(
                    en: "Through \(expiry)",
                    zh: "有效期至 \(expiry)",
                    fr: "Valable jusqu'au \(expiry)",
                    ja: "\(expiry) まで有効",
                    ru: "Действует до \(expiry)",
                    es: "Válido hasta \(expiry)",
                    ko: "\(expiry)까지 유효",
                    de: "Gültig bis \(expiry)"
                ))
                .font(.caption)
                .foregroundStyle(LioTheme.inkSecondary)
            }
            Text(entitlement.plan.localizedName(language))
                .font(LioTheme.display(.title3).weight(.bold))
                .foregroundStyle(LioTheme.ink)
            Text(
                entitlement.syncedWithAccount
                    ? entitlement.plan.physicalPerksSummary(language)
                    : LioSubscriptionPlans.localize(
                        language,
                        en: "Sign in to sync member eSIM & airport pickup coupons to Travel Wallet.",
                        zh: "登录账号后即可在旅行卡包中同步会员 eSIM 与接机抵扣券。",
                        ja: "サインインすると会員eSIM・空港送迎クーポンが同期されます。",
                        ko: "로그인하면 회원 eSIM 및 공항 픽업 쿠폰이 동기화됩니다.",
                        fr: "Connectez-vous pour synchroniser vos coupons eSIM et transfert.",
                        es: "Inicia sesión para sincronizar tus cupones de eSIM y traslado.",
                        ru: "Войдите в аккаунт для синхронизации купонов eSIM и трансфера.",
                        de: "Melde dich an, um deine eSIM- und Flughafentransfer-Gutscheine ins Reise-Wallet zu synchronisieren."
                    )
            )
                .font(.footnote)
                .foregroundStyle(LioTheme.inkSecondary)
        }
        .padding(LioTheme.Spacing.md)
        .frame(maxWidth: .infinity, alignment: .leading)
        .lioCard(RoundedRectangle(cornerRadius: LioTheme.Radius.card, style: .continuous))
        .overlay {
            RoundedRectangle(cornerRadius: LioTheme.Radius.card, style: .continuous)
                .stroke(LioTheme.jade, lineWidth: 1.5)
        }
        .accessibilityIdentifier("lio.subscription.active")
    }

    private var offlineBanner: some View {
        HStack(alignment: .top, spacing: LioTheme.Spacing.xs) {
            Image(systemName: "wifi.slash")
                .foregroundStyle(LioTheme.gold)
                .accessibilityHidden(true)
            VStack(alignment: .leading, spacing: 4) {
                Text(language.pick(
                    en: "Offline or App Store sandbox mode",
                    zh: "离线或沙盒降级模式",
                    fr: "Mode hors ligne ou sandbox App Store",
                    ja: "オフラインまたはApp Storeサンドボックス",
                    ru: "Офлайн или режим песочницы App Store",
                    es: "Modo sin conexión o sandbox de App Store",
                    ko: "오프라인 또는 App Store 샌드박스 모드",
                    de: "Offline- oder App-Store-Sandbox-Modus"
                ))
                    .font(.subheadline.weight(.semibold))
                    .foregroundStyle(LioTheme.ink)
                Text(language.pick(
                    en: "Showing reference USD prices while App Store products are unreachable. Reconnect to purchase or restore.",
                    zh: "暂未连接 App Store 商品目录，以下仅展示美元参考价，联网后即可购买或恢复。",
                    fr: "Prix indicatifs en USD affichés tant que l'App Store est inaccessible. Reconnectez-vous pour acheter ou restaurer.",
                    ja: "App Storeに接続できないため参考USD価格を表示中です。再接続後に購入・復元できます。",
                    ru: "Показаны ориентировочные цены в USD, пока App Store недоступен. Подключитесь к сети для покупки или восстановления.",
                    es: "Mostrando precios de referencia en USD mientras App Store no responde. Reconéctate para comprar o restaurar.",
                    ko: "App Store에 연결할 수 없어 USD 참고 가격을 표시 중입니다. 재연결 후 구매하거나 복원하세요.",
                    de: "Es werden USD-Richtpreise angezeigt, solange App-Store-Produkte nicht erreichbar sind. Zum Kaufen oder Wiederherstellen erneut verbinden."
                ))
                .font(.footnote)
                .foregroundStyle(LioTheme.inkSecondary)
                Button(language.pick(
                    en: "Retry App Store",
                    zh: "重新连接 App Store",
                    fr: "Réessayer App Store",
                    ja: "App Storeへ再接続",
                    ru: "Повторить подключение",
                    es: "Reintentar App Store",
                    ko: "App Store 다시 연결",
                    de: "App Store erneut laden"
                )) {
                    Task { await store.loadCatalogAndEntitlements() }
                }
                .font(.footnote.weight(.semibold))
                .foregroundStyle(LioTheme.vermilion)
                .accessibilityIdentifier("lio.subscription.retry")
            }
        }
        .padding(LioTheme.Spacing.md)
        .frame(maxWidth: .infinity, alignment: .leading)
        .lioCard(RoundedRectangle(cornerRadius: LioTheme.Radius.card, style: .continuous))
        .accessibilityIdentifier("lio.subscription.offline")
    }

    private func planCard(_ plan: LioSubscriptionPlans.Plan) -> some View {
        let isActivePlan = store.activeEntitlement?.plan.id == plan.id
        let isPurchasing = store.purchasingProductID == plan.appleProductID
        let priceDisplay = store.displayPrice(for: plan)
        return VStack(alignment: .leading, spacing: LioTheme.Spacing.xs) {
            HStack(alignment: .firstTextBaseline) {
                VStack(alignment: .leading, spacing: 2) {
                    HStack(spacing: 6) {
                        Text(plan.localizedName(language))
                            .font(LioTheme.display(.title3).weight(.bold))
                            .foregroundStyle(LioTheme.ink)
                        if plan.highlighted {
                            Text(language.pick(
                                en: "Popular",
                                zh: "主推",
                                fr: "Populaire",
                                ja: "人気",
                                ru: "Хит",
                                es: "Popular",
                                ko: "인기",
                                de: "Beliebt"
                            ))
                                .font(.caption.weight(.semibold))
                                .lineLimit(1)
                                .fixedSize()
                                .foregroundStyle(LioTheme.onVermilion)
                                .padding(.horizontal, 8).padding(.vertical, 3)
                                .background(LioTheme.vermilion, in: Capsule())
                        }
                    }
                    Text(plan.localizedSubtitle(language))
                        .font(.footnote)
                        .foregroundStyle(LioTheme.inkSecondary)
                }
                Spacer(minLength: 8)
                VStack(alignment: .trailing, spacing: 2) {
                    Text(priceDisplay)
                        .font(.title3.weight(.semibold))
                        .monospacedDigit()
                        .foregroundStyle(LioTheme.ink)
                    Text(plan.billingKind.unitSuffix(language))
                        .font(.caption)
                        .foregroundStyle(LioTheme.inkSecondary)
                }
            }
            Text("\(plan.durationLabel(language)) · \(plan.billingKind.label(language))")
                .font(.caption)
                .foregroundStyle(LioTheme.inkSecondary)
            Text(plan.physicalPerksSummary(language))
                .font(.caption)
                .foregroundStyle(LioTheme.jade)
            Button {
                Task { await store.purchase(plan) }
            } label: {
                if isPurchasing {
                    ProgressView()
                        .frame(maxWidth: .infinity)
                } else if isActivePlan {
                    Text(language.pick(
                        en: "Active on this Apple ID",
                        zh: "当前已生效",
                        fr: "Actif sur cet identifiant Apple",
                        ja: "このApple IDで有効",
                        ru: "Активен для этого Apple ID",
                        es: "Activo en este Apple ID",
                        ko: "이 Apple ID에서 활성",
                        de: "Für diese Apple-ID aktiv"
                    ))
                } else if store.canPurchaseFromStoreKit {
                    Text(language.pick(
                        en: "Buy with App Store · \(priceDisplay)",
                        zh: "通过 App Store 购买 · \(priceDisplay)",
                        fr: "Acheter via App Store · \(priceDisplay)",
                        ja: "App Storeで購入 · \(priceDisplay)",
                        ru: "Купить в App Store · \(priceDisplay)",
                        es: "Comprar en App Store · \(priceDisplay)",
                        ko: "App Store에서 구매 · \(priceDisplay)",
                        de: "Über App Store kaufen · \(priceDisplay)"
                    ))
                } else {
                    Text(language.pick(
                        en: "Reconnect to purchase",
                        zh: "联网后即可购买",
                        fr: "Reconnectez-vous pour acheter",
                        ja: "再接続して購入",
                        ru: "Подключитесь для покупки",
                        es: "Reconéctate para comprar",
                        ko: "재연결 후 구매",
                        de: "Zum Kaufen erneut verbinden"
                    ))
                }
            }
            .buttonStyle(LioSecondaryButtonStyle())
            .disabled(isActivePlan || isPurchasing || !store.canPurchaseFromStoreKit)
            .accessibilityIdentifier("lio.subscription.\(plan.id)")
        }
        .padding(LioTheme.Spacing.md)
        .lioCard(RoundedRectangle(cornerRadius: LioTheme.Radius.card, style: .continuous))
        .overlay {
            if plan.highlighted {
                RoundedRectangle(cornerRadius: LioTheme.Radius.card, style: .continuous)
                    .stroke(LioTheme.vermilion, lineWidth: 1.5)
            }
        }
    }

    private var restoreRow: some View {
        Button {
            Task { await store.restorePurchases() }
        } label: {
            if store.isRestoring {
                ProgressView()
            } else {
                Text(language.pick(
                    en: "Restore App Store purchases",
                    zh: "恢复 App Store 购买记录",
                    fr: "Restaurer les achats App Store",
                    ja: "App Storeの購入を復元",
                    ru: "Восстановить покупки App Store",
                    es: "Restaurar compras de App Store",
                    ko: "App Store 구매 복원",
                    de: "App-Store-Käufe wiederherstellen"
                ))
                    .font(.subheadline.weight(.medium))
            }
        }
        .buttonStyle(LioSecondaryButtonStyle())
        .disabled(store.isRestoring)
        .accessibilityIdentifier("lio.subscription.restore")
    }

    private var comparison: some View {
        VStack(alignment: .leading, spacing: 0) {
            Text(language.pick(
                en: "Compare passes",
                zh: "通行证权益对比",
                fr: "Comparer les pass",
                ja: "パス特典を比較",
                ru: "Сравнение пропусков",
                es: "Comparar pases",
                ko: "패스 혜택 비교",
                de: "Pässe vergleichen"
            ))
                .font(.headline)
                .padding(.bottom, LioTheme.Spacing.xs)
            ScrollView(.horizontal, showsIndicators: false) {
                VStack(alignment: .leading, spacing: 0) {
                    HStack {
                        Text(language.pick(
                            en: "Feature",
                            zh: "权益",
                            fr: "Avantage",
                            ja: "特典",
                            ru: "Опция",
                            es: "Ventaja",
                            ko: "혜택",
                            de: "Funktion"
                        ))
                            .font(.footnote.weight(.semibold))
                            .frame(width: 132, alignment: .leading)
                        ForEach(LioSubscriptionPlans.plans) { plan in
                            Text(store.displayPrice(for: plan))
                                .font(.footnote.weight(.semibold))
                                .monospacedDigit()
                                .frame(width: 68)
                        }
                    }
                    .padding(.vertical, 6)
                    ForEach(LioSubscriptionPlans.benefits) { benefit in
                        Divider().overlay(LioTheme.hairline)
                        HStack {
                            Text(benefit.localizedTitle(language))
                                .font(.footnote)
                                .frame(width: 132, alignment: .leading)
                            ForEach(Array(benefit.values.enumerated()), id: \.offset) { _, value in
                                cell(value).frame(width: 68)
                            }
                        }
                        .padding(.vertical, 8)
                    }
                }
            }
        }
        .padding(LioTheme.Spacing.md)
        .lioCard(RoundedRectangle(cornerRadius: LioTheme.Radius.card, style: .continuous))
    }

    private var guaranteesCard: some View {
        VStack(alignment: .leading, spacing: LioTheme.Spacing.xs) {
            Text(language.pick(
                en: "Billing & privacy terms",
                zh: "计费与隐私说明",
                fr: "Facturation et confidentialité",
                ja: "課金とプライバシー条件",
                ru: "Условия оплаты и конфиденциальности",
                es: "Facturación y privacidad",
                ko: "결제 및 개인정보 안내",
                de: "Abrechnung & Datenschutz"
            ))
                .font(.subheadline.weight(.semibold))
                .foregroundStyle(LioTheme.ink)
            Text(language.pick(
                en: "Digital Trip Passes are billed through Apple In-App Purchase. External travel services (eSIM, airport pickup) are settled separately from App Store billing.",
                zh: "数字通行证通过 Apple App 内购买结算。实体旅行服务（eSIM、接机）与 App Store 账单完全分离，互不混结。",
                fr: "Les Trip Pass numériques sont facturés via Apple In-App Purchase. Les services externes (eSIM, transfert) sont réglés séparément.",
                ja: "デジタルTrip PassはAppleアプリ内課金で決済されます。eSIMや空港送迎など外部サービスは別会計です。",
                ru: "Цифровые Trip Pass оплачиваются через Apple In-App Purchase. Внешние услуги (eSIM, трансфер) оплачиваются отдельно.",
                es: "Los Trip Pass digitales se cobran mediante Apple In-App Purchase. Los servicios externos (eSIM, traslado) se facturan por separado.",
                ko: "디지털 Trip Pass는 Apple 인앱 결제로 청구됩니다. eSIM 및 공항 픽업 등 외부 서비스는 별도로 정산됩니다.",
                de: "Digitale Trip Pässe werden über Apple In-App-Käufe abgerechnet. Externe Reisedienste (eSIM, Flughafentransfer) werden getrennt vom App Store abgerechnet."
            ))
            .font(.caption)
            .foregroundStyle(LioTheme.inkSecondary)
            Text(language.pick(
                en: "China Business Annual renews yearly unless cancelled at least 24 hours before renewal in Apple Account Settings.",
                zh: "商旅年卡按年自动续期，可随时在 Apple 账号设置中提前 24 小时取消。",
                fr: "Le Pass Business Annuel se renouvelle chaque année sauf annulation au moins 24 h avant dans les réglages Apple.",
                ja: "中国ビジネス年パスは更新24時間前までにAppleアカウント設定で解約しない限り年額自動更新されます。",
                ru: "Годовой бизнес-пропуск продлевается ежегодно, если не отменить его минимум за 24 часа в настройках Apple.",
                es: "El Pase Business Anual se renueva anualmente salvo cancelación al menos 24 horas antes en ajustes de Apple.",
                ko: "중국 비즈니스 연간 패스는 갱신 24시간 전까지 Apple 계정 설정에서 해지하지 않으면 매년 자동 갱신됩니다.",
                de: "Der China Business Jahrespass verlängert sich jährlich, sofern er nicht mindestens 24 Stunden vorher in den Apple-Kontoeinstellungen gekündigt wird."
            ))
            .font(.caption)
            .foregroundStyle(LioTheme.inkSecondary)
            HStack(spacing: LioTheme.Spacing.md) {
                Link(
                    LioSubscriptionPlans.localize(
                        language,
                        en: "Terms of Use (EULA)",
                        zh: "使用条款（EULA）",
                        ja: "利用規約（EULA）",
                        ko: "이용약관 (EULA)",
                        fr: "Conditions d’utilisation",
                        es: "Términos de uso",
                        ru: "Условия использования",
                        de: "Nutzungsbedingungen (EULA)"
                    ),
                    destination: LioAppStoreReleaseFeature.termsURL
                )
                .font(.caption.weight(.semibold))
                .foregroundStyle(LioTheme.vermilion)
                .accessibilityIdentifier("lio.subscription.terms")

                Link(
                    LioSubscriptionPlans.localize(
                        language,
                        en: "Privacy Policy",
                        zh: "隐私政策",
                        ja: "プライバシーポリシー",
                        ko: "개인정보 처리방침",
                        fr: "Politique de confidentialité",
                        es: "Política de privacidad",
                        ru: "Политика конфиденциальности",
                        de: "Datenschutzerklärung"
                    ),
                    destination: LioAppStoreReleaseFeature.privacyURL
                )
                .font(.caption.weight(.semibold))
                .foregroundStyle(LioTheme.vermilion)
                .accessibilityIdentifier("lio.subscription.privacy")
            }
            .padding(.top, 4)
        }
        .padding(LioTheme.Spacing.md)
        .frame(maxWidth: .infinity, alignment: .leading)
        .lioCard(RoundedRectangle(cornerRadius: LioTheme.Radius.card, style: .continuous))
    }

    @ViewBuilder private func cell(_ value: LioSubscriptionPlans.Benefit.Value) -> some View {
        switch value {
        case .included:
            Image(systemName: "checkmark").foregroundStyle(LioTheme.jade)
                .accessibilityLabel(value.localized(language))
        case .excluded:
            Text("—").foregroundStyle(LioTheme.inkSecondary)
                .accessibilityLabel(value.localized(language))
        case .text:
            Text(value.localized(language)).font(.caption).multilineTextAlignment(.center)
        }
    }
}
#endif
