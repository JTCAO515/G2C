#if os(iOS)
import CJMemoryClient
import SwiftUI

enum LioMemoryDeletionRoute: Hashable, Identifiable {
    case memory(Data)
    case history

    var id: Self { self }
}

struct LioMemoryDeletionView: View {
    let host: TypedMemoryContainerHost
    let model: MemoryErasurePresentation
    let route: LioMemoryDeletionRoute
    let language: ShellLanguage
    let onStopped: () -> Void
    @Environment(\.dismiss) private var dismiss
    @Environment(\.scenePhase) private var phase
    @State private var inventoryLoaded = false
    @State private var inventoryLoading = true
    @State private var attemptedCleanup: Set<Data> = []

    private var activeDeletion: Data? {
        guard inventoryLoaded, phase == .active, let original = model.original else { return nil }
        return Data(original.actionID.utf8)
    }

    /// A deletion being prepared or sent, as opposed to a read of one already sent.
    private var sending: Bool { model.state == .preparing || model.state == .submitting }

    private var stoppedDeletion: Data? {
        guard model.knownStopped, !model.state.isBusy else { return nil }
        return activeDeletion
    }

    var body: some View {
        NavigationStack {
            Form {
                if route == .history, model.originals.count > 1 { deletions }
                if inventoryLoading || model.state.isBusy {
                    ProgressView()
                }
                if route != .history, inventoryLoaded, model.canSubmit, let entry = model.entry {
                    Text(entry.text)
                    Text(language.pick(
                        en: "Deleting this memory also clears trip suggestions and unsaved drafts for this account. Your chats and saved trips stay. Other services may still have their own copies.",
                        zh: "删除这条记忆也会清理此账号的行程建议和未保存草稿。聊天和已保存行程会保留，其他服务可能仍保有各自的副本。",
                        fr: "Supprimer cette mémoire efface aussi les suggestions de voyage et brouillons non enregistrés de ce compte. Vos discussions et voyages enregistrés restent. D’autres services peuvent conserver leurs propres copies.",
                        ja: "このメモリを削除すると、このアカウントの旅程提案と未保存の下書きも消去されます。チャットと保存済みの旅程は残ります。外部サービスには独自のコピーが残る場合があります。",
                        ru: "Удаление этой записи памяти также очистит предложения по поездкам и несохранённые черновики для этого аккаунта. Чаты и сохранённые поездки останутся. Другие сервисы могут хранить собственные копии.",
                        es: "Eliminar este recuerdo también borra las sugerencias de viaje y los borradores sin guardar de esta cuenta. Tus chats y viajes guardados permanecen. Otros servicios pueden conservar sus propias copias.",
                        ko: "이 메모리를 삭제하면 이 계정의 여행 제안과 저장되지 않은 초안도 함께 정리됩니다. 대화와 저장된 여행은 유지되며 다른 서비스에는 자체 사본이 남을 수 있습니다.",
                        de: "Das Löschen dieser Erinnerung entfernt auch Reisevorschläge und ungespeicherte Entwürfe dieses Kontos. Deine Chats und gespeicherten Reisen bleiben erhalten. Andere Dienste können eigene Kopien behalten."
                    ))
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
                        perform(model.prepareSubmission(acknowledged: true))
                    }
                    .accessibilityIdentifier("lio.memory.delete.confirm")
                } else if model.original != nil {
                    status
                } else if !inventoryLoading {
                    Text(language.pick(
                        en: "Couldn’t open memory deletion.",
                        zh: "暂时无法打开记忆删除。",
                        fr: "Impossible d’ouvrir la suppression de mémoire.",
                        ja: "メモリ削除画面を開けませんでした。",
                        ru: "Не удалось открыть удаление памяти.",
                        es: "No se pudo abrir la eliminación del recuerdo.",
                        ko: "메모리 삭제 화면을 열 수 없습니다.",
                        de: "Speicherlöschung konnte nicht geöffnet werden."
                    ))
                }
            }
            .navigationTitle(language.pick(
                en: "Delete memory",
                zh: "删除记忆",
                fr: "Supprimer la mémoire",
                ja: "メモリを削除",
                ru: "Удалить память",
                es: "Eliminar recuerdo",
                ko: "메모리 삭제",
                de: "Erinnerung löschen"
            ))
            .navigationBarTitleDisplayMode(.inline)
            .toolbar {
                // #2642: reads never hold the page; a stuck read used to. #2761: only the deletion being sent does,
                // so the page is still open when it stops and clears this device's records for it. The model
                // settles an abandoned send, and the send is bounded by the transport timeout.
                ToolbarItem(placement: .confirmationAction) {
                    Button(language.pick(
                        en: "Done",
                        zh: "完成",
                        fr: "Terminé",
                        ja: "完了",
                        ru: "Готово",
                        es: "Listo",
                        ko: "완료",
                        de: "Fertig"
                    )) { dismiss() }
                        .disabled(sending)
                        .accessibilityIdentifier("lio.memory.deletion.done")
                }
            }
        }
        .interactiveDismissDisabled(sending)
        .task { await loadDeletions() }
        .task(id: activeDeletion) {
            if let activeDeletion { await observeDeletion(activeDeletion) }
        }
        .onChange(of: stoppedDeletion, initial: true) { _, stopped in
            guard let stopped, host.erasurePresentation === model, attemptedCleanup.insert(stopped).inserted else { return }
            if host.localCleanupState != .complete { host.clearErasedLocalContent() }
            onStopped()
        }
    }

    private var deletions: some View {
        Picker(language.pick(
            en: "Memory deletion",
            zh: "记忆删除",
            fr: "Suppression de mémoire",
            ja: "メモリ削除",
            ru: "Удаление памяти",
            es: "Eliminación de recuerdo",
            ko: "메모리 삭제",
            de: "Speicherlöschung"
        ), selection: Binding(
            get: { model.original.map { Data($0.actionID.utf8) } },
            set: { selected in
                guard let original = model.originals.first(where: { Data($0.actionID.utf8) == selected }) else { return }
                model.selectOriginal(actionID: original.actionID)
            }
        )) {
            ForEach(Array(model.originals.enumerated()), id: \.offset) { index, record in
                Text(language.pick(
                    en: "Deletion \(index + 1)",
                    zh: "第 \(index + 1) 次删除",
                    fr: "Suppression \(index + 1)",
                    ja: "削除 \(index + 1)",
                    ru: "Удаление \(index + 1)",
                    es: "Eliminación \(index + 1)",
                    ko: "삭제 \(index + 1)",
                    de: "Löschung \(index + 1)"
                ))
                    .tag(Optional(Data(record.actionID.utf8)))
            }
        }
        .disabled(!inventoryLoaded || model.state.isBusy)
    }

    @ViewBuilder
    private var status: some View {
        if model.knownStopped {
            Text(language.pick(
                en: "Lio has stopped using this memory.",
                zh: "Lio 已停止使用这条记忆。",
                fr: "Lio n’utilise plus cette mémoire.",
                ja: "Lio はこのメモリの使用を停止しました。",
                ru: "Lio больше не использует эту запись памяти.",
                es: "Lio ha dejado de usar este recuerdo.",
                ko: "Lio가 이 메모리 사용을 중단했습니다.",
                de: "Lio verwendet diese Erinnerung nicht mehr."
            ))
            if model.progressIsCurrent && model.progress?.onlineComplete == true {
                Text(language.pick(
                    en: "Online cleanup is complete.",
                    zh: "线上清理已完成。",
                    fr: "Le nettoyage en ligne est terminé.",
                    ja: "オンライン上の削除が完了しました。",
                    ru: "Онлайн-очистка завершена.",
                    es: "La limpieza en línea se completó.",
                    ko: "온라인 정리가 완료되었습니다.",
                    de: "Online-Bereinigung abgeschlossen."
                ))
            } else if model.progressIsCurrent && model.progress?.phase == .inProgress {
                Text(language.pick(
                    en: "Online cleanup is in progress.",
                    zh: "正在清理线上副本。",
                    fr: "Nettoyage en ligne en cours.",
                    ja: "オンライン上のコピーを削除しています。",
                    ru: "Выполняется онлайн-очистка.",
                    es: "Limpieza en línea en curso.",
                    ko: "온라인 사본을 정리하는 중입니다.",
                    de: "Online-Bereinigung läuft."
                ))
            } else {
                Text(language.pick(
                    en: "Online cleanup hasn’t been confirmed as complete.",
                    zh: "暂时无法确认线上清理已完成。",
                    fr: "La fin du nettoyage en ligne n’est pas encore confirmée.",
                    ja: "オンライン削除の完了はまだ確認できていません。",
                    ru: "Завершение онлайн-очистки пока не подтверждено.",
                    es: "Aún no se ha confirmado que la limpieza en línea haya terminado.",
                    ko: "온라인 정리 완료를 아직 확인할 수 없습니다.",
                    de: "Der Abschluss der Online-Bereinigung wurde noch nicht bestätigt."
                ))
            }
            switch host.localCleanupState {
            case .complete:
                Text(language.pick(
                    en: "This device’s records of saving and editing this memory were cleared.",
                    zh: "本机已清理这条记忆的保存和编辑记录。",
                    fr: "Les enregistrements de sauvegarde et modification de cette mémoire sur cet appareil ont été effacés.",
                    ja: "この端末に保存されていたメモリの保存・編集履歴を消去しました。",
                    ru: "Локальные записи о сохранении и изменении этой памяти на устройстве очищены.",
                    es: "Se borraron los registros locales de guardado y edición de este recuerdo.",
                    ko: "이 기기에 남아 있던 메모리 저장 및 편집 기록을 지웠습니다.",
                    de: "Die lokalen Speicher- und Bearbeitungsdaten dieser Erinnerung auf diesem Gerät wurden gelöscht."
                ))
            case .unknown:
                Text(language.pick(
                    en: "This device may still have records of saving or editing this memory.",
                    zh: "本机可能仍保有这条记忆的保存或编辑记录。",
                    fr: "Cet appareil conserve peut-être encore des traces de sauvegarde ou de modification de cette mémoire.",
                    ja: "この端末にこのメモリの保存・編集履歴が残っている可能性があります。",
                    ru: "На этом устройстве ещё могут оставаться записи о сохранении или изменении этой памяти.",
                    es: "Este dispositivo puede conservar aún registros de guardado o edición de este recuerdo.",
                    ko: "이 기기에 이 메모리의 저장 또는 편집 기록이 아직 남아 있을 수 있습니다.",
                    de: "Auf diesem Gerät sind möglicherweise noch Speicher- oder Bearbeitungsdaten dieser Erinnerung vorhanden."
                ))
            case .notChecked, .clearing:
                EmptyView()
            }
            if model.canReconcile {
                Button(language.pick(
                    en: "Continue deleting",
                    zh: "继续删除",
                    fr: "Poursuivre la suppression",
                    ja: "削除を続ける",
                    ru: "Продолжить удаление",
                    es: "Seguir eliminando",
                    ko: "삭제 계속하기",
                    de: "Löschung fortsetzen"
                ), role: .destructive) {
                    perform(model.prepareReconciliation())
                }
            }
        } else {
            Text(language.pick(
                en: "We couldn’t confirm that Lio stopped using this memory yet.",
                zh: "暂时无法确认 Lio 已停止使用这条记忆。",
                fr: "Impossible de confirmer pour l’instant que Lio n’utilise plus cette mémoire.",
                ja: "Lio がこのメモリの使用を停止したかまだ確認できていません。",
                ru: "Пока не удалось подтвердить, что Lio прекратил использовать эту запись памяти.",
                es: "Aún no pudimos confirmar que Lio haya dejado de usar este recuerdo.",
                ko: "Lio가 이 메모리 사용을 중단했는지 아직 확인할 수 없습니다.",
                de: "Wir konnten noch nicht bestätigen, dass Lio diese Erinnerung nicht mehr verwendet."
            ))
        }
    }

    private func loadDeletions() async {
        defer { inventoryLoading = false }
        guard let work = model.prepareOriginals() else { return }
        await model.perform(work)
        guard !Task.isCancelled, host.erasurePresentation === model else { return }
        guard model.state != .recoveryUnavailable else { return }
        let record: MemoryErasureOriginal?
        switch route {
        case .memory(let item):
            record = model.originals.first { Data($0.itemID.utf8) == item }
        case .history:
            record = model.originals.first { !$0.knownStopped } ?? model.originals.first
        }
        if let record { model.selectOriginal(actionID: record.actionID) }
        inventoryLoaded = true
    }

    private func observeDeletion(_ actionID: Data) async {
        while !Task.isCancelled, host.erasurePresentation === model, activeDeletion == actionID {
            if !model.state.isBusy {
                if model.progressIsCurrent, let progress = model.progress,
                   progress.onlineComplete || progress.phase == .blocked || progress.phase == .failed { return }
                if let work = model.prepareQuery() { await model.perform(work) }
            }
            do { try await Task.sleep(for: .seconds(12)) } catch { return }
        }
    }

    private func perform(_ work: MemoryErasurePresentationWork?) {
        guard let work else { return }
        Task { await model.perform(work) }
    }
}
#endif
