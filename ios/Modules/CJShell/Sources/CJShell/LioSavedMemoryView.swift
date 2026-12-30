#if os(iOS)
import CJLioUser
import CJMemoryClient
import CJRunClient
import SwiftUI

public struct LioSavedMemoryView: View {
    let host: TypedMemoryContainerHost
    let language: ShellLanguage
    @State private var surface: TypedMemorySurface?
    @State private var path: [Data] = []
    @State private var deletion: LioMemoryDeletionRoute?
    @State private var stoppedMemory = false
    @Environment(\.dynamicTypeSize) private var typeSize
    @Environment(\.colorScheme) private var colorScheme
    @Environment(\.lioMemorySuggestions) private var suggestions
    @Environment(\.lioCloseMemory) private var close
    /// #2010: set when a plan's label asked for one memory; tried once, when the list has loaded.
    @Environment(\.lioOpenMemoryItem) private var requestedItem
    @State private var triedRequestedItem: String?

    public init(host: TypedMemoryContainerHost, language: ShellLanguage) {
        self.host = host
        self.language = language
    }

    public var body: some View {
        let listSurface = path.isEmpty ? surface : nil
        NavigationStack(path: $path) {
            // One scroll view for the whole page, title included, running under the home indicator. Clipped below
            // a pinned title, it cut the last visible card in two at the bottom safe area, leaving that card's
            // lower text over a plain background (contrast audit).
            ScrollView {
                VStack(alignment: .leading, spacing: 0) {
                    Text(LioMemoryCopy.pageTitle(language))
                        .font(LioTheme.display(.largeTitle))
                        .foregroundStyle(LioTheme.ink)
                        .fixedSize(horizontal: false, vertical: true)
                        .accessibilityAddTraits(.isHeader)
                        .accessibilityIdentifier("lio.memory.title")
                        .padding(.horizontal, 16)
                        .padding(.top, 12)
                        .padding(.bottom, 8)
                    VStack(alignment: .leading, spacing: 20) {
                        switch host.items {
                        case .unconfigured, .loading:
                            if !suggestions.isEmpty { memorySuggestions }
                            ProgressView()
                        case .failed:
                            if !suggestions.isEmpty { memorySuggestions }
                            Text(
                                language.pick(
                                    en: "Couldn’t show your memories. Pull down to try again.",
                                    zh: "暂时看不到你的记忆，下拉再试一次。",
                                    fr: "Impossible d’afficher vos mémoires. Tirez vers le bas pour réessayer.",
                                    ja: "メモリを表示できませんでした。下に引いて再試行してください。",
                                    ru: "Не удалось показать вашу память. Потяните вниз, чтобы повторить.",
                                    es: "No se pudieron mostrar tus recuerdos. Desliza hacia abajo para reintentar.",
                                    ko: "메모리를 표시할 수 없습니다. 아래로 당겨 다시 시도해 주세요.",
                                    de: "Deine Erinnerungen konnten nicht angezeigt werden. Zum Aktualisieren nach unten ziehen."
                                ))
                        case .loaded(let items):
                            let saved = items.filter { isSaved($0) }
                            if !saved.isEmpty || host.hasMore { memoryIntro }
                            if !suggestions.isEmpty { memorySuggestions }
                            if saved.isEmpty && !host.hasMore { emptyMemory }
                            ForEach(LioMemoryGrouping.groups(saved) { $0.item.value.command.slot }) { group in
                                memoryGroup(group)
                            }
                            if host.hasMore { moreMemories }
                        }
                        // Below the cards rather than pinned under the scroll view, where they covered the last card.
                        if let model = host.erasurePresentation, model.original != nil || !model.originals.isEmpty {
                            memoryDeletions(busy: model.state.isBusy)
                        }
                    }
                    .padding(.horizontal, 16)
                    .padding(.vertical, typeSize.isAccessibilitySize ? 8 : 16)
                    .frame(maxWidth: .infinity, alignment: .leading)
                }
                .frame(maxWidth: .infinity, alignment: .leading)
            }
            .refreshable { await host.loadItems(surface: surface) }
            .lioPage()
            .navigationTitle("")
            .navigationBarTitleDisplayMode(.inline)
            .lioNavigationBarBackground()
            .toolbarColorScheme(colorScheme, for: .navigationBar)
            .toolbar {
                if let close {
                    ToolbarItem(placement: .confirmationAction) {
                        // Same as the chat menu's Done: text that follows Dynamic Type in the navigation bar.
                        let doneTitle = language.pick(
                            en: "Done",
                            zh: "完成",
                            fr: "Terminé",
                            ja: "完了",
                            ru: "Готово",
                            es: "Listo",
                            ko: "완료",
                            de: "Fertig"
                        )
                        Button { close() } label: {
                            RunReadableText(text: doneTitle, color: LioTheme.vermilion)
                                .fixedSize()
                                .frame(minHeight: 44)
                        }
                        .accessibilityLabel(doneTitle)
                        .accessibilityIdentifier("lio.me.memory.done")
                    }
                }
            }
            .navigationDestination(for: Data.self) { id in
                if let surface {
                    LioSavedMemoryDetail(host: host, surface: surface, itemID: String(decoding: id, as: UTF8.self),
                                         language: language) { deletion = .memory(id) }
                }
            }
        }
        .onChange(of: loadedItemIDs, initial: true) { _, ids in openRequestedItem(loaded: ids) }
        .onAppear {
            surface = host.enterSurface()
        }
        .onDisappear {
            host.leaveSurface(surface)
            surface = nil
        }
        .task(id: listSurface) {
            guard let listSurface, !Task.isCancelled else { return }
            await host.loadItems(surface: listSurface)
            if !Task.isCancelled, deletion == nil, path.isEmpty, let model = host.erasurePresentation, model.original == nil,
               let work = model.prepareOriginals() {
                await model.perform(work)
            }
        }
        .sheet(item: $deletion, onDismiss: closeDeletion) { route in
            if let model = host.erasurePresentation {
                LioMemoryDeletionView(host: host, model: model, route: route, language: language) {
                    stoppedMemory = true
                }
            }
        }
    }

    /// The saved items the list has read; nil until it has.
    private var loadedItemIDs: [String]? {
        guard case .loaded(let items) = host.items else { return nil }
        return items.filter { isSaved($0) }.map { $0.item.value.command.item_id }
    }

    /// A memory the label named opens at its own page when it is still in the list; one that was stopped or deleted
    /// since (or is not on the first page) leaves the list showing, with no message.
    private func openRequestedItem(loaded: [String]?) {
        guard let requestedItem, triedRequestedItem != requestedItem, loaded != nil else { return }
        triedRequestedItem = requestedItem
        if case .item(let id) = LioMemoryOpening.target(itemID: requestedItem, loaded: loaded) {
            path = [Data(id.utf8)]
        }
    }

    private var moreMemories: some View {
        Button {
            let current = surface
            Task { await host.loadItems(surface: current, more: true) }
        } label: {
            Text(language.pick(
                en: "More memories",
                zh: "更多记忆",
                fr: "Plus de mémoires",
                ja: "さらに表示",
                ru: "Ещё записи памяти",
                es: "Más recuerdos",
                ko: "메모리 더 보기",
                de: "Weitere Erinnerungen"
            ))
                .font(.headline)
                .foregroundStyle(LioTheme.ink)
                .padding(.horizontal, LioTheme.Spacing.sm)
                .frame(minHeight: 44)
                .background(LioTheme.surfaceSunken, in: RoundedRectangle(cornerRadius: LioTheme.Radius.small))
                .contentShape(Rectangle())
        }
        .buttonStyle(.plain)
        .frame(maxWidth: .infinity, alignment: .leading)
    }

    private func memoryDeletions(busy: Bool) -> some View {
        Button {
            deletion = .history
        } label: {
            Text(language.pick(
                en: "Memory deletions",
                zh: "记忆删除记录",
                fr: "Suppressions de mémoire",
                ja: "メモリ削除履歴",
                ru: "История удалений памяти",
                es: "Eliminaciones de recuerdos",
                ko: "메모리 삭제 기록",
                de: "Speicherlöschungen"
            ))
                .foregroundStyle(LioTheme.ink)
                .frame(maxWidth: .infinity, minHeight: 44, alignment: .leading)
                .contentShape(Rectangle())
        }
        .disabled(busy)
    }

    /// What the page is for, and the note that answers say when they use a memory. Text only.
    private var memoryIntro: some View {
        VStack(alignment: .leading, spacing: LioTheme.Spacing.xxs) {
            Text(LioMemoryCopy.pageDescription(language))
                .accessibilityIdentifier("lio.memory.intro")
            Text(LioMemoryCopy.usageNote(language))
                .accessibilityIdentifier("lio.memory.usage-note")
        }
        .font(.subheadline)
        .foregroundStyle(LioTheme.inkSecondary)
        .fixedSize(horizontal: false, vertical: true)
        .frame(maxWidth: .infinity, alignment: .leading)
    }

    /// Nothing saved yet: say what Lio remembers and how to make it happen, with sentences the service accepts.
    private var emptyMemory: some View {
        let shape = RoundedRectangle(cornerRadius: LioTheme.Radius.card)
        let examples = LioMemoryCopy.examples(language)
        return VStack(alignment: .leading, spacing: LioTheme.Spacing.md) {
            VStack(spacing: LioTheme.Spacing.sm) {
                LioPortrait(size: 80)
                Text(LioMemoryCopy.emptyTitle(language))
                    .font(LioTheme.display(.title3))
                    .multilineTextAlignment(.center)
                    .accessibilityAddTraits(.isHeader)
                    .accessibilityIdentifier("lio.memory.empty.title")
                Text(LioMemoryCopy.emptyDescription(language))
                    .font(.body)
                    .foregroundStyle(LioTheme.inkSecondary)
                    .multilineTextAlignment(.center)
                    .accessibilityIdentifier("lio.memory.empty.description")
            }
            .frame(maxWidth: .infinity)
            .fixedSize(horizontal: false, vertical: true)
            VStack(alignment: .leading, spacing: LioTheme.Spacing.xxs) {
                Text(LioMemoryCopy.remembersHeading(language))
                    .font(.headline)
                    .accessibilityAddTraits(.isHeader)
                Text(LioMemoryCopy.remembers(language))
                    .foregroundStyle(LioTheme.inkSecondary)
                    .accessibilityIdentifier("lio.memory.empty.remembers")
            }
            VStack(alignment: .leading, spacing: LioTheme.Spacing.xs) {
                Text(LioMemoryCopy.examplesHeading(language))
                    .font(.headline)
                    .accessibilityAddTraits(.isHeader)
                ForEach(examples.indices, id: \.self) { index in
                    Text(verbatim: "“\(examples[index])”")
                        // #2441: as in #1869, SwiftUI sizes a Chinese line from the serif (Latin) font, shorter than the
                        // glyphs need, and the iOS 18 audit reports the example as clipped. PingFang carries the CJK line
                        // metrics; the serif face has no CJK glyphs, so the characters look the same. Same body size.
                        .font(language == .chinese ? Font.custom("PingFangSC-Regular", size: 17, relativeTo: .body) : LioTheme.display(.body))
                        .padding(LioTheme.Spacing.sm)
                        .frame(maxWidth: .infinity, minHeight: 44, alignment: .leading)
                        .background(LioTheme.surfaceSunken, in: RoundedRectangle(cornerRadius: LioTheme.Radius.small))
                        .accessibilityIdentifier("lio.memory.empty.example.\(index)")
                }
                Text(LioMemoryCopy.examplesTip(language))
                    .font(.subheadline)
                    .foregroundStyle(LioTheme.inkSecondary)
                    .accessibilityIdentifier("lio.memory.empty.tip")
            }
            Text(LioMemoryCopy.usageNote(language))
                .font(.subheadline)
                .foregroundStyle(LioTheme.inkSecondary)
                .accessibilityIdentifier("lio.memory.usage-note")
        }
        .foregroundStyle(LioTheme.ink)
        .fixedSize(horizontal: false, vertical: true)
        .frame(maxWidth: .infinity, alignment: .leading)
        .padding(LioTheme.Spacing.md)
        .background(LioTheme.surface, in: shape)
        .overlay { shape.stroke(LioTheme.hairline, lineWidth: 1).allowsHitTesting(false) }
        // #2441: without `.contain` the card's identifier replaced every child's, so the examples and the usage note
        // could not be found by their own identifiers.
        .accessibilityElement(children: .contain)
        .accessibilityIdentifier("lio.memory.empty")
    }

    private var memorySuggestions: some View {
        let shape = RoundedRectangle(cornerRadius: LioTheme.Radius.card)
        return VStack(alignment: .leading, spacing: LioTheme.Spacing.xs) {
            Text(language.pick(
                en: "Suggestions from this chat",
                zh: "当前对话的记忆建议",
                fr: "Suggestions de cette discussion",
                ja: "この会話からの提案",
                ru: "Предложения из этого чата",
                es: "Sugerencias de este chat",
                ko: "이 대화의 메모리 제안",
                de: "Vorschläge aus diesem Chat"
            ))
                .font(.headline)
                .accessibilityAddTraits(.isHeader)
                .accessibilityIdentifier("lio.memory.suggestions")
            ForEach(suggestions.indices, id: \.self) { index in
                Text(verbatim: suggestions[index])
                    .fixedSize(horizontal: false, vertical: true)
                    .accessibilityIdentifier("lio.memory.suggestion.\(index)")
            }
            Text(language.pick(
                en: "Choose what to remember in Chat.",
                zh: "在聊天里选择要记住的内容。",
                fr: "Choisissez dans le chat ce qu’il faut retenir.",
                ja: "覚えておく内容はチャットで選べます。",
                ru: "Выберите в чате, что нужно запомнить.",
                es: "Elige en el chat qué recordar.",
                ko: "기억할 내용은 채팅에서 선택하세요.",
                de: "Wähle im Chat aus, was gespeichert werden soll."
            ))
                .font(.subheadline)
                .foregroundStyle(LioTheme.inkSecondary)
                .fixedSize(horizontal: false, vertical: true)
        }
        .foregroundStyle(LioTheme.ink)
        .frame(maxWidth: .infinity, alignment: .leading)
        .padding(LioTheme.Spacing.md)
        .background(LioTheme.surface, in: shape)
        .overlay { shape.stroke(LioTheme.hairline, lineWidth: 1).allowsHitTesting(false) }
    }

    private func memoryGroup(_ group: LioMemoryGroup<TypedMemoryRead>) -> some View {
        VStack(alignment: .leading, spacing: LioTheme.Spacing.xs) {
            HStack(spacing: LioTheme.Spacing.xs) {
                Image(systemName: group.category.symbol)
                    .foregroundStyle(LioTheme.gold)
                    .accessibilityHidden(true)
                Text(group.category.title(language))
                    .font(LioTheme.display(.title3))
                    .foregroundStyle(LioTheme.ink)
                    .fixedSize(horizontal: false, vertical: true)
            }
            .accessibilityElement(children: .combine)
            .accessibilityAddTraits(.isHeader)
            .accessibilityIdentifier("lio.memory.group.\(group.category.rawValue)")
            ForEach(group.items.indices, id: \.self) { index in
                memoryRow(group.items[index])
            }
        }
    }

    private func memoryRow(_ read: TypedMemoryRead) -> some View {
        let item = read.item.value
        let summary = LioMemoryCopy.summary(recordedAt: item.recorded_at, longTerm: read.item.scope == .longTerm,
                                            language: language)
        return NavigationLink(value: Data(item.command.item_id.utf8)) {
            LioMemoryRowLabel(symbol: memorySymbol(read), heading: read.item.title ?? item.command.text,
                              text: item.command.text, summary: summary, itemID: item.command.item_id,
                              deactivated: item.status == .disabled, language: language)
        }
        .buttonStyle(.plain)
        .accessibilityLabel(memoryAccessibilityLabel(read))
        .accessibilityValue(item.command.text)
        .accessibilityHint(summary)
        .accessibilityIdentifier("lio.memory.card.\(item.command.item_id)")
    }

    private func memoryAccessibilityLabel(_ read: TypedMemoryRead) -> String {
        var parts: [String] = []
        if let title = read.item.title { parts.append(title) }
        parts.append(memoryCategory(read))
        if read.item.value.status == .disabled {
            parts.append(language.pick(
                en: "Deactivated",
                zh: "已停用",
                fr: "Désactivé",
                ja: "一時停止中",
                ru: "Отключено",
                es: "Desactivado",
                ko: "비활성화됨",
                de: "Deaktiviert"
            ))
        }
        return parts.joined(separator: " · ")
    }

    private func memoryCategory(_ read: TypedMemoryRead) -> String {
        switch read.item.value.command.kind {
        case .fact:
            language.pick(en: "About you", zh: "关于你", fr: "À votre sujet", ja: "あなたについて", ru: "О вас", es: "Sobre ti", ko: "내 정보", de: "Über dich")
        case .experience:
            language.pick(en: "Experience", zh: "经历", fr: "Expérience", ja: "体験", ru: "Опыт", es: "Experiencia", ko: "경험", de: "Erlebnis")
        case .preference:
            language.pick(en: "Preference", zh: "偏好", fr: "Préférence", ja: "好み", ru: "Предпочтение", es: "Preferencia", ko: "선호", de: "Vorliebe")
        case .inference:
            language.pick(en: "Suggestion", zh: "小提示", fr: "Suggestion", ja: "提案", ru: "Подсказка", es: "Sugerencia", ko: "제안", de: "Hinweis")
        }
    }

    private func memorySymbol(_ read: TypedMemoryRead) -> String {
        switch read.item.value.command.kind {
        case .fact: "info.circle"
        case .experience: "sparkles"
        case .preference: "heart"
        case .inference: "lightbulb"
        }
    }

    private func closeDeletion() {
        guard stoppedMemory || host.erasurePresentation?.knownStopped == true else { return }
        stoppedMemory = false
        surface = host.enterSurface()
        path.removeAll()
    }
}

/// One saved memory in the list: its short title (or the whole text), the text, where it came from, and whether
/// Lio is using it. The row is at least 44 pt tall and grows with Dynamic Type.
private struct LioMemoryRowLabel: View {
    let symbol: String
    let heading: String
    let text: String
    let summary: String
    let itemID: String
    let deactivated: Bool
    let language: ShellLanguage

    var body: some View {
        let shape = RoundedRectangle(cornerRadius: LioTheme.Radius.card)
        HStack(alignment: .top, spacing: LioTheme.Spacing.sm) {
            Image(systemName: symbol)
                .font(.title3)
                .foregroundStyle(LioTheme.gold)
                .accessibilityHidden(true)
            texts
            Image(systemName: "chevron.forward")
                .font(.footnote.weight(.semibold))
                .foregroundStyle(LioTheme.inkSecondary)
                .accessibilityHidden(true)
                .frame(minHeight: 44)
        }
        .foregroundStyle(LioTheme.ink)
        .padding(LioTheme.Spacing.sm)
        .frame(maxWidth: .infinity, minHeight: 44, alignment: .topLeading)
        .background(LioTheme.surface, in: shape)
        .overlay { shape.stroke(LioTheme.hairline, lineWidth: 1) }
        .contentShape(shape)
    }

    private var texts: some View {
        VStack(alignment: .leading, spacing: LioTheme.Spacing.xxs) {
            Text(heading)
                .font(LioTheme.display(.headline))
                .frame(maxWidth: .infinity, alignment: .leading)
            if heading != text {
                // The whole body, at every text size: a cut-off memory is clipped text to VoiceOver users too.
                Text(text)
                    .font(.subheadline)
                    .foregroundStyle(LioTheme.inkSecondary)
            }
            Text(summary)
                .font(.footnote)
                .foregroundStyle(LioTheme.inkSecondary)
                .accessibilityIdentifier("lio.memory.source.\(itemID)")
            if deactivated { deactivatedBadge }
        }
        .fixedSize(horizontal: false, vertical: true)
    }

    private var deactivatedBadge: some View {
        Text(language.pick(
            en: "Deactivated",
            zh: "已停用",
            fr: "Désactivé",
            ja: "一時停止中",
            ru: "Отключено",
            es: "Desactivado",
            ko: "비활성화됨",
            de: "Deaktiviert"
        ))
            .accessibilityIdentifier("lio.memory.deactivated.\(itemID)")
            .font(.subheadline)
            .fontWeight(.semibold)
            .foregroundStyle(LioTheme.inkSecondary)
            .padding(.horizontal, 8)
            .padding(.vertical, 4)
            .background(LioTheme.surfaceSunken, in: RoundedRectangle(cornerRadius: LioTheme.Radius.small))
    }
}

private func isSaved(_ read: TypedMemoryRead) -> Bool {
    let item = read.item.value
    return item.status == .active || item.status == .disabled
}

private struct LioSavedMemoryDetail: View {
    let host: TypedMemoryContainerHost
    let surface: TypedMemorySurface
    let itemID: String
    let language: ShellLanguage
    let showDeletion: () -> Void
    @State private var draft: String?
    @State private var saving = false
    @State private var notice: String?
    @FocusState private var editing: Bool
    @Environment(\.scenePhase) private var phase
    @Environment(\.colorScheme) private var colorScheme

    var body: some View {
        Form {
            Section {
            Group {
                if let draft {
                    TextField(language.pick(
                        en: "Memory",
                        zh: "记忆",
                        fr: "Mémoire",
                        ja: "メモリ",
                        ru: "Память",
                        es: "Recuerdo",
                        ko: "메모리",
                        de: "Erinnerung"
                    ),
                              text: Binding(get: { self.draft ?? draft }, set: { self.draft = $0 }), axis: .vertical)
                        .lineLimit(3...8)
                        .disabled(saving)
                        .focused($editing)
                        .accessibilityIdentifier("lio.memory.editor")
                    Button(language.pick(
                        en: "Save",
                        zh: "保存",
                        fr: "Enregistrer",
                        ja: "保存",
                        ru: "Сохранить",
                        es: "Guardar",
                        ko: "저장",
                        de: "Speichern"
                    )) { Task { await save(draft) } }
                        .disabled(saving || !(1...4096).contains(draft.unicodeScalars.count) ||
                                  draft.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty)
                        .accessibilityIdentifier("lio.memory.save")
                    Button(language.pick(
                        en: "Cancel",
                        zh: "取消",
                        fr: "Annuler",
                        ja: "キャンセル",
                        ru: "Отмена",
                        es: "Cancelar",
                        ko: "취소",
                        de: "Abbrechen"
                    )) { self.draft = nil }
                        .disabled(saving)
                } else {
                    switch host.detail {
                    case .unconfigured, .loading:
                        ProgressView()
                    case .loaded(let entry):
                        if let entry, isSaved(entry) {
                            let item = entry.item.value
                            if item.status == .disabled {
                                Text(language.pick(
                                    en: "Lio isn’t using this memory.",
                                    zh: "Lio 暂时不用这条记忆。",
                                    fr: "Lio n’utilise pas cette mémoire pour le moment.",
                                    ja: "Lio は現在このメモリを使用していません。",
                                    ru: "Lio сейчас не использует эту запись памяти.",
                                    es: "Lio no está usando este recuerdo.",
                                    ko: "Lio가 현재 이 메모리를 사용하지 않습니다.",
                                    de: "Lio nutzt diese Erinnerung derzeit nicht."
                                ))
                                    .foregroundStyle(LioTheme.inkSecondary)
                            }
                            Text(item.command.text)
                            if entry.item.scope == .longTerm, item.command.kind != .inference {
                                Button(language.pick(
                                    en: "Edit",
                                    zh: "编辑",
                                    fr: "Modifier",
                                    ja: "編集",
                                    ru: "Изменить",
                                    es: "Editar",
                                    ko: "편집",
                                    de: "Bearbeiten"
                                )) {
                                    notice = nil
                                    draft = item.command.text
                                }
                                .disabled(saving || host.busy)
                                .accessibilityIdentifier("lio.memory.edit")
                                Button(item.status == .disabled
                                    ? language.pick(
                                        en: "Reactivate",
                                        zh: "继续使用",
                                        fr: "Réactiver",
                                        ja: "使用を再開",
                                        ru: "Возобновить",
                                        es: "Reactivar",
                                        ko: "다시 사용",
                                        de: "Wieder aktivieren"
                                    )
                                    : language.pick(
                                        en: "Deactivate",
                                        zh: "暂停使用",
                                        fr: "Désactiver",
                                        ja: "一時停止",
                                        ru: "Приостановить",
                                        es: "Desactivar",
                                        ko: "사용 일시중지",
                                        de: "Deaktivieren"
                                    )) {
                                    Task { await change(item.status == .disabled ? .resume : .pause) }
                                }
                                .disabled(saving || host.busy)
                                .accessibilityIdentifier(item.status == .disabled ? "lio.memory.resume" : "lio.memory.pause")
                            }
                            if let model = host.erasurePresentation {
                                Button(language.pick(
                                    en: "Delete memory",
                                    zh: "删除记忆",
                                    fr: "Supprimer la mémoire",
                                    ja: "メモリを削除",
                                    ru: "Удалить память",
                                    es: "Eliminar recuerdo",
                                    ko: "메모리 삭제",
                                    de: "Erinnerung löschen"
                                ), role: .destructive) {
                                    do {
                                        try host.prepareErasure(surface: surface)
                                        showDeletion()
                                    } catch {
                                        notice = language.pick(
                                            en: "Couldn’t open memory deletion.",
                                            zh: "暂时无法删除这条记忆。",
                                            fr: "Impossible d’ouvrir la suppression de mémoire.",
                                            ja: "メモリ削除画面を開けませんでした。",
                                            ru: "Не удалось открыть удаление памяти.",
                                            es: "No se pudo abrir la eliminación del recuerdo.",
                                            ko: "메모리 삭제 화면을 열 수 없습니다.",
                                            de: "Speicherlöschung konnte nicht geöffnet werden."
                                        )
                                    }
                                }
                                .disabled(saving || model.state.isBusy || host.busy)
                                .foregroundStyle(LioTheme.vermilion)
                                .accessibilityIdentifier("lio.memory.delete")
                            }
                        } else {
                            Text(language.pick(
                                en: "This memory is no longer available.",
                                zh: "这条记忆已不可用。",
                                fr: "Cette mémoire n’est plus disponible.",
                                ja: "このメモリは利用できなくなりました。",
                                ru: "Эта запись памяти больше недоступна.",
                                es: "Este recuerdo ya no está disponible.",
                                ko: "이 메모리는 더 이상 사용할 수 없습니다.",
                                de: "Diese Erinnerung ist nicht mehr verfügbar."
                            ))
                        }
                    case .failed:
                        Text(language.pick(
                            en: "Couldn’t show this memory. Pull down to try again.",
                            zh: "暂时看不到这条记忆，下拉再试一次。",
                            fr: "Impossible d’afficher cette mémoire. Tirez vers le bas pour réessayer.",
                            ja: "このメモリを表示できませんでした。下に引いて再試行してください。",
                            ru: "Не удалось показать эту запись памяти. Потяните вниз, чтобы повторить.",
                            es: "No se pudo mostrar este recuerdo. Desliza hacia abajo para reintentar.",
                            ko: "이 메모리를 표시할 수 없습니다. 아래로 당겨 다시 시도해 주세요.",
                            de: "Diese Erinnerung konnte nicht angezeigt werden. Zum Aktualisieren nach unten ziehen."
                        ))
                    }
                }
                if let notice { Text(notice).font(.footnote) }
                if saving { ProgressView() }
            }
            .lioRow()
            } header: {
                Text(language.pick(
                    en: "Memory",
                    zh: "记忆",
                    fr: "Mémoire",
                    ja: "メモリ",
                    ru: "Память",
                    es: "Recuerdo",
                    ko: "메모리",
                    de: "Erinnerung"
                ))
                    .font(LioTheme.display(.title2))
                    .foregroundStyle(LioTheme.ink)
                    .textCase(nil)
                    .accessibilityAddTraits(.isHeader)
            } footer: {
                provenance
            }
        }
        .scrollDismissesKeyboard(.interactively)
        .lioPage()
        .navigationTitle("")
        .navigationBarTitleDisplayMode(.inline)
        .lioNavigationBarBackground()
        .toolbarColorScheme(colorScheme, for: .navigationBar)
        .navigationBarBackButtonHidden(saving)
        .toolbar {
            ToolbarItem(placement: .principal) { Color.clear.frame(width: 1, height: 1).accessibilityHidden(true) }
            if editing {
                ToolbarItem(placement: .topBarTrailing) {
                    Button(language.pick(
                        en: "Done",
                        zh: "完成",
                        fr: "Terminé",
                        ja: "完了",
                        ru: "Готово",
                        es: "Listo",
                        ko: "완료",
                        de: "Fertig"
                    )) { editing = false }
                        .accessibilityIdentifier("lio.memory.keyboard-done")
                }
            }
        }
        .onChange(of: phase) { _, phase in
            if phase != .active { editing = false }
        }
        .task(id: Data(itemID.utf8)) { await load() }
        .refreshable {
            if !saving && draft == nil { await load() }
        }
    }

    /// Where this memory came from and how answers mention it. Text only; nothing is read from the service.
    /// A footer under the memory, not rows of their own: as rows low on the page, the Dynamic Type audit
    /// reported them as only partly scaling (rows pushed below the screen at larger sizes).
    @ViewBuilder private var provenance: some View {
        if draft == nil, case .loaded(let entry) = host.detail, let entry, isSaved(entry) {
            VStack(alignment: .leading, spacing: LioTheme.Spacing.xs) {
                Text(LioMemoryCopy.summary(recordedAt: entry.item.value.recorded_at,
                                           longTerm: entry.item.scope == .longTerm, language: language))
                    .accessibilityIdentifier("lio.memory.detail.source")
                Text(LioMemoryCopy.usageNote(language))
                    .accessibilityIdentifier("lio.memory.detail.usage-note")
            }
            .font(.footnote)
            .foregroundStyle(LioTheme.inkSecondary)
            .textCase(nil)
            .fixedSize(horizontal: false, vertical: true)
        }
    }

    private func load() async {
        await host.loadDetail(itemID: itemID, surface: surface)
    }

    private func save(_ text: String) async {
        await change(.edit, text: text)
    }

    private func change(_ operation: TypedMemoryOperation, text: String? = nil) async {
        guard !saving else { return }
        saving = true
        defer { saving = false }
        notice = nil
        // #2642: an earlier change that never resolved used to block this one for good ("may still be pending"
        // on every try). It is now read once more and, when the service never applied it, set aside; this
        // change then goes ahead. Only when that cannot be decided does the page say so and keep the retry open.
        for attempt in 0..<2 {
            switch await attemptChange(operation, text: text) {
            case .finished: return
            case .blockedByEarlierChange:
                if attempt == 0, await host.resolveOriginalsForRetry(surface: surface) {
                    await load()
                    if alreadyApplied(operation, text: text) { draft = nil; return }
                    continue
                }
                await recoverAndReload()
                return
            }
        }
    }

    private enum ChangeAttempt { case finished, blockedByEarlierChange }

    /// The memory already reads as the traveller asked (an earlier copy of the same change was applied).
    private func alreadyApplied(_ operation: TypedMemoryOperation, text: String?) -> Bool {
        guard case .loaded(let entry) = host.detail, let item = entry?.item.value else { return false }
        switch operation {
        case .pause: return item.status == .disabled
        case .resume: return item.status == .active
        case .edit: return text == item.command.text
        default: return false
        }
    }

    private var couldnTSaveText: String {
        language.pick(
            en: "Couldn’t save this change. Try again.",
            zh: "暂时无法保存这次修改，请再试一次。",
            fr: "Impossible d’enregistrer cette modification. Réessayez.",
            ja: "この変更を保存できませんでした。もう一度お試しください。",
            ru: "Не удалось сохранить это изменение. Попробуйте снова.",
            es: "No se pudo guardar este cambio. Inténtalo de nuevo.",
            ko: "변경 사항을 저장할 수 없습니다. 다시 시도해 주세요.",
            de: "Diese Änderung konnte nicht gespeichert werden. Bitte erneut versuchen."
        )
    }

    private var savedText: String {
        language.pick(
            en: "Saved.",
            zh: "已保存。",
            fr: "Enregistré.",
            ja: "保存しました。",
            ru: "Сохранено.",
            es: "Guardado.",
            ko: "저장됨.",
            de: "Gespeichert."
        )
    }

    private func attemptChange(_ operation: TypedMemoryOperation, text: String?) async -> ChangeAttempt {
        host.loadOriginals(surface: surface)
        guard case .loaded(let before) = host.managementOriginals else {
            notice = couldnTSaveText
            return .finished
        }
        do {
            let work = try host.prepareManagement(operation, text: text, surface: surface)
            await host.performManagement(work)
        } catch MemoryFailure.pendingRequiresQuery {
            return .blockedByEarlierChange
        } catch {
            notice = couldnTSaveText
            return .finished
        }

        if case .needsOriginalQuery = host.managementState {
            return .blockedByEarlierChange
        }
        if case .unknown = host.managementState {
            host.loadOriginals(surface: surface)
            let earlier = Set(before.map { Data($0.actionID.utf8) })
            if case .loaded(let after) = host.managementOriginals {
                let added = after.filter { !earlier.contains(Data($0.actionID.utf8)) }
                if added.count == 1, let action = added.first {
                    await host.queryManagement(actionID: action.actionID, surface: surface)
                }
            }
        }
        draft = nil
        switch host.managementState {
        case .historical:
            switch operation {
            case .pause, .resume: notice = nil
            default: notice = savedText
            }
        case .rejected:
            // #2762: a refusal says this request did not apply, not that the change is missing: an earlier request
            // may have applied with its answer lost, and this one then carried an old version (409). Read first.
            await load()
            if alreadyApplied(operation, text: text) {
                switch operation {
                case .pause, .resume: notice = nil
                default: notice = savedText
                }
            } else {
                notice = couldnTSaveText
            }
            return .finished
        case .notObserved:
            // The service answered that it has not applied this change. Trying again reads it once more first.
            notice = language.pick(
                en: "This change didn’t go through. Try again.",
                zh: "这次修改没有生效，请再试一次。",
                fr: "Cette modification n’a pas abouti. Réessayez.",
                ja: "この変更は反映されませんでした。もう一度お試しください。",
                ru: "Это изменение не применилось. Попробуйте снова.",
                es: "Este cambio no se aplicó. Inténtalo de nuevo.",
                ko: "변경 사항이 반영되지 않았습니다. 다시 시도해 주세요.",
                de: "Diese Änderung wurde nicht übernommen. Bitte erneut versuchen."
            )
        default:
            notice = language.pick(
                en: "Your change may still be pending. Try again in a moment.",
                zh: "这次修改可能还没完成，请稍后再试。",
                fr: "Votre modification est peut-être encore en cours. Réessayez dans un instant.",
                ja: "変更がまだ処理中の可能性があります。少し待ってからもう一度お試しください。",
                ru: "Изменение, возможно, ещё обрабатывается. Попробуйте чуть позже.",
                es: "Es posible que tu cambio siga pendiente. Inténtalo en un momento.",
                ko: "변경 사항이 아직 처리 중일 수 있습니다. 잠시 후 다시 시도해 주세요.",
                de: "Deine Änderung wird möglicherweise noch verarbeitet. Bitte versuche es gleich noch einmal."
            )
        }
        await load()
        return .finished
    }

    private func recoverAndReload() async {
        if case .loaded(let records) = host.originals {
            for record in records {
                await host.querySave(operationID: record.operationID, surface: surface)
            }
        }
        if case .loaded(let records) = host.managementOriginals {
            for record in records {
                await host.queryManagement(actionID: record.actionID, surface: surface)
            }
        }
        if case .requiresQuery = host.legacyRecoveryState {
            if case .loaded(let records) = host.legacyOriginals {
                for record in records {
                    await host.queryLegacySave(operationID: record.operationID, surface: surface)
                }
            }
            if case .loaded(let records) = host.legacyManagementOriginals {
                for record in records {
                    await host.queryLegacyManagement(actionID: record.actionID, surface: surface)
                }
            }
        }
        draft = nil
        await load()
        notice = language.pick(
            en: "An earlier change may still be pending. Try again in a moment.",
            zh: "上次修改可能还没完成，请稍后再试。",
            fr: "Une modification précédente est peut-être encore en cours. Réessayez dans un instant.",
            ja: "以前の変更がまだ処理中の可能性があります。少し待ってからもう一度お試しください。",
            ru: "Предыдущее изменение, возможно, ещё обрабатывается. Попробуйте чуть позже.",
            es: "Es posible que un cambio anterior siga pendiente. Inténtalo en un momento.",
            ko: "이전 변경 사항이 아직 처리 중일 수 있습니다. 잠시 후 다시 시도해 주세요.",
            de: "Eine frühere Änderung wird möglicherweise noch verarbeitet. Bitte versuche es gleich noch einmal."
        )
    }
}
#endif
