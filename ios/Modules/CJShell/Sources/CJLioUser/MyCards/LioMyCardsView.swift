#if os(iOS)
import SwiftUI

/// Lightweight entry row on Me Home (`What Lio knows about you` → `Chinese Cards` → `Invitation`).
/// Displays only the title, short purpose subtitle, and card count; never exposes card contents on the home screen.
struct LioMyCardsEntryTile: View {
    let language: LioLanguage
    let badgeText: String?
    var enabled: Bool = LioMyCardsFeature.enabledInBuild
    @Environment(\.lioMyCardsEnabled) private var enabledOverride

    private var isEnabled: Bool {
        enabledOverride ?? enabled
    }

    var body: some View {
        if isEnabled {
            let title = LioMyCardsCopy.title(language)
            let subtitle = LioMyCardsCopy.subtitle(language)
            HStack(spacing: LioTheme.Spacing.sm) {
                LioMeRowIcon("person.text.rectangle")
                VStack(alignment: .leading, spacing: 2) {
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
                if let badgeText {
                    Text(verbatim: badgeText)
                        .font(.subheadline.weight(.medium))
                        .monospacedDigit()
                        .foregroundStyle(LioGlassPalette.muted)
                        .accessibilityIdentifier("lio.me.my-cards.count")
                }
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
            .accessibilityValue(badgeText ?? "")
            .accessibilityAddTraits(.isButton)
            .accessibilityIdentifier("lio.me.my-cards")
        }
    }
}

/// On-device personal card wallet: saved hotel driver card (read-only, no room number), confirmed allergy cards,
/// and custom bilingual phrases. Reuses `LioShowCardSheet` for full-screen display and screen-awake handling.
struct LioMyCardsView: View {
    let language: LioLanguage
    @Bindable var model: LioMyCardsModel
    let sources: LioMyCardsSources?
    @Environment(\.lioMeSession) private var session
    @Environment(\.scenePhase) private var scenePhase
    @Environment(\.lioTravelWalletSnapshot) private var travelWalletSnapshot
    @Environment(\.lioTravelWalletSubscriptionActive) private var travelWalletSubscriptionActive

    @State private var shownCard: PresentedCard?
    @State private var editor: EditorSheet?
    @State private var pendingDelete: PendingDelete?
    @State private var clearAllScope: CardScope?

    private struct CardScope: Equatable {
        let ownerKey: String?
        let directory: URL?
    }

    private struct ReloadKey: Equatable {
        let scope: CardScope
        let city: String?
        let sessionRevision: UUID?
        let active: Bool
    }

    private struct PresentedCard: Identifiable {
        let id = UUID()
        let title: String
        let content: LioShowCardContent
        let identifierPrefix: String
        let speech: (zh: String, en: String)?
    }

    private enum EditorAction {
        case newPhrase
        case editPhrase(LioMyPhraseCard)
        case newAllergy
        case editAllergy(LioMyAllergyCard)

        var id: String {
            switch self {
            case .newPhrase: "phrase.new"
            case .editPhrase(let card): "phrase.\(card.id.uuidString)"
            case .newAllergy: "allergy.new"
            case .editAllergy(let card): "allergy.\(card.id.uuidString)"
            }
        }
    }

    private struct EditorSheet: Identifiable {
        let id = UUID()
        let action: EditorAction
        let openedScope: CardScope
    }

    private enum DeleteTarget {
        case phrase(LioMyPhraseCard)
        case allergy(LioMyAllergyCard)
    }

    private struct PendingDelete: Identifiable {
        let id = UUID()
        let target: DeleteTarget
        let openedScope: CardScope
    }

    private var activeSessionAvailable: Bool {
        session?.available != false && scenePhase == .active
    }

    private var currentScope: CardScope {
        CardScope(
            ownerKey: sources?.ownerKey,
            directory: sources?.store?.directory.standardizedFileURL
        )
    }

    private var reloadKey: ReloadKey {
        ReloadKey(
            scope: currentScope,
            city: sources?.currentCity,
            sessionRevision: session?.revision,
            active: activeSessionAvailable
        )
    }

    var body: some View {
        ScrollView {
            VStack(alignment: .leading, spacing: LioTheme.Spacing.md) {
                header
                localOnlyNotice
                if model.readFailed {
                    statusBanner(
                        symbol: "exclamationmark.triangle",
                        text: language.text(
                            "Your saved cards couldn't be opened right now. Changes won't overwrite them.",
                            "暂时无法打开已保存的卡片。本次改动不会覆盖之前的内容。"
                        ),
                        tint: LioTheme.vermilion,
                        identifier: "lio.my-cards.read-failed"
                    )
                } else if !model.hasStore {
                    statusBanner(
                        symbol: "lock.slash",
                        text: language.text(
                            "Account card storage isn't connected right now. Cards can't be saved here yet.",
                            "当前账号的卡片存储尚未连接，暂时无法在此保存。"
                        ),
                        tint: LioTheme.inkSecondary,
                        identifier: "lio.my-cards.unavailable"
                    )
                }
                if model.saveFailed {
                    statusBanner(
                        symbol: "exclamationmark.circle",
                        text: language.text(
                            "Couldn't save that change on this device. Please try again.",
                            "没能保存到这台手机，请再试一次。"
                        ),
                        tint: LioTheme.vermilion,
                        identifier: "lio.my-cards.save-failed"
                    )
                }
                travelWalletSection
                hotelSection
                allergySection
                phrasesSection
                if model.hasStore && !model.readFailed && !model.archive.isEmpty {
                    clearAllButton
                }
            }
            .frame(maxWidth: LioGlassMetrics.maxBarWidth)
            .padding(.horizontal, LioTheme.Spacing.sm)
            .padding(.bottom, LioTheme.Spacing.xl)
            .frame(maxWidth: .infinity)
        }
        .lioPageCanvas()
        .foregroundStyle(LioTheme.ink)
        .toolbar(.hidden, for: .navigationBar)
        .lioHidesTabBar()
        .onChange(of: reloadKey) { old, next in
            if old.scope != next.scope || old.sessionRevision != next.sessionRevision || !next.active {
                dismissTransientUI()
            }
            if old.scope != next.scope || !next.active {
                model.clearMemoryState()
            }
        }
        .task(id: reloadKey) {
            guard activeSessionAvailable else {
                dismissTransientUI()
                model.clearMemoryState()
                return
            }
            model.bind(sources: sources)
            model.reload()
        }
        .onChange(of: session) { _, next in
            if next?.available == false {
                dismissTransientUI()
                model.clearMemoryState()
            }
        }
        .onChange(of: scenePhase) { _, next in
            if next != .active {
                dismissTransientUI()
                model.clearMemoryState()
            }
        }
        .fullScreenCover(item: $shownCard) { card in
            LioShowCardSheet(language: language, content: card.content, title: card.title,
                             identifierPrefix: card.identifierPrefix) {
                if let speech = card.speech {
                    LioShowCardSpeech(language: language, chinese: speech.zh, english: speech.en,
                                      identifierPrefix: card.identifierPrefix)
                }
            }
        }
        .sheet(item: $editor) { target in
            switch target.action {
            case .newPhrase:
                LioMyPhraseCardEditor(language: language, existing: nil) { card in
                    commitIfCurrent(openedScope: target.openedScope) { model.savePhrase(card) }
                } onDelete: { _ in false }
            case .editPhrase(let existing):
                LioMyPhraseCardEditor(language: language, existing: existing) { card in
                    commitIfCurrent(openedScope: target.openedScope) { model.savePhrase(card) }
                } onDelete: { id in
                    commitIfCurrent(openedScope: target.openedScope) { model.deletePhrase(id: id) }
                }
            case .newAllergy:
                LioMyAllergyCardEditor(language: language, existing: nil) { card in
                    commitIfCurrent(openedScope: target.openedScope) { model.saveAllergy(card) }
                } onDelete: { _ in false }
            case .editAllergy(let existing):
                LioMyAllergyCardEditor(language: language, existing: existing) { card in
                    commitIfCurrent(openedScope: target.openedScope) { model.saveAllergy(card) }
                } onDelete: { id in
                    commitIfCurrent(openedScope: target.openedScope) { model.deleteAllergy(id: id) }
                }
            }
        }
        .alert(language.text("Delete this card?", "删除这张卡片？"),
               isPresented: Binding(get: { pendingDelete != nil }, set: { if !$0 { pendingDelete = nil } }),
               presenting: pendingDelete) { pending in
            Button(language.text("Delete", "删除"), role: .destructive) {
                _ = commitIfCurrent(openedScope: pending.openedScope) {
                    switch pending.target {
                    case .phrase(let card): model.deletePhrase(id: card.id)
                    case .allergy(let card): model.deleteAllergy(id: card.id)
                    }
                }
            }
            Button(language.text("Cancel", "取消"), role: .cancel) {}
        } message: { _ in
            Text(language.text("This removes the card from this device.", "这会把该卡片从这台手机上移除。"))
        }
        .alert(language.text("Clear all saved cards?", "清空全部已保存的卡片？"),
               isPresented: Binding(get: { clearAllScope != nil }, set: { if !$0 { clearAllScope = nil } }),
               presenting: clearAllScope) { scope in
            Button(language.text("Clear all", "全部清空"), role: .destructive) {
                _ = commitIfCurrent(openedScope: scope) { model.clearAll() }
            }
            Button(language.text("Cancel", "取消"), role: .cancel) {}
        } message: { _ in
            Text(language.text("Your saved phrase and allergy cards are removed from this device. Your saved hotel stays.",
                               "已保存的短句卡和过敏卡会从这台手机上删除，已保存酒店不受影响。"))
        }
    }

    private func canCommit(openedScope: CardScope) -> Bool {
        guard activeSessionAvailable,
              let openedDirectory = openedScope.directory,
              currentScope == openedScope,
              model.ownerKey == openedScope.ownerKey,
              model.store?.directory.standardizedFileURL == openedDirectory,
              !model.readFailed else {
            return false
        }
        return true
    }

    private func commitIfCurrent(openedScope: CardScope, action: () -> Bool) -> Bool {
        guard canCommit(openedScope: openedScope) else {
            dismissTransientUI()
            return false
        }
        return action()
    }

    private func openEditor(_ action: EditorAction) {
        let scope = currentScope
        guard canCommit(openedScope: scope) else { return }
        editor = EditorSheet(action: action, openedScope: scope)
    }

    private func requestDelete(_ target: DeleteTarget) {
        let scope = currentScope
        guard canCommit(openedScope: scope) else { return }
        pendingDelete = PendingDelete(target: target, openedScope: scope)
    }

    private func dismissTransientUI() {
        shownCard = nil
        editor = nil
        pendingDelete = nil
        clearAllScope = nil
    }

    private var header: some View {
        HStack(spacing: LioTheme.Spacing.xs) {
            LioMeBackButton(language: language)
            VStack(alignment: .leading, spacing: 1) {
                Text(verbatim: LioMyCardsCopy.title(language))
                    .font(.title2.weight(.heavy))
                    .foregroundStyle(LioGlassPalette.selected)
                    .accessibilityAddTraits(.isHeader)
            }
            Spacer(minLength: LioTheme.Spacing.xs)
            if model.hasStore && !model.readFailed {
                Menu {
                    Button {
                        openEditor(.newPhrase)
                    } label: {
                        Label(language.text("New phrase card", "新建短句卡"), systemImage: "text.bubble")
                    }
                    .accessibilityIdentifier("lio.my-cards.add.phrase")
                    Button {
                        openEditor(.newAllergy)
                    } label: {
                        Label(language.text("New allergy or food card", "新建过敏/忌口卡"), systemImage: "allergens")
                    }
                    .accessibilityIdentifier("lio.my-cards.add.allergy")
                } label: {
                    Image(systemName: "plus")
                        .font(.title3.bold())
                        .dynamicTypeSize(...DynamicTypeSize.xxxLarge)
                        .frame(width: 44, height: 44)
                        .lioFloatingSurface(Circle(), interactive: true, style: .clear)
                }
                .foregroundStyle(LioGlassPalette.selected)
                .accessibilityLabel(language.text("Add card", "添加卡片"))
                .accessibilityIdentifier("lio.my-cards.add")
            }
        }
        .padding(.top, LioTheme.Spacing.xs)
    }

    private var localOnlyNotice: some View {
        HStack(alignment: .top, spacing: LioTheme.Spacing.xs) {
            Image(systemName: "lock.iphone")
                .font(.footnote.weight(.semibold))
                .foregroundStyle(LioTheme.jade)
                .accessibilityHidden(true)
            Text(language.text("Stored on this device only. Never uploaded to the cloud.",
                               "仅存本机，不上传云端。"))
                .font(.footnote)
                .foregroundStyle(LioTheme.inkSecondary)
                .fixedSize(horizontal: false, vertical: true)
        }
        .padding(.horizontal, LioTheme.Spacing.sm)
        .padding(.vertical, LioTheme.Spacing.xs)
        .frame(maxWidth: .infinity, alignment: .leading)
        .meGlassCard()
        .accessibilityIdentifier("lio.my-cards.local-only")
    }

    private func statusBanner(symbol: String, text: String, tint: Color, identifier: String) -> some View {
        HStack(alignment: .top, spacing: LioTheme.Spacing.xs) {
            Image(systemName: symbol)
                .font(.footnote.weight(.semibold))
                .foregroundStyle(tint)
                .accessibilityHidden(true)
            Text(text)
                .font(.footnote)
                .foregroundStyle(LioTheme.ink)
                .fixedSize(horizontal: false, vertical: true)
        }
        .padding(LioTheme.Spacing.sm)
        .frame(maxWidth: .infinity, alignment: .leading)
        .meGlassCard()
        .accessibilityIdentifier(identifier)
    }

    // MARK: - Travel Wallet & Orders (subscription-independent)

    private var travelWalletSection: some View {
        NavigationLink {
            LioTravelWalletView(
                language: language,
                snapshot: travelWalletSnapshot,
                subscriptionActive: travelWalletSubscriptionActive
            )
        } label: {
            LioTravelWalletEntryTile(
                language: language,
                itemCount: travelWalletSnapshot.totalItemCount
            )
        }
        .buttonStyle(.plain)
    }

    // MARK: - Hotel card (read-only)

    private var hotelSection: some View {
        sectionContainer(title: language.text("Hotel", "酒店"), symbol: "bed.double") {
            if let hotel = model.visibleHotel {
                VStack(alignment: .leading, spacing: LioTheme.Spacing.xs) {
                    Text(verbatim: hotel.nameZH)
                        .font(.headline)
                        .foregroundStyle(LioTheme.ink)
                    if let nameEN = hotel.nameEN {
                        Text(verbatim: nameEN)
                            .font(.subheadline)
                            .foregroundStyle(LioTheme.inkSecondary)
                    }
                    if let addressZH = hotel.addressZH {
                        Text(verbatim: addressZH)
                            .font(.footnote)
                            .foregroundStyle(LioTheme.inkSecondary)
                    }
                    Text(language.text("Driver card shows hotel name and address only. Room numbers stay private.",
                                       "司机卡仅显示酒店名称和地址，绝不包含房间号等私密信息。"))
                        .font(.caption)
                        .foregroundStyle(LioTheme.inkSecondary)
                        .fixedSize(horizontal: false, vertical: true)
                    Button {
                        shownCard = PresentedCard(
                            title: language.text("Show driver", "给司机看"),
                            content: hotel.driverShowCardContent,
                            identifierPrefix: "lio.my-cards.hotel.sheet",
                            speech: nil
                        )
                    } label: {
                        Label(language.text("Show driver", "给司机看"), systemImage: "car.fill")
                            .frame(maxWidth: .infinity, minHeight: 44)
                    }
                    .buttonStyle(LioPrimaryButtonStyle())
                    .accessibilityIdentifier("lio.my-cards.hotel.show")
                }
                .padding(LioTheme.Spacing.md)
                .frame(maxWidth: .infinity, alignment: .leading)
                .meGlassCard()
            } else if model.hotel != nil && model.cityMismatch {
                Text(language.text("Your saved hotel appears to be in another city, so it isn't shown by default here.",
                                   "已保存的酒店似乎不在当前城市，未在此默认展示。"))
                    .font(.subheadline)
                    .foregroundStyle(LioTheme.inkSecondary)
                    .fixedSize(horizontal: false, vertical: true)
                    .padding(LioTheme.Spacing.md)
                    .frame(maxWidth: .infinity, alignment: .leading)
                    .meGlassCard()
                    .accessibilityIdentifier("lio.my-cards.hotel.city-mismatch")
            } else {
                Text(language.text("No saved hotel yet. Set your stay in Back to Hotel to show drivers from here.",
                                   "还没有已保存的酒店。在「回酒店」设置后，可在此一键给司机看。"))
                    .font(.subheadline)
                    .foregroundStyle(LioTheme.inkSecondary)
                    .fixedSize(horizontal: false, vertical: true)
                    .padding(LioTheme.Spacing.md)
                    .frame(maxWidth: .infinity, alignment: .leading)
                    .meGlassCard()
                    .accessibilityIdentifier("lio.my-cards.hotel.empty")
            }
        }
    }

    // MARK: - Allergy & food limits (confirmed only)

    private var allergySection: some View {
        sectionContainer(title: language.text("Allergies & food limits", "过敏与忌口"), symbol: "fork.knife") {
            if model.archive.allergies.isEmpty {
                VStack(alignment: .leading, spacing: LioTheme.Spacing.xs) {
                    Text(language.text("Only items you confirm yourself are saved here.",
                                       "只有你本人确认过的过敏或忌口会保存在这里。"))
                        .font(.subheadline)
                        .foregroundStyle(LioTheme.inkSecondary)
                        .fixedSize(horizontal: false, vertical: true)
                    if model.hasStore && !model.readFailed {
                        Button {
                            openEditor(.newAllergy)
                        } label: {
                            Label(language.text("Add allergy or food card", "添加过敏/忌口卡"), systemImage: "plus.circle")
                                .font(.subheadline.weight(.semibold))
                                .foregroundStyle(LioTheme.vermilion)
                                .frame(minHeight: 44)
                        }
                        .buttonStyle(.plain)
                        .accessibilityIdentifier("lio.my-cards.allergy.empty-add")
                    }
                }
                .padding(LioTheme.Spacing.md)
                .frame(maxWidth: .infinity, alignment: .leading)
                .meGlassCard()
            } else {
                VStack(spacing: LioTheme.Spacing.xs) {
                    ForEach(model.archive.allergies) { card in
                        allergyRow(card)
                    }
                }
            }
        }
    }

    private func allergyRow(_ card: LioMyAllergyCard) -> some View {
        VStack(alignment: .leading, spacing: LioTheme.Spacing.xs) {
            HStack(alignment: .top, spacing: LioTheme.Spacing.xs) {
                VStack(alignment: .leading, spacing: 3) {
                    Text(verbatim: card.displayTitle(language))
                        .font(.headline)
                        .foregroundStyle(LioTheme.ink)
                    Text(verbatim: card.summary(language))
                        .font(.subheadline)
                        .foregroundStyle(LioTheme.inkSecondary)
                        .fixedSize(horizontal: false, vertical: true)
                }
                Spacer(minLength: LioTheme.Spacing.xs)
                cardActions(
                    editID: "lio.my-cards.allergy.edit.\(card.id.uuidString)",
                    deleteID: "lio.my-cards.allergy.delete.\(card.id.uuidString)",
                    onEdit: { openEditor(.editAllergy(card)) },
                    onDelete: { requestDelete(.allergy(card)) }
                )
            }
            if let content = card.showCardContent, let speech = card.speechText {
                Button {
                    shownCard = PresentedCard(
                        title: card.displayTitle(language),
                        content: content,
                        identifierPrefix: "lio.my-cards.allergy.sheet",
                        speech: speech
                    )
                } label: {
                    Label(language.text("Show full screen", "全屏出示"), systemImage: "arrow.up.left.and.arrow.down.right")
                        .font(.subheadline.weight(.semibold))
                        .frame(maxWidth: .infinity, minHeight: 44)
                }
                .buttonStyle(.bordered)
                .tint(LioTheme.vermilion)
                .accessibilityIdentifier("lio.my-cards.allergy.show.\(card.id.uuidString)")
            }
        }
        .padding(LioTheme.Spacing.md)
        .frame(maxWidth: .infinity, alignment: .leading)
        .meGlassCard()
    }

    // MARK: - Custom bilingual phrase cards

    private var phrasesSection: some View {
        sectionContainer(title: language.text("Saved phrases", "常用短句"), symbol: "text.bubble") {
            if model.archive.phrases.isEmpty {
                VStack(alignment: .leading, spacing: LioTheme.Spacing.xs) {
                    Text(language.text("Save phrases you show often so you can open them offline in large Chinese.",
                                       "保存你常出示的双语短句，离线也能大字展示。"))
                        .font(.subheadline)
                        .foregroundStyle(LioTheme.inkSecondary)
                        .fixedSize(horizontal: false, vertical: true)
                    if model.hasStore && !model.readFailed {
                        Button {
                            openEditor(.newPhrase)
                        } label: {
                            Text(language.text("Add your first phrase", "添加第一条短句卡"))
                                .frame(maxWidth: .infinity, minHeight: 44)
                        }
                        .buttonStyle(LioPrimaryButtonStyle())
                        .accessibilityIdentifier("lio.my-cards.phrase.empty-add")
                    }
                }
                .padding(LioTheme.Spacing.md)
                .frame(maxWidth: .infinity, alignment: .leading)
                .meGlassCard()
                .accessibilityIdentifier("lio.my-cards.phrases.empty")
            } else {
                VStack(spacing: LioTheme.Spacing.xs) {
                    ForEach(model.archive.phrases) { card in
                        phraseRow(card)
                    }
                }
            }
        }
    }

    private func phraseRow(_ card: LioMyPhraseCard) -> some View {
        VStack(alignment: .leading, spacing: LioTheme.Spacing.xs) {
            HStack(alignment: .top, spacing: LioTheme.Spacing.xs) {
                VStack(alignment: .leading, spacing: 3) {
                    Text(verbatim: card.displayTitle(language))
                        .font(.headline)
                        .foregroundStyle(LioTheme.ink)
                    Text(verbatim: card.chinese)
                        .font(.body)
                        .foregroundStyle(LioTheme.ink)
                        .lineLimit(2)
                    if !card.english.isEmpty {
                        Text(verbatim: card.english)
                            .font(.footnote)
                            .foregroundStyle(LioTheme.inkSecondary)
                            .lineLimit(2)
                    }
                }
                Spacer(minLength: LioTheme.Spacing.xs)
                cardActions(
                    editID: "lio.my-cards.phrase.edit.\(card.id.uuidString)",
                    deleteID: "lio.my-cards.phrase.delete.\(card.id.uuidString)",
                    onEdit: { openEditor(.editPhrase(card)) },
                    onDelete: { requestDelete(.phrase(card)) }
                )
            }
            Button {
                shownCard = PresentedCard(
                    title: card.displayTitle(language),
                    content: card.showCardContent,
                    identifierPrefix: "lio.my-cards.phrase.sheet",
                    speech: card.english.isEmpty ? nil : (zh: card.chinese, en: card.english)
                )
            } label: {
                Label(language.text("Show full screen", "全屏出示"), systemImage: "arrow.up.left.and.arrow.down.right")
                    .font(.subheadline.weight(.semibold))
                    .frame(maxWidth: .infinity, minHeight: 44)
            }
            .buttonStyle(.bordered)
            .tint(LioTheme.vermilion)
            .accessibilityIdentifier("lio.my-cards.phrase.show.\(card.id.uuidString)")
        }
        .padding(LioTheme.Spacing.md)
        .frame(maxWidth: .infinity, alignment: .leading)
        .meGlassCard()
    }

    private func cardActions(editID: String, deleteID: String, onEdit: @escaping () -> Void,
                             onDelete: @escaping () -> Void) -> some View {
        HStack(spacing: 0) {
            Button(action: onEdit) {
                Image(systemName: "pencil")
                    .font(.body)
                    .foregroundStyle(LioTheme.inkSecondary)
                    .frame(width: 44, height: 44)
                    .contentShape(Rectangle())
            }
            .buttonStyle(.plain)
            .accessibilityLabel(language.text("Edit", "编辑"))
            .accessibilityIdentifier(editID)
            Button(action: onDelete) {
                Image(systemName: "trash")
                    .font(.body)
                    .foregroundStyle(LioTheme.vermilion)
                    .frame(width: 44, height: 44)
                    .contentShape(Rectangle())
            }
            .buttonStyle(.plain)
            .accessibilityLabel(language.text("Delete", "删除"))
            .accessibilityIdentifier(deleteID)
        }
    }

    private var clearAllButton: some View {
        Button(role: .destructive) {
            let scope = currentScope
            guard canCommit(openedScope: scope) else { return }
            clearAllScope = scope
        } label: {
            Text(language.text("Clear all saved cards", "清空全部已保存的卡片"))
                .font(.subheadline.weight(.semibold))
                .foregroundStyle(LioTheme.vermilion)
                .frame(maxWidth: .infinity, minHeight: 44)
                .contentShape(Rectangle())
        }
        .buttonStyle(.plain)
        .accessibilityIdentifier("lio.my-cards.clear-all")
    }

    private func sectionContainer<Content: View>(title: String, symbol: String,
                                                 @ViewBuilder content: () -> Content) -> some View {
        VStack(alignment: .leading, spacing: LioTheme.Spacing.xs) {
            Label(title, systemImage: symbol)
                .font(.headline)
                .foregroundStyle(LioGlassPalette.selected)
                .padding(.horizontal, 4)
                .accessibilityAddTraits(.isHeader)
            content()
        }
    }
}

// MARK: - Phrase editor

private struct LioMyPhraseCardEditor: View {
    let language: LioLanguage
    let existing: LioMyPhraseCard?
    let onSave: (LioMyPhraseCard) -> Bool
    let onDelete: (UUID) -> Bool

    @State private var titleEN: String
    @State private var titleZH: String
    @State private var chinese: String
    @State private var english: String
    @State private var saveError = false
    @State private var confirmingDelete = false
    @Environment(\.dismiss) private var dismiss

    init(language: LioLanguage, existing: LioMyPhraseCard?,
         onSave: @escaping (LioMyPhraseCard) -> Bool, onDelete: @escaping (UUID) -> Bool) {
        self.language = language
        self.existing = existing
        self.onSave = onSave
        self.onDelete = onDelete
        _titleEN = State(initialValue: existing?.titleEN ?? "")
        _titleZH = State(initialValue: existing?.titleZH ?? "")
        _chinese = State(initialValue: existing?.chinese ?? "")
        _english = State(initialValue: existing?.english ?? "")
    }

    private var candidate: LioMyPhraseCard? {
        LioMyPhraseCard(id: existing?.id ?? UUID(), titleEN: titleEN, titleZH: titleZH,
                        chinese: chinese, english: english, updatedAt: .now)
    }

    var body: some View {
        NavigationStack {
            Form {
                Section {
                    TextField(language.text("Chinese text (required)", "中文大字（必填）"), text: $chinese, axis: .vertical)
                        .lineLimit(2...5)
                        .accessibilityIdentifier("lio.my-cards.phrase.editor.zh")
                    TextField(language.text("English meaning (optional)", "英文释义（选填）"), text: $english, axis: .vertical)
                        .lineLimit(2...4)
                        .accessibilityIdentifier("lio.my-cards.phrase.editor.en")
                } header: {
                    Text(language.text("Card text", "卡片正文"))
                }
                .lioRow()

                Section {
                    TextField(language.text("Title in English (optional)", "英文标题（选填）"), text: $titleEN)
                        .accessibilityIdentifier("lio.my-cards.phrase.editor.title-en")
                    TextField(language.text("Title in Chinese (optional)", "中文标题（选填）"), text: $titleZH)
                        .accessibilityIdentifier("lio.my-cards.phrase.editor.title-zh")
                } header: {
                    Text(language.text("Title", "标题"))
                } footer: {
                    Text(language.text("Stored on this device only. Only the phrase text is shown full screen.",
                                       "仅存本机，全屏出示时只显示短句正文。"))
                }
                .lioRow()

                if let preview = candidate {
                    Section {
                        LioShowCardFace(content: preview.showCardContent, compact: true,
                                        identifierPrefix: "lio.my-cards.phrase.preview")
                    } header: {
                        Text(language.text("Preview", "预览"))
                    }
                    .lioRow()
                }

                if saveError {
                    Section {
                        Text(language.text("Couldn't save this card right now. Please try again.",
                                           "暂时无法保存这张卡片，请再试一次。"))
                            .foregroundStyle(LioTheme.vermilion)
                    }
                    .lioRow()
                }

                if existing != nil {
                    Section {
                        Button(role: .destructive) {
                            confirmingDelete = true
                        } label: {
                            Text(language.text("Delete card", "删除卡片"))
                                .frame(maxWidth: .infinity, minHeight: 44)
                        }
                        .accessibilityIdentifier("lio.my-cards.phrase.editor.delete")
                    }
                    .lioRow()
                }
            }
            .lioPage()
            .navigationTitle(existing == nil ? language.text("New phrase card", "新建短句卡")
                                             : language.text("Edit phrase card", "编辑短句卡"))
            .navigationBarTitleDisplayMode(.inline)
            .toolbar {
                ToolbarItem(placement: .cancellationAction) {
                    Button(language.text("Cancel", "取消")) { dismiss() }
                }
                ToolbarItem(placement: .confirmationAction) {
                    Button(language.text("Save", "保存")) {
                        guard let card = candidate else { return }
                        if onSave(card) { dismiss() } else { saveError = true }
                    }
                    .disabled(candidate == nil)
                    .accessibilityIdentifier("lio.my-cards.phrase.editor.save")
                }
            }
            .alert(language.text("Delete this card?", "删除这张卡片？"), isPresented: $confirmingDelete) {
                Button(language.text("Delete", "删除"), role: .destructive) {
                    if let existing, onDelete(existing.id) { dismiss() } else { saveError = true }
                }
                Button(language.text("Cancel", "取消"), role: .cancel) {}
            }
        }
        .tint(LioTheme.vermilion)
    }
}

// MARK: - Allergy & food limits editor

private struct LioMyAllergyCardEditor: View {
    let language: LioLanguage
    let existing: LioMyAllergyCard?
    let onSave: (LioMyAllergyCard) -> Bool
    let onDelete: (UUID) -> Bool

    @State private var label: String
    @State private var allergens: Set<LioFoodAllergen>
    @State private var avoidances: Set<LioMyCardFoodAvoidance>
    @State private var confirmed = false
    @State private var saveError = false
    @State private var confirmingDelete = false
    @Environment(\.dismiss) private var dismiss

    init(language: LioLanguage, existing: LioMyAllergyCard?,
         onSave: @escaping (LioMyAllergyCard) -> Bool, onDelete: @escaping (UUID) -> Bool) {
        self.language = language
        self.existing = existing
        self.onSave = onSave
        self.onDelete = onDelete
        _label = State(initialValue: existing?.label ?? "")
        _allergens = State(initialValue: Set(existing?.allergens ?? []))
        _avoidances = State(initialValue: Set(existing?.avoidances ?? []))
    }

    private var hasSelection: Bool { !allergens.isEmpty || !avoidances.isEmpty }

    private var candidate: LioMyAllergyCard? {
        LioMyAllergyCard(id: existing?.id ?? UUID(), label: label, allergens: allergens, avoidances: avoidances,
                         confirmedByTraveller: confirmed, updatedAt: .now)
    }

    var body: some View {
        NavigationStack {
            Form {
                Section {
                    TextField(language.text("Label (optional)", "卡片名称（选填）"), text: $label)
                        .accessibilityIdentifier("lio.my-cards.allergy.editor.label")
                } header: {
                    Text(language.text("Card label", "名称"))
                }
                .lioRow()

                Section {
                    ForEach(LioFoodAllergen.allCases) { allergen in
                        toggleRow(
                            title: language == .chinese ? allergen.chinese : allergen.english,
                            selected: allergens.contains(allergen),
                            identifier: "lio.my-cards.allergy.option.\(allergen.rawValue)"
                        ) {
                            if allergens.contains(allergen) { allergens.remove(allergen) }
                            else { allergens.insert(allergen) }
                            confirmed = false
                        }
                    }
                } header: {
                    Text(language.text("Food allergens", "食物过敏"))
                } footer: {
                    Text(LioAllergyOfferCopy.outsideTheList(language))
                }
                .lioRow()

                Section {
                    ForEach(LioMyCardFoodAvoidance.allCases) { item in
                        toggleRow(
                            title: item.title(language),
                            selected: avoidances.contains(item),
                            identifier: "lio.my-cards.avoidance.option.\(item.rawValue)"
                        ) {
                            if avoidances.contains(item) { avoidances.remove(item) }
                            else { avoidances.insert(item) }
                            confirmed = false
                        }
                    }
                } header: {
                    Text(language.text("Food limits", "饮食忌口"))
                }
                .lioRow()

                Section {
                    Toggle(language.text("I have checked these items myself", "我已本人核对上述条目"), isOn: $confirmed)
                        .tint(LioTheme.vermilion)
                        .disabled(!hasSelection)
                        .accessibilityIdentifier("lio.my-cards.allergy.editor.confirm-toggle")
                } footer: {
                    Text(language.text(LioMyAllergyCard.safetyNoteEN, LioMyAllergyCard.safetyNoteZH))
                }
                .lioRow()

                if saveError {
                    Section {
                        Text(language.text("Couldn't save this card right now. Please try again.",
                                           "暂时无法保存这张卡片，请再试一次。"))
                            .foregroundStyle(LioTheme.vermilion)
                    }
                    .lioRow()
                }

                if existing != nil {
                    Section {
                        Button(role: .destructive) {
                            confirmingDelete = true
                        } label: {
                            Text(language.text("Delete card", "删除卡片"))
                                .frame(maxWidth: .infinity, minHeight: 44)
                        }
                        .accessibilityIdentifier("lio.my-cards.allergy.editor.delete")
                    }
                    .lioRow()
                }
            }
            .lioPage()
            .navigationTitle(existing == nil ? language.text("New allergy card", "新建过敏/忌口卡")
                                             : language.text("Edit allergy card", "编辑过敏/忌口卡"))
            .navigationBarTitleDisplayMode(.inline)
            .toolbar {
                ToolbarItem(placement: .cancellationAction) {
                    Button(language.text("Cancel", "取消")) { dismiss() }
                }
                ToolbarItem(placement: .confirmationAction) {
                    Button(language.text("Save", "保存")) {
                        guard let card = candidate else { return }
                        if onSave(card) { dismiss() } else { saveError = true }
                    }
                    .disabled(candidate == nil)
                    .accessibilityIdentifier("lio.my-cards.allergy.editor.save")
                }
            }
            .alert(language.text("Delete this card?", "删除这张卡片？"), isPresented: $confirmingDelete) {
                Button(language.text("Delete", "删除"), role: .destructive) {
                    if let existing, onDelete(existing.id) { dismiss() } else { saveError = true }
                }
                Button(language.text("Cancel", "取消"), role: .cancel) {}
            }
        }
        .tint(LioTheme.vermilion)
    }

    private func toggleRow(title: String, selected: Bool, identifier: String, action: @escaping () -> Void) -> some View {
        Button(action: action) {
            HStack(spacing: LioTheme.Spacing.xs) {
                Text(title)
                    .foregroundStyle(LioTheme.ink)
                    .fixedSize(horizontal: false, vertical: true)
                Spacer(minLength: LioTheme.Spacing.xs)
                Image(systemName: selected ? "checkmark.circle.fill" : "circle")
                    .foregroundStyle(selected ? LioTheme.porcelain : LioTheme.inkSecondary)
                    .accessibilityHidden(true)
            }
            .frame(minHeight: 44)
            .contentShape(Rectangle())
        }
        .buttonStyle(.plain)
        .accessibilityAddTraits(selected ? [.isButton, .isSelected] : .isButton)
        .accessibilityIdentifier(identifier)
    }
}
#endif
