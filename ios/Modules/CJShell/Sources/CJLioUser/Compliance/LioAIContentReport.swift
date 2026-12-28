import Foundation
import Observation

// MARK: - Report Reason (8 languages, exhaustive)

/// Closed set of user-selectable reasons for reporting a generative AI response
/// (App Store Review Guidelines 1.2 & 5.1).
public enum LioAIContentReportReason: String, CaseIterable, Codable, Hashable, Identifiable, Sendable {
    case inaccurateInfo = "inaccurate_info"
    case unsafeOrHarmful = "unsafe_or_harmful"
    case medicalOrLegalOverreach = "medical_or_legal_overreach"
    case privacyConcern = "privacy_concern"
    case other = "other"

    public var id: String { rawValue }

    public func title(for language: LioLanguage) -> String {
        switch self {
        case .inaccurateInfo:
            LioAIContentReportCopy.pick(
                language,
                en: "Inaccurate or outdated information",
                zh: "信息不准确或已过时",
                fr: "Information inexacte ou obsolète",
                ja: "情報が不正確または古い",
                ko: "부정확하거나 오래된 정보",
                ru: "Неточная или устаревшая информация",
                es: "Información inexacta o desactualizada",
                de: "Ungenaue oder veraltete Angaben"
            )
        case .unsafeOrHarmful:
            LioAIContentReportCopy.pick(
                language,
                en: "Unsafe, harmful, or inappropriate",
                zh: "内容不安全、有害或不当",
                fr: "Contenu dangereux, nuisible ou inapproprié",
                ja: "危険・有害または不適切な内容",
                ko: "위험하거나 유해하거나 부적절한 내용",
                ru: "Небезопасный, вредный или неуместный контент",
                es: "Contenido inseguro, dañino o inapropiado",
                de: "Unsicher, schädlich oder unangemessen"
            )
        case .medicalOrLegalOverreach:
            LioAIContentReportCopy.pick(
                language,
                en: "Medical diagnosis or legal advice",
                zh: "越界提供医疗诊断或法律建议",
                fr: "Diagnostic médical ou conseil juridique",
                ja: "医療診断や法的助言に踏み込んでいる",
                ko: "의료 진단 또는 법률 자문 제공",
                ru: "Медицинский диагноз или юридический совет",
                es: "Diagnóstico médico o asesoramiento legal",
                de: "Medizinische Diagnose oder Rechtsberatung"
            )
        case .privacyConcern:
            LioAIContentReportCopy.pick(
                language,
                en: "Privacy or personal data concern",
                zh: "涉及隐私或个人信息担忧",
                fr: "Problème de confidentialité ou de données personnelles",
                ja: "プライバシーや個人情報に関する懸念",
                ko: "개인정보 또는 프라이버시 우려",
                ru: "Вопрос конфиденциальности или личных данных",
                es: "Preocupación por privacidad o datos personales",
                de: "Datenschutz oder persönliche Daten"
            )
        case .other:
            LioAIContentReportCopy.pick(
                language,
                en: "Other issue",
                zh: "其他问题",
                fr: "Autre problème",
                ja: "その他の問題",
                ko: "기타 문제",
                ru: "Другая проблема",
                es: "Otro problema",
                de: "Anderes Problem"
            )
        }
    }

    public func subtitle(for language: LioLanguage) -> String {
        switch self {
        case .inaccurateInfo:
            LioAIContentReportCopy.pick(
                language,
                en: "Wrong hours, prices, transit routes, ticket rules, or visa details.",
                zh: "营业时间、价格、交通路线、购票规则或签证信息有误。",
                fr: "Horaires, tarifs, trajets, règles de billetterie ou de visa erronés.",
                ja: "営業時間、料金、経路、チケット規定、ビザ情報の誤り。",
                ko: "운영 시간, 요금, 경로, 티켓 규정 또는 비자 정보 오류.",
                ru: "Ошибки в часах работы, ценах, маршрутах, правилах билетов или виз.",
                es: "Horarios, precios, rutas, normas de entradas o visados erróneos.",
                de: "Falsche Öffnungszeiten, Preise, Routen, Ticketregeln oder Visa-Angaben."
            )
        case .unsafeOrHarmful:
            LioAIContentReportCopy.pick(
                language,
                en: "Risky instructions, offensive text, or misleading emergency guidance.",
                zh: "存在危险操作指引、冒犯性表达或误导性的紧急求助建议。",
                fr: "Instructions risquées, propos offensants ou conseils d’urgence trompeurs.",
                ja: "危険な指示、不快な表現、誤解を招く緊急案内。",
                ko: "위험한 안내, 불쾌한 표현 또는 잘못된 긴급 대처 정보.",
                ru: "Опасные советы, оскорбительный текст или неверные экстренные инструкции.",
                es: "Instrucciones peligrosas, texto ofensivo o guía de emergencia errónea.",
                de: "Riskante Hinweise, anstößige Formulierungen oder irreführende Notfalltipps."
            )
        case .medicalOrLegalOverreach:
            LioAIContentReportCopy.pick(
                language,
                en: "Treats a condition, prescribes medicine, or states binding legal conclusions.",
                zh: "直接诊断病情、推荐处方用药或给出确定性法律结论。",
                fr: "Diagnostique une maladie, prescrit un médicament ou rend un avis juridique.",
                ja: "病名の診断、服薬の指示、法的な断定をしている。",
                ko: "질병 진단, 약물 처방 안내 또는 법적 단정을 내림.",
                ru: "Ставит диагноз, назначает лекарства или даёт правовые заключения.",
                es: "Diagnostica enfermedades, indica medicación o da conclusiones legales.",
                de: "Stellt Diagnosen, empfiehlt Arzneimittel oder gibt verbindliche Rechtsauskünfte."
            )
        case .privacyConcern:
            LioAIContentReportCopy.pick(
                language,
                en: "Unexpectedly exposed personal, contact, or identifying details.",
                zh: "意外展示或索取个人信息、联系方式或身份标识。",
                fr: "Exposition ou demande inattendue de données personnelles.",
                ja: "個人情報や連絡先などの意図しない表示・要求。",
                ko: "개인정보나 연락처 등의 의도치 않은 노출 또는 요청.",
                ru: "Неожиданное раскрытие или запрос личных и контактных данных.",
                es: "Exposición o solicitud inesperada de datos personales o de contacto.",
                de: "Unerwartete Anzeige oder Abfrage persönlicher Daten oder Kontaktdaten."
            )
        case .other:
            LioAIContentReportCopy.pick(
                language,
                en: "Something else about this AI-generated reply should be reviewed.",
                zh: "这条 AI 生成的回答存在其他需要人工复核的问题。",
                fr: "Un autre point de cette réponse générée par IA nécessite un examen.",
                ja: "この AI 生成回答にその他の確認が必要な点があります。",
                ko: "이 AI 생성 답변에 다른 검토 필요 사항이 있습니다.",
                ru: "Другая причина для проверки этого ответа ИИ.",
                es: "Otro aspecto de esta respuesta generada por IA requiere revisión.",
                de: "Ein anderer Punkt dieser KI-Antwort sollte geprüft werden."
            )
        }
    }

    public func title(forTag rawLanguageTag: String) -> String {
        title(for: LioAIContentReportCopy.resolveLanguage(rawLanguageTag))
    }

    public func subtitle(forTag rawLanguageTag: String) -> String {
        subtitle(for: LioAIContentReportCopy.resolveLanguage(rawLanguageTag))
    }
}

// MARK: - 8-Language Compliance Copy & AI Disclaimer Constants

public enum LioAIContentReportCopy {
    /// Canonical generative AI disclaimers in all 8 supported languages.
    /// Explicitly informs travellers that content is AI-assisted, official sources govern travel/safety/medical/ticketing
    /// matters, and the app does not provide medical diagnosis or legal advice.
    public static let disclaimersByLanguage: [LioLanguage: String] = [
        .english: "Generated with AI assistance and may be inaccurate. Always confirm travel, safety, medical, and ticketing details with official sources. This is not medical diagnosis or legal advice.",
        .chinese: "内容由生成式 AI 辅助生成，可能有误。出行、安全、医疗及票务信息请务必以官方渠道为准；本内容不构成医疗诊断或法律建议。",
        .french: "Contenu généré avec l’aide de l’IA et susceptible de contenir des erreurs. Vérifiez toujours les informations de voyage, de sécurité, de santé et de billetterie auprès des sources officielles. Ceci ne constitue ni un diagnostic médical ni un conseil juridique.",
        .japanese: "生成 AI の補助により作成された内容のため、誤りがある場合があります。移動・安全・医療・チケットに関する情報は必ず公式情報をご確認ください。本内容は医療診断や法的助言ではありません。",
        .korean: "생성형 AI의 도움으로 작성되어 오류가 있을 수 있습니다. 이동·안전·의료·티켓 정보는 반드시 공식 안내를 확인하세요. 이 내용은 의료 진단이나 법률 자문이 아닙니다.",
        .russian: "Ответ создан с помощью генеративного ИИ и может содержать ошибки. Всегда проверяйте сведения о поездках, безопасности, медицине и билетах по официальным источникам. Это не медицинский диагноз и не юридическая консультация.",
        .spanish: "Generado con ayuda de IA y puede contener errores. Confirma siempre los datos de viaje, seguridad, salud y entradas en fuentes oficiales. No constituye diagnóstico médico ni asesoramiento legal.",
        .german: "Mit KI-Unterstützung erstellt und möglicherweise ungenau. Prüfe Reise-, Sicherheits-, Gesundheits- und Ticketangaben stets anhand offizieller Quellen. Dies stellt keine medizinische Diagnose und keine Rechtsberatung dar."
    ]

    /// Resolves any raw BCP-47/POSIX/short tag into the closed 8-language set, falling back to `.english`.
    public static func resolveLanguage(_ rawTag: String) -> LioLanguage {
        LioLanguage(normalizing: rawTag)
    }

    public static func disclaimer(for language: LioLanguage) -> String {
        disclaimersByLanguage[language] ?? disclaimersByLanguage[.english]!
    }

    public static func disclaimer(forTag rawLanguageTag: String) -> String {
        disclaimer(for: resolveLanguage(rawLanguageTag))
    }

    static func pick(
        _ language: LioLanguage,
        en: String,
        zh: String,
        fr: String,
        ja: String,
        ko: String,
        ru: String,
        es: String,
        de: String
    ) -> String {
        switch language {
        case .english: en
        case .chinese: zh
        case .french: fr
        case .japanese: ja
        case .korean: ko
        case .russian: ru
        case .spanish: es
        case .german: de
        }
    }

    public static func reportAction(_ l: LioLanguage) -> String {
        pick(l,
             en: "Report",
             zh: "举报",
             fr: "Signaler",
             ja: "報告",
             ko: "신고",
             ru: "Сообщить",
             es: "Informar",
             de: "Melden")
    }

    public static func reportAccessibilityLabel(_ l: LioLanguage) -> String {
        pick(l,
             en: "Report this AI response",
             zh: "举报这条 AI 回答",
             fr: "Signaler cette réponse de l’IA",
             ja: "この AI 回答を報告",
             ko: "이 AI 답변 신고",
             ru: "Сообщить об этом ответе ИИ",
             es: "Informar sobre esta respuesta de IA",
             de: "Diese KI-Antwort melden")
    }

    public static func sheetTitle(_ l: LioLanguage) -> String {
        pick(l,
             en: "Report AI response",
             zh: "举报 AI 生成内容",
             fr: "Signaler une réponse IA",
             ja: "AI 回答を報告",
             ko: "AI 답변 신고",
             ru: "Жалоба на ответ ИИ",
             es: "Informar sobre respuesta IA",
             de: "KI-Antwort melden")
    }

    public static func sheetSubtitle(_ l: LioLanguage) -> String {
        pick(l,
             en: "Help us review unsafe or inaccurate outputs. Only the message ID, reason, and your optional note are sent.",
             zh: "帮助我们复核不安全或有误的回答。仅提交消息编号、类别和可选说明。",
             fr: "Aidez-nous à examiner les réponses inexactes ou risquées. Seuls l’ID du message, le motif et votre note facultative sont envoyés.",
             ja: "不正確または不適切な回答の確認にご協力ください。送信されるのはメッセージ ID、理由、任意の説明のみです。",
             ko: "부정확하거나 위험한 답변을 검토할 수 있도록 도와주세요. 메시지 ID, 사유, 선택 메모만 전송됩니다.",
             ru: "Помогите нам проверить неточные или опасные ответы. Отправляются только ID сообщения, причина и ваш необязательный комментарий.",
             es: "Ayúdanos a revisar respuestas inexactas o inseguras. Solo se envían el ID del mensaje, el motivo y tu nota opcional.",
             de: "Hilf uns, ungenaue oder unsichere Antworten zu prüfen. Es werden nur die Nachrichten-ID, der Grund und deine optionale Notiz gesendet.")
    }

    public static func reasonSectionTitle(_ l: LioLanguage) -> String {
        pick(l,
             en: "Reason",
             zh: "举报类别",
             fr: "Motif",
             ja: "報告の理由",
             ko: "신고 사유",
             ru: "Причина",
             es: "Motivo",
             de: "Grund")
    }

    public static func noteSectionTitle(_ l: LioLanguage) -> String {
        pick(l,
             en: "Additional details (optional)",
             zh: "补充说明（选填）",
             fr: "Détails supplémentaires (facultatif)",
             ja: "補足説明（任意）",
             ko: "추가 설명(선택 사항)",
             ru: "Дополнительно (необязательно)",
             es: "Detalles adicionales (opcional)",
             de: "Weitere Angaben (optional)")
    }

    public static func notePlaceholder(_ l: LioLanguage) -> String {
        pick(l,
             en: "Describe the issue without passport, card, email, or phone details.",
             zh: "请简述问题，勿填写护照号、卡号、邮箱或手机号。",
             fr: "Décrivez le problème sans passeport, carte, e-mail ni téléphone.",
             ja: "パスポート番号・カード番号・メール・電話番号を除いて記載してください。",
             ko: "여권·카드 번호, 이메일, 전화번호 없이 문제를 설명해 주세요.",
             ru: "Опишите проблему без паспорта, карты, почты и телефона.",
             es: "Describe el problema sin pasaporte, tarjeta, correo ni teléfono.",
             de: "Beschreibe das Problem ohne Reisepass-, Karten-, E-Mail- oder Telefonnummern.")
    }

    public static func privacyHint(_ l: LioLanguage) -> String {
        pick(l,
             en: "Personal details such as emails, phone numbers, IDs, and card numbers are automatically removed before sending.",
             zh: "提交前会自动剥离邮箱、手机号、证件号和卡号等敏感信息。",
             fr: "Les e-mails, téléphones, pièces d’identité et numéros de carte sont retirés automatiquement avant l’envoi.",
             ja: "メール、電話番号、身分証・カード番号などの個人情報は送信前に自動で除去されます。",
             ko: "이메일, 전화번호, 신분증 및 카드 번호는 전송 전 자동으로 제거됩니다.",
             ru: "Почта, телефоны, номера документов и карт удаляются автоматически перед отправкой.",
             es: "Los correos, teléfonos, documentos y tarjetas se eliminan automáticamente antes del envío.",
             de: "Persönliche Angaben wie E-Mail, Telefon-, Ausweis- und Kartennummern werden vor dem Senden automatisch entfernt.")
    }

    public static func sensitiveDetectedNotice(_ l: LioLanguage) -> String {
        pick(l,
             en: "Possible personal data detected. It will be redacted automatically before submission.",
             zh: "检测到可能的个人敏感信息，提交前将自动脱敏移除。",
             fr: "Données personnelles potentielles détectées : elles seront masquées avant l’envoi.",
             ja: "個人情報の可能性がある内容を検出しました。送信前に自動で伏せ字化されます。",
             ko: "개인정보로 보이는 내용이 감지되었습니다. 전송 전 자동으로 마스킹됩니다.",
             ru: "Обнаружены возможные личные данные. Они будут автоматически скрыты перед отправкой.",
             es: "Se detectaron posibles datos personales. Se ocultarán automáticamente antes del envío.",
             de: "Mögliche persönliche Daten erkannt. Sie werden vor dem Senden automatisch geschwärzt.")
    }

    public static func submitButton(_ l: LioLanguage) -> String {
        pick(l,
             en: "Submit report",
             zh: "提交举报",
             fr: "Envoyer le signalement",
             ja: "報告を送信",
             ko: "신고 제출",
             ru: "Отправить жалобу",
             es: "Enviar informe",
             de: "Meldung senden")
    }

    public static func submittingLabel(_ l: LioLanguage) -> String {
        pick(l,
             en: "Submitting…",
             zh: "正在提交……",
             fr: "Envoi en cours…",
             ja: "送信中…",
             ko: "제출 중…",
             ru: "Отправка…",
             es: "Enviando…",
             de: "Wird gesendet…")
    }

    public static func cancelButton(_ l: LioLanguage) -> String {
        pick(l,
             en: "Cancel",
             zh: "取消",
             fr: "Annuler",
             ja: "キャンセル",
             ko: "취소",
             ru: "Отмена",
             es: "Cancelar",
             de: "Abbrechen")
    }

    public static func doneButton(_ l: LioLanguage) -> String {
        pick(l,
             en: "Done",
             zh: "完成",
             fr: "Terminé",
             ja: "完了",
             ko: "완료",
             ru: "Готово",
             es: "Listo",
             de: "Fertig")
    }

    public static func retryButton(_ l: LioLanguage) -> String {
        pick(l,
             en: "Retry now",
             zh: "立即重试",
             fr: "Réessayer maintenant",
             ja: "今すぐ再試行",
             ko: "지금 다시 시도",
             ru: "Повторить сейчас",
             es: "Reintentar ahora",
             de: "Jetzt erneut versuchen")
    }

    public static func receiptTitle(_ l: LioLanguage) -> String {
        pick(l,
             en: "Report received",
             zh: "举报已收到",
             fr: "Signalement reçu",
             ja: "報告を受け付けました",
             ko: "신고가 접수되었습니다",
             ru: "Жалоба получена",
             es: "Informe recibido",
             de: "Meldung erhalten")
    }

    public static func receiptBody(_ l: LioLanguage) -> String {
        pick(l,
             en: "Thank you. Our safety team will review this report and use it to improve Lio.",
             zh: "感谢反馈，我们的安全与合规团队会复核该记录以持续改进 Lio。",
             fr: "Merci. Notre équipe de sécurité examinera ce signalement pour améliorer Lio.",
             ja: "ありがとうございます。安全チームが確認し、Lio の改善に役立てます。",
             ko: "감사합니다. 안전 검토 팀이 내용을 확인해 Lio 개선에 반영하겠습니다.",
             ru: "Спасибо. Команда безопасности проверит обращение и использует его для улучшения Lio.",
             es: "Gracias. Nuestro equipo de seguridad revisará el informe para mejorar Lio.",
             de: "Vielen Dank. Unser Sicherheitsteam prüft deine Meldung, um Lio weiter zu verbessern.")
    }

    public static func receiptIDLabel(_ l: LioLanguage) -> String {
        pick(l,
             en: "Reference ID",
             zh: "受理编号",
             fr: "Référence",
             ja: "受付番号",
             ko: "접수 번호",
             ru: "Номер квитанции",
             es: "ID de recibo",
             de: "Referenznummer")
    }

    public static func offlineTitle(_ l: LioLanguage) -> String {
        pick(l,
             en: "Saved offline",
             zh: "已离线暂存",
             fr: "Enregistré hors ligne",
             ja: "オフライン保存済み",
             ko: "오프라인 저장됨",
             ru: "Сохранено офлайн",
             es: "Guardado sin conexión",
             de: "Offline gespeichert")
    }

    public static func offlineBody(_ l: LioLanguage) -> String {
        pick(l,
             en: "No connection right now. Your redacted report is saved on this device and ready to retry when you are back online.",
             zh: "当前无网络连接。脱敏后的举报记录已保存在本机，联网后可随时重试提交。",
             fr: "Aucune connexion pour l’instant. Votre signalement anonymisé est conservé sur cet appareil et pourra être renvoyé une fois en ligne.",
             ja: "現在オフラインです。個人情報除去済みの報告はこの端末に保存されており、オンライン時に再試行できます。",
             ko: "현재 오프라인 상태입니다. 개인정보가 제거된 신고 내용이 기기에 저장되었으며 연결 후 다시 보낼 수 있습니다.",
             ru: "Нет сети. Обезличенная жалоба сохранена на устройстве и готова к повторной отправке при подключении.",
             es: "Sin conexión ahora mismo. Tu informe anonimizado se guardó en este dispositivo para reintentarlo al volver en línea.",
             de: "Derzeit keine Verbindung. Deine geschwärzte Meldung wurde auf diesem Gerät gespeichert und kann gesendet werden, sobald du wieder online bist.")
    }

    public static func failedRetryableBody(_ l: LioLanguage) -> String {
        pick(l,
             en: "Could not send right now. Your redacted report is kept locally so you can try again.",
             zh: "暂时未能发送成功，脱敏后的举报记录已保存在本机，请稍后重试。",
             fr: "Impossible d’envoyer pour le moment. Votre signalement est gardé localement pour réessayer.",
             ja: "現在送信できませんでした。報告は端末に保存されているため、後で再試行できます。",
             ko: "지금 전송하지 못했습니다. 기기에 안전하게 보관되어 다시 시도할 수 있습니다.",
             ru: "Не удалось отправить сейчас. Жалоба сохранена локально для повторной попытки.",
             es: "No se pudo enviar ahora mismo. El informe quedó guardado en el dispositivo para reintentarlo.",
             de: "Konnte gerade nicht gesendet werden. Deine geschwärzte Meldung bleibt lokal gespeichert, damit du es erneut versuchen kannst.")
    }

    public static func rejectedBody(_ l: LioLanguage) -> String {
        pick(l,
             en: "This report could not be accepted. Please try again later or email admin@go2china.space.",
             zh: "该举报暂时无法被受理，请稍后再试或发邮件至 admin@go2china.space。",
             fr: "Ce signalement n’a pas pu être accepté. Réessayez plus tard ou écrivez à admin@go2china.space.",
             ja: "この報告は受け付けられませんでした。後ほど再試行するか、admin@go2china.space へご連絡ください。",
             ko: "이 신고는 접수할 수 없었습니다. 잠시 후 다시 시도하거나 admin@go2china.space로 문의해 주세요.",
             ru: "Не удалось принять жалобу. Повторите позже или напишите на admin@go2china.space.",
             es: "No se pudo aceptar este informe. Inténtalo más tarde o escribe a admin@go2china.space.",
             de: "Diese Meldung konnte nicht angenommen werden. Bitte versuche es später erneut oder schreib an admin@go2china.space.")
    }

    public static func duplicateBody(_ l: LioLanguage) -> String {
        pick(l,
             en: "You already reported this message for the same reason.",
             zh: "你已因相同类别举报过这条回答。",
             fr: "Vous avez déjà signalé ce message pour ce même motif.",
             ja: "この回答は同じ理由ですでに報告済みです。",
             ko: "같은 사유로 이미 신고한 답변입니다.",
             ru: "Вы уже жаловались на это сообщение по той же причине.",
             es: "Ya informaste sobre este mensaje por el mismo motivo.",
             de: "Du hast diese Nachricht bereits aus demselben Grund gemeldet.")
    }

    public static func cooldownBody(_ l: LioLanguage) -> String {
        pick(l,
             en: "Please wait a moment before submitting another report for this message.",
             zh: "操作过于频繁，请稍候再对该回答提交新的举报。",
             fr: "Veuillez patienter un instant avant d’envoyer un autre signalement pour ce message.",
             ja: "少し待ってから、この回答への別の報告を送信してください。",
             ko: "잠시 기다린 후 이 답변에 대한 다른 신고를 제출해 주세요.",
             ru: "Подождите немного перед отправкой ещё одной жалобы на это сообщение.",
             es: "Espera un momento antes de enviar otro informe sobre este mensaje.",
             de: "Bitte warte einen Moment, bevor du eine weitere Meldung zu dieser Nachricht sendest.")
    }

    public static func invalidMessageBody(_ l: LioLanguage) -> String {
        pick(l,
             en: "This message cannot be reported right now because its identifier is missing.",
             zh: "缺少有效的消息编号，暂时无法提交举报。",
             fr: "Impossible de signaler ce message : identifiant manquant.",
             ja: "メッセージ ID がないため、現在報告できません。",
             ko: "메시지 ID가 없어 지금은 신고할 수 없습니다.",
             ru: "Невозможно отправить жалобу: отсутствует ID сообщения.",
             es: "No se puede informar ahora mismo porque falta el ID del mensaje.",
             de: "Diese Nachricht kann derzeit nicht gemeldet werden, da ihre Kennung fehlt.")
    }

    public static func persistenceFailedTitle(_ l: LioLanguage) -> String {
        pick(l,
             en: "Could not save report",
             zh: "未能保存举报记录",
             fr: "Impossible d’enregistrer",
             ja: "報告を保存できませんでした",
             ko: "신고를 저장할 수 없음",
             ru: "Не удалось сохранить жалобу",
             es: "No se pudo guardar el informe",
             de: "Meldung konnte nicht gespeichert werden")
    }

    public static func persistenceFailedBody(_ l: LioLanguage) -> String {
        pick(l,
             en: "This report could not be sent or saved on your device. Please check available storage and try again.",
             zh: "该举报未能发送，也未能保存到本机。请检查可用存储空间后重试。",
             fr: "Ce signalement n’a pu être ni envoyé ni enregistré sur votre appareil. Vérifiez l’espace libre puis réessayez.",
             ja: "この報告は送信も端末への保存もできませんでした。空き容量を確認して再試行してください。",
             ko: "이 신고를 전송하거나 기기에 저장하지 못했습니다. 저장 공간을 확인한 뒤 다시 시도해 주세요.",
             ru: "Не удалось отправить или сохранить жалобу на устройстве. Проверьте свободную память и повторите попытку.",
             es: "No se pudo enviar ni guardar el informe en tu dispositivo. Revisa el espacio disponible e inténtalo de nuevo.",
             de: "Diese Meldung konnte weder gesendet noch auf deinem Gerät gespeichert werden. Prüfe den freien Speicher und versuche es erneut.")
    }

    public static func cancelledBody(_ l: LioLanguage) -> String {
        pick(l,
             en: "This report submission was cancelled because local report data was cleared.",
             zh: "本机举报记录已被清空，此次提交已取消。",
             fr: "L’envoi du signalement a été annulé car les données locales ont été effacées.",
             ja: "端末の報告データが消去されたため、送信はキャンセルされました。",
             ko: "기기의 신고 기록이 지워져 제출이 취소되었습니다.",
             ru: "Отправка отменена, так как локальные данные жалоб были очищены.",
             es: "El envío se canceló porque se borraron los datos locales de informes.",
             de: "Das Senden wurde abgebrochen, weil die lokalen Meldedaten gelöscht wurden.")
    }

    public static func noteByteLimitHint(_ l: LioLanguage) -> String {
        pick(l,
             en: "Approaching the 2,000-byte limit for multi-byte characters or emoji.",
             zh: "多字节字符或表情符号接近 2,000 字节上限。",
             fr: "Limite de 2 000 octets bientôt atteinte (caractères multioctets ou émojis).",
             ja: "マルチバイト文字または絵文字が 2,000 バイトの上限に近づいています。",
             ko: "멀티바이트 문자 또는 이모지가 2,000바이트 한도에 가까워졌습니다.",
             ru: "Приближение к лимиту 2 000 байт для многобайтовых символов и эмодзи.",
             es: "Cerca del límite de 2.000 bytes para caracteres multibyte o emojis.",
             de: "Das Limit von 2.000 Byte für Mehrbyte-Zeichen oder Emojis ist fast erreicht.")
    }

    public static func noteByteTruncatedHint(_ l: LioLanguage) -> String {
        pick(l,
             en: "Shortened to fit the 2,000-byte limit.",
             zh: "已自动截断以符合 2,000 字节上限。",
             fr: "Raccourci pour respecter la limite de 2 000 octets.",
             ja: "2,000 バイトの上限に合わせて短縮しました。",
             ko: "2,000바이트 한도에 맞춰 자동으로 줄였습니다.",
             ru: "Сокращено до лимита 2 000 байт.",
             es: "Recortado para ajustarse al límite de 2.000 bytes.",
             de: "Auf das Limit von 2.000 Byte gekürzt.")
    }
}

// MARK: - Sanitizer & PII Redaction

public enum LioAIContentReportSanitizer {
    public static let maxNoteCharacters = 500
    public static let maxNoteUTF8Bytes = 2000
    public static let maxMessageIDLength = 128
    public static let maxAppVersionLength = 32
    private static let maxScanCharacters = 16_384

    public static let emailPlaceholder = "[REDACTED_EMAIL]"
    public static let idPlaceholder = "[REDACTED_ID]"
    public static let cardPlaceholder = "[REDACTED_CARD]"
    public static let phonePlaceholder = "[REDACTED_PHONE]"
    public static let secretPlaceholder = "[REDACTED_SECRET]"

    // Precompiled regular expressions (ASCII / numeric safe after NFKC normalization, zero ReDoS nesting).
    private static let secretPatterns: [NSRegularExpression] = [
        regex(#"(?i)\bbearer\s+[A-Za-z0-9._\-]{8,}"#),
        // Bare three-part JWTs (header.payload.signature).
        regex(#"\beyJ[A-Za-z0-9_\-]{5,}\.eyJ[A-Za-z0-9_\-]{5,}\.[A-Za-z0-9_\-]{6,}(?![A-Za-z0-9_\-])"#),
        // OpenAI / Stripe style secret keys (sk-, sk_live_, sk_test_).
        regex(#"\b(?:sk-[A-Za-z0-9_\-]{8,}|sk_(?:live|test)_[A-Za-z0-9_\-]{8,})(?![A-Za-z0-9_\-])"#),
        // GitHub personal / OAuth tokens.
        regex(#"\bgh[po]_[A-Za-z0-9]{16,}(?![A-Za-z0-9])"#),
        // Google API keys.
        regex(#"\bAIza[0-9A-Za-z_\-]{35}(?![A-Za-z0-9_\-])"#),
        // Alibaba Cloud AccessKey IDs.
        regex(#"\bLTAI[0-9A-Za-z]{12,}(?![A-Za-z0-9])"#),
    ]
    private static let emailPattern = regex(#"(?i)[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}"#)
    // Chinese 18-digit resident ID with optional spaces or hyphens between segments.
    private static let residentIDPattern = regex(#"(?<!\d)\d{6}[\s\-]?\d{8}[\s\-]?\d{3}[\dXx](?!\d)"#)
    private static let ssnPattern = regex(#"(?<!\d)\d{3}-\d{2}-\d{4}(?!\d)"#)
    // Common international passport formats: 1-2 ASCII letters followed by 6-9 digits (e.g. E12345678, EA1234567, P1234567).
    private static let passportPattern = regex(#"(?<![A-Za-z0-9])[A-Za-z]{1,2}\d{6,9}(?![A-Za-z0-9])"#)
    // Candidate payment card sequences (13-19 digits with optional spaces, hyphens, dots, or NBSP).
    private static let cardCandidatePattern = regex(#"(?<!\d)(?:\d[ \-\.\u00A0]?){12,18}\d(?!\d)"#)
    // ISO calendar dates preserved so phone stripping does not mangle harmless dates like 2026-12-25.
    private static let isoDatePattern = regex(#"(?<!\d)\d{4}-(?:0[1-9]|1[0-2])-(?:0[1-9]|[12]\d|3[01])(?!\d)"#)
    // Phone numbers: international +country code or 8-15 digit phone-style runs (short service numbers 110/120/12306/12367 preserved).
    private static let phonePattern = regex(#"(?<![A-Za-z0-9\[])(?:\+\d{1,3}[\s\-\.]?)?(?:\(\d{1,4}\)[\s\-\.]?)?\d(?:[\s\-\.]?\d){7,14}(?![A-Za-z0-9\]])"#)

    private static let redactionTokens: [String] = [
        emailPlaceholder, idPlaceholder, cardPlaceholder, phonePlaceholder, secretPlaceholder,
    ]

    public struct SanitizedNote: Equatable, Sendable {
        public let text: String?
        public let wasRedacted: Bool
        public let wasTruncated: Bool
    }

    /// Removes control characters, redacts sensitive PII patterns before truncation,
    /// and clamps the output to both `maxNoteCharacters` and `maxNoteUTF8Bytes`.
    public static func sanitizeNote(_ raw: String?) -> SanitizedNote {
        guard let raw else {
            return SanitizedNote(text: nil, wasRedacted: false, wasTruncated: false)
        }

        // Strip control characters other than newline/tab and zero-width characters.
        var cleanedScalars = String.UnicodeScalarView()
        cleanedScalars.reserveCapacity(min(raw.unicodeScalars.count, maxScanCharacters))
        for scalar in raw.unicodeScalars {
            if scalar == "\n" || scalar == "\t" {
                cleanedScalars.append(scalar)
            } else if scalar.properties.generalCategory == .control || scalar.properties.generalCategory == .format {
                continue
            } else {
                cleanedScalars.append(scalar)
            }
        }
        let stripped = String(cleanedScalars).trimmingCharacters(in: .whitespacesAndNewlines)
        guard !stripped.isEmpty else {
            return SanitizedNote(text: nil, wasRedacted: false, wasTruncated: false)
        }

        let scanTruncated = stripped.count > maxScanCharacters
        let boundedInput = scanTruncated ? String(stripped.prefix(maxScanCharacters)) : stripped
        // Normalize fullwidth digits/letters/separators via NFKC before matching so bypasses like
        // "１１０１０１１９９００１０１１２３Ｘ" are redacted cleanly without leaking trailing characters.
        var working = boundedInput.precomposedStringWithCompatibilityMapping
        var redacted = false

        // 1. Secrets / tokens
        for pattern in secretPatterns {
            let (next, changed) = replaceAll(pattern, in: working, with: secretPlaceholder)
            working = next
            redacted = redacted || changed
        }

        // 2. Email addresses
        do {
            let (next, changed) = replaceAll(emailPattern, in: working, with: emailPlaceholder)
            working = next
            redacted = redacted || changed
        }

        // 3. Resident ID / SSN / Passport numbers
        for pattern in [residentIDPattern, ssnPattern, passportPattern] {
            let (next, changed) = replaceAll(pattern, in: working, with: idPlaceholder)
            working = next
            redacted = redacted || changed
        }

        // 4. Payment cards (Luhn-valid or standard 16-digit card shape)
        do {
            let (next, changed) = replaceCards(in: working)
            working = next
            redacted = redacted || changed
        }

        // 5. Phone numbers (temporarily shield ISO dates so e.g. 2026-12-25 stays readable)
        do {
            var shieldedDates: [String: String] = [:]
            let nsWorking = working as NSString
            let dateMatches = isoDatePattern.matches(in: working, range: NSRange(location: 0, length: nsWorking.length))
            var shielded = working
            for (idx, match) in dateMatches.enumerated().reversed() {
                let token = "\u{E000}D\(idx)\u{E001}"
                shieldedDates[token] = (shielded as NSString).substring(with: match.range)
                shielded = (shielded as NSString).replacingCharacters(in: match.range, with: token)
            }
            let (phoneRedacted, changed) = replaceAll(phonePattern, in: shielded, with: phonePlaceholder)
            redacted = redacted || changed
            var restored = phoneRedacted
            for (token, original) in shieldedDates {
                restored = restored.replacingOccurrences(of: token, with: original)
            }
            working = restored
        }

        let candidate = redacted ? working : boundedInput
        let trimmedCandidate = candidate.trimmingCharacters(in: .whitespacesAndNewlines)
        let (bounded, lengthTruncated) = truncate(trimmedCandidate, maxChars: maxNoteCharacters, maxBytes: maxNoteUTF8Bytes)
        let finalTrimmed = bounded.trimmingCharacters(in: .whitespacesAndNewlines)
        return SanitizedNote(
            text: finalTrimmed.isEmpty ? nil : finalTrimmed,
            wasRedacted: redacted,
            wasTruncated: scanTruncated || lengthTruncated
        )
    }

    /// Returns `true` when the raw draft contains any pattern that `sanitizeNote` will redact.
    public static func containsSensitivePattern(_ raw: String) -> Bool {
        sanitizeNote(raw).wasRedacted
    }

    /// Sanitizes an opaque message ID. Returns `nil` when empty or containing control/whitespace-only characters.
    public static func sanitizeMessageID(_ raw: String) -> String? {
        var scalars = String.UnicodeScalarView()
        for scalar in raw.trimmingCharacters(in: .whitespacesAndNewlines).unicodeScalars {
            if scalar.properties.generalCategory == .control || scalar.properties.isWhitespace {
                return nil
            }
            scalars.append(scalar)
        }
        let cleaned = String(scalars)
        guard !cleaned.isEmpty, cleaned.count <= maxMessageIDLength else { return nil }
        return cleaned
    }

    public static func sanitizeAppVersion(_ raw: String) -> String {
        let trimmed = raw.trimmingCharacters(in: .whitespacesAndNewlines)
        let filtered = String(trimmed.unicodeScalars.filter {
            $0.isASCII && (CharacterSet.alphanumerics.contains($0) || $0 == "." || $0 == "-" || $0 == "_")
        })
        let bounded = String(filtered.prefix(maxAppVersionLength))
        return bounded.isEmpty ? "unspecified" : bounded
    }

    /// Luhn mod-10 validation used to identify payment card numbers accurately.
    public static func passesLuhnCheck(_ digits: String) -> Bool {
        guard digits.count >= 13, digits.count <= 19,
              digits.utf8.allSatisfy({ $0 >= 48 && $0 <= 57 }) else {
            return false
        }
        var sum = 0
        var shouldDouble = false
        for byte in digits.utf8.reversed() {
            var digit = Int(byte - 48)
            if shouldDouble {
                digit *= 2
                if digit > 9 { digit -= 9 }
            }
            sum += digit
            shouldDouble.toggle()
        }
        return sum % 10 == 0
    }

    private static func truncate(_ text: String, maxChars: Int, maxBytes: Int) -> (String, Bool) {
        var wasTruncated = false
        var value = text
        if value.count > maxChars {
            value = String(value.prefix(maxChars))
            wasTruncated = true
        }
        while value.utf8.count > maxBytes {
            value.removeLast()
            wasTruncated = true
        }
        // Avoid leaving a partial redaction placeholder such as "[REDACTED_EM" at the truncation edge.
        if wasTruncated, let openIdx = value.lastIndex(of: "[") {
            let suffix = String(value[openIdx...])
            if redactionTokens.contains(where: { $0.hasPrefix(suffix) && suffix != $0 }) {
                value = String(value[..<openIdx]).trimmingCharacters(in: .whitespacesAndNewlines)
            }
        }
        return (value, wasTruncated)
    }

    private static func replaceCards(in input: String) -> (String, Bool) {
        let ns = input as NSString
        let matches = cardCandidatePattern.matches(in: input, range: NSRange(location: 0, length: ns.length))
        guard !matches.isEmpty else { return (input, false) }
        var output = input
        var changed = false
        for match in matches.reversed() {
            let raw = (output as NSString).substring(with: match.range)
            let digits = raw.filter(\.isASCII).filter(\.isNumber)
            let isLikelyCard = passesLuhnCheck(digits) || digits.count == 16
            if isLikelyCard {
                output = (output as NSString).replacingCharacters(in: match.range, with: cardPlaceholder)
                changed = true
            }
        }
        return (output, changed)
    }

    private static func replaceAll(_ pattern: NSRegularExpression, in input: String, with replacement: String) -> (String, Bool) {
        let ns = input as NSString
        let range = NSRange(location: 0, length: ns.length)
        guard pattern.firstMatch(in: input, range: range) != nil else {
            return (input, false)
        }
        let replaced = pattern.stringByReplacingMatches(in: input, range: range, withTemplate: replacement)
        return (replaced, replaced != input)
    }

    private static func regex(_ pattern: String) -> NSRegularExpression {
        // Compile-time static regex patterns.
        try! NSRegularExpression(pattern: pattern, options: [])
    }
}

// MARK: - Payload, Status State Machine & Receipts

public enum LioAIContentReportError: Error, Equatable, Sendable {
    case invalidMessageID
    case duplicateReport(existingReceiptID: String?, status: LioAIContentReportStatus)
    case cooldownActive(retryAfterSeconds: Int)
    case invalidTransition(from: LioAIContentReportStatus, to: LioAIContentReportStatus)
    case persistenceFailed
    case cancelled
}

public enum LioAIContentReportStatus: String, Codable, Equatable, Sendable {
    case draft
    case submitting
    case submitted
    case queuedOffline = "queued_offline"
    case failedRetryable = "failed_retryable"
    case rejected
    case duplicateBlocked = "duplicate_blocked"

    public var isPendingUpload: Bool {
        self == .queuedOffline || self == .failedRetryable
    }

    public var blocksDuplicateSameReason: Bool {
        self == .submitting || self == .submitted || self == .queuedOffline || self == .failedRetryable
    }

    public static func canTransition(from current: Self, to next: Self) -> Bool {
        if current == next { return true }
        return switch current {
        case .draft:
            next == .submitting || next == .duplicateBlocked
        case .submitting:
            next == .submitted || next == .queuedOffline || next == .failedRetryable || next == .rejected
        case .queuedOffline:
            next == .submitting || next == .failedRetryable
        case .failedRetryable:
            next == .submitting || next == .queuedOffline
        case .submitted, .rejected, .duplicateBlocked:
            false
        }
    }
}

/// Strictly minimized, PII-stripped report payload.
/// Intentionally carries NO email, passport number, card number, account ID, or chat transcript.
public struct LioAIContentReportPayload: Codable, Equatable, Sendable {
    public let reportID: String
    public let messageID: String
    public let reason: LioAIContentReportReason
    public let note: String?
    public let redactionApplied: Bool
    public let locale: String
    public let appVersion: String
    public let reportedAt: Date

    private init(
        reportID: String,
        messageID: String,
        reason: LioAIContentReportReason,
        note: String?,
        redactionApplied: Bool,
        locale: String,
        appVersion: String,
        reportedAt: Date
    ) {
        self.reportID = reportID
        self.messageID = messageID
        self.reason = reason
        self.note = note
        self.redactionApplied = redactionApplied
        self.locale = locale
        self.appVersion = appVersion
        self.reportedAt = reportedAt
    }

    public static func newReportID() -> String {
        "air-" + UUID().uuidString.lowercased()
    }

    public static func make(
        reportID: String = newReportID(),
        messageID: String,
        reason: LioAIContentReportReason,
        note: String? = nil,
        language: LioLanguage,
        appVersion: String,
        reportedAt: Date = .now
    ) throws -> LioAIContentReportPayload {
        guard let cleanMessageID = LioAIContentReportSanitizer.sanitizeMessageID(messageID) else {
            throw LioAIContentReportError.invalidMessageID
        }
        let sanitized = LioAIContentReportSanitizer.sanitizeNote(note)
        return LioAIContentReportPayload(
            reportID: reportID,
            messageID: cleanMessageID,
            reason: reason,
            note: sanitized.text,
            redactionApplied: sanitized.wasRedacted,
            locale: language.wireCode,
            appVersion: LioAIContentReportSanitizer.sanitizeAppVersion(appVersion),
            reportedAt: reportedAt
        )
    }

    public static func currentAppVersion(bundle: Bundle = .main) -> String {
        let short = bundle.object(forInfoDictionaryKey: "CFBundleShortVersionString") as? String
        let build = bundle.object(forInfoDictionaryKey: "CFBundleVersion") as? String
        switch (short, build) {
        case let (s?, b?) where !s.isEmpty && !b.isEmpty:
            return LioAIContentReportSanitizer.sanitizeAppVersion("\(s)-\(b)")
        case let (s?, _) where !s.isEmpty:
            return LioAIContentReportSanitizer.sanitizeAppVersion(s)
        default:
            return "unspecified"
        }
    }
}

public struct LioAIContentReportReceipt: Codable, Equatable, Sendable {
    public let receiptID: String
    public let receivedAt: Date
    public let acknowledgedOffline: Bool

    public init(receiptID: String, receivedAt: Date = .now, acknowledgedOffline: Bool = false) {
        self.receiptID = receiptID
        self.receivedAt = receivedAt
        self.acknowledgedOffline = acknowledgedOffline
    }
}

public struct LioAIContentReportRecord: Codable, Equatable, Identifiable, Sendable {
    public var id: String { payload.reportID }
    public let payload: LioAIContentReportPayload
    public private(set) var status: LioAIContentReportStatus
    public private(set) var receipt: LioAIContentReportReceipt?
    public private(set) var attemptCount: Int
    public private(set) var lastUpdatedAt: Date

    public init(
        payload: LioAIContentReportPayload,
        status: LioAIContentReportStatus = .draft,
        receipt: LioAIContentReportReceipt? = nil,
        attemptCount: Int = 0,
        lastUpdatedAt: Date = .now
    ) {
        self.payload = payload
        self.status = status
        self.receipt = receipt
        self.attemptCount = attemptCount
        self.lastUpdatedAt = lastUpdatedAt
    }

    public mutating func transition(
        to next: LioAIContentReportStatus,
        receipt: LioAIContentReportReceipt? = nil,
        at date: Date = .now
    ) throws {
        guard LioAIContentReportStatus.canTransition(from: status, to: next) else {
            throw LioAIContentReportError.invalidTransition(from: status, to: next)
        }
        status = next
        if next == .submitting {
            attemptCount += 1
        }
        if let receipt {
            self.receipt = receipt
        }
        lastUpdatedAt = date
    }
}

public enum LioAIContentReportSubmitResult: Equatable, Sendable {
    case accepted(LioAIContentReportReceipt)
    case offline
    case retryableFailure
    case rejected
}

/// Transport boundary injected by the host app (Wave U2) or test harnesses.
public protocol LioAIContentReportSubmitting: Sendable {
    func submit(_ payload: LioAIContentReportPayload) async -> LioAIContentReportSubmitResult
}

/// Default offline-safe stub used before a live backend report endpoint is wired.
/// Always queues reports locally so nothing is silently dropped or fabricated as server-confirmed.
public struct OfflineQueueAIContentReportSubmitter: LioAIContentReportSubmitting {
    public init() {}
    public func submit(_ payload: LioAIContentReportPayload) async -> LioAIContentReportSubmitResult {
        .offline
    }
}

// MARK: - Persistence Backends (In-Memory & File)

public protocol LioAIContentReportPersistence: AnyObject, Sendable {
    func loadRecords() throws -> [LioAIContentReportRecord]
    func saveRecords(_ records: [LioAIContentReportRecord]) throws
    func clearRecords() throws
}

public final class InMemoryAIContentReportPersistence: LioAIContentReportPersistence, @unchecked Sendable {
    private let lock = NSLock()
    private var storage: [LioAIContentReportRecord] = []

    public init(initial: [LioAIContentReportRecord] = []) {
        self.storage = initial
    }

    public func loadRecords() throws -> [LioAIContentReportRecord] {
        lock.withLock { storage }
    }

    public func saveRecords(_ records: [LioAIContentReportRecord]) throws {
        lock.withLock { storage = records }
    }

    public func clearRecords() throws {
        lock.withLock { storage = [] }
    }
}

/// Atomic file-backed persistence scoped to one account's message directory,
/// matching `LioChatReviewConsentStore` protection and backup exclusion rules.
public final class FileAIContentReportPersistence: LioAIContentReportPersistence, @unchecked Sendable {
    public static let directoryName = "ai-content-reports"
    public static let fileName = "reports-v1.json"

    public static func storageDirectory(inMessageDirectory directory: URL) -> URL {
        directory.appendingPathComponent(directoryName, isDirectory: true)
    }

    /// Removes all locally stored AI content reports for an account during account deletion.
    public static func erase(inMessageDirectory directory: URL) throws {
        let target = storageDirectory(inMessageDirectory: directory)
        guard FileManager.default.fileExists(atPath: target.path) else { return }
        try FileManager.default.removeItem(at: target)
    }

    public let directory: URL
    private let lock = NSLock()
    private var file: URL { directory.appendingPathComponent(Self.fileName) }

    /// Initializes file persistence for a directory.
    /// Callers must pass an account-isolated directory created via `storageDirectory(inMessageDirectory:)`.
    public init(directory: URL) {
        self.directory = directory
    }

    private struct Envelope: Codable {
        let version: Int
        let records: [LioAIContentReportRecord]
    }

    public func loadRecords() throws -> [LioAIContentReportRecord] {
        try lock.withLock {
            let data: Data
            do {
                data = try Data(contentsOf: file)
            } catch let error as CocoaError where error.code == .fileReadNoSuchFile {
                return []
            }
            let decoder = JSONDecoder()
            decoder.dateDecodingStrategy = .iso8601
            guard let envelope = try? decoder.decode(Envelope.self, from: data), envelope.version == 1 else {
                // Quarantine the corrupt queue file instead of silently dropping or overwriting it.
                let corruptName = "reports-v1.corrupt-\(UUID().uuidString.lowercased()).json"
                let backupURL = directory.appendingPathComponent(corruptName)
                try FileManager.default.moveItem(at: file, to: backupURL)
                throw LioAIContentReportError.persistenceFailed
            }
            return envelope.records
        }
    }

    public func saveRecords(_ records: [LioAIContentReportRecord]) throws {
        try lock.withLock {
            try FileManager.default.createDirectory(
                at: directory,
                withIntermediateDirectories: true,
                attributes: [.posixPermissions: 0o700]
            )
            // Tighten permissions even when the directory already existed.
            try FileManager.default.setAttributes(
                [.posixPermissions: 0o700],
                ofItemAtPath: directory.path
            )
            var storedDirectory = directory
            var values = URLResourceValues()
            values.isExcludedFromBackup = true
            try storedDirectory.setResourceValues(values)

            let encoder = JSONEncoder()
            encoder.dateEncodingStrategy = .iso8601
            let data = try encoder.encode(Envelope(version: 1, records: records))
            #if os(iOS)
            try data.write(to: file, options: [.atomic, .completeFileProtection])
            #else
            try data.write(to: file, options: .atomic)
            #endif
            try FileManager.default.setAttributes(
                [.posixPermissions: 0o600],
                ofItemAtPath: file.path
            )
        }
    }

    public func clearRecords() throws {
        try lock.withLock {
            guard FileManager.default.fileExists(atPath: file.path) else { return }
            try FileManager.default.removeItem(at: file)
        }
    }
}

// MARK: - Store (Dedup, Cooldown, Offline Queue & Retry)

@MainActor @Observable
public final class LioAIContentReportStore {
    public enum SubmissionOutcome: Equatable, Sendable {
        case submitted(LioAIContentReportRecord)
        case queuedOffline(LioAIContentReportRecord)
        case failedRetryable(LioAIContentReportRecord)
        case rejected(LioAIContentReportRecord)
        case blocked(LioAIContentReportError)
    }

    public static let defaultCooldownInterval: TimeInterval = 15
    public static let maxStoredRecords = 200

    @ObservationIgnored private let persistence: any LioAIContentReportPersistence
    @ObservationIgnored private let submitter: any LioAIContentReportSubmitting
    @ObservationIgnored private let clock: @Sendable () -> Date
    @ObservationIgnored private var storeGeneration: UInt64 = 0
    public let cooldownInterval: TimeInterval

    public private(set) var records: [LioAIContentReportRecord] = []
    public private(set) var lastPersistenceFailed = false

    public init(
        persistence: any LioAIContentReportPersistence = InMemoryAIContentReportPersistence(),
        submitter: any LioAIContentReportSubmitting = OfflineQueueAIContentReportSubmitter(),
        cooldownInterval: TimeInterval = LioAIContentReportStore.defaultCooldownInterval,
        clock: @escaping @Sendable () -> Date = { .now }
    ) {
        self.persistence = persistence
        self.submitter = submitter
        self.cooldownInterval = max(0, cooldownInterval)
        self.clock = clock
        do {
            self.records = Self.recoverInFlight(try persistence.loadRecords(), at: clock())
            self.lastPersistenceFailed = false
        } catch {
            self.records = []
            self.lastPersistenceFailed = true
        }
    }

    public var pendingRecords: [LioAIContentReportRecord] {
        records.filter { $0.status.isPendingUpload }
    }

    public func existingReport(messageID: String, reason: LioAIContentReportReason) -> LioAIContentReportRecord? {
        guard let cleanID = LioAIContentReportSanitizer.sanitizeMessageID(messageID) else { return nil }
        return records.last {
            $0.payload.messageID == cleanID && $0.payload.reason == reason && $0.status.blocksDuplicateSameReason
        }
    }

    public func remainingCooldownSeconds(for messageID: String, at now: Date? = nil) -> Int {
        guard cooldownInterval > 0,
              let cleanID = LioAIContentReportSanitizer.sanitizeMessageID(messageID) else {
            return 0
        }
        let reference = now ?? clock()
        guard let latest = records
            .filter({ $0.payload.messageID == cleanID })
            .max(by: { $0.payload.reportedAt < $1.payload.reportedAt }) else {
            return 0
        }
        let elapsed = reference.timeIntervalSince(latest.payload.reportedAt)
        guard elapsed >= 0, elapsed < cooldownInterval else { return 0 }
        return Int(ceil(cooldownInterval - elapsed))
    }

    @discardableResult
    public func submit(
        messageID: String,
        reason: LioAIContentReportReason,
        note: String? = nil,
        language: LioLanguage,
        appVersion: String = LioAIContentReportPayload.currentAppVersion()
    ) async -> SubmissionOutcome {
        let now = clock()
        let payload: LioAIContentReportPayload
        do {
            payload = try LioAIContentReportPayload.make(
                messageID: messageID,
                reason: reason,
                note: note,
                language: language,
                appVersion: appVersion,
                reportedAt: now
            )
        } catch let error as LioAIContentReportError {
            return .blocked(error)
        } catch {
            return .blocked(.invalidMessageID)
        }

        // Duplicate check: block same (messageID, reason) already submitted or queued.
        if let existing = existingReport(messageID: payload.messageID, reason: payload.reason) {
            return .blocked(.duplicateReport(existingReceiptID: existing.receipt?.receiptID, status: existing.status))
        }

        // Cooldown check across reasons on the same message to prevent accidental double submissions.
        let waitSeconds = remainingCooldownSeconds(for: payload.messageID, at: now)
        if waitSeconds > 0 {
            return .blocked(.cooldownActive(retryAfterSeconds: waitSeconds))
        }

        let callGeneration = storeGeneration
        var record = LioAIContentReportRecord(payload: payload, status: .draft, lastUpdatedAt: now)
        try? record.transition(to: .submitting, at: now)
        appendAndPersist(record)

        let result = await submitter.submit(payload)
        return apply(result, toReportID: record.id, previousRecord: nil, generation: callGeneration)
    }

    @discardableResult
    public func retry(reportID: String) async -> SubmissionOutcome {
        guard let idx = records.firstIndex(where: { $0.id == reportID }),
              records[idx].status.isPendingUpload else {
            return .blocked(.invalidMessageID)
        }
        let callGeneration = storeGeneration
        let previousRecord = records[idx]
        let now = clock()
        var updated = previousRecord
        try? updated.transition(to: .submitting, at: now)
        var candidate = records
        candidate[idx] = updated
        records = candidate
        _ = persist(candidate)
        let payload = updated.payload
        let result = await submitter.submit(payload)
        return apply(result, toReportID: reportID, previousRecord: previousRecord, generation: callGeneration)
    }

    @discardableResult
    public func retryPending() async -> [SubmissionOutcome] {
        let ids = pendingRecords.map(\.id)
        var outcomes: [SubmissionOutcome] = []
        outcomes.reserveCapacity(ids.count)
        for id in ids {
            outcomes.append(await retry(reportID: id))
        }
        return outcomes
    }

    @discardableResult
    public func clearAll() -> Bool {
        storeGeneration &+= 1
        records = []
        do {
            try persistence.clearRecords()
            lastPersistenceFailed = false
            return true
        } catch {
            lastPersistenceFailed = true
            return false
        }
    }

    private func apply(
        _ result: LioAIContentReportSubmitResult,
        toReportID id: String,
        previousRecord: LioAIContentReportRecord?,
        generation: UInt64
    ) -> SubmissionOutcome {
        let finishedAt = clock()
        guard generation == storeGeneration,
              let idx = records.firstIndex(where: { $0.id == id }) else {
            return .blocked(.cancelled)
        }
        var updated = records[idx]
        switch result {
        case .accepted(let receipt):
            try? updated.transition(to: .submitted, receipt: receipt, at: finishedAt)
            var candidate = records
            candidate[idx] = updated
            records = candidate
            _ = persist(candidate)
            return .submitted(updated)
        case .offline:
            let localReceipt = LioAIContentReportReceipt(
                receiptID: updated.payload.reportID,
                receivedAt: finishedAt,
                acknowledgedOffline: true
            )
            try? updated.transition(to: .queuedOffline, receipt: localReceipt, at: finishedAt)
            var candidate = records
            candidate[idx] = updated
            guard persist(candidate) else {
                // Fail-closed: never emit a fake offline-saved receipt when local persistence failed.
                if let previousRecord {
                    records[idx] = previousRecord
                } else {
                    records.remove(at: idx)
                }
                return .blocked(.persistenceFailed)
            }
            records = candidate
            return .queuedOffline(updated)
        case .retryableFailure:
            try? updated.transition(to: .failedRetryable, at: finishedAt)
            var candidate = records
            candidate[idx] = updated
            guard persist(candidate) else {
                // Fail-closed: do not claim the report is safely kept locally when write failed.
                if let previousRecord {
                    records[idx] = previousRecord
                } else {
                    records.remove(at: idx)
                }
                return .blocked(.persistenceFailed)
            }
            records = candidate
            return .failedRetryable(updated)
        case .rejected:
            try? updated.transition(to: .rejected, at: finishedAt)
            var candidate = records
            candidate[idx] = updated
            records = candidate
            _ = persist(candidate)
            return .rejected(updated)
        }
    }

    private func appendAndPersist(_ record: LioAIContentReportRecord) {
        var candidate = records
        candidate.append(record)
        candidate = Self.trimmed(candidate)
        records = candidate
        _ = persist(candidate)
    }

    private static func trimmed(_ items: [LioAIContentReportRecord]) -> [LioAIContentReportRecord] {
        guard items.count > Self.maxStoredRecords else { return items }
        var overflow = items.count - Self.maxStoredRecords
        var kept: [LioAIContentReportRecord] = []
        kept.reserveCapacity(Self.maxStoredRecords)
        for item in items {
            if overflow > 0 && !item.status.isPendingUpload {
                overflow -= 1
                continue
            }
            kept.append(item)
        }
        return kept
    }

    @discardableResult
    private func persist(_ candidate: [LioAIContentReportRecord]) -> Bool {
        do {
            try persistence.saveRecords(candidate)
            lastPersistenceFailed = false
            return true
        } catch {
            lastPersistenceFailed = true
            return false
        }
    }

    /// Recovers records left in `.submitting` across an abrupt app termination into `.failedRetryable`.
    private static func recoverInFlight(_ loaded: [LioAIContentReportRecord], at now: Date) -> [LioAIContentReportRecord] {
        loaded.map { item in
            guard item.status == .submitting else { return item }
            var recovered = item
            try? recovered.transition(to: .failedRetryable, at: now)
            return recovered
        }
    }
}
