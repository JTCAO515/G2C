import Foundation
import SwiftUI

/// #1753 (W4-9): one line under each finished answer saying it was written by AI. Behind `G2CAIDisclosureEnabled`,
/// off unless the build says YES (approved by the coordinator under JT's pre-authorisation, 2026-11-26).
enum LioAIDisclosureFeature {
    static let infoKey = "G2CAIDisclosureEnabled"
    static func enabled(infoValue: Any?) -> Bool { infoValue as? String == "YES" }

    static var enabledInBuild: Bool {
        if enabled(infoValue: Bundle.main.object(forInfoDictionaryKey: infoKey)) { return true }
        #if DEBUG
        return ProcessInfo.processInfo.arguments.contains("--lio-ai-disclosure-preview")
        #else
        return false
        #endif
    }

    static func text(_ language: LioLanguage) -> String {
        switch language {
        case .english: "AI-generated and may be wrong. Double-check anything important."
        case .chinese: "由 AI 生成，可能有误，重要信息请自行确认。"
        case .french: "Généré par IA et peut comporter des erreurs. Vérifiez toute information importante."
        case .japanese: "AI が生成した内容のため誤りがある可能性があります。重要な情報はご自身で確かめてください。"
        case .russian: "Ответ создан ИИ и может содержать ошибки. Проверяйте важную информацию."
        case .spanish: "Generado por IA y puede contener errores. Comprueba cualquier dato importante."
        case .korean: "AI가 생성한 내용이라 오류가 있을 수 있어요. 중요한 정보는 직접 다시 확인해 주세요."
        case .german: "Von KI erstellt und möglicherweise fehlerhaft. Wichtige Angaben bitte selbst prüfen."
        }
    }
}

/// Build 60 feedback (#2323): whether the chat scrolls to the bottom when an answer's footer (the AI line, "Not
/// helpful") appears. The answer was followed to the bottom when it finished; the footer comes a moment later and
/// would otherwise stay under the message box. Only while the traveller has not scrolled away, only for the newest
/// answer, and never for an exploration reply, which is shown from its top on purpose.
enum LioAnswerFooterFollow {
    static func shouldFollow(follows: Bool, isLatest: Bool, exploration: Bool, onChat: Bool, active: Bool) -> Bool {
        follows && isLatest && !exploration && onChat && active
    }
}

/// #1753 (W4-9): a "Not helpful" control under each finished answer, then optional details. Behind
/// `G2CAnswerFeedbackEnabled`, off unless the build says YES (wording approved by the coordinator under JT's
/// pre-authorisation, 2026-11-26). Independent of the AI line: either, both or neither may show.
enum LioAnswerFeedbackFeature {
    static let infoKey = "G2CAnswerFeedbackEnabled"
    static let detailsCharacterLimit = 500
    static let detailsByteLimit = 6000
    static func enabled(infoValue: Any?) -> Bool { infoValue as? String == "YES" }

    static var enabledInBuild: Bool {
        if enabled(infoValue: Bundle.main.object(forInfoDictionaryKey: infoKey)) { return true }
        #if DEBUG
        return ProcessInfo.processInfo.arguments.contains("--lio-answer-feedback-preview")
        #else
        return false
        #endif
    }

    /// The fixed line sent for "Not helpful", in the language the app is showing. No chat text goes with it.
    static func problem(_ language: LioLanguage) -> String {
        switch language {
        case .english: "This answer didn't help."
        case .chinese: "这条回答没帮上忙。"
        case .french: "Cette réponse n’a pas aidé."
        case .japanese: "この回答は役に立ちませんでした。"
        case .russian: "Этот ответ не помог."
        case .spanish: "Esta respuesta no me ayudó."
        case .korean: "이 답변은 도움이 되지 않았어요."
        case .german: "Diese Antwort hat nicht geholfen."
        }
    }

    /// What is sent for the typed details: control characters other than line breaks and tabs removed (the
    /// server counts U+001C–U+001F as blank, so a line of only those would be refused for good), then trimmed.
    /// Empty means there is nothing to send.
    static func cleanedDetails(_ text: String) -> String {
        var scalars = String.UnicodeScalarView()
        scalars.append(contentsOf: text.unicodeScalars.filter {
            $0 == "\n" || $0 == "\t" || $0.properties.generalCategory != .control
        })
        return limitedDetails(String(scalars).trimmingCharacters(in: .whitespacesAndNewlines))
    }

    /// Details stay within 500 characters and 6000 UTF-8 bytes, whichever comes first.
    static func limitedDetails(_ text: String) -> String {
        var value = String(text.prefix(detailsCharacterLimit))
        while value.utf8.count > detailsByteLimit { value.removeLast() }
        return value
    }

    enum Copy {
        static func notHelpful(_ language: LioLanguage) -> String {
            switch language {
            case .english: "Not helpful"
            case .chinese: "没帮上"
            case .french: "Pas utile"
            case .japanese: "役に立たない"
            case .russian: "Не помогло"
            case .spanish: "No fue útil"
            case .korean: "도움 안 됨"
            case .german: "Nicht hilfreich"
            }
        }
        static func thanks(_ language: LioLanguage) -> String {
            switch language {
            case .english: "Thanks, we got it."
            case .chinese: "已收到，谢谢。"
            case .french: "Merci, c’est bien reçu."
            case .japanese: "受け取りました。ありがとうございます。"
            case .russian: "Спасибо, мы получили отзыв."
            case .spanish: "Gracias, lo hemos recibido."
            case .korean: "잘 받았어요. 감사해요."
            case .german: "Danke, wir haben es erhalten."
            }
        }
        static func addDetails(_ language: LioLanguage) -> String {
            switch language {
            case .english: "Add details"
            case .chinese: "补充说明"
            case .french: "Ajouter des détails"
            case .japanese: "詳細を追加"
            case .russian: "Добавить детали"
            case .spanish: "Añadir detalles"
            case .korean: "상세 내용 추가"
            case .german: "Details ergänzen"
            }
        }
        static func detailsPrompt(_ language: LioLanguage) -> String {
            switch language {
            case .english: "What went wrong? Don't include personal details."
            case .chinese: "哪里不对？请不要填写个人信息。"
            case .french: "Qu’est-ce qui n’allait pas ? N’incluez pas d’informations personnelles."
            case .japanese: "どこが違いましたか？個人情報は入力しないでください。"
            case .russian: "Что пошло не так? Не указывайте личные данные."
            case .spanish: "¿Qué salió mal? No incluyas datos personales."
            case .korean: "무엇이 잘못됐나요? 개인정보는 입력하지 마세요."
            case .german: "Was hat nicht gestimmt? Bitte keine persönlichen Angaben eintragen."
            }
        }
        static func notSent(_ language: LioLanguage) -> String {
            switch language {
            case .english: "Not sent. Tap to try again."
            case .chinese: "没发出去，点此重试。"
            case .french: "Non envoyé. Touchez pour réessayer."
            case .japanese: "送信できませんでした。タップしてやり直してください。"
            case .russian: "Не отправлено. Нажмите, чтобы повторить."
            case .spanish: "No enviado. Toca para reintentar."
            case .korean: "전송되지 않았어요. 탭해서 다시 시도해 주세요."
            case .german: "Nicht gesendet. Zum erneuten Versuch tippen."
            }
        }
        static func full(_ language: LioLanguage) -> String {
            switch language {
            case .english: "Feedback is full for now."
            case .chinese: "反馈已满，暂不能提交。"
            case .french: "Les retours sont complets pour le moment."
            case .japanese: "現在フィードバックを受け付けられません。"
            case .russian: "Лимит отзывов временно заполнен."
            case .spanish: "Por ahora no se pueden enviar más comentarios."
            case .korean: "현재는 의견을 더 받을 수 없어요."
            case .german: "Das Feedback-Limit ist derzeit erreicht."
            }
        }
        static func confirmTitle(_ language: LioLanguage) -> String {
            switch language {
            case .english: "Send this feedback?"
            case .chinese: "把这次反馈发给我们吗？"
            case .french: "Envoyer ce retour ?"
            case .japanese: "このフィードバックを送りますか？"
            case .russian: "Отправить этот отзыв?"
            case .spanish: "¿Enviar este comentario?"
            case .korean: "이 의견을 보낼까요?"
            case .german: "Dieses Feedback senden?"
            }
        }
        static func confirmAgree(_ language: LioLanguage) -> String {
            switch language {
            case .english: "Agree and send"
            case .chinese: "同意并发送"
            case .french: "Accepter et envoyer"
            case .japanese: "同意して送信"
            case .russian: "Согласиться и отправить"
            case .spanish: "Aceptar y enviar"
            case .korean: "동의하고 보내기"
            case .german: "Zustimmen und senden"
            }
        }
        static func confirmDecline(_ language: LioLanguage) -> String {
            switch language {
            case .english: "Don’t send"
            case .chinese: "不发送"
            case .french: "Ne pas envoyer"
            case .japanese: "送らない"
            case .russian: "Не отправлять"
            case .spanish: "No enviar"
            case .korean: "보내지 않기"
            case .german: "Nicht senden"
            }
        }
        static func confirmMessage(_ language: LioLanguage) -> String {
            switch language {
            case .english: "We’ll keep your “Not helpful” report, any details you submit separately and the related question ID with your account in Hong Kong to investigate the issue. We delete them when you delete your account. Please leave out personal information. You can keep using Lio without sending feedback."
            case .chinese: "我们会把“没帮上”、你另行提交的补充说明和相关提问编号按账号保存在香港，用于排查问题，注销账号时删除。请勿填写个人信息。不发送也能继续使用 Lio。"
            case .french: "Nous conserverons votre signalement « Pas utile », les détails envoyés séparément et l’identifiant de la question avec votre compte à Hong Kong pour examiner le problème. Ils sont supprimés lors de la suppression du compte. N’indiquez pas d’informations personnelles. Vous pouvez continuer à utiliser Lio sans envoyer de retour."
            case .japanese: "「役に立たない」の報告、別で送った詳細、関連する質問 ID を、問題調査のためアカウントとともに香港に保存し、アカウント削除時に削除します。個人情報は記入しないでください。送らなくても Lio を続けられます。"
            case .russian: "Мы сохраним отметку «Не помогло», отдельные пояснения и ID вопроса вместе с вашим аккаунтом в Гонконге, чтобы разобраться с проблемой. Они удаляются при удалении аккаунта. Не указывайте личные данные. Пользоваться Lio можно и без отправки отзыва."
            case .spanish: "Guardaremos tu aviso «No fue útil», los detalles que envíes aparte y el ID de la pregunta con tu cuenta en Hong Kong para investigar el problema. Se eliminan cuando borras tu cuenta. No incluyas datos personales. Puedes seguir usando Lio sin enviar comentarios."
            case .korean: "문제 확인을 위해 ‘도움 안 됨’ 신고, 별도로 보낸 상세 내용, 관련 질문 ID를 계정과 함께 홍콩에 저장하며 계정 삭제 시 함께 삭제해요. 개인정보는 입력하지 마세요. 의견을 보내지 않아도 Lio를 계속 사용할 수 있어요."
            case .german: "Wir speichern deine Meldung „Nicht hilfreich“, separat gesendete Details und die zugehörige Frage-ID mit deinem Konto in Hongkong, um das Problem zu prüfen. Beim Löschen deines Kontos werden sie entfernt. Bitte gib keine persönlichen Daten an. Du kannst Lio auch ohne Feedback weiter nutzen."
            }
        }
        static func reviewPending(_ language: LioLanguage) -> String {
            switch language {
            case .english: "Review pending feedback"
            case .chinese: "核对待发送的反馈"
            case .french: "Vérifier les retours en attente"
            case .japanese: "送信待ちのフィードバックを確認"
            case .russian: "Проверить неотправленные отзывы"
            case .spanish: "Revisar comentarios pendientes"
            case .korean: "보류 중인 의견 확인"
            case .german: "Ausstehendes Feedback prüfen"
            }
        }
        static func pendingIntro(_ language: LioLanguage) -> String {
            switch language {
            case .english: "Check the original feedback below. If you agree, we’ll check whether it arrived and resend only that entry if it wasn’t received."
            case .chinese: "请核对下方的反馈。你同意后，我们会先检查是否收到。只有确定没收到，才会重发你选的这一条。"
            case .french: "Vérifiez le retour ci-dessous. Avec votre accord, nous regarderons s’il est bien arrivé et nous ne renverrons cette entrée que s’il n’a pas été reçu."
            case .japanese: "下のフィードバック内容を確認してください。同意すると届いているか調べ、届いていない場合だけこの 1 件を再送します。"
            case .russian: "Проверьте текст отзыва ниже. С вашего согласия мы посмотрим, дошёл ли он, и отправим повторно только эту запись, если она не получена."
            case .spanish: "Revisa el comentario de abajo. Si aceptas, comprobaremos si llegó y solo reenviaremos esa entrada si no se recibió."
            case .korean: "아래 의견 내용을 확인해 주세요. 동의하시면 도착 여부를 확인한 뒤, 받지 못한 경우에만 선택한 항목을 다시 보내요."
            case .german: "Prüfe dein Feedback unten. Mit deiner Zustimmung schauen wir nach, ob es angekommen ist, und senden nur diesen Eintrag erneut, falls er nicht eingegangen ist."
            }
        }
        static func pendingUnconfirmed(_ language: LioLanguage) -> String {
            switch language {
            case .english: "We couldn’t confirm it arrived. Review this feedback before trying again."
            case .chinese: "暂时无法确认是否送达，请核对这条反馈后再试。"
            case .french: "Impossible de confirmer la réception. Vérifiez ce retour avant de réessayer."
            case .japanese: "届いたか確かめられませんでした。内容を見てからもう一度試してください。"
            case .russian: "Не удалось подтвердить получение. Проверьте этот отзыв перед повторной попыткой."
            case .spanish: "No pudimos confirmar que llegara. Revisa este comentario antes de reintentarlo."
            case .korean: "전달 여부를 확인하지 못했어요. 다시 시도하기 전에 이 의견을 확인해 주세요."
            case .german: "Wir konnten den Eingang nicht bestätigen. Prüfe dieses Feedback vor dem nächsten Versuch."
            }
        }
        static func questionID(_ language: LioLanguage) -> String {
            switch language {
            case .english: "Question ID"
            case .chinese: "提问编号"
            case .french: "ID de question"
            case .japanese: "質問 ID"
            case .russian: "ID вопроса"
            case .spanish: "ID de pregunta"
            case .korean: "질문 ID"
            case .german: "Frage-ID"
            }
        }
        static func feedbackID(_ language: LioLanguage) -> String {
            switch language {
            case .english: "Feedback ID"
            case .chinese: "反馈编号"
            case .french: "ID de retour"
            case .japanese: "フィードバック ID"
            case .russian: "ID отзыва"
            case .spanish: "ID de comentario"
            case .korean: "의견 ID"
            case .german: "Feedback-ID"
            }
        }
        static func checkAndResend(_ language: LioLanguage) -> String {
            switch language {
            case .english: "Check and resend if needed"
            case .chinese: "查收并在未送达时重发"
            case .french: "Vérifier et renvoyer si besoin"
            case .japanese: "確認して未着なら再送"
            case .russian: "Проверить и отправить при необходимости"
            case .spanish: "Comprobar y reenviar si hace falta"
            case .korean: "확인 후 필요 시 다시 보내기"
            case .german: "Prüfen und bei Bedarf erneut senden"
            }
        }
        static func cannotReadSaved(_ language: LioLanguage) -> String {
            switch language {
            case .english: "Can’t read saved feedback right now."
            case .chinese: "暂时无法打开已保存的反馈。"
            case .french: "Impossible d’ouvrir les retours enregistrés pour le moment."
            case .japanese: "保存されたフィードバックを今開けません。"
            case .russian: "Сейчас не удаётся открыть сохранённые отзывы."
            case .spanish: "No se pueden abrir los comentarios guardados ahora."
            case .korean: "지금은 저장된 의견을 열 수 없어요."
            case .german: "Gespeichertes Feedback lässt sich gerade nicht öffnen."
            }
        }
        static func pendingTitle(_ language: LioLanguage) -> String {
            switch language {
            case .english: "Pending feedback"
            case .chinese: "待确认的反馈"
            case .french: "Retours en attente"
            case .japanese: "確認待ちのフィードバック"
            case .russian: "Отзывы в ожидании"
            case .spanish: "Comentarios pendientes"
            case .korean: "확인 대기 중인 의견"
            case .german: "Ausstehendes Feedback"
            }
        }
        static func close(_ language: LioLanguage) -> String {
            switch language {
            case .english: "Close"
            case .chinese: "关闭"
            case .french: "Fermer"
            case .japanese: "閉じる"
            case .russian: "Закрыть"
            case .spanish: "Cerrar"
            case .korean: "닫기"
            case .german: "Schließen"
            }
        }
        static func cancel(_ language: LioLanguage) -> String {
            switch language {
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
        static func send(_ language: LioLanguage) -> String {
            switch language {
            case .english: "Send"
            case .chinese: "发送"
            case .french: "Envoyer"
            case .japanese: "送信"
            case .russian: "Отправить"
            case .spanish: "Enviar"
            case .korean: "보내기"
            case .german: "Senden"
            }
        }
    }
}

/// Which of an answer's two feedback lines a call is about: the fixed "Not helpful", or the details after it.
public enum LioAnswerFeedbackStep: Hashable, Sendable { case notHelpful, details }

/// How one feedback call ended. `notSent` covers every case where it is not known to have arrived.
public enum LioAnswerFeedbackOutcome: Equatable, Sendable { case sent, notSent, full, unavailable }

/// A decision covers one tap and its exact payload. Reopening the prompt requires another choice.
@MainActor final class LioFeedbackChoice {
    let original: String?
    private var send: (() -> Void)?

    init(original: String? = nil, _ send: @escaping () -> Void) {
        self.original = original
        self.send = send
    }

    func decide(agree: Bool) {
        let action = send
        send = nil
        if agree { action?() }
    }
}

/// A local, single-use choice for one saved action. No credentials or transcript are carried by the view.
@MainActor public final class LioPendingFeedback: Identifiable {
    public let id: String
    public let messageID: String
    public let text: String
    private var retry: (@MainActor () async -> LioAnswerFeedbackOutcome)?

    public init(actionID: String, messageID: String, text: String,
                retry: @escaping @MainActor () async -> LioAnswerFeedbackOutcome) {
        id = actionID
        self.messageID = messageID
        self.text = text
        self.retry = retry
    }

    func confirm() async -> LioAnswerFeedbackOutcome {
        guard let retry else { return .notSent }
        self.retry = nil
        return await retry()
    }
}

/// What sends answer feedback for Lio. The host keeps one for the signed-in session and handles one call at a time.
/// Each call names only the answer's message; Lio never passes chat text, place or device details.
@MainActor public protocol LioAnswerFeedbackSending: AnyObject {
    /// Reads only the current account's local originals. Nil means the list is unavailable.
    func pendingFeedback() async -> [LioPendingFeedback]?
    /// The fixed "Not helpful" line for this message's answer.
    func notHelpful(messageID: String, problem: String) async -> LioAnswerFeedbackOutcome
    /// What the traveller typed after "Not helpful" went through.
    func addDetails(messageID: String, text: String) async -> LioAnswerFeedbackOutcome
    /// Called for every Lio line the server is found to have confirmed (this message, this exact text), including
    /// older ones found while handling another call. `LioHome` keeps them (see `LioFeedbackLedger`).
    var onLineConfirmed: (@MainActor (_ messageID: String, _ text: String) -> Void)? { get set }
    /// Tries the same step again with the text first sent for it. A line already saved on this device for this
    /// message and text is only looked up, never sent as a new one, even by a host made after the app came back.
    func retry(_ step: LioAnswerFeedbackStep, messageID: String, text: String) async -> LioAnswerFeedbackOutcome
}

/// Where one answer's feedback stands. Kept by `LioHome` per turn, so it survives scrolling and re-rendering.
enum LioAnswerFeedbackPhase: Equatable {
    case ready, sending(LioAnswerFeedbackStep), sent, detailsSent, notSent(LioAnswerFeedbackStep), full

    init(_ outcome: LioAnswerFeedbackOutcome, after step: LioAnswerFeedbackStep) {
        switch outcome {
        case .sent: self = step == .notHelpful ? .sent : .detailsSent
        case .notSent, .unavailable: self = .notSent(step)
        case .full: self = .full
        }
    }

    var isSending: Bool { if case .sending = self { true } else { false } }
}

#if DEBUG
/// Debug preview stand-in for the host (`--lio-preview --lio-answer-feedback-preview`). Nothing leaves the device.
/// With `--lio-answer-feedback-fail-once` the first call does not go through, so the retry path can be shown.
@MainActor public final class LioAnswerFeedbackPreview: LioAnswerFeedbackSending {
    public static let launch: LioAnswerFeedbackPreview? = {
        let arguments = ProcessInfo.processInfo.arguments
        guard arguments.contains("--lio-answer-feedback-preview") else { return nil }
        return LioAnswerFeedbackPreview(failsFirst: arguments.contains("--lio-answer-feedback-fail-once"))
    }()

    private var failsNext: Bool
    public var onLineConfirmed: (@MainActor (_ messageID: String, _ text: String) -> Void)?
    public init(failsFirst: Bool) { failsNext = failsFirst }

    public func pendingFeedback() async -> [LioPendingFeedback]? { [] }
    public func notHelpful(messageID: String, problem: String) async -> LioAnswerFeedbackOutcome { await answer() }
    public func addDetails(messageID: String, text: String) async -> LioAnswerFeedbackOutcome { await answer() }
    public func retry(_ step: LioAnswerFeedbackStep, messageID: String, text: String) async -> LioAnswerFeedbackOutcome {
        await answer()
    }

    private func answer() async -> LioAnswerFeedbackOutcome {
        try? await Task.sleep(for: .milliseconds(300))
        if failsNext { failsNext = false; return .notSent }
        return .sent
    }
}
#endif

#if os(iOS)
private extension View {
    func feedbackChoice(_ choice: Binding<LioFeedbackChoice?>, language: LioLanguage) -> some View {
        alert(LioAnswerFeedbackFeature.Copy.confirmTitle(language), isPresented: Binding(
            get: { choice.wrappedValue != nil }, set: { if !$0 { choice.wrappedValue = nil } }
        ), presenting: choice.wrappedValue) { pending in
            Button(LioAnswerFeedbackFeature.Copy.confirmAgree(language)) { pending.decide(agree: true) }
                .accessibilityIdentifier("lio.answer.feedback.agree")
            Button(LioAnswerFeedbackFeature.Copy.confirmDecline(language), role: .cancel) { pending.decide(agree: false) }
                .accessibilityIdentifier("lio.answer.feedback.decline")
        } message: { pending in
            let detail = pending.original.map { $0 + "\n\n" } ?? ""
            Text(verbatim: detail + LioAnswerFeedbackFeature.Copy.confirmMessage(language))
        }
    }
}

/// What follows a finished answer: the AI line and the feedback control, each when the build shows it.
struct LioAnswerFooter: View {
    struct Feedback {
        let phase: LioAnswerFeedbackPhase
        /// False while another answer's feedback is on its way (one at a time).
        let enabled: Bool
        let notHelpful: () -> Void
        let addDetails: () -> Void
        let retry: () -> Void
        let retryText: String?
        let review: (() -> Void)?
    }

    let language: LioLanguage
    let showsDisclosure: Bool
    var feedback: Feedback?
    @State private var choice: LioFeedbackChoice?
    @Environment(\.dynamicTypeSize) private var typeSize

    var body: some View {
        if showsDisclosure || feedback != nil {
            VStack(alignment: .leading, spacing: LioTheme.Spacing.xxs) {
                if showsDisclosure {
                    // One wrapping text element (the symbol is inline), so it grows with Dynamic Type instead of clipping.
                    (Text(Image(systemName: "sparkles")) + Text(" ")
                        + Text(LioAIDisclosureFeature.text(language)))
                        .font(.footnote)
                        .foregroundStyle(LioTheme.inkSecondary)
                        .multilineTextAlignment(.leading)
                        .fixedSize(horizontal: false, vertical: true)
                        .frame(maxWidth: .infinity, alignment: .leading)
                        .accessibilityLabel(LioAIDisclosureFeature.text(language))
                        .accessibilityIdentifier("lio.answer.ai-disclosure")
                }
                if let feedback {
                    feedbackRow(feedback).feedbackChoice($choice, language: language)
                    if let review = feedback.review {
                        let label = LioAnswerFeedbackFeature.Copy.reviewPending(language)
                        action(Text(label), label: label, id: "lio.answer.feedback.review",
                               enabled: feedback.enabled, perform: review)
                    }
                }
            }
        }
    }

    @ViewBuilder
    private func feedbackRow(_ feedback: Feedback) -> some View {
        let row = typeSize.isAccessibilitySize
            ? AnyLayout(VStackLayout(alignment: .leading, spacing: LioTheme.Spacing.xxs))
            : AnyLayout(HStackLayout(spacing: LioTheme.Spacing.sm))
        row {
            switch feedback.phase {
            case .ready, .sending(.notHelpful):
                action(Text(Image(systemName: "hand.thumbsdown")) + Text(" ")
                       + Text(LioAnswerFeedbackFeature.Copy.notHelpful(language)),
                       label: LioAnswerFeedbackFeature.Copy.notHelpful(language),
                       id: "lio.answer.feedback.not-helpful",
                       enabled: feedback.enabled && feedback.phase == .ready, perform: { choice = LioFeedbackChoice(feedback.notHelpful) })
            case .sent, .sending(.details):
                note(LioAnswerFeedbackFeature.Copy.thanks(language), id: "lio.answer.feedback.sent")
                action(Text(LioAnswerFeedbackFeature.Copy.addDetails(language)),
                       label: LioAnswerFeedbackFeature.Copy.addDetails(language),
                       id: "lio.answer.feedback.details",
                       enabled: feedback.enabled && feedback.phase == .sent, perform: feedback.addDetails)
            case .detailsSent:
                note(LioAnswerFeedbackFeature.Copy.thanks(language), id: "lio.answer.feedback.sent")
            case .notSent:
                action(Text(LioAnswerFeedbackFeature.Copy.notSent(language)),
                       label: LioAnswerFeedbackFeature.Copy.notSent(language),
                       id: "lio.answer.feedback.retry", enabled: feedback.enabled, perform: { choice = LioFeedbackChoice(original: feedback.retryText, feedback.retry) })
            case .full:
                note(LioAnswerFeedbackFeature.Copy.full(language), id: "lio.answer.feedback.full")
            }
            if feedback.phase.isSending {
                ProgressView()
                    .controlSize(.small)
                    .tint(LioTheme.inkSecondary)
                    .accessibilityIdentifier("lio.answer.feedback.sending")
            }
        }
        .frame(maxWidth: .infinity, alignment: .leading)
    }

    private func action(_ text: Text, label: String, id: String, enabled: Bool,
                        perform: @escaping () -> Void) -> some View {
        Button(action: perform) {
            text
                .font(.footnote.weight(.semibold))
                .foregroundStyle(enabled ? LioTheme.vermilion : LioTheme.inkSecondary)
                .multilineTextAlignment(.leading)
                .fixedSize(horizontal: false, vertical: true)
                .frame(minHeight: 44)
                .contentShape(Rectangle())
        }
        .buttonStyle(.plain)
        .disabled(!enabled)
        .accessibilityLabel(label)
        .accessibilityIdentifier(id)
    }

    private func note(_ text: String, id: String) -> some View {
        Text(text)
            .font(.footnote)
            .foregroundStyle(LioTheme.inkSecondary)
            .multilineTextAlignment(.leading)
            .fixedSize(horizontal: false, vertical: true)
            .frame(minHeight: 44)
            .accessibilityIdentifier(id)
    }
}

/// Local review only. Each action has its own confirmation, including equal lines under different IDs.
struct LioPendingFeedbackSheet: View {
    let language: LioLanguage
    let lines: [LioPendingFeedback]?
    let busy: Bool
    let result: LioAnswerFeedbackOutcome?
    let question: (String) -> String?
    let confirm: (LioPendingFeedback) -> Void
    @State private var choice: LioFeedbackChoice?
    @Environment(\.dismiss) private var dismiss

    var body: some View {
        NavigationStack {
            List {
                Text(LioAnswerFeedbackFeature.Copy.pendingIntro(language))
                if busy {
                    ProgressView()
                } else if let result {
                    Text(result == .sent ? LioAnswerFeedbackFeature.Copy.thanks(language)
                         : LioAnswerFeedbackFeature.Copy.pendingUnconfirmed(language))
                }
                if let lines {
                    ForEach(lines) { line in
                        Section {
                            if let prompt = question(line.messageID) {
                                Text(verbatim: prompt).font(.subheadline)
                            }
                            Text(LioAnswerFeedbackFeature.Copy.questionID(language) + " · " + line.messageID)
                                .font(.caption).foregroundStyle(.secondary)
                            Text(verbatim: line.text).accessibilityIdentifier("lio.answer.feedback.original")
                            Text(LioAnswerFeedbackFeature.Copy.feedbackID(language) + " · " + line.id)
                                .font(.caption).foregroundStyle(.secondary)
                            Button(LioAnswerFeedbackFeature.Copy.checkAndResend(language)) {
                                choice = LioFeedbackChoice(original: line.text) { confirm(line) }
                            }
                            .disabled(busy)
                            .accessibilityIdentifier("lio.answer.feedback.review.select")
                        }
                    }
                } else if !busy {
                    Text(LioAnswerFeedbackFeature.Copy.cannotReadSaved(language))
                }
            }
            .navigationTitle(LioAnswerFeedbackFeature.Copy.pendingTitle(language))
            .navigationBarTitleDisplayMode(.inline)
            .toolbar {
                ToolbarItem(placement: .cancellationAction) {
                    Button(LioAnswerFeedbackFeature.Copy.close(language)) { dismiss() }
                }
            }
            .feedbackChoice($choice, language: language)
        }
    }
}

/// The optional details after "Not helpful": one field, then Send.
struct LioAnswerFeedbackDetailsSheet: View {
    let language: LioLanguage
    let onSend: (String) -> Void
    @State private var choice: LioFeedbackChoice?
    @State private var text = ""
    @FocusState private var typing: Bool
    @Environment(\.dismiss) private var dismiss
    @Environment(\.dynamicTypeSize) private var typeSize

    private var trimmed: String { LioAnswerFeedbackFeature.cleanedDetails(text) }

    var body: some View {
        VStack(alignment: .leading, spacing: 0) {
            let controls = typeSize.isAccessibilitySize
                ? AnyLayout(VStackLayout(alignment: .leading, spacing: LioTheme.Spacing.xs))
                : AnyLayout(HStackLayout(spacing: LioTheme.Spacing.sm))
            controls {
                Button { dismiss() } label: {
                    Text(LioAnswerFeedbackFeature.Copy.cancel(language))
                        .font(.body)
                        .foregroundStyle(LioTheme.vermilion)
                        .fixedSize(horizontal: false, vertical: true)
                        .frame(minHeight: 44)
                        .contentShape(Rectangle())
                }
                .buttonStyle(.plain)
                .accessibilityIdentifier("lio.answer.feedback.details.cancel")
                if !typeSize.isAccessibilitySize { Spacer() }
                Button(action: send) {
                    Text(LioAnswerFeedbackFeature.Copy.send(language))
                        .font(.headline)
                        .foregroundStyle(trimmed.isEmpty ? LioTheme.inkSecondary : LioTheme.vermilion)
                        .fixedSize(horizontal: false, vertical: true)
                        .frame(minHeight: 44)
                        .contentShape(Rectangle())
                }
                .buttonStyle(.plain)
                .disabled(trimmed.isEmpty)
                .accessibilityIdentifier("lio.answer.feedback.details.send")
            }
            .tint(LioTheme.vermilion)
            .padding(.horizontal, LioTheme.Spacing.md)
            .padding(.top, LioTheme.Spacing.sm)
            Form {
                Section {
                    TextField(LioAnswerFeedbackFeature.Copy.detailsPrompt(language), text: $text, axis: .vertical)
                        .lineLimit(3...8)
                        .focused($typing)
                        .accessibilityIdentifier("lio.answer.feedback.details.text")
                        .onChange(of: text) { _, value in
                            let limited = LioAnswerFeedbackFeature.limitedDetails(value)
                            if limited != value { text = limited }
                        }
                } header: {
                    Text(LioAnswerFeedbackFeature.Copy.addDetails(language))
                        .foregroundStyle(LioTheme.inkSecondary)
                } footer: {
                    Text("\(text.count)/\(LioAnswerFeedbackFeature.detailsCharacterLimit)")
                        .foregroundStyle(LioTheme.inkSecondary)
                        .accessibilityIdentifier("lio.answer.feedback.details.count")
                }
                .lioRow()
            }
            .lioPage()
            .tint(LioTheme.vermilion)
        }
        .background(LioTheme.paper)
        .task { typing = true }
        .feedbackChoice($choice, language: language)
    }

    private func send() {
        let details = trimmed
        guard !details.isEmpty else { return }
        choice = LioFeedbackChoice { [onSend, dismiss] in
            onSend(details)
            dismiss()
        }
    }
}
#endif
