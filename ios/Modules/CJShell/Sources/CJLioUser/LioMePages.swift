import Foundation

/// The App's ICP filing number (#3433), shown in Settings > About. Fixed text, no switch. The number is the same
/// across all app languages and is not translated; only the label is.
enum LioIcpFiling {
    static let number = "粤ICP备2026210160号-2A"
    /// The public MIIT query site. Tapping the row opens it in the system browser; the App itself sends nothing.
    static let queryURL = URL(string: "https://beian.miit.gov.cn/")!

    static let labelCopy = LioMeText(
        "ICP Filing No.", "ICP备案号",
        fr: "N° d’enregistrement ICP",
        ja: "ICP届出番号",
        ru: "Рег. номер ICP",
        es: "N.º de registro ICP",
        ko: "ICP 등록 번호"
    )

    static func label(_ language: LioLanguage) -> String {
        labelCopy.value(language)
    }

    /// The whole line, as VoiceOver reads it and as the tests pin it.
    static func line(_ language: LioLanguage) -> String {
        let prefix = switch language {
        case .english: "ICP Filing No.: "
        case .chinese: "ICP备案号："
        case .french: "N° d’enregistrement ICP : "
        case .japanese: "ICP届出番号："
        case .russian: "Рег. номер ICP: "
        case .spanish: "N.º de registro ICP: "
        case .korean: "ICP 등록 번호: "
        case .german: "ICP-Registrierungsnr.: "
        }
        return prefix + number
    }
}

/// Pure policy-gated logic for the Me language picker (I18N-01 / I18N-02).
/// Defaults strictly to `[.english, .chinese]`; switching language never mutates account or identity state.
public enum LioMeLanguagePickerModel {
    public static func availableLanguages(policy: LioI18nPolicy = .defaultPolicy) -> [LioLanguage] {
        policy.orderedEnabledLanguages
    }

    public static func select(_ requested: LioLanguage, policy: LioI18nPolicy = .defaultPolicy) -> LioLanguage {
        policy.effectiveLanguage(for: requested)
    }

    public static func title(_ language: LioLanguage) -> String {
        switch language {
        case .english: "Language"
        case .chinese: "语言"
        case .french: "Langue"
        case .japanese: "言語"
        case .russian: "Язык"
        case .spanish: "Idioma"
        case .korean: "언어"
        case .german: "Sprache"
        }
    }

    public static func shortLabel(_ language: LioLanguage) -> String {
        switch language {
        case .english: "EN"
        case .chinese: "中文"
        case .french: "FR"
        case .japanese: "日本語"
        case .russian: "RU"
        case .spanish: "ES"
        case .korean: "한국어"
        case .german: "DE"
        }
    }

    public static func accessibilityValue(_ language: LioLanguage) -> String {
        language.nativeDisplayName
    }
}

/// Pure display resolution for `LioMeBilingual`.
/// Preserves the settled English+Chinese stacked look for `en` and `zh-Hans` (zero regression),
/// while displaying a single target-language line for `fr`/`ja`/`ru`/`es`/`ko`/`de` with no EN+ZH stack.
struct LioMeBilingualDisplay: Equatable, Sendable {
    let primary: String
    let secondary: String?
    let accessibilityLabel: String

    static func resolve(language: LioLanguage, en: String, zh: String, localized: String? = nil) -> Self {
        switch language {
        case .english:
            return Self(primary: en, secondary: zh, accessibilityLabel: en)
        case .chinese:
            return Self(primary: en, secondary: zh, accessibilityLabel: zh)
        case .french, .japanese, .russian, .spanish, .korean, .german:
            let single = localized ?? en
            return Self(primary: single, secondary: nil, accessibilityLabel: single)
        }
    }

    static func resolve(language: LioLanguage, copy: LioMeText) -> Self {
        resolve(language: language, en: copy.en, zh: copy.zh, localized: copy.value(language))
    }
}

/// Seven-language strings for Me pages and settings rows (testable on macOS as well as iOS).
enum LioMePagesCopy {
    static let understandingTitle = LioMeText(
        "What Lio knows about you", "Lio 对你的了解",
        fr: "Ce que Lio sait de vous",
        ja: "Lio が知っているあなたのこと",
        ru: "Что Lio знает о вас",
        es: "Lo que Lio sabe de ti",
        ko: "Lio가 아는 나에 대한 정보"
    )
    static let pauseMemory = LioMeText(
        "Pause memory", "暂停记忆",
        fr: "Mettre la mémoire en pause",
        ja: "記憶を一時停止",
        ru: "Приостановить память",
        es: "Pausar memoria",
        ko: "기억 일시중지"
    )
    static let turnOnMemory = LioMeText(
        "Turn on memory", "开启记忆",
        fr: "Activer la mémoire",
        ja: "記憶をオンにする",
        ru: "Включить память",
        es: "Activar memoria",
        ko: "기억 켜기"
    )
    static let deleteAllMemories = LioMeText(
        "Delete all memories", "清空全部",
        fr: "Supprimer toute la mémoire",
        ja: "すべての記憶を削除",
        ru: "Удалить всю память",
        es: "Eliminar todos los recuerdos",
        ko: "모든 기억 삭제"
    )
    static let howLioSeesYou = LioMeText(
        "How Lio sees you", "Lio 眼中的你",
        fr: "Comment Lio vous perçoit",
        ja: "Lio から見たあなた",
        ru: "Каким вас видит Lio",
        es: "Cómo te ve Lio",
        ko: "Lio가 보는 나의 모습"
    )
    static let namePrompt = LioMeText(
        "What should Lio call you?", "Lio 该怎么称呼你？",
        fr: "Comment Lio doit-il vous appeler ?",
        ja: "Lio は何とお呼びすればよいですか？",
        ru: "Как Lio к вам обращаться?",
        es: "¿Cómo quieres que te llame Lio?",
        ko: "Lio가 어떻게 불러 드릴까요?"
    )
    static let birthPrompt = LioMeText(
        "Your birth month and year", "你的出生年月",
        fr: "Votre mois et année de naissance",
        ja: "生まれた年月",
        ru: "Месяц и год рождения",
        es: "Tu mes y año de nacimiento",
        ko: "출생 연월"
    )
    static let exportMyData = LioMeText(
        "Export my data", "导出我的数据",
        fr: "Exporter mes données",
        ja: "データをエクスポート",
        ru: "Экспортировать мои данные",
        es: "Exportar mis datos",
        ko: "내 데이터 내보내기"
    )
    static let account = LioMeText(
        "Account", "账号",
        fr: "Compte", ja: "アカウント", ru: "Аккаунт", es: "Cuenta", ko: "계정"
    )
    static let general = LioMeText(
        "General", "通用",
        fr: "Général", ja: "一般", ru: "Общие", es: "General", ko: "일반"
    )
    static let reminders = LioMeText(
        "Reminders", "提醒",
        fr: "Rappels", ja: "リマインダー", ru: "Напоминания", es: "Recordatorios", ko: "알림"
    )
    static let notifications = LioMeText(
        "Notifications", "通知",
        fr: "Notifications", ja: "通知", ru: "Уведомления", es: "Notificaciones", ko: "알림 설정"
    )
    static let aiAndMemory = LioMeText(
        "AI and memory", "AI 处理与记忆开关",
        fr: "IA et mémoire", ja: "AI と記憶", ru: "ИИ и память", es: "IA y memoria", ko: "AI 및 기억"
    )
    static let aiProcessing = LioMeText(
        "AI processing", "AI 处理",
        fr: "Traitement par IA", ja: "AI 処理", ru: "Обработка ИИ", es: "Procesamiento de IA", ko: "AI 처리"
    )
    static let privacy = LioMeText(
        "Privacy", "隐私",
        fr: "Confidentialité", ja: "プライバシー", ru: "Конфиденциальность", es: "Privacidad", ko: "개인정보"
    )
    static let location = LioMeText(
        "Location", "位置",
        fr: "Localisation", ja: "位置情報", ru: "Геолокация", es: "Ubicación", ko: "위치"
    )
    static let privacyAndData = LioMeText(
        "Privacy and data", "隐私与数据",
        fr: "Confidentialité et données", ja: "プライバシーとデータ",
        ru: "Конфиденциальность и данные", es: "Privacidad y datos", ko: "개인정보 및 데이터"
    )
    static let reportProblem = LioMeText(
        "Report a problem", "反馈问题",
        fr: "Signaler un problème", ja: "問題を報告", ru: "Сообщить о проблеме",
        es: "Informar de un problema", ko: "문제 신고"
    )
    static let helpAndFeedback = LioMeText(
        "Help and feedback", "帮助与反馈",
        fr: "Aide et retours", ja: "ヘルプとフィードバック", ru: "Помощь и отзывы",
        es: "Ayuda y comentarios", ko: "도움말 및 의견"
    )
    static let privacyPolicy = LioMeText(
        "Privacy policy", "隐私政策",
        fr: "Politique de confidentialité", ja: "プライバシーポリシー",
        ru: "Политика конфиденциальности", es: "Política de privacidad", ko: "개인정보 처리방침"
    )
    static let termsOfService = LioMeText(
        "Terms of Service", "服务条款",
        fr: "Conditions d’utilisation", ja: "利用規約",
        ru: "Условия использования", es: "Términos de servicio", ko: "이용약관"
    )
    static let plans = LioMeText(
        "Go2China plans", "Go2China 会员",
        fr: "Offres Go2China", ja: "Go2China プラン", ru: "Тарифы Go2China",
        es: "Planes de Go2China", ko: "Go2China 플랜"
    )
    static let version = LioMeText(
        "Version", "版本",
        fr: "Version", ja: "バージョン", ru: "Версия", es: "Versión", ko: "버전"
    )
    static let about = LioMeText(
        "About", "关于",
        fr: "À propos", ja: "このアプリについて", ru: "О приложении", es: "Acerca de", ko: "정보"
    )
    static let fieldName = LioMeText(
        "Name", "称呼",
        fr: "Nom", ja: "呼び名", ru: "Имя", es: "Nombre", ko: "호칭"
    )
    static let fieldBirth = LioMeText(
        "Birth month and year", "出生年月",
        fr: "Mois et année de naissance", ja: "生年月", ru: "Месяц и год рождения",
        es: "Mes y año de nacimiento", ko: "출생 연월"
    )
    static let personalInfo = LioMeText(
        "Personal information", "个人信息",
        fr: "Informations personnelles", ja: "個人情報", ru: "Личные данные",
        es: "Información personal", ko: "개인 정보"
    )
    static let yourData = LioMeText(
        "Your data", "你的数据",
        fr: "Vos données", ja: "あなたのデータ", ru: "Ваши данные", es: "Tus datos", ko: "내 데이터"
    )
    static let signOut = LioMeText(
        "Sign out", "退出登录",
        fr: "Se déconnecter", ja: "サインアウト", ru: "Выйти", es: "Cerrar sesión", ko: "로그아웃"
    )
    static let deleteAccount = LioMeText(
        "Delete account", "注销账号",
        fr: "Supprimer le compte", ja: "アカウントを削除", ru: "Удалить аккаунт",
        es: "Eliminar cuenta", ko: "계정 삭제"
    )
    static let dangerZone = LioMeText(
        "Danger zone", "危险区",
        fr: "Zone sensible", ja: "ご注意", ru: "Опасная зона", es: "Zona delicada", ko: "주의 구역"
    )

    static func deleteThisTitle(_ l: LioLanguage) -> String {
        switch l {
        case .english: "Delete this?"
        case .chinese: "删除这一条？"
        case .french: "Supprimer cet élément ?"
        case .japanese: "この項目を削除しますか？"
        case .russian: "Удалить эту запись?"
        case .spanish: "¿Eliminar esto?"
        case .korean: "이 항목을 삭제할까요?"
        case .german: "Diesen Eintrag löschen?"
        }
    }
    static func delete(_ l: LioLanguage) -> String {
        switch l {
        case .english: "Delete"
        case .chinese: "删除"
        case .french: "Supprimer"
        case .japanese: "削除"
        case .russian: "Удалить"
        case .spanish: "Eliminar"
        case .korean: "삭제"
        case .german: "Löschen"
        }
    }
    static func deleteItemLabel(_ item: String, _ l: LioLanguage) -> String {
        switch l {
        case .english: "Delete \(item)"
        case .chinese: "删除\(item)"
        case .french: "Supprimer \(item)"
        case .japanese: "\(item) を削除"
        case .russian: "Удалить \(item)"
        case .spanish: "Eliminar \(item)"
        case .korean: "\(item) 삭제"
        case .german: "\(item) löschen"
        }
    }
    static func cancel(_ l: LioLanguage) -> String {
        switch l {
        case .english: "Cancel"
        case .chinese: "取消"
        case .french: "Annuler"
        case .japanese: "キャンセル"
        case .russian: "Отмена"
        case .spanish: "Cancelar"
        case .korean: "취소"
        case .german: "Abbrechen"
        }
    }
    static func deleteAllTitle(_ l: LioLanguage) -> String {
        switch l {
        case .english: "Delete all saved memories?"
        case .chinese: "删除全部已保存的记忆？"
        case .french: "Supprimer toutes les mémoires enregistrées ?"
        case .japanese: "保存された記憶をすべて削除しますか？"
        case .russian: "Удалить все сохранённые воспоминания?"
        case .spanish: "¿Eliminar todos los recuerdos guardados?"
        case .korean: "저장된 기억을 모두 삭제할까요?"
        case .german: "Alle gespeicherten Erinnerungen löschen?"
        }
    }
    static func deleteAll(_ l: LioLanguage) -> String {
        switch l {
        case .english: "Delete all"
        case .chinese: "全部删除"
        case .french: "Tout supprimer"
        case .japanese: "すべて削除"
        case .russian: "Удалить всё"
        case .spanish: "Eliminar todo"
        case .korean: "모두 삭제"
        case .german: "Alle löschen"
        }
    }
    static func ok(_ l: LioLanguage) -> String {
        switch l {
        case .english: "OK"
        case .chinese: "好"
        case .french: "OK"
        case .japanese: "OK"
        case .russian: "ОК"
        case .spanish: "OK"
        case .korean: "확인"
        case .german: "OK"
        }
    }
    static func me(_ l: LioLanguage) -> String {
        switch l {
        case .english: "Me"
        case .chinese: "我的"
        case .french: "Moi"
        case .japanese: "マイページ"
        case .russian: "Профиль"
        case .spanish: "Yo"
        case .korean: "내 정보"
        case .german: "Ich"
        }
    }
    static func changeNameLabel(_ l: LioLanguage) -> String {
        switch l {
        case .english: "Change what Lio calls you"
        case .chinese: "修改 Lio 对你的称呼"
        case .french: "Modifier le nom utilisé par Lio"
        case .japanese: "Lio からの呼び名を変更"
        case .russian: "Изменить, как Lio к вам обращается"
        case .spanish: "Cambiar cómo te llama Lio"
        case .korean: "Lio가 부르는 호칭 변경"
        case .german: "Ändern, wie Lio dich nennt"
        }
    }
    static func profileRefreshFailed(_ l: LioLanguage) -> String {
        switch l {
        case .english: "Couldn’t refresh your profile."
        case .chinese: "暂时无法更新个人资料。"
        case .french: "Impossible d’actualiser votre profil."
        case .japanese: "プロフィールを更新できませんでした。"
        case .russian: "Не удалось обновить профиль."
        case .spanish: "No se pudo actualizar tu perfil."
        case .korean: "프로필을 새로고침하지 못했습니다."
        case .german: "Dein Profil konnte nicht aktualisiert werden."
        }
    }
    static func deletionUnconfirmed(_ l: LioLanguage) -> String {
        switch l {
        case .english: "Deletion isn’t confirmed. Check Memory deletions under Edit."
        case .chinese: "暂时无法确认删除结果。请点「编辑」查看记忆删除记录。"
        case .french: "La suppression n’est pas confirmée. Vérifiez l’historique des suppressions dans Modifier."
        case .japanese: "削除が確定していません。「編集」から削除履歴を確認してください。"
        case .russian: "Удаление не подтверждено. Проверьте раздел удалений в меню «Изменить»."
        case .spanish: "La eliminación no está confirmada. Revisa el historial en Editar."
        case .korean: "삭제가 아직 확정되지 않았습니다. ‘편집’에서 삭제 내역을 확인하세요."
        case .german: "Die Löschung wurde nicht bestätigt. Prüfe die Löschübersicht unter Bearbeiten."
        }
    }
    static func memoryPausedStory(_ l: LioLanguage) -> String {
        switch l {
        case .english: "Only your profile is shown until memory is enabled."
        case .chinese: "记忆未开启，仅显示个人资料。"
        case .french: "Seul votre profil s’affiche tant que la mémoire n’est pas activée."
        case .japanese: "記憶がオフの間はプロフィールのみ表示されます。"
        case .russian: "Пока память выключена, отображается только профиль."
        case .spanish: "Solo se muestra tu perfil hasta que actives la memoria."
        case .korean: "기억을 켜기 전까지는 프로필만 표시됩니다."
        case .german: "Bis die Erinnerung aktiviert ist, wird nur dein Profil angezeigt."
        }
    }
    static func edit(_ l: LioLanguage) -> String {
        switch l {
        case .english: "Edit"
        case .chinese: "编辑"
        case .french: "Modifier"
        case .japanese: "編集"
        case .russian: "Изменить"
        case .spanish: "Editar"
        case .korean: "편집"
        case .german: "Bearbeiten"
        }
    }
    static func manageMemory(_ l: LioLanguage) -> String {
        switch l {
        case .english: "Manage memory"
        case .chinese: "管理记忆"
        case .french: "Gérer la mémoire"
        case .japanese: "記憶を管理"
        case .russian: "Управление памятью"
        case .spanish: "Gestionar memoria"
        case .korean: "기억 관리"
        case .german: "Erinnerungen verwalten"
        }
    }
    static func manageMemoryAndPrivacy(_ l: LioLanguage) -> String {
        switch l {
        case .english: "Manage memory and privacy"
        case .chinese: "管理记忆与隐私"
        case .french: "Gérer la mémoire et la confidentialité"
        case .japanese: "記憶とプライバシーを管理"
        case .russian: "Память и конфиденциальность"
        case .spanish: "Gestionar memoria y privacidad"
        case .korean: "기억 및 개인정보 관리"
        case .german: "Erinnerungen & Datenschutz verwalten"
        }
    }
    static func memoriesUnavailable(_ l: LioLanguage) -> String {
        switch l {
        case .english: "Couldn’t show your memories right now."
        case .chinese: "暂时看不到你的记忆。"
        case .french: "Impossible d’afficher vos mémoires pour le moment."
        case .japanese: "現在、記憶を表示できません。"
        case .russian: "Сейчас не удаётся показать ваши записи памяти."
        case .spanish: "No se pueden mostrar tus recuerdos ahora mismo."
        case .korean: "지금은 기억을 표시할 수 없습니다."
        case .german: "Deine Erinnerungen können gerade nicht angezeigt werden."
        }
    }
    static func tryAgain(_ l: LioLanguage) -> String {
        switch l {
        case .english: "Try again"
        case .chinese: "重试"
        case .french: "Réessayer"
        case .japanese: "やり直す"
        case .russian: "Повторить"
        case .spanish: "Reintentar"
        case .korean: "다시 시도"
        case .german: "Erneut versuchen"
        }
    }
    static func nothingRememberedYet(_ l: LioLanguage) -> String {
        switch l {
        case .english: "Nothing remembered yet. Tell Lio what you like when you chat."
        case .chinese: "还没有记住的内容。聊天时告诉 Lio 你喜欢什么。"
        case .french: "Rien n’est encore retenu. Dites à Lio ce que vous aimez dans le chat."
        case .japanese: "まだ覚えていることはありません。チャットで好みを伝えてみてください。"
        case .russian: "Пока ничего не запомнено. Расскажите Lio в чате, что вам нравится."
        case .spanish: "Aún no hay recuerdos guardados. Cuéntale a Lio lo que te gusta en el chat."
        case .korean: "아직 기억된 내용이 없습니다. 채팅에서 좋아하는 것을 Lio에게 알려 주세요."
        case .german: "Noch nichts gemerkt. Erzähl Lio im Chat, was dir gefällt."
        }
    }
    static func opensEditPage(_ l: LioLanguage) -> String {
        switch l {
        case .english: "Opens the edit page"
        case .chinese: "打开编辑页"
        case .french: "Ouvre la page de modification"
        case .japanese: "編集ページを開きます"
        case .russian: "Открывает страницу редактирования"
        case .spanish: "Abre la página de edición"
        case .korean: "편집 페이지를 엽니다"
        case .german: "Öffnet die Bearbeitungsseite"
        }
    }
    static func youFilledThisIn(_ l: LioLanguage) -> String {
        switch l {
        case .english: "You filled this in"
        case .chinese: "你填的"
        case .french: "Renseigné par vous"
        case .japanese: "あなたが入力"
        case .russian: "Указано вами"
        case .spanish: "Completado por ti"
        case .korean: "직접 입력함"
        case .german: "Von dir angegeben"
        }
    }
    static func deactivated(_ l: LioLanguage) -> String {
        switch l {
        case .english: "Deactivated"
        case .chinese: "已停用"
        case .french: "Désactivé"
        case .japanese: "停止中"
        case .russian: "Отключено"
        case .spanish: "Desactivado"
        case .korean: "비활성화됨"
        case .german: "Deaktiviert"
        }
    }
    static func detailChangedConflict(_ l: LioLanguage) -> String {
        switch l {
        case .english: "This detail changed elsewhere. Nothing was deleted. Review it before deleting."
        case .chinese: "这项资料已在别处更改，本次没有删除。请核对后再确认删除。"
        case .french: "Cet élément a changé ailleurs. Rien n’a été supprimé. Vérifiez-le avant de supprimer."
        case .japanese: "この項目は別の場所で変更されたため削除されませんでした。内容を見てから削除してください。"
        case .russian: "Эта запись изменилась в другом месте. Ничего не удалено. Проверьте её перед удалением."
        case .spanish: "Este dato cambió en otro sitio. No se eliminó nada. Revísalo antes de borrarlo."
        case .korean: "이 항목이 다른 곳에서 변경되어 삭제되지 않았습니다. 확인 후 다시 삭제하세요."
        case .german: "Dieser Eintrag wurde anderswo geändert. Nichts wurde gelöscht. Prüfe ihn vor dem Löschen."
        }
    }
    static func openMemoryDeletionFailed(_ l: LioLanguage) -> String {
        switch l {
        case .english: "Couldn’t open memory deletion. Try again."
        case .chinese: "暂时无法删除这条记忆，请再试一次。"
        case .french: "Impossible d’ouvrir la suppression. Réessayez."
        case .japanese: "削除画面を開けませんでした。もう一度お試しください。"
        case .russian: "Не удалось открыть удаление записи. Повторите попытку."
        case .spanish: "No se pudo abrir la eliminación. Inténtalo de nuevo."
        case .korean: "삭제 화면을 열지 못했습니다. 다시 시도해 주세요."
        case .german: "Löschen konnte nicht geöffnet werden. Bitte erneut versuchen."
        }
    }
    static func removalMessage(text: String, asksAgain: Bool, _ l: LioLanguage) -> String {
        let base = switch l {
        case .english: "“\(text)” will be deleted from your profile. Your memories, chats and trips stay."
        case .chinese: "「\(text)」会从你的个人信息里删除。记忆、聊天和行程不受影响。"
        case .french: "« \(text) » sera supprimé de votre profil. Vos mémoires, discussions et voyages restent conservés."
        case .japanese: "「\(text)」をプロフィールから削除します。記憶・チャット・旅行はそのまま残ります。"
        case .russian: "«\(text)» будет удалено из профиля. Память, чаты и поездки сохранятся."
        case .spanish: "“\(text)” se eliminará de tu perfil. Tus recuerdos, chats y viajes se conservan."
        case .korean: "“\(text)”이(가) 프로필에서 삭제됩니다. 기억, 채팅, 여행은 그대로 유지됩니다."
        case .german: "„\(text)“ wird aus deinem Profil entfernt. Deine Erinnerungen, Chats und Reisen bleiben erhalten."
        }
        guard asksAgain else { return base }
        let suffix = switch l {
        case .english: " We’ll ask you again the next time you open the app."
        case .chinese: "下次打开 App 时会再问你。"
        case .french: " Nous vous le redemanderons à la prochaine ouverture de l’app."
        case .japanese: "次回アプリを開いたときに改めてお尋ねします。"
        case .russian: " Мы спросим снова при следующем открытии приложения."
        case .spanish: " Te lo volveremos a preguntar la próxima vez que abras la app."
        case .korean: " 다음에 앱을 열 때 다시 여쭤보겠습니다."
        case .german: " Beim nächsten Öffnen der App fragen wir noch einmal."
        }
        return base + suffix
    }
    static func clearScope(_ l: LioLanguage) -> String {
        switch l {
        case .english: "Every memory saved to this account is deleted one by one, including deactivated ones. Deleting a memory also clears trip suggestions and unsaved drafts for this account. Your account, profile, chats and saved trips stay. Backups roll off after 30 days, and other services may still have their own copies. This can’t be undone."
        case .chinese: "会逐条删除这个账号保存的全部记忆，包括已停用的。删除记忆也会清理此账号的行程建议和未保存草稿。账号、个人信息、聊天和已保存行程会保留。备份按 30 天滚动消除，其他服务可能仍保有各自的副本。删除后无法恢复。"
        case .french: "Chaque mémoire enregistrée sur ce compte est supprimée une par une, y compris celles qui sont désactivées. Cela efface aussi les suggestions de voyage et les brouillons non enregistrés de ce compte. Votre compte, profil, discussions et voyages enregistrés restent conservés. Les sauvegardes sont purgées sous 30 jours, et d’autres services peuvent garder leurs propres copies. Action irréversible."
        case .japanese: "停止中のものを含め、このアカウントに保存されたすべての記憶を 1 件ずつ削除します。削除すると、このアカウントの旅行の提案や未保存の下書きも消去されます。アカウント、プロフィール、チャット、保存済みの旅行は残ります。バックアップは 30 日で順次消去され、他サービスが独自のコピーを保持している場合があります。この操作は取り消せません。"
        case .russian: "Каждая запись памяти этого аккаунта, включая отключённые, удаляется по очереди. Вместе с ней очищаются предложения поездок и несохранённые черновики аккаунта. Аккаунт, профиль, чаты и сохранённые поездки остаются. Резервные копии удаляются через 30 дней; сторонние сервисы могут хранить собственные копии. Действие необратимо."
        case .spanish: "Cada recuerdo guardado en esta cuenta se elimina uno por uno, incluidos los desactivados. Esto también borra sugerencias de viaje y borradores sin guardar de esta cuenta. Tu cuenta, perfil, chats y viajes guardados se conservan. Las copias de seguridad se eliminan tras 30 días y otros servicios pueden conservar las suyas. No se puede deshacer."
        case .korean: "비활성화된 항목을 포함해 이 계정에 저장된 모든 기억을 하나씩 삭제합니다. 삭제 시 이 계정의 여행 제안과 저장되지 않은 초안도 함께 지워집니다. 계정, 프로필, 채팅, 저장된 여행은 유지됩니다. 백업은 30일 후 순차 삭제되며 다른 서비스는 별도의 사본을 보유할 수 있습니다. 이 작업은 되돌릴 수 없습니다."
        case .german: "Jede gespeicherte Erinnerung dieses Kontos wird einzeln gelöscht, einschließlich deaktivierter Einträge. Dabei werden auch Reisevorschläge und ungespeicherte Entwürfe dieses Kontos entfernt. Konto, Profil, Chats und gespeicherte Reisen bleiben erhalten. Backups laufen nach 30 Tagen aus; andere Dienste verwalten eigene Kopien. Dies kann nicht rückgängig gemacht werden."
        }
    }
    static func clearDone(_ l: LioLanguage) -> String {
        switch l {
        case .english: "Your saved memories were deleted."
        case .chinese: "已保存的记忆已删除。"
        case .french: "Vos mémoires enregistrées ont été supprimées."
        case .japanese: "保存された記憶を削除しました。"
        case .russian: "Сохранённые записи памяти удалены."
        case .spanish: "Se eliminaron tus recuerdos guardados."
        case .korean: "저장된 기억이 삭제되었습니다."
        case .german: "Deine gespeicherten Erinnerungen wurden gelöscht."
        }
    }
    static func clearStoppedRemaining(_ remaining: Int, _ l: LioLanguage) -> String {
        switch l {
        case .english:
            LioLocalizer.interpolate(
                LioPluralForms(
                    one: "Deleting stopped. 1 memory may not be deleted yet. Tap Edit to check it, then try again.",
                    other: "Deleting stopped. {count} memories may not be deleted yet. Tap Edit to check them, then try again."
                ).resolve(count: remaining, for: .english),
                arguments: ["count": String(remaining)]
            )
        case .chinese:
            "删除中断了，还有 \(remaining) 条可能未删除。可以点「编辑」查看后再试。"
        case .french:
            LioLocalizer.interpolate(
                LioPluralForms(
                    one: "Suppression interrompue. {count} mémoire n’a peut-être pas encore été supprimée. Touchez Modifier pour vérifier puis réessayez.",
                    other: "Suppression interrompue. {count} mémoires n’ont peut-être pas encore été supprimées. Touchez Modifier pour vérifier puis réessayez."
                ).resolve(count: remaining, for: .french),
                arguments: ["count": String(remaining)]
            )
        case .japanese:
            "削除が中断されました。あと \(remaining) 件が削除されていない可能性があります。「編集」で確認してからやり直してください。"
        case .russian:
            LioLocalizer.interpolate(
                LioPluralForms(
                    one: "Удаление прервано. {count} запись, возможно, ещё не удалена. Нажмите «Изменить», чтобы проверить и повторить.",
                    few: "Удаление прервано. {count} записи, возможно, ещё не удалены. Нажмите «Изменить», чтобы проверить и повторить.",
                    many: "Удаление прервано. {count} записей, возможно, ещё не удалены. Нажмите «Изменить», чтобы проверить и повторить.",
                    other: "Удаление прервано. {count} записей, возможно, ещё не удалены. Нажмите «Изменить», чтобы проверить и повторить."
                ).resolve(count: remaining, for: .russian),
                arguments: ["count": String(remaining)]
            )
        case .spanish:
            LioLocalizer.interpolate(
                LioPluralForms(
                    one: "Se detuvo la eliminación. Puede que {count} recuerdo aún no se haya borrado. Toca Editar para comprobarlo y reinténtalo.",
                    other: "Se detuvo la eliminación. Puede que {count} recuerdos aún no se hayan borrado. Toca Editar para comprobarlos y reinténtalo."
                ).resolve(count: remaining, for: .spanish),
                arguments: ["count": String(remaining)]
            )
        case .korean:
            "삭제가 중단되었습니다. \(remaining)건이 아직 삭제되지 않았을 수 있습니다. ‘편집’에서 확인한 뒤 다시 시도해 주세요."
        case .german:
            LioLocalizer.interpolate(
                LioPluralForms(
                    one: "Löschen angehalten. {count} Erinnerung wurde möglicherweise noch nicht gelöscht. Tippe auf Bearbeiten zum Prüfen und versuche es erneut.",
                    other: "Löschen angehalten. {count} Erinnerungen wurden möglicherweise noch nicht gelöscht. Tippe auf Bearbeiten zum Prüfen und versuche es erneut."
                ).resolve(count: remaining, for: .german),
                arguments: ["count": String(remaining)]
            )
        }
    }
    static func clearStoppedUnknown(_ l: LioLanguage) -> String {
        switch l {
        case .english: "Deleting stopped. Some memories may not be deleted yet."
        case .chinese: "删除中断了，可能还有记忆未删除。"
        case .french: "Suppression interrompue. Certaines mémoires n’ont peut-être pas encore été supprimées."
        case .japanese: "削除が中断されました。一部の記憶が削除されていない可能性があります。"
        case .russian: "Удаление прервано. Часть записей, возможно, ещё не удалена."
        case .spanish: "Se detuvo la eliminación. Puede que algunos recuerdos aún no se hayan borrado."
        case .korean: "삭제가 중단되었습니다. 일부 기억이 아직 삭제되지 않았을 수 있습니다."
        case .german: "Löschen angehalten. Einige Erinnerungen wurden möglicherweise noch nicht gelöscht."
        }
    }
    static func done(_ l: LioLanguage) -> String {
        switch l {
        case .english: "Done"
        case .chinese: "完成"
        case .french: "Terminé"
        case .japanese: "完了"
        case .russian: "Готово"
        case .spanish: "Listo"
        case .korean: "완료"
        case .german: "Fertig"
        }
    }
    static func yourNamePlaceholder(_ l: LioLanguage) -> String {
        switch l {
        case .english: "Your name"
        case .chinese: "你的称呼"
        case .french: "Votre nom"
        case .japanese: "呼び名"
        case .russian: "Ваше имя"
        case .spanish: "Tu nombre"
        case .korean: "이름 또는 호칭"
        case .german: "Dein Name"
        }
    }
    static func nameLengthHint(_ l: LioLanguage) -> String {
        switch l {
        case .english: "1 to 30 characters."
        case .chinese: "1–30 字。"
        case .french: "1 à 30 caractères."
        case .japanese: "1〜30 文字。"
        case .russian: "От 1 до 30 символов."
        case .spanish: "De 1 a 30 caracteres."
        case .korean: "1~30자."
        case .german: "1 bis 30 Zeichen."
        }
    }
    static func save(_ l: LioLanguage) -> String {
        switch l {
        case .english: "Save"
        case .chinese: "保存"
        case .french: "Enregistrer"
        case .japanese: "保存"
        case .russian: "Сохранить"
        case .spanish: "Guardar"
        case .korean: "저장"
        case .german: "Speichern"
        }
    }
    static func year(_ l: LioLanguage) -> String {
        switch l {
        case .english: "Year"
        case .chinese: "年"
        case .french: "Année"
        case .japanese: "年"
        case .russian: "Год"
        case .spanish: "Año"
        case .korean: "연도"
        case .german: "Jahr"
        }
    }
    static func month(_ l: LioLanguage) -> String {
        switch l {
        case .english: "Month"
        case .chinese: "月"
        case .french: "Mois"
        case .japanese: "月"
        case .russian: "Месяц"
        case .spanish: "Mes"
        case .korean: "월"
        case .german: "Monat"
        }
    }
    static func birthPrivacyNote(_ l: LioLanguage) -> String {
        switch l {
        case .english: "Only the month and year are kept. They are not shown to anyone else."
        case .chinese: "只保存年和月，不对外展示。"
        case .french: "Seuls le mois et l’année sont conservés. Ils ne sont montrés à personne d’autre."
        case .japanese: "年と月のみ保存され、他の人には表示されません。"
        case .russian: "Сохраняются только месяц и год. Другим пользователям они не показываются."
        case .spanish: "Solo se guardan el mes y el año. No se muestran a nadie más."
        case .korean: "연도와 월만 저장되며 다른 사람에게는 표시되지 않습니다."
        case .german: "Es werden nur Monat und Jahr gespeichert und niemandem sonst angezeigt."
        }
    }
    static func exportBody(_ l: LioLanguage) -> String {
        switch l {
        case .english: "Other requests (including deleting an early access application or emails with us): email admin@go2china.space. We first check that you are using the same email address or account you used when you gave us the information, reply within 15 business days, and complete the request within 30 days at the latest."
        case .chinese: "其他请求（包括删除抢先体验申请、邮件往来）：发邮件到 admin@go2china.space。我们会先核对你就是当时提交信息时使用的邮箱或账号，在 15 个工作日内答复，最迟 30 天内处理完。"
        case .french: "Autres demandes (y compris la suppression d’une demande d’accès anticipé ou de nos échanges par e-mail) : écrivez à admin@go2china.space. Nous confirmons d’abord que vous utilisez la même adresse e-mail ou le même compte, nous répondons sous 15 jours ouvrables et nous traitons la demande sous 30 jours au plus tard."
        case .japanese: "その他のご依頼（先行利用の申込やメール履歴の削除を含む）：admin@go2china.space までメールでご連絡ください。ご登録時のメールまたはアカウントと同一であることを確認のうえ、15 営業日以内に回答し、遅くとも 30 日以内に対応します。"
        case .russian: "Другие запросы (включая удаление заявки на ранний доступ или переписки): напишите на admin@go2china.space. Сначала мы убедимся, что вы обращаетесь с той же почты или аккаунта, ответим в течение 15 рабочих дней и выполним запрос не позднее 30 дней."
        case .spanish: "Otras solicitudes (incluida la eliminación de una solicitud de acceso anticipado o de correos con nosotros): escribe a admin@go2china.space. Primero confirmamos que usas el mismo correo o cuenta, respondemos en 15 días hábiles y completamos la solicitud en un máximo de 30 días."
        case .korean: "기타 요청(사전 체험 신청 또는 이메일 내역 삭제 포함): admin@go2china.space로 이메일을 보내 주세요. 정보를 제출할 때 사용한 동일한 이메일 또는 계정인지 먼저 확인한 뒤 영업일 기준 15일 이내에 답변하고 늦어도 30일 이내에 처리합니다."
        case .german: "Weitere Anfragen (einschließlich Löschung einer Early-Access-Anfrage oder unseres E-Mail-Verkehrs): schreibe an admin@go2china.space. Wir prüfen zunächst, dass du dieselbe E-Mail-Adresse oder dasselbe Konto nutzt, antworten innerhalb von 15 Werktagen und schließen die Anfrage spätestens binnen 30 Tagen ab."
        }
    }
    static func demoRepliesOnly(_ l: LioLanguage) -> String {
        switch l {
        case .english: "Sample replies only"
        case .chinese: "仅提供演示回答"
        case .french: "Réponses d’exemple uniquement"
        case .japanese: "サンプル回答のみ"
        case .russian: "Только тестовые ответы"
        case .spanish: "Solo respuestas de ejemplo"
        case .korean: "예시 답변만 제공"
        case .german: "Nur Beispielantworten"
        }
    }
    static func reviewLocationSettings(_ l: LioLanguage) -> String {
        switch l {
        case .english: "Review location settings"
        case .chinese: "请检查位置设置"
        case .french: "Vérifiez les réglages de localisation"
        case .japanese: "位置情報の設定を見直してください"
        case .russian: "Проверьте настройки геолокации"
        case .spanish: "Revisa los ajustes de ubicación"
        case .korean: "위치 설정을 확인하세요"
        case .german: "Standorteinstellungen prüfen"
        }
    }
    static func reportProblemNote(_ l: LioLanguage) -> String {
        switch l {
        case .english: "Email a screenshot, the copied issue record and the time to admin@go2china.space."
        case .chinese: "请将截图、复制的问题记录和发生时间发送邮件至 admin@go2china.space。"
        case .french: "Envoyez une capture d’écran, le journal copié et l’heure à admin@go2china.space."
        case .japanese: "スクリーンショット、コピーした問題記録、発生時刻を admin@go2china.space までメールでお送りください。"
        case .russian: "Отправьте скриншот, скопированную запись проблемы и время на admin@go2china.space."
        case .spanish: "Envía una captura, el registro copiado y la hora a admin@go2china.space."
        case .korean: "스크린샷, 복사한 문제 기록, 발생 시각을 admin@go2china.space로 보내 주세요."
        case .german: "Sende einen Screenshot, den kopierten Problembericht und die Uhrzeit per E-Mail an admin@go2china.space."
        }
    }
    static func copied(_ l: LioLanguage) -> String {
        switch l {
        case .english: "Copied"
        case .chinese: "已复制"
        case .french: "Copié"
        case .japanese: "コピーしました"
        case .russian: "Скопировано"
        case .spanish: "Copiado"
        case .korean: "복사됨"
        case .german: "Kopiert"
        }
    }
    static func copyIssueRecord(_ l: LioLanguage) -> String {
        switch l {
        case .english: "Copy issue record"
        case .chinese: "复制问题记录"
        case .french: "Copier le journal du problème"
        case .japanese: "問題記録をコピー"
        case .russian: "Скопировать запись проблемы"
        case .spanish: "Copiar registro del problema"
        case .korean: "문제 기록 복사"
        case .german: "Problembericht kopieren"
        }
    }
    static func settings(_ l: LioLanguage) -> String {
        switch l {
        case .english: "Settings"
        case .chinese: "设置"
        case .french: "Réglages"
        case .japanese: "設定"
        case .russian: "Настройки"
        case .spanish: "Ajustes"
        case .korean: "설정"
        case .german: "Einstellungen"
        }
    }
    static func notSet(_ l: LioLanguage) -> String {
        switch l {
        case .english: "Not set"
        case .chinese: "未设置"
        case .french: "Non renseigné"
        case .japanese: "未設定"
        case .russian: "Не указано"
        case .spanish: "Sin definir"
        case .korean: "미설정"
        case .german: "Nicht festgelegt"
        }
    }
    static func signOutNote(_ l: LioLanguage) -> String {
        switch l {
        case .english: "Signing out keeps your account. You can sign in again later."
        case .chinese: "退出登录不会删除账号，之后可以再次登录。"
        case .french: "La déconnexion conserve votre compte. Vous pourrez vous reconnecter plus tard."
        case .japanese: "サインアウトしてもアカウントは残ります。後で再度サインインできます。"
        case .russian: "При выходе аккаунт сохраняется. Вы сможете войти снова позже."
        case .spanish: "Cerrar sesión conserva tu cuenta. Podrás volver a iniciar sesión más tarde."
        case .korean: "로그아웃해도 계정은 유지됩니다. 나중에 다시 로그인할 수 있습니다."
        case .german: "Beim Abmelden bleibt dein Konto erhalten. Du kannst dich später wieder anmelden."
        }
    }
    static func deleteAccountNote(_ l: LioLanguage) -> String {
        switch l {
        case .english: "Deletion starts after you confirm on the next page. Cleanup takes a while, and that page shows its progress. It covers this account’s chats, trips, memories and feedback. Backups keep deleted data for up to 30 days, and other services manage their own copies."
        case .chinese: "在下一页确认后才会开始注销。清理需要一些时间，进度会显示在那一页。注销范围包括这个账号的聊天、行程、记忆和反馈。备份里的数据最长保留 30 天，其他服务的副本由各自管理。"
        case .french: "La suppression commence après confirmation sur la page suivante. Le nettoyage prend un peu de temps et sa progression s’affiche sur cette page. Elle couvre les discussions, voyages, mémoires et retours de ce compte. Les sauvegardes conservent les données supprimées jusqu’à 30 jours, et les autres services gèrent leurs propres copies."
        case .japanese: "次のページで確認した後に削除が始まります。整理には少し時間がかかり、進捗はそのページに表示されます。対象はこのアカウントのチャット、旅行、記憶、フィードバックです。バックアップには最大 30 日間保持され、他サービスのコピーは各サービスが管理します。"
        case .russian: "Удаление начнётся после подтверждения на следующей странице. Очистка занимает время, её ход отображается там же. Она охватывает чаты, поездки, память и отзывы этого аккаунта. В резервных копиях удалённые данные хранятся до 30 дней; сторонние сервисы управляют своими копиями отдельно."
        case .spanish: "La eliminación empieza tras confirmar en la página siguiente. La limpieza tarda un poco y su progreso se muestra ahí. Incluye los chats, viajes, recuerdos y comentarios de esta cuenta. Las copias de seguridad guardan los datos eliminados hasta 30 días y otros servicios gestionan sus propias copias."
        case .korean: "다음 페이지에서 확인한 뒤에 삭제가 시작됩니다. 정리에는 시간이 걸리며 진행 상황이 해당 페이지에 표시됩니다. 이 계정의 채팅, 여행, 기억, 의견이 포함됩니다. 백업에는 삭제된 데이터가 최대 30일간 보관되며 다른 서비스는 별도의 사본을 관리합니다."
        case .german: "Die Löschung beginnt erst nach deiner Bestätigung auf der nächsten Seite. Die Bereinigung dauert etwas und zeigt dort ihren Fortschritt. Sie umfasst Chats, Reisen, Erinnerungen und Feedback dieses Kontos. Backups bewahren gelöschte Daten bis zu 30 Tage auf; andere Dienste verwalten ihre eigenen Kopien."
        }
    }
    static func signOutConfirm(_ l: LioLanguage) -> String {
        switch l {
        case .english: "Sign out?"
        case .chinese: "退出登录？"
        case .french: "Se déconnecter ?"
        case .japanese: "サインアウトしますか？"
        case .russian: "Выйти из аккаунта?"
        case .spanish: "¿Cerrar sesión?"
        case .korean: "로그아웃할까요?"
        case .german: "Abmelden?"
        }
    }
    static func previewTerms(_ l: LioLanguage) -> String {
        switch l {
        case .english: "Terms and demo information"
        case .chinese: "协议与内部演示说明"
        case .french: "Conditions et infos de démo"
        case .japanese: "規約とデモ情報"
        case .russian: "Условия и сведения о демо"
        case .spanish: "Términos e información de demo"
        case .korean: "약관 및 데모 안내"
        case .german: "Bedingungen und Demo-Hinweise"
        }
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
                    LioMeBilingual(language, LioIcpFiling.labelCopy)
                        .frame(maxWidth: .infinity, alignment: .leading)
                    Text(verbatim: LioIcpFiling.number)
                        .foregroundStyle(LioTheme.ink)
                        .multilineTextAlignment(.leading)
                        .fixedSize(horizontal: false, vertical: true)
                        .frame(maxWidth: .infinity, alignment: .leading)
                }
                .frame(maxWidth: .infinity, alignment: .leading)
                Image(systemName: "arrow.up.right.square").font(.footnote)
                    .foregroundStyle(LioTheme.inkSecondary).accessibilityHidden(true)
            }
            .padding(.vertical, 4)
            .frame(maxWidth: .infinity, minHeight: 52, alignment: .leading)
            .contentShape(Rectangle())
        }
        .buttonStyle(.plain)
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
    /// Rollout policy controlling which languages appear in pickers (defaults strictly to `en` + `zh-Hans`).
    public let i18nPolicy: LioI18nPolicy

    public var enabledLanguages: [LioLanguage] { i18nPolicy.orderedEnabledLanguages }

    public func effectiveLanguage(for requested: LioLanguage) -> LioLanguage {
        i18nPolicy.effectiveLanguage(for: requested)
    }

    public init<General: View, About: View>(
        deletion: AnyView? = nil, signOut: (@MainActor () -> Void)? = nil, profile: LioMeProfileSource? = nil,
        memory: (any LioUnderstandingMemoryControlling)? = nil,
        memoryDeletion: (@MainActor () -> AnyView?)? = nil,
        i18nPolicy: LioI18nPolicy = .defaultPolicy,
        @ViewBuilder general: () -> General, @ViewBuilder about: () -> About
    ) {
        self.general = AnyView(general())
        self.about = AnyView(about())
        self.deletion = deletion
        self.signOut = signOut
        self.profile = profile
        self.memory = memory
        self.memoryDeletion = memoryDeletion
        self.i18nPolicy = i18nPolicy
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

/// Policy-gated 7-language picker for Me / Settings (I18N-01 / I18N-02).
/// Under `.defaultPolicy`, only English and Simplified Chinese are exposed.
/// Changing language only invokes `onSelect` with a clamped language and never resets account/identity state.
public struct LioMeLanguagePicker: View {
    let language: LioLanguage
    let policy: LioI18nPolicy
    var showsIcon: Bool = true
    let onSelect: (LioLanguage) -> Void
    @Environment(\.dynamicTypeSize) private var typeSize

    public init(language: LioLanguage, policy: LioI18nPolicy = .defaultPolicy,
                showsIcon: Bool = true, onSelect: @escaping (LioLanguage) -> Void) {
        self.language = language
        self.policy = policy
        self.showsIcon = showsIcon
        self.onSelect = onSelect
    }

    public var body: some View {
        let choices = LioMeLanguagePickerModel.availableLanguages(policy: policy)
        let shown = LioMeLanguagePickerModel.select(language, policy: policy)
        let title = LioMeLanguagePickerModel.title(shown)
        Menu {
            Picker(title, selection: Binding(
                get: { shown },
                set: { onSelect(LioMeLanguagePickerModel.select($0, policy: policy)) }
            )) {
                ForEach(choices, id: \.self) { option in
                    Text(verbatim: option.nativeDisplayName).tag(option)
                }
            }
        } label: {
            let stacked = showsIcon && typeSize.isAccessibilitySize
            let layout = stacked
                ? AnyLayout(VStackLayout(alignment: .leading, spacing: 4))
                : AnyLayout(HStackLayout(spacing: showsIcon ? 12 : nil))
            layout {
                HStack(spacing: 12) {
                    if showsIcon { LioMeRowIcon("globe") }
                    Text(verbatim: title)
                        .foregroundStyle(LioTheme.ink)
                        .fixedSize(horizontal: false, vertical: true)
                }
                if !stacked { Spacer(minLength: 8) }
                HStack(spacing: showsIcon ? 12 : nil) {
                    Text(verbatim: shown.nativeDisplayName)
                        .foregroundStyle(LioTheme.inkSecondary)
                        .fixedSize(horizontal: !stacked, vertical: true)
                    if stacked { Spacer(minLength: 8) }
                    Image(systemName: "chevron.up.chevron.down").font(.caption)
                        .foregroundStyle(showsIcon ? AnyShapeStyle(LioTheme.inkSecondary) : AnyShapeStyle(.tint))
                        .accessibilityHidden(true)
                }
            }
            .padding(.vertical, 4)
            .frame(maxWidth: showsIcon ? .infinity : nil, minHeight: 44, alignment: .leading)
            .contentShape(Rectangle())
        }
        .accessibilityLabel(title)
        .accessibilityValue(LioMeLanguagePickerModel.accessibilityValue(shown))
        .accessibilityIdentifier("lio.language")
    }
}

extension EnvironmentValues {
    @Entry public var lioI18nPolicy: LioI18nPolicy = .defaultPolicy
    @Entry var lioMeSession: LioSessionAvailability? = nil
    var lioMePages: LioMePages? {
        get { self[LioMePagesKey.self] }
        set { self[LioMePagesKey.self] = newValue }
    }
}

public extension View {
    func lioMePages(_ pages: LioMePages?) -> some View { environment(\.lioMePages, pages) }
}

/// For `en` and `zh-Hans`, keeps English on top and Chinese underneath (#2136).
/// For `fr`/`ja`/`ru`/`es`/`ko`, renders a single target-language line with no EN+ZH double stack.
struct LioMeBilingual: View {
    let language: LioLanguage
    let en: String
    let zh: String
    let localized: String?
    var font: Font = .body
    var color: Color = LioTheme.ink
    var secondaryColor: Color = LioTheme.inkSecondary

    init(_ language: LioLanguage, _ en: String, _ zh: String, font: Font = .body,
         color: Color = LioTheme.ink, secondaryColor: Color = LioTheme.inkSecondary) {
        self.language = language
        self.en = en
        self.zh = zh
        self.localized = nil
        self.font = font
        self.color = color
        self.secondaryColor = secondaryColor
    }

    init(_ language: LioLanguage, _ copy: LioMeText, font: Font = .body,
         color: Color = LioTheme.ink, secondaryColor: Color = LioTheme.inkSecondary) {
        self.language = language
        self.en = copy.en
        self.zh = copy.zh
        self.localized = copy.value(language)
        self.font = font
        self.color = color
        self.secondaryColor = secondaryColor
    }

    var body: some View {
        let display = LioMeBilingualDisplay.resolve(language: language, en: en, zh: zh, localized: localized)
        VStack(alignment: .leading, spacing: 1) {
            Text(verbatim: display.primary).font(font).foregroundStyle(color)
            if let secondary = display.secondary {
                Text(verbatim: secondary).font(.footnote).foregroundStyle(secondaryColor)
            }
        }
        .multilineTextAlignment(.leading)
        .fixedSize(horizontal: false, vertical: true)
        .accessibilityElement(children: .ignore)
        .accessibilityLabel(display.accessibilityLabel)
    }
}

private struct LioMeSectionTitle: View {
    let language: LioLanguage
    let copy: LioMeText

    var body: some View {
        // Section titles sit directly on the glowing canvas or `paper`; `ink` keeps both bilingual lines WCAG AA/AAA.
        LioMeBilingual(language, copy, font: .subheadline.weight(.semibold), color: LioTheme.ink, secondaryColor: LioTheme.ink)
            .textCase(nil)
            .accessibilityAddTraits(.isHeader)
    }
}

/// A settings or list row: icon well, full-width wrapping localized/bilingual title, and optional trailing symbol.
private struct LioMeRowLabel: View {
    let language: LioLanguage
    let symbol: String
    let copy: LioMeText
    var trailingSymbol: String? = nil

    var body: some View {
        HStack(spacing: 12) {
            LioMeRowIcon(symbol)
            LioMeBilingual(language, copy)
                .frame(maxWidth: .infinity, alignment: .leading)
            if let trailingSymbol {
                Image(systemName: trailingSymbol)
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

/// Eager grouped-card page container for Settings (#3441): avoids lazy `List` unmounting off-screen rows
/// during AX5 Dynamic Type audits.
struct LioSettingsScrollPage<Content: View>: View {
    @ViewBuilder let content: () -> Content

    var body: some View {
        ScrollView {
            VStack(alignment: .leading, spacing: LioTheme.Spacing.md) {
                content()
            }
            .frame(maxWidth: LioGlassMetrics.maxBarWidth, alignment: .leading)
            .padding(.horizontal, LioTheme.Spacing.md)
            .padding(.vertical, LioTheme.Spacing.md)
            .frame(maxWidth: .infinity, alignment: .top)
        }
        .lioPageCanvas()
        .accessibilityIdentifier("lio.settings.scroll")
    }
}

struct LioSettingsGroupCard<Header: View, Content: View>: View {
    private let header: Header
    private let content: Content

    init(@ViewBuilder header: () -> Header, @ViewBuilder content: () -> Content) {
        self.header = header()
        self.content = content()
    }

    init(@ViewBuilder content: () -> Content) where Header == EmptyView {
        self.header = EmptyView()
        self.content = content()
    }

    var body: some View {
        VStack(alignment: .leading, spacing: LioTheme.Spacing.xs) {
            if Header.self != EmptyView.self {
                header
                    .padding(.horizontal, LioTheme.Spacing.xs)
            }
            VStack(alignment: .leading, spacing: LioTheme.Spacing.xs) {
                content
            }
            .padding(.horizontal, LioTheme.Spacing.md)
            .padding(.vertical, LioTheme.Spacing.sm)
            .frame(maxWidth: .infinity, alignment: .leading)
            .lioCard(RoundedRectangle(cornerRadius: LioTheme.Radius.card, style: .continuous))
        }
        .frame(maxWidth: .infinity, alignment: .leading)
    }
}

struct LioSettingsRowDivider: View {
    var body: some View {
        Divider()
            .overlay(LioTheme.hairline)
            .accessibilityHidden(true)
    }
}

/// Gives `LioChatArchiveLink`'s `Label` the shared Settings row layout, full width, and multi-line wrapping
/// inside eager `ScrollView` cards (#3441).
struct LioSettingsArchiveLabelStyle: LabelStyle {
    func makeBody(configuration: Configuration) -> some View {
        HStack(spacing: LioTheme.Spacing.sm) {
            configuration.icon
                .font(.body.weight(.semibold))
                .foregroundStyle(LioTheme.ink)
                .frame(width: 36, height: 36)
                .background(LioTheme.surfaceSunken, in: RoundedRectangle(cornerRadius: LioTheme.Radius.small))
                .accessibilityHidden(true)
            configuration.title
                .font(.body)
                .foregroundStyle(LioTheme.ink)
                .multilineTextAlignment(.leading)
                .fixedSize(horizontal: false, vertical: true)
                .frame(maxWidth: .infinity, alignment: .leading)
            Image(systemName: "chevron.forward")
                .font(.footnote.weight(.semibold))
                .foregroundStyle(LioTheme.inkSecondary)
                .accessibilityHidden(true)
        }
        .padding(.vertical, LioTheme.Spacing.xxs)
        .frame(maxWidth: .infinity, minHeight: 52, alignment: .leading)
        .contentShape(Rectangle())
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
    @State private var sealTrigger = 0
    @State private var profileBeforeEditor: LioMeProfile?
    @Environment(\.accessibilityReduceMotion) private var reduceMotion
    @Environment(LioRouter.self) private var router: LioRouter?
    @Environment(\.lioConsent) private var consent
    @Environment(\.lioConsentSessionIsCurrent) private var sessionIsCurrent
    @Environment(\.lioMyCardsEnabled) private var myCardsEnabledOverride
    @Environment(\.lioMyCardsSources) private var explicitMyCardsSources
    @Environment(\.lioRoadbookDirectory) private var roadbookDirectory
    @Environment(\.scenePhase) private var phase
    @Environment(\.dynamicTypeSize) private var typeSize
    @Environment(\.lioOpenOfflineEmergencyCard) private var openOfflineEmergencyCard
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
                    NavigationLink {
                        LioLivingView(language: language)
                    } label: {
                        LioLivingEntryTile(language: language)
                    }
                    .buttonStyle(.plain)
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
            .lioPageCanvas()
            .toolbar(.hidden, for: .navigationBar)
        }
        .tint(LioTheme.vermilion)
        .environment(\.lioI18nPolicy, pages.i18nPolicy)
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
            await myCardsModel.reloadAsync()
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
        .sheet(isPresented: $renaming, onDismiss: {
            if let before = profileBeforeEditor, let after = currentProfile, before != after {
                sealTrigger += 1
            }
            profileBeforeEditor = nil
            presentRequestedMemory()
        }) {
            LioMeNameEditor(language: language, model: profile)
        }
        .sheet(isPresented: $editingProfile, onDismiss: {
            if let before = profileBeforeEditor, let after = currentProfile, before != after {
                sealTrigger += 1
            }
            profileBeforeEditor = nil
            presentRequestedMemory()
        }) {
            LioMeEditPage(language: language, model: profile, openMemories: openMemoriesAfterEditing)
        }
        .onChange(of: renaming) { _, isOpen in
            if isOpen { profileBeforeEditor = currentProfile }
        }
        .onChange(of: editingProfile) { _, isOpen in
            if isOpen { profileBeforeEditor = currentProfile }
        }
        .lioSealCelebration(
            trigger: sealTrigger,
            text: language.text("已定", "已定"),
            sub: "SAVED",
            accessibilityLabel: language.text("Saved", "已保存")
        )
        .onChange(of: router?.memoryRequest, initial: true) { _, request in
            if request != nil { presentRequestedMemory() }
        }
        .alert(LioMePagesCopy.deleteThisTitle(language),
               isPresented: Binding(get: { removing != nil }, set: { if !$0 { removing = nil } }),
               presenting: removing) { pending in
            Button(LioMePagesCopy.delete(language), role: .destructive) {
                deleteConfirmed(pending.row, from: pending.shown)
            }
            Button(LioMePagesCopy.cancel(language), role: .cancel) {}
        } message: { pending in
            Text(removalMessage(pending.row))
        }
        .alert(LioMePagesCopy.deleteAllTitle(language), isPresented: $confirmingClear) {
            Button(LioMePagesCopy.deleteAll(language), role: .destructive) { clearAll() }
            Button(LioMePagesCopy.cancel(language), role: .cancel) {}
        } message: {
            Text(clearScope)
        }
        .alert(notice ?? "", isPresented: Binding(get: { notice != nil }, set: { if !$0 { notice = nil } })) {
            Button(LioMePagesCopy.ok(language), role: .cancel) {}
        }
        .alert(LioMemoryConsentCopy.settingFailed(language), isPresented: $couldNotSavePause) {
            Button(LioMePagesCopy.ok(language), role: .cancel) {}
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
                Text(verbatim: name ?? LioMePagesCopy.me(language))
                    .lioScaledFont(23, weight: .heavy, relativeTo: .title2)
                    .fixedSize(horizontal: false, vertical: true)
                if currentProfile != nil, profile.editable {
                    Button { renaming = true } label: {
                        Image(systemName: "pencil").font(.subheadline.bold()).dynamicTypeSize(...DynamicTypeSize.xxxLarge)
                            .frame(width: 28, height: 28).lioFloatingSurface(Circle(), interactive: true, style: .clear)
                            .frame(width: 44, height: 44).contentShape(Rectangle())
                    }
                    .disabled(editingDisabled)
                    .accessibilityLabel(LioMePagesCopy.changeNameLabel(language))
                    .accessibilityIdentifier("lio.me.name")
                }
                Spacer(minLength: 4)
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
            .foregroundStyle(LioGlassPalette.selected)
            if avatar.notice != nil { LioAvatarStatus(language: language, model: avatar) }
            if profile.readFailed {
                Text(LioMePagesCopy.profileRefreshFailed(language))
                    .font(.subheadline).foregroundStyle(LioTheme.ink)
                    .fixedSize(horizontal: false, vertical: true)
            }
        }
    }

    private var storyStatus: String? {
        if waitingForClear {
            return LioMePagesCopy.deletionUnconfirmed(language)
        }
        if consent?.memoryUnsynced != nil { return LioMemoryConsentCopy.syncing(language) }
        if !LioMeUnderstanding.canSummarize(consent) {
            return LioMePagesCopy.memoryPausedStory(language)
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
                    .accessibilityLabel(LioMePagesCopy.edit(language))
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
                                .navigationTitle(LioMePagesCopy.manageMemory(language))
                                .navigationBarTitleDisplayMode(.inline)
                                .toolbar(.visible, for: .navigationBar)
                                .lioHidesTabBar()
                                .onAppear { managingMemory = true }
                                .onDisappear { managingMemory = false }
                        } label: {
                            Label(LioMePagesCopy.manageMemoryAndPrivacy(language), systemImage: "lock.shield")
                                .multilineTextAlignment(.leading)
                                .fixedSize(horizontal: false, vertical: true)
                                .padding(.vertical, 8)
                                .padding(.horizontal, 12)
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
        .lioPageCanvas()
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
        .animation(LioMemoryCapsuleMotion.animation(reduceMotion: reduceMotion), value: items.map(\.id))
    }

    @ViewBuilder private func cardItem(_ item: LioMeCardItem, shown: LioMeProfile?) -> some View {
        switch item {
        case .part(let part):
            partTitle(part)
        case .group(let kind):
            LioMeBilingual(language, kind.localizedCopy(), font: .footnote.weight(.semibold), color: LioTheme.inkSecondary)
                .accessibilityAddTraits(.isHeader)
                .accessibilityIdentifier("lio.me.understanding.group.\(kind.rawValue)")
                .listRowSeparator(.hidden, edges: .bottom)
        case .row(let row):
            rowView(row, shown: shown)
                .transition(LioMemoryCapsuleMotion.transition(reduceMotion: reduceMotion))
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
                Text(LioMePagesCopy.memoriesUnavailable(language))
                    .font(.subheadline).foregroundStyle(LioTheme.inkSecondary)
                    .fixedSize(horizontal: false, vertical: true)
                    .accessibilityIdentifier("lio.me.understanding.failed")
                if let memory = pages.memory {
                    Button {
                        Task { await readMemories(memory) }
                    } label: {
                        Text(LioMePagesCopy.tryAgain(language))
                            .font(.body.weight(.semibold)).foregroundStyle(LioTheme.vermilion)
                            .fixedSize(horizontal: false, vertical: true)
                            .frame(minHeight: 44, alignment: .leading)
                            .contentShape(Rectangle())
                    }
                    .buttonStyle(.borderless)
                    .disabled(clearing)
                }
            }
        case .empty:
            if waitingForClear {
                Text(LioMePagesCopy.deletionUnconfirmed(language))
                    .font(.subheadline).foregroundStyle(LioTheme.inkSecondary)
                    .fixedSize(horizontal: false, vertical: true)
                    .accessibilityIdentifier("lio.me.understanding.unconfirmed")
            } else {
                Text(LioMePagesCopy.nothingRememberedYet(language))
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
        return layout {
            LioMeBilingual(language, part.localizedCopy(), font: .headline)
                .accessibilityAddTraits(.isHeader)
                .accessibilityIdentifier("lio.me.understanding.part.\(part.rawValue)")
            if !typeSize.isAccessibilitySize { Spacer(minLength: 0) }
            if part == .remembers, memoryPage != nil {
                Button { showingMemory = true } label: {
                    Text(LioMePagesCopy.edit(language))
                        .font(.body.weight(.semibold)).foregroundStyle(LioTheme.vermilion)
                        .multilineTextAlignment(typeSize.isAccessibilitySize ? .leading : .trailing)
                        .fixedSize(horizontal: false, vertical: true)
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
            .accessibilityHint(LioMePagesCopy.opensEditPage(language))
            .accessibilityIdentifier("lio.me.understanding.open")
        } else {
            titleText(updated)
        }
    }

    private func titleText(_ updated: String?) -> some View {
        VStack(alignment: .leading, spacing: LioTheme.Spacing.xxs) {
            LioMeBilingual(language, LioMePagesCopy.understandingTitle,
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
                    Label(LioMePagesCopy.delete(language), systemImage: "trash")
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
        .accessibilityLabel(LioMePagesCopy.deleteItemLabel(row.text, language))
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
                    Text(verbatim: row.source ?? LioMePagesCopy.youFilledThisIn(language))
                    if row.deactivated { Text(LioMePagesCopy.deactivated(language)) }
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
                notice = LioMePagesCopy.detailChangedConflict(language)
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
                notice = LioMePagesCopy.openMemoryDeletionFailed(language)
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
                        LioMeRowLabel(language: language, symbol: "pause.circle", copy: LioMePagesCopy.pauseMemory)
                    }
                    .buttonStyle(.plain)
                    .accessibilityIdentifier("lio.me.understanding.pause")
                } else {
                    // Turning memory on is agreeing, so it happens on the page that says what that means.
                    NavigationLink {
                        LioPrivacyView(language: language, consent: consent)
                    } label: {
                        VStack(alignment: .leading, spacing: LioTheme.Spacing.xxs) {
                            LioMeRowLabel(language: language, symbol: "play.circle", copy: LioMePagesCopy.turnOnMemory)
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
                        LioMeBilingual(language, LioMePagesCopy.deleteAllMemories, color: LioTheme.vermilion)
                        if clearing { Spacer(minLength: 8); ProgressView() }
                    }
                    .padding(.vertical, 4)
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
        LioMePagesCopy.removalMessage(text: row.text, asksAgain: row.field == .name || row.field == .birth, language)
    }

    private var clearScope: String {
        LioMePagesCopy.clearScope(language)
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
                notice = LioMePagesCopy.clearDone(language)
            case .stopped(let remaining?):
                notice = LioMePagesCopy.clearStoppedRemaining(remaining, language)
            case .stopped(nil), .awaitingList:
                notice = LioMePagesCopy.clearStoppedUnknown(language)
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
                LioMeRowLabel(language: language, symbol: "eye", copy: LioMePagesCopy.howLioSeesYou)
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
                Text(LioMePagesCopy.memoriesUnavailable(language))
                    .foregroundStyle(LioTheme.inkSecondary)
                    .frame(maxWidth: .infinity, maxHeight: .infinity)
                    .lioPageCanvas()
                    .toolbar {
                        ToolbarItem(placement: .confirmationAction) {
                            Button(LioMePagesCopy.done(language)) { showingMemory = false }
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
                    TextField(LioMePagesCopy.yourNamePlaceholder(language), text: $text)
                        .focused($focused)
                        .submitLabel(.done)
                        .frame(minHeight: 44)
                        .accessibilityIdentifier("lio.me.name.field")
                } header: {
                    LioMeSectionTitle(language: language, copy: LioMePagesCopy.namePrompt)
                } footer: {
                    VStack(alignment: .leading, spacing: 4) {
                        Text(LioMePagesCopy.nameLengthHint(language))
                        if failed { Text(model.editFailureMessage(language)) }
                    }
                    .foregroundStyle(LioTheme.ink)
                }
                .lioRow()
            }
            .lioPage()
            .navigationBarTitleDisplayMode(.inline)
            .toolbar {
                ToolbarItem(placement: .cancellationAction) {
                    Button(LioMePagesCopy.cancel(language)) { dismiss() }.disabled(model.saving)
                }
                ToolbarItem(placement: .confirmationAction) {
                    Button(LioMePagesCopy.save(language)) {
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
                    Picker(LioMePagesCopy.year(language), selection: $year) {
                        ForEach(years.reversed(), id: \.self) { Text(verbatim: String($0)).tag($0) }
                    }
                    Picker(LioMePagesCopy.month(language), selection: $month) {
                        ForEach(1...12, id: \.self) { Text(verbatim: String($0)).tag($0) }
                    }
                } header: {
                    LioMeSectionTitle(language: language, copy: LioMePagesCopy.birthPrompt)
                } footer: {
                    VStack(alignment: .leading, spacing: 4) {
                        Text(LioMePagesCopy.birthPrivacyNote(language))
                        if failed { Text(model.editFailureMessage(language)) }
                    }
                    .foregroundStyle(LioTheme.ink)
                }
                .lioRow()
            }
            .lioPage()
            .navigationBarTitleDisplayMode(.inline)
            .toolbar {
                ToolbarItem(placement: .cancellationAction) {
                    Button(LioMePagesCopy.cancel(language)) { dismiss() }.disabled(model.saving)
                }
                ToolbarItem(placement: .confirmationAction) {
                    Button(LioMePagesCopy.save(language)) {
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
    static let termsOfService = URL(string: "https://go2china.space/terms")!
    static let website = URL(string: "https://go2china.space")!
}

/// There is no in-app export yet, so this is text and not a button: the way to ask, in the words of the privacy
/// policy (section 8).
private struct LioMeExportNote: View {
    let language: LioLanguage

    var body: some View {
        VStack(alignment: .leading, spacing: LioTheme.Spacing.xxs) {
            LioMeBilingual(language, LioMePagesCopy.exportMyData)
            Text(verbatim: LioMePagesCopy.exportBody(language))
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
            LioMeRowLabel(language: language, symbol: "person.crop.circle", copy: LioMePagesCopy.account,
                          trailingSymbol: "chevron.forward")
        }
        .buttonStyle(.plain)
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
        let hasPrivacyRow = consent != nil || chatReviewConsent != nil
        LioSettingsScrollPage {
            if isDemo {
                LioSettingsGroupCard {
                    Text(LioMePagesCopy.demoRepliesOnly(language))
                        .foregroundStyle(LioTheme.ink)
                        .multilineTextAlignment(.leading)
                        .fixedSize(horizontal: false, vertical: true)
                        .frame(maxWidth: .infinity, alignment: .leading)
                }
            }
            LioSettingsGroupCard {
                LioMeAccountLink(language: language, pages: pages)
            }
            LioSettingsGroupCard {
                LioMeSectionTitle(language: language, copy: LioMePagesCopy.general)
            } content: {
                pages.general
            }
            if let archive {
                LioSettingsGroupCard {
                    LioChatArchiveLink(archive: archive, language: language)
                        .labelStyle(LioSettingsArchiveLabelStyle())
                        .buttonStyle(.plain)
                        .frame(maxWidth: .infinity, alignment: .leading)
                }
            }
            LioSettingsGroupCard {
                LioMeSectionTitle(language: language, copy: LioMePagesCopy.notifications)
            } content: {
                if LioReminderFeature.enabledInBuild {
                    NavigationLink {
                        LioRemindersView(language: language, profile: {
                            toolServices.get(LioTravelProfileSource.self)?.read(LioTripDay(date: .now)) ?? LioTravelProfile()
                        })
                    } label: {
                        LioMeRowLabel(language: language, symbol: "bell.badge", copy: LioMePagesCopy.reminders,
                                      trailingSymbol: "chevron.forward")
                    }
                    .buttonStyle(.plain)
                    .accessibilityIdentifier("lio.me.reminders")
                    LioSettingsRowDivider()
                }
                Button {
                    if let url = URL(string: UIApplication.openNotificationSettingsURLString) { openURL(url) }
                } label: {
                    LioMeRowLabel(language: language, symbol: "bell", copy: LioMePagesCopy.notifications)
                }
                .buttonStyle(.plain)
                .accessibilityIdentifier("lio.me.notifications")
            }
            if hasPrivacyRow || locationConsent != nil {
                LioSettingsGroupCard {
                    LioMeSectionTitle(language: language, copy: LioMePagesCopy.privacyAndData)
                } content: {
                    if let consent {
                        NavigationLink {
                            LioPrivacyView(language: language, consent: consent)
                        } label: {
                            LioMeRowLabel(language: language, symbol: "lock.shield",
                                          copy: LioMemoryConsentFeature.enabledInBuild ? LioMePagesCopy.aiAndMemory : LioMePagesCopy.aiProcessing,
                                          trailingSymbol: "chevron.forward")
                        }
                        .buttonStyle(.plain)
                        .accessibilityIdentifier("lio.me.privacy")
                    } else if let chatReviewConsent {
                        NavigationLink {
                            LioChatReviewPrivacyView(language: language, consent: chatReviewConsent)
                        } label: {
                            LioMeRowLabel(language: language, symbol: "lock.shield", copy: LioMePagesCopy.privacy,
                                          trailingSymbol: "chevron.forward")
                        }
                        .buttonStyle(.plain)
                        .accessibilityIdentifier("lio.me.privacy")
                    }
                    if hasPrivacyRow && locationConsent != nil {
                        LioSettingsRowDivider()
                    }
                    if let locationConsent {
                        NavigationLink {
                            LioLocationSettingsView(language: language, consent: locationConsent)
                        } label: {
                            HStack(spacing: 12) {
                                VStack(alignment: .leading, spacing: LioTheme.Spacing.xxs) {
                                    LioMeRowLabel(language: language, symbol: "location", copy: LioMePagesCopy.location)
                                    if locationConsent.withdrawalIssue != nil {
                                        Text(LioMePagesCopy.reviewLocationSettings(language))
                                            .font(.footnote).foregroundStyle(LioTheme.vermilion)
                                            .multilineTextAlignment(.leading)
                                            .fixedSize(horizontal: false, vertical: true)
                                            .frame(maxWidth: .infinity, alignment: .leading)
                                    }
                                }
                                .frame(maxWidth: .infinity, alignment: .leading)
                                Image(systemName: "chevron.forward")
                                    .font(.footnote.weight(.semibold))
                                    .foregroundStyle(LioTheme.inkSecondary)
                                    .accessibilityHidden(true)
                            }
                            .frame(maxWidth: .infinity, minHeight: 52, alignment: .leading)
                            .contentShape(Rectangle())
                        }
                        .buttonStyle(.plain)
                        .accessibilityIdentifier("lio.me.location")
                    }
                }
            }
            LioSettingsGroupCard {
                LioMeSectionTitle(language: language, copy: LioMePagesCopy.helpAndFeedback)
            } content: {
                VStack(alignment: .leading, spacing: 4) {
                    LioMeBilingual(language, LioMePagesCopy.reportProblem)
                    Text(LioMePagesCopy.reportProblemNote(language))
                        .font(.subheadline).foregroundStyle(LioTheme.inkSecondary)
                        .multilineTextAlignment(.leading)
                        .fixedSize(horizontal: false, vertical: true)
                    if !LioDiagnosticLog.shared.entries.isEmpty {
                        Button {
                            UIPasteboard.general.string = LioDiagnosticLog.shared.text(language)
                            copiedProblemNotes = true
                        } label: {
                            Text(copiedProblemNotes ? LioMePagesCopy.copied(language)
                                                    : LioMePagesCopy.copyIssueRecord(language))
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
            LioSettingsGroupCard {
                LioMeSectionTitle(language: language, copy: LioMePagesCopy.about)
            } content: {
                pages.about
                LioSettingsRowDivider()
                Link(destination: LioMeLinks.termsOfService) {
                    LioMeRowLabel(language: language, symbol: "doc.plaintext", copy: LioMePagesCopy.termsOfService,
                                  trailingSymbol: "arrow.up.right.square")
                }
                .buttonStyle(.plain)
                .accessibilityIdentifier("lio.me.terms-of-service")
                LioSettingsRowDivider()
                Link(destination: LioMeLinks.privacyPolicy) {
                    LioMeRowLabel(language: language, symbol: "doc.text", copy: LioMePagesCopy.privacyPolicy,
                                  trailingSymbol: "arrow.up.right.square")
                }
                .buttonStyle(.plain)
                .accessibilityIdentifier("lio.me.privacy-policy")
                if LioAppStoreReleaseFeature.showsTripPassStore() {
                    LioSettingsRowDivider()
                    NavigationLink {
                        LioSubscriptionView(language: language)
                    } label: {
                        LioMeRowLabel(language: language, symbol: "sparkles", copy: LioMePagesCopy.plans,
                                      trailingSymbol: "chevron.forward")
                    }
                    .buttonStyle(.plain)
                    .accessibilityIdentifier("lio.me.subscription")
                }
                LioSettingsRowDivider()
                HStack(spacing: 12) {
                    LioMeRowIcon("info")
                    LioMeBilingual(language, LioMePagesCopy.version)
                        .frame(maxWidth: .infinity, alignment: .leading)
                    Text(verbatim: Self.version)
                        .foregroundStyle(LioTheme.inkSecondary)
                        .monospacedDigit()
                        .multilineTextAlignment(.trailing)
                        .fixedSize(horizontal: false, vertical: true)
                }
                .padding(.vertical, 4)
                .frame(maxWidth: .infinity, minHeight: 52, alignment: .leading)
                .accessibilityElement(children: .combine)
                .accessibilityIdentifier("lio.me.version")
                LioSettingsRowDivider()
                LioIcpFilingRow(language: language)
            }
        }
        .environment(\.lioI18nPolicy, pages.i18nPolicy)
        .navigationTitle(LioMePagesCopy.settings(language))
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
                    field(copy: LioMePagesCopy.fieldName, id: "name",
                          value: model.profile?.preferredName ?? LioMePagesCopy.notSet(language)) { renaming = true }
                    field(copy: LioMePagesCopy.fieldBirth, id: "birth",
                          value: model.profile?.birthYearMonth.flatMap { LioMeUnderstanding.birthText($0, language) }
                            ?? LioMePagesCopy.notSet(language)) { editingBirth = true }
                } header: {
                    LioMeSectionTitle(language: language, copy: LioMePagesCopy.personalInfo)
                }
                .lioRow()
            }
            Section {
                LioMeExportNote(language: language)
            } header: {
                LioMeSectionTitle(language: language, copy: LioMePagesCopy.yourData)
            }
            .lioRow()
            if pages.signOut != nil {
                Section {
                    Button { confirmingSignOut = true } label: {
                        LioMeRowLabel(language: language, symbol: "rectangle.portrait.and.arrow.right",
                                      copy: LioMePagesCopy.signOut)
                    }
                    .buttonStyle(.plain)
                    .accessibilityIdentifier("lio.me.sign-out")
                } footer: {
                    Text(LioMePagesCopy.signOutNote(language))
                        .foregroundStyle(LioTheme.ink)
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
                            LioMeBilingual(language, LioMePagesCopy.deleteAccount, color: LioTheme.vermilion)
                        }
                        .padding(.vertical, 4)
                        .frame(minHeight: 52, alignment: .leading)
                    }
                    .accessibilityIdentifier("lio.me.delete-account")
                } header: {
                    LioMeSectionTitle(language: language, copy: LioMePagesCopy.dangerZone)
                } footer: {
                    Text(LioMePagesCopy.deleteAccountNote(language))
                        .foregroundStyle(LioTheme.ink)
                        .accessibilityIdentifier("lio.me.delete-account.note")
                }
                .lioRow()
            }
        }
        .lioPage()
        .environment(\.lioI18nPolicy, pages.i18nPolicy)
        .task(id: LioMeReadKey(owner: (currentPages ?? pages).profile?.owner, session: session, active: true)) {
            if LioMeUnderstandingFeature.enabledInBuild {
                await model.load((currentPages ?? pages).profile, session: session)
            }
        }
        .navigationTitle(LioMePagesCopy.account.value(language))
        .navigationBarTitleDisplayMode(.inline)
        .sheet(isPresented: $renaming) { LioMeNameEditor(language: language, model: model) }
        .sheet(isPresented: $editingBirth) { LioMeBirthEditor(language: language, model: model) }
        .alert(LioMePagesCopy.signOutConfirm(language), isPresented: $confirmingSignOut) {
            Button(LioMePagesCopy.signOut.value(language), role: .destructive) { pages.signOut?() }
            Button(LioMePagesCopy.cancel(language), role: .cancel) {}
        }
    }

    private func field(copy: LioMeText, id: String, value: String, action: @escaping () -> Void) -> some View {
        Button(action: action) {
            VStack(alignment: .leading, spacing: LioTheme.Spacing.xxs) {
                LioMeBilingual(language, copy)
                Text(verbatim: value)
                    .font(.subheadline).foregroundStyle(LioTheme.inkSecondary)
                    .fixedSize(horizontal: false, vertical: true)
            }
            .padding(.vertical, 4)
            .frame(maxWidth: .infinity, minHeight: 52, alignment: .leading)
            .contentShape(Rectangle())
        }
        .buttonStyle(.plain)
        .accessibilityElement(children: .ignore)
        .accessibilityAddTraits(.isButton)
        .accessibilityLabel(copy.value(language))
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
                .init(id: "preview-1",
                      text: LioMeText("I avoid spicy food", "我不吃辣", fr: "J’évite les plats épicés", ja: "辛い食べ物は避けます",
                                      ru: "Я избегаю острой еды", es: "Evito la comida picante", ko: "매운 음식은 피해요").value(language),
                      category: LioMeText("Food preferences", "饮食", fr: "Préférences alimentaires", ja: "食事の好み",
                                          ru: "Питание", es: "Preferencias de comida", ko: "음식 취향").value(language),
                      recordedAt: day, deactivated: false,
                      source: LioMeText("Saved on Dec 15, 2026 · Source: you asked Lio to remember it",
                                        "记于2026年12月15日 · 来源：你让 Lio 记住的",
                                        fr: "Enregistré le 15 déc. 2026 · Source : vous avez demandé à Lio de le retenir",
                                        ja: "2026年12月15日に保存 · 出典：Lio に記録を依頼",
                                        ru: "Сохранено 15 дек. 2026 · Источник: вы попросили Lio запомнить",
                                        es: "Guardado el 15 dic 2026 · Fuente: pediste a Lio que lo recordara",
                                        ko: "2026년 12월 15일 저장 · 출처: Lio에게 기억 요청").value(language)),
                .init(id: "preview-2",
                      text: LioMeText("I prefer slow-paced trips", "我喜欢慢节奏的旅行", fr: "Je préfère les voyages à rythme tranquille",
                                      ja: "ゆったりしたペースの旅行が好きです", ru: "Я предпочитаю спокойный темп поездок",
                                      es: "Prefiero viajes a un ritmo tranquilo", ko: "여유로운 속도의 여행을 선호해요").value(language),
                      category: LioMeText("Travel pace", "节奏", fr: "Rythme", ja: "ペース",
                                          ru: "Темп поездки", es: "Ritmo", ko: "여행 속도").value(language),
                      recordedAt: day.addingTimeInterval(-86_400), deactivated: false,
                      source: LioMeText("Saved on Dec 14, 2026 · Source: this trip’s chat",
                                        "记于2026年12月14日 · 来源：这次行程的对话",
                                        fr: "Enregistré le 14 déc. 2026 · Source : discussion de ce voyage",
                                        ja: "2026年12月14日に保存 · 出典：この旅行のチャット",
                                        ru: "Сохранено 14 дек. 2026 · Источник: чат этой поездки",
                                        es: "Guardado el 14 dic 2026 · Fuente: chat de este viaje",
                                        ko: "2026년 12월 14일 저장 · 출처: 이번 여행 채팅").value(language)),
                .init(id: "preview-3",
                      text: LioMeText("I like museums", "我喜欢博物馆", fr: "J’aime les musées", ja: "博物館が好きです",
                                      ru: "Мне нравятся музеи", es: "Me gustan los museos", ko: "박물관을 좋아해요").value(language),
                      category: LioMeText("Interests", "兴趣", fr: "Centres d’intérêt", ja: "興味",
                                          ru: "Интересы", es: "Intereses", ko: "관심사").value(language),
                      recordedAt: day.addingTimeInterval(-172_800), deactivated: true,
                      source: LioMeText("Saved on Dec 13, 2026 · Source: you asked Lio to remember it",
                                        "记于2026年12月13日 · 来源：你让 Lio 记住的",
                                        fr: "Enregistré le 13 déc. 2026 · Source : vous avez demandé à Lio de le retenir",
                                        ja: "2026年12月13日に保存 · 出典：Lio に記録を依頼",
                                        ru: "Сохранено 13 дек. 2026 · Источник: вы попросили Lio запомнить",
                                        es: "Guardado el 13 dic 2026 · Fuente: pediste a Lio que lo recordara",
                                        ko: "2026년 12월 13일 저장 · 출처: Lio에게 기억 요청").value(language)),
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
                Label(LioMePagesCopy.previewTerms(language), systemImage: "info.circle")
                    .frame(minHeight: 44)
            })
    }
    #endif
}
#endif
