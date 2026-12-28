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
            LioSettingsRowDivider()
            NavigationLink {
                LioSubscriptionView(language: language)
            } label: {
                row(language.text("Go2China plans", "Go2China 会员"), symbol: "sparkles",
                    detail: language.text("Coming soon · free during the beta", "即将推出 · 内测期间免费"),
                    trailingChevron: true)
            }
            .buttonStyle(.plain)
            .accessibilityIdentifier("lio.me.subscription")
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

/// Plans preview only: no purchase button is enabled and nothing talks to StoreKit.
struct LioSubscriptionView: View {
    let language: LioLanguage

    var body: some View {
        ScrollView {
            VStack(alignment: .leading, spacing: LioTheme.Spacing.md) {
                Text(language.text("Everything is free during the internal beta. Plans below are a preview and can't be bought yet.",
                                   "内测期间全部功能免费。以下会员方案仅供预览，暂不能购买，也不会扣费。"))
                    .font(.subheadline)
                    .foregroundStyle(LioTheme.inkSecondary)
                ForEach(LioSubscriptionPlans.plans) { plan in planCard(plan) }
                comparison
            }
            .padding(18)
        }
        .lioPageCanvas()
        .navigationTitle(language.text("Go2China plans", "Go2China 会员"))
        .navigationBarTitleDisplayMode(.inline)
    }

    private func planCard(_ plan: LioSubscriptionPlans.Plan) -> some View {
        VStack(alignment: .leading, spacing: LioTheme.Spacing.xs) {
            HStack(alignment: .firstTextBaseline) {
                Text(language.text(plan.nameEN, plan.nameZH)).font(LioTheme.display(.title2).weight(.bold))
                if plan.highlighted {
                    Text(language.text("Popular", "推荐"))
                        .font(.caption.weight(.semibold))
                        .lineLimit(1)
                        .fixedSize()
                        .foregroundStyle(LioTheme.onVermilion)
                        .padding(.horizontal, 8).padding(.vertical, 3)
                        .background(LioTheme.vermilion, in: Capsule())
                }
                Spacer(minLength: 8)
                Text(plan.priceText).font(.title2.weight(.semibold)).monospacedDigit()
                Text(language.text("/ month", "/ 月")).font(.subheadline).foregroundStyle(LioTheme.inkSecondary)
            }
            Button(language.text("Coming soon", "即将推出")) {}
                .buttonStyle(LioSecondaryButtonStyle())
                .disabled(true)
                .accessibilityIdentifier("lio.subscription.\(plan.id)")
        }
        .padding(LioTheme.Spacing.md)
        .lioCard(RoundedRectangle(cornerRadius: LioTheme.Radius.card))
        .overlay {
            if plan.highlighted {
                RoundedRectangle(cornerRadius: LioTheme.Radius.card).stroke(LioTheme.vermilion, lineWidth: 1.5)
            }
        }
    }

    private var comparison: some View {
        VStack(alignment: .leading, spacing: 0) {
            Text(language.text("Compare plans", "权益对比")).font(.headline).padding(.bottom, LioTheme.Spacing.xs)
            HStack {
                Spacer(minLength: 0).frame(maxWidth: .infinity)
                ForEach(LioSubscriptionPlans.plans) { plan in
                    Text(language.text(plan.nameEN, plan.nameZH)).font(.footnote.weight(.semibold))
                        .lineLimit(1).minimumScaleFactor(0.75)
                        .frame(width: 74)
                }
            }
            .padding(.vertical, 6)
            ForEach(LioSubscriptionPlans.benefits) { benefit in
                Divider().overlay(LioTheme.hairline)
                HStack {
                    Text(language.text(benefit.en, benefit.zh)).font(.subheadline)
                        .frame(maxWidth: .infinity, alignment: .leading)
                    ForEach(Array(benefit.values.enumerated()), id: \.offset) { _, value in
                        cell(value).frame(width: 74)
                    }
                }
                .padding(.vertical, 8)
            }
            Text(language.text("Draft benefits. Final plans and prices will be announced before any charge.",
                               "权益为草案。正式方案与价格会在收费前另行公布。"))
                .font(.footnote).foregroundStyle(LioTheme.inkSecondary).padding(.top, LioTheme.Spacing.xs)
        }
        .padding(LioTheme.Spacing.md)
        .lioCard(RoundedRectangle(cornerRadius: LioTheme.Radius.card))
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
