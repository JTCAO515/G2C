#if os(iOS)
import SwiftUI
import CJMemoryClient
import CJRunClient

private struct TypedMemorySurfaceLifecycle: ViewModifier {
    let host: TypedMemoryContainerHost
    @Binding var surface: TypedMemorySurface?
    var onBegin: () -> Void = {}
    func body(content: Content) -> some View {
        content.onAppear { onBegin();surface = host.enterSurface() }
            .onDisappear { host.leaveSurface(surface) }
    }
}
private struct TypedMemoryText: View {
    let text: String
    let id: String
    var body: some View {
        RunReadableText(text:text).frame(maxWidth:.infinity,alignment:.leading).accessibilityIdentifier(id)
    }
}
private func typedMemoryLanguage(_ language: ShellLanguage) -> MemoryLanguage {
    switch language {
    case .chinese: .chinese
    case .english, .french, .japanese, .russian, .spanish, .korean, .german: .english
    }
}
private func typedMemoryStatus(_ status: String,_ language: ShellLanguage) -> String {
    switch status {
    case "active":
        switch language {
        case .english: "Active"
        case .chinese: "已启用"
        case .french: "Actif"
        case .japanese: "有効"
        case .russian: "Активно"
        case .spanish: "Activo"
        case .korean: "활성"
        case .german: "Aktiv"
        }
    case "candidate":
        switch language {
        case .english: "Candidate · unconfirmed"
        case .chinese: "候选 · 待确认"
        case .french: "Proposition · à confirmer"
        case .japanese: "候補・未確認"
        case .russian: "Черновик · не подтверждено"
        case .spanish: "Propuesta · sin confirmar"
        case .korean: "후보 · 미확인"
        case .german: "Vorschlag · unbestätigt"
        }
    case "disabled":
        switch language {
        case .english: "Disabled"
        case .chinese: "已停用"
        case .french: "Désactivé"
        case .japanese: "停止中"
        case .russian: "Отключено"
        case .spanish: "Desactivado"
        case .korean: "비활성화됨"
        case .german: "Deaktiviert"
        }
    case "withdrawn":
        switch language {
        case .english: "Stopped using · history retained"
        case .chinese: "已停止使用 · 历史保留"
        case .french: "Utilisation arrêtée · historique conservé"
        case .japanese: "使用停止・履歴保持"
        case .russian: "Остановлено · история сохранена"
        case .spanish: "En pausa definitiva · historial conservado"
        case .korean: "사용 중지됨 · 기록 유지"
        case .german: "Nutzung beendet · Verlauf erhalten"
        }
    default:
        switch language {
        case .english: "Unknown"
        case .chinese: "未知"
        case .french: "Inconnu"
        case .japanese: "不明"
        case .russian: "Неизвестно"
        case .spanish: "Desconocido"
        case .korean: "알 수 없음"
        case .german: "Unbekannt"
        }
    }
}
private func typedMemoryScope(_ scope: TypedMemoryScope,_ language: ShellLanguage) -> String {
    switch scope {
    case .longTerm:
        return switch language {
        case .english: "Long-term memory"
        case .chinese: "长期记忆"
        case .french: "Mémoire à long terme"
        case .japanese: "長期記憶"
        case .russian: "Долгосрочная память"
        case .spanish: "Memoria a largo plazo"
        case .korean: "장기 기억"
        case .german: "Langzeiterinnerung"
        }
    case .legacyConversation(let id):
        let prefix = switch language {
        case .english: "Original conversation only: "
        case .chinese: "仅原会话："
        case .french: "Conversation d’origine uniquement : "
        case .japanese: "元の会話のみ："
        case .russian: "Только исходный диалог: "
        case .spanish: "Solo conversación original: "
        case .korean: "원래 대화에만 적용: "
        case .german: "Nur ursprünglicher Chat: "
        }
        return prefix + id
    case .travel(let travel):
        let travelPrefix = switch language {
        case .english: "Travel: "
        case .chinese: "旅行："
        case .french: "Voyage : "
        case .japanese: "旅行："
        case .russian: "Поездка: "
        case .spanish: "Viaje: "
        case .korean: "여행: "
        case .german: "Reise: "
        }
        let versionPrefix = switch language {
        case .english: "version "
        case .chinese: "版本 "
        case .french: "version "
        case .japanese: "バージョン "
        case .russian: "версия "
        case .spanish: "versión "
        case .korean: "버전 "
        case .german: "Version "
        }
        return travelPrefix + travel.id + " · " + versionPrefix + String(travel.expectedVersion)
    }
}
private func typedMemoryKind(_ kind: String,_ language: ShellLanguage) -> String {
    switch kind {
    case "fact": MemoryGroup.facts.title(language)
    case "experience": MemoryGroup.experiences.title(language)
    case "preference": MemoryGroup.preferences.title(language)
    case "inference":
        switch language {
        case .english: "Inference · unconfirmed"
        case .chinese: "推断 · 待确认"
        case .french: "Déduction · à confirmer"
        case .japanese: "推定・未確認"
        case .russian: "Вывод · не подтверждено"
        case .spanish: "Inferencia · sin confirmar"
        case .korean: "추론 · 미확인"
        case .german: "Ableitung · unbestätigt"
        }
    default:
        switch language {
        case .english: "Unknown kind"
        case .chinese: "未知类型"
        case .french: "Type inconnu"
        case .japanese: "不明な種類"
        case .russian: "Неизвестный тип"
        case .spanish: "Tipo desconocido"
        case .korean: "알 수 없는 유형"
        case .german: "Unbekannte Art"
        }
    }
}
private func tm(_ language: ShellLanguage, _ en: String, _ zh: String, fr: String, ja: String, ru: String, es: String, ko: String, de: String? = nil) -> String {
    switch language {
    case .english: en
    case .chinese: zh
    case .french: fr
    case .japanese: ja
    case .russian: ru
    case .spanish: es
    case .korean: ko
    case .german: de ?? tmGerman[en] ?? en
    }
}
private let tmGerman: [String: String] = [
    "Read saved memories": "Gespeicherte Erinnerungen laden",
    "Read memories to see their current status.": "Lade Erinnerungen, um ihren aktuellen Stand zu sehen.",
    "Reading…": "Wird geladen…",
    "Memories could not be read. No empty or successful result is assumed.": "Erinnerungen konnten nicht geladen werden. Es wird weder ein leeres noch ein erfolgreiches Ergebnis angenommen.",
    "No memories found.": "Keine Erinnerungen gefunden.",
    "Grouped from the pages read so far. These are not account-wide totals; read the next page to continue.": "Gruppiert nach den bisher geladenen Seiten. Keine Gesamtsumme für das Konto; lade die nächste Seite zum Fortfahren.",
    "No entries of this kind in the pages read so far.": "Keine Einträge dieser Art auf den bisher geladenen Seiten.",
    "Read next page": "Nächste Seite laden",
    "Saved memories": "Gespeicherte Erinnerungen",
    "Questions are optional. Browsing and skipping save nothing; review the exact subject, field and scope before each submission.": "Fragen sind optional. Durchsehen oder Überspringen speichert nichts; prüfe Thema, Feld und Geltungsbereich vor jedem Absenden.",
    "Next question (optional)": "Nächste Frage (optional)",
    "Skip for now and chat": "Überspringen und chatten",
    "If saving is unknown, check its original operation. Skipping does not cancel or resend it.": "Wenn der Speicherstatus unklar ist, prüfe den ursprünglichen Vorgang. Überspringen bricht ihn nicht ab und sendet ihn nicht erneut.",
    "No subject or scope is available for saving.": "Kein Thema oder Geltungsbereich zum Speichern verfügbar.",
    "Subject and scope": "Thema und Geltungsbereich",
    "Choose explicitly": "Ausdrücklich auswählen",
    "Choose travel context": "Reisebezug wählen",
    "Memory": "Erinnerung",
    "Approximate time; state if unknown": "Ungefährer Zeitraum; falls unklar angeben",
    "Only the subject, field and scope you review will be submitted. Inference remains an unconfirmed candidate.": "Nur das geprüfte Thema, Feld und der Bereich werden gesendet. Ableitungen bleiben unbestätigt.",
    "Review before saving": "Vor dem Speichern prüfen",
    "The input, selected context or earlier originals could not be verified. Nothing new was submitted.": "Eingabe, Auswahl oder frühere Vorgänge konnten nicht geprüft werden. Nichts Neues wurde gesendet.",
    "Confirm save": "Speichern bestätigen",
    "Review exact input": "Genaue Eingabe prüfen",
    "Previous operations": "Frühere Vorgänge",
    "Add memory": "Erinnerung hinzufügen",
    "Optional questions": "Optionale Fragen",
    "Done": "Fertig",
    "Read current detail": "Aktuelles Detail laden",
    "Read the current record before reviewing a change.": "Lade zuerst den aktuellen Eintrag, bevor du eine Änderung prüfst.",
    "Current detail unavailable.": "Aktuelles Detail nicht verfügbar.",
    "Source: ": "Quelle: ",
    "Recorded: ": "Erfasst: ",
    "Item version: ": "Eintragsversion: ",
    "The original conversation scope is retained. Editing that scope is unavailable in this entry.": "Der ursprüngliche Chat-Bereich bleibt erhalten und kann hier nicht bearbeitet werden.",
    "Replacement text": "Neuer Text",
    "Verify travel context": "Reisebezug prüfen",
    "Review text change": "Textänderung prüfen",
    "Review pause": "Pause prüfen",
    "Review resume": "Fortsetzen prüfen",
    "Review stop using": "Nutzungsende prüfen",
    "Delete this whole memory": "Diese Erinnerung vollständig löschen",
    "Memory not found.": "Erinnerung nicht gefunden.",
    "A current record, matching travel or earlier original still needs verification. No new action was submitted.": "Aktueller Eintrag, passende Reise oder früherer Vorgang muss noch geprüft werden. Keine neue Aktion gesendet.",
    "Travel version for this action: ": "Reiseversion für diese Aktion: ",
    "Item/source versions: ": "Eintrags-/Quellversionen: ",
    "Only this original action is submitted. Stopping use retains history and sources.": "Nur diese Aktion wird gesendet. Beim Beenden der Nutzung bleiben Verlauf und Quellen erhalten.",
    "Confirm this action": "Diese Aktion bestätigen",
    "Review change": "Änderung prüfen",
    "Pause": "Pausieren",
    "Resume": "Fortsetzen",
    "Edit text": "Text bearbeiten",
    "Stop using": "Nicht mehr verwenden",
    "Deletion is unavailable in this account session. Nothing was submitted.": "Löschen ist in dieser Sitzung nicht verfügbar. Nichts wurde gesendet.",
    "This device's item copies have not been cleared or verified.": "Lokale Kopien dieses Eintrags wurden auf diesem Gerät noch nicht gelöscht oder geprüft.",
    "Clearing and verifying this device's matching item journals…": "Lokale Protokolle dieses Eintrags werden gelöscht und geprüft…",
    "Matching memory save/edit journals on this device were physically cleared and verified.": "Zugehörige lokale Speicher- und Bearbeitungsprotokolle wurden gelöscht und geprüft.",
    "This device's cleanup is unconfirmed. Keep the original deletion and explicitly check again.": "Die lokale Bereinigung ist unbestätigt. Behalte die Löschung bei und prüfe erneut.",
    "Checking the original action…": "Ursprüngliche Aktion wird geprüft…",
    "Result unknown. Read the original action; do not resend.": "Ergebnis unklar. Prüfe die ursprüngliche Aktion und sende sie nicht erneut.",
    "Original receipt not observed. This does not permit resubmission.": "Keine ursprüngliche Bestätigung gefunden. Ein erneutes Senden ist dadurch nicht erlaubt.",
    "The original action was rejected. Read current detail before reviewing another action.": "Die ursprüngliche Aktion wurde abgelehnt. Lade zuerst das aktuelle Detail.",
    "Query the earlier original first. No new action was submitted.": "Prüfe zuerst den früheren Vorgang. Keine neue Aktion wurde gesendet.",
    "Earlier receipt not observed; keep the original action.": "Frühere Bestätigung nicht gefunden; behalte die ursprüngliche Aktion bei.",
    "The earlier original was rejected; it is never resent here.": "Der frühere Vorgang wurde abgelehnt und wird hier nicht erneut gesendet.",
    "Original receipt verified: ": "Ursprüngliche Bestätigung geprüft: ",
    ". Read current detail to verify current use.": ". Lade das aktuelle Detail, um die Nutzung zu prüfen.",
    "Read original journals": "Ursprüngliche Protokolle laden",
    "Earlier originals need verification before any new save.": "Frühere Vorgänge müssen vor jedem neuen Speichern geprüft werden.",
    "Earlier journals cannot be verified; new writes remain unavailable.": "Frühere Protokolle können nicht geprüft werden; neues Speichern bleibt deaktiviert.",
    "Earlier journal outcomes are reconciled. New actions still require current authorization.": "Frühere Protokollergebnisse sind geklärt. Neue Aktionen erfordern weiterhin eine aktuelle Freigabe.",
    "Earlier-format recovery is not connected.": "Wiederherstellung des früheren Formats ist nicht verbunden.",
    "Current save originals": "Aktuelle Speichervorgänge",
    "Current lifecycle originals": "Aktuelle Verwaltungsvorgänge",
    "Earlier save originals": "Frühere Speichervorgänge",
    "Earlier lifecycle originals": "Frühere Verwaltungsvorgänge",
    "Original: ": "Ursprünglicher Vorgang: ",
    "Original action: ": "Ursprüngliche Aktion: ",
    "This journal could not be read. Other originals can still be queried.": "Dieses Protokoll konnte nicht gelesen werden. Andere Vorgänge bleiben abrufbar.",
    "No original operations found in this journal.": "Keine ursprünglichen Vorgänge in diesem Protokoll gefunden.",
    "Query original: ": "Vorgang prüfen: ",
]
private struct TypedMemoryButton: View {
    let title: String
    let id: String
    let enabled: Bool
    let action: () -> Void
    var body: some View {
        Button(action:action) {
            RunReadableText(text:title).frame(maxWidth:.infinity,minHeight:44,alignment:.leading).contentShape(Rectangle())
        }.buttonStyle(ShellReadableButtonStyle()).disabled(!enabled).accessibilityIdentifier(id)
    }
}

struct TypedMemoryItems: View {
    let host: TypedMemoryContainerHost
    @Bindable var shell: ShellState
    @State private var surface: TypedMemorySurface?
    private var language: ShellLanguage { shell.language }
    var body: some View {
        List {
            TypedMemoryButton(
                title: tm(language, "Read saved memories", "读取已保存记忆",
                          fr: "Lire les mémoires enregistrées", ja: "保存済みの記憶を読み込む",
                          ru: "Загрузить сохранённую память", es: "Leer recuerdos guardados", ko: "저장된 기억 불러오기"),
                id: "memory2.items.read", enabled: surface != nil && !host.busy
            ) {
                let captured = surface;Task { await host.loadItems(surface:captured) }
            }
            switch host.items {
            case .unconfigured:
                TypedMemoryText(
                    text: tm(language, "Read memories to see their current status.", "请读取记忆以查看当前状态。",
                             fr: "Lisez vos mémoires pour voir leur état actuel.", ja: "現在の状態を見るには記憶を読み込んでください。",
                             ru: "Загрузите память, чтобы увидеть текущий статус.", es: "Lee los recuerdos para ver su estado actual.",
                             ko: "현재 상태를 보려면 기억을 불러오세요."),
                    id: "memory2.items.status")
            case .loading:
                ProgressView(tm(language, "Reading…", "正在读取…", fr: "Lecture…", ja: "読み込み中…",
                                ru: "Чтение…", es: "Leyendo…", ko: "불러오는 중…"))
            case .failed:
                TypedMemoryText(
                    text: tm(language, "Memories could not be read. No empty or successful result is assumed.", "无法读取记忆，不能据此视为空列表或读取成功。",
                             fr: "Impossible de lire les mémoires. Aucun résultat vide ou réussi n’est supposé.",
                             ja: "記憶を読み込めませんでした。空または成功とはみなされません。",
                             ru: "Не удалось прочитать память. Пустой или успешный результат не предполагается.",
                             es: "No se pudieron leer los recuerdos. No se asume una lista vacía ni éxito.",
                             ko: "기억을 불러오지 못했습니다. 비어 있거나 성공한 것으로 간주하지 않습니다."),
                    id: "memory2.items.status")
            case .loaded(let rows):
                if rows.isEmpty {
                    TypedMemoryText(
                        text: tm(language, "No memories found.", "暂无记忆。", fr: "Aucune mémoire trouvée.",
                                 ja: "記憶は見つかりませんでした。", ru: "Записи не найдены.",
                                 es: "No se encontraron recuerdos.", ko: "저장된 기억이 없습니다."),
                        id: "memory2.items.status")
                }
                TypedMemoryText(
                    text: tm(language, "Grouped from the pages read so far. These are not account-wide totals; read the next page to continue.",
                             "按已读取页面分类，不代表账号全量统计；可继续读取下一页。",
                             fr: "Regroupé selon les pages lues jusqu’ici. Ce ne sont pas des totaux globaux ; lisez la page suivante pour continuer.",
                             ja: "読み込んだページをもとに分類しています。アカウント全体の総数ではありません。続けるには次のページを読み込んでください。",
                             ru: "Сгруппировано по прочитанным страницам. Это не итог по всему аккаунту; загрузите следующую страницу.",
                             es: "Agrupado según las páginas leídas hasta ahora. No es el total de la cuenta; lee la página siguiente para continuar.",
                             ko: "지금까지 불러온 페이지 기준으로 분류되었습니다. 계정 전체 합계가 아니며 계속하려면 다음 페이지를 불러오세요."),
                    id: "memory2.items.coverage")
                ForEach(["fact","experience","preference","inference"],id:\.self) { kind in
                  Section {
                    let indices = rows.indices.filter { rows[$0].item.value.command.kind.rawValue == kind }
                    if indices.isEmpty {
                        TypedMemoryText(
                            text: tm(language, "No entries of this kind in the pages read so far.", "已读取页面中未见此类条目。",
                                     fr: "Aucune entrée de ce type dans les pages lues jusqu’ici.",
                                     ja: "読み込んだページにこの種類の項目はありません。",
                                     ru: "На прочитанных страницах нет записей этого типа.",
                                     es: "No hay entradas de este tipo en las páginas leídas hasta ahora.",
                                     ko: "불러온 페이지에 이 유형의 항목이 없습니다."),
                            id: "memory2.group.empty."+kind)
                    }
                    ForEach(indices,id:\.self) { index in
                    let read = rows[index],item = read.item.value
                    Button {
                        guard let route = host.detailRoute(for:read,surface:surface) else { return }
                        shell.memoryPath.append(route)
                    } label: {
                        VStack(alignment:.leading,spacing:6) {
                            TypedMemoryText(text:item.command.text,id:"memory2.item.text." + item.command.item_id)
                            TypedMemoryText(text:item.command.subject + " · " + item.command.slot + " · " + typedMemoryStatus(item.status.rawValue,language),id:"memory2.item.status." + item.command.item_id)
                            TypedMemoryText(text:typedMemoryScope(read.item.scope,language),id:"memory2.item.scope." + item.command.item_id)
                        }.frame(minHeight:44).contentShape(Rectangle())
                    }.buttonStyle(ShellReadableButtonStyle()).disabled(host.busy)
                        .accessibilityLabel(rowLabel(read))
                        .accessibilityIdentifier("memory2.item." + item.command.item_id)
                    }
                  } header: { RunReadableText(text:typedMemoryKind(kind,language),style:.headline).accessibilityAddTraits(.isHeader).textCase(nil) }
                }
            }
            if host.hasMore {
                TypedMemoryButton(
                    title: tm(language, "Read next page", "读取下一页", fr: "Lire la page suivante", ja: "次のページを読み込む",
                              ru: "Загрузить следующую страницу", es: "Leer página siguiente", ko: "다음 페이지 불러오기"),
                    id: "memory2.items.next", enabled: !host.busy
                ) {
                    let captured = surface;Task { await host.loadItems(surface:captured,more:true) }
                }
            }
        }.navigationTitle(tm(language, "Saved memories", "已保存记忆", fr: "Mémoires enregistrées", ja: "保存済みの記憶",
                             ru: "Сохранённая память", es: "Recuerdos guardados", ko: "저장된 기억"))
            .navigationBarTitleDisplayMode(.inline)
            .modifier(TypedMemorySurfaceLifecycle(host:host,surface:$surface))
    }
    private func rowLabel(_ read: TypedMemoryRead) -> String {
        let item = read.item.value
        return [item.command.text,typedMemoryKind(item.command.kind.rawValue,language),
                item.command.subject,item.command.slot,typedMemoryStatus(item.status.rawValue,language),
                typedMemoryScope(read.item.scope,language)].joined(separator:" · ")
    }
}

struct TypedMemoryQuestionControls {
    let progress, prompt: String
    let next, skip: () -> Void
}

struct TypedMemoryManual: View {
    let host: TypedMemoryContainerHost
    let language: ShellLanguage
    var allowedOptionIDs: Set<UUID>? = nil
    var questionControls: TypedMemoryQuestionControls? = nil
    @State private var surface: TypedMemorySurface?
    @State private var optionID: UUID?
    @State private var text = ""
    @State private var occurredAt = ""
    @State private var review: TypedMemorySaveWork?
    @State private var reviewFailed = false
    private enum Input: Hashable { case text,time }
    @FocusState private var focusedInput: Input?
    private var options: [TypedMemoryManualOption] { host.options.filter { allowedOptionIDs?.contains($0.id) ?? true } }
    var body: some View {
        Form {
            if let questionControls {
                Section {
                    TypedMemoryText(text:questionControls.progress,id:"memory2.collection.progress")
                    TypedMemoryText(text:questionControls.prompt,id:"memory2.collection.question")
                    TypedMemoryText(
                        text: tm(language, "Questions are optional. Browsing and skipping save nothing; review the exact subject, field and scope before each submission.",
                                 "这些问题均可跳过，浏览和跳过不会保存；每次提交前须核对对象、字段及范围。",
                                 fr: "Ces questions sont facultatives. Parcourir ou passer n’enregistre rien ; vérifiez le sujet, le champ et la portée avant chaque envoi.",
                                 ja: "質問はすべて任意です。閲覧やスキップでは保存されません。送信前に必ず対象・項目・範囲を確認してください。",
                                 ru: "Вопросы необязательны. Просмотр и пропуск ничего не сохраняют; проверяйте объект, поле и область перед отправкой.",
                                 es: "Las preguntas son opcionales. Explorar o saltar no guarda nada; revisa el sujeto, el campo y el alcance antes de enviar.",
                                 ko: "질문은 모두 선택 사항입니다. 탐색하거나 건너뛰면 저장되지 않으며, 제출 전에 대상·항목·범위를 확인하세요."),
                        id: "memory2.collection.disclosure")
                    TypedMemoryButton(
                        title: tm(language, "Next question (optional)", "继续下一问（可跳过）",
                                  fr: "Question suivante (facultatif)", ja: "次の質問（スキップ可）",
                                  ru: "Следующий вопрос (необязательно)", es: "Siguiente pregunta (opcional)", ko: "다음 질문 (선택)"),
                        id: "memory2.collection.next", enabled: !host.busy, action: questionControls.next)
                    TypedMemoryButton(
                        title: tm(language, "Skip for now and chat", "暂时跳过，开始聊天",
                                  fr: "Passer et discuter", ja: "今はスキップしてチャット",
                                  ru: "Пропустить и перейти в чат", es: "Omitir y chatear", ko: "나중에 하기 및 채팅 시작"),
                        id: "memory2.collection.skip", enabled: true, action: questionControls.skip)
                    TypedMemoryText(
                        text: tm(language, "If saving is unknown, check its original operation. Skipping does not cancel or resend it.",
                                 "保存结果未知时请核对原操作；跳过不会取消或重发。",
                                 fr: "Si l’enregistrement est inconnu, vérifiez l’opération d’origine. Passer ne l’annule ni ne la renvoie.",
                                 ja: "保存結果が不明な場合は元の操作を確認してください。スキップしても取り消しや再送はされません。",
                                 ru: "Если статус сохранения неизвестен, проверьте исходную операцию. Пропуск не отменяет и не повторяет её.",
                                 es: "Si el estado del guardado es desconocido, revisa la operación original. Omitir no la cancela ni la reenvía.",
                                 ko: "저장 결과를 알 수 없으면 원래 작업을 확인하세요. 건너뛰어도 취소되거나 재전송되지 않습니다."),
                        id: "memory2.collection.recovery")
                }
            }
            Section {
                if options.isEmpty {
                    TypedMemoryText(
                        text: tm(language, "No subject or scope is available for saving.", "当前没有可保存的对象或范围。",
                                 fr: "Aucun sujet ni portée disponible pour enregistrer.",
                                 ja: "保存できる対象または範囲がありません。",
                                 ru: "Нет доступного объекта или области для сохранения.",
                                 es: "No hay sujeto ni alcance disponible para guardar.",
                                 ko: "저장할 수 있는 대상이나 범위가 없습니다."),
                        id: "memory2.manual.unavailable")
                }
                Picker(tm(language, "Subject and scope", "对象与范围", fr: "Sujet et portée", ja: "対象と範囲",
                          ru: "Объект и область", es: "Sujeto y alcance", ko: "대상 및 범위"), selection: $optionID) {
                    Text(tm(language, "Choose explicitly", "请明确选择", fr: "Choisir explicitement", ja: "明示的に選択",
                            ru: "Выберите явно", es: "Elige explícitamente", ko: "직접 선택")).tag(UUID?.none)
                    ForEach(options) { option in Text(option.label).tag(Optional(option.id)) }
                }.accessibilityIdentifier("memory2.manual.option")
                if let travel = host.travelSelection {
                    NavigationLink { TravelSelectionView(model:travel,language:language) } label: {
                        RunReadableText(text: tm(language, "Choose travel context", "选择旅行上下文",
                                                 fr: "Choisir le contexte de voyage", ja: "旅行コンテキストを選択",
                                                 ru: "Выбрать контекст поездки", es: "Elegir contexto del viaje", ko: "여행 맥락 선택"))
                    }.accessibilityIdentifier("memory2.manual.travel")
                }
                TextField(tm(language, "Memory", "记忆内容", fr: "Contenu", ja: "記憶の内容",
                             ru: "Текст памяти", es: "Recuerdo", ko: "기억 내용"), text: $text, axis: .vertical)
                    .textFieldStyle(.roundedBorder).focused($focusedInput,equals:.text).frame(minHeight:44)
                    .contentShape(Rectangle()).onTapGesture { focusedInput = .text }.accessibilityIdentifier("memory2.manual.text")
                TextField(tm(language, "Approximate time; state if unknown", "大致时间；不清楚请明确说明",
                             fr: "Date approximative ; indiquez si inconnue", ja: "おおよその時期（不明なら明記）",
                             ru: "Примерное время; укажите, если неизвестно", es: "Fecha aproximada; indica si se desconoce",
                             ko: "대략적인 시기(모르면 명시)"), text: $occurredAt)
                    .focused($focusedInput,equals:.time).submitLabel(.done).onSubmit { focusedInput = nil }
                    .textFieldStyle(.roundedBorder).frame(minHeight:44).contentShape(Rectangle())
                    .onTapGesture { focusedInput = .time }.accessibilityIdentifier("memory2.manual.time")
                TypedMemoryText(
                    text: tm(language, "Only the subject, field and scope you review will be submitted. Inference remains an unconfirmed candidate.",
                             "只提交你核对的对象、字段和范围；推断保持待确认候选。",
                             fr: "Seuls le sujet, le champ et la portée vérifiés sont envoyés. Les déductions restent à confirmer.",
                             ja: "確認した対象・項目・範囲のみ送信されます。推定は未確認のままです。",
                             ru: "Отправляются только проверенные объект, поле и область. Выводы остаются неподтверждёнными.",
                             es: "Solo se enviarán el sujeto, campo y alcance revisados. La inferencia sigue sin confirmar.",
                             ko: "확인한 대상·항목·범위만 제출됩니다. 추론은 미확인 후보로 남습니다."),
                    id: "memory2.manual.disclosure")
                TypedMemoryButton(
                    title: tm(language, "Review before saving", "保存前核对", fr: "Vérifier avant d’enregistrer",
                              ja: "保存前に確認", ru: "Проверить перед сохранением", es: "Revisar antes de guardar", ko: "저장 전 확인"),
                    id: "memory2.manual.review", enabled: surface != nil && !host.busy && optionID != nil && !text.isEmpty && !occurredAt.isEmpty
                ) {
                    do {
                        focusedInput = nil
                        guard let optionID else { return }
                        review = try host.prepareSave(optionID:optionID,text:text,occurredAt:occurredAt,surface:surface);reviewFailed = false
                    } catch { review = nil;reviewFailed = true }
                }
                if reviewFailed {
                    TypedMemoryText(
                        text: tm(language, "The input, selected context or earlier originals could not be verified. Nothing new was submitted.",
                                 "无法核实输入、所选上下文或此前原操作；本次尚未新增提交。",
                                 fr: "Impossible de vérifier la saisie, le contexte ou les opérations précédentes. Rien n’a été envoyé.",
                                 ja: "入力・選択したコンテキスト・過去の操作を確認できませんでした。新しい送信は行われていません。",
                                 ru: "Не удалось проверить ввод, контекст или прежние операции. Новая отправка не выполнена.",
                                 es: "No se pudo verificar la entrada, el contexto o las operaciones anteriores. No se envió nada nuevo.",
                                 ko: "입력 내용, 선택한 맥락 또는 이전 작업을 확인하지 못했습니다. 새로 제출되지 않았습니다."),
                        id: "memory2.manual.error")
                }
            }
            if let reviewed = review {
                let original = reviewed.original
                Section {
                    TypedMemoryText(text:original.text,id:"memory2.review.text")
                    TypedMemoryText(text:original.subject + " · " + original.slot + " · " + typedMemoryKind(original.kind.rawValue,language),id:"memory2.review.subject")
                    TypedMemoryText(text:original.occurredAt,id:"memory2.review.time")
                    TypedMemoryText(text:typedMemoryScope(original.travelContext.map(TypedMemoryScope.travel) ?? .longTerm,language),id:"memory2.review.scope")
                    TypedMemoryButton(
                        title: tm(language, "Confirm save", "确认保存", fr: "Confirmer l’enregistrement", ja: "保存を確定",
                                  ru: "Подтвердить сохранение", es: "Confirmar guardado", ko: "저장 확인"),
                        id: "memory2.manual.confirm", enabled: !host.busy
                    ) {
                        guard let captured = review else { return };review = nil
                        Task { await host.performSave(captured) }
                    }
                } header: {
                    RunReadableText(text: tm(language, "Review exact input", "核对本次原输入", fr: "Vérifier la saisie exacte",
                                             ja: "入力内容を確認", ru: "Проверьте точный ввод", es: "Revisar entrada exacta", ko: "입력 내용 확인"),
                                    style: .headline).accessibilityAddTraits(.isHeader).textCase(nil)
                }
            }
            TypedMemorySaveOutcome(host:host,surface:surface,language:language)
            NavigationLink { TypedMemoryOriginals(host:host,language:language) } label: {
                RunReadableText(text: tm(language, "Previous operations", "此前的原操作", fr: "Opérations précédentes",
                                         ja: "これまでの操作", ru: "Предыдущие операции", es: "Operaciones anteriores", ko: "이전 작업"))
            }.accessibilityIdentifier("memory2.originals.open")
        }.navigationTitle(questionControls == nil
                          ? tm(language, "Add memory", "新增记忆", fr: "Ajouter une mémoire", ja: "記憶を追加",
                               ru: "Добавить память", es: "Añadir recuerdo", ko: "기억 추가")
                          : tm(language, "Optional questions", "可选问题", fr: "Questions facultatives", ja: "任意の質問",
                               ru: "Необязательные вопросы", es: "Preguntas opcionales", ko: "선택 질문"))
            .scrollDismissesKeyboard(.interactively)
            .toolbar { ToolbarItemGroup(placement:.keyboard) {
                Spacer()
                Button(tm(language, "Done", "完成", fr: "Terminé", ja: "完了", ru: "Готово", es: "Listo", ko: "완료")) { focusedInput = nil }
            } }
            .onChange(of:text) { _,_ in review = nil }.onChange(of:occurredAt) { _,_ in review = nil }.onChange(of:optionID) { _,_ in review = nil }
            .modifier(TypedMemorySurfaceLifecycle(host:host,surface:$surface,onBegin:{ focusedInput = nil;review = nil;reviewFailed = false }))
    }
}

struct TypedMemoryDetail: View {
    let host: TypedMemoryContainerHost
    let itemID: String
    let language: ShellLanguage
    @State private var surface: TypedMemorySurface?
    @State private var replacement = ""
    @State private var review: TypedMemoryManagementWork?
    @State private var reviewFailed = false
    @State private var showErasure = false
    @FocusState private var editFocused: Bool
    var body: some View {
        Form {
            TypedMemoryButton(
                title: tm(language, "Read current detail", "读取当前详情", fr: "Lire le détail actuel", ja: "現在の詳細を読み込む",
                          ru: "Загрузить текущие данные", es: "Leer detalle actual", ko: "현재 상세 불러오기"),
                id: "memory2.detail.read", enabled: surface != nil && !host.busy
            ) {
                review = nil;let captured = surface;Task { await host.loadDetail(itemID:itemID,surface:captured) }
            }
            switch host.detail {
            case .unconfigured:
                TypedMemoryText(
                    text: tm(language, "Read the current record before reviewing a change.", "请先读取当前记录，再核对修改。",
                             fr: "Lisez l’entrée actuelle avant de vérifier une modification.",
                             ja: "変更を確認する前に現在の記録を読み込んでください。",
                             ru: "Сначала загрузите текущую запись, затем проверьте изменение.",
                             es: "Lee el registro actual antes de revisar un cambio.",
                             ko: "변경을 확인하기 전에 현재 기록을 먼저 불러오세요."),
                    id: "memory2.detail.state")
            case .loading:
                ProgressView(tm(language, "Reading…", "正在读取…", fr: "Lecture…", ja: "読み込み中…",
                                ru: "Чтение…", es: "Leyendo…", ko: "불러오는 중…"))
            case .failed:
                TypedMemoryText(
                    text: tm(language, "Current detail unavailable.", "当前详情不可用。", fr: "Détail actuel indisponible.",
                             ja: "現在の詳細を表示できません。", ru: "Текущие данные недоступны.",
                             es: "Detalle actual no disponible.", ko: "현재 상세 정보를 볼 수 없습니다."),
                    id: "memory2.detail.state")
            case .loaded(let value):
                if let read = value {
                    let item = read.item.value,c = item.command,status = item.status.rawValue
                    Section {
                        TypedMemoryText(text:c.text,id:"memory2.detail.text")
                        TypedMemoryText(text:typedMemoryStatus(status,language),id:"memory2.detail.status")
                        TypedMemoryText(text:c.subject + " · " + c.slot + " · " + typedMemoryKind(c.kind.rawValue,language),id:"memory2.detail.subject")
                        TypedMemoryText(text:typedMemoryScope(read.item.scope,language),id:"memory2.detail.scope")
                        TypedMemoryText(text:c.occurred_at,id:"memory2.detail.time")
                        TypedMemoryText(text:tm(language, "Source: ", "来源：", fr: "Source : ", ja: "出典：", ru: "Источник: ", es: "Fuente: ", ko: "출처: ") + c.source_id + " · " + String(c.source_version),id:"memory2.detail.source")
                        TypedMemoryText(text:tm(language, "Recorded: ", "记录时间：", fr: "Enregistré : ", ja: "記録日時：", ru: "Записано: ", es: "Registrado: ", ko: "기록 시각: ") + item.recorded_at.ISO8601Format(),id:"memory2.detail.recorded")
                        TypedMemoryText(text:tm(language, "Item version: ", "条目版本：", fr: "Version de l’entrée : ", ja: "項目バージョン：", ru: "Версия записи: ", es: "Versión del elemento: ", ko: "항목 버전: ") + String(item.version),id:"memory2.detail.version")
                    }
                    if status == "active" || status == "disabled" {
                        Section {
                            if case .legacyConversation = read.item.scope {
                                TypedMemoryText(
                                    text: tm(language, "The original conversation scope is retained. Editing that scope is unavailable in this entry.",
                                             "原会话范围保持；当前入口不支持编辑该范围。",
                                             fr: "La portée de la conversation d’origine est conservée. Sa modification n’est pas disponible ici.",
                                             ja: "元の会話の範囲は維持されます。ここからは編集できません。",
                                             ru: "Область исходного диалога сохраняется. Её изменение здесь недоступно.",
                                             es: "Se conserva el alcance de la conversación original. No se puede editar desde aquí.",
                                             ko: "원래 대화 범위는 유지됩니다. 이 화면에서는 해당 범위를 편집할 수 없습니다."),
                                    id: "memory2.detail.legacy")
                            } else {
                                TextField(tm(language, "Replacement text", "新的原文", fr: "Nouveau texte", ja: "新しいテキスト",
                                             ru: "Новый текст", es: "Texto nuevo", ko: "새 텍스트"), text: $replacement, axis: .vertical)
                                    .textFieldStyle(.roundedBorder).focused($editFocused).frame(minHeight:44).contentShape(Rectangle())
                                    .onTapGesture { editFocused = true }.accessibilityIdentifier("memory2.edit.text")
                                if let travel = host.travelSelection {
                                    NavigationLink { TravelSelectionView(model:travel,language:language) } label: {
                                        RunReadableText(text: tm(language, "Verify travel context", "核实旅行上下文",
                                                                 fr: "Vérifier le contexte de voyage", ja: "旅行コンテキストを確認",
                                                                 ru: "Проверить контекст поездки", es: "Verificar contexto del viaje", ko: "여행 맥락 확인"))
                                            .frame(maxWidth:.infinity,minHeight:44,alignment:.leading).foregroundStyle(.primary)
                                    }
                                }
                                reviewButton(.edit, title: tm(language, "Review text change", "核对文字修改",
                                                              fr: "Vérifier la modification", ja: "テキスト変更を確認",
                                                              ru: "Проверить правку текста", es: "Revisar cambio de texto", ko: "텍스트 변경 확인"),
                                             enabled: !replacement.isEmpty)
                            }
                            if status == "active" {
                                reviewButton(.pause, title: tm(language, "Review pause", "核对暂停", fr: "Vérifier la pause",
                                                               ja: "一時停止を確認", ru: "Проверить паузу", es: "Revisar pausa", ko: "일시중지 확인"))
                            } else {
                                reviewButton(.resume, title: tm(language, "Review resume", "核对恢复", fr: "Vérifier la reprise",
                                                                ja: "再開を確認", ru: "Проверить возобновление", es: "Revisar reanudación", ko: "재개 확인"))
                            }
                        }
                    }
                    if status != "withdrawn" {
                        reviewButton(.stopUse, title: tm(language, "Review stop using", "核对停止使用", fr: "Vérifier l’arrêt",
                                                         ja: "使用停止を確認", ru: "Проверить остановку", es: "Revisar cese de uso", ko: "사용 중지 확인"))
                    }
                    if host.erasurePresentation != nil {
                        TypedMemoryButton(
                            title: tm(language, "Delete this whole memory", "删除整条记忆", fr: "Supprimer toute cette mémoire",
                                      ja: "この記憶を完全に削除", ru: "Удалить всю запись", es: "Eliminar todo este recuerdo", ko: "이 기억 전체 삭제"),
                            id: "memory2.erasure.review", enabled: !host.busy
                        ) {
                            do { try host.prepareErasure(surface: surface); showErasure = true; reviewFailed = false }
                            catch { reviewFailed = true }
                        }
                    }
                } else {
                    TypedMemoryText(
                        text: tm(language, "Memory not found.", "未找到该记忆。", fr: "Mémoire introuvable.",
                                 ja: "記憶が見つかりませんでした。", ru: "Запись не найдена.",
                                 es: "Recuerdo no encontrado.", ko: "기억을 찾을 수 없습니다."),
                        id: "memory2.detail.state")
                }
            }
            if reviewFailed {
                TypedMemoryText(
                    text: tm(language, "A current record, matching travel or earlier original still needs verification. No new action was submitted.",
                             "仍需核实当前记录、对应旅行或此前原操作；尚未新增提交。",
                             fr: "L’entrée actuelle, le voyage associé ou une opération précédente doit encore être vérifié. Rien n’a été envoyé.",
                             ja: "現在の記録、対応する旅行、または過去の操作を確認する必要があります。新しい操作は送信されていません。",
                             ru: "Нужно проверить текущую запись, поездку или прежнюю операцию. Новое действие не отправлено.",
                             es: "Aún hay que verificar el registro actual, el viaje o una operación previa. No se envió nada nuevo.",
                             ko: "현재 기록, 관련 여행 또는 이전 작업을 확인해야 합니다. 새 작업이 제출되지 않았습니다."),
                    id: "memory2.manage.error")
            }
            if let reviewed = review {
                Section {
                    TypedMemoryText(text:operationLabel(reviewed.operation),id:"memory2.manage.review.operation")
                    TypedMemoryText(text:reviewed.originalItem.value.command.text,id:"memory2.manage.review.before")
                    if let text = reviewed.text { TypedMemoryText(text:text,id:"memory2.manage.review.after") }
                    TypedMemoryText(text:typedMemoryScope(reviewed.originalItem.scope,language),id:"memory2.manage.review.scope")
                    if let travel = reviewed.selectedTravel {
                        TypedMemoryText(text: tm(language, "Travel version for this action: ", "本次动作的旅行版本：",
                                                 fr: "Version du voyage pour cette action : ", ja: "この操作の旅行バージョン：",
                                                 ru: "Версия поездки для действия: ", es: "Versión del viaje para esta acción: ",
                                                 ko: "이 작업의 여행 버전: ") + travel.id + " · " + String(travel.expectedVersion),
                                        id: "memory2.manage.review.travel")
                    }
                    TypedMemoryText(text: tm(language, "Item/source versions: ", "条目/来源版本：",
                                             fr: "Versions entrée/source : ", ja: "項目/出典バージョン：",
                                             ru: "Версии записи/источника: ", es: "Versiones elemento/fuente: ",
                                             ko: "항목/출처 버전: ") + String(reviewed.originalItem.value.version) + "/" + String(reviewed.originalItem.value.command.source_version),
                                    id: "memory2.manage.review.versions")
                    TypedMemoryText(
                        text: tm(language, "Only this original action is submitted. Stopping use retains history and sources.",
                                 "仅提交本次原动作；停止使用保留历史及来源。",
                                 fr: "Seule cette action est envoyée. L’arrêt conserve l’historique et les sources.",
                                 ja: "この操作のみ送信されます。使用停止でも履歴と出典は保持されます。",
                                 ru: "Отправляется только это действие. Остановка сохраняет историю и источники.",
                                 es: "Solo se envía esta acción. Dejar de usar conserva el historial y las fuentes.",
                                 ko: "이 작업만 제출됩니다. 사용을 중지해도 기록과 출처는 유지됩니다."),
                        id: "memory2.manage.review.disclosure")
                    TypedMemoryButton(
                        title: tm(language, "Confirm this action", "确认本次操作", fr: "Confirmer cette action",
                                  ja: "この操作を確定", ru: "Подтвердить действие", es: "Confirmar esta acción", ko: "이 작업 확인"),
                        id: "memory2.manage.confirm", enabled: !host.busy
                    ) {
                        guard let captured = review else { return };review = nil
                        Task { await host.performManagement(captured) }
                    }
                } header: {
                    ShellSectionHeading(title: tm(language, "Review change", "核对修改", fr: "Vérifier la modification",
                                                  ja: "変更を確認", ru: "Проверка изменения", es: "Revisar cambio", ko: "변경 확인"))
                }
            }
            TypedMemoryManagementOutcome(host:host,language:language)
            NavigationLink { TypedMemoryOriginals(host:host,language:language) } label: {
                RunReadableText(text: tm(language, "Previous operations", "此前的原操作", fr: "Opérations précédentes",
                                         ja: "これまでの操作", ru: "Предыдущие операции", es: "Operaciones anteriores", ko: "이전 작업"))
                    .frame(maxWidth:.infinity,minHeight:44,alignment:.leading).foregroundStyle(.primary)
            }
        }.navigationTitle(tm(language, "Memory", "记忆", fr: "Mémoire", ja: "記憶", ru: "Память", es: "Memoria", ko: "기억"))
            .navigationBarTitleDisplayMode(.inline)
            .scrollDismissesKeyboard(.interactively)
            .toolbar { ToolbarItemGroup(placement:.keyboard) {
                Spacer()
                Button(tm(language, "Done", "完成", fr: "Terminé", ja: "完了", ru: "Готово", es: "Listo", ko: "완료")) { editFocused = false }
            } }
            .onChange(of:replacement) { _,_ in review = nil }
            .modifier(TypedMemorySurfaceLifecycle(host:host,surface:$surface,onBegin:{editFocused = false;review = nil;reviewFailed = false}))
            .sheet(isPresented: $showErasure) {
                NavigationStack { TypedMemoryErasurePage(host: host, language: language) }
            }
    }
    private func operationLabel(_ operation: TypedMemoryOperation) -> String {
        switch operation {
        case .pause: tm(language, "Pause", "暂停", fr: "Mettre en pause", ja: "一時停止", ru: "Пауза", es: "Pausar", ko: "일시중지")
        case .resume: tm(language, "Resume", "恢复", fr: "Reprendre", ja: "再開", ru: "Возобновить", es: "Reanudar", ko: "재개")
        case .edit: tm(language, "Edit text", "编辑原文", fr: "Modifier le texte", ja: "テキストを編集", ru: "Изменить текст", es: "Editar texto", ko: "텍스트 편집")
        case .stopUse: tm(language, "Stop using", "停止使用", fr: "Arrêter l’utilisation", ja: "使用停止", ru: "Остановить использование", es: "Dejar de usar", ko: "사용 중지")
        }
    }
    private func reviewButton(_ operation: TypedMemoryOperation,title: String,enabled: Bool = true) -> some View {
        TypedMemoryButton(title:title,id:"memory2.manage.review." + operation.rawValue,enabled:enabled && !host.busy) {
            editFocused = false
            do { review = try host.prepareManagement(operation,text:operation == .edit ? replacement : nil,surface:surface);reviewFailed = false }
            catch { review = nil;reviewFailed = true }
        }
    }
}

struct TypedMemoryErasurePage: View {
    let host: TypedMemoryContainerHost
    let language: ShellLanguage
    var body: some View {
        if let model = host.erasurePresentation {
            MemoryErasureView(model: model, language: typedMemoryLanguage(language),
                localStatus: localStatus, canClearLocal: model.knownStopped && !model.state.isBusy && host.localCleanupState != .clearing,
                clearLocal: { host.clearErasedLocalContent() })
        } else {
            RunReadableText(text: tm(language, "Deletion is unavailable in this account session. Nothing was submitted.",
                                     "当前账号会话暂不能删除，未提交操作。",
                                     fr: "La suppression n’est pas disponible pour cette session. Rien n’a été envoyé.",
                                     ja: "このセッションでは削除できません。操作は送信されませんでした。",
                                     ru: "Удаление недоступно в этой сессии аккаунта. Ничего не отправлено.",
                                     es: "La eliminación no está disponible en esta sesión. No se envió nada.",
                                     ko: "이 계정 세션에서는 삭제할 수 없습니다. 아무 작업도 제출되지 않았습니다."))
        }
    }
    private var localStatus: String {
        switch host.localCleanupState {
        case .notChecked:
            tm(language, "This device's item copies have not been cleared or verified.", "尚未清理或核实本机条目副本。",
               fr: "Les copies locales de cette entrée n’ont pas été effacées ni vérifiées.",
               ja: "この端末内のコピーはまだ消去・確認されていません。",
               ru: "Локальные копии этой записи на устройстве ещё не очищены и не проверены.",
               es: "Las copias locales de este elemento aún no se han borrado ni verificado.",
               ko: "이 기기의 항목 사본은 아직 정리되거나 확인되지 않았습니다.")
        case .clearing:
            tm(language, "Clearing and verifying this device's matching item journals…", "正在清理并核实本机对应条目日志…",
               fr: "Effacement et vérification des journaux locaux…",
               ja: "この端末の関連ログを消去・確認中…",
               ru: "Очистка и проверка локальных журналов…",
               es: "Borrando y verificando registros locales…",
               ko: "이 기기의 관련 기록을 정리하고 확인하는 중…")
        case .complete:
            tm(language, "Matching memory save/edit journals on this device were physically cleared and verified.",
               "本机对应条目的记忆保存、编辑日志已物理清理并核实。",
               fr: "Les journaux locaux de sauvegarde et de modification ont été effacés et vérifiés.",
               ja: "この端末の該当する保存・編集ログは消去および確認済みです。",
               ru: "Соответствующие локальные журналы сохранения и правок очищены и проверены.",
               es: "Los registros locales de guardado y edición se borraron y verificaron.",
               ko: "이 기기의 관련 저장·편집 기록이 완전히 정리되고 확인되었습니다.")
        case .unknown:
            tm(language, "This device's cleanup is unconfirmed. Keep the original deletion and explicitly check again.",
               "本机清理尚未确认，请保留原删除并明确再次核查。",
               fr: "Le nettoyage local n’est pas confirmé. Conservez la suppression d’origine et revérifiez.",
               ja: "端末内の消去が未確認です。元の削除を残したまま再度確認してください。",
               ru: "Очистка на устройстве не подтверждена. Сохраните исходное удаление и проверьте снова.",
               es: "La limpieza local no está confirmada. Conserva la eliminación original y vuelve a comprobar.",
               ko: "기기 내 정리가 확인되지 않았습니다. 원래 삭제 요청을 유지하고 다시 확인하세요.")
        }
    }
}

private struct TypedMemorySaveOutcome: View {
    let host: TypedMemoryContainerHost
    let surface: TypedMemorySurface?
    let language: ShellLanguage
    private var query: (() -> Void)? {
        switch host.originalReference {
        case .save(let id):return { let captured = surface;Task { await host.querySave(operationID:id,surface:captured) } }
        case .legacySave(let id):return { let captured = surface;Task { await host.queryLegacySave(operationID:id,surface:captured) } }
        default:return nil
        }
    }
    var body: some View {
        MemorySaveStatusView(state:host.saveState,language:typedMemoryLanguage(language),queryOriginal:host.busy ? nil : query,statusIdentifier:"memory2.save.status")
    }
}
private struct TypedMemoryManagementOutcome: View {
    let host: TypedMemoryContainerHost
    let language: ShellLanguage
    var body: some View {
        Group {
            switch host.managementState {
            case .ready:EmptyView()
            case .working:
                ProgressView(tm(language, "Checking the original action…", "正在核实原动作…",
                                fr: "Vérification de l’action d’origine…", ja: "元の操作を確認中…",
                                ru: "Проверка исходного действия…", es: "Comprobando la acción original…",
                                ko: "원래 작업 확인 중…"))
            case .unknown:
                message(tm(language, "Result unknown. Read the original action; do not resend.", "结果未知，请读取原动作，不要重发。",
                           fr: "Résultat inconnu. Consultez l’action d’origine ; ne la renvoyez pas.",
                           ja: "結果不明です。元の操作を読み込み、再送しないでください。",
                           ru: "Результат неизвестен. Проверьте исходное действие; не отправляйте повторно.",
                           es: "Resultado desconocido. Lee la acción original; no la reenvíes.",
                           ko: "결과를 알 수 없습니다. 원래 작업을 불러오고 다시 보내지 마세요."))
            case .notObserved:
                message(tm(language, "Original receipt not observed. This does not permit resubmission.", "尚未查到原回执，不代表可以重新提交。",
                           fr: "Aucun accusé trouvé. Cela n’autorise pas un nouvel envoi.",
                           ja: "元の確認記録は見つかりませんでした。再送信してよいという意味ではありません。",
                           ru: "Исходное подтверждение не найдено. Это не разрешает повторную отправку.",
                           es: "No se observa el recibo original. Esto no permite reenviar.",
                           ko: "원래 확인 기록이 보이지 않습니다. 다시 제출해도 된다는 뜻은 아닙니다."))
            case .rejected:
                message(tm(language, "The original action was rejected. Read current detail before reviewing another action.",
                           "原动作已被拒绝；请读取当前详情后再核对新动作。",
                           fr: "L’action d’origine a été rejetée. Lisez le détail actuel avant d’en vérifier une autre.",
                           ja: "元の操作は拒否されました。次の操作を確認する前に現在の詳細を読み込んでください。",
                           ru: "Исходное действие отклонено. Загрузите текущие данные перед новой проверкой.",
                           es: "La acción original fue rechazada. Lee el detalle actual antes de revisar otra.",
                           ko: "원래 작업이 거부되었습니다. 다른 작업을 확인하기 전에 현재 상세를 불러오세요."))
            case .needsOriginalQuery:
                message(tm(language, "Query the earlier original first. No new action was submitted.", "请先查询此前原操作；本次没有新增提交。",
                           fr: "Vérifiez d’abord l’opération précédente. Aucune nouvelle action n’a été envoyée.",
                           ja: "先に過去の操作を確認してください。新しい操作は送信されませんでした。",
                           ru: "Сначала проверьте прежнюю операцию. Новое действие не отправлено.",
                           es: "Consulta primero la operación anterior. No se envió ninguna acción nueva.",
                           ko: "먼저 이전 작업을 조회하세요. 새 작업은 제출되지 않았습니다."))
            case .historical(let receipt):receiptText(receipt.action_id,version:receipt.version,status:receipt.status.rawValue)
            case .legacy(let result):
                switch result {
                case .historicalReceipt(let receipt):receiptText(receipt.action_id,version:receipt.version,status:receipt.status.rawValue)
                case .historicalStopUseReceipt(let receipt):receiptText(receipt.action_id,version:receipt.version,status:receipt.status.rawValue)
                case .notObserved:
                    message(tm(language, "Earlier receipt not observed; keep the original action.", "尚未查到此前回执，请保留原动作。",
                               fr: "Accusé précédent introuvable ; conservez l’action d’origine.",
                               ja: "過去の確認記録は見つかりませんでした。元の操作を保持してください。",
                               ru: "Прежнее подтверждение не найдено; сохраните исходное действие.",
                               es: "No se observa el recibo anterior; conserva la acción original.",
                               ko: "이전 확인 기록이 보이지 않습니다. 원래 작업을 유지하세요."))
                case .rejected:
                    message(tm(language, "The earlier original was rejected; it is never resent here.", "此前原动作已被拒绝；此处不会重发。",
                               fr: "L’action précédente a été rejetée ; elle ne sera jamais renvoyée ici.",
                               ja: "過去の操作は拒否されました。ここでは再送されません。",
                               ru: "Прежнее действие отклонено; здесь оно не отправляется повторно.",
                               es: "La acción anterior fue rechazada; nunca se reenvía aquí.",
                               ko: "이전 작업이 거부되었으며 여기에서는 다시 전송되지 않습니다."))
                }
            }
        }.accessibilityIdentifier("memory2.manage.status")
    }
    private func message(_ value: String) -> some View { RunReadableText(text:value) }
    private func receiptText(_ id: String,version: Int,status: String) -> some View {
        message(tm(language, "Original receipt verified: ", "原回执已核实：",
                   fr: "Accusé d’origine vérifié : ", ja: "元の確認記録を確認済み：",
                   ru: "Исходное подтверждение проверено: ", es: "Recibo original verificado: ",
                   ko: "원래 확인 기록 검증됨: ")
                + id + " · " + String(version) + " · " + typedMemoryStatus(status,language)
                + tm(language, ". Read current detail to verify current use.", "。当前是否使用请重新读取详情。",
                     fr: ". Lisez le détail actuel pour vérifier son usage.",
                     ja: "。現在の使用状況は詳細を再読み込みしてください。",
                     ru: ". Загрузите текущие данные для проверки статуса.",
                     es: ". Lee el detalle actual para comprobar su uso.",
                     ko: ". 현재 사용 여부는 상세를 다시 불러와 확인하세요."))
    }
}

struct TypedMemoryOriginals: View {
    let host: TypedMemoryContainerHost
    let language: ShellLanguage
    @State private var surface: TypedMemorySurface?
    var body: some View {
        List {
            TypedMemoryButton(
                title: tm(language, "Read original journals", "读取原操作日志", fr: "Lire les journaux d’origine",
                          ja: "操作ログを読み込む", ru: "Загрузить исходные журналы", es: "Leer registros originales", ko: "원래 작업 기록 불러오기"),
                id: "memory2.originals.read", enabled: surface != nil && !host.busy
            ) { host.loadOriginals(surface:surface) }
            Section {
                switch host.legacyRecoveryState {
                case .requiresQuery:
                    RunReadableText(text: tm(language, "Earlier originals need verification before any new save.",
                                             "新增保存前，需要先核实此前原操作。",
                                             fr: "Les opérations précédentes doivent être vérifiées avant tout nouvel enregistrement.",
                                             ja: "新しい保存の前に過去の操作を確認する必要があります。",
                                             ru: "Перед новым сохранением нужно проверить прежние операции.",
                                             es: "Las operaciones anteriores deben verificarse antes de guardar de nuevo.",
                                             ko: "새로 저장하기 전에 이전 작업을 먼저 확인해야 합니다."))
                case .unavailable:
                    RunReadableText(text: tm(language, "Earlier journals cannot be verified; new writes remain unavailable.",
                                             "此前日志无法核实，新增提交保持不可用。",
                                             fr: "Les journaux précédents ne peuvent pas être vérifiés ; les nouvelles écritures restent indisponibles.",
                                             ja: "過去のログを確認できないため、新しい保存はできません。",
                                             ru: "Прежние журналы недоступны для проверки; новая запись отключена.",
                                             es: "No se pueden verificar los registros anteriores; los nuevos envíos siguen desactivados.",
                                             ko: "이전 기록을 확인할 수 없어 새 저장을 사용할 수 없습니다."))
                case .reconciled:
                    RunReadableText(text: tm(language, "Earlier journal outcomes are reconciled. New actions still require current authorization.",
                                             "此前日志结果已核实；新动作仍需当前授权。",
                                             fr: "Les résultats précédents sont vérifiés. Les nouvelles actions nécessitent toujours votre autorisation.",
                                             ja: "過去のログ結果は確認済みです。新しい操作には改めて許可が必要です。",
                                             ru: "Результаты прежних журналов сверены. Для новых действий всё равно нужно текущее разрешение.",
                                             es: "Los registros anteriores están conciliados. Las nuevas acciones siguen requiriendo autorización actual.",
                                             ko: "이전 기록 결과가 확인되었습니다. 새 작업에는 현재 권한 확인이 필요합니다."))
                case .unconfigured:
                    RunReadableText(text: tm(language, "Earlier-format recovery is not connected.",
                                             "此前格式的恢复入口未接入。",
                                             fr: "La récupération de l’ancien format n’est pas connectée.",
                                             ja: "旧形式の復元機能は接続されていません。",
                                             ru: "Восстановление старого формата не подключено.",
                                             es: "La recuperación del formato anterior no está conectada.",
                                             ko: "이전 형식 복구가 연결되어 있지 않습니다."))
                }
            }
            Section {
                switch host.originals {
                case .loaded(let records):
                    if records.isEmpty { noOriginals }
                    ForEach(records.indices,id:\.self) { index in
                        let original = records[index]
                        VStack(alignment:.leading,spacing:6) {
                            RunReadableText(text:original.text)
                            queryButton(original.operationID,prefix:"memory2.original.query.") { let captured = surface;Task { await host.querySave(operationID:original.operationID,surface:captured) } }
                        }
                    }
                case .failed:journalError
                default:EmptyView()
                }
            } header: {
                heading(tm(language, "Current save originals", "本版保存原操作", fr: "Enregistrements actuels",
                           ja: "現在の保存操作", ru: "Текущие операции сохранения", es: "Guardados actuales", ko: "현재 저장 작업"))
            }
            Section {
                if case .loaded(let records) = host.managementOriginals {
                    if records.isEmpty { noOriginals }
                    ForEach(records.indices,id:\.self) { index in
                        let original = records[index]
                        VStack(alignment:.leading,spacing:6) {
                            switch Result(catching:{ try original.editText }) {
                            case .success(let text):
                                if let text { TypedMemoryText(text:text,id:"memory2.original.action.text." + original.actionID) }
                            case .failure:journalError
                            }
                            queryButton(original.actionID,prefix:"memory2.action.query.") { let captured = surface;Task { await host.queryManagement(actionID:original.actionID,surface:captured) } }
                        }
                    }
                } else if case .failed = host.managementOriginals { journalError }
            } header: {
                heading(tm(language, "Current lifecycle originals", "本版管理原动作", fr: "Actions de gestion actuelles",
                           ja: "現在の管理操作", ru: "Текущие действия управления", es: "Acciones de gestión actuales", ko: "현재 관리 작업"))
            }
            Section {
                if case .loaded(let records) = host.legacyOriginals {
                    if records.isEmpty { noOriginals }
                    ForEach(records.indices,id:\.self) { index in
                        let original = records[index]
                        queryButton(original.operationID,prefix:"memory2.legacy.query.") { let captured = surface;Task { await host.queryLegacySave(operationID:original.operationID,surface:captured) } }
                    }
                } else if case .failed = host.legacyOriginals { journalError }
            } header: {
                heading(tm(language, "Earlier save originals", "此前保存原操作", fr: "Enregistrements précédents",
                           ja: "過去の保存操作", ru: "Прежние операции сохранения", es: "Guardados anteriores", ko: "이전 저장 작업"))
            }
            Section {
                if case .loaded(let records) = host.legacyManagementOriginals {
                    if records.isEmpty { noOriginals }
                    ForEach(records.indices,id:\.self) { index in
                        let original = records[index]
                        queryButton(original.actionID,prefix:"memory2.legacy.action.query.") { let captured = surface;Task { await host.queryLegacyManagement(actionID:original.actionID,surface:captured) } }
                    }
                } else if case .failed = host.legacyManagementOriginals { journalError }
            } header: {
                heading(tm(language, "Earlier lifecycle originals", "此前管理原动作", fr: "Actions de gestion précédentes",
                           ja: "過去の管理操作", ru: "Прежние действия управления", es: "Acciones de gestión anteriores", ko: "이전 관리 작업"))
            }
            if let original = host.originalReference {
                switch original {
                case .save(let id),.legacySave(let id):
                    RunReadableText(text: tm(language, "Original: ", "原操作：", fr: "Opération d’origine : ",
                                             ja: "元の操作：", ru: "Исходная операция: ", es: "Operación original: ", ko: "원래 작업: ") + id)
                    TypedMemorySaveOutcome(host:host,surface:surface,language:language)
                case .management(let id),.legacyManagement(let id):
                    RunReadableText(text: tm(language, "Original action: ", "原动作：", fr: "Action d’origine : ",
                                             ja: "元のアクション：", ru: "Исходное действие: ", es: "Acción original: ", ko: "원래 동작: ") + id)
                    TypedMemoryManagementOutcome(host:host,language:language)
                }
            }
        }.navigationTitle(tm(language, "Previous operations", "此前的原操作", fr: "Opérations précédentes",
                             ja: "これまでの操作", ru: "Предыдущие операции", es: "Operaciones anteriores", ko: "이전 작업"))
            .modifier(TypedMemorySurfaceLifecycle(host:host,surface:$surface))
    }
    private func heading(_ title: String) -> some View {
        RunReadableText(text:title,style:.headline).frame(maxWidth:.infinity,alignment:.leading)
            .accessibilityAddTraits(.isHeader)
    }
    private var journalError: some View {
        RunReadableText(text: tm(language, "This journal could not be read. Other originals can still be queried.",
                                 "无法读取这组日志，仍可查询其他原操作。",
                                 fr: "Ce journal est illisible. Les autres opérations restent consultables.",
                                 ja: "このログは読み込めませんでした。他の操作は引き続き確認できます。",
                                 ru: "Не удалось прочитать этот журнал. Остальные операции по-прежнему доступны.",
                                 es: "No se pudo leer este registro. Aún puedes consultar otras operaciones.",
                                 ko: "이 기록을 읽을 수 없습니다. 다른 작업은 계속 조회할 수 있습니다."))
    }
    private var noOriginals: some View {
        RunReadableText(text: tm(language, "No original operations found in this journal.",
                                 "这组日志中未发现原操作。",
                                 fr: "Aucune opération d’origine dans ce journal.",
                                 ja: "このログに操作記録はありません。",
                                 ru: "В этом журнале нет исходных операций.",
                                 es: "No se encontraron operaciones originales en este registro.",
                                 ko: "이 기록에 원래 작업이 없습니다."))
    }
    private func queryButton(_ id: String,prefix: String,action: @escaping () -> Void) -> some View {
        TypedMemoryButton(title: tm(language, "Query original: ", "查询原操作：", fr: "Vérifier l’opération : ",
                                    ja: "操作を確認：", ru: "Проверить операцию: ", es: "Consultar operación: ", ko: "작업 조회: ") + id,
                          id: prefix + id, enabled: surface != nil && !host.busy, action: action)
    }
}
#endif
