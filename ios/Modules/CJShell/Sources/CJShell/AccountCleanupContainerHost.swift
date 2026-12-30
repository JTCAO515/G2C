import Foundation
import Observation
import CJCleanupClient
import CJRunClient
#if os(iOS)
import SwiftUI
#endif

/// `confirmWithoutApple`: the user chose to delete anyway after the fresh Apple authorization (#2408) was cancelled
/// or failed; the confirmation then goes as CLEANUP-API@1 and Apple is not asked again.
public enum AccountCleanupCommand: Sendable { case review, confirm, confirmWithoutApple, checkOriginal, cleanDevice, checkDevice, reportDevice, finalizeControls }
public struct AccountCleanupPresentation: Sendable {
    public var canReview = false
    public var canConfirm = false
    /// The Apple authorization before confirming (#2408) was cancelled or failed: offer "delete anyway" or "back".
    public var appleDeclined = false
    public var canRead = false
    public var canCleanDevice = false
    public var canReadDevice = false
    public var canReportDevice = false
    public var canFinalizeControls = false
    public var controlsFinalized = false
    public var controlsPending = false
    public var originalContentComplete = false
    public var preparing = false
    public var businessStopped = false
    public var unknown = false
    public var unavailable = false
    public var progress: AccountCleanupProgress?
    public var nativeOutcome: DeviceCleanupNativeOutcome?
    public var deviceState: DeviceCleanupResultState?
    public init() {}
}

/// The choice after the fresh Apple authorization before confirming (#2408, CLEANUP-API@1.1) was cancelled or failed.
public enum AccountCleanupAppleCopy {
    public static func notice(_ l: ShellLanguage) -> String {
        l.pick(
            en: "Apple didn’t confirm. If you delete anyway, your Go2China account and its data are deleted as usual, but this app’s Sign in with Apple permission isn’t revoked. You can stop it yourself in Settings › your name › Sign-In & Security › Sign in with Apple.",
            zh: "没能向 Apple 确认。仍然注销的话，Go2China 账号和数据照常删除，但不会撤销本 App 的「通过 Apple 登录」授权。你可以之后在「设置 › 你的名字 › 登录与安全 › 通过 Apple 登录」里自己停用。",
            fr: "Apple n’a pas confirmé. Si vous supprimez quand même, votre compte Go2China et ses données seront supprimés normalement, mais l’autorisation Connexion avec Apple de cette app ne sera pas révoquée. Vous pouvez la désactiver dans Réglages › votre nom › Connexion et sécurité › Connexion avec Apple.",
            ja: "Apple での確認ができませんでした。このまま削除すると Go2China アカウントとデータは通常どおり削除されますが、このアプリの「Apple でサインイン」許可は取り消されません。あとで「設定 › 自分の名前 › サインインとセキュリティ › Apple でサインイン」から停止できます。",
            ru: "Apple не подтвердила запрос. Если удалить аккаунт сейчас, аккаунт Go2China и его данные будут удалены как обычно, но разрешение «Вход с Apple» для этого приложения не отзовётся. Его можно отключить в «Настройки › ваше имя › Вход и безопасность › Вход с Apple».",
            es: "Apple no lo confirmó. Si eliminas de todos modos, tu cuenta de Go2China y sus datos se borrarán con normalidad, pero el permiso de Iniciar sesión con Apple de esta app no se revocará. Puedes desactivarlo en Ajustes › tu nombre › Inicio de sesión y seguridad › Iniciar sesión con Apple.",
            ko: "Apple 확인이 완료되지 않았어요. 그대로 삭제하면 Go2China 계정과 데이터는 정상 삭제되지만 이 앱의 ‘Apple로 로그인’ 권한은 해제되지 않습니다. 나중에 설정 › 내 이름 › 로그인 및 보안 › Apple로 로그인에서 직접 중단할 수 있어요.",
            de: "Apple konnte nicht bestätigen. Wenn du trotzdem löschst, werden dein Go2China-Konto und deine Daten regulär gelöscht, die Berechtigung „Mit Apple anmelden“ für diese App wird jedoch nicht widerrufen. Du kannst sie unter Einstellungen › Dein Name › Anmeldung & Sicherheit › Mit Apple anmelden selbst beenden."
        )
    }
    public static func deleteAnyway(_ l: ShellLanguage) -> String {
        l.pick(en: "Delete anyway", zh: "仍然注销", fr: "Supprimer quand même", ja: "このまま削除", ru: "Удалить всё равно", es: "Eliminar de todos modos", ko: "그대로 삭제", de: "Trotzdem löschen")
    }
    public static func back(_ l: ShellLanguage) -> String {
        l.pick(en: "Back", zh: "返回", fr: "Retour", ja: "戻る", ru: "Назад", es: "Atrás", ko: "뒤로", de: "Zurück")
    }
}

/// Safe UI projection only. Credentials, native paths and original wire bytes
/// remain in the trusted composition root and canonical cleanup clients.
@MainActor @Observable public final class AccountCleanupContainerHost {
    public private(set) var presentation = AccountCleanupPresentation()
    public private(set) var busy = false
    @ObservationIgnored private var action: (@MainActor (AccountCleanupCommand) async -> Void)?
    @ObservationIgnored private var task: Task<Void, Never>?
    @ObservationIgnored private var generation = UUID()
    public init() {}
    public func bind(action: @escaping @MainActor (AccountCleanupCommand) async -> Void) { self.action = action }
    public func show(_ presentation: AccountCleanupPresentation) { self.presentation = presentation }
    /// "Back" from the Apple choice: nothing was sent; the confirmation stays where it was.
    public func dismissAppleChoice() {
        guard !busy, presentation.appleDeclined else { return }
        presentation.appleDeclined = false
        appleChoiceDismissed?()
    }
    @ObservationIgnored public var appleChoiceDismissed: (@MainActor () -> Void)?
    public func invalidate() {
        generation = UUID(); task?.cancel(); task = nil; action = nil; busy = false
        var value = AccountCleanupPresentation(); value.unavailable = true; presentation = value
    }
    public func perform(_ command: AccountCleanupCommand) {
        guard !busy, let action else { return }
        let allowed: Bool
        switch command {
        case .review: allowed = presentation.canReview
        case .confirm: allowed = presentation.canConfirm
        case .confirmWithoutApple: allowed = presentation.canConfirm && presentation.appleDeclined
        case .checkOriginal: allowed = presentation.canRead
        case .cleanDevice: allowed = presentation.canCleanDevice
        case .checkDevice: allowed = presentation.canReadDevice
        case .reportDevice: allowed = presentation.canReportDevice
        case .finalizeControls: allowed = presentation.canFinalizeControls
        }
        guard allowed else { return }
        let captured = generation; busy = true
        task = Task { [weak self] in
            await action(command)
            guard let self, self.generation == captured else { return }
            self.busy = false; self.task = nil
        }
    }
}

#if os(iOS)
private struct AccountCleanupHostKey: EnvironmentKey {
    static let defaultValue: AccountCleanupContainerHost? = nil
}
extension EnvironmentValues {
    public var accountCleanupHost: AccountCleanupContainerHost? {
        get { self[AccountCleanupHostKey.self] }
        set { self[AccountCleanupHostKey.self] = newValue }
    }
}
struct AccountCleanupControls: View {
    let host: AccountCleanupContainerHost
    let language: ShellLanguage
    @State private var confirmation = false
    private var value: AccountCleanupPresentation { host.presentation }
    var body: some View {
        Section {
            if host.busy || value.preparing {
                ProgressView().accessibilityLabel(language.pick(
                    en: "Checking original cleanup",
                    zh: "正在核对原清理操作",
                    fr: "Vérification du nettoyage initial",
                    ja: "元の削除処理を確認中",
                    ru: "Проверка исходной очистки",
                    es: "Comprobando la limpieza original",
                    ko: "기존 정리 작업 확인 중",
                    de: "Ursprüngliche Bereinigung wird geprüft"
                ))
            }
            if value.unavailable {
                text(language.pick(
                    en: "Secure cleanup information is unavailable. Nothing is marked complete.",
                    zh: "安全清理信息不可用，未标记清理完成。",
                    fr: "Les informations de nettoyage sécurisé sont indisponibles. Rien n’est marqué comme terminé.",
                    ja: "安全な削除情報を取得できません。完了として記録された項目はありません。",
                    ru: "Сведения о безопасной очистке недоступны. Ничего не отмечено как завершённое.",
                    es: "La información de limpieza segura no está disponible. Nada se ha marcado como completado.",
                    ko: "보안 정리 정보를 사용할 수 없습니다. 완료로 표시된 항목이 없습니다.",
                    de: "Sichere Bereinigungsdaten sind nicht verfügbar. Nichts wird als abgeschlossen markiert."
                ), "unavailable")
            }
            if value.unknown {
                text(language.pick(
                    en: "The original result is unknown. Check it before another action; the request will not be sent again.",
                    zh: "原操作结果未知。继续前请核对结果，不会再次发送原请求。",
                    fr: "Le résultat initial est inconnu. Vérifiez-le avant toute autre action ; la demande ne sera pas renvoyée.",
                    ja: "元の処理結果が不明です。次の操作の前に確認してください。同じリクエストは再送信されません。",
                    ru: "Исходный результат неизвестен. Проверьте его перед следующими действиями; повторный запрос не отправляется.",
                    es: "El resultado original es desconocido. Compruébalo antes de continuar; no se reenviará la solicitud.",
                    ko: "이전 작업 결과를 알 수 없습니다. 계속하기 전에 결과를 확인해 주세요. 요청은 다시 전송되지 않습니다.",
                    de: "Das ursprüngliche Ergebnis ist unbekannt. Prüfe es vor weiteren Schritten; die Anfrage wird nicht erneut gesendet."
                ), "unknown")
            }
            if value.businessStopped || value.progress != nil {
                text(value.businessStopped
                    ? language.pick(
                        en: "Account access has stopped.",
                        zh: "账号已停止使用。",
                        fr: "L’accès au compte est arrêté.",
                        ja: "アカウントの利用は停止されました。",
                        ru: "Доступ к аккаунту прекращён.",
                        es: "El acceso a la cuenta se ha detenido.",
                        ko: "계정 접근이 중단되었습니다.",
                        de: "Der Kontozugriff wurde beendet."
                    )
                    : language.pick(
                        en: "Account access has not been revoked.",
                        zh: "账号尚未撤权。",
                        fr: "L’accès au compte n’a pas encore été révoqué.",
                        ja: "アカウントの権限はまだ取り消されていません。",
                        ru: "Доступ к аккаунту ещё не отозван.",
                        es: "El acceso a la cuenta aún no ha sido revocado.",
                        ko: "계정 접근 권한이 아직 해제되지 않았습니다.",
                        de: "Der Kontozugriff wurde noch nicht widerrufen."
                    ), "access")
            }
            if value.businessStopped && value.progress == nil && !value.originalContentComplete {
                text(language.pick(
                    en: "Online cleanup has not been verified on this device.",
                    zh: "本机尚未核实线上清理进度。",
                    fr: "Le nettoyage en ligne n’a pas encore été vérifié sur cet appareil.",
                    ja: "オンライン削除の進行状況はこの端末で未確認です。",
                    ru: "Онлайн-очистка ещё не проверена на этом устройстве.",
                    es: "La limpieza en línea aún no se ha verificado en este dispositivo.",
                    ko: "이 기기에서 온라인 정리 진행 상황이 아직 확인되지 않았습니다.",
                    de: "Die Online-Bereinigung wurde auf diesem Gerät noch nicht bestätigt."
                ), "progress")
            }
            if value.originalContentComplete && value.progress == nil {
                text(language.pick(
                    en: "The original listed online content was confirmed clear; other-device and backup obligations remain separate.",
                    zh: "原操作列出的线上内容已确认清理；其他设备与备份仍需分别核验。",
                    fr: "Le contenu en ligne listé a été confirmé effacé ; les autres appareils et les sauvegardes restent distincts.",
                    ja: "対象として記載されたオンラインデータの削除は確認されました。他の端末やバックアップは別扱いとなります。",
                    ru: "Перечисленный онлайн-контент подтверждённо очищен; другие устройства и резервные копии обрабатываются отдельно.",
                    es: "Se confirmó el borrado del contenido en línea indicado; otros dispositivos y copias de seguridad siguen siendo independientes.",
                    ko: "목록에 표시된 온라인 콘텐츠의 삭제가 확인되었습니다. 다른 기기와 백업은 별도로 처리됩니다.",
                    de: "Die aufgeführten Online-Inhalte wurden bestätigt gelöscht; andere Geräte und Backups gelten getrennt."
                ), "progress")
            }
            if let progress = value.progress {
                text(language.pick(
                    en: "Online cleanup: ",
                    zh: "线上清理：",
                    fr: "Nettoyage en ligne : ",
                    ja: "オンライン削除：",
                    ru: "Онлайн-очистка: ",
                    es: "Limpieza en línea: ",
                    ko: "온라인 정리: ",
                    de: "Online-Bereinigung: "
                ) + status(progress.onlineStatus ?? progress.status), "progress")
                let confirmed = progress.steps.filter { $0.state == .confirmed }.count
                text(language.pick(
                    en: "Listed areas confirmed: \(confirmed) of \(progress.steps.count).",
                    zh: "已核实清理范围：\(confirmed)/\(progress.steps.count)。",
                    fr: "Zones confirmées : \(confirmed) sur \(progress.steps.count).",
                    ja: "確認済みの対象領域：\(confirmed)/\(progress.steps.count)。",
                    ru: "Подтверждено разделов: \(confirmed) из \(progress.steps.count).",
                    es: "Áreas confirmadas: \(confirmed) de \(progress.steps.count).",
                    ko: "확인된 정리 영역: \(confirmed)/\(progress.steps.count).",
                    de: "Bestätigte Bereiche: \(confirmed) von \(progress.steps.count)."
                ), "areas")
            }
            if let outcome = value.nativeOutcome {
                text(language.pick(
                    en: "This device: ",
                    zh: "本机清理：",
                    fr: "Cet appareil : ",
                    ja: "この端末：",
                    ru: "Это устройство: ",
                    es: "Este dispositivo: ",
                    ko: "이 기기: ",
                    de: "Dieses Gerät: "
                ) + nativeStatus(outcome), "native")
            }
            if let device = value.deviceState {
                text(language.pick(
                    en: "Original device receipt: ",
                    zh: "原设备回执：",
                    fr: "Accusé de réception de l’appareil : ",
                    ja: "端末の削除確認記録：",
                    ru: "Подтверждение устройства: ",
                    es: "Confirmación del dispositivo: ",
                    ko: "기기 확인 기록: ",
                    de: "Gerätebestätigung: "
                ) + deviceStatus(device), "deviceReceipt")
            }
            if value.controlsFinalized {
                text(language.pick(
                    en: "Original private cleanup records on this device were removed and verified. Only a nonsecret terminal hash marker remains.",
                    zh: "本机原有私有清理记录已移除并核验，仅保留无秘密的终态哈希标记。",
                    fr: "Les journaux privés de nettoyage sur cet appareil ont été supprimés et vérifiés. Seul un marqueur de hachage final non secret subsiste.",
                    ja: "この端末の非公開の削除記録は消去・確認されました。機密を含まない最終ハッシュ標識のみが残ります。",
                    ru: "Локальные служебные записи очистки на этом устройстве удалены и проверены. Остался только несекретный итоговый хэш-маркер.",
                    es: "Los registros privados de limpieza de este dispositivo se eliminaron y verificaron. Solo queda un marcador hash final no secreto.",
                    ko: "이 기기의 비공개 정리 기록이 삭제 및 확인되었습니다. 비밀 정보가 없는 최종 해시 표식만 남습니다.",
                    de: "Die privaten Bereinigungsprotokolle auf diesem Gerät wurden entfernt und geprüft. Es bleibt nur eine nicht geheime Abschluss-Hash-Markierung."
                ), "controls")
            } else if value.controlsPending {
                text(language.pick(
                    en: "Original recovery records are retained until server content, this device's receipt and exact local record checks are all verified.",
                    zh: "原恢复记录仍保留，需核实服务端内容、本机回执及确切本机记录后才能收口。",
                    fr: "Les enregistrements de reprise sont conservés tant que le contenu serveur, l’accusé de cet appareil et les vérifications locales ne sont pas tous confirmés.",
                    ja: "サーバー上のデータ、この端末の完了確認、ローカル記録の照合がすべて確認されるまで復旧用記録が保持されます。",
                    ru: "Записи восстановления сохраняются, пока не будут подтверждены очистка на сервере, отчёт этого устройства и локальная проверка.",
                    es: "Los registros de recuperación se conservan hasta confirmar el contenido del servidor, el acuse de este dispositivo y las comprobaciones locales.",
                    ko: "서버 콘텐츠, 이 기기의 확인 기록 및 로컬 기록 검증이 모두 완료될 때까지 복구 기록이 유지됩니다.",
                    de: "Wiederherstellungsprotokolle bleiben erhalten, bis Serverinhalte, Gerätebestätigung und lokale Prüfungen vollständig bestätigt sind."
                ), "controls")
            }
            if value.canReview {
                button(language.pick(
                    en: "Review account deletion",
                    zh: "查看注销范围",
                    fr: "Examiner la suppression du compte",
                    ja: "アカウント削除の範囲を確認",
                    ru: "Просмотреть детали удаления",
                    es: "Revisar eliminación de cuenta",
                    ko: "계정 삭제 범위 확인",
                    de: "Kontolöschung prüfen"
                ), .review, "review")
            }
            if value.canConfirm {
                Toggle(language.pick(
                    en: "I understand that this deletes this G2C account and its data.",
                    zh: "我已了解，此操作会注销本 G2C 账号并删除其数据。",
                    fr: "Je comprends que cela supprime ce compte G2C et ses données.",
                    ja: "この G2C アカウントとデータが削除されることを理解しました。",
                    ru: "Я понимаю, что этот аккаунт G2C и его данные будут удалены.",
                    es: "Entiendo que esto elimina esta cuenta G2C y sus datos.",
                    ko: "이 G2C 계정과 데이터가 삭제됨을 이해했습니다.",
                    de: "Mir ist bewusst, dass dieses G2C-Konto und seine Daten gelöscht werden."
                ), isOn: $confirmation)
                    .accessibilityIdentifier("account.cleanup.consent")
                Button(role: .destructive) { confirmation = false; host.perform(.confirm) } label: {
                    RunReadableText(text: language.pick(
                        en: "Confirm account deletion",
                        zh: "确认注销账号",
                        fr: "Confirmer la suppression du compte",
                        ja: "アカウント削除を確定",
                        ru: "Подтвердить удаление аккаунта",
                        es: "Confirmar eliminación de cuenta",
                        ko: "계정 삭제 확인",
                        de: "Kontolöschung bestätigen"
                    ))
                        .frame(minHeight: 44)
                }.disabled(host.busy || !confirmation).accessibilityIdentifier("account.cleanup.confirm")
                if value.appleDeclined {
                    text(AccountCleanupAppleCopy.notice(language), "apple.notice")
                    Button(role: .destructive) { host.perform(.confirmWithoutApple) } label: {
                        RunReadableText(text: AccountCleanupAppleCopy.deleteAnyway(language)).frame(minHeight: 44)
                    }.disabled(host.busy).accessibilityIdentifier("account.cleanup.apple.anyway")
                    Button { host.dismissAppleChoice() } label: {
                        RunReadableText(text: AccountCleanupAppleCopy.back(language)).frame(minHeight: 44)
                    }.disabled(host.busy).accessibilityIdentifier("account.cleanup.apple.back")
                }
            }
            if value.canRead {
                button(language.pick(
                    en: "Check original cleanup",
                    zh: "核对原清理操作",
                    fr: "Vérifier le nettoyage initial",
                    ja: "元の削除処理を確認",
                    ru: "Проверить исходную очистку",
                    es: "Comprobar limpieza original",
                    ko: "기존 정리 작업 확인",
                    de: "Ursprüngliche Bereinigung prüfen"
                ), .checkOriginal, "read")
            }
            if value.canCleanDevice {
                button(language.pick(
                    en: "Clear this device's account data",
                    zh: "清理本机账号数据",
                    fr: "Effacer les données du compte sur cet appareil",
                    ja: "この端末のアカウントデータを消去",
                    ru: "Очистить данные аккаунта на устройстве",
                    es: "Borrar los datos de la cuenta en este dispositivo",
                    ko: "이 기기의 계정 데이터 지우기",
                    de: "Kontodaten auf diesem Gerät löschen"
                ), .cleanDevice, "cleanDevice")
            }
            if value.canReportDevice {
                button(language.pick(
                    en: "Send this device's verified result",
                    zh: "提交本机已核实的清理结果",
                    fr: "Envoyer le résultat vérifié de cet appareil",
                    ja: "この端末の確認済み結果を送信",
                    ru: "Отправить подтверждённый результат устройства",
                    es: "Enviar resultado verificado de este dispositivo",
                    ko: "이 기기의 확인된 정리 결과 전송",
                    de: "Bestätigtes Geräteergebnis senden"
                ), .reportDevice, "reportDevice")
            }
            if value.canReadDevice {
                button(language.pick(
                    en: "Check original device cleanup",
                    zh: "核对原设备清理",
                    fr: "Vérifier le nettoyage de l’appareil",
                    ja: "元の端末削除を確認",
                    ru: "Проверить очистку устройства",
                    es: "Comprobar limpieza del dispositivo",
                    ko: "기존 기기 정리 확인",
                    de: "Gerätebereinigung prüfen"
                ), .checkDevice, "readDevice")
            }
            if value.canFinalizeControls {
                button(language.pick(
                    en: "Verify and finish private cleanup records",
                    zh: "核验并收口私有清理记录",
                    fr: "Vérifier et finaliser les journaux de nettoyage",
                    ja: "非公開の削除記録を確認して完了",
                    ru: "Проверить и закрыть служебные записи очистки",
                    es: "Verificar y finalizar los registros privados de limpieza",
                    ko: "비공개 정리 기록 확인 및 마무리",
                    de: "Private Bereinigungsprotokolle prüfen und abschließen"
                ), .finalizeControls, "finalizeControls")
            }
        } header: {
            ShellSectionHeading(title: language.pick(
                en: "Account deletion",
                zh: "账号注销",
                fr: "Suppression du compte",
                ja: "アカウント削除",
                ru: "Удаление аккаунта",
                es: "Eliminación de cuenta",
                ko: "계정 삭제",
                de: "Kontolöschung"
            )).accessibilityIdentifier("account.cleanup.heading")
        }
    }
    private func text(_ value: String, _ id: String) -> some View {
        RunReadableText(text: value).frame(maxWidth: .infinity, alignment: .leading)
            .accessibilityIdentifier("account.cleanup." + id)
    }
    private func button(_ title: String, _ command: AccountCleanupCommand, _ id: String) -> some View {
        Button { host.perform(command) } label: { RunReadableText(text: title).frame(minHeight: 44) }
            .disabled(host.busy).accessibilityIdentifier("account.cleanup." + id)
    }
    private func status(_ value: AccountCleanupStatus) -> String {
        switch value {
        case .awaitingConfirmation:
            language.pick(
                en: "Awaiting your confirmation",
                zh: "等待本人确认",
                fr: "En attente de votre confirmation",
                ja: "ご本人の確認待ち",
                ru: "Ожидание вашего подтверждения",
                es: "Esperando tu confirmación",
                ko: "본인 확인 대기 중",
                de: "Wartet auf deine Bestätigung"
            )
        case .blocked:
            language.pick(en: "Blocked", zh: "受阻", fr: "Bloqué", ja: "保留中", ru: "Заблокировано", es: "Bloqueado", ko: "차단됨", de: "Blockiert")
        case .inProgress:
            language.pick(en: "In progress", zh: "进行中", fr: "En cours", ja: "進行中", ru: "Выполняется", es: "En curso", ko: "진행 중", de: "In Bearbeitung")
        case .unknown:
            language.pick(en: "Unknown", zh: "未知", fr: "Inconnu", ja: "不明", ru: "Неизвестно", es: "Desconocido", ko: "알 수 없음", de: "Unbekannt")
        case .failed:
            language.pick(en: "Failed", zh: "失败", fr: "Échec", ja: "失敗", ru: "Ошибка", es: "Fallido", ko: "실패", de: "Fehlgeschlagen")
        case .complete:
            language.pick(
                en: "Confirmed for the listed online domains",
                zh: "列出的线上范围已核实",
                fr: "Confirmé pour les domaines en ligne listés",
                ja: "記載されたオンライン領域の確認済み",
                ru: "Подтверждено для указанных онлайн-разделов",
                es: "Confirmado para las áreas en línea indicadas",
                ko: "목록의 온라인 영역 확인 완료",
                de: "Für die aufgeführten Online-Bereiche bestätigt"
            )
        }
    }
    private func stepStatus(_ value: AccountCleanupStepState) -> String {
        switch value {
        case .pending:
            language.pick(en: "Pending", zh: "待处理", fr: "En attente", ja: "待機中", ru: "Ожидает", es: "Pendiente", ko: "대기 중", de: "Ausstehend")
        case .inProgress:
            language.pick(en: "In progress", zh: "进行中", fr: "En cours", ja: "進行中", ru: "Выполняется", es: "En curso", ko: "진행 중", de: "In Bearbeitung")
        case .unknown:
            language.pick(en: "Unknown", zh: "未知", fr: "Inconnu", ja: "不明", ru: "Неизвестно", es: "Desconocido", ko: "알 수 없음", de: "Unbekannt")
        case .failed:
            language.pick(en: "Failed", zh: "失败", fr: "Échec", ja: "失敗", ru: "Ошибка", es: "Fallido", ko: "실패", de: "Fehlgeschlagen")
        case .confirmed:
            language.pick(en: "Confirmed", zh: "已核实", fr: "Confirmé", ja: "確認済み", ru: "Подтверждено", es: "Confirmado", ko: "확인됨", de: "Bestätigt")
        }
    }
    private func nativeStatus(_ value: DeviceCleanupNativeOutcome) -> String {
        switch value {
        case .unknown:
            language.pick(en: "Unknown", zh: "未知", fr: "Inconnu", ja: "不明", ru: "Неизвестно", es: "Desconocido", ko: "알 수 없음", de: "Unbekannt")
        case .failed:
            language.pick(en: "Failed", zh: "失败", fr: "Échec", ja: "失敗", ru: "Ошибка", es: "Fallido", ko: "실패", de: "Fehlgeschlagen")
        case .confirmed:
            language.pick(
                en: "The original local targets are clear",
                zh: "原调用指定的本机目标已清理",
                fr: "Les cibles locales initiales sont effacées",
                ja: "指定された端末内データは消去済みです",
                ru: "Исходные локальные данные очищены",
                es: "Los objetivos locales originales están limpios",
                ko: "지정된 로컬 대상이 정리되었습니다",
                de: "Die ursprünglichen lokalen Ziele wurden gelöscht"
            )
        }
    }
    private func deviceStatus(_ value: DeviceCleanupResultState) -> String {
        switch value {
        case .pending:
            language.pick(en: "Pending", zh: "待回执", fr: "En attente", ja: "確認待ち", ru: "Ожидает подтверждения", es: "Pendiente", ko: "응답 대기 중", de: "Ausstehend")
        case .unknown:
            language.pick(en: "Unknown", zh: "未知", fr: "Inconnu", ja: "不明", ru: "Неизвестно", es: "Desconocido", ko: "알 수 없음", de: "Unbekannt")
        case .failed:
            language.pick(en: "Failed", zh: "失败", fr: "Échec", ja: "失敗", ru: "Ошибка", es: "Fallido", ko: "실패", de: "Fehlgeschlagen")
        case .confirmed:
            language.pick(
                en: "Acknowledged for this device",
                zh: "本机回执已确认",
                fr: "Confirmé pour cet appareil",
                ja: "この端末での完了を確認済み",
                ru: "Подтверждено для этого устройства",
                es: "Confirmado para este dispositivo",
                ko: "이 기기의 처리가 확인됨",
                de: "Für dieses Gerät bestätigt"
            )
        }
    }
}
#endif
