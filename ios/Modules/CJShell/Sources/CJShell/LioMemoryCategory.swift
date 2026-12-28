import Foundation

/// Display groups for saved memories (#2002). Presentation only: the group comes from the slot string the service
/// stored with the item, never from the memory text, and a slot this app does not know falls into `.other`.
/// Nothing here reads or writes a memory.
enum LioMemoryCategory: String, CaseIterable, Hashable, Sendable {
    case food, pace, budget, lodging, interests, companions, transport, language, other

    /// Slots the service writes today are `diet.*`, `travel.pace`, `travel.budget`, `lodging.style`,
    /// `travel.interests` and `quiet.entrance` (backend `lio_memory_preferences.py`); the rest are the groups
    /// the 58.1 plan names, so a later slot lands in the right place without an App change.
    private static let exact: [String: Self] = [
        "travel.pace": .pace, "travel.budget": .budget, "travel.interests": .interests,
        "travel.companions": .companions, "travel.transport": .transport, "travel.mobility": .transport,
        "profile.language": .language
    ]
    private static let prefixes: [String: Self] = [
        "diet": .food, "food": .food, "cuisine": .food,
        "pace": .pace, "budget": .budget,
        "lodging": .lodging, "hotel": .lodging, "stay": .lodging,
        "interest": .interests, "interests": .interests,
        "companion": .companions, "companions": .companions,
        "transport": .transport, "mobility": .transport,
        "language": .language
    ]

    init(slot: String) {
        let key = slot.trimmingCharacters(in: .whitespacesAndNewlines).lowercased()
        if let match = Self.exact[key] {
            self = match
        } else if let head = key.split(separator: ".").first, let match = Self.prefixes[String(head)] {
            self = match
        } else {
            self = .other
        }
    }

    /// Reading order on the page. `.other` is always last.
    static let order: [Self] = allCases

    /// Names for the memory groups across all 7 supported languages.
    func title(_ language: ShellLanguage) -> String {
        switch self {
        case .food:
            switch language {
            case .english: "Food preferences"
            case .chinese: "饮食"
            case .french: "Préférences alimentaires"
            case .japanese: "食事の好み"
            case .russian: "Предпочтения в еде"
            case .spanish: "Preferencias de comida"
            case .korean: "음식 취향"
            case .german: "Essensvorlieben"
            }
        case .pace:
            switch language {
            case .english: "Travel pace"
            case .chinese: "节奏"
            case .french: "Rythme de voyage"
            case .japanese: "旅行のペース"
            case .russian: "Темп поездок"
            case .spanish: "Ritmo de viaje"
            case .korean: "여행 속도"
            case .german: "Reisetempo"
            }
        case .budget:
            switch language {
            case .english: "Budget"
            case .chinese: "预算"
            case .french: "Budget"
            case .japanese: "予算"
            case .russian: "Бюджет"
            case .spanish: "Presupuesto"
            case .korean: "예산"
            case .german: "Budget"
            }
        case .lodging:
            switch language {
            case .english: "Lodging"
            case .chinese: "住宿"
            case .french: "Hébergement"
            case .japanese: "宿泊"
            case .russian: "Жильё"
            case .spanish: "Alojamiento"
            case .korean: "숙소"
            case .german: "Unterkunft"
            }
        case .interests:
            switch language {
            case .english: "Interests"
            case .chinese: "兴趣"
            case .french: "Centres d’intérêt"
            case .japanese: "興味・関心"
            case .russian: "Интересы"
            case .spanish: "Intereses"
            case .korean: "관심사"
            case .german: "Interessen"
            }
        case .companions:
            switch language {
            case .english: "Travel companions"
            case .chinese: "同行"
            case .french: "Accompagnants"
            case .japanese: "同行者"
            case .russian: "Попутчики"
            case .spanish: "Acompañantes"
            case .korean: "동행인"
            case .german: "Reisebegleitung"
            }
        case .transport:
            switch language {
            case .english: "Transport preferences"
            case .chinese: "出行方式"
            case .french: "Transports préférés"
            case .japanese: "移動手段"
            case .russian: "Предпочтения в транспорте"
            case .spanish: "Preferencias de transporte"
            case .korean: "이동 수단"
            case .german: "Verkehrsmittel"
            }
        case .language:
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
        case .other:
            switch language {
            case .english: "Other"
            case .chinese: "其他"
            case .french: "Autre"
            case .japanese: "その他"
            case .russian: "Другое"
            case .spanish: "Otros"
            case .korean: "기타"
            case .german: "Sonstiges"
            }
        }
    }

    var symbol: String {
        switch self {
        case .food: "fork.knife"
        case .pace: "figure.walk"
        case .budget: "banknote"
        case .lodging: "bed.double"
        case .interests: "star"
        case .companions: "person.2"
        case .transport: "tram"
        case .language: "text.bubble"
        case .other: "bookmark"
        }
    }
}

struct LioMemoryGroup<Element>: Identifiable {
    let category: LioMemoryCategory
    let items: [Element]
    var id: LioMemoryCategory { category }
}

enum LioMemoryGrouping {
    /// Non-empty groups in page order. Items keep the order they arrived in inside their group.
    static func groups<Element>(_ items: [Element], slot: (Element) -> String) -> [LioMemoryGroup<Element>] {
        var buckets: [LioMemoryCategory: [Element]] = [:]
        for item in items { buckets[LioMemoryCategory(slot: slot(item)), default: []].append(item) }
        return LioMemoryCategory.order.compactMap { category in
            buckets[category].map { LioMemoryGroup(category: category, items: $0) }
        }
    }
}

/// Words on the memory page that are not data: what Lio remembers, how to trigger it, where an item came from.
/// Copy for the page title, description, empty title and empty description is from `ui-copy.json`
/// (`memory.page.*`, `memory.empty.*`, `memory.applied.description`); the rest is placeholder copy.
enum LioMemoryCopy {
    static func pageTitle(_ language: ShellLanguage) -> String {
        switch language {
        case .english: "My memories"
        case .chinese: "我的记忆"
        case .french: "Mes mémoires"
        case .japanese: "私の記憶"
        case .russian: "Моя память"
        case .spanish: "Mis recuerdos"
        case .korean: "내 기억"
        case .german: "Meine Erinnerungen"
        }
    }

    static func pageDescription(_ language: ShellLanguage) -> String {
        switch language {
        case .english: "Edit, pause, or delete a memory anytime."
        case .chinese: "你可随时修改、停用或删除记忆。"
        case .french: "Modifiez, mettez en pause ou supprimez une mémoire à tout moment."
        case .japanese: "記憶はいつでも編集、一時停止、削除できます。"
        case .russian: "Любую запись можно изменить, поставить на паузу или удалить в любой момент."
        case .spanish: "Edita, pausa o elimina un recuerdo cuando quieras."
        case .korean: "언제든지 기억을 수정, 일시중지 또는 삭제할 수 있습니다."
        case .german: "Du kannst jede Erinnerung jederzeit bearbeiten, pausieren oder löschen."
        }
    }

    /// Text only. Whether an answer really used a memory is not read from the service here.
    static func usageNote(_ language: ShellLanguage) -> String {
        switch language {
        case .english: "When Lio uses a memory in an answer, it says so: “Based on your saved preference…”."
        case .chinese: "Lio 在回答里用到记忆时，会标注「按你记住的…」。"
        case .french: "Lorsque Lio utilise une mémoire dans une réponse, il l’indique : « D’après votre préférence enregistrée… »."
        case .japanese: "Lio が回答で記憶を使ったときは「保存した好みにもとづき…」と示します。"
        case .russian: "Когда Lio использует запись памяти в ответе, он помечает это: «По вашему сохранённому предпочтению…»."
        case .spanish: "Cuando Lio usa un recuerdo en una respuesta, lo indica: «Según tu preferencia guardada…»."
        case .korean: "Lio가 답변에 기억을 활용하면 ‘저장된 선호에 따라…’라고 표시합니다."
        case .german: "Wenn Lio eine Erinnerung in einer Antwort nutzt, steht dort: „Gemäß deiner gespeicherten Vorliebe…“."
        }
    }

    static func emptyTitle(_ language: ShellLanguage) -> String {
        switch language {
        case .english: "No memories yet"
        case .chinese: "还没有记忆"
        case .french: "Aucune mémoire pour l’instant"
        case .japanese: "まだ記憶はありません"
        case .russian: "Записей пока нет"
        case .spanish: "Aún no hay recuerdos"
        case .korean: "아직 기억이 없습니다"
        case .german: "Noch keine Erinnerungen"
        }
    }

    static func emptyDescription(_ language: ShellLanguage) -> String {
        switch language {
        case .english: "Share a preference in chat, then tap Remember when Lio suggests it."
        case .chinese: "聊天时说出偏好，看到建议就点「记住」。"
        case .french: "Partagez une préférence dans le chat, puis touchez Mémoriser quand Lio le propose."
        case .japanese: "チャットで好みを伝えて、提案が出たら「覚える」をタップしてください。"
        case .russian: "Поделитесь предпочтением в чате и нажмите «Запомнить», когда Lio это предложит."
        case .spanish: "Comparte una preferencia en el chat y toca Recordar cuando Lio lo sugiera."
        case .korean: "채팅에서 선호를 말한 뒤 Lio가 제안하면 ‘기억하기’를 탭하세요."
        case .german: "Teile im Chat eine Vorliebe und tippe auf „Merken“, wenn Lio es vorschlägt."
        }
    }

    static func remembersHeading(_ language: ShellLanguage) -> String {
        switch language {
        case .english: "What Lio can remember"
        case .chinese: "Lio 会记住什么"
        case .french: "Ce que Lio peut retenir"
        case .japanese: "Lio が覚えられること"
        case .russian: "Что Lio может запомнить"
        case .spanish: "Qué puede recordar Lio"
        case .korean: "Lio가 기억할 수 있는 항목"
        case .german: "Was Lio sich merken kann"
        }
    }

    static func remembers(_ language: ShellLanguage) -> String {
        switch language {
        case .english: "Travel pace, budget, lodging style, interests, and food tastes."
        case .chinese: "旅行节奏、预算、住宿风格、兴趣和饮食口味。"
        case .french: "Rythme de voyage, budget, style d’hébergement, centres d’intérêt et goûts alimentaires."
        case .japanese: "旅行のペース、予算、宿泊スタイル、興味、食べ物の好み。"
        case .russian: "Темп поездок, бюджет, тип жилья, интересы и вкусы в еде."
        case .spanish: "Ritmo de viaje, presupuesto, tipo de alojamiento, intereses y gustos de comida."
        case .korean: "여행 속도, 예산, 숙소 스타일, 관심사, 음식 취향."
        case .german: "Reisetempo, Budget, Unterkunftsstil, Interessen und Essensvorlieben."
        }
    }

    static func examplesHeading(_ language: ShellLanguage) -> String {
        switch language {
        case .english: "Try telling Lio"
        case .chinese: "试着对 Lio 说"
        case .french: "Essayez de dire à Lio"
        case .japanese: "Lio に伝えてみましょう"
        case .russian: "Попробуйте сказать Lio"
        case .spanish: "Prueba a decirle a Lio"
        case .korean: "Lio에게 이렇게 말해 보세요"
        case .german: "Sag Lio zum Beispiel"
        }
    }

    /// Whole sentences the service accepts (backend `lio_memory_preferences.py`, `_FORMS`, after it strips the
    /// leading "remember"). Only conservative wording is listed: each is a complete statement of one supported
    /// preference with no question in it. Non-EN/ZH languages stay on accepted English forms until backend parser support lands.
    static func examples(_ language: ShellLanguage) -> [String] {
        switch language {
        case .english: ["Remember I like museums", "Remember I prefer slow-paced trips", "Remember I avoid spicy food"]
        case .chinese: ["记住我不吃辣", "记住我喜欢慢节奏的旅行", "记住我喜欢博物馆"]
        case .french, .japanese, .russian, .spanish, .korean, .german:
            ["Remember I like museums", "Remember I prefer slow-paced trips", "Remember I avoid spicy food"]
        }
    }

    static func examplesTip(_ language: ShellLanguage) -> String {
        switch language {
        case .english: "Send it as its own message, not mixed with a question. Nothing is saved until you tap Remember."
        case .chinese: "单独发一句偏好，别和提问写在同一条里。点「记住」之后才会保存。"
        case .french: "Envoyez-la dans un message à part, sans question. Rien n’est enregistré avant d’appuyer sur Mémoriser."
        case .japanese: "質問と混ぜず単独で送ってください。「覚える」をタップするまで保存されません。"
        case .russian: "Отправьте это отдельным сообщением, без вопроса. Ничего не сохранится, пока вы не нажмёте «Запомнить»."
        case .spanish: "Envíalo en un mensaje aparte, sin mezclarlo con preguntas. No se guarda nada hasta que toques Recordar."
        case .korean: "질문과 섞지 말고 따로 보내세요. ‘기억하기’를 탭하기 전까지는 저장되지 않습니다."
        case .german: "Sende den Satz als eigene Nachricht, ohne Frage. Gespeichert wird erst, wenn du auf „Merken“ tippst."
        }
    }

    /// "Saved on …" and the source, on one line.
    static func summary(recordedAt: Date, longTerm: Bool, language: ShellLanguage,
                        timeZone: TimeZone = .current) -> String {
        let source = sourceText(longTerm: longTerm, language: language)
        return "\(savedOn(recordedAt, language: language, timeZone: timeZone)) · \(source)"
    }

    static func sourceText(longTerm: Bool, language: ShellLanguage) -> String {
        if longTerm {
            return switch language {
            case .english: "Source: you asked Lio to remember it"
            case .chinese: "来源：你让 Lio 记住的"
            case .french: "Source : vous avez demandé à Lio de le retenir"
            case .japanese: "出典：Lio に記録を依頼"
            case .russian: "Источник: вы попросили Lio запомнить"
            case .spanish: "Fuente: le pediste a Lio que lo recordara"
            case .korean: "출처: Lio에게 기억 요청"
            case .german: "Quelle: auf deinen Wunsch gemerkt"
            }
        }
        return switch language {
        case .english: "Source: this trip’s chat"
        case .chinese: "来源：这次行程的对话"
        case .french: "Source : discussion de ce voyage"
        case .japanese: "出典：この旅行のチャット"
        case .russian: "Источник: чат этой поездки"
        case .spanish: "Fuente: chat de este viaje"
        case .korean: "출처: 이번 여행 채팅"
        case .german: "Quelle: Chat dieser Reise"
        }
    }

    static func savedOn(_ recordedAt: Date, language: ShellLanguage, timeZone: TimeZone = .current) -> String {
        let formatter = DateFormatter()
        formatter.locale = language.locale
        formatter.timeZone = timeZone
        formatter.dateStyle = .medium
        formatter.timeStyle = .none
        let text = formatter.string(from: recordedAt)
        return switch language {
        case .english: "Saved on \(text)"
        case .chinese: "记于\(text)"
        case .french: "Enregistré le \(text)"
        case .japanese: "\(text)に保存"
        case .russian: "Сохранено \(text)"
        case .spanish: "Guardado el \(text)"
        case .korean: "\(text) 저장"
        case .german: "Gespeichert am \(text)"
        }
    }
}
