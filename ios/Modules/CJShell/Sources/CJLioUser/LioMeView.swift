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
            LioSectionHeader(language.text("Trip Pass", "出行通行证"))
        } content: {
            NavigationLink {
                LioSubscriptionView(language: language)
            } label: {
                row(language.text("Go2China Trip Pass", "Go2China 通行证"), symbol: "sparkles",
                    detail: language.text("Non-renewing 7–30 day passes via App Store", "非自动续期 7–30 天出行通行证 · App Store 购买"),
                    trailingChevron: true)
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
        .navigationTitle(language.text("Go2China Trip Pass", "Go2China 通行证"))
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
            Text(language.text(
                "Pay once for your China trip — 7 to 30 day passes never auto-renew. Only China Business Annual renews yearly.",
                "按趟付费、安心出行：7–30 天通行证到期不自动续费；仅商旅年卡按年续期。"
            ))
            .font(.subheadline)
            .foregroundStyle(LioTheme.inkSecondary)
            Text(language.text(
                "Emergency P0 safety help is always free, and your saved memory is never deleted when a pass expires.",
                "P0 紧急安全协助永久免费；通行证到期后你的记忆永远不会被系统删除。"
            ))
            .font(.footnote)
            .foregroundStyle(LioTheme.jade)
        }
    }

    private func activePassCard(_ entitlement: LioTripPassEntitlementState) -> some View {
        VStack(alignment: .leading, spacing: LioTheme.Spacing.xs) {
            HStack {
                Text(language.text("Active Pass", "当前有效通行证"))
                    .font(.caption.weight(.semibold))
                    .foregroundStyle(LioTheme.jade)
                Spacer(minLength: 8)
                Text(language.text(
                    "Through \(entitlement.formattedExpiryDate(language: language))",
                    "有效期至 \(entitlement.formattedExpiryDate(language: language))"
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
                        ru: "Войдите в аккаунт для синхронизации купонов eSIM и трансфера."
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
                Text(language.text("Offline or App Store sandbox mode", "离线或沙盒降级模式"))
                    .font(.subheadline.weight(.semibold))
                    .foregroundStyle(LioTheme.ink)
                Text(language.text(
                    "Showing reference USD prices while App Store products are unreachable. Reconnect to purchase or restore.",
                    "暂未连接 App Store 商品目录，以下仅展示美元参考价，联网后即可购买或恢复。"
                ))
                .font(.footnote)
                .foregroundStyle(LioTheme.inkSecondary)
                Button(language.text("Retry App Store", "重新连接 App Store")) {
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
        return VStack(alignment: .leading, spacing: LioTheme.Spacing.xs) {
            HStack(alignment: .firstTextBaseline) {
                VStack(alignment: .leading, spacing: 2) {
                    HStack(spacing: 6) {
                        Text(plan.localizedName(language))
                            .font(LioTheme.display(.title3).weight(.bold))
                            .foregroundStyle(LioTheme.ink)
                        if plan.highlighted {
                            Text(language.text("Popular", "主推"))
                                .font(.caption.weight(.semibold))
                                .lineLimit(1)
                                .fixedSize()
                                .foregroundStyle(LioTheme.onVermilion)
                                .padding(.horizontal, 8).padding(.vertical, 3)
                                .background(LioTheme.vermilion, in: Capsule())
                        }
                    }
                    Text(language.text(plan.subtitleEN, plan.subtitleZH))
                        .font(.footnote)
                        .foregroundStyle(LioTheme.inkSecondary)
                }
                Spacer(minLength: 8)
                VStack(alignment: .trailing, spacing: 2) {
                    Text(store.displayPrice(for: plan))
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
                    Text(language.text("Active on this Apple ID", "当前已生效"))
                } else if store.canPurchaseFromStoreKit {
                    Text(language.text("Buy with App Store · \(store.displayPrice(for: plan))", "通过 App Store 购买 · \(store.displayPrice(for: plan))"))
                } else {
                    Text(language.text("Reconnect to purchase", "联网后即可购买"))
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
                Text(language.text("Restore App Store purchases", "恢复 App Store 购买记录"))
                    .font(.subheadline.weight(.medium))
            }
        }
        .buttonStyle(LioSecondaryButtonStyle())
        .disabled(store.isRestoring)
        .accessibilityIdentifier("lio.subscription.restore")
    }

    private var comparison: some View {
        VStack(alignment: .leading, spacing: 0) {
            Text(language.text("Compare passes", "通行证权益对比"))
                .font(.headline)
                .padding(.bottom, LioTheme.Spacing.xs)
            ScrollView(.horizontal, showsIndicators: false) {
                VStack(alignment: .leading, spacing: 0) {
                    HStack {
                        Text(language.text("Feature", "权益"))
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
                            Text(language.text(benefit.en, benefit.zh))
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
            Text(language.text("Billing & privacy terms", "计费与隐私说明"))
                .font(.subheadline.weight(.semibold))
                .foregroundStyle(LioTheme.ink)
            Text(language.text(
                "Digital Trip Passes are billed through Apple In-App Purchase. External travel services (eSIM, airport pickup) are settled separately from App Store billing.",
                "数字通行证通过 Apple App 内购买结算。实体旅行服务（eSIM、接机）与 App Store 账单完全分离，互不混结。"
            ))
            .font(.caption)
            .foregroundStyle(LioTheme.inkSecondary)
            Text(language.text(
                "China Business Annual renews yearly unless cancelled at least 24 hours before renewal in Apple Account Settings.",
                "商旅年卡按年自动续期，可随时在 Apple 账号设置中提前 24 小时取消。"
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
                        ru: "Условия использования"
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
                        ru: "Политика конфиденциальности"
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
                .accessibilityLabel(language.text("Included", "包含"))
        case .excluded:
            Text("—").foregroundStyle(LioTheme.inkSecondary)
                .accessibilityLabel(language.text("Not included", "不包含"))
        case .text(let en, let zh):
            Text(language.text(en, zh)).font(.caption).multilineTextAlignment(.center)
        }
    }
}
#endif
