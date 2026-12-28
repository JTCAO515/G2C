import Foundation

/// #1796 Face-to-face translation: two people share one phone and take turns. Each turn is spoken in one language and
/// shown, and read aloud, in the other. This file touches neither the network nor the disk; the conversation lives in
/// memory for as long as the page is open. The page itself sends each recording through the Translation tool's relay
/// and, as that tool does, keeps the recent translations (at most 20) in its history on this phone; "Clear" here
/// empties the conversation on screen, and the history is cleared in the Translation tool.
enum LioFaceToFaceSide: Hashable, Sendable {
    case me, other

    var opposite: Self { self == .me ? .other : .me }
}

struct LioFaceToFaceTurn: Identifiable, Equatable, Sendable {
    let id: UUID
    let speaker: LioFaceToFaceSide
    /// What was said, as heard.
    let original: String
    /// The same, in the other person's language.
    let translated: String

    /// The turn in `side`'s own language: its words when that side spoke, the translation when the other did.
    func text(for side: LioFaceToFaceSide) -> String {
        side == speaker ? original : translated
    }
}

struct LioFaceToFaceConversation: Equatable, Sendable {
    /// Only the latest turns are kept: a long chat never grows without bound.
    static let maximumTurns = 40

    private(set) var turns: [LioFaceToFaceTurn] = []
    /// The language the person holding the phone speaks.
    private(set) var meLanguage: LioTranslationLanguage
    /// The other person's language: always paired as `zh <-> travellerLanguage` (`zh` defaults to `en`).
    private(set) var otherLanguage: LioTranslationLanguage

    init(meLanguage: LioTranslationLanguage, otherLanguage: LioTranslationLanguage? = nil) {
        self.meLanguage = meLanguage
        if let otherLanguage, otherLanguage != meLanguage {
            self.otherLanguage = otherLanguage
        } else {
            self.otherLanguage = Self.counterpart(of: meLanguage)
        }
    }

    /// The traveller speaks the app's language; every non-Chinese language pairs with Chinese (`zh`),
    /// and a Chinese traveller defaults to pairing with English (`en`).
    init(appLanguage: LioLanguage) {
        self.init(meLanguage: LioTranslationLanguage(appLanguage: appLanguage))
    }

    func language(of side: LioFaceToFaceSide) -> LioTranslationLanguage {
        side == .me ? meLanguage : otherLanguage
    }

    /// What a turn by `speaker` is translated from and into.
    func route(for speaker: LioFaceToFaceSide) -> (source: LioTranslationLanguage, target: LioTranslationLanguage) {
        (language(of: speaker), language(of: speaker.opposite))
    }

    var latest: LioFaceToFaceTurn? { turns.last }

    @discardableResult
    mutating func add(speaker: LioFaceToFaceSide, original: String, translated: String) -> LioFaceToFaceTurn {
        let turn = LioFaceToFaceTurn(id: UUID(), speaker: speaker, original: original, translated: translated)
        turns.append(turn)
        if turns.count > Self.maximumTurns { turns.removeFirst(turns.count - Self.maximumTurns) }
        return turn
    }

    /// Swaps who speaks which language while preserving the active pair. The turns so far are cleared:
    /// they would no longer read the right way round.
    mutating func swapLanguages() {
        let previousMe = meLanguage
        meLanguage = otherLanguage
        otherLanguage = previousMe
        turns.removeAll()
    }

    mutating func clear() { turns.removeAll() }

    static func counterpart(of language: LioTranslationLanguage) -> LioTranslationLanguage {
        language == .chinese ? .english : .chinese
    }
}

enum LioFaceToFaceCopy {
    static func title(_ language: LioLanguage) -> String {
        switch language {
        case .english: "Face to Face"
        case .chinese: "面对面翻译"
        case .french: "Face à face"
        case .japanese: "対面翻訳"
        case .russian: "Лицом к лицу"
        case .spanish: "Cara a cara"
        case .korean: "대면 번역"
        case .german: "Gespräch"
        }
    }

    static func summary(_ language: LioLanguage) -> String {
        switch language {
        case .english: "Take turns; each hears their own language"
        case .chinese: "轮流说话，各听各的语言"
        case .french: "Parlez chacun votre tour dans votre langue"
        case .japanese: "交互に話して、それぞれの言語で聞く"
        case .russian: "Говорите по очереди на своём языке"
        case .spanish: "Hablen por turnos; cada uno escucha su idioma"
        case .korean: "번갈아 말하고 각자의 언어로 들으세요"
        case .german: "Abwechselnd sprechen – jeder hört seine eigene Sprache"
        }
    }

    /// Shown on a side's talk button.
    static func holdToTalk(_ spoken: LioTranslationLanguage, _ language: LioLanguage) -> String {
        let name = spoken.sentenceName(in: language)
        return switch language {
        case .english: "Hold to speak \(name)"
        case .chinese: "按住说\(name)"
        case .french: "Maintenez pour parler \(name)"
        case .japanese: "長押しして\(name)で話す"
        case .russian: "Удерживайте, чтобы говорить \(name)"
        case .spanish: "Mantén presionado para hablar \(name)"
        case .korean: "길게 눌러 \(name)로 말하기"
        case .german: "Halten, um \(name) zu sprechen"
        }
    }

    /// The same, in the words of the language that side speaks, so the person across can read their own button.
    static func holdToTalkInOwnLanguage(_ spoken: LioTranslationLanguage) -> String {
        LioVoiceInputCopy.holdToTalk(spoken.appLanguage)
    }

    static func languageName(_ spoken: LioTranslationLanguage, _ language: LioLanguage) -> String {
        spoken.displayName(in: language)
    }

    /// The hint in the traveller's own panel, in the app's language.
    static func waitingForYou(_ language: LioLanguage, spoken: LioTranslationLanguage) -> String {
        let name = spoken.sentenceName(in: language)
        return switch language {
        case .english: "Hold the button and speak \(name). The other person’s words appear here."
        case .chinese: "按住按钮说\(name)，对方的话会显示在这里。"
        case .french: "Maintenez le bouton et parlez \(name). Les paroles de l’autre personne s’afficheront ici."
        case .japanese: "ボタンを押しながら\(name)で話してください。相手の言葉がここに表示されます。"
        case .russian: "Удерживайте кнопку и говорите \(name). Здесь появится перевод слов собеседника."
        case .spanish: "Mantén presionado el botón y habla \(name). Lo que diga la otra persona aparecerá aquí."
        case .korean: "버튼을 길게 누르고 \(name)로 말하세요. 상대방의 말이 여기에 표시됩니다."
        case .german: "Halte die Taste gedrückt und sprich \(name). Was dein Gegenüber sagt, erscheint hier."
        }
    }

    static func listen(_ spoken: LioTranslationLanguage) -> String {
        LioTranslationCopy.listen(spoken.appLanguage)
    }

    static func translating(_ language: LioLanguage) -> String {
        LioTranslationCopy.translating(language)
    }

    static func waiting(_ spoken: LioTranslationLanguage) -> String {
        switch spoken {
        case .english: "Hold the button and speak. The other person’s words appear here."
        case .chinese: "按住按钮说话，对方的话会显示在这里。"
        case .french: "Maintenez le bouton et parlez. Les paroles de l’autre personne s’afficheront ici."
        case .japanese: "ボタンを押しながら話してください。相手の言葉がここに表示されます。"
        case .russian: "Удерживайте кнопку и говорите. Здесь появится перевод слов собеседника."
        case .spanish: "Mantén presionado el botón y habla. Lo que diga la otra persona aparecerá aquí."
        case .korean: "버튼을 길게 누르고 말하세요. 상대방의 말이 여기에 표시됩니다."
        case .german: "Halte die Taste gedrückt und sprich. Was dein Gegenüber sagt, erscheint hier."
        }
    }

    static func sameDirection(_ language: LioLanguage) -> String {
        switch language {
        case .english: "Same direction"
        case .chinese: "同一方向"
        case .french: "Même sens"
        case .japanese: "同じ向き"
        case .russian: "В одну сторону"
        case .spanish: "Misma dirección"
        case .korean: "같은 방향"
        case .german: "Gleiche Richtung"
        }
    }

    static func faceEachOther(_ language: LioLanguage) -> String {
        switch language {
        case .english: "Face each other"
        case .chinese: "面对面"
        case .french: "Face à face"
        case .japanese: "向かい合わせ"
        case .russian: "Лицом к лицу"
        case .spanish: "Frente a frente"
        case .korean: "마주 보기"
        case .german: "Gegenüber"
        }
    }

    static func readingAloudOn(_ language: LioLanguage) -> String {
        switch language {
        case .english: "Reading aloud is on"
        case .chinese: "朗读已开"
        case .french: "Lecture vocale activée"
        case .japanese: "読み上げオン"
        case .russian: "Озвучивание включено"
        case .spanish: "Lectura en voz alta activada"
        case .korean: "읽어주기 켜짐"
        case .german: "Vorlesen ist ein"
        }
    }

    static func readingAloudOff(_ language: LioLanguage) -> String {
        switch language {
        case .english: "Reading aloud is off"
        case .chinese: "朗读已关"
        case .french: "Lecture vocale désactivée"
        case .japanese: "読み上げオフ"
        case .russian: "Озвучивание выключено"
        case .spanish: "Lectura en voz alta desactivada"
        case .korean: "읽어주기 꺼짐"
        case .german: "Vorlesen ist aus"
        }
    }

    static func transcript(_ language: LioLanguage) -> String {
        switch language {
        case .english: "Transcript"
        case .chinese: "对话记录"
        case .french: "Historique"
        case .japanese: "会話履歴"
        case .russian: "История диалога"
        case .spanish: "Transcripción"
        case .korean: "대화 기록"
        case .german: "Gesprächsverlauf"
        }
    }

    static func typePlaceholder(_ language: LioLanguage) -> String {
        switch language {
        case .english: "Type your message"
        case .chinese: "输入要翻译的内容"
        case .french: "Saisissez votre message"
        case .japanese: "メッセージを入力"
        case .russian: "Введите сообщение"
        case .spanish: "Escribe tu mensaje"
        case .korean: "메시지를 입력하세요"
        case .german: "Nachricht eingeben"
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

    static func swapLanguages(_ language: LioLanguage) -> String {
        switch language {
        case .english: "Swap languages"
        case .chinese: "对调语言"
        case .french: "Inverser les langues"
        case .japanese: "言語を入れ替え"
        case .russian: "Поменять языки местами"
        case .spanish: "Intercambiar idiomas"
        case .korean: "언어 바꾸기"
        case .german: "Sprachen tauschen"
        }
    }

    static func typeInstead(_ language: LioLanguage) -> String {
        switch language {
        case .english: "Type instead"
        case .chinese: "改为打字"
        case .french: "Saisir au clavier"
        case .japanese: "入力に切り替える"
        case .russian: "Ввести текстом"
        case .spanish: "Escribir en su lugar"
        case .korean: "직접 입력"
        case .german: "Stattdessen tippen"
        }
    }

    static func transcriptEmpty(_ language: LioLanguage) -> String {
        switch language {
        case .english: "Nothing said yet."
        case .chinese: "还没有对话。"
        case .french: "Aucun échange pour le moment."
        case .japanese: "まだ会話はありません。"
        case .russian: "Диалог пока пуст."
        case .spanish: "Aún no hay conversación."
        case .korean: "아직 대화가 없습니다."
        case .german: "Noch nichts gesprochen."
        }
    }

    static func you(_ language: LioLanguage) -> String {
        switch language {
        case .english: "You"
        case .chinese: "你"
        case .french: "Vous"
        case .japanese: "あなた"
        case .russian: "Вы"
        case .spanish: "Tú"
        case .korean: "나"
        case .german: "Du"
        }
    }

    static func otherPerson(_ language: LioLanguage) -> String {
        switch language {
        case .english: "Other person"
        case .chinese: "对方"
        case .french: "Interlocuteur"
        case .japanese: "相手"
        case .russian: "Собеседник"
        case .spanish: "Otra persona"
        case .korean: "상대방"
        case .german: "Gegenüber"
        }
    }

    static func clear(_ language: LioLanguage) -> String {
        switch language {
        case .english: "Clear"
        case .chinese: "清空"
        case .french: "Effacer"
        case .japanese: "消去"
        case .russian: "Очистить"
        case .spanish: "Borrar"
        case .korean: "지우기"
        case .german: "Leeren"
        }
    }

    static func problem(_ failure: LioTranslationFailure, _ language: LioLanguage) -> String {
        LioTranslationCopy.problem(failure, language)
    }
}

/// #1796: the registry's switch for the tool. Off unless the build says YES.
enum LioFaceToFaceFeature {
    static let infoKey = "G2CFaceToFaceEnabled"
}
