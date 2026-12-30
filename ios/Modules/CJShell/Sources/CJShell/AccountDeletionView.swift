#if os(iOS)
import SwiftUI
import CJRunClient

struct AccountDeletionLink: View {
    let language: ShellLanguage
    var body: some View {
        NavigationLink {
            AccountDeletionView(language: language)
        } label: {
            RunReadableText(text: language.pick(
                en: "Delete account",
                zh: "注销账号",
                fr: "Supprimer le compte",
                ja: "アカウントを削除",
                ru: "Удалить аккаунт",
                es: "Eliminar cuenta",
                ko: "계정 삭제",
                de: "Konto löschen"
            ))
                .fixedSize(horizontal: false, vertical: true)
                .frame(minHeight: 44)
        }.accessibilityIdentifier("account.deletion.open")
    }
}

/// Scope explanation only until the canonical account-deletion operation is connected.
/// Opening this page does not create an operation, submit a request or erase a file.
struct AccountDeletionView: View {
    let language: ShellLanguage
    @Environment(\.accountCleanupHost) private var cleanup
    var body: some View {
        List {
            if let cleanup { AccountCleanupControls(host: cleanup, language: language) }
            else { section(language.pick(
                en: "Availability",
                zh: "当前状态",
                fr: "Disponibilité",
                ja: "利用状況",
                ru: "Доступность",
                es: "Disponibilidad",
                ko: "이용 가능 여부",
                de: "Verfügbarkeit"
            )) {
                paragraph(language.pick(
                    en: "Account deletion is not available yet. No deletion request has been sent.",
                    zh: "账号注销尚未开放，未发送注销请求。",
                    fr: "La suppression du compte n’est pas encore disponible. Aucune demande n’a été envoyée.",
                    ja: "アカウント削除はまだ利用できません。削除リクエストは送信されていません。",
                    ru: "Удаление аккаунта пока недоступно. Запрос на удаление не отправлен.",
                    es: "La eliminación de la cuenta aún no está disponible. No se ha enviado ninguna solicitud.",
                    ko: "계정 삭제는 아직 이용할 수 없습니다. 삭제 요청이 전송되지 않았습니다.",
                    de: "Die Kontolöschung ist noch nicht verfügbar. Es wurde keine Löschanfrage gesendet."
                ), id: "account.deletion.unavailable")
            } }
            section(language.pick(
                en: "Memory and account deletion",
                zh: "删除记忆与注销账号",
                fr: "Suppression de mémoire et de compte",
                ja: "メモリの削除とアカウント削除",
                ru: "Удаление памяти и аккаунта",
                es: "Eliminación de memoria y cuenta",
                ko: "메모리 삭제 및 계정 삭제",
                de: "Speicher- und Kontolöschung"
            )) {
                paragraph(language.pick(
                    en: "Deleting one memory stops its future use and cleans its related records. It keeps your account and original chat. Signing out on this device also keeps your account.",
                    zh: "删除一条记忆会停止后续使用并清理关联记录，保留账号和原聊天。本机退出登录也会保留账号。",
                    fr: "Supprimer une mémoire arrête son utilisation future et efface les données liées tout en conservant votre compte et vos discussions. La déconnexion sur cet appareil conserve également votre compte.",
                    ja: "メモリを1件削除すると今後の利用が停止され関連記録が消去されますが、アカウントと元のチャットは残ります。この端末からサインアウトしてもアカウントは残ります。",
                    ru: "Удаление одной записи памяти прекращает её использование и очищает связанные записи, сохраняя аккаунт и исходный чат. Выход из аккаунта на этом устройстве также сохраняет аккаунт.",
                    es: "Eliminar un recuerdo detiene su uso futuro y borra los registros relacionados, manteniendo tu cuenta y el chat original. Cerrar sesión en este dispositivo también conserva tu cuenta.",
                    ko: "메모리 하나를 삭제하면 이후 사용이 중단되고 관련 기록이 정리되지만 계정과 기존 대화는 유지됩니다. 이 기기에서 로그아웃해도 계정은 유지됩니다.",
                    de: "Das Löschen einer Erinnerung beendet deren künftige Nutzung und bereinigt zugehörige Einträge. Dein Konto und der ursprüngliche Chat bleiben erhalten, ebenso beim Abmelden auf diesem Gerät."
                ), id: "account.deletion.memoryScope")
                paragraph(language.pick(
                    en: "Account deletion covers this G2C account's chats, trips, candidates, memories and sources, feedback, execution records and device caches. It does not cover accounts or data from older products.",
                    zh: "注销账号涵盖此 G2C 账号的聊天、行程、候选、记忆及来源、反馈、执行记录和设备缓存，不涉及旧产品账号或数据。",
                    fr: "La suppression du compte couvre les discussions, voyages, propositions, mémoires et sources, retours, journaux d’exécution et caches de cet appareil pour ce compte G2C. Elle ne concerne pas les comptes ou données d’anciens produits.",
                    ja: "アカウント削除の対象は、この G2C アカウントのチャット、旅程、候補、メモリと出典、フィードバック、処理記録、端末キャッシュです。旧製品のアカウントやデータは含まれません。",
                    ru: "Удаление аккаунта охватывает чаты, поездки, предложения, память и источники, отзывы, журналы выполнения и кэш устройства для этого аккаунта G2C. Оно не затрагивает аккаунты и данные прежних продуктов.",
                    es: "La eliminación de la cuenta abarca los chats, viajes, sugerencias, recuerdos y fuentes, comentarios, registros de ejecución y cachés del dispositivo de esta cuenta G2C. No incluye cuentas ni datos de productos anteriores.",
                    ko: "계정 삭제는 이 G2C 계정의 대화, 여행, 후보, 메모리 및 출처, 피드백, 실행 기록, 기기 캐시를 포함합니다. 이전 제품의 계정이나 데이터는 포함되지 않습니다.",
                    de: "Die Kontolöschung umfasst Chats, Reisen, Vorschläge, Erinnerungen samt Quellen, Feedback, Ausführungsprotokolle und Geräte-Caches dieses G2C-Kontos. Konten oder Daten älterer Produkte sind nicht betroffen."
                ), id: "account.deletion.accountScope")
            }
            section(language.pick(
                en: "Stopping use and cleanup progress",
                zh: "停止使用与清理进度",
                fr: "Arrêt de l’accès et avancement du nettoyage",
                ja: "利用停止と削除の進行状況",
                ru: "Прекращение доступа и ход очистки",
                es: "Cese de acceso y progreso de limpieza",
                ko: "사용 중단 및 정리 진행 상황",
                de: "Zugriffsstopp und Löschfortschritt"
            )) {
                paragraph(language.pick(
                    en: "Stopping access and completing cleanup are separate results. Cleanup may be in progress, blocked, failed or unknown. Only confirmed results can be shown as complete.",
                    zh: "停止访问与清理完成是两项独立结果。清理可能处于进行中、受阻、失败或未知状态；只有核实后的结果才能显示完成。",
                    fr: "L’arrêt de l’accès et la fin du nettoyage sont deux résultats distincts. Le nettoyage peut être en cours, bloqué, en échec ou inconnu. Seuls les résultats vérifiés s’affichent comme terminés.",
                    ja: "アクセスの停止と削除完了は別の結果です。削除は進行中・保留・失敗・不明となる場合があり、確認できた結果のみ完了として表示されます。",
                    ru: "Прекращение доступа и завершение очистки — отдельные результаты. Очистка может быть в процессе, заблокирована, завершиться ошибкой или иметь неизвестный статус. Завершёнными показываются только подтверждённые результаты.",
                    es: "Detener el acceso y completar la limpieza son resultados independientes. La limpieza puede estar en curso, bloqueada, fallida o desconocida. Solo los resultados confirmados se muestran como completos.",
                    ko: "접근 중단과 정리 완료는 별도의 결과입니다. 정리는 진행 중, 차단됨, 실패 또는 알 수 없음 상태일 수 있으며 확인된 결과만 완료로 표시됩니다.",
                    de: "Das Sperren des Zugriffs und der Abschluss der Bereinigung sind getrennte Ergebnisse. Die Bereinigung kann laufen, blockiert, fehlgeschlagen oder unbekannt sein. Nur bestätigte Ergebnisse gelten als abgeschlossen."
                ), id: "account.deletion.progressScope")
            }
            section(language.pick(
                en: "Devices and retained copies",
                zh: "设备与留存副本",
                fr: "Appareils et copies conservées",
                ja: "端末と保持されるコピー",
                ru: "Устройства и сохранённые копии",
                es: "Dispositivos y copias conservadas",
                ko: "기기 및 보관 사본",
                de: "Geräte und aufbewahrte Kopien"
            )) {
                paragraph(language.pick(
                    en: "Offline trips are readable for up to 14 days from the last successful sync; every successful sync starts a new period. Reading stops at expiry. Online verification and a fresh successful formal-trip sync are required to restore reading. Reconnection clears this cache only after an explicit server identity rejection; temporary failures keep it. Another offline device cannot be erased immediately from here.",
                    zh: "离线行程从最后成功同步起最多可读 14 天，每次成功同步重新起算。到期停止读取，联网核验并成功同步正式行程后才恢复读取。重连仅在服务端明确拒绝身份后清理本机缓存，临时失败会保留缓存。此处无法即时擦除另一台断网设备。",
                    fr: "Les voyages hors ligne restent lisibles jusqu’à 14 jours après la dernière synchronisation réussie ; chaque synchronisation réussie relance ce délai. La lecture s’arrête à l’expiration et nécessite une vérification en ligne suivie d’une nouvelle synchronisation réussie. À la reconnexion, ce cache n’est effacé qu’après un rejet d’identité explicite du serveur ; les erreurs temporaires le conservent. Un autre appareil hors ligne ne peut pas être effacé immédiatement depuis ici.",
                    ja: "オフライン旅程は最後の同期成功から最大14日間閲覧でき、同期成功のたびに期間が更新されます。期限切れで閲覧は停止し、オンライン認証と再同期の成功後に再開されます。再接続時はサーバーが明確に本人確認を拒否した場合のみキャッシュを消去し、一時的な通信エラーでは保持されます。別のオフライン端末をここから即時に消去することはできません。",
                    ru: "Офлайн-поездки доступны для чтения до 14 дней с последней успешной синхронизации; каждая успешная синхронизация начинает новый срок. По истечении срока чтение прекращается и восстанавливается после онлайн-проверки и новой успешной синхронизации. При повторном подключении кэш очищается только после явного отказа сервера в подтверждении учётной записи; временные сбои сохраняют кэш. Другое офлайн-устройство нельзя немедленно очистить отсюда.",
                    es: "Los viajes sin conexión se pueden leer hasta 14 días desde la última sincronización correcta; cada sincronización reinicia el plazo. Al vencer se detiene la lectura y se requiere verificación en línea y una nueva sincronización correcta para restaurarla. Al reconectar, esta caché solo se borra tras un rechazo explícito de identidad del servidor; los fallos temporales la conservan. No es posible borrar de inmediato otro dispositivo sin conexión desde aquí.",
                    ko: "오프라인 여행은 마지막 동기화 성공 시점부터 최대 14일간 읽을 수 있으며 성공할 때마다 기간이 새로 시작됩니다. 만료되면 읽기가 중단되고 온라인 확인 및 재동기화 성공 후 복구됩니다. 재연결 시 서버가 계정 신원을 명시적으로 거부한 경우에만 캐시를 지우며 일시적 오류에서는 유지됩니다. 오프라인 상태인 다른 기기는 여기에서 즉시 지울 수 없습니다.",
                    de: "Offline-Reisen sind bis zu 14 Tage nach der letzten erfolgreichen Synchronisierung lesbar; jede erfolgreiche Synchronisierung startet den Zeitraum neu. Nach Ablauf endet der Lesezugriff und erfordert eine Online-Prüfung samt neuer Synchronisierung. Beim erneuten Verbinden wird dieser Cache nur nach ausdrücklicher Identitätsablehnung durch den Server gelöscht; vorübergehende Fehler behalten ihn bei. Ein anderes Offline-Gerät kann von hier aus nicht sofort gelöscht werden."
                ), id: "account.deletion.offlineScope")
                paragraph(language.pick(
                    en: "The backup retention period is 30 rolling days. Deleted data in backups disappears as those backups expire. Already displayed history and requests already sent to a model cannot be recalled; external providers may retain their copies.",
                    zh: "备份留存期限为 30 天滚动，备份中的已删数据随备份到期消除。已展示的历史和已发给模型的请求无法撤回，外部提供方可能留有副本。",
                    fr: "Les sauvegardes sont conservées pendant 30 jours glissants. Les données supprimées présentes dans les sauvegardes disparaissent à leur expiration. L’historique déjà affiché et les requêtes déjà envoyées à un modèle ne peuvent pas être rappelés ; des fournisseurs externes peuvent conserver leurs copies.",
                    ja: "バックアップの保持期間は30日間のローリング方式で、バックアップ内の削除済みデータは期限切れとともに消去されます。すでに表示された履歴やモデルに送信済みのリクエストは取り消せず、外部提供元がコピーを保持する場合があります。",
                    ru: "Резервные копии хранятся 30 скользящих дней; удалённые данные исчезают по мере истечения срока копий. Уже отображённую историю и запросы, отправленные модели, нельзя отозвать; внешние поставщики могут сохранять свои копии.",
                    es: "Las copias de seguridad se conservan durante 30 días continuos y los datos eliminados desaparecen al vencer cada copia. El historial ya mostrado y las solicitudes ya enviadas a un modelo no se pueden retirar; los proveedores externos pueden conservar sus copias.",
                    ko: "백업 보관 기간은 최근 30일 순환 기준이며 백업에 포함된 삭제 데이터는 백업 만료 시 사라집니다. 이미 표시된 기록과 모델에 전송된 요청은 회수할 수 없으며 외부 제공업체가 사본을 보관할 수 있습니다.",
                    de: "Die Aufbewahrungsfrist für Backups beträgt 30 fortlaufende Tage. Gelöschte Daten in Backups verschwinden mit deren Ablauf. Bereits angezeigte Verläufe und an ein Modell gesendete Anfragen lassen sich nicht zurückrufen; externe Anbieter können eigene Kopien aufbewahren."
                ), id: "account.deletion.retentionScope")
            }
        }.padding(.bottom, 8).clipped().navigationTitle(language.pick(
            en: "Delete account",
            zh: "注销账号",
            fr: "Supprimer le compte",
            ja: "アカウントを削除",
            ru: "Удалить аккаунт",
            es: "Eliminar cuenta",
            ko: "계정 삭제",
            de: "Konto löschen"
        ))
            .navigationBarTitleDisplayMode(.inline)
            .toolbarBackground(Color(uiColor: .systemBackground), for: .navigationBar, .tabBar)
            .toolbarBackground(.visible, for: .navigationBar, .tabBar)
    }

    private func paragraph(_ text: String, id: String) -> some View {
        RunReadableText(text: text)
            .frame(maxWidth: .infinity, alignment: .leading)
            .accessibilityIdentifier(id)
    }

    private func section<Content: View>(_ title: String, @ViewBuilder content: () -> Content) -> some View {
        Section(content: content, header: { ShellSectionHeading(title: title) })
    }
}
#endif
