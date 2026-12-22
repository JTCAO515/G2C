import Foundation

/// The App's ICP filing number (#3433), shown in Settings > About. Fixed text, no switch. The number is the same
/// in both app languages and is not translated; only the label is.
enum LioIcpFiling {
    static let number = "粤ICP备2026210160号-2A"
    /// The public MIIT query site. Tapping the row opens it in the system browser; the App itself sends nothing.
    static let queryURL = URL(string: "https://beian.miit.gov.cn/")!

    static func label(_ language: LioLanguage) -> String {
        language.text("ICP Filing No.", "ICP备案号")
    }

    /// The whole line, as VoiceOver reads it and as the tests pin it.
    static func line(_ language: LioLanguage) -> String {
        language.text("ICP Filing No.: ", "ICP备案号：") + number
    }
}

/// The one-card actions also run in the host-side Swift tests.
@MainActor enum LioMeCardActions {
    static func editingDisabled(profile: LioMeProfileModel, clearing: Bool) -> Bool {
        profile.saving || clearing
    }

    static func confirmedClear(_ review: LioMeClearReview?, owner: LioProfileSetupClient.Owner?,
                               memory: (any LioUnderstandingMemoryControlling)?) -> Data? {
        guard let review, review.owner == owner, let action = review.action,
              action == memory?.confirmedDeletionAction else { return nil }
        return action
    }

    /// Keep the latest request in the router until the sheet that owns presentation has closed.
    static func takeMemoryRequest(from router: LioRouter?, afterEditing: Bool,
                                  editingProfile: Bool, renaming: Bool, deleting: Bool,
                                  showingMemory: Bool) -> LioRouter.MemoryRequest? {
        guard !editingProfile, !renaming, !deleting, !showingMemory else { return nil }
        if let router, let request = router.memoryRequest {
            router.memoryRequest = nil
            return request
        }
        return afterEditing ? .init(itemID: nil) : nil
    }
}

#if os(iOS)
import SwiftUI
import UIKit

/// The filing-number row for Settings > About (#3433): label on the left, the number on the right, and a tap opens
/// the MIIT query site in the system browser (a plain link: no request from the App, nothing sent).
public struct LioIcpFilingRow: View {
    let language: LioLanguage

    public init(language: LioLanguage) { self.language = language }

    public var body: some View {
        Link(destination: LioIcpFiling.queryURL) {
            HStack(spacing: 12) {
                LioMeRowIcon("checkmark.seal")
                // The number goes under the label: beside it, a long number is broken across three lines.
                VStack(alignment: .leading, spacing: 4) {
                    LioMeBilingual(language, "ICP Filing No.", "ICP备案号")
                    Text(verbatim: LioIcpFiling.number)
                        .foregroundStyle(LioTheme.ink)
                        .fixedSize(horizontal: false, vertical: true)
                }
                Spacer(minLength: 8)
                Image(systemName: "arrow.up.right.square").font(.footnote)
                    .foregroundStyle(LioTheme.inkSecondary).accessibilityHidden(true)
            }
            .frame(minHeight: 52)
        }
        .accessibilityElement(children: .ignore)
        .accessibilityLabel(LioIcpFiling.line(language))
        .accessibilityAddTraits(.isLink)
        .accessibilityIdentifier("lio.me.icp-filing")
    }
}

/// What the host gives the rebuilt Me page (#2672). Settings and account actions stay the host's: the page only
/// arranges them.
public struct LioMePages {
    /// Language and appearance rows.
    let general: AnyView
    /// Terms and privacy rows for "About".
    let about: AnyView
    /// The host's account-deletion page; nil where the host has none.
    let deletion: AnyView?
    let signOut: (@MainActor () -> Void)?
    let profile: LioMeProfileSource?
    let memory: (any LioUnderstandingMemoryControlling)?
    /// The existing confirmation page for the deletion `memory` last prepared. It closes itself.
    let memoryDeletion: (@MainActor () -> AnyView?)?
    /// "How Lio sees you" (#2672). nil until a host supplies its sources, and then shown only with the build's switch.
    var lioView: LioMeLioViewSources?

    public init<General: View, About: View>(
        deletion: AnyView? = nil, signOut: (@MainActor () -> Void)? = nil, profile: LioMeProfileSource? = nil,
        memory: (any LioUnderstandingMemoryControlling)? = nil,
        memoryDeletion: (@MainActor () -> AnyView?)? = nil,
        @ViewBuilder general: () -> General, @ViewBuilder about: () -> About
    ) {
        self.general = AnyView(general())
        self.about = AnyView(about())
        self.deletion = deletion
        self.signOut = signOut
        self.profile = profile
        self.memory = memory
        self.memoryDeletion = memoryDeletion
    }
}

extension LioMePages {
    @MainActor static func rebuilt(_ hostPages: Self?, language: LioLanguage) -> Self? {
        guard LioMeUnderstandingFeature.enabledInBuild else { return nil }
        #if DEBUG
        if hostPages == nil, LioMePreview.enabled {
            return LioMePreview.pages(language: language, general: AnyView(LioAppearancePicker(language: language)))
        }
        #endif
        return hostPages
    }
}

private struct LioMePagesKey: EnvironmentKey {
    static var defaultValue: LioMePages? { nil }
}

extension EnvironmentValues {
    @Entry var lioMeSession: LioSessionAvailability? = nil
    var lioMePages: LioMePages? {
        get { self[LioMePagesKey.self] }
        set { self[LioMePagesKey.self] = newValue }
    }
}

public extension View {
    func lioMePages(_ pages: LioMePages?) -> some View { environment(\.lioMePages, pages) }
}

/// A label with the English on top and the Chinese under it (#2136), in both app languages. VoiceOver reads the
/// app language only.
struct LioMeBilingual: View {
    let language: LioLanguage
    let en: String
    let zh: String
    var font: Font = .body
    var color: Color = LioTheme.ink

    init(_ language: LioLanguage, _ en: String, _ zh: String, font: Font = .body, color: Color = LioTheme.ink) {
        self.language = language
        self.en = en
        self.zh = zh
        self.font = font
        self.color = color
    }

    var body: some View {
        VStack(alignment: .leading, spacing: 1) {
            Text(verbatim: en).font(font).foregroundStyle(color)
            Text(verbatim: zh).font(.footnote).foregroundStyle(LioTheme.inkSecondary)
        }
        .multilineTextAlignment(.leading)
        .fixedSize(horizontal: false, vertical: true)
        .accessibilityElement(children: .ignore)
        .accessibilityLabel(language.text(en, zh))
    }
}

private struct LioMeSectionTitle: View {
    let language: LioLanguage
    let en: String
    let zh: String

    var body: some View {
        LioMeBilingual(language, en, zh, font: .subheadline.weight(.semibold))
            .textCase(nil)
            .accessibilityAddTraits(.isHeader)
    }
}

/// A list row: icon well and a bilingual title.
private struct LioMeRowLabel: View {
    let language: LioLanguage
    let symbol: String
    let en: String
    let zh: String

    var body: some View {
        HStack(spacing: 12) {
            LioMeRowIcon(symbol)
            LioMeBilingual(language, en, zh)
        }
        .padding(.vertical, 2)
        .frame(minHeight: 52, alignment: .leading)
    }
}

/// One profile and memory card, followed by Invitation when sharing is available.
struct LioMeHomePage: View {
    let avatar: LioMeAvatarModel
    let language: LioLanguage
    let pages: LioMePages
    let memoryPage: AnyView?
    @Environment(LioMeProfileModel.self) private var profile
    @Environment(\.lioMeSession) private var session
    @State private var memoryUpdate = LioMeMemoryUpdate.unknown
    @State private var managingMemory = false
    @State private var renaming = false
    @State private var editingProfile = false
    @State private var memoryAfterEditing = false
    @State private var showingMemory = false
    @State private var memoryItem: String?
    @State private var deletingMemory: DeletionSheet?
    @State private var removing: (row: LioUnderstandingRow, shown: LioMeProfile)?
    @State private var confirmingClear = false
    @State private var clearing = false
    @State private var clearReview: LioMeClearReview?
    @State private var clearTask: Task<Void, Never>?
    @State private var notice: String?
    @State private var visible = false
    @State private var couldNotSavePause = false
    @Environment(LioRouter.self) private var router: LioRouter?
    @Environment(\.lioConsent) private var consent
    @Environment(\.lioConsentSessionIsCurrent) private var sessionIsCurrent
    @Environment(\.lioMyCardsEnabled) private var myCardsEnabledOverride
    @Environment(\.lioMyCardsSources) private var explicitMyCardsSources
    @Environment(\.lioRoadbookDirectory) private var roadbookDirectory
    @Environment(\.scenePhase) private var phase
    @Environment(\.dynamicTypeSize) private var typeSize
    @State private var myCardsModel = LioMyCardsModel()

    private struct DeletionSheet: Identifiable {
        let id = UUID()
        let view: AnyView
    }

    private var memoryState: LioUnderstandingMemoryState { .forCard(pages.memory) }

    /// The card reads memories only while it is on screen and no other memory page is over it: they share one host.
    private var reading: Bool {
        (managingMemory || LioMeUnderstanding.canSummarize(consent))
            && session?.available != false && visible && !showingMemory && !editingProfile
            && deletingMemory == nil && !clearing && phase == .active
    }

    var body: some View {
        NavigationStack {
            ScrollView {
                VStack(alignment: .leading, spacing: 14) {
                    identity.padding(.horizontal, 6).padding(.vertical, 8)
                    NavigationLink {
                        fullStory
                    } label: {
                        story(preview: true).meGlassCard().contentShape(Rectangle())
                    }
                    .buttonStyle(.plain)
                    .accessibilityIdentifier("lio.me.understanding.open")
                    if myCardsEnabled {
                        NavigationLink {
                            LioMyCardsView(language: language, model: myCardsModel, sources: resolvedMyCardsSources)
                        } label: {
                            LioMyCardsEntryTile(language: language, badgeText: myCardsBadgeText,
                                                enabled: myCardsEnabled)
                        }
                        .buttonStyle(.plain)
                    }
                    if LioMeInvitationDraft.sharingEnabled(.current) || LioMePreview.enabled {
                        NavigationLink {
                            LioMeInvitePage(language: language, signature: name, owner: pages.profile?.owner)
                        } label: {
                            LioMeInvitationTile(language: language)
                        }
                        .buttonStyle(.plain)
                        .accessibilityIdentifier("lio.me.invite")
                    }
                }
                .frame(maxWidth: LioGlassMetrics.maxBarWidth)
                .padding(.horizontal, 11).padding(.vertical, 10)
                .frame(maxWidth: .infinity)
            }
            .background { LioMeCanvas() }
            .toolbar(.hidden, for: .navigationBar)
        }
        .tint(LioTheme.vermilion)
        .onAppear { visible = true }
        .onDisappear { visible = false }
        .task(id: readKey(active: visible)) {
            if visible { await profile.load(pages.profile, session: session) }
        }
        .task(id: readKey(active: memoryUpdateOwner != nil)) {
            memoryUpdate = .unknown
            guard let owner = memoryUpdateOwner, let read = pages.profile?.readMemoryUpdate else { return }
            let change = await LioMeMemoryUpdate.read(owner: owner, using: read)
            guard !Task.isCancelled else { return }
            memoryUpdate = change
        }
        .task(id: readKey(active: reading)) {
            guard reading, let memory = pages.memory else { return }
            await readMemories(memory)
        }
        .onChange(of: LioMeCardActions.confirmedClear(clearReview, owner: pages.profile?.owner, memory: pages.memory),
                  initial: true) { _, action in
            if let action, pages.memory?.settleClear(action) == true { clearReview = nil }
        }
        .onChange(of: session) { _, next in
            clearTask?.cancel()
            if next?.available == false { myCardsModel.clearMemoryState() }
        }
        .onChange(of: phase) { _, next in
            if next != .active { myCardsModel.clearMemoryState() }
        }
        .task(id: myCardsReloadKey) {
            guard myCardsEnabled, visible, session?.available != false, phase == .active else {
                if !myCardsEnabled || session?.available == false || phase != .active {
                    myCardsModel.clearMemoryState()
                }
                return
            }
            myCardsModel.bind(sources: resolvedMyCardsSources)
            myCardsModel.reload()
        }
        .onChange(of: visible) { _, shown in
            guard !shown else { return }
            // Deleting stops when the traveller leaves Me: another memory page may need the same host.
            clearTask?.cancel()
            if !showingMemory, deletingMemory == nil { pages.memory?.disappear() }
        }
        .sheet(isPresented: $showingMemory, onDismiss: {
            memoryItem = nil
            presentRequestedMemory()
        }) { memorySheet }
        .sheet(item: $deletingMemory, onDismiss: { presentRequestedMemory() }) { $0.view }
        .sheet(isPresented: $renaming, onDismiss: { presentRequestedMemory() }) {
            LioMeNameEditor(language: language, model: profile)
        }
        .sheet(isPresented: $editingProfile, onDismiss: { presentRequestedMemory() }) {
            LioMeEditPage(language: language, model: profile, openMemories: openMemoriesAfterEditing)
        }
        .onChange(of: router?.memoryRequest, initial: true) { _, request in
            if request != nil { presentRequestedMemory() }
        }
        .alert(language.text("Delete this?", "删除这一条？"),
               isPresented: Binding(get: { removing != nil }, set: { if !$0 { removing = nil } }),
               presenting: removing) { pending in
            Button(language.text("Delete", "删除"), role: .destructive) {
                deleteConfirmed(pending.row, from: pending.shown)
            }
            Button(language.text("Cancel", "取消"), role: .cancel) {}
        } message: { pending in
            Text(removalMessage(pending.row))
        }
        .alert(language.text("Delete all saved memories?", "删除全部已保存的记忆？"), isPresented: $confirmingClear) {
            Button(language.text("Delete all", "全部删除"), role: .destructive) { clearAll() }
            Button(language.text("Cancel", "取消"), role: .cancel) {}
        } message: {
            Text(clearScope)
        }
        .alert(notice ?? "", isPresented: Binding(get: { notice != nil }, set: { if !$0 { notice = nil } })) {
            Button(language.text("OK", "好"), role: .cancel) {}
        }
        .alert(LioMemoryConsentCopy.settingFailed(language), isPresented: $couldNotSavePause) {
            Button(language.text("OK", "好"), role: .cancel) {}
        }
    }

    private var editingDisabled: Bool {
        LioMeCardActions.editingDisabled(profile: profile, clearing: clearing)
    }

    private func presentRequestedMemory() {
        guard let request = LioMeCardActions.takeMemoryRequest(
            from: router, afterEditing: memoryAfterEditing, editingProfile: editingProfile,
            renaming: renaming, deleting: deletingMemory != nil, showingMemory: showingMemory
        ) else { return }
        memoryItem = request.itemID
        memoryAfterEditing = false
        showingMemory = true
    }

    private var openMemoriesAfterEditing: (@MainActor () -> Void)? {
        guard memoryPage != nil else { return nil }
        return { memoryAfterEditing = true }
    }

    private func readKey(active: Bool) -> LioMeReadKey {
        LioMeReadKey(owner: pages.profile?.owner, session: session, active: active)
    }

    private struct MyCardsReloadKey: Equatable {
        let enabled: Bool
        let owner: String?
        let directory: URL?
        let sessionRevision: UUID?
        let visible: Bool
        let sessionAvailable: Bool
        let active: Bool
    }

    private var myCardsEnabled: Bool {
        LioMyCardsFeature.isEnabled(override: myCardsEnabledOverride)
    }

    private var myCardsOwnerKey: String? {
        pages.profile?.owner.map { "\($0.environment.uuidString)/\($0.account.uuidString)" }
    }

    private var resolvedMyCardsSources: LioMyCardsSources? {
        LioMyCardsSources.resolve(explicit: explicitMyCardsSources, roadbookDirectory: roadbookDirectory,
                                  ownerKey: myCardsOwnerKey, isCurrent: sessionIsCurrent)
    }

    private var myCardsReloadKey: MyCardsReloadKey {
        MyCardsReloadKey(
            enabled: myCardsEnabled,
            owner: myCardsOwnerKey,
            directory: resolvedMyCardsSources?.store?.directory.standardizedFileURL,
            sessionRevision: session?.revision,
            visible: visible,
            sessionAvailable: session?.available != false,
            active: phase == .active
        )
    }

    private var myCardsBadgeText: String? {
        let available = session?.available != false && phase == .active && myCardsModel.canShowCountBadge
        return LioMyCardsModel.badgeText(count: myCardsModel.cardCount, available: available, language: language)
    }

    private func readMemories(_ memory: any LioUnderstandingMemoryControlling) async {
        let review = clearReview
        await memory.appear()
        guard !Task.isCancelled, let review, review == clearReview, review.owner == pages.profile?.owner else { return }
        // Only a list interruption can be resolved here. Receipts are handled by confirmedDeletionAction.
        if !review.waiting(owner: pages.profile?.owner, confirmed: nil, after: memory.state) {
            clearReview = nil
        }
    }

    private var waitingForClear: Bool {
        clearReview?.waiting(owner: pages.profile?.owner, confirmed: pages.memory?.confirmedDeletionAction) == true
    }

    private var memoryUpdateOwner: LioProfileSetupClient.Owner? {
        guard reading, pages.memory != nil, !waitingForClear else { return nil }
        return pages.profile?.owner
    }

    private var currentProfile: LioMeProfile? {
        guard session?.available != false, phase == .active else { return nil }
        return profile.visibleProfile(for: pages.profile?.owner)
    }

    private var name: String? { currentProfile?.preferredName.flatMap(LioMeUnderstanding.validName) }

    private var identity: some View {
        VStack(alignment: .leading) {
            HStack(spacing: 10) {
                LioMeAvatarSlot(language: language, model: avatar, showsEditBadge: false) {
                    Image(systemName: "person.crop.circle.fill").resizable().frame(width: 60, height: 60)
                        .foregroundStyle(LioGlassPalette.muted).accessibilityHidden(true)
                }
                .disabled(editingDisabled)
                Text(verbatim: name ?? language.text("Me", "我的"))
                    .lioScaledFont(23, weight: .heavy, relativeTo: .title2)
                    .fixedSize(horizontal: false, vertical: true)
                if currentProfile != nil, profile.editable {
                    Button { renaming = true } label: {
                        Image(systemName: "pencil").font(.subheadline.bold()).dynamicTypeSize(...DynamicTypeSize.xxxLarge)
                            .frame(width: 28, height: 28).lioFloatingSurface(Circle(), interactive: true, style: .clear)
                            .frame(width: 44, height: 44).contentShape(Rectangle())
                    }
                    .disabled(editingDisabled)
                    .accessibilityLabel(language.text("Change what Lio calls you", "修改 Lio 对你的称呼"))
                    .accessibilityIdentifier("lio.me.name")
                }
            }
            .foregroundStyle(LioGlassPalette.selected)
            if avatar.notice != nil { LioAvatarStatus(language: language, model: avatar) }
            if profile.readFailed {
                Text(language.text("Couldn’t refresh your profile.", "暂时无法更新个人资料。"))
                    .font(.subheadline).foregroundStyle(LioGlassPalette.muted)
            }
        }
    }

    private var storyStatus: String? {
        if waitingForClear {
            return language.text("Deletion isn’t confirmed. Check Memory deletions under Edit.",
                                 "暂时无法确认删除结果。请点「编辑」查看记忆删除记录。")
        }
        if consent?.memoryUnsynced != nil { return LioMemoryConsentCopy.syncing(language) }
        if !LioMeUnderstanding.canSummarize(consent) {
            return language.text("Only your profile is shown until memory is enabled.", "记忆未开启，仅显示个人资料。")
        }
        return nil
    }

    private func story(preview: Bool) -> some View {
        let stored = currentProfile
        let status = storyStatus
        let allowed = status == nil && reading && !managingMemory
        let updated = (allowed ? memoryUpdate : .unknown)
            .label(profile: stored?.updatedAt, owner: memoryUpdateOwner, language: language)
        return LioMeStory(language: language, profile: stored, state: allowed ? memoryState : .loading,
                          updated: updated, status: status, preview: preview)
    }

    private var fullStory: some View {
        VStack(spacing: 12) {
            HStack {
                LioMeBackButton(language: language)
                Spacer()
                if (currentProfile != nil && profile.editable) || memoryPage != nil {
                    Button { editingProfile = true } label: {
                        Image(systemName: "pencil").font(.title3.bold()).dynamicTypeSize(...DynamicTypeSize.xxxLarge)
                            .frame(width: 44, height: 44).lioFloatingSurface(Circle(), interactive: true, style: .clear)
                    }
                    .foregroundStyle(LioGlassPalette.selected)
                    .disabled(editingDisabled)
                    .accessibilityLabel(language.text("Edit", "编辑"))
                    .accessibilityIdentifier("lio.me.understanding.edit")
                }
            }
            .padding(.horizontal, 16)
            GeometryReader { geometry in
                ScrollView {
                    VStack(spacing: 14) {
                        story(preview: false)
                            .frame(minHeight: max(0, geometry.size.height - 80), alignment: .top)
                            .meGlassCard()
                        NavigationLink {
                            List { understanding }
                                .lioPage()
                                .navigationTitle(language.text("Manage memory", "管理记忆"))
                                .navigationBarTitleDisplayMode(.inline)
                                .toolbar(.visible, for: .navigationBar)
                                .lioHidesTabBar()
                                .onAppear { managingMemory = true }
                                .onDisappear { managingMemory = false }
                        } label: {
                            Label(language.text("Manage memory and privacy", "管理记忆与隐私"), systemImage: "lock.shield")
                                .frame(maxWidth: .infinity, minHeight: 52).meGlassCard()
                        }
                        .buttonStyle(.plain)
                        .accessibilityIdentifier("lio.me.manage")
                    }
                    .frame(maxWidth: LioGlassMetrics.maxBarWidth)
                    .padding(.horizontal, 11).padding(.bottom, 16)
                    .frame(maxWidth: .infinity)
                }
            }
        }
        .background { LioMeCanvas() }
        .toolbar(.hidden, for: .navigationBar)
        .lioHidesTabBar()
    }

    // MARK: - What Lio knows about you

    /// One card (#3375): what the traveller filled in, then what Lio remembers.
    private var understanding: some View {
        let state = reading ? memoryState : .loading
        let stored = currentProfile
        let items = LioMeUnderstanding.card(profile: stored, memory: state, language: language)
        return Section {
            titleRow(memoryUpdate.label(profile: stored?.updatedAt, owner: memoryUpdateOwner, language: language))
            ForEach(items) { item in cardItem(item, shown: stored) }
            memoryDetails
            memoryControls
        }
        .lioRow()
    }

    @ViewBuilder private func cardItem(_ item: LioMeCardItem, shown: LioMeProfile?) -> some View {
        switch item {
        case .part(let part):
            partTitle(part)
        case .group(let kind):
            let titles = kind.titles()
            LioMeBilingual(language, titles.en, titles.zh, font: .footnote.weight(.semibold), color: LioTheme.inkSecondary)
                .accessibilityAddTraits(.isHeader)
                .accessibilityIdentifier("lio.me.understanding.group.\(kind.rawValue)")
                .listRowSeparator(.hidden, edges: .bottom)
        case .row(let row):
            rowView(row, shown: shown)
        case .answerUse(let use):
            Text(verbatim: use.note(language))
                .font(.footnote)
                .foregroundStyle(LioTheme.inkSecondary)
                .fixedSize(horizontal: false, vertical: true)
                .padding(.vertical, 4)
                .accessibilityIdentifier("lio.me.profile.not-used")
        case .loading:
            ProgressView().frame(maxWidth: .infinity, minHeight: 44)
        case .failed:
            VStack(alignment: .leading, spacing: LioTheme.Spacing.xxs) {
                Text(language.text("Couldn’t show your memories right now.", "暂时看不到你的记忆。"))
                    .font(.subheadline).foregroundStyle(LioTheme.inkSecondary)
                    .fixedSize(horizontal: false, vertical: true)
                    .accessibilityIdentifier("lio.me.understanding.failed")
                if let memory = pages.memory {
                    Button {
                        Task { await readMemories(memory) }
                    } label: {
                        Text(language.text("Try again", "重试"))
                            .font(.body.weight(.semibold)).foregroundStyle(LioTheme.vermilion)
                            .frame(minHeight: 44, alignment: .leading)
                            .contentShape(Rectangle())
                    }
                    .buttonStyle(.borderless)
                    .disabled(clearing)
                }
            }
        case .empty:
            if waitingForClear {
                Text(language.text("Deletion isn’t confirmed. Check Memory deletions under Edit.",
                                   "暂时无法确认删除结果。请点「编辑」查看记忆删除记录。"))
                    .font(.subheadline).foregroundStyle(LioTheme.inkSecondary)
                    .fixedSize(horizontal: false, vertical: true)
                    .accessibilityIdentifier("lio.me.understanding.unconfirmed")
            } else {
                Text(language.text("Nothing remembered yet. Tell Lio what you like when you chat.",
                                   "还没有记住的内容。聊天时告诉 Lio 你喜欢什么。"))
                    .font(.subheadline).foregroundStyle(LioTheme.inkSecondary)
                    .fixedSize(horizontal: false, vertical: true)
                    .padding(.vertical, 4)
                    .accessibilityIdentifier("lio.me.understanding.empty")
            }
        }
    }

    private func partTitle(_ part: LioMeCardItem.Part) -> some View {
        let layout = typeSize.isAccessibilitySize
            ? AnyLayout(VStackLayout(alignment: .leading, spacing: LioTheme.Spacing.xxs))
            : AnyLayout(HStackLayout(alignment: .center, spacing: LioTheme.Spacing.xs))
        let titles = part.titles()
        return layout {
            LioMeBilingual(language, titles.en, titles.zh, font: .headline)
                .accessibilityAddTraits(.isHeader)
                .accessibilityIdentifier("lio.me.understanding.part.\(part.rawValue)")
            if !typeSize.isAccessibilitySize { Spacer(minLength: 0) }
            if part == .remembers, memoryPage != nil {
                Button { showingMemory = true } label: {
                    Text(language.text("Edit", "编辑"))
                        .font(.body.weight(.semibold)).foregroundStyle(LioTheme.vermilion)
                        .fixedSize()
                        .frame(minWidth: 44, minHeight: 44, alignment: typeSize.isAccessibilitySize ? .leading : .trailing)
                        .contentShape(Rectangle())
                }
                .buttonStyle(.borderless)
                .disabled(editingDisabled)
                .accessibilityIdentifier("lio.me.understanding.edit")
            }
        }
        .frame(minHeight: 44)
        .listRowSeparator(.hidden, edges: .bottom)
    }

    /// The card opens its edit page from here, where there is anything to edit.
    @ViewBuilder private func titleRow(_ updated: String?) -> some View {
        if profile.editable || memoryPage != nil {
            Button { editingProfile = true } label: {
                HStack(spacing: LioTheme.Spacing.xs) {
                    titleText(updated)
                    Image(systemName: "chevron.right")
                        .font(.body.weight(.semibold))
                        .foregroundStyle(LioTheme.inkSecondary)
                        .accessibilityHidden(true)
                }
                .frame(minHeight: 44)
                .contentShape(Rectangle())
            }
            .buttonStyle(.plain)
            .disabled(editingDisabled)
            .accessibilityHint(language.text("Opens the edit page", "打开编辑页"))
            .accessibilityIdentifier("lio.me.understanding.open")
        } else {
            titleText(updated)
        }
    }

    private func titleText(_ updated: String?) -> some View {
        VStack(alignment: .leading, spacing: LioTheme.Spacing.xxs) {
            LioMeBilingual(language, "What Lio knows about you", "Lio 对你的了解",
                           font: LioTheme.display(.headline).weight(.semibold))
                .accessibilityAddTraits(.isHeader)
                .accessibilityIdentifier("lio.me.understanding.title")
            if let updated {
                Text(verbatim: updated)
                    .font(.caption).monospacedDigit()
                    .foregroundStyle(LioTheme.inkSecondary)
                    .fixedSize(horizontal: false, vertical: true)
                    .accessibilityIdentifier("lio.me.understanding.updated")
            }
        }
        .padding(.vertical, 4)
    }

    private func rowView(_ row: LioUnderstandingRow, shown: LioMeProfile?) -> some View {
        HStack(spacing: LioTheme.Spacing.xs) {
            rowButton(row)
            if LioMeUnderstanding.showsDeleteButton(row, editable: profile.editable)
                || (row.memoryID != nil && pages.memoryDeletion != nil) {
                deleteButton(row, shown: shown)
            }
        }
        .swipeActions(edge: .trailing, allowsFullSwipe: false) {
            if deletable(row), !profile.saving {
                Button(role: nil) { delete(row, shown: shown) } label: {
                    Label(language.text("Delete", "删除"), systemImage: "trash")
                }
                .tint(.red)
            }
        }
    }

    /// Swiping is not something a traveller finds: a row also carries its delete button. Both ask first.
    private func deleteButton(_ row: LioUnderstandingRow, shown: LioMeProfile?) -> some View {
        Button { delete(row, shown: shown) } label: {
            Image(systemName: "trash")
                .font(.body)
                .foregroundStyle(LioTheme.vermilion)
                .frame(minWidth: 44, minHeight: 44)
                .contentShape(Rectangle())
        }
        .buttonStyle(.borderless)
        .disabled(!deletable(row) || profile.saving)
        .opacity(!deletable(row) || profile.saving ? 0.35 : 1)
        .accessibilityLabel(language.text("Delete \(row.text)", "删除\(row.text)"))
        .accessibilityIdentifier("lio.me.understanding.delete.\(row.id)")
    }

    private func rowButton(_ row: LioUnderstandingRow) -> some View {
        Button { open(row) } label: {
            VStack(alignment: .leading, spacing: LioTheme.Spacing.xxs) {
                Text(verbatim: row.text)
                    .font(.body)
                    .foregroundStyle(LioTheme.ink)
                    .multilineTextAlignment(.leading)
                Group {
                    Text(verbatim: row.source ?? language.text("You filled this in", "你填的"))
                    if row.deactivated { Text(language.text("Deactivated", "已停用")) }
                }
                .font(.caption)
                .foregroundStyle(LioTheme.inkSecondary)
            }
            .fixedSize(horizontal: false, vertical: true)
            .frame(maxWidth: .infinity, minHeight: 44, alignment: .leading)
            .contentShape(Rectangle())
        }
        .buttonStyle(.plain)
        .disabled(editingDisabled)
        .accessibilityIdentifier("lio.me.understanding.row.\(row.id)")
    }

    private func deletable(_ row: LioUnderstandingRow) -> Bool {
        guard !clearing else { return false }
        if row.memoryID != nil { return pages.memoryDeletion != nil }
        guard row.field != nil else { return false }
        return profile.editable
    }

    private func open(_ row: LioUnderstandingRow) {
        if let id = row.memoryID {
            guard memoryPage != nil else { return }
            memoryItem = id
            showingMemory = true
        } else if profile.editable {
            // Every filled-in row opens the edit page: the ones that only took a tap and did nothing included.
            editingProfile = true
        }
    }

    private func deleteConfirmed(_ row: LioUnderstandingRow, from shown: LioMeProfile) {
        guard let field = row.field else { return }
        Task {
            let saved = await profile.change(from: shown) { LioMeUnderstanding.removing(field, from: $0) }
            guard !saved, profile.shouldReportFailure(for: shown) else { return }
            if profile.conflicted {
                notice = language.text("This detail changed elsewhere. Nothing was deleted. Review it before deleting.",
                                       "这项资料已在别处更改，本次没有删除。请核对后再确认删除。")
            } else {
                notice = profile.editFailureMessage(language)
            }
        }
    }

    private func delete(_ row: LioUnderstandingRow, shown: LioMeProfile?) {
        guard let id = row.memoryID else {
            if let shown, profile.isCurrent(shown) { removing = (row, shown) }
            return
        }
        guard let memory = pages.memory else { return }
        Task {
            guard await memory.prepareDeletion(of: id), let view = pages.memoryDeletion?() else {
                notice = language.text("Couldn’t open memory deletion. Try again.", "暂时无法删除这条记忆，请再试一次。")
                // Preparing took over the host's list; read it again so the card does not stay loading.
                if reading { await readMemories(memory) }
                return
            }
            deletingMemory = DeletionSheet(view: view)
        }
    }

    // MARK: - Pause and clear

    @ViewBuilder private var memoryControls: some View {
        let pausable = LioMemoryConsentFeature.enabledInBuild && consent != nil
        let memories = reading ? memoryState.items : []
        let clearable = pages.memoryDeletion != nil && (!memories.isEmpty || clearing)
        if pausable || clearable {
            if pausable, let consent {
                if consent.memoryChoice == .granted {
                    // Withdrawing is never harder than agreeing: one tap, no question.
                    Button {
                        if !consent.setMemory(false, isCurrent: sessionIsCurrent) { couldNotSavePause = true }
                    } label: {
                        LioMeRowLabel(language: language, symbol: "pause.circle", en: "Pause memory", zh: "暂停记忆")
                    }
                    .buttonStyle(.plain)
                    .accessibilityIdentifier("lio.me.understanding.pause")
                } else {
                    // Turning memory on is agreeing, so it happens on the page that says what that means.
                    NavigationLink {
                        LioPrivacyView(language: language, consent: consent)
                    } label: {
                        VStack(alignment: .leading, spacing: LioTheme.Spacing.xxs) {
                            LioMeRowLabel(language: language, symbol: "play.circle", en: "Turn on memory", zh: "开启记忆")
                            if consent.memoryChoice == .withdrawn {
                                Text(LioMemoryConsentCopy.settingOffDetail(language))
                                    .font(.footnote).foregroundStyle(LioTheme.inkSecondary)
                                    .fixedSize(horizontal: false, vertical: true)
                            }
                        }
                    }
                    .accessibilityIdentifier("lio.me.understanding.resume")
                }
                if consent.memoryUnsynced != nil {
                    Text(LioMemoryConsentCopy.syncing(language))
                        .font(.footnote).foregroundStyle(LioTheme.inkSecondary)
                        .fixedSize(horizontal: false, vertical: true)
                }
            }
            if clearable {
                Button { confirmingClear = true } label: {
                    HStack(spacing: 12) {
                        LioMeRowIcon("trash")
                        LioMeBilingual(language, "Delete all memories", "清空全部", color: LioTheme.vermilion)
                        if clearing { Spacer(minLength: 8); ProgressView() }
                    }
                    .frame(minHeight: 52)
                    .contentShape(Rectangle())
                }
                .buttonStyle(.plain)
                .disabled(clearing || (waitingForClear && clearReview?.action != nil))
                .accessibilityIdentifier("lio.me.understanding.clear")
            }
        }
    }

    private func removalMessage(_ row: LioUnderstandingRow) -> String {
        let deleted = language.text("“\(row.text)” will be deleted from your profile. Your memories, chats and trips stay.",
                                    "「\(row.text)」会从你的个人信息里删除。记忆、聊天和行程不受影响。")
        // Both are required by the setup steps, which come back while one is missing.
        guard row.field == .name || row.field == .birth else { return deleted }
        return deleted + language.text(" We’ll ask you again the next time you open the app.", "下次打开 App 时会再问你。")
    }

    private var clearScope: String {
        language.text(
            "Every memory saved to this account is deleted one by one, including deactivated ones. Deleting a memory also clears trip suggestions and unsaved drafts for this account. Your account, profile, chats and saved trips stay. Backups roll off after 30 days, and other services may still have their own copies. This can’t be undone.",
            "会逐条删除这个账号保存的全部记忆，包括已停用的。删除记忆也会清理此账号的行程建议和未保存草稿。账号、个人信息、聊天和已保存行程会保留。备份按 30 天滚动消除，其他服务可能仍保有各自的副本。删除后无法恢复。")
    }

    private func clearAll() {
        guard let memory = pages.memory, !clearing, !waitingForClear || clearReview?.action == nil else { return }
        let owner = pages.profile?.owner
        memoryUpdate = .unknown
        clearing = true
        clearTask = Task {
            let result = await memory.clearAll()
            clearReview = LioMeClearReview(result, owner: owner, action: memory.interruptedClearAction)
            clearing = false
            clearTask = nil
            guard !Task.isCancelled, pages.memory === memory else { return }
            switch result {
            case .cleared:
                notice = language.text("Your saved memories were deleted.", "已保存的记忆已删除。")
            case .stopped(let remaining?):
                notice = remaining == 1
                    ? language.text("Deleting stopped. 1 memory may not be deleted yet. Tap Edit to check it, then try again.", "删除中断了，还有 1 条可能未删除。可以点「编辑」查看后再试。")
                    : language.text("Deleting stopped. \(remaining) memories may not be deleted yet. Tap Edit to check them, then try again.", "删除中断了，还有 \(remaining) 条可能未删除。可以点「编辑」查看后再试。")
            case .stopped(nil), .awaitingList:
                notice = language.text("Deleting stopped. Some memories may not be deleted yet.", "删除中断了，可能还有记忆未删除。")
            }
        }
    }

    private var manageMemories: (@MainActor () -> Void)? {
        guard memoryPage != nil else { return nil }
        return { showingMemory = true }
    }

    @ViewBuilder private var memoryDetails: some View {
        if LioMeLioViewFeature.enabledInBuild, let sources = pages.lioView {
            NavigationLink {
                LioMeLioViewPage(language: language, sources: sources, memories: memoryState.items,
                                 manage: manageMemories)
            } label: {
                LioMeRowLabel(language: language, symbol: "eye", en: "How Lio sees you", zh: "Lio 眼中的你")
            }
            .accessibilityIdentifier("lio.me.lio-view")
        }
    }

    @ViewBuilder private var memorySheet: some View {
        if let memoryPage {
            memoryPage.environment(\.lioCloseMemory) { showingMemory = false }
                .environment(\.lioOpenMemoryItem, memoryItem)
        } else {
            NavigationStack {
                Text(language.text("Couldn’t show your memories right now.", "暂时看不到你的记忆。"))
                    .foregroundStyle(LioTheme.inkSecondary)
                    .frame(maxWidth: .infinity, maxHeight: .infinity)
                    .lioPageCanvas()
                    .toolbar {
                        ToolbarItem(placement: .confirmationAction) {
                            Button(language.text("Done", "完成")) { showingMemory = false }
                                .accessibilityIdentifier("lio.me.memory.done")
                        }
                    }
            }
            .tint(LioTheme.vermilion)
        }
    }
}

// MARK: - Editors

private struct LioMeNameEditor: View {
    let language: LioLanguage
    let model: LioMeProfileModel
    @State private var text = ""
    @State private var opened: LioMeProfile?
    @State private var failed = false
    @FocusState private var focused: Bool
    @Environment(\.dismiss) private var dismiss

    var body: some View {
        NavigationStack {
            Form {
                Section {
                    TextField(language.text("Your name", "你的称呼"), text: $text)
                        .focused($focused)
                        .submitLabel(.done)
                        .frame(minHeight: 44)
                        .accessibilityIdentifier("lio.me.name.field")
                } header: {
                    LioMeSectionTitle(language: language, en: "What should Lio call you?", zh: "Lio 该怎么称呼你？")
                } footer: {
                    VStack(alignment: .leading, spacing: 4) {
                        Text(language.text("1 to 30 characters.", "1–30 字。"))
                        if failed { Text(model.editFailureMessage(language)) }
                    }
                }
                .lioRow()
            }
            .lioPage()
            .navigationBarTitleDisplayMode(.inline)
            .toolbar {
                ToolbarItem(placement: .cancellationAction) {
                    Button(language.text("Cancel", "取消")) { dismiss() }.disabled(model.saving)
                }
                ToolbarItem(placement: .confirmationAction) {
                    Button(language.text("Save", "保存")) {
                        guard let opened, let name = LioMeUnderstanding.validName(text) else { return }
                        failed = false
                        Task {
                            let saved = await model.change(from: opened) { var next = $0; next.preferredName = name; return next }
                            if saved { dismiss() } else if model.shouldReportFailure(for: opened) { failed = true }
                        }
                    }
                    .disabled(model.saving || !model.editable || opened == nil || LioMeUnderstanding.validName(text) == nil)
                    .accessibilityIdentifier("lio.me.name.save")
                }
            }
        }
        .tint(LioTheme.vermilion)
        .onAppear {
            guard opened == nil else { return }
            opened = model.profile
            text = opened?.preferredName ?? ""
            focused = true
        }
        .onChange(of: model.profile) { _, _ in
            if let opened, !model.isCurrent(opened) { dismiss() }
        }
        .presentationDetents([.medium, .large])
    }
}

private struct LioMeBirthEditor: View {
    let language: LioLanguage
    let model: LioMeProfileModel
    @State private var year = 2000
    @State private var month = 1
    @State private var opened: LioMeProfile?
    @State private var failed = false
    @Environment(\.dismiss) private var dismiss

    private var years: ClosedRange<Int> {
        let now = Calendar(identifier: .gregorian).component(.year, from: .now)
        return (now - 110)...now
    }

    var body: some View {
        NavigationStack {
            Form {
                Section {
                    Picker(language.text("Year", "年"), selection: $year) {
                        ForEach(years.reversed(), id: \.self) { Text(verbatim: String($0)).tag($0) }
                    }
                    Picker(language.text("Month", "月"), selection: $month) {
                        ForEach(1...12, id: \.self) { Text(verbatim: String($0)).tag($0) }
                    }
                } header: {
                    LioMeSectionTitle(language: language, en: "Your birth month and year", zh: "你的出生年月")
                } footer: {
                    VStack(alignment: .leading, spacing: 4) {
                        Text(language.text("Only the month and year are kept. They are not shown to anyone else.",
                                           "只保存年和月，不对外展示。"))
                        if failed { Text(model.editFailureMessage(language)) }
                    }
                }
                .lioRow()
            }
            .lioPage()
            .navigationBarTitleDisplayMode(.inline)
            .toolbar {
                ToolbarItem(placement: .cancellationAction) {
                    Button(language.text("Cancel", "取消")) { dismiss() }.disabled(model.saving)
                }
                ToolbarItem(placement: .confirmationAction) {
                    Button(language.text("Save", "保存")) {
                        guard let opened else { return }
                        let value = String(format: "%04d-%02d", year, month)
                        failed = false
                        Task {
                            let saved = await model.change(from: opened) { var next = $0; next.birthYearMonth = value; return next }
                            if saved { dismiss() } else if model.shouldReportFailure(for: opened) { failed = true }
                        }
                    }
                    .disabled(model.saving || !model.editable || opened == nil)
                }
            }
        }
        .tint(LioTheme.vermilion)
        .onAppear {
            guard opened == nil else { return }
            opened = model.profile
            if let value = opened?.birthYearMonth.flatMap(LioMeUnderstanding.birthComponents) {
                (year, month) = value
            }
        }
        .onChange(of: model.profile) { _, _ in
            if let opened, !model.isCurrent(opened) { dismiss() }
        }
        .presentationDetents([.medium, .large])
    }
}

// MARK: - Settings

private enum LioMeLinks {
    static let privacyPolicy = URL(string: "https://go2china.space/privacy")!
    static let website = URL(string: "https://go2china.space")!
}

/// There is no in-app export yet, so this is text and not a button: the way to ask, in the words of the privacy
/// policy (section 8).
private struct LioMeExportNote: View {
    let language: LioLanguage

    var body: some View {
        VStack(alignment: .leading, spacing: LioTheme.Spacing.xxs) {
            LioMeBilingual(language, "Export my data", "导出我的数据")
            Text(verbatim: language.text(
                "Other requests (including deleting an early access application or emails with us): email hello@go2china.space. We first check that you are using the same email address or account you used when you gave us the information, reply within 15 business days, and complete the request within 30 days at the latest.",
                "其他请求（包括删除抢先体验申请、邮件往来）：发邮件到 hello@go2china.space。我们会先核对你就是当时提交信息时使用的邮箱或账号，在 15 个工作日内答复，最迟 30 天内处理完。"))
                .font(.subheadline)
                .foregroundStyle(LioTheme.inkSecondary)
                .fixedSize(horizontal: false, vertical: true)
                .textSelection(.enabled)
        }
        .padding(.vertical, 4)
        .accessibilityIdentifier("lio.me.export")
    }
}

struct LioMeAccountLink: View {
    let language: LioLanguage
    let pages: LioMePages
    @Environment(LioMeProfileModel.self) private var profile

    var body: some View {
        NavigationLink {
            LioMeAccountPage(language: language, pages: pages, model: profile)
        } label: {
            LioMeRowLabel(language: language, symbol: "person.crop.circle", en: "Account", zh: "账号")
        }
        .accessibilityIdentifier("lio.me.account")
    }
}

struct LioMeSettingsPage: View {
    let language: LioLanguage
    let pages: LioMePages
    let isDemo: Bool
    let archive: LioChatArchive?
    @State private var copiedProblemNotes = false
    @Environment(\.lioLocationConsent) private var locationConsent
    @Environment(\.lioChatReviewConsent) private var chatReviewConsent
    @Environment(\.lioConsent) private var consent
    @Environment(\.lioToolServices) private var toolServices
    @Environment(\.openURL) private var openURL

    var body: some View {
        List {
            if isDemo { Text(language.text("Sample replies only", "仅提供演示回答")).lioRow() }
            Section {
                LioMeAccountLink(language: language, pages: pages)
            }
            .lioRow()
            Section {
                pages.general
            } header: {
                LioMeSectionTitle(language: language, en: "General", zh: "通用")
            }
            .lioRow()
            LioChatArchiveLink(archive: archive, language: language)
            Section {
                if LioReminderFeature.enabledInBuild {
                    NavigationLink {
                        LioRemindersView(language: language, profile: {
                            toolServices.get(LioTravelProfileSource.self)?.read(LioTripDay(date: .now)) ?? LioTravelProfile()
                        })
                    } label: {
                        LioMeRowLabel(language: language, symbol: "bell.badge", en: "Reminders", zh: "提醒")
                    }
                    .accessibilityIdentifier("lio.me.reminders")
                }
                Button {
                    if let url = URL(string: UIApplication.openNotificationSettingsURLString) { openURL(url) }
                } label: {
                    LioMeRowLabel(language: language, symbol: "bell", en: "Notifications", zh: "通知")
                }
                .buttonStyle(.plain)
                .accessibilityIdentifier("lio.me.notifications")
            } header: {
                LioMeSectionTitle(language: language, en: "Notifications", zh: "通知")
            }
            .lioRow()
            Section {
                if let consent {
                    NavigationLink {
                        LioPrivacyView(language: language, consent: consent)
                    } label: {
                        LioMeRowLabel(language: language, symbol: "lock.shield",
                                      en: LioMemoryConsentFeature.enabledInBuild ? "AI and memory" : "AI processing",
                                      zh: LioMemoryConsentFeature.enabledInBuild ? "AI 处理与记忆开关" : "AI 处理")
                    }
                    .accessibilityIdentifier("lio.me.privacy")
                } else if let chatReviewConsent {
                    NavigationLink {
                        LioChatReviewPrivacyView(language: language, consent: chatReviewConsent)
                    } label: {
                        LioMeRowLabel(language: language, symbol: "lock.shield", en: "Privacy", zh: "隐私")
                    }
                    .accessibilityIdentifier("lio.me.privacy")
                }
                if let locationConsent {
                    NavigationLink {
                        LioLocationSettingsView(language: language, consent: locationConsent)
                    } label: {
                        VStack(alignment: .leading, spacing: LioTheme.Spacing.xxs) {
                            LioMeRowLabel(language: language, symbol: "location", en: "Location", zh: "位置")
                            if locationConsent.withdrawalIssue != nil {
                                Text(language.text("Review location settings", "请检查位置设置"))
                                    .font(.footnote).foregroundStyle(LioTheme.vermilion)
                                    .fixedSize(horizontal: false, vertical: true)
                            }
                        }
                    }
                    .accessibilityIdentifier("lio.me.location")
                }
            } header: {
                LioMeSectionTitle(language: language, en: "Privacy and data", zh: "隐私与数据")
            }
            .lioRow()
            Section {
                VStack(alignment: .leading, spacing: 4) {
                    LioMeBilingual(language, "Report a problem", "反馈问题")
                    Text(language.text("Share a screenshot, the copied issue record and the time in the internal testing group.",
                                       "在内部测试群发截图、问题记录和发生时间。"))
                        .font(.subheadline).foregroundStyle(LioTheme.inkSecondary)
                        .fixedSize(horizontal: false, vertical: true)
                    if !LioDiagnosticLog.shared.entries.isEmpty {
                        Button {
                            UIPasteboard.general.string = LioDiagnosticLog.shared.text(language)
                            copiedProblemNotes = true
                        } label: {
                            Text(copiedProblemNotes ? language.text("Copied", "已复制")
                                                    : language.text("Copy issue record", "复制问题记录"))
                                .foregroundStyle(LioTheme.ink)
                                .frame(minHeight: 44, alignment: .leading)
                                .contentShape(Rectangle())
                        }
                        .buttonStyle(.plain)
                        .accessibilityIdentifier("lio.me.copy-problem-notes")
                    }
                }
                .padding(.vertical, 4)
            } header: {
                LioMeSectionTitle(language: language, en: "Help and feedback", zh: "帮助与反馈")
            }
            .lioRow()
            Section {
                pages.about
                Link(destination: LioMeLinks.privacyPolicy) {
                    LioMeRowLabel(language: language, symbol: "doc.text", en: "Privacy policy", zh: "隐私政策")
                }
                .accessibilityIdentifier("lio.me.privacy-policy")
                NavigationLink {
                    LioSubscriptionView(language: language)
                } label: {
                    LioMeRowLabel(language: language, symbol: "sparkles", en: "Go2China plans", zh: "Go2China 会员")
                }
                .accessibilityIdentifier("lio.me.subscription")
                HStack(spacing: 12) {
                    LioMeRowIcon("info")
                    LioMeBilingual(language, "Version", "版本")
                    Spacer(minLength: 8)
                    Text(verbatim: Self.version)
                        .foregroundStyle(LioTheme.inkSecondary).monospacedDigit()
                }
                .frame(minHeight: 52)
                .accessibilityElement(children: .combine)
                .accessibilityIdentifier("lio.me.version")
                LioIcpFilingRow(language: language)
            } header: {
                LioMeSectionTitle(language: language, en: "About", zh: "关于")
            }
            .lioRow()
        }
        .lioPage()
        .navigationTitle(language.text("Settings", "设置"))
        .navigationBarTitleDisplayMode(.inline)
    }

    static var version: String {
        let info = Bundle.main.infoDictionary ?? [:]
        let version = info["CFBundleShortVersionString"] as? String ?? "—"
        guard let build = info["CFBundleVersion"] as? String else { return version }
        return "\(version) (\(build))"
    }
}

// MARK: - Account

struct LioMeAccountPage: View {
    let language: LioLanguage
    let pages: LioMePages
    @Environment(\.lioMeSession) private var session
    @Environment(\.lioMePages) private var currentPages
    let model: LioMeProfileModel
    @State private var renaming = false
    @State private var editingBirth = false
    @State private var confirmingSignOut = false

    var body: some View {
        List {
            if model.editable {
                Section {
                    field(en: "Name", zh: "称呼", id: "name",
                          value: model.profile?.preferredName ?? language.text("Not set", "未设置")) { renaming = true }
                    field(en: "Birth month and year", zh: "出生年月", id: "birth",
                          value: model.profile?.birthYearMonth.flatMap { LioMeUnderstanding.birthText($0, language) }
                            ?? language.text("Not set", "未设置")) { editingBirth = true }
                } header: {
                    LioMeSectionTitle(language: language, en: "Personal information", zh: "个人信息")
                }
                .lioRow()
            }
            Section {
                LioMeExportNote(language: language)
            } header: {
                LioMeSectionTitle(language: language, en: "Your data", zh: "你的数据")
            }
            .lioRow()
            if pages.signOut != nil {
                Section {
                    Button { confirmingSignOut = true } label: {
                        LioMeRowLabel(language: language, symbol: "rectangle.portrait.and.arrow.right",
                                      en: "Sign out", zh: "退出登录")
                    }
                    .buttonStyle(.plain)
                    .accessibilityIdentifier("lio.me.sign-out")
                } footer: {
                    Text(language.text("Signing out keeps your account. You can sign in again later.",
                                       "退出登录不会删除账号，之后可以再次登录。"))
                }
                .lioRow()
            }
            // App Review 5.1.1(v): deleting the account starts here, at the bottom of the page.
            if let deletion = pages.deletion {
                Section {
                    NavigationLink {
                        deletion
                    } label: {
                        HStack(spacing: 12) {
                            LioMeRowIcon("person.crop.circle.badge.xmark")
                            LioMeBilingual(language, "Delete account", "注销账号", color: LioTheme.vermilion)
                        }
                        .frame(minHeight: 52, alignment: .leading)
                    }
                    .accessibilityIdentifier("lio.me.delete-account")
                } header: {
                    LioMeSectionTitle(language: language, en: "Danger zone", zh: "危险区")
                } footer: {
                    Text(language.text(
                        "Deletion starts after you confirm on the next page. Cleanup takes a while, and that page shows its progress. It covers this account’s chats, trips, memories and feedback. Backups keep deleted data for up to 30 days, and other services manage their own copies.",
                        "在下一页确认后才会开始注销。清理需要一些时间，进度会显示在那一页。注销范围包括这个账号的聊天、行程、记忆和反馈。备份里的数据最长保留 30 天，其他服务的副本由各自管理。"))
                        .accessibilityIdentifier("lio.me.delete-account.note")
                }
                .lioRow()
            }
        }
        .lioPage()
        .task(id: LioMeReadKey(owner: (currentPages ?? pages).profile?.owner, session: session, active: true)) {
            if LioMeUnderstandingFeature.enabledInBuild {
                await model.load((currentPages ?? pages).profile, session: session)
            }
        }
        .navigationTitle(language.text("Account", "账号"))
        .navigationBarTitleDisplayMode(.inline)
        .sheet(isPresented: $renaming) { LioMeNameEditor(language: language, model: model) }
        .sheet(isPresented: $editingBirth) { LioMeBirthEditor(language: language, model: model) }
        .alert(language.text("Sign out?", "退出登录？"), isPresented: $confirmingSignOut) {
            Button(language.text("Sign out", "退出登录"), role: .destructive) { pages.signOut?() }
            Button(language.text("Cancel", "取消"), role: .cancel) {}
        }
    }

    private func field(en: String, zh: String, id: String, value: String, action: @escaping () -> Void) -> some View {
        Button(action: action) {
            VStack(alignment: .leading, spacing: LioTheme.Spacing.xxs) {
                LioMeBilingual(language, en, zh)
                Text(verbatim: value)
                    .font(.subheadline).foregroundStyle(LioTheme.inkSecondary)
                    .fixedSize(horizontal: false, vertical: true)
            }
            .frame(maxWidth: .infinity, minHeight: 52, alignment: .leading)
            .contentShape(Rectangle())
        }
        .buttonStyle(.plain)
        .accessibilityElement(children: .ignore)
        .accessibilityAddTraits(.isButton)
        .accessibilityLabel(language.text(en, zh))
        .accessibilityValue(value)
        .accessibilityIdentifier("lio.me.account.\(id)")
    }
}

// MARK: - Invite

// MARK: - Debug preview

/// Debug only (`--lio-me-understanding-preview`): the page with made-up content, for screenshots. Nothing is read,
/// written or sent.
enum LioMePreview {
    static var enabled: Bool {
        #if DEBUG
        return ProcessInfo.processInfo.arguments.contains("--lio-me-understanding-preview")
        #else
        return false
        #endif
    }

    #if DEBUG
    @MainActor final class Memory: LioUnderstandingMemoryControlling {
        let state: LioUnderstandingMemoryState

        init(_ language: LioLanguage) {
            let day = Date(timeIntervalSince1970: 1_797_316_320)
            state = .loaded([
                .init(id: "preview-1", text: language.text("I avoid spicy food", "我不吃辣"),
                      category: language.text("Food preferences", "饮食"), recordedAt: day, deactivated: false,
                      source: language.text("Saved on Dec 15, 2026 · Source: you asked Lio to remember it", "记于2026年12月15日 · 来源：你让 Lio 记住的")),
                .init(id: "preview-2", text: language.text("I prefer slow-paced trips", "我喜欢慢节奏的旅行"),
                      category: language.text("Travel pace", "节奏"), recordedAt: day.addingTimeInterval(-86_400), deactivated: false,
                      source: language.text("Saved on Dec 14, 2026 · Source: this trip’s chat", "记于2026年12月14日 · 来源：这次行程的对话")),
                .init(id: "preview-3", text: language.text("I like museums", "我喜欢博物馆"),
                      category: language.text("Interests", "兴趣"), recordedAt: day.addingTimeInterval(-172_800), deactivated: true,
                      source: language.text("Saved on Dec 13, 2026 · Source: you asked Lio to remember it", "记于2026年12月13日 · 来源：你让 Lio 记住的")),
            ], complete: true)
        }

        func appear() async {}
        func disappear() {}
        func prepareDeletion(of id: String) async -> Bool { true }
        func clearAll() async -> LioUnderstandingClearResult { .stopped(remaining: 3) }
    }

    @MainActor static func pages(language: LioLanguage, general: AnyView) -> LioMePages {
        let profile = LioMeProfile(preferredName: "Emma", birthYearMonth: "1994-03", helpWith: ["plan_trip", "food"],
                                   needs: ["vegetarian", "with_seniors"], updatedAt: Date(timeIntervalSince1970: 1_797_300_000))
        return LioMePages(
            deletion: AnyView(Text(verbatim: "Preview")), signOut: {},
            profile: LioMeProfileSource(load: { profile }, save: { $0 }), memory: Memory(language),
            memoryDeletion: { AnyView(Text(verbatim: "Preview")) },
            general: { general },
            about: {
                Label(language.text("Terms and demo information", "协议与内部演示说明"), systemImage: "info.circle")
                    .frame(minHeight: 44)
            })
    }
    #endif
}
#endif
